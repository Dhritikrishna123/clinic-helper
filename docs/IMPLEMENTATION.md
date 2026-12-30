# Implementation evidence

## DEP-01

CI run 52767757476 flagged Starlette 0.46.2 and pytest 8.4.2. FastAPI 0.115.14 constrained Starlette below the patched line. The lock now selects FastAPI 0.170.6, Starlette 1.11.2 and pytest 9.2.0. The audit command and advisory policy are unchanged.

- A fresh virtual environment passed `pip check`, Ruff and mypy. The CI lockfile audit reported no known vulnerabilities.
- Regenerated OpenAPI and TypeScript definitions expose optional framework validation metadata. The patient validation regression asserts the exact 422 envelope, request ID and no-store header with no submitted values. Frontend type checking passed.
- The workflow test flagged a short fee marker in a queue response. A synthetic UUID reproduces the false positive. Short markers now skip UUID values while full protected identifiers are still checked against the original response. Regression cases cover fee keys, amounts, phone suffixes and forbidden IDs.
- All 80 backend tests passed on disposable PostgreSQL 16.6 with BOOKING_DEADLOCK=1 and deadlock_timeout=75ms. The refreshed demo returned ready.
- Follow up on the Starlette TestClient warning about its httpx adapter when updating test tooling.

The latest entries describe the current implementation. Historical entries preserve the state and limitations at the time of each review. Use the [task queue](TASKS.md) for open work.

## DOC-01 · Repository documentation

Consolidated the guides under [docs](README.md), corrected setup and API instructions, and added contributor and private reporting guidance. The new unit test checks repository-relative Markdown link targets using the tracked file list. It does not test external sites or heading fragments. Local verification from backend ran `ruff check app tests migrations scripts` and `python -m pytest tests/unit` with 12 passing tests and a dependency deprecation warning. No application behavior or release gate changed.

## Pre-M5 · Reception fixes and blind retest

[023 R1–R6](../specs/023-reception-followup.md). Implemented trusted-input renewal with origin, CSRF, scope and server expiry checks, audited branch visit history, direct arrival review, queue return, receipt printing, scope totals and appointment changes. No migration, new grant or change to the monetary ledger. Cash is gross collected for displayed visits, not a cash drawer reconciliation. Short IDs are presentation only. Count tiles summarize, they are not filters.

Local evidence on disposable PostgreSQL 16 using the scripts/test-booking.ps1 fixture with extra pytest paths. 36 passed across tests/security/test_identity_isolation_m0_04.py, test_reservations.py, test_change_guards.py and test_session_changes.py including 40P01 recovery. After adding denial cases and receipt fields, 14 passed across test_finance.py and test_identity_isolation_m0_04.py. These suites overlap. Ruff check and targeted ESLint passed. Frontend npm run build and LOCAL_CHROME=1 npm run test:e2e -- booking.spec.ts workspace.spec.ts queue.spec.ts desk.spec.ts changes.spec.ts pagination.spec.ts onboarding.spec.ts finance.spec.ts --workers=3 passed 81 mocked tests. Print function intercepted for document isolation. Physical printing unverified.

A fresh agy Helium Medium UI-only trial with live Keycloak sign-in by runner, real HTTP and 2,000 synthetic patients completed all scenarios in 36 screens. Verified one checked-in visit, one cash collection, one new patient, a linked reschedule and cancellation, released places, and no refund event. Separate live keyboard test changed payment date after 953 seconds, HTTP 200. Two minutes without interaction logged out and left no unrevoked sessions. Normal demo restored. R6 receipt previews, spacing, full ID disclosures and future controls were polished after that trial and checked by automation, not by a third blind run. Human trials and independent security review remain before pilot.

## Pre-M5 · First-time staff usability

[022](../specs/022-staff-usability.md) covers wording and navigation for booking, arrival, consultation, changing visits, recording payment and handling refunds. Added a shared registration form inside an empty booking search. The existing branch, validation, registration recovery and separate final booking confirmation remain authoritative. Clarified the difference between approving, handling and recording a refund. No role, API, migration or money changes.

After the blind agy booking trial, U4–U5 simplify the receptionist schedule and patient registration. Staff can explicitly reuse a searched phone number. Chrome verified the first Book action at 390×844 and the full registration save button at 390×844 and 1280×800. The production build and 77 mocked browser tests passed. Mobile keyboard occlusion and human task time remain unverified.

Initial Chrome run passed 74 mocked browser cases including first-time patient registration on a 390px viewport. Reviewed the mobile form. Independent review flagged the need to preserve the form during a lost response and explicitly state that requesting or approving a refund sends no funds. Added recovery regression with original-key verification. After review, 41 focused browser tests passed, including recovery. All 7 finance tests passed again after clarifying the owner report and adding a worked example for payments received before a visit. These checks used synthetic browser fixtures. A real first-time staff trial is still required. No pilot sign-off.


## M4-01 and M4-02 · P06 manual finance

Reviewed 020, I04, F04, C02, C06, A14, A17 and T17. Wrote [021](../specs/021-finance-api.md) before coding. D33 records the separate financial version and review defaults. Changes include migration 0015, finance policy, ledger, routes, reports, visit creation and release guards, authorization, generated API, workspace Payments, queue prompts and synthetic fixtures. No external transactions, invoice or settlement. Pre-consultation is a reminder. Compensation defaults off. Evidence and independent approval apply branch-wide. Uncertain cases require owner reconciliation. Keep records and roll forward once posting or booking terms exist.

- Agy Neon and Hydrogen drafted UI and browser tests. Carbon wrote API races and timed out while finishing its response. Reviewed the resulting files and ran them directly. Helium reviewed recovery, scope and projections. Fixed stale report errors, early recovery unlock, mismatched references and step-up handling. Included open reviews in current day reporting and constrained completed history lookup. Fixed percentage selection, collision of generated DTO names and ambiguous browser fixtures.
- Full pytest passed 75 cases with one dependency deprecation warning. PostgreSQL loopback covers simultaneous collections versus cancellation, rescheduling and no-show, duplicate claim, approval and reversal, commit acknowledgement loss, roles, immutable splits, zero fee and rounding. The date boundary fixture backdates synthetic rows as migrator to exercise recognition and reversal across days. Initial downgrade left a reporting index. Fixed cleanup and verified upgrade, downgrade and upgrade on empty clinic_test.
- Chrome fixture run passed 72 tests. Seven focused finance cases passed after adding a second owner freeze regression. Typecheck, ESLint, scope tests, production build, Ruff, mypy and contract checks passed. Reviewed synthetic mobile and desktop screens. The disposable Keycloak -Booking flow passed with reception cash entry, refund request, separate owner approval, exclusive claim, return verification and ledger report. Virtual passkeys and simulated handover only. Restored demo on 0015_finance, zero money entries and policy revisions. Production load, physical devices and human validation remain open.


## M3-03 · Staff workflows and access

