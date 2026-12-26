# Delivery plan

Status at revision 0.3 · Documentation only. Apply the [engineering test gates](docs/TEST_STRATEGY.md) alongside each milestone. Every development milestone below is pending. No deployment or application tests have run.

| Stage | Deliverable | Exit evidence |
|---|---|---|
| M0 | Standalone repository foundations, UI parity inventory, identity provider choice, local PostgreSQL, initial migrations, OpenAPI conventions and CI | Fresh install, migration rehearsal, typed client check, visual comparison of reference controls and negative authentication tests |
| M1 | P01–P03 · Provisioning, branch isolation, practitioner verification, schedules and patient lookup | Complete missing API contracts first. A01–A05 plus branch isolation against real PostgreSQL |
| M2 | P04, P07 · Atomic desk booking and retries | A06–A09, A15 with real concurrent transactions and network retries |
| M3 | P05 · Doctor list and desk queue | A10–A13, A16 and design review across viewports |
| M4 | P06 · Collection ledger, reversal and reporting | A14, access matrix regression, local-day reconciliation and owner review |
| M5 | Pilot readiness | All A01–A16, restore drill, privacy review, usability timing and documented rollout and rollback |
| Later | Branded public booking, extended OPD and optional MedNearby integration | Separate numbered specs, acceptance cases and decision revisions before implementation |

## First development task

Write the M0 identity and provisioning contract including invitation expiry, revocation, session handling and a synthetic tenant fixture. Define failing access tests before implementing endpoints. Keep the first slice limited to an authenticated branch context and a matching shell.

## Evidence log

For each change record date or revision, IDs, commands, result, evidence location and unresolved risks. Leave milestones pending until exit evidence exists. Documentation validation is separate from runtime verification.

### Revision 0.2

Engineering specs and T01–T28 written. All A and T scenarios remain unexecuted. Before M0 implementation complete identity provider selection, callback and provisioning schemas and negative test fixtures. Production requires an approved privacy schedule, operational owners, measured restoration and authorization evidence. Public holds, delegated access and external settlement remain disabled.

M3 prerequisite: specify and verify practitioner confirmation for mistaken calls before enabling the correction route. Include the T15 interruption assertions.

Documentation review used PowerShell Get-ChildItem and regex checks across 19 Markdown files for relative links and unique A, T, P and D definitions. All 42 local links and 67 definitions passed. This is static evidence only.


### Revision 0.3 · Agent handoff

Added six workflow documents. [M0-01](TASKS.md) remains the first unstarted task. Proposed project paths and coding defaults are planning guidance. The engineering contracts remain at 0.2. Static review covers relative links, ordered task dependencies and handoff consistency. No runtime, access or concurrency checks executed.

### M0-01 · Identity and provisioning specification

```text
Task / status / revision: M0-01 / DONE / doc baseline 0.3 (documentation only)
Requirements and test IDs: P01, P07, P08; S01–S04, C02, F01–F02, I01, O01; IDN01–IDN22; cross-referenced A01–A02, T06, T09–T13, T21
Files changed: specs/002-identity.md (new), specs/002-acceptance.md (new), README.md, TASKS.md, IMPLEMENTATION.md, HANDOFF.md
Checks run, working directory and observed results: PowerShell static link & ID check in C:\Code\clinic-management — checked 68 local links across 6 files (0 broken), found 22 unique contiguous IDN definitions (IDN01..IDN22, 0 duplicates).
Checks skipped and reason: Runtime, DB, OIDC, CI, and UI checks skipped — documentation-only task; no application code or provider exists yet.
Risks, rollback and open decisions: 8 provider-dependent questions recorded in specs/002-identity.md §7 for M0-02 (OIDC provider, acr/amr MFA claims, revocation feed, invite recipient binding & error uniformity, same-org branch switch rotation, recovery procedure, local mock OIDC harness, cookie/domain topology). No runtime rollback needed.
Next eligible task: M0-02
```

### M0-02 · OIDC provider and identity contract defaults

```text
Task / status / revision: M0-02 / DONE / doc baseline 0.3 (Working proposals D16–D19; documentation only)
Requirements and test IDs: P01, P07, P08; S01–S02; D16–D19; specs/002-identity.md §7; specs/002-acceptance.md (IDN01–IDN22, IDN04/09/10/13/17 clarified); T12–T13
Files changed: docs/DECISIONS.md, specs/002-identity.md, specs/002-acceptance.md, TASKS.md, IMPLEMENTATION.md, HANDOFF.md
Checks run, working directory and observed results: PowerShell static link & ID check in C:\Code\clinic-management — checked 44 local links across 6 files (0 broken), found 19 unique contiguous decision IDs (D01..D19, 0 duplicates).
Checks skipped and reason: Runtime, DB, Keycloak container, and OIDC mock harness checks skipped — documentation-only task; no external provider registered.
Risks, rollback and open decisions: D16–D19 are Working (not user-confirmed). Keycloak can be swapped by changing OIDC_ISSUER, OIDC_CLIENT_ID, and acr mapping config since internal identity relies solely on (iss, sub). No runtime rollback needed.
Next eligible task: M0-03
```

### M0-03 · Backend scaffold and isolated local PostgreSQL

```text
Task / status / revision: M0-03 / BLOCKED (scaffold & unit checks DONE; waiting on local PostgreSQL/Docker) / commit pending
Requirements and test IDs: D02, S04, S06; health checks; test_health_* (unit), test_disposable_postgres_connection (integration, skipped)
Files changed: backend/pyproject.toml, backend/requirements.lock, backend/.env.example, backend/alembic.ini, backend/migrations/{env.py,script.py.mako}, backend/app/{__init__.py,main.py,core/*,infrastructure/*}, backend/tests/{unit/test_health.py,integration/test_db_connection.py}, infra/compose.yml, infra/postgres/init-roles.sql, TASKS.md, IMPLEMENTATION.md, HANDOFF.md
Checks run, working directory and observed results:
  - Python 3.12.10 venv + pip install -e ".[dev]" in C:\Code\clinic-management\backend -> exit 0; locked versions written to requirements.lock (fastapi 0.115.14, pydantic 2.14.4, sqlalchemy 2.0.59, alembic 1.14.1, psycopg 3.2.13, pytest 8.4.2, ruff 0.8.6, mypy 1.14.1).
  - .\.venv\Scripts\ruff.exe check app tests (after adding known-first-party=["app"]) -> exit 0, "All checks passed!".
  - .\.venv\Scripts\mypy.exe app -> exit 0, "Success: no issues found in 8 source files".
  - .\.venv\Scripts\pytest.exe -> exit 0, "3 passed, 1 skipped, 1 warning in 3.14s" (integration test skipped because TEST_DATABASE_URL is not set).
Checks skipped and reason:
  - Live PostgreSQL connection & Docker compose startup skipped: docker, docker compose, and psql are not installed on this machine (C:\Program Files\PostgreSQL and C:\Program Files\Docker absent).
Risks, rollback and open decisions: Cannot advance to M0-04/M0-05 database verification until Docker Desktop or PostgreSQL 16 is installed and infra/compose.yml postgres_test passes test_disposable_postgres_connection. Note: local_dev_only passwords in infra/ and .env.example are strictly for disposable local containers. Rollback: git revert.
Next eligible task: Unblock M0-03 by starting PostgreSQL 16 (docker compose -f infra/compose.yml up -d postgres_test) and running TEST_DATABASE_URL=postgresql+psycopg://clinic_app:local_dev_only@127.0.0.1:5433/clinic_test .\.venv\Scripts\pytest.exe -m integration
```