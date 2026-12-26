# Task queue

Read one row at a time. All tasks start TODO. Use ACTIVE, BLOCKED or DONE with evidence in [IMPLEMENTATION](IMPLEMENTATION.md). Choose the first TODO whose dependencies are DONE unless the user sets a different priority. Work on one task per handoff. Split a row into named subtasks before implementation if it cannot be reviewed independently. Never mark a whole milestone complete from one task.

References use [product IDs](PRD.md), [A cases](specs/001-acceptance.md) and [T cases](docs/TEST_STRATEGY.md). Consult [security](docs/SECURITY.md), [data integrity](docs/DATA_INTEGRITY.md), [concurrency](docs/CONCURRENCY.md) and [recovery](docs/FAILURE_RECOVERY.md) whenever affected.

| Task | State | Needs | Deliverable and exit evidence |
|---|---|---|---|
| M0-01 | DONE | — | P01, P07. Write identity and provisioning spec plus negative cases. Produced `specs/002-identity.md` and `specs/002-acceptance.md` (IDN01–IDN22). Linked from `README.md`. Documentation only. |
| M0-02 | DONE | M0-01 | Recorded Working decisions D16–D19 in [decisions](docs/DECISIONS.md) (Keycloak OIDC baseline, MFA `acr`/`auth_time`, back-channel logout + 5-min revocation freshness, uniform `404 INVITATION_INVALID`, same-org branch switch, mock OIDC harness, same-site `__Host-` proxy topology). Resolved all 8 gaps in `specs/002-identity.md` §7 and `specs/002-acceptance.md`. |
| M0-03 | DONE | M0-02 | Backend scaffold (`backend/`, `infra/compose.yml`, `infra/postgres/init-roles.sql`), pinned `requirements.lock`, `ruff` (pass), `mypy --strict` (pass), isolated PostgreSQL `16.6-alpine` (`clinic-postgres-test` healthy, restricted roles `rolsuper=f, rolbypassrls=f`), and `pytest` (4/4 pass including live DB connection). |
| M0-04 | DONE | M0-03 | Added synthetic two-tenant fixtures (`backend/tests/fixtures/identity.py`) and 6 intended-failing security tests (`backend/tests/security/test_identity_isolation_m0_04.py`) for A01, A02, T09–T12. Baseline tests 4/4 pass; security tests 6/6 fail as intended pending M0-05 (`T10`) and M0-06 (`A01`, `A02`, `T09`, `T11`, `T12`). |
| M0-05 | DONE | M0-04 | Added `0001_identity_and_tenancy` migration (accounts, organizations, branches, memberships, branch_grants, invitations, login_sessions; composite scoped FKs; `FORCE ROW LEVEL SECURITY` fail-closed policies; least-privilege runtime grants). Verified `upgrade head` -> `downgrade base` -> `upgrade head`, `ruff`, `mypy`, and both `T10` RLS/pool-reuse tests (6/6 pass). |
| M0-06 | DONE | M0-05 | Added `0002_auth_and_audit` migration, PyJWT RS256 OIDC verifier, opaque `__Host-` sessions, branch context, CSRF/origin/64KiB middleware, logout, and fail-closed append-only audit. Verified `upgrade`/`downgrade`/`upgrade`, `ruff`, `mypy`, and 14/14 tests (all M0-04 `A01`/`A02`/`T09`–`T12` plus `T13` & `T21` green). |
| M0-07 | DONE | M0-06 | Added `backend/scripts/export_openapi.py`, exported `contracts/openapi.json` and generated `frontend/lib/api/generated/types.ts`. Verified zero regeneration drift, safe role projections, `ruff`, `mypy`, and 16/16 pytest passing. |
| M0-08 | DONE | M0-07 | Inventoried MedNearby `Nearby@df86a05` read-only (`design/PARITY_INVENTORY.md`), scaffolded standalone localized shell (`frontend/`) with tokens, English dictionary, and `ScopeController`. Verified scope-clearing tests (`npm run test:scope` 2/2 pass). Screenshot QA at 390/768/1440px explicitly deferred pending Next.js + Playwright install (required before M3-03/pilot UI sign-off). |
| M0-09 | DONE | M0-08 | Added `.github/workflows/ci.yml` (`permissions: contents: read`), documented verified commands and M0 threat/migration/contract/access review in [docs/M0_REVIEW.md](docs/M0_REVIEW.md). Full sweep passed: `alembic downgrade base` -> `upgrade head`, `ruff`, `mypy`, 16/16 backend tests, 2/2 frontend scope tests, 52/52 links. |
| M1-01 | TODO | M0-09 | P01. Implement operator provisioning, owner invitations and revocation. Prove A01–A02, last-owner safety and invitation races. |
| M1-02 | TODO | M1-01 | P02. Specify then implement practitioner verification and branch engagement. Test rejected links and restricted views. |
| M1-03 | TODO | M1-02 | P02. Specify templates and leave, then implement scheduling guards and generated places. Verify A03–A04 and T14. |
| M1-04 | TODO | M1-01 | P03. Patient creation, lookup and disambiguation. Verify A05, T09, T13, T16 and T21. |
| M2-01 | TODO | M1-03, M1-04 | P07. Implement operation receipts, lookup, audit and outbox boundaries. Verify T05–T07. |
| M2-02 | TODO | M2-01 | P04. Implement slot and token reservations. Verify A06–A09, A15, T01, T03–T05 and T22 against PostgreSQL. |
| M2-03 | TODO | M2-02 | P04. Integrate desk booking, fee review and uncertain response handling. Demonstrate T07 and A16 booking flow. |
| M3-01 | TODO | M2-03 | P05. Check-in, queue, delay and doctor actions. Specify mistaken-call confirmation first. Verify A10–A11 and T15. |
| M3-02 | TODO | M3-01 | P05. Cancellation, moves, pause and closure. Verify A12–A13, T02, T08 and interruption cases. |
| M3-03 | TODO | M3-02 | P05. Complete desk and doctor screens. Run A16 and visual, keyboard and access review. |
| M4-01 | TODO | M3-03 | P06. Desk collections and owner reversals. Use synthetic transactions. Verify A14 and T17. |
| M4-02 | TODO | M4-01 | P06. Local-day reports and reconciliation. Verify posting boundaries, immutable history and restricted access. |
| M5-01 | TODO | M4-02 | P08. Run [capacity](docs/SCALABILITY.md), [monitoring](docs/OBSERVABILITY.md), restore and incident exercises. Record T18–T20 and unresolved risks. |
| M5-02 | TODO | M5-01 | P08. Review [privacy](docs/PRIVACY.md), independent access review, all enabled A and T cases and rollback evidence. Issue readiness decision only. No deployment. |

## M0-01 · First assignment

Read S01–S04 in security, the P01 role table, [architecture](docs/ARCHITECTURE.md), API errors and T09–T13. Produce `specs/002-identity.md` and `specs/002-acceptance.md`. Link both from README. Keep this task documentation-only.

1. Define actors, trusted identity fields, session lifecycle and tenant selection. Describe callback verification, invalid sessions, organization switching and stale tabs.
2. Give method, path, permitted actor, input, response, errors, audit and replay semantics for provisioning, invitation issue, acceptance, revocation, branch context and logout. Distinguish protocol callbacks from ordinary keyed writes.
3. Specify a synthetic two-tenant fixture and enumerable cases IDN01 onward. Include invitation expiry, duplicate redemption, concurrent last-owner changes, forged branch IDs, revoked membership, worker isolation and old-scope responses.
4. Cross-reference existing A and T cases. Verify unique IDs, local links and consistency with S01–S04. List provider-dependent questions for M0-02. No application scaffolding or registration with an external provider.

Future public checkout and gateway work is outside this queue. T23–T28 stay deferred until separately authorized.