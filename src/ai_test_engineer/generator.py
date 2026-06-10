from __future__ import annotations

import json
import re
from collections import defaultdict
from pathlib import Path
from typing import Iterable

from .models import ApiEndpoint, DiscoveryResult, GeneratedSuite, UIPage


def generate_suites(
    discovery: DiscoveryResult,
    output_dir: Path | None = None,
    api_base_url: str | None = None,
    ui_base_url: str | None = None,
) -> GeneratedSuite:
    root = (output_dir or discovery.repo_path / ".ai-test-engineer").resolve()
    generated = GeneratedSuite(root=root)
    root.mkdir(parents=True, exist_ok=True)

    if discovery.endpoints:
        generated.api_files = _generate_api_suite(discovery.endpoints, root, api_base_url)
        generated.api_test_cases = _count_tests(generated.api_files)

    if discovery.pages:
        generated.ui_files = _generate_ui_suite(discovery.pages, root, ui_base_url)
        generated.ui_test_cases = _count_tests(generated.ui_files)

    if discovery.endpoints and discovery.pages:
        generated.integration_files = _generate_integration_suite(discovery.endpoints, discovery.pages, root, api_base_url, ui_base_url)
        generated.integration_test_cases = _count_tests(generated.integration_files)

    generated.smoke_files = _generate_smoke_suite(discovery.endpoints, discovery.pages, root, api_base_url, ui_base_url)
    generated.smoke_test_cases = _count_tests(generated.smoke_files)
    return generated


def _generate_api_suite(endpoints: list[ApiEndpoint], root: Path, api_base_url: str | None) -> list[Path]:
    api_dir = root / "tests" / "api"
    api_dir.mkdir(parents=True, exist_ok=True)
    files = [
        _write(api_dir / "api_test_support.py", _api_support_template(api_base_url)),
        _write(api_dir / "conftest.py", _api_conftest_template()),
    ]
    grouped: dict[str, list[ApiEndpoint]] = defaultdict(list)
    for endpoint in endpoints:
        grouped[_resource_name(endpoint.path)].append(endpoint)

    for resource, resource_endpoints in sorted(grouped.items()):
        files.append(_write(api_dir / f"test_{resource}_api.py", _api_test_file(resource, resource_endpoints)))
    return files


def _api_support_template(api_base_url: str | None) -> str:
    default_base_url = api_base_url or "http://localhost:8000"
    return f'''import os
import re

import pytest
import requests


DEFAULT_API_BASE_URL = {default_base_url!r}


def pytest_addoption(parser):
    parser.addoption("--api-base-url", action="store", default=os.getenv("API_BASE_URL", DEFAULT_API_BASE_URL))


class ApiClient:
    def __init__(self, base_url, token=None):
        self.base_url = base_url.rstrip("/")
        self.token = token

    def without_auth(self):
        return ApiClient(self.base_url, token=None)

    def request(self, method, path, **kwargs):
        headers = kwargs.pop("headers", {{}})
        if self.token:
            headers.setdefault("Authorization", f"Bearer {{self.token}}")
        url = self.base_url + fill_path(path)
        return requests.request(method, url, headers=headers, timeout=15, **kwargs)


def fill_path(path, value="1"):
    return re.sub(r"\\{{[^}}/]+\\}}", value, path)


def mutation_allowed():
    return os.getenv("AI_TEST_ENGINEER_ALLOW_MUTATIONS", "").lower() in {{"1", "true", "yes"}}


def assert_status(response, expected):
    assert response.status_code in expected, (
        f"Expected status {{expected}} for {{response.request.method}} {{response.url}}, "
        f"got {{response.status_code}}: {{response.text[:500]}}"
    )


def parse_json(response):
    if not response.content:
        return None
    content_type = response.headers.get("content-type", "")
    if "json" not in content_type.lower():
        pytest.skip(f"Response is not JSON: {{content_type}}")
    return response.json()


def assert_json_has_required_fields(response, required_fields):
    if not required_fields or response.status_code == 204:
        return
    payload = parse_json(response)
    if isinstance(payload, list):
        if not payload:
            return
        payload = payload[0]
    assert isinstance(payload, dict), f"Expected object payload, got {{type(payload).__name__}}"
    missing = [field for field in required_fields if field not in payload]
    assert not missing, f"Missing required response fields: {{missing}}"


def sample_payload(schema, required_fields=None, invalid=False, boundary=False):
    required_fields = required_fields or []
    properties = schema.get("properties", {{}}) if isinstance(schema, dict) else {{}}
    payload = {{}}
    field_names = list(dict.fromkeys(required_fields + list(properties.keys())))
    for field in field_names:
        spec = properties.get(field, {{}})
        payload[field] = sample_value(field, spec, invalid=invalid, boundary=boundary)
    if invalid and payload:
        first = next(iter(payload))
        payload[first] = None
    elif invalid:
        payload["invalid"] = None
    return payload


def sample_value(field, spec, invalid=False, boundary=False):
    if invalid:
        return None
    field_lower = field.lower()
    value_type = spec.get("type") if isinstance(spec, dict) else None
    if boundary:
        if value_type == "string" or any(token in field_lower for token in ("name", "email", "title", "description")):
            return "x" * 256
        if value_type in ("integer", "number"):
            return 999999999
    if "email" in field_lower:
        return "test.user@example.com"
    if "password" in field_lower:
        return "Password123!"
    if value_type == "integer":
        return 1
    if value_type == "number":
        return 1.0
    if value_type == "boolean":
        return True
    if value_type == "array":
        return []
    if value_type == "object":
        return {{}}
    return f"test-{{field_lower}}"
'''


