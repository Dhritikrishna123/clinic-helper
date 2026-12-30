# M2-02 review and local verification

## Pre-implementation review

The working tree includes earlier uncommitted changes. This is an implementation review by the author. No separate reviewer has signed off. The [contract review](../specs/014-desk-reservations.md) was recorded before implementation.

| Area | Finding and resolution |
|---|---|
| Authorization | The guarded patient path already verifies account, session, membership epoch, active branch, owner MFA and organization entitlement. Extended these checks to appointment commands and lookup. Platform accounts have no booking override. The actor and branch come from authenticated scope. |
| Platform and demonstration | Suspension changes the organization entitlement and uses a conflicting organization lock. Account revocation advances the account epoch. Retain both. The local seed is for offline fixtures only. Never use it to generate visits outside the booking protocol. |
| Scheduling | Leave and verification serialize against practitioner use. Lock engagement and assignment before the patient and dated session. Re-read the session after waiting and sample database time after the place wait. |
| Occupancy | Availability was generated inventory only. Both day and session queries now subtract current claims under the scoped policy, exclude elapsed starts and preserve the configured ceiling. Booking confirmation always revalidates. |
| Recovery | Prior receipts and event allowlists supported registration only for this workflow. Added minimal booking projections, original status replay, historical serial and fee, scoped definitive rejections, cancellation history and outbox events. |
| Resource limits | Added per-process admission, checkout budget, attempt deadline checks and statement timeout reduction. Audit SQLSTATE propagation permits retries only on known aborts. Commit uncertainty still requires lookup. |

## Evidence from the local disposable primary

Run `./scripts/test-booking.ps1`. PostgreSQL 16.6, Uvicorn on a random loopback port, 100 concurrent real HTTP requests per burst from two synthetic receptionist sessions with 100 distinct patients and keys. Eight booking handlers admitted per web process. Test authentication fixtures replace interactive Keycloak sign-in. The transaction code, CSRF, database authorization, locks and uniqueness constraints are real.

| Final measured isolated run | Confirmed | Immediate business conflicts | Busy | Longest measured API request | Whole client burst |
|---|---:|---:|---:|---:|---:|
| Last token | 1 | 60 SESSION_FULL | 39 | 4.109 s | 6.16 s |
| Same slot with spare capacity | 1 | 63 SLOT_TAKEN | 36 | 3.891 s | 6.05 s |

All busy responses returned Retry-After. Reusing each original command and key yielded its business conflict. The primary contained 100 receipts per race, including exactly one success linked to one history entry. Each race produced one appointment, one claim, one success audit, one event and one revision increment. The slot session retained two other available places.

- T03. Test instrumentation took opposing transaction-scoped advisory locks after actual claim inserts in two different sessions. PostgreSQL detected a cycle (40P01) at a 75 ms detection interval. Three distinct transactions produced two successful confirmations. The normal test server instead reached lock timeout first (55P03). An injected PostgreSQL 40001 aborted after outbox insertion, then succeeded once. Repeated aborts stopped at three.
- T04. The isolated run returned 503 for a blocked session at 1.75 seconds and an exhausted pool at 1.20 seconds. A later request succeeded. A separate test waited for a real blocked writer before committing a pause. The writer then rejected the paused session.
- T05. Injected SQL failures after claim, serial, visit, history, audit, event and receipt writes. Zero partial state. Same-key retries succeeded. T07 closed the driver on each side of commit. Lookup distinguished the two outcomes and a same-key retry left one visit.
- A07-A09 and T22. Tested a duplicate patient race, changed intent, cached rejection, fee reduction to zero, stale versions, cancellation and late release. Serial 4 reused serial 2's physical place. The original claim stayed cancelled. Cross-branch access, grant revocation, a doctor write, invalid CSRF and origin were rejected.
- All 14 isolated tests passed. The full shared test suite passed 52 tests. On the shared primary both bursts returned 1 success, 59 direct conflicts and 40 busy responses, all resolved by original-key retry.

## Limits

The local burst results show meaningful contention. These checks establish correctness for tested cases, not production capacity or an end-to-end latency guarantee. Repeat on deployment hardware with multiple processes, representative traffic and network failure testing before launch. No public checkout holds, payment handling, rescheduling, checked-in visits or queue operations were enabled. The booking form, fee reconfirmation and retry UX remain M2-03.
