# M1.7 Repeatable synthetic clinic population

D25. Extend the existing development seed under its loopback clinic_dev guard. Match legacy deterministic IDs and issuer subjects. All identities and health service examples are fictitious. Preserve operator choices, suspended access, revoked grants and user-created data. Do not replace identity volumes. Existing Keycloak users remain the interactive demo set. Additional scale fixtures are database identities with no login credentials.

## Acceptance cases

- SD01. A clean fixture set has 10 organizations, 20 branches, 50 doctors, 30 distinct reception accounts and 2,000 branch-local patients. Count fixture membership independently of unrelated rows. Every branch has an owner, receptionist and assigned clinician. Preserve an existing visiting doctor across organizations with no overlap.
- SD02. Include medical shops, ordinary clinics, free and paid consultations, both booking modes, breaks, paused sessions or leave, shared household phones, walk-ins without a phone and varied ages. Generate usable inventory in Asia/Kolkata. No contact delivery or actual patient data.
- SD03. Seed twice on the same day. No duplicate patients, grants, doctors, sessions or inventory. Moving the calendar forward adds dated rows only. Keep the per-organization tenant context for scoped writes. Reject remote hosts, query overrides and non-development databases. Never truncate. Validate with actual PostgreSQL counts and a second run.
- SD04. Appointment history, future bookings, cancellations and sold-out scenarios depend on M2-02. Later target 10,000 historical and 500 future visits via the real reservation and transition protocols. No synthetic claims or fake dashboard totals before then.
