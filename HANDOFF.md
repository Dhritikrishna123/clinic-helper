# Resume here

**Current state** · Git on `main`. [M0-01](TASKS.md) and [M0-02](TASKS.md) are **DONE** (docs). [M0-03](TASKS.md) is **BLOCKED**: backend scaffold (`backend/`, `infra/compose.yml`, `infra/postgres/init-roles.sql`), isolated Python 3.12 venv + `backend/requirements.lock`, `ruff` (pass), `mypy --strict` (pass), and unit health tests (`3 passed`) are complete, but live disposable PostgreSQL verification could not run because neither Docker nor PostgreSQL is installed locally.

**Next task** · Unblock **M0-03** in [TASKS](TASKS.md) by installing/starting PostgreSQL 16 (or Docker Desktop for `infra/compose.yml` `postgres_test`), then run `TEST_DATABASE_URL=postgresql+psycopg://clinic_app:local_dev_only@127.0.0.1:5433/clinic_test .\.venv\Scripts\pytest.exe -m integration` from `backend/`. Once green, mark `M0-03` `DONE` and proceed to `M0-04`.

## Start a session

1. Read [AGENTS](AGENTS.md), [README](README.md), [CONTEXT](CONTEXT.md), [decisions](docs/DECISIONS.md) and the current [evidence log](IMPLEMENTATION.md).
2. Check the working tree for local changes. If this note is stale, reconcile it with actual files and test evidence. Preserve the user's edits.
3. Read only the relevant task row, detailed brief and linked contract sections. Apply [completion criteria](DEFINITION_OF_DONE.md). For coding tasks also use [standards](CODING_STANDARDS.md) and [layout](PROJECT_STRUCTURE.md).
4. Complete the selected task, verify it and leave a concise update. If blocked, document the exact dependency and work that remains. Never invent passing results.

## Pending choices

OIDC provider and exact tooling versions remain undecided. Public checkout and live payments are disabled. Deployment, real patient use and MedNearby changes are outside this assignment. Detailed public hold cases exist solely to protect future compatibility.

## Copyable agent prompt

> Open HANDOFF.md and follow its reading order. Work on the next eligible task in TASKS.md only. Follow the referenced contracts and DEFINITION_OF_DONE.md. Report actual evidence, unresolved issues and the next task. Update the task status, evidence log and handoff before stopping.

## End-of-session update

Replace the current state and next task above with verified facts. Include any unfinished file, failing test, dependency or decision another agent needs. Keep historical evidence in IMPLEMENTATION.md. Keep this handoff short.