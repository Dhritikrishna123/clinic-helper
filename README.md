# Clinic Management

[M1 remediation and staff workflows](specs/007-m1-remediation.md) take precedence where earlier M1 requirements conflict.


An independent outpatient scheduling SaaS for clinics and pharmacies hosting visiting doctors. Working name only. The first release lets a receptionist answer a call, find the right patient, reserve a place and run today's queue with the doctor.

**Status** Development baseline M0-R. See [setup and verification](docs/M0_REMEDIATION.md). The product direction is standalone first, optional MedNearby integration later.

## Continuing with another coding agent

Start at [HANDOFF](HANDOFF.md). Use [CONTEXT](CONTEXT.md) for a short overview and [TASKS](TASKS.md) to select one assignment. Follow [CODING_STANDARDS](CODING_STANDARDS.md), [PROJECT_STRUCTURE](PROJECT_STRUCTURE.md) and [DEFINITION_OF_DONE](DEFINITION_OF_DONE.md). These guides organize the existing specifications. The booking engine and patient workflows are still pending.

## Reading order

1. [Decision record](docs/DECISIONS.md) distinguishes user constraints from working assumptions.
2. [Product requirements](PRD.md) define buyers, access and release boundaries.
3. [Booking specification](specs/001-booking.md) and [identity specification](specs/002-identity.md) define the first complete workflows.
4. [Architecture](docs/ARCHITECTURE.md) and [API contract](docs/API.md) define ownership and transactions.
5. [Design](design/DESIGN.md) and [integration](docs/MEDNEARBY.md) keep both products compatible.
6. [Booking acceptance](specs/001-acceptance.md), [identity acceptance](specs/002-acceptance.md), and [delivery plan](IMPLEMENTATION.md) connect requirements to tests.

Read [AGENTS.md](AGENTS.md) before changes. Start development with M0. Product scope lives here even when a MedNearby document describes a different release.

## Engineering requirements · 0.2

Read these before implementation. The desk uses immediate confirmation. Public checkout holds are specified for a later release and disabled for the pilot.

| Question | Contract |
|---|---|
| Who wins the last slot and how long can a request wait? | [Concurrency](docs/CONCURRENCY.md) |
| What must always remain true in PostgreSQL? | [Data integrity](docs/DATA_INTEGRITY.md) |
| How do we recover from an unknown commit or outage? | [Failure recovery](docs/FAILURE_RECOVERY.md) |
| Who may see or change each record? | [Security](docs/SECURITY.md) |
| What data may we collect and retain? | [Privacy](docs/PRIVACY.md) |
| How much load must we simulate? | [Scalability](docs/SCALABILITY.md) |
| Which signals trigger action? | [Observability](docs/OBSERVABILITY.md) |
| What evidence gates each milestone? | [Test strategy](docs/TEST_STRATEGY.md) |

Timing, load, retention and rate-limit values are provisional engineering targets. No runtime guarantees have been verified.
See [M1.5 workspace flows](specs/010-workspaces.md) for current entry points, enrollment, branch selection and account controls.

See [platform administration](specs/012-platform.md) and [synthetic scale fixtures](specs/013-demo-scale.md) before continuing booking.

See [M2-02 direct reservations](specs/014-desk-reservations.md) and [isolated contention checks](docs/LOCAL_DEVELOPMENT.md).
