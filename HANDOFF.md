# Resume here

**Current state** · Documentation baseline 0.3. [M0-01](TASKS.md) is **DONE** (documentation only): created [specs/002-identity.md](specs/002-identity.md) and [specs/002-acceptance.md](specs/002-acceptance.md) (IDN01–IDN22) and linked both from [README](README.md). No application, runtime environment, migration, package scripts or CI has been created in this repository. No application tests have run. All milestones remain pending.

**Next task** · M0-02 in [TASKS](TASKS.md). Record OIDC provider choice, factor support, revocation, setup constraints and alternatives in [docs/DECISIONS.md](docs/DECISIONS.md), and resolve the 8 provider-dependent open questions listed in `specs/002-identity.md` §7.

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