# MedNearby compatibility plan

Reference checkout C:\Code\med-nearby. Reviewed Nearby at df86a05 and Nearby-Backend at b48738d. Recheck current revisions before extracting code. The PRD section 6.15 and backend phase 10c are plans. The inspected Prisma schema lacks persisted Store, Branch and Appointment models. Avoid dependencies on unimplemented endpoints.

## Mapping

| Clinic | MedNearby boundary |
|---|---|
| Organization and branch | Explicit verified mapping to store and branch. Persist external system, entity type, external ID and local ID with uniqueness checks. |
| Staff account | Map trusted issuer and subject after owner-authorized linking. Never merge by phone. |
| Entitlement | appointments capability, independent of membership permissions |
| Owner | doctors.manage and appointments.manage within assigned scope |
| Receptionist | appointments.manage plus limited patient lookup and desk collection. Do not inherit pharmacy staff COUNTER permissions. |
| Doctor | appointments.own. Reserve consult.write for later clinical features. |
| Patient | Local medical identity, separate from pharmacy customer. Require an explicit authorized link for future sharing. |
| Visit fee | Clinic ledger owns the transaction. Do not create duplicate pharmacy sales. |

Relevant sources are Nearby-Backend/src/common/access/roles.ts, permissions.ts in that folder, src/modules/tenancy/capabilities and IMPLEMENTATION.md. A clinic HELD claim reserves capacity. BOOKED is an occupied claim linked to a visit, never a checkout hold. Map external status meanings explicitly before enabling shared booking. Do not map by matching enum text.

## Integration sequence

1. Compare locale, theme, API error and identifier conventions at each release. Keep standalone builds independent of sibling filesystem paths.
2. Test a shared shell with a feature flag. Link one synthetic organization and branch. Federate sign-in via trusted identities. Re-evaluate roles in each service.
3. Route clinic actions to FastAPI. Keep one appointment writer even if MedNearby phase 10c proceeds. Do not dual-write appointment rows.
4. For authorized integrations publish versioned events through an outbox. Include eventId, type, schemaVersion, occurredAt, organizationId, branchId and opaque resource references only. Deduplicate by eventId. Test replay, out-of-order delivery and revoked mappings. No patient payloads in general events.
5. Rehearse mapping counts, collisions, orphaned records and fee reconciliation with synthetic data. Quarantine ambiguous mappings. Roll back by disabling routes and consumers, preserving clinic records and standalone access.

No direct database reads across products, shared session secrets or automatic prescription forwarding. A future patient-selected pharmacy handoff requires a dedicated consent and API spec.