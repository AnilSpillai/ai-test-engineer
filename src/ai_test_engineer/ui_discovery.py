from __future__ import annotations

import re
from pathlib import Path

from .file_scanner import is_text_file, iter_files, read_text, relative_to_repo
from .models import UIElement, UIPage


UI_EXTENSIONS = {".js", ".jsx", ".ts", ".tsx", ".vue", ".svelte", ".html", ".htm"}


def discover_ui_pages(repo_path: Path, frontend: list[str], max_files: int = 8000) -> list[UIPage]:
    pages: list[UIPage] = []
    for path in iter_files(repo_path, max_files=max_files):
        if path.suffix.lower() not in UI_EXTENSIONS or not is_text_file(path):
            continue
        if _is_non_page_support_file(path):
            continue
        text = _strip_ui_comments(read_text(path))
        if not _looks_like_ui(text, path):
            continue
        rel = relative_to_repo(path, repo_path)
        framework = _framework_for_file(path, text, frontend)
        discovered_paths = _routes_for_file(path, repo_path, text)
        if not discovered_paths:
            discovered_paths = [_path_from_file(path, repo_path)]
        for route_path in discovered_paths:
            page = UIPage(
                path=route_path,
                file=rel,
                framework=framework,
                title=_title_for(path, route_path),
                forms=_forms(text),
                buttons=_buttons(text),
                links=_links(text),
                inputs=_inputs(text),
                crud_actions=_crud_actions(text, route_path),
                auth_related=_is_auth_related(text, route_path),
            )
            pages.append(page)
    return _dedupe_pages(pages)


def _looks_like_ui(text: str, path: Path) -> bool:
    lowered = text.lower()
    if path.suffix.lower() in {".html", ".htm", ".vue", ".svelte", ".jsx", ".tsx"}:
        return True
    return any(token in lowered for token in ("<route", "router", "jsx", "react", "<form", "<button", "template"))


def _strip_ui_comments(text: str) -> str:
    text = re.sub(r"\{/\*.*?\*/\}", " ", text, flags=re.DOTALL)
    text = re.sub(r"<!--.*?-->", " ", text, flags=re.DOTALL)
    return text


def _is_non_page_support_file(path: Path) -> bool:
    name = path.name.lower()
    rel = str(path).replace("\\", "/").lower()
    return (
        ".test." in name
        or ".spec." in name
        or ".config." in name
        or name in {"vite.config.js", "vite.config.ts", "axios.jsx", "axios.js", "context.jsx", "context.js"}
        or "/public/" in rel
        or name in {"setuptests.js", "setuptests.ts", "reportwebvitals.js", "reportwebvitals.ts"}
    )


def _framework_for_file(path: Path, text: str, frontend: list[str]) -> str:
    lower = text.lower()
    if path.suffix.lower() == ".vue" or "vue" in lower:
        return "Vue"
    if path.suffix.lower() == ".svelte" or "svelte" in lower:
        return "Svelte"
    if "angular" in lower or path.name.endswith(".component.ts"):
        return "Angular"
    if "react" in lower or path.suffix.lower() in {".jsx", ".tsx"}:
        if any("Next.js" == item for item in frontend):
            return "Next.js"
        return "React"
    if frontend:
        return frontend[0]
    return "HTML"


def _routes_for_file(path: Path, repo_path: Path, text: str) -> list[str]:
    routes: list[str] = []
    patterns = [
        r"<Route[^>]+path\s*=\s*[\"'](?P<path>[^\"']+)[\"']",
        r"\bpath\s*:\s*[\"'](?P<path>[^\"']+)[\"']",
        r"\bhref\s*=\s*[\"'](?P<path>/[^\"'#?.]+)[\"']",
        r"\bto\s*=\s*[\"'](?P<path>/[^\"'#?]+)[\"']",
    ]
    for pattern in patterns:
        for match in re.finditer(pattern, text, re.IGNORECASE):
            route = match.group("path")
            if route and not route.startswith(("http", "#")):
                routes.append(_normalize_ui_path(route))
    route_from_file = _route_from_framework_file(path, repo_path)
    if route_from_file:
        routes.append(route_from_file)
    return sorted(set(routes))


