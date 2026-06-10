from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from .file_scanner import is_text_file, iter_files, read_text, relative_to_repo
from .models import ApiEndpoint

try:
    import yaml
except Exception:  # pragma: no cover - optional at runtime
    yaml = None


OPENAPI_NAMES = re.compile(r"(openapi|swagger|api-docs).*\.(json|ya?ml)$", re.IGNORECASE)
HTTP_METHODS = {"get", "post", "put", "patch", "delete"}


def discover_api_endpoints(repo_path: Path, max_files: int = 8000) -> list[ApiEndpoint]:
    endpoints = discover_openapi_endpoints(repo_path, max_files=max_files)
    if endpoints:
        return _dedupe(endpoints)
    return _dedupe(discover_route_endpoints(repo_path, max_files=max_files))


def discover_openapi_endpoints(repo_path: Path, max_files: int = 8000) -> list[ApiEndpoint]:
    endpoints: list[ApiEndpoint] = []
    for path in iter_files(repo_path, max_files=max_files):
        if not OPENAPI_NAMES.search(path.name):
            continue
        spec = _load_spec(path)
        if not isinstance(spec, dict):
            continue
        global_security = bool(spec.get("security"))
        paths = spec.get("paths", {})
        if not isinstance(paths, dict):
            continue
        for route, operations in paths.items():
            if not isinstance(operations, dict):
                continue
            for method, operation in operations.items():
                if method.lower() not in HTTP_METHODS or not isinstance(operation, dict):
                    continue
                endpoint = _endpoint_from_operation(
                    route=str(route),
                    method=method.upper(),
                    operation=operation,
                    source="openapi",
                    file=relative_to_repo(path, repo_path),
                    global_security=global_security,
                )
                endpoints.append(endpoint)
    return endpoints


def discover_route_endpoints(repo_path: Path, max_files: int = 8000) -> list[ApiEndpoint]:
    endpoints: list[ApiEndpoint] = []
    for path in iter_files(repo_path, max_files=max_files):
        if not is_text_file(path):
            continue
        suffix = path.suffix.lower()
        if suffix not in {".py", ".js", ".jsx", ".ts", ".tsx", ".java", ".kt", ".cs", ".go", ".rb", ".php"}:
            continue
        text = read_text(path)
        rel = relative_to_repo(path, repo_path)
        if suffix == ".py":
            endpoints.extend(_scan_python_routes(text, rel))
        elif suffix in {".js", ".jsx", ".ts", ".tsx"}:
            endpoints.extend(_scan_javascript_routes(text, rel))
        elif suffix in {".java", ".kt"}:
            endpoints.extend(_scan_spring_routes(text, rel))
        elif suffix == ".cs":
            endpoints.extend(_scan_dotnet_routes(text, rel))
        elif suffix == ".go":
            endpoints.extend(_scan_go_routes(text, rel))
        elif suffix == ".rb":
            endpoints.extend(_scan_rails_routes(text, rel))
        elif suffix == ".php":
            endpoints.extend(_scan_laravel_routes(text, rel))
    return endpoints


def _load_spec(path: Path) -> dict[str, Any] | None:
    text = read_text(path)
    if not text.strip():
        return None
    try:
        if path.suffix.lower() == ".json":
            return json.loads(text)
        if yaml is not None:
            return yaml.safe_load(text)
    except Exception:
        return None
    return None


def _endpoint_from_operation(
    route: str,
    method: str,
    operation: dict[str, Any],
    source: str,
    file: str,
    global_security: bool,
) -> ApiEndpoint:
    request_schema = _extract_request_schema(operation)
    response_schema = _extract_response_schema(operation)
    required_fields = _extract_required_fields(request_schema)
    path_params, query_params = _extract_parameters(operation)
    name = operation.get("operationId") or _make_name(method, route)
    tags = [str(tag) for tag in operation.get("tags", []) if tag]
    requires_auth = global_security or bool(operation.get("security"))
    return ApiEndpoint(
        method=method,
        path=route,
        name=str(name),
        source=source,
        file=file,
        tags=tags,
        request_schema=request_schema,
        response_schema=response_schema,
        required_fields=required_fields,
        path_params=path_params,
        query_params=query_params,
        requires_auth=requires_auth,
    )


