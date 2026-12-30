# 008 · Local development stack (M1-LOCAL)

Status: M1-LOCAL specification (P01–P03, P07; D16–D19, S01–S04, R01–R06, MR01–MR10).
Scope: Make the existing M1 application runnable and usable locally with real PostgreSQL 16, real Keycloak OIDC authentication, idempotent synthetic demo data, and PowerShell developer scripts.

## Exclusions and strict boundaries

- **No M2 features** (no appointment booking, holds, check-in, queue actions, payments, or reversals).
- **No modifications** to the MedNearby checkout.
- **No authentication bypasses**, fake session cookies, disabled CSRF, disabled PKCE, disabled token signature validation, or weakened PostgreSQL RLS / runtime roles.
- **No production default changes.** Local-only Keycloak realm templates and generated `.env` files are strictly scoped to `ENVIRONMENT=development` and loopback (`127.0.0.1` / `localhost`).
- **No deletion** of existing databases, Docker volumes, or user data during normal start/stop/reseed operations. `dev-reset.ps1` explicitly verifies the target database name is `clinic_dev` on loopback `127.0.0.1:5432` and requires `-ConfirmReset`.
- **No secrets committed to Git.** Generated client secrets, admin passwords, and rendered realm JSON files containing secrets live in gitignored paths (`backend/.env`, `infra/.env.local`, `infra/keycloak/runtime/`).

## 1. Local architecture & ports

| Service | Host & Port | Purpose |
|---|---|---|
| PostgreSQL (`clinic_dev`) | `127.0.0.1:5432` | Persistent local development database (`clinic_migrator`, `clinic_app`, `clinic_worker` restricted roles). |
| PostgreSQL (`clinic_test`) | `127.0.0.1:5433` | Disposable tmpfs test database (never seeded by demo seeder). |
| Keycloak (`26.8.4`) | `http://127.0.0.1:8080` (`localhost:8080`) | Two isolated realms: `clinic-local` (client `clinic-web`) and `platform-local` (client `platform-web`). |
| FastAPI backend | `http://127.0.0.1:8000` | Existing API with `--no-access-log` (suppresses callback query strings). |
| Next.js frontend | `http://localhost:3000/en` | Existing localized shell proxying `/api/v1/*` to `http://127.0.0.1:8000`. |

## 2. Keycloak realm configuration (pinned `quay.io/keycloak/keycloak:26.8.4`)

- Two separate realm templates in `infra/keycloak/templates/`:
  - `clinic-local.realm.json.tpl` → issuer `http://localhost:8080/realms/clinic-local`, confidential client `clinic-web`.
  - `platform-local.realm.json.tpl` → issuer `http://localhost:8080/realms/platform-local`, confidential client `platform-web`.
- Both clients enforce:
  - Authorization Code Flow (`standardFlowEnabled: true`)
  - PKCE `S256` required (`pkce.code.challenge.method: S256`)
  - `directAccessGrantsEnabled: false`, `implicitFlowEnabled: false`, `serviceAccountsEnabled: false`
  - Exact redirect URI: `http://localhost:3000/api/v1/auth/callback`
  - Exact web origin: `http://localhost:3000`
  - Default scope `basic` (supplies signed integer `auth_time`)
  - RS256 ID token signing
- LD10 requires execution-derived password and WebAuthn AMR for both realms.
- Stable synthetic `sub` values (or deterministic usernames/subjects) are exported by the seeder/Keycloak sync step so local accounts link strictly by `(issuer, subject)` — never by email or phone (`S01`).

## 3. Idempotent synthetic demo data (`backend/scripts/seed_demo.py`)

Runs ONLY against `clinic_dev` (`--confirm-dev` + loopback host check + database name `clinic_dev` check — refuses `clinic_test` or remote hosts!). Uses `MIGRATION_DATABASE_URL` (`clinic_migrator`) and sets `app.org_id` per tenant.

Minimum synthetic dataset (all deterministic UUIDv5 keys derived from a fixed local namespace so re-running never creates duplicates):
- **2 independent organizations:**
  - `Sunrise Care Clinic` (`Asia/Kolkata`, `appointments_enabled=true`) — 2 branches: `SUN-MAIN` (`Sunrise Main Desk`), `SUN-NORTH` (`Sunrise North Annexe`).
  - `Harbor Pharmacy Clinic` (`Asia/Kolkata`, `appointments_enabled=true`) — 2 branches: `HBR-EAST` (`Harbor East Clinic`), `HBR-WEST` (`Harbor West Clinic`).
- **1 platform operator** (`op.local` in `platform-local` realm, active in `platform_operators`).
- **Clinic staff accounts** linked by exact `(issuer, subject)`:
  - 2 clinic owners (1 per org, `phishing_resistant` assurance, assigned to both branches of their org).
  - 2 receptionists (1 per org, assigned to primary branch).
  - 10+ doctors (at least 10 **verified** practitioners, with at least 1 visiting doctor engaged across both orgs without overlapping sessions, plus 10 distinct verified doctors with active engagements, branch assignments, and linked clinic accounts for demo login).
