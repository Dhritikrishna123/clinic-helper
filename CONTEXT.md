# Clinic Management in one page

An independent appointment desk for clinics and pharmacies with visiting doctors. The buyer is an establishment. The first useful outcome is a receptionist finding a patient, booking a real place and running today's queue with a doctor. Use [HANDOFF](HANDOFF.md) for current progress and [TASKS](TASKS.md) for the next slice.

## Keep these decisions intact

- A subscribing organization has branches. Membership, branch grants, feature entitlement, role and object relationship all matter. Operators provision tenants without routine patient access. Receptionists have no pharmacy powers. Doctors see only assigned work.
- One verified practitioner may visit multiple businesses. Prevent overlapping sessions across businesses without revealing the other tenant. Fees and schedules belong to local engagements. A phone can identify several family members. Never merge patients by phone.
- Next.js with TypeScript and MedNearby visual conventions. Independent FastAPI modular backend, PostgreSQL, SQLAlchemy and Alembic. India-first settings are working defaults. No dependency on a sibling checkout at runtime.
- Desk bookings confirm immediately. Fixed slots and serial queues use the same inventory. HELD and BOOKED describe claims. CONFIRMED describes an appointment. No lock survives a database transaction. A future public hold is a durable expiring claim.
- One writer protocol for all channels. Recheck after locks, preserve idempotency keys on uncertain outcomes and never silently resolve a stale edit. Keep ledger history and audit intact.
- Pilot only uses synthetic development data and simulated desk collection during development. Leave public checkout, messaging, clinical records, online payments and delegated access disabled. Real patient use requires separate readiness evidence.

## Read selectively

Always follow [AGENTS](AGENTS.md). Open the specification sections named by the task, including the applicable [engineering gates](docs/TEST_STRATEGY.md). A summary cannot override a detailed contract. Distinguish booking S1–S5 from security S01–S06 by file name. Use the [decision record](docs/DECISIONS.md) to resolve changes. If two requirements conflict, document the discrepancy and resolve it before changing the affected behavior.