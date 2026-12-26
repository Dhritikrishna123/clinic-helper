# Resume here

**Current state** · M0-R implemented locally. Read [verification and setup](docs/M0_REMEDIATION.md) and [R01–R08](specs/003-remediation.md). The clinic shell and backend run independently of MedNearby. Migration 0003 is required. No public release or live patient use.

**Next task** · M1-01 after local review. Implement operator provisioning, invitations and revocation. Verify last-owner safety, A01–A02 and invitation races. Keep remote Actions verification separate. Never assume a configured remote.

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