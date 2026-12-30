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

D20 (working) · M1-R refines D18. Bind invitations to existing account UUIDs shared out of band. Leave is branch-local for new records. Enforce shared limits in PostgreSQL. Preserve previous receipt redaction on downgrade. See [007](../specs/007-m1-remediation.md).

D21 · LD10. Local Keycloak requires signed AMR from password and WebAuthn executions with user verification. Apply only to exact local issuers in development. This supersedes static demo assurance. No change to deployed D17.
D22 · Local authentication options per specs/009-login.md. Verified discoverable passkeys count as phishing resistant. Password with OTP is standard only. Never derive strength from a requested method.
D23 · M1.5 follows specs/010-workspaces.md. Review before provisioning. Share a clinic identity across authorized branches. Separate platform entry. Recovery stays assisted under D19.

D24 (working) Platform capabilities extend operator RBAC. Explicit grants gate appointment entitlement changes, clinic session revocation and audit access. No patient access. See 012.
D25 (working) Expand local synthetic fixtures without changing the set of interactive credentials. Defer visit history to actual reservations. See 013.

D26 (working). M2-02 adds versioned cancellation with controlled reason codes to verify A09 and T22 before other transitions. See specs/014-desk-reservations.md. Keep public holds disabled.

D27 (working). The desk starts booking from a dated session, fetches an authorized quote with availability and explicitly verifies patient and fee before booking. Default walk-in is editable. Measure B05 using the scope in spec 015.

D28 (working, revision 0.3). B07 preserves the original creation body and operation receipt. Return a separate X-Appointment-Status snapshot on creation and replay to distinguish cancellation during recovery. B08 applies active branch matching to availability as well as creation and lookup. No new lock or migration.

D29 (working). P05 uses a session queue command with explicit appointment identity and version for call-next. This lets the server reject a changed head instead of silently substituting another person. Read and replay require active scope and live assignment. Claim occupancy remains independent of consultation progress. A global partial unique index covers active practitioners across tenants. Delay changes only the session. No automated call correction or notification.

D30 (working). Owners control session disruption. Owners and reception can cancel or move eligible visits within the active branch. A move creates a linked confirmed successor and releases the original in one transaction. Check-in and token serial do not transfer. Same-session slot moves can reuse one unit of capacity. D29 still requires active authorization and branch assignment. Staff may read the affected queue, replay receipts and owners may pause or close after practitioner deactivation. Doctor access and reopening still require live eligibility. Leave and closure require manual follow-up. No external notifications.

D31 (working, M3-03). The shared staff workspace uses the active grant for the selected branch. Desk and team reads reject inactive selections even with a valid grant there. Multiple grants never combine privileges. Doctors see only assigned sessions and use the same queue with care and delay controls. Reception handles arrivals and visit changes. Preserve D29 for explicitly instructed calls and D30 for owner-only session changes. Version changes replace stale delay input, while an unchanged session preserves in-progress edits. No new write or migration.

D32 (working, P06). Manual payments with pre-consultation timing by default and configurable clinic terms. [020](../specs/020-payment-policy.md) proposes reminder enforcement, owner-controlled full refunds and optional doctor splits. Retain I04 and F04. Approval is distinct from verified return. No gateway or payouts.

D33 (working, M4-01 and M4-02). [021](../specs/021-finance-api.md) supersedes the initial payment routes and combined version rule. Visit versions encode care progress under 0014. A separate financial version advances on every payment command. Money commands must match both versions. Cancellation, move and absence re-read payment state under the locked visit. Settings writes take the strong organization lock before any receipt. The initial evidence and two-person controls are branch-wide, applying to every reason. When required, record a supporting REF- reference. No automated provider verification. Fixed compensation cannot exceed a positive fee. Allocation uses immutable visit terms and the later payment or completion day. Paid but unearned is a daily movement, so recognition on a later day has a negative movement. Owner approval never counts as cash. Only the claiming owner may post the return. Another owner may freeze it for review. Resume is only for confirmed prior handover.

Revision 023. See [reception follow-up](../specs/023-reception-followup.md) for R1–R5. Explicit staff activity can renew idle time without treating polling as activity. Branch visit history and desk receipts use existing role boundaries.
