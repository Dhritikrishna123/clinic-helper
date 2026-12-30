# Verification plan

See the [evidence log](IMPLEMENTATION.md) for completed checks and remaining release gates. This plan extends [A01–A16](../specs/001-acceptance.md). A case passes only with evidence of response, durable state and absence of unauthorized data or duplicate side effects.

## Harness and gates

Use a disposable PostgreSQL instance matching production, production migrations, real restricted roles, separate database connections and at least two API processes. No SQLite substitute for locks, exclusion or row security. Control interleavings with barriers before lock acquisition, after validation, before commit and after commit before response. Do not rely on arbitrary sleeps. Give every test a hard watchdog, capture sanitized wait graphs on failure and assert no leaked connections or open transactions.

Run ordinary and reversed arrival orders, repeat deterministic collisions 100 times in nightly CI and retain random seeds. Use a reference model for generated sequences across slot and token modes. Compare occupancy, versions, permitted transitions, patient uniqueness, queue ordering, linked history, audit and ledger after every commit. Mock external providers only. Use synthetic data and isolated credentials. Never inject faults into production.

| Gate | Minimum evidence |
|---|---|
| M0 | Threat review, permission matrix, identity and pool isolation tests, safe telemetry and migration rehearsal |
| M1 | A01–A05, T09–T13, T16 and T21 applicable to enabled features |
| M2 | A06–A09, A15, T01–T08, T14 and T22 for desk flows |
| M3–M4 | A10–A14, A16, T15, T17 and all earlier regressions |
| M5 | Entire enabled suite, L01 measurements, operational drills T18–T20 and independent access review |
| Public release | Hold variants, T23–T28 and approved delegation contract. Payment tests additionally gate gateway enablement. |

## Race and recovery cases

| ID | Requirement and controlled interleaving | Pass condition |
|---|---|---|
| T01 | C01, I02. Release 100 writers for a final token or identical slot. | Exactly one success. Other operations resolve to explicit conflicts or bounded busy outcomes. One claim, visit, initial history and event. |
| T02 | C02, C05. Concurrent opposite moves between full sessions, then repeat with spare places. | Full moves preserve originals. With room both can succeed without cyclic waits. Verify ordered locks and no partial links. |
| T03 | C06. Inject actual deadlock on isolated fixture guards and separately inject serialization abort. | Victim restarts entire transaction only after rollback. No duplicate effects. Exhaustion ends within budget. |
| T04 | C06. Hold one guard past deadline and saturate pool. | Bounded 503, no waiting transaction after watchdog, other branches recover. |
| T05 | C03, I03. Fail after each of claim, serial, visit, audit and outbox insert, then retry. | No partial commit. Same intent succeeds once. |
| T06 | F01. Same key simultaneously, changed version or resource, unrelated scopes and expired receipt. | Busy or authorized replay. Mismatch 422. No cross-scope reuse. Tombstone rejects old operation. |
| T07 | F02. Cut transport before commit, during commit and after commit. | No false success or duplicate. Resolve on primary by original key. Unknown state stays visible pending reconciliation. |
| T08 | C05. Two edits, pause against booking, move to same full session's free slot and unchanged target. | Explicit conflict on stale edit. Paused capacity unavailable. Valid replacement consumes one place. No-op rejected. |
| T09 | S03, S04. Substitute organization, branch, practitioner, cursor, nested resource and receipt across every route. | No returned data, unintended mutation or count hints. Restricted database role rejects mismatched writes. |
| T10 | S04. Reuse pooled connection after exception, cancellation, missing scope and rollback. | No prior context. Scoped reads fail closed. No migration privileges. |
| T11 | C02, S02. Race revocation against a blocked write, replay and continuing poll. | Write ordered before revocation may finish. Later requests fail. Stale responses never render after switch. |
| T12 | S01. Replay callback, mismatched issuer or nonce, expired invite, double redemption, concurrent last-owner changes and recovery. | Reject invalid identities, one redemption, retain an owner, revoke old sessions. |
| T13 | S02, S05. Missing CSRF proof, invalid origin, excess search requests, malformed input, oversized JSON and idle background polling. | Mutations denied, limits enforced across replicas, no leaked details, polls do not extend session. |
| T14 | I01, I05. Concurrent schedule generation and leave, break boundaries, incorrect offsets and interrupted migration. | Valid intervals only. No duplicate occurrences. Resume backfill without deleting records. |
| T15 | C05, I03. Two callers in different branches for same practitioner, stale head and late arrival. | One active consultation. No substituted patient or exposed other branch. |
| T16 | V01–V04. Shared phone, disputed identity, revoked delegation, correction, deletion hold and restore. | No family disclosure. Dispute restricted. Held records preserved and approved suppression reapplied. |
| T17 | I04, F04. Payment versus cancellation, duplicate collection and simultaneous reversals across midnight. | One legal sequence. Original ledger immutable. Net and local reports correct. |
| T18 | F03. Kill worker after provider acceptance, reclaim lease, then resume old worker. | Stale acknowledgement rejected. One logical effect or manual reconciliation. No stale reminder. |
| T19 | F05, S06. Restore isolated backup, simulate lost primary and compromised staff session. | Single writer, policies verified, revoked access remains blocked, actual recovery objectives documented. |
| T20 | L01–L03, O02. Run workload, noisy neighbor, worker surge, Redis outage and slow primary. | Record percentile and error budgets, preserve safety, verify alert delivery and recovery. |
| T21 | O01, O03. Seed canary names, phones and credentials in rejected and successful requests. Disable audit sink. | No canaries in logs, traces, alerts or public errors. Required audit failure prevents disclosure and mutation. |
| T22 | C03, I02. Cancel and immediately reuse a place, then run delayed release for prior claim. | Replacement intact, serial not reused and historical claims retained. |

## Online hold and payment gates

| ID | Requirement and setup | Pass condition |
|---|---|---|
| T23 | C04. Race desk against hold, then confirm from duplicate tabs with different keys. | Exactly one place consumed. At most one appointment and serial. No refresh extension. |
| T24 | C04. Decide just before expiry, exactly at expiry, after expiry and after lock wait crossing expiry. | Only strictly earlier decision can convert. Verify database clock and aborted attempt resampling. |
| T25 | C04. Stop cleanup, reclaim expired hold, resume stale janitor, then race confirm and release. | Replacement intact. Exactly one terminal outcome for each original hold. |
| T26 | C04, S03. Different account copies hold ID, principal requests simultaneous holds across sessions, guardian loses authority. | No unauthorized conversion or receipt. Quota enforced. Original deadline unchanged. |
| T27 | C04, O02. Fee changes, session pauses and reopens, client clock skew and unsafe database clock drift. | Honor live quote, never revive invalidated holds, suspend unsafe time-sensitive decisions. |
| T28 | F04. Duplicate or invalid provider events, delayed capture after reallocation and lost refund response. | No booking theft, forged settlement or duplicate refund. Reconciliation record for unresolved money. |

## Sign-off

Record commit, schema version, environment, reviewer, case IDs, run command, seed, timing, failures, unresolved risks and sanitized evidence. No waiver for unauthorized access, data loss, duplicate allocation or financial inconsistency. Add a regression case for each discovered production failure. Disabled features remain inaccessible until their gates pass.

### Additional assertions for T15

Pause a session after check-in. Cancel a departed visitor using LEFT_BEFORE_CALL. Require reversal first if paid. Confirm no false no-show or visit completion. Drop the connection during an active visit and verify that a second call cannot start. Attempt owner correction without proof and check denial. When enabled, race an authorized correction against completion. Require one committed transition, attributable history and no duplicate consultation.