def _extract_request_schema(operation: dict[str, Any]) -> dict[str, Any]:
    body = operation.get("requestBody", {})
    if not isinstance(body, dict):
        return {}
    content = body.get("content", {})
    if not isinstance(content, dict):
        return {}
    for media_type in ("application/json", "application/x-www-form-urlencoded", "multipart/form-data"):
        schema = content.get(media_type, {}).get("schema", {})
        if isinstance(schema, dict):
            return schema
    for media in content.values():
        if isinstance(media, dict) and isinstance(media.get("schema"), dict):
            return media["schema"]
    return {}


def _extract_response_schema(operation: dict[str, Any]) -> dict[str, Any]:
    responses = operation.get("responses", {})
    if not isinstance(responses, dict):
        return {}
    for status in ("200", "201", "202", "204", "default"):
        response = responses.get(status, {})
        if not isinstance(response, dict):
            continue
        content = response.get("content", {})
        if not isinstance(content, dict):
            continue
        for media in content.values():
            if isinstance(media, dict) and isinstance(media.get("schema"), dict):
                return media["schema"]
    return {}


def _extract_required_fields(schema: dict[str, Any]) -> list[str]:
    required = schema.get("required", [])
    if isinstance(required, list):
        return [str(field) for field in required]
    return []


def _extract_parameters(operation: dict[str, Any]) -> tuple[list[str], list[str]]:
    path_params: list[str] = []
    query_params: list[str] = []
    params = operation.get("parameters", [])
    if not isinstance(params, list):
        return path_params, query_params
    for param in params:
        if not isinstance(param, dict):
            continue
        name = str(param.get("name", ""))
        location = param.get("in")
        if name and location == "path":
            path_params.append(name)
        elif name and location == "query":
            query_params.append(name)
    return path_params, query_params


def _scan_python_routes(text: str, file: str) -> list[ApiEndpoint]:
    endpoints: list[ApiEndpoint] = []
    decorator = re.compile(
        r"@(?P<app>[\w.]+)\.(?P<method>get|post|put|patch|delete)\(\s*[\"'](?P<path>[^\"']+)[\"']",
        re.IGNORECASE,
    )
    flask_route = re.compile(
        r"@(?P<app>[\w.]+)\.route\(\s*[\"'](?P<path>[^\"']+)[\"'](?P<args>[^)]*)\)",
        re.IGNORECASE | re.DOTALL,
    )
    django_path = re.compile(r"\b(?:path|re_path)\(\s*[\"'](?P<path>[^\"']+)[\"']", re.IGNORECASE)
    for match in decorator.finditer(text):
        endpoints.append(_route_endpoint(match.group("method"), match.group("path"), file, _line_for(text, match.start()), "route"))
    for match in flask_route.finditer(text):
        methods = _methods_from_args(match.group("args")) or ["GET"]
        for method in methods:
            endpoints.append(_route_endpoint(method, match.group("path"), file, _line_for(text, match.start()), "route"))
    for match in django_path.finditer(text):
        endpoints.append(_route_endpoint("GET", "/" + match.group("path").lstrip("/"), file, _line_for(text, match.start()), "route"))
    return endpoints


def _scan_javascript_routes(text: str, file: str) -> list[ApiEndpoint]:
    endpoints: list[ApiEndpoint] = []
    express = re.compile(
        r"\b(?:app|router|server|api)\.(?P<method>get|post|put|patch|delete)\(\s*[`\"'](?P<path>[^`\"']+)[`\"']",
        re.IGNORECASE,
    )
    nest = re.compile(
        r"@(?P<method>Get|Post|Put|Patch|Delete)\(\s*(?:[`\"'](?P<path>[^`\"']*)[`\"'])?",
        re.IGNORECASE,
    )
    controller = _first_group(re.search(r"@Controller\(\s*[`\"'](?P<path>[^`\"']*)[`\"']\s*\)", text), "path")
    for match in express.finditer(text):
        endpoints.append(_route_endpoint(match.group("method"), match.group("path"), file, _line_for(text, match.start()), "route"))
    for match in nest.finditer(text):
        path = match.group("path") or ""
        if controller:
            path = "/".join(part.strip("/") for part in (controller, path) if part.strip("/"))
            path = "/" + path
        else:
            path = "/" + path.strip("/")
        endpoints.append(_route_endpoint(match.group("method"), path, file, _line_for(text, match.start()), "route"))
    return endpoints