Reviewed P05 after M3-02, A10–13, A16, 017, 018, design and S03. Added [019](../specs/019-workflows.md) before implementation. D31 records active branch restrictions for schedule and owner team reads. Existing queue and booking guards remain in force. Added delayMinutes to DeskSession and regenerated contracts. No migration, new grant or new mutation. Deploy API before UI. Keep active branch checks on rollback.

- Agy Neon drafted queue summaries and focus behavior, Hydrogen keyboard fixtures, Carbon real HTTP staff tests. Integrated and reviewed all drafts. Helium independently surfaced stale focus and delay risks and the team scope gap. Reset delay on session version change, cancel obsolete focus requests and provide schedule fallback. Tightened mobile layout and dark button contrast. Initial keyboard tests pressed Escape during submission. They now verify committed visit state first. A generated test cleanup initially violated the login session foreign key. Corrected cleanup order and removed the isolated failed fixture.
- Backend pytest on PostgreSQL passed 65 existing cases plus three separately collected staff workflow cases. The latter cover linked doctor and reception handoff, wrong or revoked link, swapped assignment, role downgrade, branch scope, protected patient data, origin, CSRF, entitlement, audit and platform separation. Starlette reports an AnyIO deprecation warning. Ruff, mypy, OpenAPI snapshot, frontend typecheck, ESLint, two scope tests and production build passed.
- Chrome Playwright with fixture APIs passed 66 cases across booking, desk, queue, changes, onboarding, workspace and pagination. A16 covers keyboard booking and lost-reply recovery. W03 exercises keyboard operation, focus after Escape, versioned background delay refresh, denial during polling and long names at 390/768/1440 in light and dark. Six focused fixtures passed again after adding explicit focus assertions on review dismissal and doctor completion control. These are emulated viewports. No physical device, assistive technology or human usability certification.
- scripts/dev-test-live.ps1 -Booking passed on disposable Keycloak, FastAPI and PostgreSQL. Separate OTP reception and virtual passkey doctor contexts completed the same visit. Reception observed completion, changed delay, moved another visit and cancelled the replacement. Automated Book to confirmation measured 6525 ms for slot and 5082 ms for token. No real patient or external messaging. Local demo stack restored. Uncommitted.


## M3-02 · Cancellation, rescheduling and session disruption

After M3-01, reviewed P05, A12–A13, 017, concurrency and recovery. Wrote [018](../specs/018-session-changes.md) first. D30 records role and interruption choices. Updated scheduling, operations, database guards, API snapshot, migration 0014_changes, workspace, queue, booking recovery, change dialog and regression suites. Never downgrade past linked history without a compatible recovery plan. Keep a database backup and roll forward on incompatible history.

Agy Neon drafted the dialog, Hydrogen drafted browser tests and Carbon drafted HTTP races. Integrated and reviewed the drafts. Fixed ambiguous selectors, stale date selection and receipt validation. Helium identified the expired recovery dialog and inactive engagement restrictions. Corrected both and added regression tests.

- Full backend suite passed 65 tests with one Starlette AnyIO deprecation warning. Restored local API reported ready and /en returned 200.
- Disposable PostgreSQL via scripts/test-booking.ps1 passed 27 tests. Each 100-request race had one winner. Initial token responses included 50 full and 49 busy, slot responses included 36 taken and 63 busy. Concurrent moves and new bookings contested the same slot and last token. Tested opposite moves, cancellation versus cancellation, arrival and move, leave, pause versus booking, branch denial, rollback and lost responses.
- Injected a real PostgreSQL deadlock after claim release on two distinct visits. SQLSTATE 40P01 triggered one rollback and retry across three attempts, yielding two HTTP 200 responses. Verified a single successor, cancelled original claims and no duplicate history or outbox. Same-source contention is tested separately.
- Chrome passed 61 browser fixtures, then all 13 focused cases including added expired receipt recovery. Reviewed phone and desktop views. TypeScript, lint, two scope checks, production build, Ruff and mypy passed. Synthetic Keycloak live smoke passed once before final recovery refinements, including check-in, move to a free slot and cancellation. Restored development stack. No production load or human usability certification. No notifications, payments or 016 corrections.


## M3-01 · Session queue, Q05–Q09, A10, A11 and T15

Local implementation with [017](../specs/017-queue.md) and D29. Applied 0013_queue locally and exercised downgrade and upgrade on disposable PostgreSQL. Rollback refuses incompatible history. Owner and reception manage arrivals and absence. Linked doctors can call, complete and delay their sessions. Staff explicitly review the candidate and acknowledge doctor instruction in the UI. This acknowledgement is not a second authenticated signature. Mistaken-call correction remains disabled. No public access, automatic care completion or external messaging.

- Helium independently identified and rechecked the M2 stale-scope 404 fix. Neon drafted the queue panel, Hydrogen drafted its browser fixtures. Integrated and corrected the drafts, including uncertain retry handling, visible errors on failed refresh, keyboard review dismissal and the expected head when an earlier patient arrives. Helium reviewed the queue code and reported no confirmed blocker. Added explicit scope predicates and aligned pause handling after that review.
- Backend virtual environment on clinic_test. Alembic 0013 → 0012 → 0013 passed on synthetic test data. Ruff checks and mypy app passed. Full python -m pytest passed 56 tests with one dependency deprecation warning. Isolated test doctors after a real overlap guard rejected shared fixture times. A later transient busy response during fixture creation led to one bounded same-key setup retry. The two competing HTTP calls each run once. Exactly one call wins and the other returns CONSULTATION_ACTIVE. Coverage includes 3/2/1 arrivals, stale head, expired cutoff, retained claims, CSRF, assignment denial and replay with one history entry and event.
- Frontend typecheck, lint, two scope tests and production build passed. Chrome with HTTP fixtures passed all 49 cases including 11 queue cases. Reviewed desktop and mobile panels. This does not establish physical-device accessibility or production performance.
- Isolated live Keycloak, FastAPI, PostgreSQL and Chrome via scripts/dev-test-live.ps1 -Booking passed. B05 slot 6645 ms and token 7954 ms. Recovered after dropped create and check-in responses, verified cancellation during recovery, called next, completed and updated delay. Normal local API, frontend and database revision verified after restoration.
- M3-02 subsequently added moves, checked-in cancellations, pause and closure workflows. No approval for the separate 016 correction flow has been assumed.


## M2-03 review follow-up · B06–B08

