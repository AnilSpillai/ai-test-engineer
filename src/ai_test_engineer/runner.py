from __future__ import annotations

import os
import re
import subprocess
import sys
import time
from pathlib import Path

from .models import GeneratedSuite, TestRunResult


def run_api_suite(generated: GeneratedSuite, api_base_url: str | None = None) -> TestRunResult | None:
    api_dir = generated.root / "tests" / "api"
    smoke_api = generated.root / "tests" / "smoke" / "test_api_smoke.py"
    targets = [path for path in (api_dir, smoke_api) if path.exists()]
    if not targets:
        return None
    args = []
    if api_base_url:
        args.extend(["--api-base-url", api_base_url])
    return run_pytest("api", generated.root, targets, args)


def run_ui_suite(generated: GeneratedSuite, ui_base_url: str | None = None) -> TestRunResult | None:
    ui_dir = generated.root / "tests" / "ui"
    smoke_ui = generated.root / "tests" / "smoke" / "test_ui_smoke.py"
    targets = [path for path in (ui_dir, smoke_ui) if path.exists()]
    if not targets:
        return None
    args = []
    if ui_base_url:
        args.extend(["--ui-base-url", ui_base_url])
    return run_pytest("ui", generated.root, targets, args)


def run_pytest(suite: str, cwd: Path, targets: list[Path], extra_args: list[str] | None = None) -> TestRunResult:
    relative_targets = [str(path.relative_to(cwd)) if _is_relative_to(path, cwd) else str(path) for path in targets]
    command = [sys.executable, "-m", "pytest", "-q", "--tb=short", *relative_targets, *(extra_args or [])]
    env = os.environ.copy()
    env.setdefault("PYTHONUTF8", "1")
    start = time.perf_counter()
    completed = subprocess.run(command, cwd=cwd, env=env, capture_output=True, text=True)
    duration = time.perf_counter() - start
    result = TestRunResult(
        suite=suite,
        command=command,
        returncode=completed.returncode,
        stdout=completed.stdout,
        stderr=completed.stderr,
        duration_seconds=round(duration, 2),
    )
    _populate_counts(result)
    return result


def _populate_counts(result: TestRunResult) -> None:
    output = f"{result.stdout}\n{result.stderr}"
    summary_lines = [line for line in output.splitlines() if re.search(r"\b(passed|failed|skipped|error|errors)\b", line)]
    summary = summary_lines[-1] if summary_lines else output
    result.passed = _count_summary(summary, "passed")
    result.failed = _count_summary(summary, "failed")
    result.skipped = _count_summary(summary, "skipped")
    result.errors = _count_summary(summary, "error") + _count_summary(summary, "errors")
    failed: list[str] = []
    for line in output.splitlines():
        match = re.match(r"FAILED\s+(?P<test>\S+)", line.strip())
        if match:
            failed.append(match.group("test"))
        error_match = re.match(r"ERROR\s+(?P<test>\S+)", line.strip())
        if error_match:
            failed.append(error_match.group("test"))
    if result.returncode != 0 and result.passed + result.failed + result.skipped + result.errors == 0:
        result.errors = 1
        failed.append(f"{result.suite} suite execution failed before tests were collected")
    result.failed_tests = list(dict.fromkeys(failed))


def _count_summary(summary: str, word: str) -> int:
    total = 0
    for match in re.finditer(rf"(\d+)\s+{re.escape(word)}\b", summary):
        total += int(match.group(1))
    return total


def _is_relative_to(path: Path, parent: Path) -> bool:
    try:
        path.relative_to(parent)
        return True
    except ValueError:
        return False
