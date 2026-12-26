# Repository layout

The existing Markdown files are the source of requirements. The tree below is the proposed implementation layout. Create directories only when a task needs them. Paths are relative to the clinic repository.

```text
backend/
  pyproject.toml
  alembic.ini
  migrations/versions/
  app/
    main.py
    core/                 settings, errors, request context
    infrastructure/       database sessions, OIDC and provider adapters
    modules/
      identity/           accounts, invitations, login sessions
      tenancy/            grants, organizations, branches, entitlements
      practitioners/      verification and engagements
      scheduling/         sessions, guards, places, claims and allocation
      patients/           local patients and branch relationships
      visits/             booking orchestration, lifecycle and queue
      finance/            collections, reversals and reports
      operations/         receipts, audit and transactional outbox
    workers/              entry points calling application services
  tests/
    unit/
    integration/
    concurrency/
    security/
frontend/
  app/[locale]/           layouts and route entry points
  features/               desk, doctor, patients, settings, finance
  components/ui/          reusable presentation primitives
  lib/api/generated/      type-safe client from reviewed OpenAPI
  lib/api/                request and error handling
  messages/               translations
  tests/
  e2e/
contracts/                reviewed OpenAPI snapshot
infra/                    local environment and deployment definitions
docs/                     cross-cutting engineering requirements
specs/                    numbered workflows and acceptance cases
design/                   visual conventions and parity review
```

## Boundaries

Within a module start with schemas, routes, service, repository and models where needed. Routes validate transport and call use cases. Services own policy and transaction boundaries. Repositories use the caller's transaction. Workers call the same services as HTTP handlers. Keep reusable infrastructure free of business rules.

Visits coordinates reservation with scheduling and writes the appointment in the same transaction. Finance obtains visit guards through a shared application interface. Avoid two-way service imports by moving orchestration into a use case with explicit dependencies. Never mutate another module's private tables from an endpoint.

Keep generated files separate from handwritten code. Regenerate the client from the reviewed API contract. Never import MedNearby by absolute path. Keep portable components traceable to their reference revision. Exclude local secrets, database volumes, patient exports, caches and build artifacts from version control.

The first new specification belongs at `specs/002-identity.md`. Add matching scenarios in `specs/002-acceptance.md` before endpoint work. Do not create placeholder implementation files during documentation tasks.