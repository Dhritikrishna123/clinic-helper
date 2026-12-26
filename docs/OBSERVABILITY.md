# Observability and response

Revision 0.2 · P07, P08. Start with synthetic signals. Thresholds require calibration during L01. A passing dashboard never replaces invariant checks.

## O01 · Signals and boundaries

Generate request IDs at trusted ingress, carry trace context to workers, attach request ID to safe error envelopes. Structured operational fields are route template, operation class, status family, stable error code, duration bucket, retry count and release. Do not log URL query, body, tokens, cookies, access codes, search text, statement parameters, SQL literals, screenshots or identifiers of patients and tenants. Disable automatic exception-local capture. Use allowlisted telemetry, including gateway and database slow-query settings.

Keep a separate restricted append-only audit trail with actor, tenant, branch, action, opaque object reference, timestamp, authorization result and request ID. Log sensitive reads before disclosure and successful changes atomically. Record denials through a separate bounded audit path after rollback. If mandatory audit is unavailable, fail closed for sensitive operations. Never allow log failure to turn denial into access. Audit access to audit records. Protect integrity with restricted writers and separately retained copies.

Metrics use bounded labels such as channel, route and outcome. Never raw IDs. Record logical commands separately from attempts. Track p50, p95 and p99 request and lock wait duration, pool saturation, retries by SQLSTATE class, operation replays, unknown outcomes, failed authorization, limiter status, queue freshness, expiry lag, worker lease loss, dead letters, archive age, restore verification, orphan claims, booking discrepancies and financial differences.

## O02 · Alert and triage

| Initial trigger | Severity and owner | Immediate action |
|---|---|---|
| Confirmed data exposure, duplicate occupied place, overlapping practitioner, duplicate collection or audit gap | Critical · incident lead | Restrict affected scope, preserve evidence and follow S06 or I05. |
| No writable primary, uncertain failover, or recovery archive lag above five minutes | Critical · database lead | Stop unsafe operations, verify fencing and invoke F05. |
| Unknown money outcome, ledger mismatch or unresolved reversal | High · finance owner | Pause related collection and reconcile before further charges. |
| At least three detected deadlocks in five minutes or over 1% lock timeouts over five minutes with 100 writes | High · backend on-call | Inspect sanitized blocker graph, transaction age and release changes. Reduce competing jobs. |
| Database clock offset above two seconds or backward jump | High · database lead | Suspend hold creation and conversion, verify time source and review affected deadlines before resuming. |
| Pool above 85% for ten minutes or p95 above L01 for ten minutes | Warning · operations | Check hot sessions and slow plans. Apply L03 shedding. |
| Cleanup lag over two minutes, oldest due outbox item over five minutes or dead letter | Warning · worker owner | Check leases, provider status and useful lifetime. Expiry remains authoritative. |
| Abnormal denials above five times normal with at least 30 events in five minutes, or degraded limiter | High · security lead | Investigate source patterns, restrict access and validate legitimate clinic traffic. |

## O03 · Evidence

Assign named people to roles before launch. Test alert routing with synthetic incidents. Acknowledge critical alerts within proposed 10 minutes and escalate to backup if unacknowledged. Record timeline, affected scope, mitigation, restoration decision and regression test. Never include patient details in paging, tickets or screenshots. Verify detection after each incident. Review slow locks, denial patterns, replay volume and archive checks weekly. Keep restricted forensic access time-limited and logged.