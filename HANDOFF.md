# Resume here

**Current state** · Git on `main`. **Milestone M0-R and M1 (`M1-01`–`M1-04`) are implemented and locally verified.** Migrations `0001`–`0007` are applied and rollback-rehearsed against PostgreSQL `16.6-alpine` (`clinic-postgres-test`). All `11/11` tenant-scoped tables enforce `FORCE ROW LEVEL SECURITY`. Backend passes `ruff`, `mypy --strict` (35 files), and `25/25` `pytest` tests (including real concurrency races for `IDN10`, `IDN12`, and `A03`). Frontend passes `eslint`, `tsc --noEmit`, `test:scope` (`2/2`), and `next build --webpack` (`Next.js 16.5.3`). No public release, remote push, or MedNearby edits.

**Next task** · Independent architectural and security review of M1, then **M2-01** in [TASKS](TASKS.md) (`P07`. Operation receipts, lookup, audit, and outbox boundaries). Do not start M2 before review sign-off.

## Start a session

1. Read [AGENTS](AGENTS.md), [README](README.md), [CONTEXT](CONTEXT.md), [decisions](docs/DECISIONS.md) and the current [evidence log](IMPLEMENTATION.md).
2. Check the working tree for local changes. If this note is stale, reconcile it with actual files and test evidence. Preserve the user's edits.
3. Read only the relevant task row, detailed brief and linked contract sections. Apply [completion criteria](DEFINITION_OF_DONE.md). For coding tasks also use [standards](CODING_STANDARDS.md) and [layout](PROJECT_STRUCTURE.md).
4. Complete the selected task, verify it and leave a concise update. If blocked, document the exact dependency and work that remains. Never invent passing results.

## Pending choices

Keycloak is the working provider. Configure an environment-specific realm and run the deployment checks in the remediation guide. Public checkout and live payments are disabled. Deployment, real patient use and MedNearby changes are outside this assignment. Detailed public hold cases exist solely to protect future compatibility.

## Copyable agent prompt

> Open HANDOFF.md and follow its reading order. Work on the next eligible task in TASKS.md only. Follow the referenced contracts and DEFINITION_OF_DONE.md. Report actual evidence, unresolved issues and the next task. Update the task status, evidence log and handoff before stopping.

## End-of-session update

Replace the current state and next task above with verified facts. Include any unfinished file, failing test, dependency or decision another agent needs. Keep historical evidence in IMPLEMENTATION.md. Keep this handoff short.