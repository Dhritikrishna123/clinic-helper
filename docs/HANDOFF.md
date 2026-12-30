# Engineering handoff

**DEP-01** Refresh the backend environment from `backend/requirements.lock` and reinstall the editable package before starting the demo. No migration is required for this update. See [dependency verification](IMPLEMENTATION.md#dep-01).

Pre-M5 [023 R1–R6](../specs/023-reception-followup.md) implemented locally. See [evidence](IMPLEMENTATION.md) for the live blind trial, session verification and remaining pilot checks. M5 has not started.

**Current state** - M4-01 and M4-02 implemented locally on 0015_finance. See [payment policy](../specs/020-payment-policy.md) and [finance API](../specs/021-finance-api.md). See [staff workflows](../specs/019-workflows.md). See [session changes](../specs/018-session-changes.md). See [queue contract](../specs/017-queue.md), [API](API.md), [evidence](IMPLEMENTATION.md) and [M2-03 review closure](M2_03_REVIEW.md). Mistaken-call correction is disabled pending approval of [016](../specs/016-mistaken-call.md). Synthetic data only.

**Usability before M5** - See [022](../specs/022-staff-usability.md) for the staff trial script. Automated checks cannot verify ease for first-time users.

**Next planned technical task** - M5-01. Review P08 and run the capacity, monitoring, restore and incident exercises. Synthetic payments only. Human usability and production load tests remain open. Do not commit or push without authorization.

The [documentation index](README.md) now links product and engineering guides. Use [contributor instructions](../CONTRIBUTING.md) for local verification.

## Start a session

1. Read [AGENTS](../AGENTS.md), [README](../README.md), [CONTEXT](CONTEXT.md), [decisions](DECISIONS.md) and the current [evidence log](IMPLEMENTATION.md).
2. Check the working tree for local changes. If this note is stale, reconcile it with actual files and test evidence. Preserve the user's edits.
3. Read only the relevant task row, detailed brief and linked contract sections. Apply [completion criteria](DEFINITION_OF_DONE.md). For coding tasks also use [standards](CODING_STANDARDS.md) and [layout](PROJECT_STRUCTURE.md).
4. Complete the selected task, verify it and leave a concise update. If blocked, document the exact dependency and work that remains. Never invent passing results.

## Pending choices

Keycloak is the working provider. Configure an environment-specific realm and run the deployment checks in the remediation guide. Public checkout and live payments are disabled. Deployment, real patient use and MedNearby changes are outside this assignment. Detailed public hold cases exist solely to protect future compatibility.

## Copyable agent prompt

> Open docs/HANDOFF.md and follow its reading order. Work on the next eligible task in docs/TASKS.md only. Follow the referenced contracts and docs/DEFINITION_OF_DONE.md. Report actual evidence, unresolved issues and the next task. Update the task status, evidence log and handoff before stopping.

> Include this paragraph verbatim in every implementation prompt. Preserve every specified control in every environment. Never simulate assurance with profile attributes, constant claims, fake sessions, fallbacks or disabled checks. Never weaken tests or redefine acceptance to fit a result. Test the real boundary with both success and denial evidence. A visible screen alone proves no access control. Label mocks, virtual devices, skipped tests and unverified claims. Preserve other processes, data and secrets. Bind development services to loopback. If blocked, record the precise unmet case and evidence, keep it blocked and continue independent work. Require independent review before advancing.

## End-of-session update

Replace the current state and next task above with verified facts. Include any unfinished file, failing test, dependency or decision another agent needs. Keep historical evidence in IMPLEMENTATION.md. Keep this handoff short.
