# M0-R verification and local setup

This supersedes the M0-06 through M0-09 assessment in [M0_REVIEW](M0_REVIEW.md). Scope is the [remediation contract](../specs/003-remediation.md). No patient records or live customer accounts are required.

## Run locally

1. Use Python 3.12, PostgreSQL 16 with the roles in infra/postgres/init-roles.sql and Node 22.18 or newer. Use a disposable test database separate from the development database. The backend setup commands and test URLs in [M0_REVIEW](M0_REVIEW.md) still apply. Run Alembic upgrade head using the migration account, never the runtime role. Do not downgrade a shared database for testing.
2. In backend copy .env.example to .env and set DATABASE_URL to the restricted application role, MIGRATION_DATABASE_URL to the migration role. Set PUBLIC_ORIGIN and CORS_ALLOWED_ORIGINS to http://localhost:3000 for loopback. Set OIDC_ISSUER to the full trusted realm URL, OIDC_CLIENT_ID and OIDC_CLIENT_SECRET to the confidential clinic client. For platform access configure separate PLATFORM_ISSUER, PLATFORM_CLIENT_ID and PLATFORM_CLIENT_SECRET. Leave unused realms unconfigured. Use HTTPS outside local development.
3. Configure Keycloak standard authorization code flow with S256 and exact callback http://localhost:3000/api/v1/auth/callback. Disable direct grants and unrestricted redirect patterns. Include the basic scope supplying auth_time. Require an MFA flow. Only emit urn:clinic:loa:mfa for verified standard MFA and urn:clinic:loa:phishing_resistant after a verified phishing-resistant factor. Do not use static assurance mappings for deployed users. Never check in realm credentials, OTP seeds or user exports.
4. In backend run `python -m uvicorn app.main:app --host 127.0.0.1 --port 8000 --no-access-log` from the installed environment. Suppress callback queries in all proxy logs. In frontend run `npm ci`, `npm run build` and `npm start`. Open http://localhost:3000/en using that exact hostname. Next proxies the API to loopback. Set CLINIC_API_ORIGIN at build time for another backend.
5. Sign in with a synthetic MFA account. A new account with no grants sees an empty assignment state. Only active assignments are selectable. Operator provisioning is still M1-01. Verify reload and sign-out. Logout revokes the clinic session only. The next login requests fresh authentication.

## Evidence and limits

- R01–R04. Local FastAPI, Keycloak 26.8.4 and PostgreSQL. Tested a disposable realm with required password and TOTP steps and a test-only standard ACR mapper. A trial without basic scope returned 401 because auth_time was absent. After correcting the realm the browser received callback 303, authenticated context 200 twice across refresh and logout 200. This validates the clinic transport and cookie path. Actual assurance mapping and owner passkey ceremonies need independent deployment tests.
- R02–R04. Regression assertions for malformed MFA proof and empty context CSRF failed before the change. The suite now covers signed exchange, issuer checks, stale proof, consumed state after provider failure, transaction release, owner rejection, discovery and rotation. Sessions predating the CSRF change must sign in again.
- R05–R06. English staff shell only. Reviewed sign-in captures at 390, 768 and 1440 pixels against the MedNearby inventory. Browser tests cover keyboard access, horizontal overflow, a branch selection with synthetic responses and logout. No claim of full dashboard or accessibility certification.
- R07. CI includes locked installation, frontend compilation and browser tests plus dependency and secret checks. Local npm production audit reported zero advisories. Remote Actions, Python advisory scanning and container-based secret scanning are separate gates. No Git remote was configured.
- R08. This is a development gate, not pilot approval. Before deployment verify distributed login throttling, revocation feed and provider logout per D17, real WebAuthn assurance, production proxy and secret handling, independent access review, and the remaining M5 controls. Domain booking and financial logic are untouched.

## Rollback

Stop traffic and invalidate affected sessions. Restore a compatible backend and frontend together. In a disposable environment `alembic downgrade 0002_auth_and_audit` removes only the two new SELECT policies. Reapply head before enabling the new branch selector. Do not remove existing identity tables or disable tenant policies.
