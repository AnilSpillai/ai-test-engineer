from __future__ import annotations

import json
from dataclasses import asdict
from pathlib import Path
from typing import Any

from .models import FinalReport, TestRunResult


def write_reports(report: FinalReport) -> tuple[Path, Path, Path]:
    root = report.generated.root
    root.mkdir(parents=True, exist_ok=True)
    markdown = root / "final_report.md"
    json_path = root / "final_report.json"
    dashboard = root / "dashboard.html"
    markdown.write_text(render_markdown_report(report), encoding="utf-8")
    json_path.write_text(json.dumps(report_to_dict(report), indent=2, default=str), encoding="utf-8")
    dashboard.write_text(render_dashboard(report), encoding="utf-8")
    return markdown, json_path, dashboard


def report_to_dict(report: FinalReport) -> dict[str, Any]:
    return {
        "repository": report.discovery.tech_profile.repository,
        "repo_path": str(report.discovery.repo_path),
        "technologies": asdict(report.discovery.tech_profile),
        "api_endpoints_detected": len(report.discovery.endpoints),
        "ui_pages_detected": len(report.discovery.pages),
        "api_test_cases_generated": report.generated.api_test_cases,
        "ui_test_cases_generated": report.generated.ui_test_cases,
        "integration_test_cases_generated": report.generated.integration_test_cases,
        "smoke_test_cases_generated": report.generated.smoke_test_cases,
        "api_tests_passed": report.api_passed,
        "api_tests_failed": report.api_failed,
        "ui_tests_passed": report.ui_passed,
        "ui_tests_failed": report.ui_failed,
        "self_healed_tests": report.heal_result.count,
        "current_status": report.current_status,
        "final_pass_percentage": report.final_pass_percentage,
        "failed_api_tests": _failed_tests(report.retry_api_result or report.api_result),
        "failed_ui_tests": _failed_tests(report.retry_ui_result or report.ui_result),
        "fixes_applied": report.heal_result.fixes,
        "retry_statistics": {
            "api": _result_summary(report.retry_api_result),
            "ui": _result_summary(report.retry_ui_result),
        },
    }


def render_markdown_report(report: FinalReport) -> str:
    data = report_to_dict(report)
    failed_api = data["failed_api_tests"] or ["None"]
    failed_ui = data["failed_ui_tests"] or ["None"]
    fixes = data["fixes_applied"] or ["None"]
    tech = report.discovery.tech_profile
    return f"""# AI Test Engineer Final Report

Repository: {data["repository"]}

Current Status: {data["current_status"]}

## Repository Analysis

- Frontend Technology: {_join(tech.frontend)}
- Backend Technology: {_join(tech.backend)}
- Database Technology: {_join(tech.database)}
- Available APIs: {data["api_endpoints_detected"]}
- UI Pages and Components: {data["ui_pages_detected"]}

## API Testing Summary

- API Test Cases Generated: {data["api_test_cases_generated"]}
- API Tests Passed: {data["api_tests_passed"]}
- API Tests Failed: {data["api_tests_failed"]}

## UI Testing Summary

- UI Test Cases Generated: {data["ui_test_cases_generated"]}
- UI Tests Passed: {data["ui_tests_passed"]}
- UI Tests Failed: {data["ui_tests_failed"]}

## Integration And Smoke Summary

- Integration Test Cases Generated: {data["integration_test_cases_generated"]}
- Smoke Test Cases Generated: {data["smoke_test_cases_generated"]}

## Failed API Tests

{_bullet_list(failed_api)}

## Failed UI Tests

{_bullet_list(failed_ui)}

## Fixes Applied

{_bullet_list(fixes)}

## Retry Statistics

- API Retry: {_format_retry(data["retry_statistics"]["api"])}
- UI Retry: {_format_retry(data["retry_statistics"]["ui"])}

## Final Pass Percentage

{data["final_pass_percentage"]}%
"""


