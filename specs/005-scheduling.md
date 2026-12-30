# 005 · Schedule templates, sessions, breaks, leave, and places

[M1 remediation and staff workflows](007-m1-remediation.md) take precedence where earlier M1 requirements conflict.


Status: M1-03 specification (P02, P07, P08; D05, D07, C02, I01, I02, S03, S04).
Cross-ref: [A03–A04](001-acceptance.md), [T14](../docs/TEST_STRATEGY.md).

## Boundaries and invariants

- Only `VERIFIED` practitioners with an `ACTIVE` local engagement assigned to `{branchId}` may have sessions created.
- Half-open intervals `[startsAt, endsAt)`. Adjacent sessions (e.g., `09:00–10:00` and `10:00–11:00`) are valid (`A03`).
- Sessions must start and end on the same branch-local service date (`I01`). Reject invalid/ambiguous offsets and zero/negative lengths.
- Breaks must be ordered, disjoint, and strictly inside `[startsAt, endsAt)`.
- Slot generation drops trailing partial slots from each uninterrupted interval (`A04`: `09:00–10:00`, break `09:20–09:30`, `slotMinutes=15` → `09:00`, `09:30`, `09:45`).
- Effective capacity is `min(requestedCapacity, len(generatedPlaces))` in `SLOT` mode and `requestedCapacity` in `TOKEN` mode. At least 1 usable place is required (`I01`).
- PostgreSQL `EXCLUDE USING gist (practitioner_id WITH =, time_range WITH &&) WHERE (status IN ('OPEN', 'PAUSED'))` enforces global cross-tenant non-overlap (`A03`, `I01`). Collisions return generic `409 PRACTITIONER_UNAVAILABLE` with zero information about the other tenant.
- Recording leave takes the exclusive practitioner guard (`C02` Rank 3) and pauses overlapping `OPEN` sessions inside the caller's organization only (`A04`).

## Endpoints

| Method & Path | Actor | Result |
|---|---|---|
| `POST /api/v1/organizations/{orgId}/branches/{branchId}/templates` | Owner | Create weekday template (`201`). |
| `POST /api/v1/organizations/{orgId}/branches/{branchId}/sessions` | Owner | Create dated session + generated `session_places` (`201`). |
| `POST /api/v1/organizations/{orgId}/branches/{branchId}/leave` | Owner | Record leave and pause overlapping `OPEN` sessions in own org (`201`). |
| `GET /api/v1/organizations/{orgId}/branches/{branchId}/sessions/{sessionId}/availability` | Owner, Reception, Doctor | Return capacity, mode, status, and slot starts (no patient details). |

## Acceptance cases (SCH01–SCH06)

| ID | Scenario | Required result |
|---|---|---|
| SCH01 | Concurrent creation of overlapping East and West sessions for the same verified practitioner (2 independent DB connections). | Exactly one succeeds `201`; the loser gets `409 PRACTITIONER_UNAVAILABLE` revealing zero details about the other tenant (`A03`). |
| SCH02 | Adjacent sessions `09:00–10:00` and `10:00–11:00` for same practitioner. | Both succeed `201` (`A03`). |
| SCH03 | Create `09:00–10:00` session with break `09:20–09:30` and 15-min slots. | Generated starts are exactly `09:00`, `09:30`, `09:45` (`A04`). |
| SCH04 | Add overlapping leave after session creation. | Overlapping `OPEN` session transitions to `PAUSED` and appears in `pausedSessionIds` (`A04`). |
| SCH05 | Submit overlapping breaks, break outside session, or overnight session. | Rejected `422 VALIDATION_ERROR` (`I01`, `T14`). |
| SCH06 | Foreign branch/org requests session availability or creates session. | Returns uniform `404 NOT_FOUND` (`S03`, `T09`). |