- Hydrogen contributed the Previous matches control and pagination test. Neon contributed recovery and pending lock tests. Main implementation reviewed both patches and changed focus timing after a failing first run. The API and client now use the status snapshot in D28. No migration or change to reservation lock order, original receipts or booking admission.
- Backend virtual environment, disposable clinic_test, `python -m pytest -q --tb=short` passed 54 tests with one dependency deprecation warning. Includes replay after cancellation, two granted branches and role downgrade. Ruff passed for scheduling and the reservation test. Exported OpenAPI with scripts/export_openapi.py.
- Frontend production build, `npm run typecheck`, `npm run lint` and `npm run test:scope` passed. Local Chrome `npm run test:e2e -- booking.spec.ts pagination.spec.ts` passed 19 HTTP fixture cases after the focus fix.
- `./scripts/dev-test-live.ps1 -Booking` passed. Local Chrome, OTP, FastAPI and temporary PostgreSQL. B05 took 6685 ms for a shared-phone slot and 5446 ms for a reference token. Two further dropped responses recovered the exact original IDs. The fourth booking was cancelled with an authenticated transition before delivery. Recovery showed Booking cancelled without a token. Four total appointments for four commands. The cancellation used a separate request in the same receptionist session. No claim of human or production timing.


## M2-03 returning patient booking

[015](../specs/015-desk-booking.md) · D27 · P04 · B01–B05 · A16 · T07. Local evidence only. Independent review pending.

- The owner and reception schedule opens a keyboard-operable booking panel. Branch-scoped search requires an explicit choice even for a unique patient. Review the time or next token, source and fee. Availability includes feePaise for these two roles only. Regenerated the API contract. Schema 0012, booking lock order, audit, CSRF, tenant checks, idempotency and server admission rules are unchanged.
- No optimistic reservation. A changed fee or lost slot requires fresh confirmation. On an uncertain outcome, authorized lookup and unchanged same-key replay recover the original result. Missing receipt requires a deliberate retry. Lock or reload discards the in-memory intent. A tab-local boolean signals unresolved work. Supervisor reconciliation is a manual procedure, the acknowledgement does not verify a supervisor identity. No public holds, new queue functions or outbound messages.
- PostgreSQL backend suite passed 53 tests including reservation concurrency, transport faults and role-scoped quotes. Ruff passed on the affected files. TypeScript, ESLint, production build and two scope tests passed. Chrome with HTTP fixtures passed 27 tests covering booking and workspace regressions. The expanded booking-only run passed 11 including reload and full capacity. Reviewed light 390 and 1440 and dark 768 pixel screenshots. No physical phone or screen reader study.
- Two paced local Chrome runs with real Keycloak OTP, FastAPI and disposable PostgreSQL. Shared-phone slot took 7246 and 6731 ms. Reference token took 5440 and 5526 ms. Timed from pressing Book on a loaded schedule to visible confirmed status. These are automation samples with [specified input and review delays](LOCAL_DEVELOPMENT.md), excluding login and day navigation. Human receptionist performance remains unmeasured.
- In the second run an additional Phone booking dropped the live HTTP 201 after commit. Lookup returned success, replay displayed the same ID and the isolated database contained exactly three appointments for three bookings. The first run exposed a local shutdown race when a tracked process exited during identity checks. Cleanup now tolerates an already exited child while retaining identity checks.

## M2-02 local reservation service

See [review and measured results](M2_BOOKING_REVIEW.md), [acceptance cases](../specs/014-desk-reservations.md) and [API](API.md). P04, A06-A09 and A15, T01, T03-T07, T22. Independent external sign-off remains open. No changes to MedNearby.

- Backend Python 3.12.10, PostgreSQL 16.6. Rehearsed Alembic upgrade head, downgrade 0011_platform, upgrade head on clinic_test. Applied 0012_reservations on clinic_dev with the existing startup script. Destructive downgrade is blocked once visits exist. Preserve history during any future migration.
- From backend ran ruff check app tests scripts migrations, mypy app, python scripts/export_openapi.py and python -m pytest -q -s --tb=short. 52 passed including 14 real HTTP booking cases. One Starlette dependency warning. From repo root ran scripts/test-booking.ps1 against a separate disposable primary requiring an actual 40P01. All 14 passed there too. Synthetic login sessions, real FastAPI authorization and transactions, explicit fault injection in tests only.
- Frontend typecheck, lint, two scope tests and production build passed. Ran LOCAL_CHROME=1 npm run test:e2e -- workspace.spec.ts desk.spec.ts onboarding.spec.ts. An existing mocked platform navigation test initially made a live overview request and lost its synthetic session. Added the missing overview fixture and reran all 18 successfully, including remaining capacity at three widths. These UI checks use mocked HTTP.
- Live demo health and both entry pages returned 200. The running API exposes confirmation and cancellation. The desk reads updated inventory. M2-03 owns the form and conflict prompts. SD04 bulk synthetic visit history is not part of this change. Public holds and later visit states remain disabled.


## M1.6 and M1.7 local delivery before M2-02

Specs [012](../specs/012-platform.md) and [013](../specs/013-demo-scale.md) written before implementation. PA01-06 and SD01-03. No booking writes, impersonation, subscriptions, outbound contact or payments. Additional synthetic accounts have no Keycloak login. Administrative grants remain database managed. Independent review pending.

- PostgreSQL clinic_test ran alembic upgrade head, downgrade 0010_outbox and upgrade head. 0011_platform restricts grant changes to administrative access. Downgrade drops grants and indexes. Preserve and restore authorized grants separately. clinic_dev upgraded without dropping data.
- From backend, ruff check app tests migrations scripts, mypy app, python scripts/export_openapi.py and python -m pytest -q --tb=short. 38 passed with one Starlette dependency deprecation warning. The restricted PostgreSQL test exercises operator and clinic denial, stale MFA, replay, key mismatch, capability removal before replay, entitlement changes, blocked branch creation, doctor listing, audit projection, protected operator targets and revocation. Authentication fixture sessions in backend tests. No new end-to-end hardware passkey test.
- From frontend, npm run typecheck, npm run lint, npm run test:scope (2), npm run build and LOCAL_CHROME=1 npm run test:e2e -- workspace.spec.ts desk.spec.ts onboarding.spec.ts (18 passed with mocked HTTP). PA06 covers 390 and 1440 widths, search, cancel, pause and security. Mobile controls arranged in two rows. Verified HTTP 200 for both local portals and readiness. Unauthenticated overview returned 401.
- From backend, python scripts/seed_demo.py --confirm-dev repeated on local clinic_dev. Both runs counted 10 organizations, 20 branches with owner, doctor and receptionist, 50 verified doctors, 30 distinct fixture receptionists, 2000 fixture patients and 138 dated sessions. This includes previously seeded days. The larger data set is additive. No reset executed. SD04 needs actual appointment lifecycle support.


## M2-01 P07 local implementation, awaiting independent review

[Spec and reservation review](../specs/011-desk-recovery.md). The first recovery path uses patient registration. The command stores an opaque append-only outbox row, minimal receipt and audit in its business transaction. Events stay local. The new lookup is restricted to the original actor and selected authorized branch. New request fingerprints bind canonical content to the random command key with HMAC. Legacy rows retain their existing comparison until expiry. Database time governs expiry. Unknown connection outcomes discard the connection and surface an explicit unavailable response. The UI uses the existing form and alerts, with no persistent patient data or raw key.

