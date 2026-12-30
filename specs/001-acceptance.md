# Acceptance scenarios · 001

All cases are specified and unexecuted. Use synthetic organizations East and West, two East branches, a verified visiting doctor linked to both organizations and separate desk accounts. Run database races with independent connections to PostgreSQL. Check persisted rows and response bodies.

| ID | Setup and action | Required result |
|---|---|---|
| A01 | East desk substitutes another branch or West ID in lookup, queue, payment and replay requests. | No inaccessible data or mutation. Scoped object requests return 404. Audit denial without patient content. |
| A02 | Disable appointments or revoke membership during a session. Attempt a fresh write and a retry. Test operator, doctor and receptionist permissions separately. | Access stops immediately. Operator cannot browse patients. Reception cannot verify doctors. Doctor cannot see another list or fees. |
| A03 | Activate an unverified doctor, then verify and concurrently create overlapping East and West sessions. | Activation blocked until verified. Exactly one conflicting session succeeds. Losing response reveals no other tenant. Adjacent session succeeds. |
| A04 | Generate 09:00–10:00 with break 09:20–09:30 and 15-minute slots. Add leave after a booking. | Starts 09:00, 09:30, 09:45. Leave pauses the session, keeps bookings and lists unresolved visits. |
| A05 | Register two relatives sharing a phone and a walk-in without one. Search and select the second relative. | Distinct references, required no-phone reason, correct selected patient and no automatic merges. |
| A06 | Two desks submit different patients for the last token simultaneously. | One 201, one 409 SESSION_FULL, one occupied place and one booking event. |
| A07 | Two desks target one slot with spare session capacity. Then try a second active place for the winning patient. | One booking, SLOT_TAKEN for loser, DUPLICATE_VISIT for second place. |
| A08 | Lose response after commit. Retry identical key and body, then change body under same key. | Original ID and response replayed once per retry, one persisted visit and event. Changed body returns 422. |
| A09 | Cancel token 2 of 3 in a full session and book a walk-in. In another open session change the fee before submission. | New serial 4, three occupied places. Changed quote requires reconfirmation. |
| A10 | Check in 3 then 2 while 1 is absent. Call next, then check in 1 and call again before completion. | 2 starts. Concurrent consultation rejected. 1 is next after completion. Delay leaves serials unchanged. |
| A11 | Attempt early no-show, skip check-in, or submit stale version. Then record valid absence. | Invalid writes fail without state changes. Valid no-show consumes capacity. |
| A12 | Move a checked-in visit while another desk takes the target's final place. Retry with an available destination. | Failed move preserves original. Success links exactly two visits and releases old place atomically. |
| A13 | Pause a booked session and try new booking and closure. Resolve all visits then close. | New bookings and premature closure fail. Closed session remains read-only for scheduling. |
| A14 | Record 50000 paise twice under separate keys. Attempt paid cancellation. Reverse next local day, retry reversal and cancel. | One collection, cancellation blocked until reversal, one reversal. Net daily entries +50000 and −50000. |
| A15 | Inject failure between visit write and audit insertion. Inspect logs, reload desk and retry. | No partial visit, audit or event. Retry succeeds once. Logs contain no phone, name or request body. |
| A16 | Run booking by keyboard and mobile, lose connection during commit and restore it. | Accessible states and focus as specified in design. Reconciliation never creates a duplicate. |

## A17 · Configurable desk payments

Apply the policy, role, refund and allocation cases in [020 P4](020-payment-policy.md). Existing bookings keep their terms and all posting totals reconcile.