def _scan_spring_routes(text: str, file: str) -> list[ApiEndpoint]:
    endpoints: list[ApiEndpoint] = []
    class_prefix = _first_group(
        re.search(r"@RequestMapping\(\s*(?:(?:value|path)\s*=\s*)?[\"'](?P<path>[^\"']+)[\"']", text),
        "path",
    )
    mapping = re.compile(
        r"@(?P<kind>GetMapping|PostMapping|PutMapping|PatchMapping|DeleteMapping|RequestMapping)(?:\(\s*(?P<body>[^)]*)\))?",
        re.IGNORECASE | re.DOTALL,
    )
    method_map = {
        "getmapping": "GET",
        "postmapping": "POST",
        "putmapping": "PUT",
        "patchmapping": "PATCH",
        "deletemapping": "DELETE",
    }
    for match in mapping.finditer(text):
        kind = match.group("kind").lower()
        body = match.group("body") or ""
        method = method_map.get(kind) or _method_from_spring_request_mapping(body)
        if not method:
            continue
        route = _quoted_path(body) or ""
        route = _join_paths(class_prefix or "", route)
        endpoint = _route_endpoint(method, route, file, _line_for(text, match.start()), "route")
        endpoint.query_params = _spring_query_params(text, match.end())
        endpoints.append(endpoint)
    return endpoints


def _scan_dotnet_routes(text: str, file: str) -> list[ApiEndpoint]:
    endpoints: list[ApiEndpoint] = []
    route_prefix = _first_group(re.search(r"\[Route\(\s*\"(?P<path>[^\"]+)\"\s*\)\]", text), "path")
    attr = re.compile(r"\[Http(?P<method>Get|Post|Put|Patch|Delete)(?:\(\s*\"(?P<path>[^\"]*)\"\s*\))?\]", re.IGNORECASE)
    minimal = re.compile(r"\bMap(?P<method>Get|Post|Put|Patch|Delete)\(\s*\"(?P<path>[^\"]+)\"", re.IGNORECASE)
    for match in attr.finditer(text):
        route = _join_paths(route_prefix or "", match.group("path") or "")
        endpoints.append(_route_endpoint(match.group("method"), route, file, _line_for(text, match.start()), "route"))
    for match in minimal.finditer(text):
        endpoints.append(_route_endpoint(match.group("method"), match.group("path"), file, _line_for(text, match.start()), "route"))
    return endpoints


def _scan_go_routes(text: str, file: str) -> list[ApiEndpoint]:
    endpoints: list[ApiEndpoint] = []
    gin = re.compile(r"\b\w+\.(?P<method>GET|POST|PUT|PATCH|DELETE)\(\s*\"(?P<path>[^\"]+)\"", re.IGNORECASE)
    std = re.compile(r"\bHandleFunc\(\s*\"(?P<path>[^\"]+)\"", re.IGNORECASE)
    for match in gin.finditer(text):
        endpoints.append(_route_endpoint(match.group("method"), match.group("path"), file, _line_for(text, match.start()), "route"))
    for match in std.finditer(text):
        endpoints.append(_route_endpoint("GET", match.group("path"), file, _line_for(text, match.start()), "route"))
    return endpoints


def _scan_rails_routes(text: str, file: str) -> list[ApiEndpoint]:
    if not file.replace("\\", "/").endswith("config/routes.rb"):
        return []
    endpoints: list[ApiEndpoint] = []
    route = re.compile(r"\b(?P<method>get|post|put|patch|delete)\s+[\"'](?P<path>[^\"']+)[\"']", re.IGNORECASE)
    resources = re.compile(r"\bresources\s+:(?P<name>\w+)", re.IGNORECASE)
    for match in route.finditer(text):
        endpoints.append(_route_endpoint(match.group("method"), match.group("path"), file, _line_for(text, match.start()), "route"))
    for match in resources.finditer(text):
        name = match.group("name")
        endpoints.extend(
            [
                _route_endpoint("GET", f"/{name}", file, _line_for(text, match.start()), "route"),
                _route_endpoint("POST", f"/{name}", file, _line_for(text, match.start()), "route"),
                _route_endpoint("GET", f"/{name}/{{id}}", file, _line_for(text, match.start()), "route"),
                _route_endpoint("PUT", f"/{name}/{{id}}", file, _line_for(text, match.start()), "route"),
                _route_endpoint("DELETE", f"/{name}/{{id}}", file, _line_for(text, match.start()), "route"),
            ]
        )
    return endpoints


