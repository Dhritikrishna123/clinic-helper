# Repository layout

Paths below start at the repository root. For workflow requirements, see the [documentation index](README.md).

| Path | Responsibility |
| --- | --- |
| `backend/app/main.py` | FastAPI application, middleware and route registration |
| `backend/app/core/` | Environment settings and API errors |
| `backend/app/infrastructure/` | PostgreSQL sessions, transaction guards, Keycloak and OIDC adapters |
| `backend/app/modules/identity/` | Authentication, provisioning, workspaces, branch access and platform administration |
| `backend/app/modules/practitioners/` | Doctor verification and local engagements |
| `backend/app/modules/scheduling/` | Visiting hours, reservations, appointment changes and queue actions |
| `backend/app/modules/patients/` | Branch registration, search and visit history |
| `backend/app/modules/finance/` | Payment policy, ledger and owner reports |
| `backend/app/modules/operations/` | Idempotency, operation lookup and audit |
| `backend/migrations/versions/` | Alembic revisions in dependency order |
| `backend/scripts/` | Schema export, demo seeding and local session utilities |
| `frontend/app/[locale]/` | Clinic and admin pages, role-aware workspaces, booking, queue and payment components |
| `frontend/lib/api/` | Client scope handling and generated types |
| `contracts/openapi.json` | Checked-in schema generated from FastAPI |
| `backend/tests/`, `frontend/e2e/` | Python unit, integration and security suites, Playwright scenarios |
| `infra/`, `scripts/` | Local containers, login templates, process lifecycle and isolated test runners |
| `design/`, `specs/`, `docs/` | Visual conventions, numbered requirements and engineering records |

## Boundaries

Keep tenant access checks server-side. Reservation and appointment changes share a database transaction. Follow the [lock order](CONCURRENCY.md) before touching visit or payment rows. Keep generated types separate from handwritten code and regenerate both contract artifacts together.

The MedNearby checkout is optional. Do not import its files by absolute path. Keep local secrets, rendered realms, databases and test output outside source control.
