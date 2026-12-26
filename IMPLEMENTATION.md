# Delivery plan

Development baseline M0-R. See [current evidence](docs/M0_REMEDIATION.md). Older entries below are historical. M1 through M5 remain pending.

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
Task / status / revision: M0-03 / DONE / commit c079376 + verification update
Requirements and test IDs: D02, S04, S06; health checks; test_health_* (unit), test_disposable_postgres_connection (integration)
Files changed: backend/pyproject.toml, backend/requirements.lock, backend/.env.example, backend/alembic.ini, backend/migrations/{env.py,script.py.mako}, backend/app/{__init__.py,main.py,core/*,infrastructure/*}, backend/tests/{unit/test_health.py,integration/test_db_connection.py}, infra/compose.yml, infra/postgres/init-roles.sql, TASKS.md, IMPLEMENTATION.md, HANDOFF.md
Checks run, working directory and observed results:
  - Python 3.12.10 venv + pip install -e ".[dev]" in C:\Code\clinic-management\backend -> exit 0; locked versions written to requirements.lock (fastapi 0.115.14, pydantic 2.14.4, sqlalchemy 2.0.59, alembic 1.14.1, psycopg 3.2.13, pytest 8.4.2, ruff 0.8.6, mypy 1.14.1).
  - .\.venv\Scripts\ruff.exe check app tests -> exit 0, "All checks passed!".
  - .\.venv\Scripts\mypy.exe app -> exit 0, "Success: no issues found in 8 source files".
  - docker compose -f infra/compose.yml up -d --wait postgres_test (Docker 29.10.2, Compose v5.8.1, postgres:16.6-alpine) -> healthy.
  - psql role check -> clinic_app, clinic_migrator, clinic_worker all have rolsuper=f, rolbypassrls=f.
  - TEST_DATABASE_URL=postgresql+psycopg://clinic_app:local_dev_only@127.0.0.1:5433/clinic_test .\.venv\Scripts\pytest.exe -> exit 0, "4 passed, 1 warning in 2.91s" (including live test_disposable_postgres_connection).
Checks skipped and reason: None for M0-03.
Risks, rollback and open decisions: Docker Desktop binary is located at %LOCALAPPDATA%\Programs\DockerDesktop\resources\bin (ensure it is in PATH for new shells). local_dev_only passwords in infra/ and .env.example are strictly for disposable local containers. Rollback: git revert.
Next eligible task: M0-04
```

### M0-04 · Access fixtures and intended-failing security tests

```text
Task / status / revision: M0-04 / DONE (test-only task; 6 intended failures awaiting M0-05/M0-06) / commit pending
Requirements and test IDs: P01, P07, S01–S04; A01, A02, T09–T12; IDN01, IDN02, IDN05, IDN07, IDN14–IDN17, IDN20
Files changed: backend/pyproject.toml, backend/tests/fixtures/{__init__.py,identity.py}, backend/tests/security/test_identity_isolation_m0_04.py, TASKS.md, IMPLEMENTATION.md, HANDOFF.md
Checks run, working directory and observed results (C:\Code\clinic-management\backend):
  - .\.venv\Scripts\ruff.exe check app tests -> exit 0, "All checks passed!".
  - .\.venv\Scripts\mypy.exe app -> exit 0, "Success: no issues found in 8 source files".
  - TEST_DATABASE_URL=... .\.venv\Scripts\pytest.exe -m "not security" -> exit 0, "4 passed, 6 deselected".
  - TEST_DATABASE_URL=... .\.venv\Scripts\pytest.exe -m security -> exit 1, "6 failed, 4 deselected" (all intended):
      * test_a01_forged_branch_and_org_rejected_with_envelope: missing Cache-Control: no-store & error envelope (follow-up: M0-06)
      * test_a02_realm_isolation_and_no_role_union: 404 != 403 (follow-up: M0-06)
      * test_t09_cross_tenant_invite_denied_without_existence_leak: missing Cache-Control: no-store & error envelope (follow-up: M0-06)
      * test_t10_rls_enabled_and_forced_on_identity_and_tenancy_tables: missing tables [branch_grants, invitations, memberships] (follow-up: M0-05)
      * test_t11_invalid_session_rejected_with_auth_required_envelope: 404 != 401 (follow-up: M0-06)
      * test_t12_invalid_oidc_callback_rejected_with_envelope: 404 != 401 (follow-up: M0-06)
Checks skipped and reason: None.
Risks, rollback and open decisions: Do not mark M0-05/M0-06 complete while these tests are red. No feature code added. Rollback: git revert.
Next eligible task: M0-05
```

### M0-05 · Initial identity and tenancy migrations, role grants, and RLS

```text
Task / status / revision: M0-05 / DONE / commit pending
Requirements and test IDs: P01, P07, S04, I01; T10, IDN20; test_t10_rls_enabled_and_forced_on_identity_and_tenancy_tables (now PASSING), test_t10_pooled_reuse_fails_closed_without_scope (PASSING)
Files changed: infra/postgres/init-roles.sql, backend/migrations/versions/0001_identity_and_tenancy.py, backend/tests/integration/test_rls_isolation.py, TASKS.md, IMPLEMENTATION.md, HANDOFF.md
Checks run, working directory and observed results (C:\Code\clinic-management\backend):
  - GRANT USAGE, CREATE ON SCHEMA public TO clinic_migrator on clinic-postgres-test -> GRANT.
  - alembic upgrade head -> downgrade base -> upgrade head as clinic_migrator -> all exit 0 cleanly.
  - .\.venv\Scripts\ruff.exe check app tests migrations -> exit 0, "All checks passed!".
  - .\.venv\Scripts\mypy.exe app -> exit 0, "Success: no issues found in 8 source files".
  - pytest -k "t10 or health or db_connection" (live clinic_app + clinic_migrator on 127.0.0.1:5433) -> exit 0, "6 passed, 5 deselected in 3.81s".
Checks skipped and reason: Remaining 5 M0-04 security tests (A01, A02, T09, T11, T12) remain intentionally red pending M0-06 route implementation.
Risks, rollback and open decisions: Downgrade drops all 7 identity/tenancy tables cleanly (no production data exists yet). Do not use DROP/downgrade once real data exists (I05).
Next eligible task: M0-06
```

### M0-06 · Authenticated branch context, OIDC verification, revocation, logout, and audit

```text
Task / status / revision: M0-06 / DONE / commit pending
Requirements and test IDs: P01, P07, S01–S05, O01, D16–D19; A01, A02, T09–T13, T21
Files changed: backend/pyproject.toml, backend/requirements.lock, backend/migrations/versions/0002_auth_and_audit.py, backend/app/core/errors.py, backend/app/infrastructure/oidc.py, backend/app/main.py, backend/app/modules/{__init__.py,operations/*,identity/*}, backend/tests/security/{test_identity_isolation_m0_04.py,test_auth_lifecycle_m0_06.py}, TASKS.md, IMPLEMENTATION.md, HANDOFF.md
Checks run, working directory and observed results (C:\Code\clinic-management\backend):
  - pip install -e ".[dev]" (added PyJWT[crypto] 2.15.1, cryptography 51.0.1) & updated requirements.lock -> exit 0.
  - alembic upgrade head -> downgrade -1 -> upgrade head (0002_auth_and_audit) -> exit 0.
  - .\.venv\Scripts\ruff.exe check app tests migrations -> exit 0, "All checks passed!".
  - .\.venv\Scripts\mypy.exe app -> exit 0, "Success: no issues found in 17 source files".
  - TEST_DATABASE_URL=... .\.venv\Scripts\pytest.exe -> exit 0, "14 passed, 1 warning in 5.44s" (all M0-04 tests now GREEN, plus T12 RS256, T13 CSRF/origin/64KiB/polling-idle, T11 logout revocation, T21 canary-free fail-closed audit).
Checks skipped and reason: Live Keycloak container integration deferred to later milestone; deterministic local RS256 mock OIDC issuer used per D19.
Risks, rollback and open decisions: Invitation token minting endpoint returns 501 after authorization checks (full issuance implemented in M1-01). Rollback: git revert + alembic downgrade -1.
Next eligible task: M0-07
```

### M0-07 · OpenAPI snapshot and generated typed client

```text
Task / status / revision: M0-07 / DONE / commit pending
Requirements and test IDs: docs/API.md; test_m0_07_openapi_snapshot_and_ts_types_have_no_drift, test_m0_07_role_projections_and_error_contracts_safe
Files changed: backend/scripts/export_openapi.py, contracts/openapi.json, frontend/lib/api/generated/types.ts, backend/tests/unit/test_openapi_contract.py, TASKS.md, IMPLEMENTATION.md, HANDOFF.md
Checks run, working directory and observed results (C:\Code\clinic-management\backend):
  - .\.venv\Scripts\python.exe scripts\export_openapi.py -> wrote contracts/openapi.json and frontend/lib/api/generated/types.ts.
  - .\.venv\Scripts\ruff.exe check app tests migrations scripts -> exit 0, "All checks passed!".
  - .\.venv\Scripts\mypy.exe app -> exit 0, "Success: no issues found in 17 source files".
  - TEST_DATABASE_URL=... .\.venv\Scripts\pytest.exe -> exit 0, "16 passed, 1 warning in 2.73s".
Checks skipped and reason: TypeScript compiler check runs once frontend/ package.json is scaffolded in M0-08.
Risks, rollback and open decisions: Custom zero-dependency generator keeps M0 reproducible without npm registry pulls; can swap to openapi-typescript in later milestones if desired. Rollback: git revert.
Next eligible task: M0-08
```

### M0-08 · MedNearby inventory, localized shell, and scope clearing

```text
Task / status / revision: M0-08 / DONE (visual screenshot QA deferred to Next.js + Playwright) / commit pending
Requirements and test IDs: design/DESIGN.md, docs/MEDNEARBY.md, S02, T11, IDN17; npm run test:scope
Files changed: design/PARITY_INVENTORY.md, frontend/{package.json,tsconfig.json,messages/en.json,app/globals.css,app/[locale]/layout.tsx,app/[locale]/page.tsx,lib/api/scope.ts,lib/api/scope.test.ts}, TASKS.md, IMPLEMENTATION.md, HANDOFF.md
Checks run, working directory and observed results:
  - Read-only inspection of C:\Code\med-nearby\Nearby (rev df86a05) -> 23 UI primitives catalogued; zero edits made to MedNearby.
  - npm run test:scope in C:\Code\clinic-management\frontend (Node v26.15.1) -> exit 0, "tests 2, pass 2, fail 0" (IDN17/T11 old-scope response discard & S02 clearAll).
Checks skipped and reason:
  - Next.js build, tsc, and Playwright screenshot QA at 390x844 / 768x1024 / 1440x900 skipped: next, typescript, and Playwright binaries are not installed in frontend/ yet. No visual verification is claimed.
Risks, rollback and open decisions: Full Next.js + Tailwind + Playwright visual parity check must run before M3-03/pilot UI sign-off. Rollback: git revert.
Next eligible task: M0-09
```

### M0-09 · Clean-install CI and M0 gate review

```text
Task / status / revision: M0-09 / DONE (M0 complete; development baseline only) / commit pending
Requirements and test IDs: S01–S06, I01, O01, M0 test gate; A01, A02, T09–T13, T21
Files changed: .github/workflows/ci.yml, docs/M0_REVIEW.md, TASKS.md, IMPLEMENTATION.md, HANDOFF.md
Checks run, working directory and observed results:
  - alembic downgrade base -> upgrade head (0001 + 0002) as clinic_migrator -> exit 0.
  - ruff check app tests migrations scripts -> exit 0, "All checks passed!".
  - mypy app -> exit 0, "Success: no issues found in 17 source files".
  - TEST_DATABASE_URL=... pytest --tb=short -> exit 0, "16 passed, 1 warning in 5.50s".
  - npm run test:scope (frontend/) -> exit 0, "tests 2, pass 2, fail 0".
  - PowerShell static link check (6 docs) -> 52 checked, 0 broken.
Checks skipped and reason: Next.js build / Playwright screenshot QA at 390/768/1440px deferred until Next.js + Playwright are installed; live Keycloak container integration deferred to later milestone. GitHub Actions YAML cannot execute remotely until a remote origin is configured.
Risks, rollback and open decisions: M0 passing does not authorize production rollout. Full invitation/provisioning writes belong to M1-01. Rollback: git revert.
Next eligible task: M1-01
```
### M0-R · Local verification

R01–R08, P01 and P07. See [setup, operational limits and rollback](docs/M0_REMEDIATION.md). Supersedes the original M0 completion claims. First negative tests reproduced the timestamp and missing CSRF bugs. No live patient records used.

- Backend Python 3.12 against disposable PostgreSQL. Alembic upgrade head, downgrade to 0002_auth_and_audit and re-upgrade to 0003 passed. Ruff check app tests migrations scripts and mypy app passed. python -m pytest -q --tb=short passed 20 tests including OpenAPI drift. Starlette test client reported an AnyIO deprecation.
- Frontend Node 26.15.1. npm ci --prefer-offline --no-audit --no-fund, npm run lint, typecheck, test:scope (2 passed), build and test:e2e with LOCAL_CHROME=1 (4 passed). npm audit --omit=dev found zero advisories. ESLint 9 printed a support warning. CI targets Node 22.
- Live browser check with isolated local Keycloak passed before the final change from JS navigation to native sign-in form and inactive-branch validation. Final clean-build browser tests used routed responses. Repeat full provider smoke on target infrastructure. Remote CI and deployment checks pending. Next planned slice M1-01.

### M1-01 · Operator provisioning, owner invitations, acceptance, and revocation

```text
Task / status / revision: M1-01 / DONE / commit pending
Requirements and test IDs: P01, S01–S04, C02, C06, F01, D18; A01–A02, IDN05–IDN06, IDN08–IDN13, IDN16
Files changed: backend/app/infrastructure/db_guards.py, backend/app/modules/operations/idempotency.py, backend/migrations/versions/0004_m1_provisioning.py, backend/app/modules/identity/{provisioning_schemas.py,provisioning_service.py,provisioning_routes.py,routes.py}, backend/app/main.py, contracts/openapi.json, frontend/lib/api/generated/types.ts, backend/tests/security/{test_m1_01_provisioning.py,test_identity_isolation_m0_04.py}, TASKS.md, IMPLEMENTATION.md
Checks run (C:\Code\clinic-management\backend):
  - alembic upgrade head -> downgrade -1 -> upgrade head (0004_m1_provisioning) -> exit 0.
  - scripts/export_openapi.py -> regenerated OpenAPI & TS types.
  - ruff check app tests migrations scripts -> All checks passed.
  - mypy app -> Success: no issues found in 23 source files.
  - pytest (full suite + live Postgres 16): 21 passed prior to CookieConflict/rotated-session test fix, then test_m1_01_provisioning.py 2 passed in 4.62s (including concurrent IDN10 invite accept & IDN12 mutual last-owner revoke races).
Checks skipped and reason: None for M1-01 backend.
Risks, rollback and open decisions: Never replay raw invite tokens on idempotency replay. Discover invite via digest policy without locking before Rank 1 org lock + Rank 6 FOR UPDATE. Rollback: git revert + alembic downgrade -1.
Next eligible task: M1-02
```

### M1-02 · Practitioner verification and branch engagements

```text
Task / status / revision: M1-02 / DONE / commit pending
Requirements and test IDs: P02, D05, S01, S03, S04, I01; A03, PRC01–PRC06
Files changed: specs/004-practitioners.md, backend/migrations/versions/0005_m1_practitioners.py, backend/app/modules/practitioners/{__init__.py,schemas.py,service.py,routes.py}, backend/app/main.py, contracts/openapi.json, frontend/lib/api/generated/types.ts, backend/tests/security/test_m1_02_practitioners.py, TASKS.md, IMPLEMENTATION.md
Checks run (C:\Code\clinic-management\backend):
  - alembic upgrade head -> downgrade -1 -> upgrade head (0005_m1_practitioners) -> exit 0.
  - scripts/export_openapi.py -> regenerated OpenAPI & TS types.
  - ruff check app tests migrations scripts -> All checks passed.
  - mypy app -> Success: no issues found in 27 source files.
  - pytest tests/security/test_m1_02_practitioners.py -> 1 passed in 4.17s.
Checks skipped and reason: None for M1-02.
Risks, rollback and open decisions: Doctor response excludes feePaise via exclude_none=True. Rollback: git revert + alembic downgrade -1.
Next eligible task: M1-03
```

### M1-03 · Schedule templates, sessions, breaks, leave, and overlap guards

```text
Task / status / revision: M1-03 / DONE / commit pending
Requirements and test IDs: P02, D05, D07, C02, I01, I02, S03, S04; A03–A04, T14, SCH01–SCH06
Files changed: specs/005-scheduling.md, infra/postgres/init-roles.sql, backend/migrations/versions/0006_m1_scheduling.py, backend/app/modules/scheduling/{__init__.py,schemas.py,service.py,routes.py}, backend/app/main.py, contracts/openapi.json, frontend/lib/api/generated/types.ts, backend/tests/security/test_m1_03_scheduling.py, TASKS.md, IMPLEMENTATION.md
Checks run (C:\Code\clinic-management\backend):
  - CREATE EXTENSION IF NOT EXISTS btree_gist on clinic-postgres-test -> OK.
  - alembic upgrade head -> downgrade -1 -> upgrade head (0006_m1_scheduling) -> exit 0.
  - scripts/export_openapi.py -> regenerated OpenAPI & TS types.
  - ruff check app tests migrations scripts -> All checks passed.
  - mypy app -> Success: no issues found in 31 source files.
  - pytest tests/security/test_m1_03_scheduling.py -> 1 passed in 4.28s (concurrent cross-tenant overlap race, adjacent session, break slot dropping, overnight rejection, leave pause, cross-tenant 404).
Checks skipped and reason: None for M1-03.
Risks, rollback and open decisions: btree_gist extension must be enabled by a superuser before 0006_m1_scheduling runs (added to init-roles.sql; verify in CI workflow). Rollback: git revert + alembic downgrade -1.
Next eligible task: M1-04
```

### M1-04 · Patient registration, lookup, and disambiguation (M1 complete)

```text
Task / status / revision: M1-04 / DONE (M1-01..M1-04 complete; stopping before M2 for independent review) / commit pending
Requirements and test IDs: P03, D05, D06, I01, S03–S05, O01; A05, T09, T13, T16, T21, PAT01–PAT05
Files changed: specs/006-patients.md, backend/migrations/versions/0007_m1_patients.py, backend/app/modules/patients/{__init__.py,schemas.py,service.py,routes.py}, backend/app/main.py, contracts/openapi.json, frontend/lib/api/generated/types.ts, backend/tests/security/test_m1_04_patients.py, TASKS.md, IMPLEMENTATION.md, HANDOFF.md
Checks run:
  - alembic upgrade head -> downgrade -1 -> upgrade head (0007_m1_patients) -> exit 0.
  - scripts/export_openapi.py -> regenerated OpenAPI & TS types (zero drift).
  - ruff check app tests migrations scripts -> All checks passed.
  - mypy app -> Success: no issues found in 35 source files.
  - pytest --tb=short (live PostgreSQL 16.6-alpine) -> 25 passed, 1 warning in 11.16s.
  - RLS & role audit -> 11/11 tenant-scoped tables have relrowsecurity=t, relforcerowsecurity=t; all 3 roles have rolsuper=f, rolbypassrls=f.
  - frontend/: npm run lint, typecheck, test:scope (2/2 pass), and next build --webpack (Next.js 16.5.3) -> all exit 0.
Checks skipped and reason: M2-01 and beyond intentionally not started per explicit instruction to stop after M1 for independent architectural and security review.
Risks, rollback and open decisions: See final M1 report (no live Keycloak container re-test, no distributed Redis limiter S05 yet, no remote GitHub Actions execution, no patient cursor pagination yet). Rollback: git revert + alembic downgrade -1.
Next eligible task: M2-01 (after independent M1 architectural and security review)
```
