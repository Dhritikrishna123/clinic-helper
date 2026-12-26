# Scalability and capacity planning

Revision 0.2 · P04, P05, P08. Values below are synthetic test targets, not observed throughput or customer commitments. Record hardware, database version, indexes, payload sizes and pool settings with every run.

## L01 · Reference workload

Seed 100 organizations, 200 branches, 1,000 practitioner engagements, 100,000 synthetic patient links and one million historical visits. Concentrate half of booking demand on five sessions. Include one visiting practitioner across businesses. Exercise 200 concurrent desk clients at 10-second polling with randomized phase and 20 writes per second for 30 minutes. Run a separate 100-client race on one remaining place and a two-hour soak with churn. Test future public bursts independently.

Initial steady-state targets at service boundary: p95 under 500 ms for desk reads and 900 ms for uncontested writes, p99 under 2 seconds for both. Under 0.5% unexpected failures. Show rejected requests, domain conflicts, retries and throttles separately. No double allocations, cross-scope disclosures or duplicate ledger effects at any load. Report percentile by branch cohort so a small tenant cannot disappear in averages.

## L02 · Request and database budgets

Stateless API processes share a primary, session store and durable operation records. No in-memory coordination across replicas. Bound worker concurrency, connection pool, overflow and wait time. Establish a connection budget before adding replicas. Example for 120 available connections: reserve 20 for maintenance and emergencies, 20 for jobs and 80 for API. Four replicas with two processes each get at most ten connections per process including overflow. Count deployment overlap and reduce per-process caps during rollout. Use a 250 ms pool acquisition target inside C06.

No connection per idle browser or live stream. Poll only visible sessions, add jitter and back off on failure. Use authenticated revision checks with mandatory permission evaluation even when unchanged. Change revision on relevant updates and account for time-driven expiry. Use primary for booking, reconciliation, immediate post-write reads and authorization. Only explicitly stale-tolerant, scoped aggregates may use replicas with measured lag and displayed as-of time. Fall back or refuse on unknown lag.

Index by branch and service date, practitioner and interval, session and active queue order, scoped normalized contact, claim state and expiry, outbox due time and operation key. Use keyset pagination with a stable ID tiebreaker. Limit history pages to 50, search to 20 and scheduling generation to 90 days per job. Review query plans on realistic data. Never generate unbounded sessions or load an entire organization to show today's queue.

## L03 · Overload and evolution

Reserve interactive capacity ahead of reports, reminders, cleanup and imports. Bound all queues. First defer reports and pause template backfills, then reduce polling frequency. Shed excess traffic with 429 for caller limits or 503 for service saturation. Preserve capacity for cancellation and recovery. Never bypass authentication, capacity checks, audit or finance constraints under pressure.

Scale reads by query tuning and bounded projections before adding caches. Cache public non-sensitive configuration only with tenant, version and expiry. Losing Redis may restrict abuse-sensitive endpoints per S05 but cannot change booking correctness. A hot session remains serialized. Measure critical-section time before increasing replicas. Load-test a noisy tenant against quiet branches.

Add partitioning only after measuring growth and testing global uniqueness and foreign keys. Before splitting databases, write a separate decision for global practitioner exclusion, active consultation, movement, idempotency, recovery and consistency. Tenant sharding without that decision is prohibited.