- From backend, Alembic on isolated clinic_test upgraded through 0010_outbox, downgraded to 0009_workspace and upgraded again. Downgrade refuses nonempty outboxes. Archive and reconcile before rollback. Local dev startup applied 0010 to clinic_dev. No production changes.
- Backend Python 3.12.10, ruff check app tests migrations, mypy app, python scripts/export_openapi.py and python -m pytest -q --tb=short. 32 passed including OpenAPI, with a Starlette dependency deprecation warning. T05a injected errors after patient, audit, receipt and event insertion. T06a covered live in-flight contention, replay, changed input, expiry, missing CSRF and doctor denial. T07a closed actual PostgreSQL driver connections immediately before and after commit, with primary lookup and same-key recovery. No mid-packet network proxy test.
- T03a ran two application sessions through an inverted advisory lock cycle on isolated keys and asserted distinct transaction IDs on retry and released locks. This does not establish a specific server deadlock SQLSTATE. The existing injected SQLSTATE checks are separate.
- Frontend typecheck, ESLint, npm run test:scope (2 passed), npm run build (Next 16.5.3), LOCAL_CHROME=1 npm run test:e2e -- workspace.spec.ts desk.spec.ts onboarding.spec.ts (16 passed with mocked HTTP, including confirmed and unresolved registration). No new live Keycloak run.
- Separate review remains open for M1 and this change. Appointment T01, T03-T07, T22 and A06-A09/A15 still need actual slot, claim, serial, fee, cancellation and visit integration. No appointment writes, public holds or delivery worker enabled. Pool and whole-attempt deadlines remain unproven.


## M1.5 · Workspace access and onboarding

See [acceptance criteria](../specs/010-workspaces.md) and [local setup](LOCAL_DEVELOPMENT.md). Migration 0009 was rehearsed in both directions on clinic_test. Regenerated the API contract and frontend types.

- W01 and W04. Clinic staff and platform operators have separate entry routes. The local Keycloak theme shares the app's illustration and typography. Confirmed both provider return links.
- W02 and W03. Clinic registration, operator review, profile requests, invitations, branch creation and leaving a branch use protected API operations. Test coverage includes application isolation and duplicate branch handling.
- W05 and W06. A single branch opens directly. The selector prioritizes recent access. Branch role determines navigation. Application forms remain in Account for existing members.
- W07 and W08. Account exposes session management and provider actions. A failed logout leaves a boolean marker in browser storage. A reload retries revocation before displaying private content. This requires browser storage and cannot invalidate a remote session while offline.

Local verification passed 31 backend tests, Ruff, mypy, 2 scope tests, 14 mocked browser checks and 6 live checks using ephemeral credentials. The final chooser simplification and failed logout retry were verified in the mocked suite after the live run. Provider links were checked separately. The backend emitted a Starlette dependency deprecation warning.

Before deployment, independently review authorization, test physical passkeys and exercise assisted recovery. This milestone does not implement outbound invitation delivery, device removal, verified contact changes, automated recovery or M2 bookings.


## M1-LOGIN · L01–L04

D22 and specs/009-login.md supersede the previous local password plus WebAuthn requirement. The two local realms use conditional Keycloak flows and signed AMR. Local scope selection never grants assurance. OTP login is unavailable to platform and owner users. The API still rejects incomplete, mixed unknown and legacy claims.

- scripts/dev-test-live.ps1 passed five live Chrome scenarios against in-memory Keycloak 26.8.4, FastAPI and local PostgreSQL. Exercised owner and doctor passwordless sign-in, operator and doctor password plus key, receptionist password plus a new time-based OTP, and privileged OTP denial. Enrollment alone returned 401. Retained expiry, membership revocation, cross-tenant 404, fee omission and logout coverage. Tests use Chromium virtual WebAuthn and synthetic OTP enrollment. No JavaScript dialog handler.
- The Keycloak theme uses the app illustration, fonts and local generated provider resources. The inline device label replaces the blocking JavaScript prompt. Reviewed light theme previews at 390 and 1200 px with no horizontal overflow.
- Backend pytest passed 30 with one Starlette/AnyIO warning. Ruff, mypy, frontend typecheck, lint, two scope tests, ten frontend HTTP fixture scenarios and production build passed. Regenerated OpenAPI and TypeScript.
- Demo rollout uses fresh identity storage and keeps older volumes. Re-enroll previously registered devices. Physical Windows Hello, production realm rollout and self-service recovery or device removal were not verified or added. No booking changes.


## M1-LOCAL-R · LD10–LD13 current evidence

Supersedes prior M1-LOCAL evidence and its static claim exception. See docs/LOCAL_DEVELOPMENT.md and D21.

- Both local realms use mandatory password and user-verified WebAuthn. Signed ID tokens must include both execution methods. Verify with backend pytest (30 passed, one Starlette/AnyIO warning), Ruff and mypy (35 files). Negative cases include a signed legacy elevated ACR with no method evidence.
- scripts/dev-test-live.ps1 passed all four roles using Chrome virtual WebAuthn devices against real ephemeral Keycloak, FastAPI and PostgreSQL clinic_dev. Password and enrollment alone left context unauthorized. Expired operator and revoked receptionist membership sessions returned 401. Foreign clinic lookup returned 404. Doctor list omitted fee. Logout checks await the real POST before checking context. Initial checks ran ahead of the logout request and were corrected.
- Repeated starts, managed stop and restart, and a separate listener on 3000 verified. Startup refused the conflict and the listener remained bound. Both servers listen on 127.0.0.1. Demo counts remained 2 organizations, 4 branches, 10 verified doctors and 56 patients. Persistent provider restored. Old Keycloak store retained. First startup and store transitions revoke prior local sessions.
- Frontend lint, typecheck, production build, two scope tests and 10 browser tests with HTTP fixtures passed. Hardware authentication, production provider configuration and deployment remain outside the automated evidence. No M2 work.
- AGENTS.md and HANDOFF.md include a mandatory delegation brief. Attach it to future implementation prompts and require actual negative evidence.


## M1-R and M1-UI · local evidence

[MR01–MR12](../specs/007-m1-remediation.md) and D20 govern this implementation. Test data was synthetic.

- MR01–02. Account-bound invitations and active authority checks. PostgreSQL races with two sessions on one invitation and mutual owner revocation each yielded one winner. Last-owner protection includes suspension. Reissue older invitations without an account binding.
- MR03, MR07–09. Practitioner locking, branch leave, doctor scope, availability and recurring generation. Existing unscoped leave continues to protect all branches. Migration 0008 adds occurrence uniqueness. Before downgrading a populated system, preserve branch leave mappings and request windows. Downgrade drops them and cannot restore scrubbed patient details. Conflicting receipt keys can prevent downgrade.
- MR04–06, MR10. Scope-specific receipts and patient ID replay, database-backed search windows and signed cursors. Injected database failures cover bounded retry and busy responses. Actual contention tests are separate.
- MR11–12. Rehearsed 0008 to 0007 and back on clinic_test. Ruff clean after import sorting, mypy passed 35 files, pytest passed 29 including contract drift with one Starlette/AnyIO deprecation warning. Regenerated OpenAPI and TypeScript.
- Staff UI. ESLint, TypeScript, 2 scope tests, production build and 10 Chrome tests passed. Browser tests used simulated HTTP responses at 390, 768 and 1440 px. They do not establish full integration with Keycloak or a running clinic API.