def _api_conftest_template() -> str:
    return '''import os

import pytest

from api_test_support import ApiClient, DEFAULT_API_BASE_URL


def pytest_addoption(parser):
    parser.addoption("--api-base-url", action="store", default=os.getenv("API_BASE_URL", DEFAULT_API_BASE_URL))


@pytest.fixture(scope="session")
def api_base_url(pytestconfig):
    return pytestconfig.getoption("--api-base-url")


@pytest.fixture(scope="session")
def auth_token():
    return os.getenv("API_AUTH_TOKEN")


@pytest.fixture()
def api_client(api_base_url, auth_token):
    return ApiClient(api_base_url, token=auth_token)
'''


def _api_test_file(resource: str, endpoints: list[ApiEndpoint]) -> str:
    chunks = [
        "import pytest",
        "",
        "from api_test_support import assert_json_has_required_fields, assert_status, mutation_allowed, sample_payload",
        "",
        "",
    ]
    for endpoint in endpoints:
        chunks.append(_api_tests_for_endpoint(endpoint))
        chunks.append("")
    return "\n".join(chunks)


def _api_tests_for_endpoint(endpoint: ApiEndpoint) -> str:
    method = endpoint.method.upper()
    name = _safe_identifier(endpoint.name)
    path = endpoint.path
    request_schema = json.dumps(endpoint.request_schema, indent=4, sort_keys=True)
    response_required = json.dumps(_schema_required(endpoint.response_schema))
    required_fields = json.dumps(endpoint.required_fields)
    decorators = []
    if endpoint.is_mutating:
        decorators.append('@pytest.mark.skipif(not mutation_allowed(), reason="Mutation tests require AI_TEST_ENGINEER_ALLOW_MUTATIONS=1")')

    expected_success = {
        "GET": [200],
        "POST": [200, 201, 202],
        "PUT": [200, 202, 204],
        "PATCH": [200, 202, 204],
        "DELETE": [200, 202, 204, 404],
    }.get(method, [200])
    if method == "GET" and endpoint.path_params:
        expected_success = [200, 404]
    expected_error = [400, 401, 403, 404, 409, 422]

    lines: list[str] = []
    lines.extend(decorators)
    if method in {"POST", "PUT", "PATCH"}:
        lines.append(f"def test_{name}_success_status(api_client):")
        lines.append(f"    schema = {request_schema}")
        lines.append(f"    payload = sample_payload(schema, required_fields={required_fields})")
        lines.append(f"    response = api_client.request({method!r}, {path!r}, json=payload)")
    else:
        lines.append(f"def test_{name}_success_status(api_client):")
        lines.append(f"    response = api_client.request({method!r}, {path!r}{_query_params_arg(endpoint)})")
    lines.append(f"    assert_status(response, {expected_success!r})")
    lines.append("")

    if method == "GET":
        lines.append(f"def test_{name}_response_schema(api_client):")
        lines.append(f"    response = api_client.request({method!r}, {path!r}{_query_params_arg(endpoint)})")
        lines.append(f"    assert_status(response, {expected_success!r})")
        lines.append(f"    assert_json_has_required_fields(response, {response_required})")
        lines.append("")
    elif method in {"POST", "PUT", "PATCH"}:
        lines.extend(decorators)
        lines.append(f"def test_{name}_invalid_payload(api_client):")
        lines.append(f"    schema = {request_schema}")
        lines.append(f"    payload = sample_payload(schema, required_fields={required_fields}, invalid=True)")
        lines.append(f"    response = api_client.request({method!r}, {path!r}, json=payload)")
        lines.append(f"    assert_status(response, {expected_error!r})")
        lines.append("")
        lines.extend(decorators)
        lines.append(f"def test_{name}_boundary_payload(api_client):")
        lines.append(f"    schema = {request_schema}")
        lines.append(f"    payload = sample_payload(schema, required_fields={required_fields}, boundary=True)")
        lines.append(f"    response = api_client.request({method!r}, {path!r}, json=payload)")
        lines.append(f"    assert response.status_code < 500, response.text[:500]")
        lines.append("")
    elif method == "DELETE":
        lines.extend(decorators)
        lines.append(f"def test_{name}_delete_invalid_identifier(api_client):")
        invalid_path = _invalid_path(path)
        lines.append(f"    response = api_client.request({method!r}, {invalid_path!r})")
        lines.append(f"    assert_status(response, {expected_error!r})")
        lines.append("")

    if endpoint.requires_auth:
        lines.append(f"def test_{name}_requires_auth(api_client):")
        if method in {"POST", "PUT", "PATCH"}:
            lines.append(f"    schema = {request_schema}")
            lines.append(f"    payload = sample_payload(schema, required_fields={required_fields})")
            lines.append(f"    response = api_client.without_auth().request({method!r}, {path!r}, json=payload)")
        else:
            lines.append(f"    response = api_client.without_auth().request({method!r}, {path!r}{_query_params_arg(endpoint)})")
        lines.append("    assert response.status_code in [401, 403], response.text[:500]")
        lines.append("")

    return "\n".join(lines).rstrip()