def _route_from_framework_file(path: Path, repo_path: Path) -> str | None:
    parts = [part.replace("\\", "/") for part in path.relative_to(repo_path).parts]
    if "pages" in parts:
        idx = parts.index("pages")
        route_parts = parts[idx + 1 :]
    elif "app" in parts and path.name.lower() in {"page.tsx", "page.jsx", "page.js", "page.ts"}:
        idx = parts.index("app")
        route_parts = parts[idx + 1 : -1]
    else:
        return None
    if not route_parts:
        return "/"
    last = Path(route_parts[-1]).stem
    route_parts[-1] = "" if last == "index" else last
    clean = [part for part in route_parts if part and not part.startswith("_")]
    clean = [re.sub(r"\[(.+?)\]", r"{\1}", part) for part in clean]
    return _normalize_ui_path("/" + "/".join(clean))


def _path_from_file(path: Path, repo_path: Path) -> str:
    rel_parts = [part.lower() for part in path.relative_to(repo_path).parts]
    if "src" in rel_parts and "pages" not in rel_parts and "app" not in rel_parts:
        return "/"
    stem = path.stem.lower()
    if stem in {"index", "app", "main", "page"}:
        return "/"
    stem = stem.replace(".component", "")
    return _normalize_ui_path("/" + re.sub(r"[^a-z0-9]+", "-", stem).strip("-"))


def _forms(text: str) -> list[UIElement]:
    forms: list[UIElement] = []
    for index, _match in enumerate(re.finditer(r"<(?:form|Form)(?:\s|>)", text), start=1):
        forms.append(UIElement(kind="form", name=f"form_{index}", selector_hint="form"))
    return forms


def _buttons(text: str) -> list[UIElement]:
    buttons: list[UIElement] = []
    button_pattern = re.compile(r"<button(?P<attrs>[^>]*)>(?P<label>.*?)</button>", re.IGNORECASE | re.DOTALL)
    jsx_button_pattern = re.compile(r"<(?P<tag>Button|Radio\.Button)(?:[^<>]|<[^>]+>)*>(?P<label>.*?)</(?P=tag)>", re.DOTALL)
    input_button_pattern = re.compile(r"<input(?P<attrs>[^>]+type=[\"'](?:submit|button)[\"'][^>]*)>", re.IGNORECASE | re.DOTALL)
    for match in button_pattern.finditer(text):
        attrs = match.group("attrs")
        label = _clean_label(match.group("label")) or _attr(attrs, "aria-label") or _attr(attrs, "title") or "button"
        if _valid_label(label):
            buttons.append(UIElement(kind="button", name=label, selector_hint=label))
    for match in jsx_button_pattern.finditer(text):
        label = _clean_label(match.group("label")) or "button"
        if _valid_label(label):
            buttons.append(UIElement(kind="button", name=label, selector_hint=label))
    for match in input_button_pattern.finditer(text):
        attrs = match.group("attrs")
        label = _attr(attrs, "value") or _attr(attrs, "aria-label") or "submit"
        if _valid_label(label):
            buttons.append(UIElement(kind="button", name=label, selector_hint=label))
    return _dedupe_elements(buttons)


def _links(text: str) -> list[UIElement]:
    links: list[UIElement] = []
    link_pattern = re.compile(r"<a(?P<attrs>[^>]*)>(?P<label>.*?)</a>", re.IGNORECASE | re.DOTALL)
    for match in link_pattern.finditer(text):
        attrs = match.group("attrs")
        href = _attr(attrs, "href") or ""
        label = _clean_label(match.group("label")) or href or "link"
        if href.startswith("#"):
            continue
        links.append(UIElement(kind="link", name=label, selector_hint=href or label))
    return _dedupe_elements(links)


