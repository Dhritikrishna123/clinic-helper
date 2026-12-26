# Resume here

**Current state** · Git on `main`. [M0-01](TASKS.md)–[M0-06](TASKS.md) are **DONE**. Migrations `0001_identity_and_tenancy` and `0002_auth_and_audit` are applied and rollback-rehearsed. `ruff`, `mypy --strict` (17 files), and all `14/14` backend tests pass (including `A01`, `A02`, `T09`–`T13`, `T21`).

**Next task** · M0-07 in [TASKS](TASKS.md). Review OpenAPI snapshot (`contracts/openapi.json`) and generate typed TypeScript client. Test error contracts, role projections, and regeneration without drift.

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