Before release verify deployment controls in [M0 evidence](M0_REMEDIATION.md), integrated authentication and staff workflows, production migration on a representative backup and independent review. M2–M5 remain pending. Availability must account for live claims when M2 introduces reservations.

## Historical baseline

| Stage | Deliverable | Exit evidence |
|---|---|---|
| M0 | Standalone repository foundations, UI parity inventory, identity provider choice, local PostgreSQL, initial migrations, OpenAPI conventions and CI | Fresh install, migration rehearsal, typed client check, visual comparison of reference controls and negative authentication tests |
| M1 | P01–P03 · Provisioning, branch isolation, practitioner verification, schedules and patient lookup | Complete missing API contracts first. A01–A05 plus branch isolation against real PostgreSQL |
| M2 | P04, P07 · Atomic desk booking and retries | A06–A09, A15 with real concurrent transactions and network retries |
| M3 | P05 · Doctor list and desk queue | A10–A13, A16 and design review across viewports |
| M4 | P06 · Collection ledger, reversal and reporting | A14, access matrix regression, local-day reconciliation and owner review |
| M5 | Pilot readiness | All A01–A16, restore drill, privacy review, usability timing and documented rollout and rollback |
| Later | Branded public booking, extended OPD and optional MedNearby integration | Separate numbered specs, acceptance cases and decision revisions before implementation |

## First development task

Write the M0 identity and provisioning contract including invitation expiry, revocation, session handling and a synthetic tenant fixture. Define failing access tests before implementing endpoints. Keep the first slice limited to an authenticated branch context and a matching shell.

## Evidence log

For each change record date or revision, IDs, commands, result, evidence location and unresolved risks. Leave milestones pending until exit evidence exists. Documentation validation is separate from runtime verification.

### Revision 0.2

Engineering specs and T01–T28 written. All A and T scenarios remain unexecuted. Before M0 implementation complete identity provider selection, callback and provisioning schemas and negative test fixtures. Production requires an approved privacy schedule, operational owners, measured restoration and authorization evidence. Public holds, delegated access and external settlement remain disabled.

M3 prerequisite: specify and verify practitioner confirmation for mistaken calls before enabling the correction route. Include the T15 interruption assertions.

Documentation review used PowerShell Get-ChildItem and regex checks across 19 Markdown files for relative links and unique A, T, P and D definitions. All 42 local links and 67 definitions passed. This is static evidence only.


### Revision 0.3 · Agent handoff

Added six workflow documents. [M0-01](TASKS.md) remains the first unstarted task. Proposed project paths and coding defaults are planning guidance. The engineering contracts remain at 0.2. Static review covers relative links, ordered task dependencies and handoff consistency. No runtime, access or concurrency checks executed.

### M0-01 · Identity and provisioning specification

```text
Task / status / revision: M0-01 / DONE / doc baseline 0.3 (documentation only)
Requirements and test IDs: P01, P07, P08; S01–S04, C02, F01–F02, I01, O01; IDN01–IDN22; cross-referenced A01–A02, T06, T09–T13, T21
Files changed: specs/002-identity.md (new), specs/002-acceptance.md (new), README.md, TASKS.md, IMPLEMENTATION.md, HANDOFF.md
Checks run, working directory and observed results: PowerShell static link & ID check in the repository root — checked 68 local links across 6 files (0 broken), found 22 unique contiguous IDN definitions (IDN01..IDN22, 0 duplicates).
Checks skipped and reason: Runtime, DB, OIDC, CI, and UI checks skipped — documentation-only task; no application code or provider exists yet.
Risks, rollback and open decisions: 8 provider-dependent questions recorded in specs/002-identity.md §7 for M0-02 (OIDC provider, acr/amr MFA claims, revocation feed, invite recipient binding & error uniformity, same-org branch switch rotation, recovery procedure, local mock OIDC harness, cookie/domain topology). No runtime rollback needed.
Next eligible task: M0-02
```

### M0-02 · OIDC provider and identity contract defaults

```text
Task / status / revision: M0-02 / DONE / doc baseline 0.3 (Working proposals D16–D19; documentation only)
Requirements and test IDs: P01, P07, P08; S01–S02; D16–D19; specs/002-identity.md §7; specs/002-acceptance.md (IDN01–IDN22, IDN04/09/10/13/17 clarified); T12–T13
Files changed: docs/DECISIONS.md, specs/002-identity.md, specs/002-acceptance.md, TASKS.md, IMPLEMENTATION.md, HANDOFF.md
Checks run, working directory and observed results: PowerShell static link & ID check in the repository root — checked 44 local links across 6 files (0 broken), found 19 unique contiguous decision IDs (D01..D19, 0 duplicates).
Checks skipped and reason: Runtime, DB, Keycloak container, and OIDC mock harness checks skipped — documentation-only task; no external provider registered.
Risks, rollback and open decisions: D16–D19 are Working (not user-confirmed). Keycloak can be swapped by changing OIDC_ISSUER, OIDC_CLIENT_ID, and acr mapping config since internal identity relies solely on (iss, sub). No runtime rollback needed.
Next eligible task: M0-03
```

### M0-03 · Backend scaffold and isolated local PostgreSQL

```text
Task / status / revision: M0-03 / DONE / commit c079376 + verification update
Requirements and test IDs: D02, S04, S06; health checks; test_health_* (unit), test_disposable_postgres_connection (integration)
Files changed: backend/pyproject.toml, backend/requirements.lock, backend/.env.example, backend/alembic.ini, backend/migrations/{env.py,script.py.mako}, backend/app/{__init__.py,main.py,core/*,infrastructure/*}, backend/tests/{unit/test_health.py,integration/test_db_connection.py}, infra/compose.yml, infra/postgres/init-roles.sql, TASKS.md, IMPLEMENTATION.md, HANDOFF.md
Checks run, working directory and observed results:
  - Python 3.12.10 venv + pip install -e ".[dev]" in backend/ -> exit 0; locked versions written to requirements.lock (fastapi 0.115.14, pydantic 2.14.4, sqlalchemy 2.0.59, alembic 1.14.1, psycopg 3.2.13, pytest 8.4.2, ruff 0.8.6, mypy 1.14.1).
  - .\.venv\Scripts\ruff.exe check app tests -> exit 0, "All checks passed!".
  - .\.venv\Scripts\mypy.exe app -> exit 0, "Success: no issues found in 8 source files".
  - docker compose -f infra/compose.yml up -d --wait postgres_test (Docker 29.10.2, Compose v5.8.1, postgres:16.6-alpine) -> healthy.
  - psql role check -> clinic_app, clinic_migrator, clinic_worker all have rolsuper=f, rolbypassrls=f.
  - TEST_DATABASE_URL=postgresql+psycopg://clinic_app:local_dev_only@127.0.0.1:5433/clinic_test .\.venv\Scripts\pytest.exe -> exit 0, "4 passed, 1 warning in 2.91s" (including live test_disposable_postgres_connection).
Checks skipped and reason: None for M0-03.
Risks, rollback and open decisions: Docker Desktop binary is located at %LOCALAPPDATA%\Programs\DockerDesktop\resources\bin (ensure it is in PATH for new shells). local_dev_only passwords in infra/ and .env.example are strictly for disposable local containers. Rollback: git revert.
Next eligible task: M0-04
```

