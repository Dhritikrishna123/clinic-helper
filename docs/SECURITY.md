# Security requirements and release gates

Revision 0.2 · P01–P08. Threats include unauthorized outsiders, compromised accounts, curious insiders, misconfigured tenants, shared reception devices, forged requests, unsafe integrations and dependency compromise. All controls are requirements awaiting verification. See [privacy](PRIVACY.md) for permitted uses and [tests](TEST_STRATEGY.md) for evidence.

## S01 · Authentication and recovery

Use a maintained OIDC provider. Backend owns authorization-code exchange with PKCE S256, one-use state and nonce bound to the initiating browser. Validate exact redirect, trusted issuer, supported signature algorithms, audience, authorized party when required, expiry and nonce with maintained libraries. Allow only configured issuer metadata and keys. Reject invalid, replayed or mismatched callbacks. Link identities by verified issuer and subject only. Never auto-link staff using a phone number or email. Follow [OAuth security best practice](https://www.rfc-editor.org/rfc/rfc9700.html).

Require individual staff accounts and MFA. Require phishing-resistant MFA for owners and operators. Require fresh MFA within five minutes for owner transfer, high-risk grant changes, reversals, practitioner links, bulk export and recovery changes. Disable unsupported privileged operations. Separate platform and clinic sessions. No shared desk password, implicit operator impersonation or local login fallback when identity service fails.

Owner creates an invitation for named branch, role and intended verified recipient. Expire after 24 hours, store only token digest, single-use atomic acceptance. Recheck inviter authority, target identity and grant ceiling at redemption. Resend invalidates prior token. No sensitive query logging or third-party scripts in redemption flow. Prevent deletion or demotion of last active owner by locking organization guard and recounting owners. Require a verified successor for transfer.

Recovery uses provider-managed verified factors, uniform responses and rate limits. No phone-only reset of privileged staff. Failed proof routes to documented two-person review. Notify account through previously verified channel and revoke all sessions, unused invites issued by compromised actor and pending elevation. No support bypass. Identity provider outage blocks new login and elevation. Existing sessions may operate only while local checks and revocation freshness requirements are satisfied.

## S02 · Session and browser

Use high-entropy opaque server sessions. Set __Host- prefixed cookie, Secure, HttpOnly, Path=/, SameSite=Lax, no Domain. Rotate after login, recovery, elevation and organization switch. Never put bearer tokens in browser storage. Initial idle limit 15 minutes, absolute eight hours, shared desk privacy screen after two minutes of user inactivity. Polling does not extend idle time. Require user verification to unlock. No sensitive content in tab titles or lock screen.

Check local active session, account status, revocation epoch and expiry on every request. Logout revokes server record and clears local state. Role reductions invalidate affected sessions and disconnect subscriptions. Provider revocations must propagate within a measured five-minute target. If the revocation feed misses its freshness bound, require fresh provider verification or fail closed. Coordinate tab logout and scope change. Discard responses for an old scope and clear caches before showing another branch. See [OWASP session guidance](https://cheatsheetseries.owasp.org/cheatsheets/Session_Management_Cheat_Sheet.html).

For cookie-authenticated mutations enforce same-origin checks and a session-bound CSRF token including logout, invitation acceptance and scope switch. No state-changing GET except validated protocol callbacks. No credentialed wildcard CORS. Use exact origin allowlists, protected transport and HSTS after domain validation. Enforce CSP with nonces, no framing, no object embeds, restrictive base and form destinations, nosniff and no-referrer. Escape output by context. Disable service worker and CDN caching for authenticated responses including errors. No session replay analytics on patient screens.

## S03 · Authorization by action and object

Apply [OWASP authorization guidance](https://cheatsheetseries.owasp.org/cheatsheets/Authorization_Cheat_Sheet.html). Deny unknown actions. Require active account, active scoped membership, branch grant, feature entitlement, role permission, permitted relationship, fields and state. Intersect permissions with resource scope. No union of roles from different branches. Derive scope from authenticated access, never trust a client-supplied role, price, organization header or practitioner ID.

| Action | Operator | Owner | Reception | Doctor |
|---|---|---|---|---|
| Provision tenant and verify practitioner | Scoped only | No | No | No |
| Staff grants, engagement and schedule | No | Assigned branches | No | No |
| Patient search and booking | No | Assigned branches | Assigned branches | No general lookup |
| Queue and visit state | No | Desk rules | Desk rules | Own call and completion only |
| Prior visit history | No | Administrative only | Administrative only | Own completed visits at assigned branch |
| Record fee | No | Yes | Yes | No |
| Reverse and aggregate finance | No | Fresh proof for reversal | No | No |

Doctor responses exclude financial fields, contact details unless specifically authorized and unrelated patient history. Platform verification views exclude visits and patient records. Patient self-service is disabled. Before public access require verified subject-to-patient or active delegated link. A shared phone confers no access. Delegation must expire and be revocable.

Scope list, count, detail, nested includes, pagination, downloads, workers, operation receipts, event streams and caches identically. Use opaque tenant-bound cursors. Return 404 for inaccessible object IDs and 403 for forbidden capabilities within known scope. No existence clues through errors, totals or foreign constraint messages. Review timing and cross-tenant schedule probing. Only authorized owners of verified engagements may test practitioner availability.

## S04 · Database boundary

Runtime role is neither owner, superuser nor BYPASSRLS. Separate migration, backup, audit-reader and worker credentials. Require row security with FORCE where applicable on all scoped tables, explicit read predicates and write checks. Deny absent or invalid scope. Set context transaction-locally from validated membership and clear on rollback, cancellation and pool reuse. Verify policy coverage on new tables and partitions. Apply object-level restrictions in services too. See [PostgreSQL row security](https://www.postgresql.org/docs/current/ddl-rowsecurity.html).

Global practitioner conflict checks use a minimal privileged interface returning a boolean or generic conflict. Pin trusted search path, revoke public execution, parameterize values and review owner privileges. Never grant pharmacy or clinic staff direct database access. Test joins, constraint errors, nested IDs and background workers using actual restricted roles.

## S05 · Abuse and input handling

Initial limits apply across replicas. Enforce both gateway and application limits with trusted proxy configuration. Keys use pseudonymous account, organization and source dimensions. Shared clinic IP alone must not lock a whole practice indefinitely.

| Action | Starting limit | Additional response |
|---|---|---|
| Login or recovery initiation | 5 per identifier and 30 per source per 15 min | Generic result, progressive delays, provider controls |
| Invitation issue | 10 per owner per hour | Alert on repeated recipient changes |
| Patient search | 30 per actor per minute | Limit 20 results, no empty searches or wildcard enumeration |
| Desk mutations | 60 per actor per minute | Per-organization budget and queue protection |
| Future public holds | 3 attempts per patient and 5 per principal per 10 min | C04 live quota, cooldown and anomalous pattern review |

Return 429 with Retry-After. No internal retry amplification. If shared limiter fails, deny new public holds, invitations and recovery initiations. Keep desk work under conservative local caps and database invariants. Monitor degraded mode. Reject unknown fields, malformed encodings, ambiguous timestamps, oversized payloads above 64 KiB for pilot JSON, invalid enum values and unbounded page sizes. Parameterize queries and allowlist sort keys. Disable external URL fetch, unapproved webhooks, arbitrary uploads, raw HTML and bulk export by default.

## S06 · Deployment and incidents

Private database network, encrypted transport with certificate verification, managed secrets and separate environments. Keep secrets out of source, bundles, logs and fixtures. Rotate using overlapping key versions and tested rollback. Pin dependencies, scan secrets and dependencies, review lock changes, isolate CI permissions and require reviewed releases. No production credentials for pull-request jobs. Disable debug traces, interactive docs and detailed health responses on public routes.

Suspected credential or tenant breach triggers immediate containment. Revoke affected sessions and keys, stop exposed endpoints and downstream consumers, preserve restricted evidence and assign incident lead. Determine affected records through audited queries, involve privacy lead, document notification decisions and verify fixes with cross-tenant regression tests before reopening. Unresolved critical or high-impact authorization defects block release.
## PA01-05

Active platform operators retain provisioning and verification. Extra capabilities are explicit rows in platform_capabilities. clinics.manage controls the organization appointment entitlement. sessions.revoke can end clinic sessions and advance a clinic account epoch. audit.read sees platform-only event metadata. An active operator with all three is labeled Superadmin. Only an authorized database administrator can assign capabilities. Revoke the capability row to remove it, or revoke platform operator status for all platform functions. Each control request rechecks authorization before receipt access. Neither the runtime user nor clinic owners can grant platform powers. Production grant workflows and emergency patient access remain out of scope.
