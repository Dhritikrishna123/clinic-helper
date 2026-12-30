# 002 · Identity, sessions, and provisioning

[M1 remediation and staff workflows](007-m1-remediation.md) take precedence where earlier M1 requirements conflict.


Status: Proposal / specification baseline 0.3 (documentation only — no runtime code, migrations, or OIDC provider registration exist yet).
Requirements: P01, P07, P08. Security contracts: [S01–S04](../docs/SECURITY.md). Concurrency & recovery: [C02](../docs/CONCURRENCY.md), [F01–F02](../docs/FAILURE_RECOVERY.md), [I01](../docs/DATA_INTEGRITY.md), [O01](../docs/OBSERVABILITY.md).
Acceptance cases: [specs/002-acceptance.md](002-acceptance.md) (IDN01–IDN22).

## Exclusions and boundaries

- No application code, database migrations, OIDC provider registration, or external email/SMS delivery is enabled in this specification.
- Shared desk passwords, local username/password fallback during identity provider outages, operator impersonation of tenant staff, and patient self-service / delegated access are explicitly excluded.
- Pharmacy licence checks, inventory modules, public booking checkout, and payment gateway settlement remain disabled.

## 1. Actors and permission model

All actors use individual accounts authenticated through the configured OIDC provider. Authorization is evaluated server-side on every request by intersecting:

`active account` ∧ `active session` ∧ `revocation epoch` ∧ `realm match` ∧ `active scoped membership` ∧ `branch grant` ∧ `feature entitlement` ∧ `role permission` ∧ `object relationship` ∧ `state`.

| Actor | Realm | Allowed identity & provisioning actions | Explicitly forbidden |
|---|---|---|---|
| Platform operator | `platform` | Provision organization + initial branch + appointments entitlement + initial owner invitation; suspend/unsuspend org entitlement; issue/revoke operator access (with fresh MFA + policy). | Routine patient lookup, booking, queue actions, fee collection, implicit tenant impersonation, using a clinic session cookie for platform routes. |
| Owner | `clinic` | Issue/resend/revoke staff invitations for assigned branches; revoke member access / branch grants at assigned branches; transfer owner role to verified active successor (fresh MFA required). | Provisioning new organizations, altering entitlements, self-demoting/removing last active owner, verifying practitioners, cross-org actions. |
| Receptionist | `clinic` | Authenticate, select assigned branch context, lock/unlock shared desk screen, view own session metadata, log out. | Issuing/revoking invitations, altering grants/roles, provisioning, platform routes. |
| Doctor | `clinic` | Authenticate, select assigned branch context, view own session metadata, log out. | Issuing/revoking invitations, altering grants/roles, provisioning, platform routes. |

**Realm isolation (S01):** Platform operator sessions and clinic tenant sessions are distinct session records, issued through separate callback flows/realm flags (`realm = 'platform' | 'clinic'`). A `platform` session never grants access to tenant data routes; a `clinic` session never grants access to platform provisioning routes. An operator who also owns a clinic must authenticate into separate sessions with explicit realm selection.

**No role union (S03):** If a user holds `OWNER` on Branch E1 and `RECEPTION` on Branch E2, requests scoped to Branch E2 receive `RECEPTION` permissions only. Never union roles across branches.

## 2. Trusted identity fields and linking rules

| Field | Source | Mutability & trust rule |
|---|---|---|
| `accountId` | Internal UUIDv7 | Generated at account creation. Primary internal principal identifier. |
| `issuer` (`iss`) | OIDC ID token | Must exactly match the configured trusted issuer string. Case-sensitive. |
| `subject` (`sub`) | OIDC ID token | Opaque string. Unique constraint `(issuer, subject)` (I01). Only trusted key for linking external logins to an internal `accountId`. |
| `mfaVerifiedAt` | OIDC ID token (`auth_time` per D17) | UTC timestamptz recorded by backend on callback or step-up. Never trusted from client headers or cookies. |
| `mfaStrength` | Mapped from OIDC `acr` (`urn:clinic:loa:phishing_resistant` vs `urn:clinic:loa:mfa`) per D17 | `phishing_resistant` or `standard`. Owners and operators require `phishing_resistant` (S01). |
| `revocationEpoch` | Internal integer on `account` and `membership` | Monotonically incremented on recovery, credential reset, role reduction, membership revocation, or forced logout. |
| `orgId`, `branchId`, `role` | Internal DB (`membership`, `branch_grant`) | Always derived server-side from validated membership. Never trusted from client headers, request body, query params, or JWT custom claims. |