- **50+ synthetic patients** (e.g., 56 patients across both orgs/branches):
  - Includes family members sharing one normalized phone (never merged).
  - Includes walk-in patients with `noPhoneReason` and no phone.
  - Strictly synthetic names (`Patient Demo 001`, etc.) and synthetic reserved phone numbers.
- **Recurring templates, dated sessions, breaks, and leave:**
  - Dates computed dynamically relative to the current local date in `Asia/Kolkata` (`today`, `today+1`, ..., `today+6`).
  - Both `SLOT` (with ordered break and trailing partial slot test case) and `TOKEN` sessions.
  - At least 1 practitioner leave window (leaving an overlapping session `PAUSED` while keeping other sessions `OPEN` and valid).

## 4. Developer scripts (`scripts/`)

| Script | Responsibility |
|---|---|
| `scripts/dev-start.ps1` | Generates gitignored secrets if absent (`backend/.env`, `infra/.env.local`), renders Keycloak realm JSONs into `infra/keycloak/runtime/`, starts Docker Compose (`postgres` + `keycloak`), waits for health checks, runs `alembic upgrade head`, links Keycloak user subjects & runs `seed_demo.py`, starts FastAPI (`127.0.0.1:8000`) and Next.js (`localhost:3000`). |
| `scripts/dev-stop.ps1` | Stops FastAPI/Next.js dev processes started by `dev-start.ps1` and stops Docker dev containers (`postgres`, `keycloak`) **without** removing volumes or data. |
| `scripts/dev-reseed.ps1` | Runs `alembic upgrade head` and idempotent `seed_demo.py` against `clinic_dev` only (no duplicates, no drops). |
| `scripts/dev-reset.ps1` | Refuses non-loopback or non-`clinic_dev` targets; requires `-ConfirmReset`; truncates/downgrades+upgrades `clinic_dev` tables cleanly, re-runs migrations and `seed_demo.py`. |

## 5. Acceptance criteria (`LD01`–`LD13`)

| ID | Criterion | Verification |
|---|---|---|
| LD01 | Pinned Keycloak `26.8.4` starts healthy via Docker Compose with both `clinic-local` and `platform-local` realms imported automatically. | Discovery URLs return `200` with exact matching `issuer`. |
| LD02 | `clinic-web` and `platform-web` enforce Auth Code + PKCE `S256`, exact callback URI, `directAccessGrantsEnabled: false`, RS256, and `basic` (`auth_time`) scope. | Realm config inspection + real callback flow. |
| LD03 | Backend `.env` and rendered Keycloak runtime files are gitignored; zero real secrets appear in `git status`/`git diff`. | `git status --short` + `.gitignore` verification. |
| LD04 | Demo seeder creates ≥2 orgs, ≥4 branches, 1 operator, ≥2 owners, ≥2 receptionists, ≥10 verified doctors, ≥50 synthetic patients, engagements, templates, dated sessions (with breaks & leave) using relative dates. | SQL counts on `clinic_dev`. |
| LD05 | Running `seed_demo.py` twice in a row creates zero duplicates (exact identical row counts). | Before/after SQL count assertion. |
| LD06 | Demo seeder refuses to run against `clinic_test` or non-loopback DB URLs. | Negative CLI test. |
| LD07 | Real browser login against live Keycloak + FastAPI + Next.js works for **all 4 roles** (operator, owner, receptionist, doctor), showing role-specific UI and authorized branch context. | Live Playwright run against `http://localhost:3000/en`. |
| LD08 | Branch switching, cross-tenant denial (`404`), doctor fee omission, and logout/session-revocation all pass against live stack. | Live Playwright + pytest integration checks. |
| LD09 | Existing backend (`ruff`, `mypy`, `pytest`) and frontend (`lint`, `typecheck`, `test:scope`, `build`) suites all remain green. | Full test execution output. |
| LD13 | Local guide, task queue, evidence and handoff document URLs, accounts, commands, evidence and security-sensitive changes. | File inspection. |

## LD10–LD13 · correction before M2

Supersedes earlier demo exceptions. No simulated assurance, including in development.

- LD10. Both local realms require password then user-verified WebAuthn. Only signed execution-derived AMR containing both methods grants local access. Reject password alone, enrollment without assertion and legacy static ACR. Require another login after enrollment. Keep production mapping unchanged. Preserve old volumes and revoke old demo sessions on migration.
- LD11. Start and stop only identified project processes with matching creation time and command. Fail on unrelated listeners. Web and API bind only IPv4 loopback. Test start twice, stop and port conflict.
- LD12. Use real browser, provider and database. Isolate automated WebAuthn enrollment from manual users. Assert 404 across tenants, fee absence in doctor API, 401 on actual expiry and revocation, and logout invalidation.
- LD13. Record observed evidence and unresolved gaps. Include the mandatory agent brief in subsequent prompts.
Update D22 / specs/009-login.md supersedes LD10 for login method selection and evidence.
