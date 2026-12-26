# Decision record

Revision 0.2. Confirmed constraints come from the conversation. Working defaults are adopted for planning and can be revised. Deferred options are outside the active build.

| ID | Status | Decision and reason |
|---|---|---|
| D01 | Confirmed | Build a separate SaaS for clinics and medical shops with visiting doctors. Preserve a path to MedNearby and consistent styling. Keep development spec driven. |
| D02 | Working | Use Python FastAPI as preferred by the owner. Keep a single modular backend and PostgreSQL database to simplify atomic reservations and deployment. |
| D03 | Working | Sell to establishments first. Run a desk pilot, then add private branded booking links. Defer public discovery until supply and operations are proven. |
| D04 | Working | One organization per subscribing business, multiple branches per organization. No pharmacy licence or inventory module prerequisite for clinic accounts. |
| D05 | Working | Separate verified practitioner identity from local engagement. Scheduling conflicts follow linked identity. Patient data stays local to the business. |
| D06 | Working | India-first pilot. INR paise, Asia/Kolkata, English initial messages with locale support. Validate languages and region with pilot sites. |
| D07 | Working | Booking mode belongs to the session, defaulted from the engagement. This permits different arrangements for one visiting doctor. |
| D08 | Working | Pilot uses a manual appointments entitlement and pay-at-desk records. No automated SaaS billing, gateway, deposits, external messaging or public checkout. |
| D09 | Working | Integration means shared navigation, federated identity and explicit API contracts. Keep independent data ownership. A physical repository merger is optional. |
| D10 | Deferred | Pricing, public directory, full white labelling, structured clinical records, e-prescribing, settlements and hospital operations require separate specs. |

## Change history

0.1 establishes the first baseline. For the next change record revision, superseded ID, new choice, reason, affected requirements, migration or rollback and evidence. Keep historical decisions visible.

## Revision 0.2 · P01–P08

D01–D10 stand. These working defaults refine the original design before any stored data exists. Changes require a new revision and test impact review.

| ID | Decision | Reason and rollback |
|---|---|---|
| D11 | One inventory with session guards and durable claims. HELD and BOOKED describe claims. CONFIRMED describes a visit. | A unique visit alone cannot arbitrate public holds. Disable public entry, drain holds and preserve booked claims on rollback. |
| D12 | Ordered locks, bounded retries and version checks apply to every writer. | Deadlocks can still occur. Stop unsafe writes on regressions and revert to the last compatible writer. |
| D13 | Staff MFA, scoped authorization, restricted database roles and mandatory audit. | Limit account and tenant exposure. During identity failure disable affected actions. Never downgrade access controls. |
| D14 | Desk pilot excludes public holds, payment gateway and delegated accounts. Specify their safety gates now. | Prevent accidental activation. Keep feature routes disabled until readiness evidence exists. |
| D15 | Timeouts, quotas, latency and recovery values are provisional. | Revise from measured evidence. Keep original safety invariants during tuning. |

Revision 0.2 clarification to D12, P05 and T15: resolve departures before a call through existing cancellation. Reserve a separately authorized correction for erroneous calls, with no automatic release of an active consultation. Gate that correction on an approved confirmation workflow.