**Prohibited identity linking (S01):**
- Never auto-link a login or invitation using email address, phone number, or display name.
- `email` and `phone` returned by the OIDC provider are treated as untrusted display/notification hints only (unless specifically bound to an invitation recipient check as decided in M0-02).
- Never accept `X-Organization-Id`, `X-Branch-Id`, `X-Role`, or client-supplied `accountId` as authorization inputs.

## 3. Session lifecycle, OIDC callback, and tenant selection

See [local login options](009-login.md) for D22 local method selection and proof.

### 3.1 OIDC login & callback verification (protocol flow)

The backend owns the entire OAuth 2.0 Authorization Code + PKCE (`S256`) flow:

1. **Initiation (`GET /api/v1/auth/login?realm=clinic|platform`):**
   - Rate-limited per S05 (5/identifier, 30/source per 15 min).
   - Generates cryptographic `state` (≥128 bits), `nonce` (≥128 bits), and PKCE `code_verifier` (≥256 bits) / `code_challenge` (`S256`).
   - Stores an opaque server-side login-attempt record bound to a short-lived `__Host-clinic_auth` cookie (`Secure; HttpOnly; Path=/; SameSite=Lax; Max-Age=300`) with exact `realm`, `redirect_uri`, `expiresAt`, and `usedAt = NULL`.
   - Returns `302` to the configured issuer's authorization endpoint.
2. **Callback (`GET /api/v1/auth/callback?code=...&state=...`):**
   - Protocol callback exception to CSRF/state-changing GET rule (S02). Never accepts `Idempotency-Key`.
   - Atomically marks the login-attempt row `usedAt = clock_timestamp()` WHERE `state_digest = $1 AND used_at IS NULL AND expires_at > clock_timestamp()` and matches the browser-bound `__Host-clinic_auth` cookie digest. Rejects missing, expired, mismatched, or replayed `state` with `401 AUTH_CALLBACK_INVALID`.
   - Exchanges `code` + `code_verifier` server-to-server with exact configured `redirect_uri`. Never logs `code`, `code_verifier`, or raw tokens.
   - Validates ID token using a maintained library against configured issuer metadata and JWKS: exact `iss`, allowed signing algorithm (no `none`, no symmetric confusion), `aud` (and `azp` if multiple audiences), `exp`/`nbf`/`iat` within bounded skew, and exact `nonce` match.
   - Verifies MFA satisfaction: rejects non-MFA logins for all staff; rejects non-phishing-resistant MFA for `platform` operators and `OWNER` memberships (S01).
   - Links strictly by `(iss, sub)`. Creates no implicit clinic membership for unknown subjects (returns generic `403 ACCESS_NOT_PROVISIONED` unless completing a valid invitation redemption flow).
   - Clears the `__Host-clinic_auth` cookie. Creates a fresh high-entropy opaque server session (`≥256 bits`, stored as digest only). Sets `__Host-clinic_session` cookie (`Secure; HttpOnly; Path=/; SameSite=Lax`, no `Domain`).
   - Generates a fresh session-bound CSRF token (returned via response header or dedicated endpoint; never placed in URL or persistent browser storage).
   - Redirects to the safe allowlisted post-login route (no open redirects).

### 3.2 Session timeouts, idle, and shared desk lock

| Control | Provisional target (S02 / D15) | Rule |
|---|---|---|
| Idle timeout | 15 minutes | Measured against `lastUserActivityAt`. Background polling, health pings, and automated refreshes **never** extend `lastUserActivityAt`. |
| Absolute lifetime | 8 hours | Hard cap from `createdAt`; requires full re-authentication. |
| Shared desk privacy screen | 2 minutes user inactivity | Client masks screen with zero patient/staff data in DOM or tab title. Unlocking requires fresh user verification before sensitive content renders. |
| Step-up (fresh MFA) | 5 minutes | Required for owner transfer, high-risk grant changes, reversals, practitioner links, bulk export, and recovery changes. Evaluated from server-side `mfaVerifiedAt`. |
| Provider revocation freshness | 5 minutes | If provider revocation feed exceeds freshness bound, require fresh provider verification or fail closed for sensitive/privileged routes (S02). |
| Session rotation | Mandatory event | Issue new session ID and revoke old session row after login, recovery, MFA elevation (step-up), and organization switch. |

### 3.3 Invalid sessions, logout, and revoked access

