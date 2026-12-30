# Clinic Desk documentation

Start with the [project overview](../README.md) or [local setup](LOCAL_DEVELOPMENT.md). The [decision record](DECISIONS.md) tracks superseding requirements. Earlier design documents and milestone reviews describe their own point in time.

## Product and workflows

| Area | Guide |
| --- | --- |
| Product scope | [Requirements](PRD.md), [context](CONTEXT.md), [MedNearby compatibility](MEDNEARBY.md) |
| Access | [Identity](../specs/002-identity.md), [login](../specs/009-login.md), [workspaces](../specs/010-workspaces.md), [platform](../specs/012-platform.md) |
| Appointments | [Reservations](../specs/014-desk-reservations.md), [booking](../specs/015-desk-booking.md), [queues](../specs/017-queue.md), [changes](../specs/018-session-changes.md) |
| Staff experience | [Workflows](../specs/019-workflows.md), [usability](../specs/022-staff-usability.md), [reception fixes](../specs/023-reception-followup.md), [design](../design/DESIGN.md) |
| Money | [Payment policy](../specs/020-payment-policy.md), [finance API](../specs/021-finance-api.md) |

## Engineering

- [Contributing](../CONTRIBUTING.md), [layout](PROJECT_STRUCTURE.md), [coding standards](CODING_STANDARDS.md) and [completion checklist](DEFINITION_OF_DONE.md)
- [Architecture](ARCHITECTURE.md), [API](API.md), [data integrity](DATA_INTEGRITY.md), [concurrency](CONCURRENCY.md) and [failure recovery](FAILURE_RECOVERY.md)
- [Security controls](SECURITY.md), [privacy](PRIVACY.md) and [reporting a security issue](../SECURITY.md)

## Release planning

Use the [task queue](TASKS.md) for priorities, [handoff](HANDOFF.md) for open questions and [implementation log](IMPLEMENTATION.md) for recorded results. The [test strategy](TEST_STRATEGY.md), [capacity plan](SCALABILITY.md) and [observability plan](OBSERVABILITY.md) define checks still required before a pilot.

Historical reviews cover [M0](M0_REVIEW.md), [remediation](M0_REMEDIATION.md), [booking](M2_BOOKING_REVIEW.md) and [desk recovery](M2_03_REVIEW.md). All numbered requirements live in [specs](../specs/).
