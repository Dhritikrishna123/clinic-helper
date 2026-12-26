# Resume here

**Current state** · Documentation baseline 0.3 (Git initialized on `main`). [M0-01](TASKS.md) and [M0-02](TASKS.md) are **DONE** (documentation only): identity spec [specs/002-identity.md](specs/002-identity.md), acceptance cases [specs/002-acceptance.md](specs/002-acceptance.md) (`IDN01`–`IDN22`), and Working decisions `D16`–`D19` in [docs/DECISIONS.md](docs/DECISIONS.md) (Keycloak self-hosted OIDC baseline, `acr`/`auth_time` MFA mapping, back-channel logout + 5-min revocation freshness, uniform `404 INVITATION_INVALID`, deterministic mock OIDC harness, same-site `__Host-` proxy topology). No application, runtime environment, migration, package scripts or CI has been created yet. All milestones remain pending.

**Next task** · M0-03 in [TASKS](TASKS.md). Backend scaffold and isolated local PostgreSQL. Pin versions. Verify clean install, health checks and disposable test database connection.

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