# 006 · Local patient registration, lookup, and disambiguation

[M1 remediation and staff workflows](007-m1-remediation.md) take precedence where earlier M1 requirements conflict.


Status: M1-04 specification (P03, P07; D05, I01, S03, S04, S05, O01).
Cross-ref: [A05](001-acceptance.md), [T09, T13, T16, T21](../docs/TEST_STRATEGY.md).

## Boundaries and invariants

- Patients are strictly local to `(orgId, branchId)`. No cross-branch or cross-organization deduplication or search (`I01`, `T09`).
- **Phone is never unique and never merges patients.** Multiple family members may share one normalized phone (`A05`, `T16`).
- Either `phone` or a non-empty `noPhoneReason` is required (`A05`). Enforced by both Pydantic validation and PostgreSQL CHECK constraint.
- Birth year is optional (`1900..2100`). No clinical notes, diagnoses, prescriptions, or document uploads (`docs/PRD.md`).
- **Doctor access:** Doctors have no general patient search/create capability (`S03`: `403 FORBIDDEN_CAPABILITY`).
- **Anti-enumeration (`S05`, `T13`):** Reject empty, whitespace, `<2` char, or wildcard-only (`%`, `_`) search queries with `422`. Cap search results at 20. Return masked phone (`••••1234`) in search candidates.
- **Safe audit (`O01`, `T21`):** Log `patient.created` (opaque `patientId`) and `patient.searched` with **zero** raw search queries, names, or phone numbers.

## Endpoints

| Method & Path | Actor | Result |
|---|---|---|
| `POST /api/v1/organizations/{orgId}/branches/{branchId}/patients` | Owner, Reception | Register patient (`201`, keyed write). |
| `POST /api/v1/organizations/{orgId}/branches/{branchId}/patients/search` | Owner, Reception | Search scoped candidates (max 20, masked phone, `no-store`, read-only POST). |

## Acceptance cases (PAT01–PAT05)

| ID | Scenario | Required result |
|---|---|---|
| PAT01 | Register two family members sharing one phone and a walk-in with `noPhoneReason`. | Three distinct `patientId` & `localRef` records; zero merges (`A05`, `T16`). |
| PAT02 | Register patient with neither `phone` nor `noPhoneReason`. | Rejected `422 VALIDATION_ERROR` (DB CHECK also enforces invariant). |
| PAT03 | Search by shared phone; search empty/wildcard (`%`). | Shared phone returns both relatives distinctly with masked phone; wildcard/empty returns `422` (`S05`, `T13`). |
| PAT04 | Doctor calls create/search; West user searches East branch. | Doctor gets `403 FORBIDDEN_CAPABILITY`; West user gets `404 NOT_FOUND` (`S03`, `T09`). |
| PAT05 | Inspect `audit_events` after search and create using canary name/phone. | Zero canary strings in `audit_events` (`O01`, `T21`). |
