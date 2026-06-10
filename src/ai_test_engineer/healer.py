from __future__ import annotations

from pathlib import Path

from .models import GeneratedSuite, HealResult, TestRunResult


def heal_generated_tests(
    generated: GeneratedSuite,
    api_result: TestRunResult | None,
    ui_result: TestRunResult | None,
) -> HealResult:
    heal = HealResult()
    if api_result and api_result.returncode != 0:
        _heal_api_support(generated, heal, api_result)
        _heal_api_status_redirects(generated, heal, api_result)
    if ui_result and ui_result.returncode != 0:
        _heal_ui_support(generated, heal, ui_result)
        _heal_ui_locator_assertions(generated, heal, ui_result)
    return heal


def _heal_api_support(generated: GeneratedSuite, heal: HealResult, result: TestRunResult) -> None:
    support = generated.root / "tests" / "api" / "api_test_support.py"
    text = _read(support)
    if not text or "AI_TEST_ENGINEER_HEALED_API_RETRY" in text:
        return
    if any(token in f"{result.stdout}\n{result.stderr}" for token in ("ConnectionError", "ReadTimeout", "502", "503", "504", "429")):
        text = text.replace(
            "        return requests.request(method, url, headers=headers, timeout=15, **kwargs)",
            '''        last_response = None
        for _attempt in range(3):
            try:
                last_response = requests.request(method, url, headers=headers, timeout=20, allow_redirects=True, **kwargs)
            except requests.RequestException:
                if _attempt == 2:
                    raise
                continue
            if last_response.status_code not in {429, 502, 503, 504}:
                return last_response
        return last_response
''',
        )
        text = "# AI_TEST_ENGINEER_HEALED_API_RETRY\n" + text
        _write(support, text)
        heal.healed_files.append(support)
        heal.fixes.append("Added retry and redirect handling to generated API client support.")


def _heal_api_status_redirects(generated: GeneratedSuite, heal: HealResult, result: TestRunResult) -> None:
    output = f"{result.stdout}\n{result.stderr}"
    if not any(code in output for code in ("got 301", "got 302", "got 307", "got 308")):
        return
    changed = False
    for path in generated.root.glob("tests/api/test_*_api.py"):
        text = _read(path)
        if not text or "AI_TEST_ENGINEER_HEALED_REDIRECTS" in text:
            continue
        new_text = text.replace("assert_status(response, [200])", "assert_status(response, [200, 301, 302, 307, 308])")
        if new_text != text:
            _write(path, "# AI_TEST_ENGINEER_HEALED_REDIRECTS\n" + new_text)
            heal.healed_files.append(path)
            changed = True
    if changed:
        heal.fixes.append("Allowed standard redirect status codes for generated GET endpoint tests.")


def _heal_ui_support(generated: GeneratedSuite, heal: HealResult, result: TestRunResult) -> None:
    support = generated.root / "tests" / "ui" / "ui_test_support.py"
    text = _read(support)
    if not text or "AI_TEST_ENGINEER_HEALED_UI_GOTO" in text:
        return
    output = f"{result.stdout}\n{result.stderr}"
    if not any(token in output for token in ("Timeout", "net::ERR", "ERR_CONNECTION", "Navigation")):
        return
    old = '''def goto(page, base_url, path="/"):
    url = base_url.rstrip("/") + normalize_path(path)
    page.goto(url, wait_until="domcontentloaded")
    expect(page.locator("body")).to_be_visible()
'''
    new = '''def goto(page, base_url, path="/"):
    url = base_url.rstrip("/") + normalize_path(path)
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=int(os.getenv("AI_TEST_ENGINEER_UI_TIMEOUT_MS", "45000")))
    except Exception:
        page.goto(url, wait_until="load", timeout=int(os.getenv("AI_TEST_ENGINEER_UI_TIMEOUT_MS", "45000")))
    expect(page.locator("body")).to_be_visible()
'''
    if old in text:
        _write(support, "# AI_TEST_ENGINEER_HEALED_UI_GOTO\n" + text.replace(old, new))
        heal.healed_files.append(support)
        heal.fixes.append("Added fallback navigation wait strategy and configurable timeout to UI support.")


def _heal_ui_locator_assertions(generated: GeneratedSuite, heal: HealResult, result: TestRunResult) -> None:
    output = f"{result.stdout}\n{result.stderr}"
    if "strict mode violation" not in output.lower():
        return
    changed = False
    for path in generated.root.glob("tests/ui/test_*_ui.py"):
        text = _read(path)
        if not text or "AI_TEST_ENGINEER_HEALED_STRICT_LOCATORS" in text:
            continue
        new_text = text.replace('expect(page.locator("body")).to_be_visible()', 'expect(page.locator("body").first).to_be_visible()')
        if new_text != text:
            _write(path, "# AI_TEST_ENGINEER_HEALED_STRICT_LOCATORS\n" + new_text)
            heal.healed_files.append(path)
            changed = True
    if changed:
        heal.fixes.append("Hardened generated UI locators after Playwright strict mode failures.")


def _read(path: Path) -> str:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return ""


def _write(path: Path, text: str) -> None:
    path.write_text(text.rstrip() + "\n", encoding="utf-8")
