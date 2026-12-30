# M3-02 P05 · Changes at the desk

Read S3 and interruptions in 001-booking, A12/A13, C02/C05/C06, I02/I03, T02/T03/T08/T15, 014 and 017. These working decisions extend the active branch queue. No public holds, messages, payments, transfers across branches, automated swaps or override of active care. M4 must require owner reversal before any paid move, cancellation or absence. There is no collection API or ledger yet.

## R01 · Cancellation and moves

Owner or reception only. In Queue show Cancel visit and Reschedule on CONFIRMED and CHECKED_IN even while paused. Use explicit patient and visit review. POST appointments/{id}/transitions with targetStatus CANCELLED, expectedVersion and explicit reason PATIENT_REQUEST, CLINIC_CLOSURE, DUPLICATE or OTHER. CHECKED_IN permits only LEFT_BEFORE_CALL. Return original cancellation response. No action on active care or terminal visits.

POST appointments/{id}/reschedule with expectedVersion, sessionId (destination), expectedFeePaise, slotStart with offset for SLOT only. 200 MoveResult {previousAppointmentId,appointmentId,sessionId,status:CONFIRMED,version,feePaise,tokenNumber or slotStart}. X-Appointment-Status reflects the successor at projection. Keep patient, branch and source. No preserved check-in. New token serial. Retain both history events and immutable linked references. Return RESCHEDULED for original on subsequent booking recovery. Display replacement reference and refresh both schedule and queue. Original remains intact on failed move.

Choose day, then session from GET desk?day=YYYY-MM-DD (IST). Include same session if SLOT. Fetch GET sessions/{id}/availability?replacementFor={originalAppointmentId} for same-session SLOT only to expose usable unoccupied times even at ceiling. Other destinations use normal availability. Always require explicit choice of time or token session and show target doctor, date, time and fee including zero. Reject unchanged target (UNCHANGED_TARGET), paused/closed destination, stale fee, duplicate, occupied time or exhausted capacity with no automatic change of patient or destination.

## R02 · Disruption

Owner only PATCH sessions/{id} with expectedVersion and status PAUSED, OPEN or CLOSED. Return {sessionId,status,version}. OPEN to PAUSED. PAUSED to OPEN requires active practitioner assignment and no overlapping leave. OPEN or PAUSED to CLOSED requires no CONFIRMED, CHECKED_IN or IN_CONSULTATION (UNRESOLVED_VISITS). No reopening CLOSED. Show affected names and references in the existing restricted queue for manual follow-up, no automated contact. On pause allow only eligible absences, completion of actual care, move out and cancellation. No call, delay or check-in. Doctor cannot edit schedule. Expose no additional patient data. Keep 016 disabled.

## R03 · Recovery and consistency

Use booking and queue styles, keyboard focus, phone layout. Deliberate confirmation for each mutation. Use active session authentication, scoped grants, CSRF, Origin, idempotency, same-key retry for unknown/busy, no automatic rewrite on conflict. Disable pending edits. Lock clears sensitive state. Refresh after failure or success. Denial or scope loss clears the panel. Include resource in fingerprint. Preserve immutable 2xx and business rejection receipts after authorization. No caching or browser storage of personal data.

## R04 · Transaction and acceptance

Discover immutable IDs in scope. Lock union by rank and UUID per C02, strongest first. Re-read source version and state and target, quote, duplicate, place and ceiling after waits. Validate destination before release. Same-session different SLOT excludes original from ceiling/duplicate. Both history rows, release and new claim, link, audit, outbox and receipt commit together. C06 bounded retry only on rollback. No status override. Verify on real PostgreSQL and restricted HTTP: two cancellations and cancellation vs check-in, cancelled source vs move, same-slot contending moves and competing direct booking, opposite full and spare moves, same-session at ceiling, stale replay, failed target, forced database deadlock, pause vs booking, leave and closure, no partial writes or cross-branch reads. Test browser phone, keyboard, denial, busy recovery and conflict. Exercise integrated stack with synthetic data.