On every request, the backend validates: session digest exists, `revokedAt IS NULL`, `expiresAt > now`, `idleExpiresAt > now`, `account.status = 'ACTIVE'`, `session.accountRevocationEpoch = account.revocationEpoch`, and (for scoped routes) `membership.status = 'ACTIVE'`, `session.membershipRevocationEpoch = membership.revocationEpoch`, and `branch_grant.status = 'ACTIVE'`.

- **Failure response:** `401 AUTH_REQUIRED` (or `401 SESSION_EXPIRED` / `401 SESSION_REVOKED`) with `Cache-Control: no-store`. Clears the session cookie.
- **Logout (`POST /api/v1/auth/logout`):** Cookie-authenticated mutation requiring same-origin + CSRF token. Revokes server session record, clears `__Host-clinic_session` cookie, broadcasts logout event to other tabs (e.g., `BroadcastChannel` or storage event with non-sensitive token).

### 3.4 Organization switching and stale tabs

- A session holds **one** active `(orgId, branchId)` scope (or `null` before selection).
- Switching organizations **rotates** the server session ID (S02), resets CSRF token, rechecks active membership and branch grant, and records an audit event.
- Switching branches within the same organization validates the target branch grant atomically, updates the active branch scope on the session, increments `scopeVersion`, and rotates the CSRF token (without mandatory session-ID rotation, per D18). Organization switching always rotates the server session ID (S02).
- Every scoped API response includes `Cache-Control: no-store` and returns the active `scopeVersion` (monotonic integer incremented on scope change/switch).
- **Stale tabs (S02 / T11):** When a tab receives a scope-change or logout broadcast, or observes a `scopeVersion` mismatch / `401` / `403` / inaccessible `404`, it immediately aborts in-flight requests, discards responses carrying an older `scopeVersion`, clears all in-memory query/form caches, and redirects to login or re-selection without rendering stale branch data.

## 4. API contracts

Prefix conventions:
- Protocol auth routes: `/api/v1/auth/*` (no `Idempotency-Key`; state/nonce/PKCE govern replay).
- Platform operator routes: `/api/v1/platform/*` (requires `platform` realm session).
- Scoped tenant routes: `/api/v1/organizations/{orgId}/branches/{branchId}/*` (requires `clinic` realm session, active membership, and branch grant).
- JSON uses `camelCase`, ISO 8601 UTC timestamps, opaque string IDs, and 64 KiB max payload (S05).
- Error envelope: `{"error":{"code":"...","kind":"...","requestId":"req_..."}}`.
- Cookie-authenticated mutations require **both** exact `Origin` check and session-bound `X-CSRF-Token` header (S02).
- Ordinary keyed writes require `Idempotency-Key` (≥128 bits entropy), scoped per [F01](../docs/FAILURE_RECOVERY.md): `(actorAccountId, orgId, branchId, apiVersion, operation, key)`. Changed canonical body under same key returns `422 KEY_REUSED`; concurrent in-flight reuse returns `409 IN_PROGRESS`.

### 4.1 Protocol callbacks vs keyed writes

| Route | Kind | Replay mechanism |
|---|---|---|
| `GET /api/v1/auth/login` | Protocol initiation | Fresh cryptographic `state`, `nonce`, PKCE challenge per attempt. |
| `GET /api/v1/auth/callback` | Protocol callback | Single-use atomic `state` consumption + browser-bound cookie + `nonce` check. **Not** an `Idempotency-Key` route. |
| `GET /api/v1/auth/step-up` / callback | Protocol step-up | Same single-use `state`/`nonce`/PKCE flow; updates `mfaVerifiedAt` and rotates session. |
| `POST /api/v1/auth/logout` | Session mutation | CSRF + same-origin. Idempotent by effect (revoking an already-revoked session clears cookie and returns `200`). |
| All other `POST`/`PATCH`/`DELETE` routes below | Keyed write | CSRF + same-origin + `Idempotency-Key` (F01). |

### 4.2 Endpoint matrix

