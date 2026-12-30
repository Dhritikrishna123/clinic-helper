# Concurrency and conflict resolution

Revision 0.2 · P04–P07, P08. [Data invariants](DATA_INTEGRITY.md) and [failure handling](FAILURE_RECOVERY.md) are part of this contract. Desk transactions ship first. Sections marked public are mandatory before online holds can be enabled.

## C01 · One authority for every channel

PostgreSQL primary decides. A displayed time, cached count, UI selection or Redis entry conveys no rights. A database row lock lasts only through a short transaction. A checkout hold is a committed, expiring claim. Never keep a connection, transaction or mutex open while waiting for a person, provider or network call.

Each dated session has a permanent guard row and a finite inventory of places. A slot place identifies a generated interval. A token place is an internal reusable capacity unit independent of the visible serial. Both modes enforce a session ceiling in addition to place uniqueness. Count current claims once, including completed and absent visits. See I02. Reservations, moves, cancellations, check-in, leave, fee edits, transitions, hold cleanup, imports and repair jobs must all use the same writer protocol. No direct bulk writes bypassing guards.

## C02 · Serialization and lock order

Use READ COMMITTED with explicit guards. A query preceding a wait can be stale. After acquiring all guards, run fresh reads on the primary and discard stale ORM state. Never base a decision on a cached relationship or an unlocked count. PostgreSQL documents [snapshot semantics](https://www.postgresql.org/docs/current/transaction-iso.html) and [lock conflicts and deadlocks](https://www.postgresql.org/docs/current/explicit-locking.html).

Discover candidate IDs without locking within authorized scope. Acquire the complete required set in the following order. Sort each class by immutable UUID bytes, including both sides of a move. Take the strongest required lock initially. Skip genuinely unused classes. If discovery changes, roll back and rediscover from the start. Never add a lower-ranked lock late.

| Rank | Resource and discipline |
|---|---|
| 1 | Security guards in order account, login session, organization entitlement, membership, branch grant, practitioner assignment or patient delegation. Shared for use, exclusive for changes. Admin actions include both actor and target in sorted sets. |
| 2 | Transaction-scoped nonblocking advisory lock derived from the full idempotency scope and key, then durable operation row. Collision means temporary busy only. Never use a session-scoped lock with pooling. |
| 3 | Verified practitioner guards across tenants. Shared for ordinary booking. Exclusive for session creation, leave, schedule mutation, practitioner suspension, call-next and consultation end. Then engagement guards, shared for quotes and exclusive for edits. |
| 4 | Patient branch links, then per-principal hold quota rows when needed. Use shared locks for validation and exclusive for modification. Ensure quota row exists at provisioning. |
| 5 | All affected dated session guards exclusive. Lock once for same-session moves. A new session is serialized by rank 3. |
| 6 | Places, existing claims, appointments, then payment roots in that order, sorted within each class. Insert immutable history, audit and outbox last. |

Lock existing parents before inserting dependent rows. Include implicit foreign-key and unique-index contention in review. Never take an exclusive lock on an entire organization to make an appointment. Guards for resources that do not yet exist must have a stable parent or unique constraint. Shared security checks cannot silently upgrade to exclusive. Use a separate transaction for session activity refresh. No cascade or trigger may lock an earlier class. Cross-tenant practitioner guards expose only busy or available through a narrow scheduling interface.

Revocation waits for already authorized writes holding shared guards. A committed revocation wins over any later authorization check, including replay. Do not promise to retract responses already sent. Recheck time-based validity after waits. Never wait on a user while holding a guard.

## C03 · Desk reservation transaction

1. Authenticate, validate shape, derive scope and lock through rank 2. Check replay per F01. Read candidate resources under tenant scope.
2. Lock through rank 6. Check permission again, active links, engagement, session state, occupancy, duplicate patient and current fee. Sample database clock_timestamp() after waits. Use that instant for one decision. A request queued before a cutoff has no priority. A rollback makes no claim.
3. Retire expired holds in this session under its guard. A slot must match an exact generated start and cannot start before the decision instant. No bookings at or beyond session end. Token admissions stop at session end. Reject invalid breaks, mode or session combinations.
4. On a valid request occupy the chosen place or lowest free token unit. Allocate the next serial on confirmation only. Increment session availability revision, persist appointment, initial history, quote, operation result, audit and outbox. Commit before returning success. Failure rolls back all business changes.
5. Never skip a locked session to claim another slot. Releasing a place requires the expected current claim ID. Old cleanup tasks cannot free a replacement.

## C04 · Public hold lifecycle, disabled in pilot

Only verified self or authorized delegate, bound to one organization, branch, patient, session, selected place, quote and authenticated principal. Require a fresh unpredictable hold ID. Possession alone is insufficient. One live hold per principal per organization and one live claim per patient per session across channels. Serialize quota checks on the principal guard. Count unexpired holds by fresh query. A cleanup worker never needs to acquire a principal guard after locking a session.

| Command | Preconditions under guards | Result |
|---|---|---|
| Create | Same availability rules as direct booking. Session OPEN. Slot still in future. | HELD, expires at earliest of database decision + 5 minutes, slot start or session end. Reject zero duration. No serial yet. |
| Confirm | Matching owner, patient authorization, active engagement, OPEN session, exact current hold, unchanged terms and decision strictly before expiry | Convert same claim to BOOKED and create one CONFIRMED visit. No second capacity debit. |
| Release | Matching authorized holder and expected HELD claim | RELEASED. Repeated release cannot cancel a confirmed booking. |
| Expire | Decision at or after expiresAt | EXPIRED even if cleanup has never run. Late confirm fails. |
| Invalidate | Pause, leave, scope loss or safety suspension | Block conversion immediately. Retire under session guard on pause. On membership loss, revoke access immediately and let inaccessible holds expire within their original limit. |

No renewal by polling, retry, refresh or duplicate tabs. Database time is authoritative. Display server time and expiry to correct client skew. Never use transaction-start time for final validity. A conversion serialized just before expiry can commit afterward. If the transaction aborts, the next decision uses a new clock sample. Compare-and-set current claim and state. A second confirm with another key can return the same linked result to an authorized holder, never another visit. Never rebook after expiry, even if the place is still free.

A confirmed booking retains its price. Honor an active hold's original quote until expiry. A mismatched submitted quote returns FEE_CHANGED without conversion. Invalidate holds before material schedule changes. An expired hold in another session does not consume principal quota. Cleanup scans due IDs without owning claim locks, then processes one guarded session per transaction. Expiry is evaluated on reads and writes independent of the worker. Stale jobs are harmless. Alert on clock drift and suspend time-sensitive writes during unsafe database clock jumps.

## C05 · Competing commands

| Race | Resolution |
|---|---|
| Last place across channels | First valid protected claim wins. Loser gets SLOT_TAKEN for a specific place or SESSION_FULL for capacity. No queue jumping. |
| Move A→B and B→A | Lock the union in sorted order. Evaluate target before releasing source. Two full sessions reject both independent moves. No implicit swap or waiting for the other request. |
| Move within session | Only a different available slot is valid. Exclude the source from ceiling and duplicate checks. Replace atomically. Identical target is a rejected no-op. |
| Cancel versus check-in or two staff edits | Require expectedVersion under lock. First legal change increments it. Stale writer receives VERSION_CONFLICT and must refresh. Never silently overwrite. |
| Payment versus cancellation or move | Lock visit before payment. Payment first requires reversal. Terminal visit first rejects collection. D33 advances a separate financial version on every financial event. Require both that expected version and the care version for every posting. Recheck the ledger after acquiring the visit lock on all release paths. |
| Pause or leave versus booking | Earlier committed booking survives with a resolution task. Pause first blocks new claims. Reopening requires leave cleared. No resurrection of invalidated holds. |
| Two callers across branches | Exclusive practitioner guard plus unique active consultation. Recompute eligible queue head under session lock. Reject stale candidate with QUEUE_CHANGED. Never silently call a different patient. |
| Duplicate patient or stale fee | Return DUPLICATE_VISIT or FEE_CHANGED. Do not disclose identities to unrelated actors. Require explicit new intent for changed terms. |
| Session closure versus outstanding work | Require no unresolved visits or live holds. Closed sessions do not reopen. A correction is a linked audited action. |

Validate authorization before any conflict detail. Then replay, resource version, legal state and deadlines, fee, duplicate, selected place and total capacity in that order. No automatic reassignment of doctor, time, branch or patient. Keep unsent fields in memory only while still authorized.

## C06 · Deadlock and starvation budget

Initial targets for interactive writes: 400 ms per lock wait, 1.5 s per statement, 2 s per attempt, 5 s total including pool waits and jitter. Enforce a monotonic application deadline plus database timeouts set transaction-locally. A statement timeout alone does not bound a multi-statement transaction. Cancel, roll back and discard uncertain connections. No sleeps inside an open transaction.

Retry whole transactions only for confirmed aborts 40P01 (deadlock), 40001 (serialization) and 55P03 (lock unavailable). Maximum three attempts total. Randomize waits within 25–75 ms then 75–200 ms, release the connection first and stop if budget is insufficient. Reuse original key, expected version and quote. Never retry a business conflict as a fresh command. Unknown commit follows F02.

Return 503 RESOURCE_BUSY with Retry-After on exhaustion. A timeout may happen before database deadlock detection. Measure both. No fairness guarantee. Protect the desk with separate worker concurrency budgets and bounded administration batches. Repeated starvation triggers investigation of lock graphs, foreign keys, indexes and slow queries. Never disable a constraint to resolve contention.
## M2-02 implementation notes

For the desk-only lifecycle, booking_claims with state CONFIRMED represent occupied inventory. The patient and place live on the claim. Deferred mutual references enforce exactly one linked visit and matching scope and state at commit. Partial unique indexes cover both live positions. All claims and serials survive cancellation. Rank 5 uses the permanent dated_sessions row. The serial update and availability revision are transactional. A savepoint rolls back a rejected attempt before its scoped receipt is committed. Session activity never extends from this path.

The eight-writer admission limit is per web process. It buffers bursts without occupying database connections. The API deadline starts at middleware entry. Admission waits up to 3.6 seconds, with a bounded pool checkout and a reserved retry budget. Before SQL, shrink the statement timeout to remaining attempt time when necessary. A client/network outage or stalled commit can still leave an uncertain outcome. Never infer rollback from wall time. Deployments need separate load tests and infrastructure timeouts.
