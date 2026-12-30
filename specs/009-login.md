# M1 sign-in options and continuity

D22 updates LD10 for the two local development realms only. Keep D17 and production defaults. No M2 work.

- L01. Choose a discoverable, user-verified passkey directly, or use password then passkey for sign-in and first setup. Require a fresh assertion after enrollment. Never issue a session on registration alone.
- L02. Clinic doctors and receptionists may choose password and authenticator-app code. Treat signed password and OTP executions only as standard. Deny platform and owner access with that strength. Reject missing, unknown, legacy static or password-only assurance. Preserve PKCE, state, nonce, issuer, audience, freshness and cookie protections.
- L03. Keycloak owns all credential entry. Match the clinic illustration, spacing, type, colours and dark mode at desktop and mobile sizes. Replace the blocking label prompt with an in-page device name. Cancel or failure must allow returning to sign-in. Do not claim a passkey exists after a failed enrollment.
- L04. Preserve previous volumes. Invalidate old local sessions. Test real redirects, password-free assertion, password plus passkey, authenticator codes, denials and all earlier LD12 workflows. Use disposable credentials in isolated Keycloak. No dialog acceptance in tests. Record physical device limitations and re-enrollment requirements.

See [M1.5 workspace flows](010-workspaces.md) for current entry points, enrollment, branch selection and account controls.