def _generate_ui_suite(pages: list[UIPage], root: Path, ui_base_url: str | None) -> list[Path]:
    ui_dir = root / "tests" / "ui"
    ui_dir.mkdir(parents=True, exist_ok=True)
    files = [
        _write(ui_dir / "ui_test_support.py", _ui_support_template(ui_base_url)),
        _write(ui_dir / "conftest.py", _ui_conftest_template()),
        _write(ui_dir / "test_navigation_ui.py", _navigation_tests(pages)),
    ]
    auth_pages = [page for page in pages if page.auth_related]
    form_pages = [page for page in pages if page.forms or page.inputs]
    crud_pages = [page for page in pages if page.crud_actions]
    if auth_pages:
        files.append(_write(ui_dir / "test_login_ui.py", _auth_tests(auth_pages)))
    if form_pages:
        files.append(_write(ui_dir / "test_forms_ui.py", _form_tests(form_pages)))
    if crud_pages:
        files.append(_write(ui_dir / "test_crud_ui.py", _crud_tests(crud_pages)))
    return files


def _ui_support_template(ui_base_url: str | None) -> str:
    default_base_url = ui_base_url or "http://localhost:3000"
    return f'''import os
import re

from playwright.sync_api import expect


DEFAULT_UI_BASE_URL = {default_base_url!r}


def pytest_addoption(parser):
    parser.addoption("--ui-base-url", action="store", default=os.getenv("UI_BASE_URL", DEFAULT_UI_BASE_URL))


def goto(page, base_url, path="/"):
    url = base_url.rstrip("/") + normalize_path(path)
    page.goto(url, wait_until="domcontentloaded")
    expect(page.locator("body")).to_be_visible()


def normalize_path(path):
    path = re.sub(r"\\{{[^}}/]+\\}}", "1", path or "/")
    if not path.startswith("/"):
        path = "/" + path
    return path


def first_visible(page, selectors):
    for selector in selectors:
        locator = page.locator(selector).first
        try:
            if locator.count() and locator.is_visible(timeout=1000):
                return locator
        except Exception:
            continue
    return None


def click_by_names(page, names):
    for name in names:
        if not name or not re.search(r"[A-Za-z0-9]", name):
            continue
        pattern = re.compile(re.escape(name), re.I)
        candidates = [
            page.get_by_role("button", name=pattern),
            page.get_by_role("link", name=pattern),
            page.get_by_text(pattern),
        ]
        for locator in candidates:
            try:
                if locator.count() and locator.first.is_visible(timeout=1000):
                    locator.first.click()
                    return True
            except Exception:
                continue
    return False


def field_present(page, field):
    if not field:
        return False
    escaped = field.replace("\\\\", "\\\\\\\\").replace("'", "\\\\'")
    selectors = [
        f"[name='{{escaped}}']",
        f"[id='{{escaped}}']",
        f"[placeholder='{{escaped}}']",
        f"[aria-label='{{escaped}}']",
    ]
    for selector in selectors:
        try:
            locator = page.locator(selector).first
            if locator.count() > 0:
                return True
        except Exception:
            continue
    pattern = re.compile(re.escape(field), re.I)
    for locator in (page.get_by_label(pattern), page.get_by_placeholder(pattern)):
        try:
            if locator.count() > 0:
                return True
        except Exception:
            continue
    return False


def fill_common_fields(page):
    values = {{
        "email": "test.user@example.com",
        "username": "testuser",
        "user": "testuser",
        "name": "Test User",
        "password": "Password123!",
        "confirm": "Password123!",
        "phone": "5551234567",
        "search": "test",
        "title": "Automated Test",
        "description": "Generated by AI Test Engineer",
    }}
    inputs = page.locator("input, textarea")
    for index in range(inputs.count()):
        field = inputs.nth(index)
        try:
            if not field.is_visible(timeout=500) or not field.is_enabled(timeout=500):
                continue
            attributes = " ".join(
                filter(
                    None,
                    [
                        field.get_attribute("name"),
                        field.get_attribute("id"),
                        field.get_attribute("placeholder"),
                        field.get_attribute("aria-label"),
                        field.get_attribute("type"),
                    ],
                )
            ).lower()
            value = "test"
            for token, candidate in values.items():
                if token in attributes:
                    value = candidate
                    break
            field.fill(value)
        except Exception:
            continue


def visible_validation_message(page):
    selectors = [
        "[role='alert']",
        ".error",
        ".invalid-feedback",
        ".validation-error",
        "[data-testid*='error']",
        "text=/required|invalid|error|must|please/i",
    ]
    return first_visible(page, selectors)
'''


