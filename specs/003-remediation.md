# M0-R · Foundation remediation

Reopens M0-06 through M0-09. Supersedes the earlier completion assessment. Preserve the M1 boundary on provisioning, clinical records and invitations. Use only synthetic fixtures.

| ID | Required change | Gate |
|---|---|---|
| R01 | Configured Keycloak discovery, isolated clinic and platform issuers, fixed callback, PKCE S256 and signing key selection. No fallback login. | R01 test follows login through signed callback, rejects mismatched metadata and replay. Live provider evidence tracked separately. |
| R02 | Require signed auth_time, correct authorized party and approved MFA level. Owners and operators require phishing resistant proof. | Reject absent, invalid, future and stale proof. Verify owner access checks. |
| R03 | Consume state and cookie in one conditional update. Commit before network calls. Issue session in new transaction. | Provider observes no open transaction. Failure consumes attempt. |
| R04 | Derive recoverable CSRF proof from secret session token plus scope version. Store digest only. | Reload and concurrent tabs obtain same proof. Rotate on scope change. Old proof rejected. Polling never renews idle time. |
| R05 | Install runnable localized Next.js shell, API proxy and login, context, switch and logout controls. | Locked install, typecheck, lint and production build. |
| R06 | Review MedNearby style, keyboard interaction and stale response suppression. | Inspect screenshots at 390, 768 and 1440 widths, check dark mode and overflow. |
| R07 | CI verifies backend, generated contracts, client build, browser flows and scanning. | Record local versus remote evidence independently. |
| R08 | Reconcile review, handoff and status against evidence. | Keep live-provider, release and remote gates open if unverified. |

Browser callbacks use a fixed local redirect to the desk for HTML navigation. JSON clients retain the context response. A session without active scope can load its own authorized branch choices only. Unconfigured realms fail closed. Public tenant registration and platform role grants are outside this change. No external deployment.
