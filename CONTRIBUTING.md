# Contributing to Clinic Desk

Start with [local setup](README.md#run-locally), the [working agreement](AGENTS.md) and the [task queue](docs/TASKS.md). Use synthetic data in development, tests and screenshots.

## Change process

1. Create a short-lived branch from an up-to-date `main`. Identify the requirement and acceptance case. Update the numbered spec before changing behavior.
2. Keep the change scoped. Review branch isolation, role denials, transaction order, retries and migration safety. Document changed decisions in [the decision record](docs/DECISIONS.md).
3. Run relevant checks below and record the result, environment and untested cases. Keep evidence free of credentials and patient data.
4. Review `git diff --cached --check` and the staged diff. Use focused commits such as `fix(queue): keep the selected visit visible after check-in`.
5. Open a pull request with the behavior change, test results and rollback plan. Request independent review before advancing. See [completion criteria](docs/DEFINITION_OF_DONE.md).

## Local verification

Run in PowerShell from the repository root with dependencies installed. The [CI workflow](.github/workflows/ci.yml) defines the complete Linux checks.

```powershell
Push-Location backend
.venv/Scripts/ruff.exe check app tests migrations scripts
.venv/Scripts/mypy.exe app
.venv/Scripts/python.exe -m pytest tests/unit
Pop-Location

Push-Location frontend
npm.cmd run typecheck
npm.cmd run lint
npm.cmd run test:scope
npm.cmd run build
npx.cmd playwright install chromium
npm.cmd run test:e2e
Pop-Location
```

Playwright reuses the local frontend if it is running. Live authentication cases require the separate [live verification procedure](docs/LOCAL_DEVELOPMENT.md#live-verification). For PostgreSQL booking races, use `./scripts/test-booking.ps1`. The full backend suite requires the disposable test database and restricted roles configured in CI. Never run migration rollback drills against a populated database.

## API changes

From `backend/`, run `.venv/Scripts/python.exe -m scripts.export_openapi`, then `.venv/Scripts/python.exe -m pytest tests/unit/test_openapi_contract.py`. Review [the snapshot](contracts/openapi.json) and [generated types](frontend/lib/api/generated/types.ts) in the same change. Update [API guidance](docs/API.md) and add tests for authorized and forbidden requests.
