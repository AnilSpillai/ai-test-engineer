from __future__ import annotations

import argparse
import json
from pathlib import Path

from .analyzer import analyze_repository
from .generator import generate_suites
from .healer import heal_generated_tests
from .models import FinalReport
from .reporter import report_to_dict, write_reports
from .runner import run_api_suite, run_ui_suite


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "discover":
        discovery = analyze_repository(Path(args.repo), max_files=args.max_files)
        print(json.dumps(_discovery_summary(discovery), indent=2, default=str))
        return 0
    if args.command == "generate":
        discovery = analyze_repository(Path(args.repo), max_files=args.max_files)
        generated = generate_suites(discovery, _output(args), args.api_base_url, args.ui_base_url)
        report = FinalReport(discovery=discovery, generated=generated, current_status="Generated test suites")
        write_reports(report)
        print(json.dumps(report_to_dict(report), indent=2, default=str))
        return 0
    if args.command == "run":
        return run_agent(args)
    parser.print_help()
    return 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Generate, execute, heal, and report API/UI automation suites.")
    subparsers = parser.add_subparsers(dest="command")

    discover = subparsers.add_parser("discover", help="Analyze repository technologies, APIs, and UI pages.")
    _common_args(discover)

    generate = subparsers.add_parser("generate", help="Generate tests without executing them.")
    _common_args(generate)
    generate.add_argument("--api-base-url", default=None)
    generate.add_argument("--ui-base-url", default=None)

    run = subparsers.add_parser("run", help="Run the full AI Test Engineer flow.")
    _common_args(run)
    run.add_argument("--api-base-url", default=None)
    run.add_argument("--ui-base-url", default=None)
    run.add_argument("--no-execute", action="store_true", help="Generate and report without running tests.")
    run.add_argument("--no-heal", action="store_true", help="Do not mutate generated tests after failures.")
    return parser


def _common_args(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--repo", default=".", help="Target repository to inspect.")
    parser.add_argument("--output", default=None, help="Output directory for generated suites and reports.")
    parser.add_argument("--max-files", type=int, default=8000, help="Maximum repository files to inspect.")


def run_agent(args: argparse.Namespace) -> int:
    discovery = analyze_repository(Path(args.repo), max_files=args.max_files)
    generated = generate_suites(discovery, _output(args), args.api_base_url, args.ui_base_url)
    report = FinalReport(discovery=discovery, generated=generated, current_status="Generated API and UI test suites")

    if args.no_execute:
        report.current_status = "Generated test suites"
        write_reports(report)
        print(json.dumps(report_to_dict(report), indent=2, default=str))
        return 0

    report.current_status = "Executing API test suite"
    report.api_result = run_api_suite(generated, args.api_base_url)
    report.current_status = "Executing UI test suite"
    report.ui_result = run_ui_suite(generated, args.ui_base_url)

    failures_detected = _has_failures(report.api_result) or _has_failures(report.ui_result)
    if failures_detected and not args.no_heal:
        report.current_status = "Analyzing failures and self-healing generated tests"
        report.heal_result = heal_generated_tests(generated, report.api_result, report.ui_result)
        if report.heal_result.count:
            report.current_status = "Re-running failed tests"
            if _has_failures(report.api_result):
                report.retry_api_result = run_api_suite(generated, args.api_base_url)
            if _has_failures(report.ui_result):
                report.retry_ui_result = run_ui_suite(generated, args.ui_base_url)
        else:
            report.current_status = "Failures analyzed; no safe self-heal was applicable"
    else:
        report.current_status = "Completed"

    if report.current_status == "Re-running failed tests":
        report.current_status = "Completed after retry"

    write_reports(report)
    print(json.dumps(report_to_dict(report), indent=2, default=str))
    return 1 if report.api_failed or report.ui_failed else 0


def _output(args: argparse.Namespace) -> Path | None:
    return Path(args.output).resolve() if args.output else None


def _has_failures(result) -> bool:
    return bool(result and result.returncode != 0)


def _discovery_summary(discovery) -> dict:
    return {
        "repository": discovery.tech_profile.repository,
        "repo_path": str(discovery.repo_path),
        "frontend": discovery.tech_profile.frontend,
        "backend": discovery.tech_profile.backend,
        "database": discovery.tech_profile.database,
        "package_managers": discovery.tech_profile.package_managers,
        "test_frameworks": discovery.tech_profile.test_frameworks,
        "api_endpoints": [
            {
                "method": endpoint.method,
                "path": endpoint.path,
                "source": endpoint.source,
                "file": endpoint.file,
                "line": endpoint.line,
                "requires_auth": endpoint.requires_auth,
            }
            for endpoint in discovery.endpoints
        ],
        "ui_pages": [
            {
                "path": page.path,
                "file": page.file,
                "framework": page.framework,
                "forms": len(page.forms),
                "buttons": [button.name for button in page.buttons],
                "crud_actions": page.crud_actions,
            }
            for page in discovery.pages
        ],
    }


if __name__ == "__main__":
    raise SystemExit(main())
