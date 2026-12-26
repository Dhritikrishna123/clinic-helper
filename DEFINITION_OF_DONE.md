# Completion checklist

Apply to each task. A checked item requires evidence. If a check is irrelevant explain why. Missing tools, failing tests or unresolved conflicts are not passing evidence.

## All tasks

- [ ] Identify task ID, prerequisites, applicable requirements, acceptance cases and files changed.
- [ ] Review the diff against the requested scope. Preserve unrelated work and record changed decisions in [DECISIONS](docs/DECISIONS.md).
- [ ] Confirm no secrets, real patient data, production actions or accidental MedNearby edits.
- [ ] Record checks and results in [IMPLEMENTATION](IMPLEMENTATION.md). Update [TASKS](TASKS.md) and [HANDOFF](HANDOFF.md) together.

## Documentation-only tasks

- [ ] State observable behavior, permissions, invalid inputs, failure paths and exclusions.
- [ ] Link acceptance cases to requirements. Check local links, IDs, referenced files and contradictions.
- [ ] Label proposals and pending tests accurately. Do not report a runtime gate passed from a documentation check.

## Code tasks

- [ ] Add or identify failing behavior tests first. Record expected failure and passing result after implementation. Explain any intentionally failing test-only task and its named follow-up. Never mark that feature complete while tests are red.
- [ ] Run relevant formatting, lint, type, build, unit and integration checks with actual commands. Record working directory, versions and sanitized output summary.
- [ ] For API changes verify response schemas, access denial, replay and generated client compatibility. For schema changes verify migrations, scoped permissions, constraints and recovery.
- [ ] For contested writes verify real PostgreSQL races with independent connections, rollback, timeout and duplicate effects. For UI verify keyboard, supported widths, loading, empty, forbidden, conflict and recovery states.
- [ ] Verify sensitive fields are absent from logs and errors. Check unauthorized roles and cross-branch access. Document rollback and residual risks.

## Milestone gate

Reconcile every task with the [delivery plan](IMPLEMENTATION.md) and [test gates](docs/TEST_STRATEGY.md). Record skipped cases with scope and reason. A milestone stays pending if required evidence is missing. A passed milestone does not authorize production rollout.

## Evidence template

```text
Task / status / revision
Requirements and test IDs
Files changed
Checks run, working directory and observed results
Checks skipped and reason
Risks, rollback and open decisions
Next eligible task
```