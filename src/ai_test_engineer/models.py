from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any


HTTP_METHODS = {"GET", "POST", "PUT", "PATCH", "DELETE"}


@dataclass(slots=True)
class TechProfile:
    repository: str
    frontend: list[str] = field(default_factory=list)
    backend: list[str] = field(default_factory=list)
    database: list[str] = field(default_factory=list)
    package_managers: list[str] = field(default_factory=list)
    test_frameworks: list[str] = field(default_factory=list)


@dataclass(slots=True)
class ApiEndpoint:
    method: str
    path: str
    name: str
    source: str
    file: str | None = None
    line: int | None = None
    tags: list[str] = field(default_factory=list)
    request_schema: dict[str, Any] = field(default_factory=dict)
    response_schema: dict[str, Any] = field(default_factory=dict)
    required_fields: list[str] = field(default_factory=list)
    path_params: list[str] = field(default_factory=list)
    query_params: list[str] = field(default_factory=list)
    requires_auth: bool = False

    @property
    def is_mutating(self) -> bool:
        return self.method.upper() in {"POST", "PUT", "PATCH", "DELETE"}


@dataclass(slots=True)
class UIElement:
    kind: str
    name: str
    selector_hint: str
    required: bool = False


@dataclass(slots=True)
class UIPage:
    path: str
    file: str
    framework: str
    title: str
    forms: list[UIElement] = field(default_factory=list)
    buttons: list[UIElement] = field(default_factory=list)
    links: list[UIElement] = field(default_factory=list)
    inputs: list[UIElement] = field(default_factory=list)
    crud_actions: list[str] = field(default_factory=list)
    auth_related: bool = False


@dataclass(slots=True)
class DiscoveryResult:
    repo_path: Path
    tech_profile: TechProfile
    endpoints: list[ApiEndpoint] = field(default_factory=list)
    pages: list[UIPage] = field(default_factory=list)


@dataclass(slots=True)
class GeneratedSuite:
    root: Path
    api_files: list[Path] = field(default_factory=list)
    ui_files: list[Path] = field(default_factory=list)
    integration_files: list[Path] = field(default_factory=list)
    smoke_files: list[Path] = field(default_factory=list)
    api_test_cases: int = 0
    ui_test_cases: int = 0
    integration_test_cases: int = 0
    smoke_test_cases: int = 0


@dataclass(slots=True)
class TestRunResult:
    suite: str
    command: list[str]
    returncode: int
    stdout: str
    stderr: str
    passed: int = 0
    failed: int = 0
    skipped: int = 0
    errors: int = 0
    duration_seconds: float = 0.0
    failed_tests: list[str] = field(default_factory=list)


@dataclass(slots=True)
class HealResult:
    healed_files: list[Path] = field(default_factory=list)
    fixes: list[str] = field(default_factory=list)

    @property
    def count(self) -> int:
        return len(self.fixes)


@dataclass(slots=True)
class FinalReport:
    discovery: DiscoveryResult
    generated: GeneratedSuite
    api_result: TestRunResult | None = None
    ui_result: TestRunResult | None = None
    retry_api_result: TestRunResult | None = None
    retry_ui_result: TestRunResult | None = None
    heal_result: HealResult = field(default_factory=HealResult)
    current_status: str = "Not started"

    @property
    def api_passed(self) -> int:
        result = self.retry_api_result or self.api_result
        return result.passed if result else 0

    @property
    def api_failed(self) -> int:
        result = self.retry_api_result or self.api_result
        return result.failed + result.errors if result else 0

    @property
    def ui_passed(self) -> int:
        result = self.retry_ui_result or self.ui_result
        return result.passed if result else 0

    @property
    def ui_failed(self) -> int:
        result = self.retry_ui_result or self.ui_result
        return result.failed + result.errors if result else 0

    @property
    def final_pass_percentage(self) -> float:
        passed = self.api_passed + self.ui_passed
        failed = self.api_failed + self.ui_failed
        total = passed + failed
        if total == 0:
            return 0.0
        return round((passed / total) * 100, 2)