### M0-04 · Access fixtures and intended-failing security tests

```text
Task / status / revision: M0-04 / DONE (test-only task; 6 intended failures awaiting M0-05/M0-06) / commit pending
Requirements and test IDs: P01, P07, S01–S04; A01, A02, T09–T12; IDN01, IDN02, IDN05, IDN07, IDN14–IDN17, IDN20
Files changed: backend/pyproject.toml, backend/tests/fixtures/{__init__.py,identity.py}, backend/tests/security/test_identity_isolation_m0_04.py, TASKS.md, IMPLEMENTATION.md, HANDOFF.md
Checks run, working directory and observed results (backend/):
  - .\.venv\Scripts\ruff.exe check app tests -> exit 0, "All checks passed!".
  - .\.venv\Scripts\mypy.exe app -> exit 0, "Success: no issues found in 8 source files".
  - TEST_DATABASE_URL=... .\.venv\Scripts\pytest.exe -m "not security" -> exit 0, "4 passed, 6 deselected".
  - TEST_DATABASE_URL=... .\.venv\Scripts\pytest.exe -m security -> exit 1, "6 failed, 4 deselected" (all intended):
      * test_a01_forged_branch_and_org_rejected_with_envelope: missing Cache-Control: no-store & error envelope (follow-up: M0-06)
      * test_a02_realm_isolation_and_no_role_union: 404 != 403 (follow-up: M0-06)
      * test_t09_cross_tenant_invite_denied_without_existence_leak: missing Cache-Control: no-store & error envelope (follow-up: M0-06)
      * test_t10_rls_enabled_and_forced_on_identity_and_tenancy_tables: missing tables [branch_grants, invitations, memberships] (follow-up: M0-05)
      * test_t11_invalid_session_rejected_with_auth_required_envelope: 404 != 401 (follow-up: M0-06)
      * test_t12_invalid_oidc_callback_rejected_with_envelope: 404 != 401 (follow-up: M0-06)
Checks skipped and reason: None.
Risks, rollback and open decisions: Do not mark M0-05/M0-06 complete while these tests are red. No feature code added. Rollback: git revert.
Next eligible task: M0-05
```

### M0-05 · Initial identity and tenancy migrations, role grants, and RLS

```text
Task / status / revision: M0-05 / DONE / commit pending
Requirements and test IDs: P01, P07, S04, I01; T10, IDN20; test_t10_rls_enabled_and_forced_on_identity_and_tenancy_tables (now PASSING), test_t10_pooled_reuse_fails_closed_without_scope (PASSING)
Files changed: infra/postgres/init-roles.sql, backend/migrations/versions/0001_identity_and_tenancy.py, backend/tests/integration/test_rls_isolation.py, TASKS.md, IMPLEMENTATION.md, HANDOFF.md
Checks run, working directory and observed results (backend/):
  - GRANT USAGE, CREATE ON SCHEMA public TO clinic_migrator on clinic-postgres-test -> GRANT.
  - alembic upgrade head -> downgrade base -> upgrade head as clinic_migrator -> all exit 0 cleanly.
  - .\.venv\Scripts\ruff.exe check app tests migrations -> exit 0, "All checks passed!".
  - .\.venv\Scripts\mypy.exe app -> exit 0, "Success: no issues found in 8 source files".
  - pytest -k "t10 or health or db_connection" (live clinic_app + clinic_migrator on 127.0.0.1:5433) -> exit 0, "6 passed, 5 deselected in 3.81s".
Checks skipped and reason: Remaining 5 M0-04 security tests (A01, A02, T09, T11, T12) remain intentionally red pending M0-06 route implementation.
Risks, rollback and open decisions: Downgrade drops all 7 identity/tenancy tables cleanly (no production data exists yet). Do not use DROP/downgrade once real data exists (I05).
Next eligible task: M0-06
```

### M0-06 · Authenticated branch context, OIDC verification, revocation, logout, and audit

```text
Task / status / revision: M0-06 / DONE / commit pending
Requirements and test IDs: P01, P07, S01–S05, O01, D16–D19; A01, A02, T09–T13, T21
Files changed: backend/pyproject.toml, backend/requirements.lock, backend/migrations/versions/0002_auth_and_audit.py, backend/app/core/errors.py, backend/app/infrastructure/oidc.py, backend/app/main.py, backend/app/modules/{__init__.py,operations/*,identity/*}, backend/tests/security/{test_identity_isolation_m0_04.py,test_auth_lifecycle_m0_06.py}, TASKS.md, IMPLEMENTATION.md, HANDOFF.md
Checks run, working directory and observed results (backend/):
  - pip install -e ".[dev]" (added PyJWT[crypto] 2.15.1, cryptography 51.0.1) & updated requirements.lock -> exit 0.
  - alembic upgrade head -> downgrade -1 -> upgrade head (0002_auth_and_audit) -> exit 0.
  - .\.venv\Scripts\ruff.exe check app tests migrations -> exit 0, "All checks passed!".
  - .\.venv\Scripts\mypy.exe app -> exit 0, "Success: no issues found in 17 source files".
  - TEST_DATABASE_URL=... .\.venv\Scripts\pytest.exe -> exit 0, "14 passed, 1 warning in 5.44s" (all M0-04 tests now GREEN, plus T12 RS256, T13 CSRF/origin/64KiB/polling-idle, T11 logout revocation, T21 canary-free fail-closed audit).
Checks skipped and reason: Live Keycloak container integration deferred to later milestone; deterministic local RS256 mock OIDC issuer used per D19.
Risks, rollback and open decisions: Invitation token minting endpoint returns 501 after authorization checks (full issuance implemented in M1-01). Rollback: git revert + alembic downgrade -1.
Next eligible task: M0-07
```

### M0-07 · OpenAPI snapshot and generated typed client

