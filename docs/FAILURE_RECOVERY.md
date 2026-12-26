# Failure recovery and operational runbooks

Revision 0.2 · P04–P08. Default to preserving the original intent. Never infer a failed transaction from a lost HTTP response.

## F01 · Idempotency

Generate a fresh opaque key with at least 128 bits of randomness per deliberate command. Keep it through retries. Scope by authenticated subject, organization, branch, API version and operation. Include method, normalized resource IDs, canonical validated body, expected versions and quotes in a keyed fingerprint. Exclude transport timestamps and request IDs. Reject missing or malformed keys before writing. Never log keys or raw bodies.

Under C02 serialize identical scope and key. If in flight return 409 IN_PROGRESS with retry guidance. After acquiring the guard, reauthorize before inspecting or replaying results. Same key and changed fingerprint returns 422 KEY_REUSED. Store a minimal receipt containing outcome, status, opaque references and original versions in the business transaction. Do not store cookies, tokens, patient details or provider payloads. Return the same successful command result with a fresh request correlation ID. The receipt does not assert current state. Fetch that separately.

Cache definitive domain rejections under the key when authorization succeeded and no business mutation occurred. For constraint conflicts roll back speculative work to a savepoint before recording a rejection. Never cache authentication failures or transient aborts. Keep receipts 24 hours minimum, provisionally seven days. Retain a scoped tombstone through the approved reconciliation window. Return 409 KEY_EXPIRED for tombstones and require manual status reconciliation. After retention ends clients must never automatically replay old commands. Permanent uniqueness rules remain independent.

## F02 · Uncertain outcomes

| Failure | Required handling |
|---|---|
| Before BEGIN or confirmed rollback | Release resources. Only retry under C06 or explicit client retry with identical intent. |
| App killed during transaction | Database rollback on disconnect. After reconnect resolve by same key. No distributed lock to clear. |
| Commit sent, connection lost | Mark outcome unknown. Discard connection. Query primary for authorized receipt, then retry identical request under the same guard if still inside replay window. Never compensate on timeout alone. |
| HTTP success lost | Replaying returns the stored reference. No duplicate serial, acknowledgement or event. |
| Browser reload, lost request or changed operator | Recover using authorized desk history and operation lookup. If intent cannot be verified, supervisor reconciles first. No blind resubmission. |
| Primary unavailable, stale replica or unsafe failover | Disable writes, indicate unavailable and do not queue offline. Resume after fencing old writer and verifying timeline and receipts. |
| Session expired or permission removed | Clear sensitive views. Reauthenticate and reauthorize before lookup. No privileged replay path. |

Client presents “Checking booking status” during uncertainty. For active sessions retry lookup at 1, 2 and 4 seconds with jitter, honoring longer Retry-After. Stop automatic attempts after 15 seconds and offer supervised reconciliation. Missing receipt alone is not proof of failure. Never persist patient forms in browser storage.

## F03 · Workers and side effects

Transactional outbox only. Events carry immutable event ID, aggregate reference, version, type, scope and time. Delivery is at least once. Claim small due batches with skip-locked selection in a short transaction. Commit lease owner, fencing token and expiry before network work. Start with 60-second leases, 15-second provider timeout. Complete only if the fencing token still matches. A stale worker cannot acknowledge a new lease. Never hold a worker lease transaction while acquiring business locks.

Consumers insert unique event ID and consumer pair with local effects atomically. Ignore stale versions. On version gaps re-read authorized current state before acting. Check cancellation, scope, consent and current recipient immediately before sending. Use stable provider idempotency keys. If provider lacks deduplication and outcome is unknown, reconcile manually before resend. No exactly-once external delivery promise.

Retry transient failures after 10 s, 1 min, 5 min, 30 min and 2 h with jitter, capped by usefulness deadline. Stop on permanent failure, expiry or exhaustion. Quarantine with redacted reason. Investigate, fix, approve and replay with original event ID. A delayed reminder must never announce a cancelled visit.

## F04 · Money

Pilot records externally verified desk collection only. A lost acknowledgement triggers lookup before any additional collection. Missing external proof or mismatched totals go to owner reconciliation. Record a reversal only after confirming funds were returned. No automatic refund on UI error.

Future gateway is disabled. Before enabling require authenticated provider notifications, replay protection, unique provider event and transaction IDs, exact merchant, amount and currency binding, and a durable payment state machine. Browser redirects never settle a payment. Capture arriving after expiry or cancellation creates a reconciliation case and refund request, never steals a reallocated place. Track refund until independently confirmed. Test duplicate, delayed, forged and reversed-order notifications.

## F05 · Disaster recovery

Proposed pilot objectives pending measured drills: recovery point within five minutes and service within four hours. An asynchronous restore may lose acknowledged writes. Do not advertise zero loss. Encrypt daily backups and continuous change archives under separately controlled keys. Isolate copies from production writers. Verify archive continuity daily and restore at least quarterly and before launch.

1. Incident lead stops writes, workers, outgoing notifications and conflicting promotion. Fence former primary and preserve logs. Identify last trustworthy point.
2. Restore to isolated infrastructure, verify key access, schema, tenant policies, identity revocations, operation receipts and I05 reconciliation. Reapply deletion and suppression records newer than restore point.
3. Compare missing interval with authorized desk receipts and payment evidence. Mark uncertain sessions unavailable. Do not replay messages or money movements blindly.
4. Revoke compromised sessions and rotate affected secrets. Test one synthetic branch, then progressively resume traffic and workers. Record actual data loss, elapsed recovery, unresolved cases and corrective actions. Failed objectives block readiness until reviewed.