#### `POST /api/v1/platform/organizations` — Provision organization, initial branch, entitlement, and owner invite
- **Actor:** Platform operator (`platform` realm, active).
- **Input:** `{ "displayName": string, "timezone": "Asia/Kolkata", "initialBranch": { "displayName": string, "code": string }, "entitlements": { "appointmentsEnabled": true }, "initialOwner": { "intendedRecipientHint": string, "displayName": string } }` (unknown fields rejected).
- **Response (`201`):** `{ "organizationId": string, "branchId": string, "entitlementId": string, "invitationId": string, "invitationExpiresAt": string, "redeemUrl": string }` (opaque single-use token returned once in response body only; never logged or stored in plaintext).
- **Errors:** `401 AUTH_REQUIRED`, `403 FORBIDDEN_REALM` / `403 FORBIDDEN_CAPABILITY`, `422 VALIDATION_ERROR` / `422 KEY_REUSED`, `409 IN_PROGRESS`, `429 RATE_LIMITED`, `503 RESOURCE_BUSY`.
- **Audit:** Action `org.provisioned`, actor, new `orgId`/`branchId`, `invitationId`, request ID. Excludes invitation token and recipient PII.
- **Replay:** Keyed write (F01) scoped to `(operatorAccountId, platform, v1, org.provision, key)`. Receipt stores opaque IDs only (never replays raw token; if token lost, operator must issue a resend/replacement invite).

#### `POST /api/v1/organizations/{orgId}/branches/{branchId}/invitations` — Issue staff invitation
- **Actor:** Owner (`clinic` realm) with `OWNER` grant on `{branchId}`. Fresh MFA (≤5 min) required when `role = 'OWNER'` or `highRisk = true`.
- **Input:** `{ "role": "OWNER" | "RECEPTION" | "DOCTOR", "branchIds": [string], "intendedRecipientHint": string, "resendOfInvitationId"?: string }`. Every `branchId` must be assigned to the calling owner.
- **Response (`201`):** `{ "invitationId": string, "status": "PENDING", "expiresAt": string, "token": string }` (24-hour expiry; stored as SHA-256 digest only; `token` returned once).
- **Errors:** `401 AUTH_REQUIRED`, `403 FORBIDDEN_CAPABILITY` / `403 STEP_UP_REQUIRED`, `404 NOT_FOUND` (foreign/inaccessible org or branch), `409 INVITATION_CONFLICT` / `409 IN_PROGRESS`, `422 VALIDATION_ERROR` / `422 GRANT_CEILING_EXCEEDED` / `422 KEY_REUSED`, `429 RATE_LIMITED` (10/owner/hour per S05).
- **Behavior:** If `resendOfInvitationId` is supplied, atomically mark the prior pending invitation `SUPERSEDED` (invalidating its digest) and insert the new record.
- **Audit:** Action `invitation.issued` (or `invitation.superseded`), actor, `orgId`, `branchId`, `invitationId`, role, request ID. Excludes raw token and recipient hint.
- **Replay:** Keyed write (F01). Receipt omits raw token; client must explicitly resend to mint a new token.

#### `POST /api/v1/invitations/accept` — Redeem invitation (atomic single-use)
- **Actor:** Authenticated user (`clinic` realm) who has completed OIDC login with MFA (and `phishing_resistant` MFA if invited role is `OWNER`). No prior clinic membership required.
- **Input:** `{ "token": string }`. Rejects token in URL query string (S01).
- **Response (`200`):** `{ "organizationId": string, "branchIds": [string], "membershipId": string, "role": string, "scopeVersion": number }`. Rotates session ID and binds CSRF token.
- **Errors:** `401 AUTH_REQUIRED`, `403 MFA_STRENGTH_INSUFFICIENT` / `403 INVITATION_RECIPIENT_MISMATCH`, `404 INVITATION_INVALID` (uniform error for unknown, wrong-digest, already-used, superseded, and expired tokens per D18 to prevent probing; internal reason codes are audited separately), `422 VALIDATION_ERROR` / `422 KEY_REUSED`, `429 RATE_LIMITED`, `503 RESOURCE_BUSY`.
- **Server checks under locks (C02 Rank 1):** Look up by token digest. Lock org entitlement, invitation row, inviter membership, and target account/membership in sorted order. Recheck: `status = 'PENDING'`, `expiresAt > clock_timestamp()`, inviter still holds active `OWNER` authority covering all granted branches, target identity meets MFA policy and recipient check (no email/phone auto-link), grant ceiling intact. Atomically transition invitation to `ACCEPTED`, create/update membership & branch grants, increment `scopeVersion`, insert audit event.
- **Audit:** Action `invitation.accepted` (or `invitation.rejected` with generic reason code), actor, `orgId`, `invitationId`, outcome, request ID. Never logs token.
- **Replay:** Keyed write (F01) scoped to `(actorAccountId, invitation.accept, key)`. Duplicate redemption with a **different** key fails because status is no longer `PENDING`.