def render_dashboard(report: FinalReport) -> str:
    data = report_to_dict(report)
    cards = [
        ("Repository", data["repository"]),
        ("API Test Cases Generated", data["api_test_cases_generated"]),
        ("UI Test Cases Generated", data["ui_test_cases_generated"]),
        ("API Tests Passed", data["api_tests_passed"]),
        ("API Tests Failed", data["api_tests_failed"]),
        ("UI Tests Passed", data["ui_tests_passed"]),
        ("UI Tests Failed", data["ui_tests_failed"]),
        ("Self-Healed Tests", data["self_healed_tests"]),
        ("Current Status", data["current_status"]),
        ("Final Pass Percentage", f'{data["final_pass_percentage"]}%'),
    ]
    card_html = "\n".join(f"<section><span>{label}</span><strong>{value}</strong></section>" for label, value in cards)
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <title>AI Test Engineer Dashboard</title>
  <style>
    :root {{
      color-scheme: light;
      --bg: #f6f7f9;
      --panel: #ffffff;
      --text: #17202a;
      --muted: #5d6978;
      --line: #d9dee6;
      --good: #1b7f4c;
      --bad: #b42318;
      --accent: #0f5e9c;
    }}
    body {{
      margin: 0;
      font-family: Arial, Helvetica, sans-serif;
      background: var(--bg);
      color: var(--text);
    }}
    main {{
      max-width: 1180px;
      margin: 0 auto;
      padding: 32px 20px;
    }}
    h1 {{
      margin: 0 0 6px;
      font-size: 28px;
    }}
    p {{
      margin: 0 0 24px;
      color: var(--muted);
    }}
    .grid {{
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(210px, 1fr));
      gap: 12px;
    }}
    section {{
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 16px;
      min-height: 82px;
      display: flex;
      flex-direction: column;
      justify-content: space-between;
    }}
    span {{
      color: var(--muted);
      font-size: 13px;
    }}
    strong {{
      font-size: 24px;
      line-height: 1.2;
      overflow-wrap: anywhere;
    }}
    .summary {{
      margin-top: 20px;
      display: grid;
      grid-template-columns: repeat(auto-fit, minmax(280px, 1fr));
      gap: 12px;
    }}
    pre {{
      white-space: pre-wrap;
      word-break: break-word;
      background: var(--panel);
      border: 1px solid var(--line);
      border-radius: 8px;
      padding: 16px;
      margin: 0;
      min-height: 120px;
    }}
  </style>
</head>
<body>
  <main>
    <h1>AI Test Engineer Dashboard</h1>
    <p>Autonomous API and UI test generation, execution, healing, and reporting.</p>
    <div class="grid">
      {card_html}
    </div>
    <div class="summary">
      <pre>Failed API Tests
{_plain_list(data["failed_api_tests"])}</pre>
      <pre>Failed UI Tests
{_plain_list(data["failed_ui_tests"])}</pre>
      <pre>Fixes Applied
{_plain_list(data["fixes_applied"])}</pre>
    </div>
  </main>
</body>
</html>
"""


def _join(values: list[str]) -> str:
    return ", ".join(values) if values else "Not detected"


def _failed_tests(result: TestRunResult | None) -> list[str]:
    if not result:
        return []
    return result.failed_tests


def _result_summary(result: TestRunResult | None) -> dict[str, Any] | None:
    if not result:
        return None
    return {
        "passed": result.passed,
        "failed": result.failed,
        "errors": result.errors,
        "skipped": result.skipped,
        "returncode": result.returncode,
        "duration_seconds": result.duration_seconds,
    }


def _format_retry(value: dict[str, Any] | None) -> str:
    if not value:
        return "Not run"
    return f'passed={value["passed"]}, failed={value["failed"]}, errors={value["errors"]}, skipped={value["skipped"]}'


def _bullet_list(values: list[str]) -> str:
    return "\n".join(f"- {value}" for value in values)


def _plain_list(values: list[str]) -> str:
    if not values:
        return "None"
    return "\n".join(values)
