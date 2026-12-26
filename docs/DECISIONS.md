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

## Revision 0.3 · M0-02 · OIDC provider and identity contract defaults

Status: `Working` proposals (not yet user-confirmed). Supersedes no existing D01–D15 ID; adds D16–D19 to resolve the eight provider-dependent gaps listed in [specs/002-identity.md](../specs/002-identity.md) §7 before M0-03 scaffolding. No external provider account or registration is created.

| ID | Status | Decision, rationale and alternatives |
|---|---|---|
| D16 | Working | **OIDC provider: self-hosted Keycloak (latest supported LTS container, standard OIDC + PKCE `S256`)** for local dev, CI, and pilot baseline. Backend speaks standard OIDC Discovery, JWKS, Authorization Code + PKCE `S256`, and Back-Channel Logout 1.0 only — no vendor SDK lock-in. *Setup constraints:* requires isolated realm per environment (or separate `platform` and `clinic` clients/realms), TLS termination in front of Keycloak, pinned container image digest, and managed database backup. *Alternatives considered:* **Auth0** (strong managed WebAuthn/actions, fast setup, but external SaaS account/network dependency and per-MAU cost); **Clerk** (smooth Next.js UX, but weaker standard OIDC back-channel logout / backend-owned PKCE parity and vendor coupling); **AWS Cognito** (lower cost, India region, but rougher WebAuthn/step-up ergonomics and custom OIDC claim limitations); **Ory Kratos/Hydra** (strong open-source security, higher operational complexity than Keycloak for a small team). *Rollback/swap:* swap `OIDC_ISSUER`, `OIDC_CLIENT_ID`, and `acr`/`amr` mapping config; internal identity relies solely on `(iss, sub)`. |
| D17 | Working | **MFA claim mapping & revocation freshness (S01, S02):** Map `amr` / `acr` from the configured issuer via allowlist config. For Keycloak baseline: `phishing_resistant` requires `acr = urn:clinic:loa:phishing_resistant` (WebAuthn/passkey/FIDO2 authenticator); `standard` accepts `urn:clinic:loa:mfa` (TOTP or WebAuthn). Require `auth_time` within 5 minutes for step-up actions. *Revocation:* enable OIDC Back-Channel Logout 1.0 (`POST /api/v1/auth/backchannel-logout`) plus a periodic provider revocation-watermark poll (target ≤5 min freshness). If revocation sync stalls past 5 minutes, fail closed for privileged mutations and require fresh provider verification (S02). |
| D18 | Working | **Invitation recipient binding, error uniformity, and branch-switch rotation:** During redemption, validate `intendedRecipientHint` out-of-band / via exact configured policy (never auto-link by email/phone). Return uniform `404 INVITATION_INVALID` for unknown, wrong-digest, superseded, expired, or already-redeemed tokens to prevent token/existence probing (audit logs still record the internal reason code). Same-organization branch switching updates `activeBranchId`, increments `scopeVersion`, and rotates the CSRF token without mandatory session-ID rotation; **organization switching** still rotates the server session ID (S02). |
| D19 | Working | **Local mock OIDC, outage recovery, and cookie/domain topology:** Local dev and CI tests (`IDN01`–`IDN04`, `T12`) use an in-process/containerized deterministic mock OIDC issuer (signed RS256 JWKS, controllable `iss`/`aud`/`nonce`/`exp`/`acr`/`amr` and replay fixtures) with zero external network access. *Provider outage:* blocks new login and step-up; failed MFA recovery proof routes to documented two-person operator/owner verification (no phone-only reset or local password fallback). *Topology:* serve Next.js frontend and FastAPI API behind one same-site origin proxy (`/api/v1/*` proxied to FastAPI) so `__Host-clinic_session` and `__Host-clinic_auth` cookies (`Secure; HttpOnly; Path=/; SameSite=Lax`, no `Domain`) work without cross-site cookies or wildcard CORS. |

Affected requirements and tests: P01, P07, P08; S01–S02; `specs/002-identity.md`; `specs/002-acceptance.md` (`IDN01`–`IDN22`); `T12`, `T13`. No migration or runtime rollback needed (documentation baseline only).
