# Security reporting

Report suspected vulnerabilities privately to the repository owner through an established private channel. Do not include sensitive details in issues, pull requests, screenshots or commit messages. If you lack a private channel, ask the owner for one without describing the vulnerability.

Include the affected revision, role, expected behavior, actual impact and a minimal reproduction using synthetic data. Never send passwords, patient records, cookies, private keys or authenticator setup codes.

## Local safeguards

- Keep generated secrets, rendered Keycloak realms, database exports and browser traces out of Git.
- Keep the demo stack on loopback. Use synthetic accounts and fictional payments only.
- If a credential was exposed, notify the owner and revoke or rotate it. Removing the file from the latest commit does not invalidate a leaked secret.
- Follow [access controls](docs/SECURITY.md), [privacy requirements](docs/PRIVACY.md) and [incident recovery](docs/FAILURE_RECOVERY.md). See [readiness checks](docs/TASKS.md) before using real data.
