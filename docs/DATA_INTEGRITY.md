# Persistent invariants and corrections

Revision 0.2 · P01–P08. Each invariant needs a database constraint or a controlled transaction plus a reconciliation query. Test with the restricted application role and independent connections.

## I01 · Identity and calendar

- Include organization and branch in scoped foreign keys through patient link, assignment, session, place, claim, appointment and ledger. Reject mixed scopes even if individual IDs exist. Require non-null key components. Opaque account subject is unique with issuer. Phone and display name are never unique identities.
- Use one verified practitioner key across organizations. Resolve verification conflicts by manual review before linking. Suspend disputed links. Do not auto-merge practitioners with future sessions. Check existing overlaps first.
- Use UTC instants, preserve zone and branch-local service date at creation. Accept offset matching branch zone. Reject nonexistent and ambiguous wall times without explicit valid offset. Pilot sessions must start and end on the same local date. No implicit conversion of overnight sessions.
- Require positive bounded length, capacity and integer slot minutes. Breaks must be ordered, disjoint and contained. Generate from each uninterrupted interval. Require at least one usable place. Use half-open ranges and a database exclusion constraint for OPEN and PAUSED sessions per practitioner. Leave creation and generation both take the practitioner guard. Repeated template generation is keyed by template revision and occurrence, never overwrites bookings.
- Freeze a session's grid, branch, mode and capacity once published. Replace by pausing, resolving, closing and creating a new session. Delay is an estimate only. It cannot extend deadlines or alter booked times.

## I02 · One inventory model

| Entity | Required database rules |
|---|---|
| Place | Unique session + ordinal. Slot mode also unique session + start, with generated end. Token mode has no start. |
| Claim | Unique place while state is HELD or BOOKED. One current patient claim per session while HELD or linked to an active visit. Enforce through maintained status flags checked against lifecycle transitions. No clock expressions in index predicates. |
| Hold | HELD requires principal, expiry, patient link and quote. Retain original expiry and hold ID through conversion. Only one resulting appointment per claim. |
| Appointment | Unique claim, immutable session and patient, one predecessor at most and one successor at most. Successor must use same branch and patient. Reject cycles and self-links. |
| Serial | Unique session + issued number across all historical tokens. Increment under session guard. A rollback issues nothing. Never derive capacity from max serial. |
| Consultation | Only one IN_CONSULTATION per verified practitioner across branches. Validate practitioner against the session by foreign key. |

For a snapshot at time t, used = unexpired HELD claims + BOOKED claims linked to CONFIRMED, CHECKED_IN, IN_CONSULTATION, COMPLETED or NO_SHOW. Remaining = minimum of ceiling minus used and eligible free places. Exclude elapsed starts. Expose zero for non-open or ended sessions. Negative raw capacity is an incident, never hide it by clamping only.

Expired HELD rows still occupy the physical unique index until retired. Retire stale rows under the session guard before insert. CANCELLED and RESCHEDULED release their claim. COMPLETED and NO_SHOW preserve occupancy but remove the active patient marker. If a returning patient needs a new visit after completion, require explicit desk confirmation. No automatic retries as a new visit.

## I03 · Changes and provenance

The [booking state table](../specs/001-booking.md) is exhaustive. Every mutation has a positive monotonic version. Compare expected version and old state, require exactly one affected row, record actor, previous and next state, timestamp, reason code and operation reference. No generic status patch. Appointment version and availability revision are independent. A stale availability view triggers revalidation, never a blind overwrite.

A move records both terminal source and new confirmed visit in one transaction. Failures after marking the old visit roll back the entire move. Use deferred validation for any multi-row invariant needing commit-time checks. Enforce via restricted write interfaces or database constraints. Do not rely on a scheduled detector as the only control.

## I04 · Financial invariants

Store nonnegative integer INR paise within configured bounds. Reject floats, mismatched amounts, partial, zero or excess collections. Acknowledgement ID is unique. One successful collection per visit for pilot. One linked reversal at most, equal amount and currency, same organization and branch. Net sign follows entry type. No deletes, rewriting amounts or recalculating historical fees from current engagement.

Treat a reversal as final for that visit's collection. For a continuing payable visit after a mistaken reversal, flag owner review. Do not create a second charge or alter the ledger. Block unresolved cases from financial sign-off. A later correction workflow requires a separate spec. Store local posting date and UTC instant. Financial reports use posting dates, service reports use session dates. Test midnight, refunds on later days and zero-fee visits.

## I05 · Migration and repair

Use expand → backfill in resumable small batches → validate → switch readers → contract after the rollback window. Test old and new versions together. Rehearse lock impact on a synthetic production-sized copy. Use short migration lock budgets, stop on contention and keep long DDL off the booking path. Never automatically drop data on downgrade.

After deployment, restore and daily, reconcile by branch and session. Check claim cardinality, active duplicates, gaps between transitions and current state, history branches, serial monotonicity, overlaps, missing audit or outbox records and ledger sums. On violation block writes for affected scope, preserve evidence, compare source records and obtain two-person approval for a versioned repair. Dry-run expected counts, execute through the same guard protocol, rerun checks and record resolution. Never delete the apparent duplicate on guesswork.