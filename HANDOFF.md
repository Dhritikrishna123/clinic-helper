# Resume here

**Current state** · Git on `main`. **Milestone M0 (`M0-01`–`M0-09`) is DONE.** Backend scaffold, PostgreSQL 16 test DB with restricted roles, migrations `0001`+`0002` (with `FORCE ROW LEVEL SECURITY` and append-only `audit_events`), PyJWT RS256 OIDC verification, opaque `__Host-` sessions, branch context, CSRF/origin/64KiB guards, drift-free OpenAPI + TS types, MedNearby parity inventory (`Nearby@df86a05`), minimal localized shell + `ScopeController`, CI workflow (`.github/workflows/ci.yml`), and [docs/M0_REVIEW.md](docs/M0_REVIEW.md) are all committed and verified (`16/16` backend tests, `2/2` frontend scope tests, `ruff`, `mypy --strict`, `52/52` doc links). Visual screenshot QA (390/768/1440px) and live Keycloak container wiring remain deferred.

**Next task** · M1-01 in [TASKS](TASKS.md). `P01`. Implement operator provisioning, owner invitations, acceptance, and revocation. Prove `A01`–`A02`, last-owner safety, and invitation races against PostgreSQL.

## Start a session

1. Read [AGENTS](AGENTS.md), [README](README.md), [CONTEXT](CONTEXT.md), [decisions](docs/DECISIONS.md) and the current [evidence log](IMPLEMENTATION.md).
2. Check the working tree for local changes. If this note is stale, reconcile it with actual files and test evidence. Preserve the user's edits.
3. Read only the relevant task row, detailed brief and linked contract sections. Apply [completion criteria](DEFINITION_OF_DONE.md). For coding tasks also use [standards](CODING_STANDARDS.md) and [layout](PROJECT_STRUCTURE.md).
4. Complete the selected task, verify it and leave a concise update. If blocked, document the exact dependency and work that remains. Never invent passing results.

## Pending choices

OIDC provider and exact tooling versions remain undecided. Public checkout and live payments are disabled. Deployment, real patient use and MedNearby changes are outside this assignment. Detailed public hold cases exist solely to protect future compatibility.

## Copyable agent prompt

> Open HANDOFF.md and follow its reading order. Work on the next eligible task in TASKS.md only. Follow the referenced contracts and DEFINITION_OF_DONE.md. Report actual evidence, unresolved issues and the next task. Update the task status, evidence log and handoff before stopping.

## End-of-session update

Replace the current state and next task above with verified facts. Include any unfinished file, failing test, dependency or decision another agent needs. Keep historical evidence in IMPLEMENTATION.md. Keep this handoff short.