#### `POST /api/v1/organizations/{orgId}/branches/{branchId}/invitations/{invitationId}/revoke` — Revoke pending invitation
- **Actor:** Owner (`clinic` realm) with `OWNER` grant on `{branchId}`.
- **Input:** `{ "reason": string }`.
- **Response (`200`):** `{ "invitationId": string, "status": "REVOKED" }`.
- **Errors:** `401 AUTH_REQUIRED`, `403 FORBIDDEN_CAPABILITY`, `404 NOT_FOUND`, `409 INVITATION_NOT_PENDING` / `409 IN_PROGRESS`, `422 KEY_REUSED`.
- **Audit:** `invitation.revoked`. **Replay:** Keyed write (F01).

#### `POST /api/v1/organizations/{orgId}/branches/{branchId}/members/{membershipId}/revoke` — Revoke member or branch grant
- **Actor:** Owner (`clinic` realm) with `OWNER` grant on `{branchId}`. Fresh MFA (≤5 min) required when revoking an `OWNER` or performing an ownership transfer/demotion.
- **Input:** `{ "expectedVersion": integer, "scope": "BRANCH" | "ORGANIZATION", "reason": string }`.
- **Response (`200`):** `{ "membershipId": string, "version": integer, "status": "ACTIVE" | "REVOKED", "revokedBranchIds": [string] }`.
- **Errors:** `401 AUTH_REQUIRED`, `403 FORBIDDEN_CAPABILITY` / `403 STEP_UP_REQUIRED`, `404 NOT_FOUND`, `409 LAST_OWNER_PROTECTED` / `409 VERSION_CONFLICT` / `409 IN_PROGRESS`, `422 VALIDATION_ERROR` / `422 KEY_REUSED`, `503 RESOURCE_BUSY`.
- **Last-owner invariant (S01):** Lock organization owner guard row exclusively (C02 Rank 1), recount active `OWNER` memberships with active `account.status = 'ACTIVE'`, and reject if the operation would reduce the count below `1`. To transfer ownership, the successor must already hold a verified active `OWNER` membership before the predecessor can be revoked/demoted.
- **Effect:** Increments `membership.revocationEpoch` (and revokes affected active sessions / disconnects subscriptions). Also revokes unused pending invitations issued by the revoked actor when revoked for compromise/removal (S01).
- **Audit:** `membership.revoked` or `branch_grant.revoked`. **Replay:** Keyed write (F01).

#### `GET /api/v1/context` — Read authenticated branch context
- **Actor:** Any authenticated user (`clinic` or `platform` realm).
- **Response (`200`, `Cache-Control: no-store`):** `{ "accountId": string, "realm": "clinic" | "platform", "activeOrgId": string | null, "activeBranchId": string | null, "scopeVersion": number, "availableBranches": [{ "orgId": string, "branchId": string, "displayName": string, "role": string }], "mfaStrength": string, "mfaVerifiedAt": string, "idleExpiresAt": string, "absoluteExpiresAt": string, "csrfToken": string }`.
- **Errors:** `401 AUTH_REQUIRED`, `401 SESSION_EXPIRED`, `401 SESSION_REVOKED`.
- **Audit:** None for normal reads (denials audited per O01). Does **not** extend `lastUserActivityAt` when called by background polling.

#### `POST /api/v1/context/select` — Select or switch active organization and branch
- **Actor:** Authenticated `clinic` realm user.
- **Input:** `{ "orgId": string, "branchId": string }`.
- **Response (`200`, `Cache-Control: no-store`):** Updated context projection with new `scopeVersion` and `csrfToken`. Rotates `__Host-clinic_session` cookie on organization switch (S02).
- **Errors:** `401 AUTH_REQUIRED`, `403 FORBIDDEN_REALM`, `404 NOT_FOUND` (if org/branch missing, inactive, or not granted to caller — uniform `404` per S03 to avoid existence clues), `422 VALIDATION_ERROR` / `422 KEY_REUSED`, `409 IN_PROGRESS`.
- **Audit:** `context.switched` (actor, previous/new `orgId`/`branchId`, rotated flag, request ID).
- **Replay:** Keyed write (F01).