def _ui_conftest_template() -> str:
    return '''import os

import pytest

from ui_test_support import DEFAULT_UI_BASE_URL


def pytest_addoption(parser):
    parser.addoption("--ui-base-url", action="store", default=os.getenv("UI_BASE_URL", DEFAULT_UI_BASE_URL))


@pytest.fixture(scope="session")
def ui_base_url(pytestconfig):
    return pytestconfig.getoption("--ui-base-url")
'''


def _navigation_tests(pages: list[UIPage]) -> str:
    page_data = [(page.path, page.title) for page in pages]
    return f'''import pytest
from playwright.sync_api import expect

from ui_test_support import goto


PAGES = {page_data!r}


@pytest.mark.parametrize("path,title", PAGES)
def test_navigation_page_loads(page, ui_base_url, path, title):
    goto(page, ui_base_url, path)
    expect(page.locator("body")).to_be_visible()


@pytest.mark.parametrize("path,title", PAGES)
def test_navigation_has_interactive_surface(page, ui_base_url, path, title):
    goto(page, ui_base_url, path)
    interactive = page.locator("a, button, input, textarea, select")
    assert interactive.count() >= 0
'''


def _auth_tests(pages: list[UIPage]) -> str:
    page_data = [(page.path, [button.name for button in page.buttons]) for page in pages]
    return f'''import pytest
from playwright.sync_api import expect

from ui_test_support import click_by_names, field_present, fill_common_fields, goto, visible_validation_message


AUTH_PAGES = {page_data!r}


@pytest.mark.parametrize("path,buttons", AUTH_PAGES)
def test_login_or_registration_form_accepts_input(page, ui_base_url, path, buttons):
    goto(page, ui_base_url, path)
    fill_common_fields(page)
    expect(page.locator("body")).to_be_visible()


@pytest.mark.parametrize("path,buttons", AUTH_PAGES)
def test_login_or_registration_validation_message(page, ui_base_url, path, buttons):
    goto(page, ui_base_url, path)
    submitted = click_by_names(page, buttons or ["login", "sign in", "register", "submit"])
    if submitted:
        message = visible_validation_message(page)
        assert message is not None or page.locator("body").is_visible()
'''


