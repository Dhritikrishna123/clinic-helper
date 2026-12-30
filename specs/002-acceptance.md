# 002 · Identity and provisioning acceptance cases

[M1 remediation and staff workflows](007-m1-remediation.md) take precedence where earlier M1 requirements conflict.


Status: Specified, **unexecuted** (documentation baseline 0.3). No application code or tests exist yet.
Applies to: [specs/002-identity.md](002-identity.md), P01, P07, P08, [S01–S04](../docs/SECURITY.md).
Cross-references: [A01–A02](001-acceptance.md) and [T09–T13, T21](../docs/TEST_STRATEGY.md).

## Synthetic two-tenant fixture

All data below is strictly synthetic. No real emails, phones, names, tokens, or patient records.

| Fixture entity | Synthetic ID | Attributes |
|---|---|---|
| Platform operator | `acct_op_1` | `iss=https://idp.test.example`, `sub=sub_op_1`, `realm=platform`, `phishing_resistant` MFA |
| Org East | `org_east` | `timezone=Asia/Kolkata`, `appointmentsEnabled=true` |
| Branch East-1 | `br_east_1` | Parent `org_east`, code `E1` |
| Branch East-2 | `br_east_2` | Parent `org_east`, code `E2` |
| Org West | `org_west` | `timezone=Asia/Kolkata`, `appointmentsEnabled=true` |
| Branch West-1 | `br_west_1` | Parent `org_west`, code `W1` |
| East Owner A | `acct_east_own_a` | `sub=sub_east_own_a`, `OWNER` on `br_east_1` and `br_east_2`, `phishing_resistant` MFA |
| East Owner B | `acct_east_own_b` | `sub=sub_east_own_b`, `OWNER` on `br_east_1` and `br_east_2` (second owner for transfer/race tests), `phishing_resistant` MFA |
| East Mixed-Role Staff | `acct_east_mix` | `sub=sub_east_mix`, `OWNER` on `br_east_1`, `RECEPTION` on `br_east_2` (tests no role union) |
| East Receptionist | `acct_east_rec` | `sub=sub_east_rec`, `RECEPTION` on `br_east_1` only, `standard` MFA |
| East Doctor | `acct_east_doc` | `sub=sub_east_doc`, `DOCTOR` on `br_east_1` only, `standard` MFA |
| West Owner | `acct_west_own` | `sub=sub_west_own`, `OWNER` on `br_west_1`, `phishing_resistant` MFA |
| Unprovisioned User | `acct_new_user` | `sub=sub_new_user`, valid OIDC login with MFA, no membership yet |
| Attacker-like User | `acct_other` | `sub=sub_other`, valid OIDC login with same display name / email hint as `acct_east_own_a` (different `sub`) |

Database roles used during verification (S04):
- `clinic_migrator`: schema owner (migrations only).
- `clinic_app`: runtime API role (no `SUPERUSER`, no `BYPASSRLS`, not table owner).
- `clinic_worker`: background job role (no `SUPERUSER`, no `BYPASSRLS`, separate credential).

## Enumerable cases (IDN01–IDN22)

Every case below must be verified against real PostgreSQL with restricted roles and independent connections where concurrency or RLS applies.