```text
Task / status / revision: M0-07 / DONE / commit pending
Requirements and test IDs: docs/API.md; test_m0_07_openapi_snapshot_and_ts_types_have_no_drift, test_m0_07_role_projections_and_error_contracts_safe
Files changed: backend/scripts/export_openapi.py, contracts/openapi.json, frontend/lib/api/generated/types.ts, backend/tests/unit/test_openapi_contract.py, TASKS.md, IMPLEMENTATION.md, HANDOFF.md
Checks run, working directory and observed results (backend/):
  - .\.venv\Scripts\python.exe scripts\export_openapi.py -> wrote contracts/openapi.json and frontend/lib/api/generated/types.ts.
  - .\.venv\Scripts\ruff.exe check app tests migrations scripts -> exit 0, "All checks passed!".
  - .\.venv\Scripts\mypy.exe app -> exit 0, "Success: no issues found in 17 source files".
  - TEST_DATABASE_URL=... .\.venv\Scripts\pytest.exe -> exit 0, "16 passed, 1 warning in 2.73s".
Checks skipped and reason: TypeScript compiler check runs once frontend/ package.json is scaffolded in M0-08.
Risks, rollback and open decisions: Custom zero-dependency generator keeps M0 reproducible without npm registry pulls; can swap to openapi-typescript in later milestones if desired. Rollback: git revert.
Next eligible task: M0-08
```

### M0-08 · MedNearby inventory, localized shell, and scope clearing

```text
Task / status / revision: M0-08 / DONE (visual screenshot QA deferred to Next.js + Playwright) / commit pending
Requirements and test IDs: design/DESIGN.md, docs/MEDNEARBY.md, S02, T11, IDN17; npm run test:scope
Files changed: design/PARITY_INVENTORY.md, frontend/{package.json,tsconfig.json,messages/en.json,app/globals.css,app/[locale]/layout.tsx,app/[locale]/page.tsx,lib/api/scope.ts,lib/api/scope.test.ts}, TASKS.md, IMPLEMENTATION.md, HANDOFF.md
Checks run, working directory and observed results:
  - Read-only inspection of the MedNearby checkout (Nearby/) (rev df86a05) -> 23 UI primitives catalogued; zero edits made to MedNearby.
  - npm run test:scope in frontend/ (Node v26.15.1) -> exit 0, "tests 2, pass 2, fail 0" (IDN17/T11 old-scope response discard & S02 clearAll).
Checks skipped and reason:
  - Next.js build, tsc, and Playwright screenshot QA at 390x844 / 768x1024 / 1440x900 skipped: next, typescript, and Playwright binaries are not installed in frontend/ yet. No visual verification is claimed.
Risks, rollback and open decisions: Full Next.js + Tailwind + Playwright visual parity check must run before M3-03/pilot UI sign-off. Rollback: git revert.
Next eligible task: M0-09
```

### M0-09 · Clean-install CI and M0 gate review

```text
Task / status / revision: M0-09 / DONE (M0 complete; development baseline only) / commit pending
Requirements and test IDs: S01–S06, I01, O01, M0 test gate; A01, A02, T09–T13, T21
Files changed: .github/workflows/ci.yml, docs/M0_REVIEW.md, TASKS.md, IMPLEMENTATION.md, HANDOFF.md
Checks run, working directory and observed results:
  - alembic downgrade base -> upgrade head (0001 + 0002) as clinic_migrator -> exit 0.
  - ruff check app tests migrations scripts -> exit 0, "All checks passed!".
  - mypy app -> exit 0, "Success: no issues found in 17 source files".
  - TEST_DATABASE_URL=... pytest --tb=short -> exit 0, "16 passed, 1 warning in 5.50s".
  - npm run test:scope (frontend/) -> exit 0, "tests 2, pass 2, fail 0".
  - PowerShell static link check (6 docs) -> 52 checked, 0 broken.
Checks skipped and reason: Next.js build / Playwright screenshot QA at 390/768/1440px deferred until Next.js + Playwright are installed; live Keycloak container integration deferred to later milestone. GitHub Actions YAML cannot execute remotely until a remote origin is configured.
Risks, rollback and open decisions: M0 passing does not authorize production rollout. Full invitation/provisioning writes belong to M1-01. Rollback: git revert.
Next eligible task: M1-01
```
### M0-R · Local verification

R01–R08, P01 and P07. See [setup, operational limits and rollback](M0_REMEDIATION.md). Supersedes the original M0 completion claims. First negative tests reproduced the timestamp and missing CSRF bugs. No live patient records used.

- Backend Python 3.12 against disposable PostgreSQL. Alembic upgrade head, downgrade to 0002_auth_and_audit and re-upgrade to 0003 passed. Ruff check app tests migrations scripts and mypy app passed. python -m pytest -q --tb=short passed 20 tests including OpenAPI drift. Starlette test client reported an AnyIO deprecation.
- Frontend Node 26.15.1. npm ci --prefer-offline --no-audit --no-fund, npm run lint, typecheck, test:scope (2 passed), build and test:e2e with LOCAL_CHROME=1 (4 passed). npm audit --omit=dev found zero advisories. ESLint 9 printed a support warning. CI targets Node 22.
- Live browser check with isolated local Keycloak passed before the final change from JS navigation to native sign-in form and inactive-branch validation. Final clean-build browser tests used routed responses. Repeat full provider smoke on target infrastructure. Remote CI and deployment checks pending. Next planned slice M1-01.

### M1-01 · Operator provisioning, owner invitations, acceptance, and revocation

```text
Task / status / revision: M1-01 / DONE / commit pending
Requirements and test IDs: P01, S01–S04, C02, C06, F01, D18; A01–A02, IDN05–IDN06, IDN08–IDN13, IDN16
Files changed: backend/app/infrastructure/db_guards.py, backend/app/modules/operations/idempotency.py, backend/migrations/versions/0004_m1_provisioning.py, backend/app/modules/identity/{provisioning_schemas.py,provisioning_service.py,provisioning_routes.py,routes.py}, backend/app/main.py, contracts/openapi.json, frontend/lib/api/generated/types.ts, backend/tests/security/{test_m1_01_provisioning.py,test_identity_isolation_m0_04.py}, TASKS.md, IMPLEMENTATION.md
Checks run (backend/):
  - alembic upgrade head -> downgrade -1 -> upgrade head (0004_m1_provisioning) -> exit 0.
  - scripts/export_openapi.py -> regenerated OpenAPI & TS types.
  - ruff check app tests migrations scripts -> All checks passed.
  - mypy app -> Success: no issues found in 23 source files.
  - pytest (full suite + live Postgres 16): 21 passed prior to CookieConflict/rotated-session test fix, then test_m1_01_provisioning.py 2 passed in 4.62s (including concurrent IDN10 invite accept & IDN12 mutual last-owner revoke races).
Checks skipped and reason: None for M1-01 backend.
Risks, rollback and open decisions: Never replay raw invite tokens on idempotency replay. Discover invite via digest policy without locking before Rank 1 org lock + Rank 6 FOR UPDATE. Rollback: git revert + alembic downgrade -1.
Next eligible task: M1-02
```

### M1-02 · Practitioner verification and branch engagements

