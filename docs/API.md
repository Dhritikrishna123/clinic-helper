# Pilot HTTP contract

[M1 remediation and staff workflows](../specs/007-m1-remediation.md) take precedence where earlier M1 requirements conflict.


Consult the [OpenAPI snapshot](../contracts/openapi.json) for implemented route names and schemas. Later milestone sections below refine the initial contract. Use camelCase JSON, ISO 8601 timestamps with offsets and opaque string IDs. All scoped routes use /api/v1/organizations/{orgId}/branches/{branchId} as prefix. Resolve permissions independently of path input.

| Route under prefix | Fields or result |
|---|---|
| GET /desk?day=YYYY-MM-DD | Branch sessions and availability filtered by role. Load queue items separately. |
| POST /patients/search | Body includes query and optional cursor. Return scoped candidates and nextCursor. |
| POST /patients | displayName, phone or noPhoneReason, optional birthYear. Return patientId. |
| POST /engagements | practitionerId, feePaise, defaultMode. Require owner and verified link. |
| POST /sessions | engagementId, startsAt, endsAt, breaks, capacity, mode, slotMinutes when applicable |
| PATCH /sessions/{id} | Change session status with expectedVersion. Use the queue for delays. |
| GET /sessions/{id}/availability | Remaining capacity and available slot starts, no patient details |
| POST /appointments | patientId, sessionId, source, optional slotStart, expectedFeePaise |
| POST /appointments/{id}/transitions | expectedVersion, targetStatus, reason when needed |
| POST /appointments/{id}/reschedule | expectedVersion, sessionId, optional slotStart, expectedFeePaise |
| GET /payments?day=YYYY-MM-DD or ?sessionId=uuid | active desk and owner visits |
| POST /payments/{appointmentId} | action, expectedVersion, appointmentVersion, amountPaise and [action fields](../specs/021-finance-api.md) |
| GET and POST /payments/settings | owner, revisioned clinic defaults, branch and engagement overrides |
| GET /payments/report?day=YYYY-MM-DD | owner only, active branch, service and posting totals |

Provisioning, identity callbacks, practitioner verification, invitations, templates and leave need detailed contracts in M0–M1 before their implementation. No anonymous pilot routes for patient data.

## Session activity and patient history

- POST `/api/v1/context/activity` accepts an authenticated foreground activity signal with the current CSRF proof and trusted origin. Success returns 204. Context polling does not renew idle time.
- POST `/patients/visits` under the active branch accepts a JSON body with `patientId`. Owners and receptionists can retrieve up to 20 visits ordered by service day and booking time, newest first. Results include cancelled and rescheduled appointments and any available receipt details. Access is audited.
- Payment listings include `serviceDay` and nullable `collectedAt`. Use full identifiers for requests. Short labels are display aids.

## Write semantics

Apply [F01–F02](FAILURE_RECOVERY.md) including the API version in scope. Send Idempotency-Key for mutations. Scope by actor, organization, branch, operation and key. Bind to canonical request including resource ID. Retain replay results for at least 24 hours. Identical retries replay the original status and response after authorization. Changed input returns 422 KEY_REUSED. Concurrent in-flight reuse returns 409 IN_PROGRESS. On uncertain network outcome retry the original key. Never generate another booking automatically.

Booking returns 201 with appointmentId, sessionId, status, version, feePaise and either tokenNumber or slotStart. A stale fee returns 409 FEE_CHANGED and requires a new confirmation. A move returns both appointment IDs. Transitions return 200 and updated version.

Errors follow MedNearby's envelope. Example:

    {"error":{"code":"SESSION_FULL","kind":"conflict","requestId":"req_example"}}

Use 401 unauthenticated, 403 missing permission, 404 inaccessible or missing object, 409 state or availability conflict, 422 invalid request and 429 with Retry-After. Distinguish SLOT_TAKEN, SESSION_FULL, DUPLICATE_VISIT, VERSION_CONFLICT and INVALID_TRANSITION. Localize by code. Confirm the conflict kind with MedNearby before connecting clients.

## Revision 0.2 additions

All mutations require a key. Read-only POST search and status lookup do not. Require current authorization even when returning an old result. Include CSRF proof for cookie-authenticated requests. Visit versions are positive. Policy and financial streams start at zero. Send current expectedVersion for all changes to existing visits and sessions. A reversal checks the linked visit version. Newly created bookings revalidate availability and quote without requiring the entire desk to have remained unchanged.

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


## M2-01 recovery

The first supported branch operation is patient.create. Submit a JSON object containing operation and key to POST /api/v1/organizations/{org_id}/branches/{branch_id}/operations/lookup. Use the same authorized account and active branch, Origin and X-CSRF-Token. A successful lookup returns 200 with statusCode 201 and patientId. No patient fields or key are returned. An unknown operation is a validation error. The route cannot enumerate arbitrary historical receipts. For OUTCOME_UNKNOWN (503) use the original key and follow [011](../specs/011-desk-recovery.md). Treat a missing receipt as unresolved.

## Platform administration

GET /api/v1/platform/overview takes view (clinics, doctors or security), q (at most 80 characters) and zero-based page. The API returns up to ten matching items, more, actual totals and granted capabilities. Audit history is the latest 25 platform events. No patient or visit data. Session controls use opaque account IDs. POST /api/v1/platform/controls/{target} accepts action (pause, restore or revoke) and expectedVersion. Use organization version for appointment access and account revocation epoch for clinic sign-out. Use Origin, CSRF and a fresh command key. Reuse that key only for an identical intent. A version conflict requires a fresh read. Doctor verification and suspension use the existing practitioner verification route.

