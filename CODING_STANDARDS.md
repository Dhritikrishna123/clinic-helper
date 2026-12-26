# Coding standards

Working conventions for new code. The repository is documentation-only at baseline. Record exact runtime versions, package managers, lockfiles and reproducible commands during scaffolding. Never claim a tool is configured before it exists.

## Python and database

- Use typed Python with FastAPI, Pydantic request and response models, SQLAlchemy 2 and reviewed Alembic migrations. Use snake_case internally, PascalCase for types and camelCase at the JSON boundary. Reject extra request fields. Return role-specific response schemas.
- Keep HTTP, database and domain errors separate. Map stable domain codes through the [API contract](docs/API.md). Return a correlation ID. Do not return tracebacks, SQL or another tenant's resource details.
- Provide one database session per request or worker attempt. No sharing across concurrent tasks. Let the use case own commit and rollback. Never commit in a repository, background callback or dependency teardown after reporting success.
- For writes follow [C01–C06](docs/CONCURRENCY.md) and [F01–F02](docs/FAILURE_RECOVERY.md). Acquire all guards in contract order, refresh decision inputs, enforce expected versions and write effects, audit, receipt and outbox atomically. Retry from a fresh transaction only on specified aborts. No HTTP calls under database locks.
- Use scoped foreign keys, database constraints, restricted runtime roles and transaction-local scope. Test rollback and pooled reuse. Explicitly inspect generated migration SQL, expected lock impact and rollback compatibility. Use timezone-aware UTC instants, branch-local dates and integer paise.
- Authorization belongs on the server. Enforce the [security matrix](docs/SECURITY.md) for reads, writes, replay and jobs. No raw request logging, credentials, patient information or production data in tests.

## TypeScript and UI

Use strict TypeScript, explicit component props and generated API types. Keep server state in scoped query keys. Clear sensitive state on logout, branch changes and access loss. Do not persist patient forms or replay writes offline. Keep one idempotency key per user intent. Unknown outcomes trigger status reconciliation. Display confirmation only after a verified commit.

Follow the [design specification](design/DESIGN.md) for semantic tokens, translations, screen widths, focus, contrast and keyboard operation. Use existing primitives before creating new ones. Handle loading, empty, forbidden, stale, disconnected and conflicting states. Never infer authorization from visible controls.

## Review and testing

Prefer small changes scoped to one task. Avoid unrelated renaming and dependency upgrades. Record new dependencies and reasons. Default proposed checks are Ruff, a Python type checker, pytest, TypeScript type checking, ESLint and Playwright. Select and pin actual commands during M0.

Use names such as `test_t07_commit_response_lost`. Link tests to behavior rather than implementation internals. For concurrency verify committed rows, events and audit alongside HTTP results. Use independent PostgreSQL connections and deterministic synchronization. No weakening assertions to obtain a passing run.