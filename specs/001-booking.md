# 001 · Appointment desk

Baseline 0.2 implements the scope of P01–P08 in the [PRD](../docs/PRD.md). See [acceptance cases](001-acceptance.md).

## S1 · Prepare the day

Operator provisions an organization and enables appointments. Owner invites members to specific branches. Membership is checked on every request. An owner records a practitioner, registration authority and number. A platform operator verifies the link to the practitioner before activation. An account login is optional for desk booking. Only a verified linked doctor account can run the doctor's view. Shared contact information never links accounts automatically.

An engagement assigns practitioner, organization, permitted branches, default fee and booking mode. Generate dated sessions from a weekday template and finite date range. Store local timezone, start, end, breaks, mode, capacity and optional slot duration. Require positive capacity and duration for slots. Require breaks inside a session with no overlap. Intervals include start and exclude end. Reject overlapping active sessions for the same verified practitioner anywhere, including across independent tenants. Reveal only that the practitioner is unavailable. Adjacent sessions are valid.

Generate full slots from the start of each uninterrupted work interval. Drop trailing partial slots. Enforce the smaller of session capacity and usable slot count. Token sessions use a capacity without promised times. Only OPEN sessions accept bookings. PAUSED blocks new bookings during disruption. CLOSED is final and requires all visits resolved. Leave blocks new sessions and pauses affected open ones for explicit resolution. Never rewrite a booked session through a template edit.

## S2 · Identify and reserve

Search within the assigned branch by normalized phone, exact local patient reference or name. Show minimal disambiguation details. Require a display name and either a contact phone or a recorded no-phone exception. Collect birth year only when useful. A shared family number can return multiple people. Require explicit selection or creation. Prevent automatic merges and cross-organization search.

Choose practitioner, dated session, source PHONE or WALK_IN, patient and, for slots, an available start time. Show the fee before committing. Reject past slots, ended sessions and a second active booking for the same patient in a session. Direct desk booking creates CONFIRMED, snapshots the quoted fee and returns a reference plus slot or serial. No tentative hold in the pilot.

Token numbers increase within one session and are never reused. Cancellations release capacity. Completed visits and no-shows still consume places. A reopened place gets the next serial, which may exceed capacity numerically. Walk-ins obey the same rules. No override for a full session.

## S3 · Run the queue

| From | Action and actor | To |
|---|---|---|
| CONFIRMED | Desk checks arrival | CHECKED_IN |
| CHECKED_IN | Assigned doctor or desk acting on doctor's instruction calls next | IN_CONSULTATION |
| IN_CONSULTATION | Assigned doctor or desk confirms visit ended | COMPLETED |
| CONFIRMED | Desk records absence after scheduled slot start or token session end | NO_SHOW |
| CONFIRMED, CHECKED_IN | Desk cancels with reason | CANCELLED |
| CONFIRMED, CHECKED_IN | Desk moves to another available session or slot | RESCHEDULED plus linked new CONFIRMED visit |

Desk includes authorized owner. All other transitions fail. Only one consultation per practitioner may be active. Call the earliest checked-in serial or slot, skipping absent patients. A late arrival joins in original order after the current visit. Record delay in minutes on the session. Keep original bookings and display the updated estimate internally. No automatic outbound messages.

Rescheduling requires the same patient, organization and branch. Lock both sessions in stable ID order and reserve and release together. Preserve history. If the target fills, keep the original unchanged. Paused sessions allow completion, cancellation and moves out. Resolve every booking before closure. A whole-session disruption presents an action list for staff to contact affected patients manually.

## S4 · Desk fees and reporting

Apply [020](020-payment-policy.md) and [021](021-finance-api.md) for M4 policy, posting and allocation details. Record one full payment in integer paise for a confirmed, checked-in, active or completed visit. Record method CASH or UPI, collector and time. Record UPI only after staff verifies receipt externally. Zero fee needs no payment. Collection creates a unique internal acknowledgement. No tax invoice or gateway processing. A paid move, cancellation or no-show requires an owner-recorded full reversal first, with reason and external refund confirmation where applicable. Preserve original entries and prevent a second reversal.

Report visits by session local date, branch, practitioner and status. Exclude replaced visits from completed totals. Show booked fee, outstanding completed fees and net collections separately. Net collections use payment and reversal posting dates, even across midnight. No patient names in aggregate reports.

## S5 · Concurrent desk and public activity

All desk commands follow [C01–C06](../docs/CONCURRENCY.md) and [F01–F02](../docs/FAILURE_RECOVERY.md). A quote or open form does not reserve capacity. A confirmed desk booking creates one BOOKED claim and one CONFIRMED visit. Future authenticated checkout first creates a HELD claim. The same place cannot be occupied twice. Version conflicts require refresh. No offline write queue.

While paused, finish an already active consultation, resolve absences when eligible, cancel or move out. No check-in, new consultation or new booking until resumed. Check-in may occur after the booked time while still CONFIRMED and OPEN. Never auto-mark no-show. Desk must explicitly resolve outstanding arrivals before closing. Eligible checked-in visits may finish after the session end.

### Interrupted visits

If a checked-in patient leaves before being called, use CHECKED_IN → CANCELLED with reason LEFT_BEFORE_CALL, including during a pause. Require the normal reversal on paid visits. A patient still waiting remains checked in or explicitly moves. Never mark a checked-in visitor absent just to close a session. An IN_CONSULTATION visit interrupted by a real disruption must remain visible for supervisor resolution. Do not automatically complete or release it on logout, crash or timeout. If the call was entered in error and no consultation occurred, require owner correction with fresh MFA, practitioner confirmation, expected version and audit reason. Restore CHECKED_IN under the exclusive practitioner guard. This is a dedicated correction, never an ordinary backward transition. If care started, retain the active visit until its actual outcome is confirmed.