def _inputs(text: str) -> list[UIElement]:
    inputs: list[UIElement] = []
    form_item_pattern = re.compile(r"<Form\.Item(?P<attrs>[^>]*)>", re.DOTALL)
    input_pattern = re.compile(r"<(?:input|textarea|select|Input|Select)(?P<attrs>[^>]*)>", re.IGNORECASE | re.DOTALL)
    for match in form_item_pattern.finditer(text):
        attrs = match.group("attrs")
        name = _attr(attrs, "name") or _attr(attrs, "label")
        if name:
            if name.lower() == "id":
                continue
            required = "required" in attrs.lower()
            inputs.append(UIElement(kind="field", name=name, selector_hint=name, required=required))
    for match in input_pattern.finditer(text):
        attrs = match.group("attrs")
        if "hidden" in attrs.lower() and "type" in attrs.lower():
            continue
        input_type = _attr(attrs, "type") or "text"
        if input_type.lower() == "hidden":
            continue
        explicit_name = _attr(attrs, "name") or _attr(attrs, "id")
        placeholder = _attr(attrs, "placeholder")
        if not explicit_name and placeholder and placeholder.lower().startswith(("please ", "select ")):
            continue
        name = explicit_name or placeholder
        if not name:
            continue
        if name in {"file", "imageUrl"}:
            continue
        if name.lower() == "id":
            continue
        required = bool(re.search(r"\brequired\b", attrs, re.IGNORECASE))
        inputs.append(UIElement(kind=input_type, name=name, selector_hint=name, required=required))
    return _dedupe_elements(inputs)


def _crud_actions(text: str, route_path: str) -> list[str]:
    lowered = f"{text} {route_path}".lower()
    actions = []
    checks = {
        "create": ("create", "add", "new", "save"),
        "read": ("list", "details", "view", "table", "card"),
        "update": ("edit", "update", "modify"),
        "delete": ("delete", "remove", "archive"),
        "search": ("search", "filter", "query"),
    }
    for action, tokens in checks.items():
        if any(token in lowered for token in tokens):
            actions.append(action)
    return actions


def _is_auth_related(text: str, route_path: str) -> bool:
    lowered = f"{text} {route_path}".lower()
    return any(token in lowered for token in ("login", "logout", "register", "signup", "sign up", "password", "token"))


def _title_for(path: Path, route_path: str) -> str:
    if route_path == "/":
        return "Home"
    cleaned = route_path.strip("/").split("/")[-1].replace("-", " ").replace("_", " ")
    if cleaned:
        return cleaned.title()
    return path.stem.replace("-", " ").replace("_", " ").title()


def _normalize_ui_path(path: str) -> str:
    path = path.strip() or "/"
    if path == "*":
        return "/"
    if not path.startswith("/"):
        path = "/" + path
    path = re.sub(r"/+", "/", path)
    return path.rstrip("/") or "/"


def _clean_label(value: str) -> str:
    if ">" in value:
        value = value.rsplit(">", 1)[-1]
    value = re.sub(r"<[^>]+>", " ", value)
    value = re.sub(r"\{[^}]*\}", " ", value)
    value = re.sub(r"\b(?:onClick|type|shape|icon|size|value|style)\s*=\s*[^\s]+", " ", value)
    value = re.sub(r"\s+", " ", value).strip()
    return value[:80]


def _valid_label(value: str) -> bool:
    cleaned = value.strip()
    if not re.search(r"[A-Za-z0-9]", cleaned):
        return False
    return cleaned.lower() not in {"button"}


def _attr(attrs: str, name: str) -> str | None:
    match = re.search(rf"\b{name}\s*=\s*[\"'](?P<value>[^\"']+)[\"']", attrs, re.IGNORECASE)
    return match.group("value") if match else None


def _dedupe_elements(elements: list[UIElement]) -> list[UIElement]:
    seen: set[tuple[str, str]] = set()
    result: list[UIElement] = []
    for element in elements:
        key = (element.kind, element.name.lower())
        if key in seen:
            continue
        seen.add(key)
        result.append(element)
    return result


def _dedupe_pages(pages: list[UIPage]) -> list[UIPage]:
    seen: set[tuple[str, str]] = set()
    result: list[UIPage] = []
    for page in pages:
        key = (page.path, page.file)
        if key in seen:
            continue
        seen.add(key)
        result.append(page)
    return sorted(result, key=lambda item: (item.path, item.file))
