# Architecture baseline

## Runtime

Next.js App Router and TypeScript client → versioned FastAPI HTTP API → PostgreSQL. SQLAlchemy 2 and Alembic own persistence. Pydantic schemas produce OpenAPI and generated TypeScript clients. Use one deployable API with domain modules. Add Redis and workers for measured caching or delivery needs. Appointments must work without a queue broker. Start with bounded polling for the live desk and refresh immediately after writes.

## Data ownership

| Module | Records and constraints |
|---|---|
| Identity | Account, external subject (issuer + subject unique), revocable session. Use a maintained OIDC provider for staff. Server-side sessions, secure HttpOnly cookies, CSRF checks for mutations. |
| Tenancy | Organization, branch, membership, branch grants, entitlement. Organization is the billing boundary. |
| Practitioners | Verified practitioner, account link, organization engagement, branch assignment. Only scheduling and verification can consult global practitioner identity. |
| Scheduling | Template, exception, session, place, claim, serial counter. Use a PostgreSQL range exclusion constraint for overlapping practitioner sessions, including paused reservations. |
| Patients | Local patient, branch link, contact. Pilot creates one branch link. No automatic deduplication across branches. |
| Visits | Appointment, predecessor, status history, version and quoted fee. One successor per replaced appointment. |
| Finance | Append-only collection and linked reversal. Enforce uniqueness per visit and per reversed collection. |
| Operations | Idempotency record, audit event, transactional outbox. Store only minimal identifiers in events. |

Use UUIDv7 for internal IDs, opaque strings for external identities, UTC timestamptz for instants, IANA timezone for local schedules and integer paise for INR. Include organization and branch keys in scoped relations and composite foreign keys. Index the desk by organization, branch, local date and session. Bound patient search and paginate history. Never expose a global practitioner schedule through a tenant endpoint.

## Consistency

Resolve authenticated actor, active membership, branch grants, capability, permission and object ownership before serving data or replaying a response. Deny by default. Use transaction-local scope for database row policies on tenant tables and test using the restricted application role. Separate privileged provisioning operations.

For a reservation acquire the idempotency record, lock affected sessions in ID order, recheck availability and patient scope, allocate the serial or slot, and persist visit, audit, outbox and response atomically. Enforce uniqueness in the shared claim inventory and for active consultations per practitioner. Follow [C01–C06](CONCURRENCY.md) for the complete lock order and [I01–I05](DATA_INTEGRITY.md) for constraints. Enforce token uniqueness across historical visits. Version transitions to detect stale clients. Retry transient transaction failures with a bounded policy under the original key. External delivery never occurs inside a booking transaction.

## Engineering gates

Apply [security](SECURITY.md), [privacy](PRIVACY.md), [recovery](FAILURE_RECOVERY.md), [capacity](SCALABILITY.md) and [monitoring](OBSERVABILITY.md) contracts to all enabled modules. Use [test gates](TEST_STRATEGY.md) before rollout.

## Before real patient use

Review jurisdiction, data handling, retention, deletion requests, consent, access reviews and incident response with the operator. Define recovery objectives and test encrypted backup restoration. Require transport encryption, secret management, restricted audit access, redacted telemetry and explicit production approval. No patient data in logs, URLs, analytics, development fixtures or browser persistent caches. Audit patient views and mutations with actor, scope, action, object ID, time and request ID. No raw search terms or clinical payloads. Validate branch isolation and revoke sessions on access loss.