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
| M0-06 | DONE | M0-05 | Keycloak code exchange, MFA proof, transaction boundaries and reload-safe context. See [M0-R](docs/M0_REMEDIATION.md). |
| M0-07 | DONE | M0-06 | Regenerated OpenAPI and verified TypeScript types. See [M0-R](docs/M0_REMEDIATION.md). |
| M0-08 | DONE | M0-07 | Runnable Next.js shell with browser verification. See [M0-R](docs/M0_REMEDIATION.md). |
| M0-09 | DONE | M0-08 | CI definitions and local review. Remote Actions not run. See [M0-R](docs/M0_REMEDIATION.md). |
| M1-01 | DONE | M0-09 | P01. Implemented `0004_m1_provisioning`, `db_guards` (C02/C06), `idempotency` (F01), operator provisioning, owner invites/resend/accept/revoke, and member revocation with exclusive org last-owner guard. Verified upgrade/downgrade/upgrade, `ruff`, `mypy`, and real PostgreSQL races (`IDN10` & `IDN12`). |
| M1-02 | DONE | M1-01 | P02. Specified [specs/004-practitioners.md](specs/004-practitioners.md) (`PRC01`–`PRC06`). Implemented `0005_m1_practitioners` and `app/modules/practitioners/`. Verified upgrade/downgrade/upgrade, `ruff`, `mypy`, rejected unverified/suspended/duplicate links, and doctor fee omission (`S03`). |
| M1-03 | DONE | M1-02 | P02. Specified [specs/005-scheduling.md](specs/005-scheduling.md) (`SCH01`–`SCH06`). Implemented `0006_m1_scheduling` (`btree_gist` cross-tenant overlap exclusion, `FORCE RLS`, `session_places`) and `app/modules/scheduling/`. Verified upgrade/downgrade/upgrade, `ruff`, `mypy`, A03 overlap race, A04 breaks/leave, and T14 guards. |
| M1-04 | DONE | M1-01 | P03. Specified [specs/006-patients.md](specs/006-patients.md) (`PAT01`–`PAT05`). Implemented `0007_m1_patients` (`FORCE RLS`, phone-or-reason check, non-unique phone) and `app/modules/patients/` (India `+91` normalization, masked phones, wildcard rejection, safe audit). Verified upgrade/downgrade/upgrade, `ruff`, `mypy`, 25/25 backend tests, and frontend lint/typecheck/build. |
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
## M0-R · Reopened before M1

[Remediation R01–R08](specs/003-remediation.md) takes precedence over the earlier DONE labels on M0-06 through M0-09. Local implementation complete. See [evidence and outstanding deployment checks](docs/M0_REMEDIATION.md).