def _scan_laravel_routes(text: str, file: str) -> list[ApiEndpoint]:
    if not file.replace("\\", "/").startswith("routes/"):
        return []
    endpoints: list[ApiEndpoint] = []
    route = re.compile(r"\bRoute::(?P<method>get|post|put|patch|delete)\(\s*[\"'](?P<path>[^\"']+)[\"']", re.IGNORECASE)
    for match in route.finditer(text):
        endpoints.append(_route_endpoint(match.group("method"), "/" + match.group("path").lstrip("/"), file, _line_for(text, match.start()), "route"))
    return endpoints


def _route_endpoint(method: str, path: str, file: str, line: int, source: str) -> ApiEndpoint:
    normalized = _normalize_route(path)
    return ApiEndpoint(
        method=method.upper(),
        path=normalized,
        name=_make_name(method.upper(), normalized),
        source=source,
        file=file,
        line=line,
        path_params=_path_params(normalized),
        requires_auth=_looks_auth_protected(normalized, file),
    )


def _line_for(text: str, index: int) -> int:
    return text.count("\n", 0, index) + 1


def _methods_from_args(args: str) -> list[str]:
    match = re.search(r"methods\s*=\s*\[(?P<methods>[^\]]+)\]", args, re.IGNORECASE)
    if not match:
        return []
    return re.findall(r"[\"'](GET|POST|PUT|PATCH|DELETE)[\"']", match.group("methods"), re.IGNORECASE)


def _first_group(match: re.Match[str] | None, group: str) -> str | None:
    if not match:
        return None
    value = match.group(group)
    return str(value) if value is not None else None


def _method_from_spring_request_mapping(body: str) -> str | None:
    match = re.search(r"method\s*=\s*RequestMethod\.(GET|POST|PUT|PATCH|DELETE)", body, re.IGNORECASE)
    return match.group(1).upper() if match else None


def _spring_query_params(text: str, start: int) -> list[str]:
    signature = text[start : text.find("{", start) if text.find("{", start) != -1 else start + 500]
    params: list[str] = []
    explicit = re.finditer(r"@RequestParam\(\s*(?:value\s*=\s*)?[\"'](?P<name>[^\"']+)[\"']", signature)
    for match in explicit:
        params.append(match.group("name"))
    implicit = re.finditer(r"@RequestParam(?:\s+[\w<>, ?]+\s+)(?P<name>\w+)", signature)
    for match in implicit:
        params.append(match.group("name"))
    return list(dict.fromkeys(params))


def _quoted_path(text: str) -> str | None:
    match = re.search(r"(?:(?:value|path)\s*=\s*)?[\"'](?P<path>[^\"']+)[\"']", text)
    return match.group("path") if match else None


def _join_paths(prefix: str, suffix: str) -> str:
    parts = [part.strip("/") for part in (prefix, suffix) if part and part.strip("/")]
    return "/" + "/".join(parts) if parts else "/"


def _normalize_route(path: str) -> str:
    path = path.strip() or "/"
    path = path.replace("<int:", "{").replace("<uuid:", "{").replace("<str:", "{").replace(">", "}")
    path = re.sub(r":([A-Za-z_][\w]*)", r"{\1}", path)
    if not path.startswith("/"):
        path = "/" + path
    return re.sub(r"/+", "/", path)


def _path_params(path: str) -> list[str]:
    return re.findall(r"{([^}/]+)}", path)


def _looks_auth_protected(path: str, file: str) -> bool:
    combined = f"{path} {file}".lower()
    return any(token in combined for token in ("auth", "login", "logout", "admin", "user", "account", "profile", "token"))


def _make_name(method: str, route: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", route).strip("_") or "root"
    return f"{method.lower()}_{cleaned}"


def _dedupe(endpoints: list[ApiEndpoint]) -> list[ApiEndpoint]:
    seen: set[tuple[str, str]] = set()
    result: list[ApiEndpoint] = []
    for endpoint in endpoints:
        key = (endpoint.method.upper(), endpoint.path)
        if key in seen:
            continue
        seen.add(key)
        result.append(endpoint)
    return sorted(result, key=lambda item: (item.path, item.method))