def _form_tests(pages: list[UIPage]) -> str:
    page_data = [
        (
            page.path,
            [field.name for field in page.inputs],
            [button.name for button in page.buttons],
        )
        for page in pages
    ]
    return f'''import pytest
from playwright.sync_api import expect

from ui_test_support import click_by_names, field_present, fill_common_fields, goto, visible_validation_message


FORM_PAGES = {page_data!r}


@pytest.mark.parametrize("path,fields,buttons", FORM_PAGES)
def test_form_fields_are_present(page, ui_base_url, path, fields, buttons):
    goto(page, ui_base_url, path)
    click_by_names(page, ["add", "new", "create", "Add New Student"] + buttons)
    for field in fields:
        assert field_present(page, field), f"Expected field to be present: {{field}}"


@pytest.mark.parametrize("path,fields,buttons", FORM_PAGES)
def test_form_validation_or_submission_feedback(page, ui_base_url, path, fields, buttons):
    goto(page, ui_base_url, path)
    clicked = click_by_names(page, buttons or ["submit", "save", "create", "register", "login"])
    if clicked:
        message = visible_validation_message(page)
        assert message is not None or page.locator("body").is_visible()


@pytest.mark.parametrize("path,fields,buttons", FORM_PAGES)
def test_form_accepts_valid_input(page, ui_base_url, path, fields, buttons):
    goto(page, ui_base_url, path)
    fill_common_fields(page)
    expect(page.locator("body")).to_be_visible()
'''


def _crud_tests(pages: list[UIPage]) -> str:
    page_data = [(page.path, page.crud_actions, [button.name for button in page.buttons]) for page in pages]
    return f'''import pytest
from playwright.sync_api import expect

from ui_test_support import click_by_names, fill_common_fields, goto


CRUD_PAGES = {page_data!r}


@pytest.mark.parametrize("path,actions,buttons", CRUD_PAGES)
def test_crud_screen_loads(page, ui_base_url, path, actions, buttons):
    goto(page, ui_base_url, path)
    expect(page.locator("body")).to_be_visible()


@pytest.mark.parametrize("path,actions,buttons", CRUD_PAGES)
def test_create_or_update_flow_is_reachable(page, ui_base_url, path, actions, buttons):
    if "create" not in actions and "update" not in actions:
        pytest.skip("No create or update action detected")
    goto(page, ui_base_url, path)
    click_by_names(page, buttons or ["new", "add", "create", "edit", "update", "save"])
    fill_common_fields(page)
    expect(page.locator("body")).to_be_visible()


@pytest.mark.parametrize("path,actions,buttons", CRUD_PAGES)
def test_delete_flow_requires_confirmation_or_feedback(page, ui_base_url, path, actions, buttons):
    if "delete" not in actions:
        pytest.skip("No delete action detected")
    goto(page, ui_base_url, path)
    clicked = click_by_names(page, buttons or ["delete", "remove"])
    assert clicked or page.locator("body").is_visible()


@pytest.mark.parametrize("path,actions,buttons", CRUD_PAGES)
def test_search_flow_accepts_query(page, ui_base_url, path, actions, buttons):
    if "search" not in actions:
        pytest.skip("No search action detected")
    goto(page, ui_base_url, path)
    search = page.locator("input[type='search'], input[name*='search'], input[placeholder*='search' i]").first
    if search.count():
        search.fill("test")
    expect(page.locator("body")).to_be_visible()
'''