#### `POST /api/v1/auth/logout` — Revoke current session
- **Actor:** Authenticated user (`clinic` or `platform` realm).
- **Input:** Empty body `{}` (CSRF header + same-origin required).
- **Response (`200`, `Cache-Control: no-store`):** `{ "loggedOut": true }`. Clears `__Host-clinic_session` cookie.
- **Errors:** `403 CSRF_INVALID` / `403 ORIGIN_INVALID`. (Missing/already-revoked session still clears cookie and returns `200` without leaking session state.)
- **Audit:** `session.logged_out` (actor if valid, request ID).

## 5. Database boundary and worker isolation (S04)

- Runtime API role has neither `SUPERUSER`, table ownership, nor `BYPASSRLS`.
- Scoped tables (`membership`, `branch_grant`, `invitation`, `session` scope fields, `audit_event`) enforce `ENABLE ROW LEVEL SECURITY` and `FORCE ROW LEVEL SECURITY` with explicit `USING` (read) and `WITH CHECK` (write) predicates.
- Transaction-local context (`app.account_id`, `app.org_id`, `app.branch_id`, `app.realm`) is set strictly from validated server-side session/membership state via `SET LOCAL`, and cleared on commit, rollback, cancellation, and pool reuse (T10).
- Absent or malformed scope evaluates to `FALSE` (fail-closed).
- Background workers run under a separate restricted credential with explicit job scope per transaction; workers cannot cross tenant boundaries or inherit pooled context from previous jobs.
- Global checks (e.g., `(issuer, subject)` lookup during OIDC callback or cross-tenant conflict boolean check) use narrow privileged interfaces with pinned `search_path`, revoked `PUBLIC` execution, and parameterized inputs.

## 6. Concurrency and lock order summary (C02)

All identity/provisioning mutations follow C02 Rank 1 & Rank 2:
1. Rank 1 security guards in order: `account` → `login_session` → `organization_entitlement` (and org owner guard for owner mutations) → `membership` → `branch_grant`.
   - Shared locks (`FOR SHARE`) for ordinary read/use.
   - Exclusive locks (`FOR UPDATE`) for mutations.
   - When an action touches both actor and target (e.g., invite revocation, membership revocation, owner transfer), lock both sorted by immutable UUID bytes.
2. Rank 2: transaction-scoped nonblocking advisory lock derived from full idempotency scope & key, then durable operation receipt row.
3. No session-scoped advisory locks. No database lock held across OIDC HTTP calls.
4. Revocation waits for already-authorized writes holding shared guards. Any request arriving after revocation commits fails authorization, including replay.

## 7. Provider-dependent decisions (resolved in M0-02 as Working defaults)

All eight questions below are recorded as **Working** decisions in [docs/DECISIONS.md](../docs/DECISIONS.md) (D16–D19). They remain provisional until confirmed before pilot rollout, and no external provider account has been registered.

| # | Question | Working decision | Ref |
|---|---|---|---|
| 1 | OIDC provider selection | Self-hosted Keycloak (standard OIDC + PKCE `S256`, no vendor SDK lock-in). Alternatives documented (Auth0, Clerk, Cognito, Ory). | D16 |
| 2 | MFA claim mapping | `acr`: `urn:clinic:loa:phishing_resistant` (WebAuthn/passkey) for owners & operators; `urn:clinic:loa:mfa` for standard staff. `auth_time` within 5 min for step-up. | D17 |
| 3 | Revocation feed & freshness | OIDC Back-Channel Logout 1.0 (`POST /api/v1/auth/backchannel-logout`) + ≤5 min revocation-watermark check; fail closed for privileged mutations when stale. | D17 |
| 4 | Recipient binding & invite error uniformity | Out-of-band/policy check without email/phone auto-linking; uniform `404 INVITATION_INVALID` for unknown/wrong/superseded/expired/redeemed tokens. | D18 |
| 5 | Same-org branch switch rotation | Update `activeBranchId`, increment `scopeVersion`, rotate CSRF token; org switch rotates the server session ID. | D18 |
| 6 | Provider outage & recovery | Outage blocks new login/step-up; failed MFA recovery routes to two-person operator/owner verification (no phone-only reset or local password fallback). | D19 |
| 7 | Local dev & CI testing | Deterministic RS256 mock OIDC issuer in test harness (no external network access). | D19 |
| 8 | Cookie & domain topology | Single same-site origin proxy (`/api/v1/*` → FastAPI) for `__Host-` cookies, `SameSite=Lax`, no wildcard CORS. | D19 |

Revision 023. See [reception follow-up](../specs/023-reception-followup.md) for R1–R5. Explicit staff activity can renew idle time without treating polling as activity. Branch visit history and desk receipts use existing role boundaries.
