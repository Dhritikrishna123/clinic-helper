# 004 · Practitioner verification and branch engagements

[M1 remediation and staff workflows](007-m1-remediation.md) take precedence where earlier M1 requirements conflict.


Status: M1-02 specification (P02, P07; D05, S01, S03, S04, I01). Cross-ref: [A03](001-acceptance.md).

## Boundaries and exclusions

- Global practitioner identity (`practitioners`) is separate from tenant engagements (`practitioner_engagements`).
- Registration authority + registration number identifies a practitioner; never auto-link staff accounts using phone or email (S01).
- Fees and default booking mode belong strictly to local engagements (D05, D07).
- Platform operator verification views never expose patient records, visits, or fees.
- Doctor projections exclude financial fields (`feePaise`) per S03.

## Endpoints

| Method & Path | Actor | Outcome & key failures |
|---|---|---|
| `POST /api/v1/organizations/{orgId}/branches/{branchId}/practitioners` | Owner (assigned branch) | Registers practitioner in `PENDING` state (`201`). Duplicate `(authority, number)` returns `409 PRACTITIONER_EXISTS`. Never auto-verifies. |
| `POST /api/v1/platform/practitioners/{practitionerId}/verify` | Platform operator + fresh phishing-resistant MFA | Verifies or suspends practitioner (`200`), optional `linkedAccountId`. Checks `expectedVersion` (`409 VERSION_CONFLICT`). Clinic session returns `403 FORBIDDEN_REALM`. |
| `POST /api/v1/organizations/{orgId}/branches/{branchId}/engagements` | Owner (assigned branch) | Creates engagement for a **VERIFIED** practitioner with `feePaise >= 0`, `defaultMode` (`SLOT`|`TOKEN`), and `branchIds` (`201`). Unverified/suspended returns `409 PRACTITIONER_NOT_VERIFIED` (A03). |
| `GET /api/v1/organizations/{orgId}/branches/{branchId}/engagements` | Owner, Reception, Doctor (assigned branch) | Returns active engagements assigned to `{branchId}`. **Doctor responses omit `feePaise`** (S03). Never exposes other tenants' engagements. |

## Acceptance cases (PRC01–PRC06)

| ID | Scenario | Required result |
|---|---|---|
| PRC01 | Owner creates practitioner and tries to create engagement before verification. | Practitioner starts `PENDING`; engagement rejected `409 PRACTITIONER_NOT_VERIFIED`. |
| PRC02 | Owner or receptionist calls platform verification endpoint. | Denied `403 FORBIDDEN_REALM`. Zero state change. |
| PRC03 | Operator verifies practitioner with fresh MFA; attempts linking an already-linked `accountId`. | First succeeds `200 VERIFIED`; duplicate link returns `409 ACCOUNT_ALREADY_LINKED`. |
| PRC04 | Owner engages verified practitioner for own branch; attempts assigning foreign org branch. | Own branch succeeds `201`; foreign branch rejected `404 NOT_FOUND`. |
| PRC05 | Doctor lists engagements at assigned branch. | Sees assigned engagement with `feePaise` omitted (`null`/absent); no other org data. |
| PRC06 | Operator suspends practitioner; owner tries to create new engagement. | Engagement rejected `409 PRACTITIONER_NOT_VERIFIED`. |
