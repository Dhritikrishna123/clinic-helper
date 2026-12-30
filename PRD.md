# Product requirements · 0.2

## Customer and promise

The buyer runs a clinic or a shop with visiting doctors. The desk needs a trustworthy answer to “Can I get a place today?” even when two staff members book together. A doctor needs a private list of arrivals. The owner needs an accurate count of visits and fees.

Example pilot day: a visiting physician has 20 tokens between 17:00 and 20:00. Staff reserve 12 by phone. Eight walk-ins can still book. When the doctor is late, staff can update the whole session without renumbering anyone.

## Pilot requirements

| ID | Outcome | Acceptance |
|---|---|---|
| P01 | Operator provisions an organization, owner, branch and appointments entitlement. Owner invites limited staff. | A01, A02 |
| P02 | Owner adds a visiting practitioner, assigns branches, fee, repeating hours, breaks, leave and capacity. | A03, A04 |
| P03 | Reception finds or creates a patient, including family members sharing one phone. | A05 |
| P04 | Reception books phone and walk-in visits against one availability pool. | A06–A09 |
| P05 | Desk manages arrivals, delays, cancellation, rescheduling and no-shows. Doctor calls and completes visits. | A10–A13 |
| P06 | [Configurable manual payments](specs/020-payment-policy.md), owner-controlled refunds and optional doctor splits. Owner sees branch and doctor totals for a local day. | A14, A17 |
| P07 | Staff actions are attributable, restricted by location and recoverable after retries. | A01, A02, A08, A15 |
| P08 | All enabled channels share capacity. Bound lock waits, protect tenant data, recover unknown outcomes and detect failures. | [T01–T28 by release](docs/TEST_STRATEGY.md) |

## Access boundaries

| Actor | Allowed scope |
|---|---|
| Platform operator | Provision businesses and entitlements, verify practitioner links. No routine patient access. |
| Owner | Configure business, invite staff, manage doctors and desk, see aggregate fees at assigned branches. |
| Receptionist | Assigned branch patient lookup, scheduling, queue and fee collection. No practitioner verification or pharmacy permissions. |
| Doctor | Own assigned sessions, booked patients in those sessions and prior completed visits with that doctor at that branch. No other doctors' lists or business finances. |
| Patient | Desk-assisted in pilot. Authenticated self-service and delegated family access require the next spec. |

Pilot stores administrative visit history only. Exclude diagnoses, clinical notes, prescriptions, uploaded records and medical advice. No inpatient care, medicine sales or stock management.

## Release path

The first self-service release adds a clinic URL, verified public profiles, phone verification, patient-authorized family booking, five-minute capacity holds, cancellation rules and private queue status. Apply [hold rules](docs/CONCURRENCY.md) and [abuse controls](docs/SECURITY.md). Complete consent, delegation and notification delivery contracts before public launch. A later marketplace can list opted-in practices. OPD charting and settlements advance separately.

## Pilot evaluation

Measure median repeat booking time from lookup to confirmation, completed visits, no-shows and reconciliation differences per session. Target repeat bookings under 60 seconds in a scripted usability test. Any confirmed overbooking or unauthorized disclosure blocks rollout. Collect counts and timings without patient identifiers.