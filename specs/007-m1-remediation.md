# M1-R · Remediation before booking

Supersedes conflicting details of 002 and 004–006. P01–P03, P07–P08. All tests use synthetic data. No appointment writes or live notifications.

| Case | Contract and expected outcome |
|---|---|
| MR01 | intendedRecipientHint must be the UUID of the intended authenticated clinic account, obtained from its account screen via an independently verified channel. No email inference. Wrong account and legacy unbound links fail uniformly without consumption. Validate issuer membership and current OWNER grants on every target branch. |
| MR02 | Invitations cannot replace active roles. Serialize membership changes on the organization, deny last-owner loss, including account suspension, and forbid branch owners acting outside their grants. A revoked actor loses the race even on retry. |
| MR03 | Leave applies to the assigned practitioner at the authorized branch. Previous organization-wide leave remains protective. Under one practitioner lock, pause affected sessions or deny a new overlapping session. Adjacent intervals allowed. |
| MR04 | Receipt uniqueness, locking, lookup and RLS share actor, organization, branch, API, operation and key. Null scopes compare equal. Platform provisioning and acceptance use actor scope. Reuse in another branch is independent. |
| MR05 | Persist only the patient ID for registration. Scrub historical receipts. Authorized replay reconstructs the current masked projection, including after cleanup. No readable receipt with missing scope. |
| MR06 | Revalidate authority on every attempt before receipt access. Simulated deadlock and lock exhaustion must roll back and end in 503 RESOURCE_BUSY with Retry-After. No retry on business errors or uncertain commits. |
| MR07 | Enforce appointments entitlement, branch, assignment and verified doctor account. Doctor lists and availability expose only their own work, without fees. |
| MR08 | POST templates/{id}/generate with fromDate, throughDate inclusive, maximum 90 days. Monday=0. Generate matching local dates from active template with stable identity per revision and date. Atomic batch, no duplicates on overlapping ranges, reject invalid wall times. |
| MR09 | Availability uses the database clock and usable places. Closed, paused, suspended or ended sessions expose zero and no starts. Before enabling M2, subtract live claims in the same snapshot. |
| MR10 | POST patients/search takes an optional opaque cursor. Stable keyset pages of 20 bound to actor, search and branch. Across API workers enforce 30 searches per actor per minute. Invalid cursors rejected. |
| MR11 | Run migration rehearsal, isolated synthetic regression and contention tests, API drift, lint and type checks. |
| MR12 | Record actual checks and residual release gates in IMPLEMENTATION.md. |

## M1-UI · Staff workflow

After backend remediation, render role-specific controls from authorized context. Provide organization provisioning and practitioner verification to operators. Allow owners to manage invitation lifecycle, membership revocation, practitioners, engagements, recurring or individual sessions and leave. Allow reception and owners to register and find patients. Show the doctor only authorized work. Invitation fragments must be removed from history before use. No third-party dispatch. Show pending, denial, error and empty states. Never display success until confirmed. Clear private details on scope loss and lock. Test keyboard, mobile and branch changes.