## M2-02 direct desk reservations

With the selected organization and branch prefix, POST /appointments as an owner or receptionist using the existing Origin, CSRF and Idempotency-Key headers. Required fields are patientId, sessionId, source (PHONE or WALK_IN) and integer expectedFeePaise. Include slotStart with its UTC offset for SLOT sessions only. Response 201 contains appointmentId, sessionId, version, status, feePaise and tokenNumber or slotStart. GET /sessions/{sessionId}/availability returns feePaise (including zero) for the active owner or receptionist. Doctor reads omit it. Never infer fees from display names. Pass the reviewed quote as expectedFeePaise. The active organization and branch must match the URL even if the user has both grants. Availability is advisory.

B07. Read X-Appointment-Status on every successful create response. Its value comes from the scoped appointment at response projection. A retry can return the historical CONFIRMED body with a CANCELLED header. Show the cancellation and reference without a usable token or time. Missing or unfamiliar status requires manual verification. Preserve this header through reverse proxies. Deploy the API before the desk. A status snapshot cannot predict later changes. The session list now separates capacity (ceiling) from remainingCapacity. An empty slot list on a token session does not indicate exhaustion.

POST /appointments/{appointmentId}/transitions supports CANCELLED only in this milestone. Provide targetStatus, expectedVersion and one of PATIENT_REQUEST, CLINIC_CLOSURE, DUPLICATE or OTHER as reason. Success returns 200 with the new version. The inactive claim and its serial remain historical. Never retry a different selection under the original key.

POST /operations/lookup supports appointment.create and appointment.cancel with key. Return only statusCode plus appointmentId/status/version or code. Recheck the original authority first. A 404 is inconclusive. An identical command replays its original outcome, even if the appointment was later cancelled. 409 SESSION_ENDED, SLOT_PAST, FEE_CHANGED, DUPLICATE_VISIT, SLOT_TAKEN and SESSION_FULL require an explicit new decision. INVALID_SLOT is 422. Use Retry-After and the original key after RESOURCE_BUSY. Recover OUTCOME_UNKNOWN by lookup before retry.

## M3-01 session queue

Use the active organization and branch prefix. GET /sessions/{sessionId}/queue returns a no-store session snapshot with version, status, delayMinutes and ordered non-cancelled items. The authenticated staff view shows name, local reference, original time or token, version, status and no-show eligibility. Booking recovery can now return CHECKED_IN, IN_CONSULTATION, COMPLETED and NO_SHOW in X-Appointment-Status. A historical creation receipt is unchanged.

POST /sessions/{sessionId}/queue accepts the dedicated [queue command](../specs/017-queue.md) using Origin, CSRF and Idempotency-Key. The existing cancellation endpoint stays separate. CHECK_IN and NO_SHOW require desk permissions. CALL_NEXT, COMPLETE and DELAY also admit the assigned verified doctor. Visit actions name the exact appointmentId and its expectedVersion. DELAY uses the session expectedVersion and delayMinutes. On 200 re-read the queue. The response describes that command, not subsequent changes. For 409 QUEUE_CHANGED, CONSULTATION_ACTIVE, TOO_EARLY, VERSION_CONFLICT or INVALID_TRANSITION, refresh before reviewing a new action. On lost reply, IN_PROGRESS or RESOURCE_BUSY, retry only the unchanged command with its original key for authorized receipt replay. The appointment lookup endpoint does not expose queue receipts. Never infer completion, cancellation or permission to call someone else from a timeout.

## M3-02 · Session changes

Use the authenticated organization and branch prefix and existing CSRF, Origin and Idempotency-Key rules. See [018](../specs/018-session-changes.md) for bodies and transitions.

- POST appointments/{id}/transitions cancels a confirmed visit with a reason or a checked-in visit with LEFT_BEFORE_CALL.
- POST appointments/{id}/reschedule validates expectedVersion, destination sessionId, expectedFeePaise and slotStart for SLOT. A 200 links previousAppointmentId and appointmentId. X-Appointment-Status describes current replacement state on replay. A failed move leaves the original intact.
- GET sessions/{id}/availability?replacementFor={id} gives the original visit capacity credit only for its own SLOT session. An availability read never reserves inventory.
- PATCH sessions/{id} accepts expectedVersion and status for owners. Resolve outstanding visits before closing. Resume requires an eligible doctor without overlapping leave.
- Retry an uncertain result with the same key and exact request. After a definitive conflict refresh and review before a fresh action.

## M3-03 · Staff views

GET desk?day=YYYY-MM-DD includes integer delayMinutes in each session. The estimate never shifts original booking times. Use GET sessions/{id}/queue for current visit state. Desk and owner team reads require the active organization and branch after grant validation. A grant on a different selection returns NOT_FOUND and no session or staff data. Linked doctor schedule filtering and the separate queue checks both apply.

## M4 · P06

Follow [021](../specs/021-finance-api.md) and D33 for all reads, postings, settings and report fields. The visit endpoint handles collection through reversal. Never resend under a new key after a lost response. Query the scoped visit and retry only the original body and key while unresolved. Use separate keys for each review decision. The queue paymentHint is for desk and owner only. Use the ledger for authoritative balances. Active assignments and policies can change between renders.

Revision 023. See [reception follow-up](../specs/023-reception-followup.md) for R1–R6. Explicit staff activity can renew idle time without treating polling as activity. Branch visit history and desk receipts use existing role boundaries.