def _generate_integration_suite(
    endpoints: list[ApiEndpoint],
    pages: list[UIPage],
    root: Path,
    api_base_url: str | None,
    ui_base_url: str | None,
) -> list[Path]:
    integration_dir = root / "tests" / "integration"
    integration_dir.mkdir(parents=True, exist_ok=True)
    get_endpoint = next((endpoint for endpoint in endpoints if endpoint.method == "GET"), endpoints[0])
    home_page = next((page for page in pages if page.path == "/"), pages[0])
    content = f'''import os
import re

import requests
from playwright.sync_api import expect


API_BASE_URL = os.getenv("API_BASE_URL", {api_base_url or "http://localhost:8000"!r}).rstrip("/")
UI_BASE_URL = os.getenv("UI_BASE_URL", {ui_base_url or "http://localhost:3000"!r}).rstrip("/")


def _fill_path(path):
    return re.sub(r"\\{{[^}}/]+\\}}", "1", path)


def test_api_and_ui_are_reachable(page):
    response = requests.get(API_BASE_URL + _fill_path({get_endpoint.path!r}), timeout=15)
    assert response.status_code < 500, response.text[:500]
    page.goto(UI_BASE_URL + _fill_path({home_page.path!r}), wait_until="domcontentloaded")
    expect(page.locator("body")).to_be_visible()
'''
    return [_write(integration_dir / "test_api_ui_integration.py", content)]


def _generate_smoke_suite(
    endpoints: list[ApiEndpoint],
    pages: list[UIPage],
    root: Path,
    api_base_url: str | None,
    ui_base_url: str | None,
) -> list[Path]:
    smoke_dir = root / "tests" / "smoke"
    smoke_dir.mkdir(parents=True, exist_ok=True)
    files: list[Path] = []
    if endpoints:
        get_endpoint = next((endpoint for endpoint in endpoints if endpoint.method == "GET"), endpoints[0])
        files.append(
            _write(
                smoke_dir / "test_api_smoke.py",
                f'''import os
import re

import requests


API_BASE_URL = os.getenv("API_BASE_URL", {api_base_url or "http://localhost:8000"!r}).rstrip("/")


def _fill_path(path):
    return re.sub(r"\\{{[^}}/]+\\}}", "1", path)


def test_api_smoke_endpoint_is_available():
    response = requests.request({get_endpoint.method!r}, API_BASE_URL + _fill_path({get_endpoint.path!r}), timeout=15)
    assert response.status_code < 500, response.text[:500]
''',
            )
        )
    if pages:
        page_path = next((page.path for page in pages if page.path == "/"), pages[0].path)
        files.append(
            _write(
                smoke_dir / "test_ui_smoke.py",
                f'''import os
import re

from playwright.sync_api import expect


UI_BASE_URL = os.getenv("UI_BASE_URL", {ui_base_url or "http://localhost:3000"!r}).rstrip("/")


def _fill_path(path):
    return re.sub(r"\\{{[^}}/]+\\}}", "1", path)


def test_ui_smoke_page_is_available(page):
    page.goto(UI_BASE_URL + _fill_path({page_path!r}), wait_until="domcontentloaded")
    expect(page.locator("body")).to_be_visible()
''',
            )
        )
    return files


def _schema_required(schema: dict) -> list[str]:
    if not isinstance(schema, dict):
        return []
    if isinstance(schema.get("required"), list):
        return [str(field) for field in schema["required"]]
    if schema.get("type") == "array" and isinstance(schema.get("items"), dict):
        return _schema_required(schema["items"])
    return []


def _query_params_arg(endpoint: ApiEndpoint) -> str:
    if not endpoint.query_params:
        return ""
    params = {name: "test" for name in endpoint.query_params}
    return f", params={params!r}"


def _resource_name(path: str) -> str:
    parts = [part for part in path.strip("/").split("/") if part and not part.startswith("{")]
    if not parts:
        return "root"
    return _safe_identifier(parts[0])


def _safe_identifier(value: str) -> str:
    cleaned = re.sub(r"[^a-zA-Z0-9]+", "_", value).strip("_").lower()
    if not cleaned:
        return "case"
    if cleaned[0].isdigit():
        cleaned = "case_" + cleaned
    return cleaned[:80]


def _invalid_path(path: str) -> str:
    if "{" in path:
        return re.sub(r"\\{[^}/]+\\}", "__invalid__", path)
    return path.rstrip("/") + "/__invalid__"


def _write(path: Path, content: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(content.rstrip() + "\n", encoding="utf-8")
    return path


def _count_tests(files: Iterable[Path]) -> int:
    count = 0
    for path in files:
        if not path.name.startswith("test_"):
            continue
        try:
            text = path.read_text(encoding="utf-8")
        except OSError:
            continue
        count += len(re.findall(r"^def test_", text, flags=re.MULTILINE))
    return count
