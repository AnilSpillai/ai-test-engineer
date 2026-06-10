# AI Test Engineer

AI Test Engineer is a repository-aware automation generator. It inspects a target
project, detects frontend, backend, database, API routes, UI pages, forms,
buttons, and CRUD screens, then generates PyTest API tests and Playwright UI
tests.

The generated suite includes:

- API test cases
- UI test cases
- Integration test cases
- Smoke test cases
- Failure analysis
- Lightweight test self-healing
- Retry reporting
- Markdown, JSON, and HTML dashboard reports

## Quick Start

Install the package in editable mode:

```powershell
python -m pip install -e .[ui]
python -m playwright install
```

Generate and run tests for a repository:

```powershell
ai-test-engineer run --repo C:\path\to\sample-project --api-base-url http://localhost:8000 --ui-base-url http://localhost:3000
```

Generate without executing:

```powershell
ai-test-engineer run --repo C:\path\to\sample-project --no-execute
```

Generated artifacts are placed in:

```text
<repo>/.ai-test-engineer/
```

## Execution Flow

1. Generate API test cases
2. Generate UI test cases
3. Execute API test suite
4. Execute UI test suite
5. Analyze failures
6. Self-heal generated test scripts
7. Re-run failed tests

## Reports

Each run writes:

- `.ai-test-engineer/final_report.md`
- `.ai-test-engineer/final_report.json`
- `.ai-test-engineer/dashboard.html`

The dashboard includes metrics such as generated API/UI tests, pass/fail counts,
self-healed tests, current status, retry statistics, and final pass percentage.
