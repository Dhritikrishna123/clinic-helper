# Working agreement

Read README.md, docs/DECISIONS.md, docs/IMPLEMENTATION.md and the relevant linked specifications before editing. This repository owns the clinic product. Do not modify MedNearby as a side effect.

## Spec first

1. Select one milestone and requirement ID. If behavior is missing, add it to the PRD or a numbered spec first. Describe observable outcomes, permissions, failure paths and exclusions.
2. Add a matching acceptance case before implementation. Name automated tests after case IDs. Record API, migration, UI, accessibility and integration impacts where applicable.
3. Implement the smallest complete change. Enforce access and invariants on the server. Use synthetic fixtures only.
4. Run relevant checks and record commands, results and any gaps in docs/IMPLEMENTATION.md. A written scenario is not a passing test.
5. For changed decisions append a dated or revision-numbered superseding entry with rationale and affected IDs. Update all linked specs in the same change. Never quietly reinterpret an existing ID or mark a proposal user-approved.

Explicit current user instructions take priority. Resolve conflicts in the decision record before coding dependent work. Keep examples free of credentials and patient details. Do not enable external messages, real payments or production patient data during development.

Revision 0.2 requires the engineering contracts linked from docs/README.md. Include affected invariant and test IDs in changes. Review lock order, tenant isolation, replay, audit and recovery before adding any write path, including background jobs. Keep public checkout, external payment processing and patient sharing disabled until their separate release gates pass.

## Agent continuity · 0.3

Use [HANDOFF](docs/HANDOFF.md) at session start. Select one eligible [task](docs/TASKS.md) within the current milestone. Follow the [completion checklist](docs/DEFINITION_OF_DONE.md) and keep status and evidence synchronized. The handoff summarizes current progress. Detailed contracts and verified repository state take precedence over stale summaries.
## Mandatory implementation and delegation brief

Include this paragraph verbatim in every implementation prompt. Preserve every specified control in every environment. Never simulate assurance with profile attributes, constant claims, fake sessions, fallbacks or disabled checks. Never weaken tests or redefine acceptance to fit a result. Test the real boundary with both success and denial evidence. A visible screen alone proves no access control. Label mocks, virtual devices, skipped tests and unverified claims. Preserve other processes, data and secrets. Bind development services to loopback. If blocked, record the precise unmet case and evidence, keep it blocked and continue independent work. Require independent review before advancing.
