# Pilot HTTP contract

Proposed v1. Generate the executable schema during M0 and compare it with this document. Use camelCase JSON, ISO 8601 timestamps with offsets and opaque string IDs. All scoped routes use /api/v1/organizations/{orgId}/branches/{branchId} as prefix. Resolve permissions independently of path input.

| Route under prefix | Fields or result |
|---|---|
| GET /desk?date=YYYY-MM-DD | Branch-local sessions, counts, queue and versions filtered by role |
| POST /patients/search | Body includes query and optional cursor. Return scoped candidates and nextCursor. |
| POST /patients | displayName, phone or noPhoneReason, optional birthYear. Return patientId. |
| POST /engagements | practitionerId, feePaise, defaultMode. Require owner and verified link. |
| POST /sessions | engagementId, startsAt, endsAt, breaks, capacity, mode, slotMinutes when applicable |
| PATCH /sessions/{id} | expectedVersion, delayMinutes or status. Enforce S1. |
| GET /sessions/{id}/availability | Remaining capacity and available slot starts, no patient details |
| POST /appointments | patientId, sessionId, source, optional slotStart, expectedFeePaise |
| POST /appointments/{id}/transitions | expectedVersion, targetStatus, reason when needed |
| POST /appointments/{id}/reschedule | expectedVersion, sessionId, optional slotStart, expectedFeePaise |
| POST /appointments/{id}/payments | expectedVersion, amountPaise, method |
| POST /payments/{id}/reversals | expectedVisitVersion, reason, refundConfirmed |
| GET /reports/day?date=YYYY-MM-DD | S4 totals filtered by assigned branch |

Provisioning, identity callbacks, practitioner verification, invitations, templates and leave need detailed contracts in M0–M1 before their implementation. No anonymous pilot routes for patient data.

## Write semantics

Apply [F01–F02](FAILURE_RECOVERY.md) including the API version in scope. Send Idempotency-Key for mutations. Scope by actor, organization, branch, operation and key. Bind to canonical request including resource ID. Retain replay results for at least 24 hours. Identical retries replay the original status and response after authorization. Changed input returns 422 KEY_REUSED. Concurrent in-flight reuse returns 409 IN_PROGRESS. On uncertain network outcome retry the original key. Never generate another booking automatically.

Booking returns 201 with appointmentId, sessionId, status, version, feePaise and either tokenNumber or slotStart. A stale fee returns 409 FEE_CHANGED and requires a new confirmation. A move returns both appointment IDs. Transitions return 200 and updated version.

Errors follow MedNearby's envelope. Example:

    {"error":{"code":"SESSION_FULL","kind":"conflict","requestId":"req_example"}}

Use 401 unauthenticated, 403 missing permission, 404 inaccessible or missing object, 409 state or availability conflict, 422 invalid request and 429 with Retry-After. Distinguish SLOT_TAKEN, SESSION_FULL, DUPLICATE_VISIT, VERSION_CONFLICT and INVALID_TRANSITION. Localize by code. Confirm the conflict kind with MedNearby before connecting clients.

## Revision 0.2 additions

All mutations require a key. Read-only POST search and status lookup do not. Require current authorization even when returning an old result. Include CSRF proof for cookie-authenticated requests. Versions are positive integers. Send current expectedVersion for all changes to existing visits and sessions. A reversal checks the linked visit version. Newly created bookings revalidate availability and quote without requiring the entire desk to have remained unchanged.

POST /operations/lookup under the branch prefix accepts original operation name and key in the body. Actor and scope come from active authorization. Return a minimal authorized receipt, 409 IN_PROGRESS, 409 KEY_EXPIRED or generic 404 for absent or hidden results. Never infer a failed booking solely from 404. Do not expose another actor's keys. Require no-store and redact request bodies.

| Outcome | Client action |
|---|---|
| 409 VERSION_CONFLICT, QUEUE_CHANGED or FEE_CHANGED | Refresh current authorized details and require explicit confirmation with a new key. |
| 409 SESSION_PAUSED, SESSION_CLOSED, SLOT_TAKEN, DUPLICATE_VISIT or SESSION_FULL | Refresh alternatives without switching patient, doctor or slot automatically. |
| 409 REVERSAL_REQUIRED | Stop action and direct to authorized owner. |
| 409 IN_PROGRESS, 503 RESOURCE_BUSY or unknown transport outcome | Follow F02. Preserve original intent, key and versions. |
| 401, 403 or inaccessible 404 | Clear affected view and recheck scope. Never display cached sensitive details after revocation. |
| 429 | Honor Retry-After. Never bypass by varying keys. |

### Future routes, unavailable in pilot

POST /holds accepts patientId, sessionId, slotStart when applicable and expectedFeePaise. Return 201 with holdId, expiresAt, serverTime, feePaise and version. POST /holds/{id}/confirm and POST /holds/{id}/release require expectedVersion and a separate idempotency key per command. Confirm also requires expectedFeePaise. Successful confirm returns the linked appointment. Release returns the terminal hold state. Authorized expired conversion returns 409 HOLD_EXPIRED. Invalidated or released returns 409 HOLD_UNAVAILABLE. No renewal route. Apply C04 and T23–T27 before exposing these routes.

### Owner correction

POST /appointments/{id}/correct-call accepts expectedVersion, reasonCode CALL_ENTERED_IN_ERROR and a reference to recorded practitioner confirmation bound to that visit and version. Verify owner step-up, assignment and evidence server-side. Reject missing proof, changed state or any recorded care with 409 CORRECTION_BLOCKED. Use the same mutation, practitioner and audit guards. Until confirmation capture is specified and implemented, keep this endpoint disabled and escalate unresolved cases. No generic status override.