```text
Task / status / revision: M1-02 / DONE / commit pending
Requirements and test IDs: P02, D05, S01, S03, S04, I01; A03, PRC01–PRC06
Files changed: specs/004-practitioners.md, backend/migrations/versions/0005_m1_practitioners.py, backend/app/modules/practitioners/{__init__.py,schemas.py,service.py,routes.py}, backend/app/main.py, contracts/openapi.json, frontend/lib/api/generated/types.ts, backend/tests/security/test_m1_02_practitioners.py, TASKS.md, IMPLEMENTATION.md
Checks run (backend/):
  - alembic upgrade head -> downgrade -1 -> upgrade head (0005_m1_practitioners) -> exit 0.
  - scripts/export_openapi.py -> regenerated OpenAPI & TS types.
  - ruff check app tests migrations scripts -> All checks passed.
  - mypy app -> Success: no issues found in 27 source files.
  - pytest tests/security/test_m1_02_practitioners.py -> 1 passed in 4.17s.
Checks skipped and reason: None for M1-02.
Risks, rollback and open decisions: Doctor response excludes feePaise via exclude_none=True. Rollback: git revert + alembic downgrade -1.
Next eligible task: M1-03
```

### M1-03 · Schedule templates, sessions, breaks, leave, and overlap guards

```text
Task / status / revision: M1-03 / DONE / commit pending
Requirements and test IDs: P02, D05, D07, C02, I01, I02, S03, S04; A03–A04, T14, SCH01–SCH06
Files changed: specs/005-scheduling.md, infra/postgres/init-roles.sql, backend/migrations/versions/0006_m1_scheduling.py, backend/app/modules/scheduling/{__init__.py,schemas.py,service.py,routes.py}, backend/app/main.py, contracts/openapi.json, frontend/lib/api/generated/types.ts, backend/tests/security/test_m1_03_scheduling.py, TASKS.md, IMPLEMENTATION.md
Checks run (backend/):
  - CREATE EXTENSION IF NOT EXISTS btree_gist on clinic-postgres-test -> OK.
  - alembic upgrade head -> downgrade -1 -> upgrade head (0006_m1_scheduling) -> exit 0.
  - scripts/export_openapi.py -> regenerated OpenAPI & TS types.
  - ruff check app tests migrations scripts -> All checks passed.
  - mypy app -> Success: no issues found in 31 source files.
  - pytest tests/security/test_m1_03_scheduling.py -> 1 passed in 4.28s (concurrent cross-tenant overlap race, adjacent session, break slot dropping, overnight rejection, leave pause, cross-tenant 404).
Checks skipped and reason: None for M1-03.
Risks, rollback and open decisions: btree_gist extension must be enabled by a superuser before 0006_m1_scheduling runs (added to init-roles.sql; verify in CI workflow). Rollback: git revert + alembic downgrade -1.
Next eligible task: M1-04
```

### M1-04 · Patient registration, lookup, and disambiguation (M1 complete)

```text
Task / status / revision: M1-04 / DONE (M1-01..M1-04 complete; stopping before M2 for independent review) / commit pending
Requirements and test IDs: P03, D05, D06, I01, S03–S05, O01; A05, T09, T13, T16, T21, PAT01–PAT05
Files changed: specs/006-patients.md, backend/migrations/versions/0007_m1_patients.py, backend/app/modules/patients/{__init__.py,schemas.py,service.py,routes.py}, backend/app/main.py, contracts/openapi.json, frontend/lib/api/generated/types.ts, backend/tests/security/test_m1_04_patients.py, TASKS.md, IMPLEMENTATION.md, HANDOFF.md
Checks run:
  - alembic upgrade head -> downgrade -1 -> upgrade head (0007_m1_patients) -> exit 0.
  - scripts/export_openapi.py -> regenerated OpenAPI & TS types (zero drift).
  - ruff check app tests migrations scripts -> All checks passed.
  - mypy app -> Success: no issues found in 35 source files.
  - pytest --tb=short (live PostgreSQL 16.6-alpine) -> 25 passed, 1 warning in 11.16s.
  - RLS & role audit -> 11/11 tenant-scoped tables have relrowsecurity=t, relforcerowsecurity=t; all 3 roles have rolsuper=f, rolbypassrls=f.
  - frontend/: npm run lint, typecheck, test:scope (2/2 pass), and next build --webpack (Next.js 16.5.3) -> all exit 0.
Checks skipped and reason: M2-01 and beyond intentionally not started per explicit instruction to stop after M1 for independent architectural and security review.
Risks, rollback and open decisions: See final M1 report (no live Keycloak container re-test, no distributed Redis limiter S05 yet, no remote GitHub Actions execution, no patient cursor pagination yet). Rollback: git revert + alembic downgrade -1.
Next eligible task: M2-01 (after independent M1 architectural and security review)
```

### M1-LOCAL · Local Keycloak, Docker Compose, synthetic demo seeder, and live E2E

```text
Task / status / revision: M1-LOCAL / DONE (uncommitted per instruction; no M2 started)
Requirements and test IDs: LD01–LD10; P01–P03, P07, D16–D19, S01–S04
Files changed: specs/008-local-development.md, docs/LOCAL_DEVELOPMENT.md, .gitignore, infra/compose.yml, infra/keycloak/templates/{clinic-local,platform-local}.realm.json.tpl, backend/scripts/seed_demo.py, scripts/dev-{start,stop,reseed,reset}.ps1, frontend/e2e/live-keycloak.spec.ts, TASKS.md, IMPLEMENTATION.md, HANDOFF.md
Checks run:
  - scripts/dev-start.ps1 -> pulled quay.io/keycloak/keycloak:26.8.4, started clinic-postgres-dev & clinic-keycloak-dev healthy, ran alembic upgrade head, seeded clinic_dev (2 orgs, 4 branches, 1 op, 10 verified doctors, 56 patients, 4 templates, 10 sessions, 1 leave), verified both OIDC discovery issuers.
  - scripts/dev-reseed.ps1 -> exact identical counts (zero duplicates).
  - seed_demo.py --confirm-dev against clinic_test -> REFUSED (exit 1).
  - Playwright live E2E (LIVE_KEYCLOAK=1, LOCAL_CHROME=1, zero mocks) -> 4 passed in 43.3s (op.local, owner.sunrise + live sessions + branch switch, reception.sunrise + shared-phone search returning SM-01 & SM-02, doctor.01 + both org branches + no Patients tab).
  - backend: ruff check (after wrapping 8 lines in seed_demo.py) -> All checks passed; mypy app -> 0 issues (35 files); pytest -> 29 passed, 1 warning in 14.85s.
  - frontend: npm run lint, typecheck, test:scope (2/2 pass) -> all exit 0.
Checks skipped and reason: None for M1-LOCAL. No commits or pushes made per explicit instruction.
Risks, rollback and open decisions: Local Keycloak realm templates map static clinic_acr user attribute to acr and remove default acr client scope so oidc.py stays strict and unchanged (production MUST emit acr only from real verified WebAuthn/TOTP ceremonies). Keep backend/.env, infra/.env.local, and infra/keycloak/runtime/ out of Git. Stop stack via scripts/dev-stop.ps1.
Next eligible task: Independent M1 review, then M2-01.
```