| ID | Setup and action | Required observable result | Cross-ref |
|---|---|---|---|
| IDN01 | Replay a previously consumed `GET /api/v1/auth/callback?code=...&state=...` with the same or different cookie. | Rejected `401 AUTH_CALLBACK_INVALID`. No new session row created. No code/token logged. | S01, T12 |
| IDN02 | Submit callback with mismatched `iss`, wrong `aud`, `alg=none`, expired `exp`, mismatched `nonce`, or missing browser-bound `__Host-clinic_auth` cookie. | Rejected `401 AUTH_CALLBACK_INVALID` for every variant. No session created. | S01, T12 |
| IDN03 | `acct_other` logs in with same email/phone/display name as `acct_east_own_a`, different `(iss, sub)`. | Never auto-linked to `acct_east_own_a`. Creates distinct account with no org membership (`403 ACCESS_NOT_PROVISIONED`). | S01, T12 |
| IDN04 | Attempt login as `acct_op_1` (platform) or `acct_east_own_a` (owner) with `standard` MFA only (not `phishing_resistant`). | Login rejected before session creation. No clinic/platform cookie issued. | S01, T12 |
| IDN05 | Use a valid `platform` session cookie to call `GET /api/v1/organizations/org_east/branches/br_east_1/desk` and use a valid `clinic` owner session to call `POST /api/v1/platform/organizations`. | Both rejected with `403 FORBIDDEN_REALM`. Zero tenant or platform data returned. Audited denial. | S01, S03, A02, T09 |
| IDN06 | Call `POST /api/v1/platform/organizations` with `Idempotency-Key` `K1`, then retry with identical body, then retry with modified `displayName` under `K1`. | First call returns `201` (with one-time invite token). Exact retry replays `201` receipt without raw token or duplicate org/branch. Modified body returns `422 KEY_REUSED`. | F01, T06 |
| IDN07 | `acct_east_own_a` issues an invite for `br_east_1`, then attempts to issue an invite including `br_west_1`. | `br_east_1` invite succeeds `201`. Request including `br_west_1` fails `404 NOT_FOUND` (no existence leak) and creates zero rows. | S03, A01, T09 |
| IDN08 | `acct_east_own_a` resends an existing pending invite (`resendOfInvitationId`). Attempt to redeem the **prior** token, then redeem the **new** token. | Prior token marked `SUPERSEDED`; redemption fails `404 INVITATION_INVALID`. New token succeeds once `200`. | S01, T12 |
| IDN09 | Advance clock past 24 hours on a pending invite. Attempt `POST /api/v1/invitations/accept`. | Rejected with uniform `404 INVITATION_INVALID` (D18; internal audit logs expired reason). Zero membership or branch grant created. | S01, T12 |
| IDN10 | Two independent PostgreSQL connections concurrently call `POST /api/v1/invitations/accept` with the same valid token (different idempotency keys). | Exactly one succeeds `200` creating one membership. The second fails with uniform `404 INVITATION_INVALID` (D18) and no duplicate membership, grant, or audit success event. | S01, C02, T12 |
| IDN11 | Pass invitation token in URL query string (`POST /api/v1/invitations/accept?token=...`). | Rejected `422 VALIDATION_ERROR`. Token never written to request logs or audit events. | S01, O01, T21 |
| IDN12 | `acct_east_own_a` and `acct_east_own_b` concurrently attempt to revoke each other's `OWNER` membership in `org_east` (with fresh MFA). | Org owner guard serializes both (C02 Rank 1). Exactly one succeeds `200`; the other fails `409 LAST_OWNER_PROTECTED`. At least one active `OWNER` remains. | S01, C02, T12 |
| IDN13 | Single remaining owner attempts self-revocation or demotion. Also attempt owner transfer/revocation with `mfaVerifiedAt` older than 5 minutes. | Last-owner attempt returns `409 LAST_OWNER_PROTECTED`. Stale MFA returns `403 STEP_UP_REQUIRED`. | S01, T12 |
| IDN14 | `acct_east_rec` (assigned to `br_east_1`) substitutes `br_east_2`, `org_west`, or `br_west_1` in path, body, `POST /api/v1/context/select`, or forged `X-Organization-Id` / `X-Branch-Id` / `X-Role` headers. | Forged headers ignored. Foreign branch/org requests return `404 NOT_FOUND` with no counts or existence clues. Audited denial. | S03, A01, T09 |
| IDN15 | `acct_east_mix` (`OWNER` on `br_east_1`, `RECEPTION` on `br_east_2`) selects `br_east_2` and attempts `POST /invitations` or member revocation. | Denied `403 FORBIDDEN_CAPABILITY`. Permissions never union across branches. | S03, A02, T09 |
| IDN16 | Revoke `acct_east_rec`'s membership during an active session, then race a previously blocked write against revocation, followed by a fresh request and an idempotent replay of an earlier write. | Write ordered before revocation may commit; any request or replay arriving after revocation commits fails `401`/`403` and clears cached view. | S02, C02, A02, T11 |
| IDN17 | Perform `POST /api/v1/context/select` switching orgs (if multi-org) and verify cookie & `scopeVersion`. Replay an in-flight response carrying an older `scopeVersion` in the UI/client state test. | Server rotates `__Host-clinic_session` on org switch, invalidates old session ID, increments `scopeVersion`. Client discards old-scope response and clears prior branch caches. | S02, T11 |
| IDN18 | Send continuous `GET /api/v1/context` background polls for 16 minutes with no user interaction. Also test 8-hour absolute cap and 2-minute shared-desk lock screen. | Polling does **not** extend `lastUserActivityAt`. Session expires at 15 min idle and 8 h absolute. Lock screen hides all sensitive data and tab titles. | S02, T13 |
| IDN19 | Submit `POST /api/v1/auth/logout`, `POST /api/v1/context/select`, and `POST /invitations` without `X-CSRF-Token`, with wrong `Origin`, or with oversized JSON (>64 KiB). | Rejected `403 CSRF_INVALID` / `403 ORIGIN_INVALID` / `413`/`422`. Session unchanged. | S02, S05, T13 |
| IDN20 | Run pooled queries via `clinic_app` after rollback, uncaught exception, cancellation, and missing `SET LOCAL` scope. | Zero rows returned / write denied by RLS (`FORCE ROW LEVEL SECURITY`). No prior tenant context leaks to the next pool borrower. | S04, T10 |
| IDN21 | Run a background job via `clinic_worker` scoped to `org_east` attempting to read or mutate `org_west` rows (and running with no scope set). | Rejected/zero rows under RLS. `clinic_worker` has no `BYPASSRLS` and cannot inherit a previous job's scope. | S04, T09, T10 |
| IDN22 | Seed canary secrets (`canary_token`, `canary_code`, `canary_hint`) into callbacks, invites, and rejected requests. Disable audit sink and attempt a provisioning or revocation mutation. | Zero canary strings in logs, error envelopes, or audit rows. Mandatory audit failure blocks mutation/disclosure (fail closed). | O01, T21 |

## Resolved M0-02 clarifications (Working defaults D16–D19)

- `IDN04` & `IDN13`: `acr` values mapped per D17 (`urn:clinic:loa:phishing_resistant` vs `urn:clinic:loa:mfa`), `auth_time` within 5 minutes for step-up.
- `IDN09` & `IDN10`: uniform `404 INVITATION_INVALID` per D18.
- `IDN17`: org switch rotates server session ID; same-org branch switch updates `activeBranchId`, increments `scopeVersion`, and rotates CSRF token per D18.
- `IDN01`–`IDN04`: tested against a deterministic local RS256 mock OIDC issuer with zero external network access per D19.
