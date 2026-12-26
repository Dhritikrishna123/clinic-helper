# M0 Gate Review · Threat, Migration, Contract, and Access Summary

Historical review superseded by [M0-R](M0_REMEDIATION.md). Originally completed 2026-12-26 (development baseline — **does not authorize production rollout**).

## Verified local commands

### Start disposable PostgreSQL 16 (with restricted roles)
```powershell
docker compose -f infra/compose.yml up -d --wait postgres_test
```

### Backend setup, migrations, lint, types, and tests (`backend/`)
```powershell
.\.venv\Scripts\python.exe -m pip install -e ".[dev]"
$env:MIGRATION_DATABASE_URL = "postgresql+psycopg://clinic_migrator:local_dev_only@127.0.0.1:5433/clinic_test"
$env:TEST_MIGRATION_DATABASE_URL = $env:MIGRATION_DATABASE_URL
$env:TEST_DATABASE_URL = "postgresql+psycopg://clinic_app:local_dev_only@127.0.0.1:5433/clinic_test"

.\.venv\Scripts\alembic.exe upgrade head
.\.venv\Scripts\alembic.exe downgrade base
.\.venv\Scripts\alembic.exe upgrade head

.\.venv\Scripts\ruff.exe check app tests migrations scripts
.\.venv\Scripts\mypy.exe app
.\.venv\Scripts\pytest.exe --tb=short
```

### Regenerate OpenAPI snapshot & TypeScript types (`backend/`)
```powershell
.\.venv\Scripts\python.exe scripts\export_openapi.py
```

### Frontend scope-clearing tests (`frontend/`)
```powershell
npm run test:scope
```

## Review checklist

| Area | Evidence & status | Remaining risks / deferred items |
|---|---|---|
| **Threat review (S01–S06)** | PyJWT RS256 ID token validation (`alg=none`/bad nonce/missing MFA rejected); opaque `__Host-` `Secure; HttpOnly; SameSite=Lax` cookies; exact `Origin` + `X-CSRF-Token` checks; 64 KiB payload guard in middleware before JSON parsing; append-only `audit_events` failing closed with `503 AUDIT_UNAVAILABLE`; zero production secrets in repo; CI uses `permissions: contents: read`. | Live Keycloak container & Back-Channel Logout 1.0 webhook (`D17`) not yet wired; rate limiter (`S05`) pending Redis/gateway setup; no external provider account exists. |
| **Migration & DB boundary (S04, I01)** | `0001_identity_and_tenancy` + `0002_auth_and_audit` rehearsed `upgrade head -> downgrade base -> upgrade head` as `clinic_migrator`. `clinic_app` & `clinic_worker` have `rolsuper=f, rolbypassrls=f`. `ENABLE` + `FORCE ROW LEVEL SECURITY` fail-closed policies verified via pooled-reuse test (`T10`). Composite scoped FKs prevent mixed-tenant references. | Downgrade drops tables cleanly only while empty; never run destructive downgrade once real data exists (`I05`). |
| **API contract (M0-07)** | `contracts/openapi.json` and `frontend/lib/api/generated/types.ts` generated deterministically from FastAPI with zero-drift pytest assertions. Sensitive fields excluded from role projections. | Full endpoint schemas for provisioning, invitations, schedules, patients, bookings, queue, and payments remain for M1–M4. |
| **Access isolation (A01, A02, T09–T13, T21)** | 16/16 backend tests passing against live PostgreSQL 16 with real sessions (zero test-header backdoors). Forged headers ignored; realm isolation enforced (`403 FORBIDDEN_REALM`); mixed-role no-union enforced (`403 FORBIDDEN_CAPABILITY`); cross-tenant branch target returns uniform `404 NOT_FOUND`; polling `GET /context` does not extend `idleExpiresAt`. | Invitation issuance returns `501` after auth check until `M1-01`. Frontend visual screenshot QA at 390/768/1440px deferred until Next.js + Playwright are installed. |
