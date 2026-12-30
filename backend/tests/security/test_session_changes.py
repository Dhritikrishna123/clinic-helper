"""M3-02 P05 real loopback HTTP concurrency, PostgreSQL invariants and replay (018)."""

import asyncio
from collections import Counter
from datetime import datetime, time, timedelta
from time import sleep
from unittest.mock import patch
from uuid import uuid4

import httpx
import psycopg
import pytest
from scripts.seed_demo import TZ
from sqlalchemy import event, text
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.modules.identity.security import CSRF_HEADER_NAME, sha256_hex
from tests.security.test_reservations import Desk, outcome, queue_command, serve_desk

pytestmark = pytest.mark.integration


@pytest.fixture
def desk():
    yield from serve_desk()


def slot_iso(d: Desk, index: int, minute: int) -> str:
    return datetime.combine(d.start + timedelta(days=index), time(9, minute), TZ).isoformat()


def move_payload(
    d: Desk,
    target_index: int,
    *,
    version: int = 1,
    fee: int = 50000,
    minute: int | None = None,
) -> dict[str, object]:
    payload: dict[str, object] = {
        "sessionId": str(d.sessions[target_index]),
        "expectedVersion": version,
        "expectedFeePaise": fee,
    }
    if minute is not None:
        payload["slotStart"] = slot_iso(d, target_index, minute)
    return payload


def book(
    d: Desk,
    index: int,
    patient: int = 0,
    minute: int | None = None,
    *,
    source: str = "WALK_IN",
    actor: int = 0,
    key: str | None = None,
) -> httpx.Response:
    draft = {**d.body(index, patient, minute), "source": source}
    idem = key or str(uuid4())
    resp = d.post(draft, idem, actor=actor)
    if resp.status_code == 503 and outcome(resp) == "RESOURCE_BUSY":
        sleep(1)
        resp = d.post(draft, idem, actor=actor)
    assert resp.status_code == 201, resp.text
    return resp


def cancel_visit(
    d: Desk,
    visit_id: str,
    reason: str = "PATIENT_REQUEST",
    version: int = 1,
    *,
    actor: int = 0,
    key: str | None = None,
) -> httpx.Response:
    return d.post(
        {"targetStatus": "CANCELLED", "reason": reason, "expectedVersion": version},
        key=key,
        actor=actor,
        path=f"{d.path}/{visit_id}/transitions",
    )


def reschedule_visit(
    d: Desk,
    visit_id: str,
    body: dict[str, object],
    *,
    actor: int = 0,
    key: str | None = None,
) -> httpx.Response:
    return d.post(body, key=key, actor=actor, path=f"{d.path}/{visit_id}/reschedule")


def race_http(
    d: Desk, calls: list[tuple[str, dict[str, object], int, str | None]]
) -> list[httpx.Response]:
    async def launch() -> list[httpx.Response]:
        async with httpx.AsyncClient(base_url=d.url, timeout=12, trust_env=False) as client:
            gate = asyncio.Event()

            async def send(
                path: str, body: dict[str, object], actor: int, key: str | None
            ) -> httpx.Response:
                headers = d.headers(actor, key)
                await gate.wait()
                return await client.post(path, json=body, headers=headers)

            tasks = [asyncio.create_task(send(*spec)) for spec in calls]
            await asyncio.sleep(0)
            gate.set()
            return list(await asyncio.gather(*tasks))

    return asyncio.run(launch())


def test_t02_opposite_moves_full_and_spare(desk: Desk) -> None:
    d = desk
    # 1. Full TOKEN opposite moves (sessions 3 <-> 4, cap 3 each): no swap or deadlock.
    full_a = [book(d, 3, i).json()["appointmentId"] for i in range(3)]
    full_b = [book(d, 4, 3 + i).json()["appointmentId"] for i in range(3)]
    assert queue_command(d, 3, "CHECK_IN", full_a[0]).status_code == 200
    before_a, before_b = d.counts(3), d.counts(4)
    full_tok = race_http(
        d,
        [
            (f"{d.path}/{full_a[0]}/reschedule", move_payload(d, 4, version=2), 0, str(uuid4())),
            (f"{d.path}/{full_b[0]}/reschedule", move_payload(d, 3, version=1), 1, str(uuid4())),
        ],
    )
    assert all(float(r.headers["X-Test-Elapsed"]) < 5 for r in full_tok)
    assert [r.status_code for r in full_tok] == [409, 409]
    assert [outcome(r) for r in full_tok] == ["SESSION_FULL", "SESSION_FULL"]
    assert d.counts(3)[:6] == before_a[:6] and d.counts(4)[:6] == before_b[:6]

    # 2. Full SLOT opposite moves targeting each other's occupied 09:00 slot (sessions 1 <-> 2).
    slot_a = [book(d, 1, 10 + i, 15 * i).json()["appointmentId"] for i in range(3)]
    slot_b = [book(d, 2, 13 + i, 15 * i).json()["appointmentId"] for i in range(3)]
    full_slot = race_http(
        d,
        [
            (
                f"{d.path}/{slot_a[0]}/reschedule",
                move_payload(d, 2, version=1, minute=0),
                0,
                str(uuid4()),
            ),
            (
                f"{d.path}/{slot_b[0]}/reschedule",
                move_payload(d, 1, version=1, minute=0),
                2,
                str(uuid4()),
            ),
        ],
    )
    assert [r.status_code for r in full_slot] == [409, 409]
    assert [outcome(r) for r in full_slot] == ["SLOT_TAKEN", "SLOT_TAKEN"]
    with d.setup.connect() as c:
        d.scope(c)
        assert (
            c.scalar(
                text(
                    "SELECT count(*) FROM appointments WHERE org_id=:o "
                    "AND (status='RESCHEDULED' OR previous_appointment_id IS NOT NULL)"
                ),
                {"o": d.org},
            )
            == 0
        )
        row_a0 = c.execute(
            text("SELECT status,version FROM appointments WHERE id=:a"), {"a": full_a[0]}
        ).one()
        assert (row_a0.status, row_a0.version) == ("CHECKED_IN", 2)

    # 3. Spare TOKEN opposite moves (sessions 5 <-> 6, 2 of 3 occupied -> 1 spare place each).
    spare_a = [
        book(d, 5, 20, source="WALK_IN").json()["appointmentId"],
        book(d, 5, 21).json()["appointmentId"],
    ]
    spare_b = [
        book(d, 6, 22, source="PHONE").json()["appointmentId"],
        book(d, 6, 23).json()["appointmentId"],
    ]
    assert queue_command(d, 5, "CHECK_IN", spare_a[0]).status_code == 200
    spare_tok = race_http(
        d,
        [
            (f"{d.path}/{spare_a[0]}/reschedule", move_payload(d, 6, version=2), 0, str(uuid4())),
            (f"{d.path}/{spare_b[0]}/reschedule", move_payload(d, 5, version=1), 2, str(uuid4())),
        ],
    )
    assert [r.status_code for r in spare_tok] == [200, 200], [r.text for r in spare_tok]
    move_ab, move_ba = spare_tok[0].json(), spare_tok[1].json()
    assert spare_tok[0].headers["X-Appointment-Status"] == "CONFIRMED"
    assert spare_tok[1].headers["X-Appointment-Status"] == "CONFIRMED"
    assert move_ab == {
        "previousAppointmentId": spare_a[0],
        "appointmentId": move_ab["appointmentId"],
        "sessionId": str(d.sessions[6]),
        "status": "CONFIRMED",
        "version": 1,
        "feePaise": 50000,
        "tokenNumber": 3,
    }
    assert move_ba == {
        "previousAppointmentId": spare_b[0],
        "appointmentId": move_ba["appointmentId"],
        "sessionId": str(d.sessions[5]),
        "status": "CONFIRMED",
        "version": 1,
        "feePaise": 50000,
        "tokenNumber": 3,
    }

    # 4. Spare SLOT opposite moves (sessions 9 <-> 15, 09:00 and 09:15 occupied, 09:30 free).
    slot_9 = [book(d, 9, 30 + i, 15 * i).json()["appointmentId"] for i in range(2)]
    slot_15 = [book(d, 15, 32 + i, 15 * i).json()["appointmentId"] for i in range(2)]
    spare_slot = race_http(
        d,
        [
            (
                f"{d.path}/{slot_9[0]}/reschedule",
                move_payload(d, 15, version=1, minute=30),
                0,
                str(uuid4()),
            ),
            (
                f"{d.path}/{slot_15[0]}/reschedule",
                move_payload(d, 9, version=1, minute=30),
                1,
                str(uuid4()),
            ),
        ],
    )
    assert [r.status_code for r in spare_slot] == [200, 200], [r.text for r in spare_slot]
    s9_to_15, s15_to_9 = spare_slot[0].json(), spare_slot[1].json()
    assert datetime.fromisoformat(s9_to_15["slotStart"]) == datetime.fromisoformat(
        slot_iso(d, 15, 30)
    )
    assert datetime.fromisoformat(s15_to_9["slotStart"]) == datetime.fromisoformat(
        slot_iso(d, 9, 30)
    )

    with d.setup.connect() as c:
        d.scope(c)
        for old_id, new_id, old_ver, src_kind, dst_session, patient_idx in (
            (spare_a[0], move_ab["appointmentId"], 3, "WALK_IN", d.sessions[6], 20),
            (spare_b[0], move_ba["appointmentId"], 2, "PHONE", d.sessions[5], 22),
            (slot_9[0], s9_to_15["appointmentId"], 2, "WALK_IN", d.sessions[15], 30),
            (slot_15[0], s15_to_9["appointmentId"], 2, "WALK_IN", d.sessions[9], 32),
        ):
            old_row = c.execute(
                text(
                    "SELECT a.status,a.version,a.previous_appointment_id,c.state,c.patient_id "
                    "FROM appointments a JOIN booking_claims c ON c.id=a.claim_id WHERE a.id=:id"
                ),
                {"id": old_id},
            ).one()
            new_row = c.execute(
                text(
                    "SELECT a.status,a.version,a.source,a.session_id,a.previous_appointment_id,"
                    "c.state,c.patient_id "
                    "FROM appointments a JOIN booking_claims c ON c.id=a.claim_id WHERE a.id=:id"
                ),
                {"id": new_id},
            ).one()
            assert (old_row.status, old_row.version, old_row.state) == (
                "RESCHEDULED",
                old_ver,
                "CANCELLED",
            )
            assert old_row.previous_appointment_id is None
            assert (new_row.status, new_row.version, new_row.source, new_row.state) == (
                "CONFIRMED",
                1,
                src_kind,
                "CONFIRMED",
            )
            assert new_row.session_id == dst_session
            assert str(new_row.previous_appointment_id) == old_id
            assert old_row.patient_id == new_row.patient_id == d.patients[patient_idx]
        for s_idx in (5, 6, 9, 15):
            active = c.scalar(
                text(
                    "SELECT count(*) FROM booking_claims WHERE session_id=:s AND state='CONFIRMED'"
                ),
                {"s": d.sessions[s_idx]},
            )
            assert active == 2

    q5 = d.client.get(f"{d.base}/sessions/{d.sessions[5]}/queue", headers=d.headers()).json()
    q6 = d.client.get(f"{d.base}/sessions/{d.sessions[6]}/queue", headers=d.headers()).json()
    assert [x["tokenNumber"] for x in q5["items"]] == [2, 3]
    assert [x["appointmentId"] for x in q5["items"]] == [spare_a[1], move_ba["appointmentId"]]
    assert [(x["tokenNumber"], x["status"]) for x in q6["items"]] == [
        (2, "CONFIRMED"),
        (3, "CONFIRMED"),
    ]


def test_r04_two_cancels_and_cancel_vs_checkin_or_move(desk: Desk) -> None:
    d = desk
    # Reason and state matrix including paused source/target and active care protection.
    v_reason = book(d, 3, 0).json()["appointmentId"]
    bad_confirmed = cancel_visit(d, v_reason, "LEFT_BEFORE_CALL", 1)
    assert bad_confirmed.status_code in (409, 422)
    assert queue_command(d, 3, "CHECK_IN", v_reason).status_code == 200
    for disallowed in ("PATIENT_REQUEST", "CLINIC_CLOSURE", "DUPLICATE", "OTHER"):
        denied = cancel_visit(d, v_reason, disallowed, 2)
        assert denied.status_code in (409, 422)

    v_paused_move = book(d, 3, 1).json()["appointmentId"]
    assert queue_command(d, 3, "CHECK_IN", v_paused_move).status_code == 200
    with d.setup.begin() as c:
        d.scope(c)
        for s_idx in (3, 10):
            c.execute(
                text("UPDATE dated_sessions SET status='PAUSED' WHERE id=:s"),
                {"s": d.sessions[s_idx]},
            )

    # Moving into a paused target is rejected; cancelling LEFT_BEFORE_CALL and moving out succeed.
    into_paused = reschedule_visit(d, v_paused_move, move_payload(d, 10, version=2))
    assert into_paused.status_code == 409 and outcome(into_paused) == "SESSION_PAUSED"

    cancel_key = str(uuid4())
    dep = cancel_visit(d, v_reason, "LEFT_BEFORE_CALL", 2, actor=2, key=cancel_key)
    assert dep.status_code == 200 and dep.json()["status"] == "CANCELLED"
    assert dep.json()["version"] == 3
    lookup = d.post(
        {"operation": "appointment.cancel", "key": cancel_key},
        actor=2,
        path=f"{d.base}/operations/lookup",
    )
    assert lookup.status_code == 200
    assert lookup.json() == {
        "statusCode": 200,
        "appointmentId": v_reason,
        "status": "CANCELLED",
        "version": 3,
    }

    moved_out = reschedule_visit(d, v_paused_move, move_payload(d, 4, version=2))
    assert moved_out.status_code == 200 and moved_out.json()["status"] == "CONFIRMED"
    assert moved_out.json()["version"] == 1
    q_paused = d.client.get(f"{d.base}/sessions/{d.sessions[3]}/queue", headers=d.headers()).json()
    assert q_paused["items"] == []

    # Active consultation and completed visits reject both cancellation and rescheduling.
    with d.setup.begin() as c:
        d.scope(c)
        c.execute(
            text("UPDATE practitioners SET linked_account_id=:a WHERE id=:d"),
            {"a": d.actors[3], "d": d.prac},
        )
    v_care = moved_out.json()["appointmentId"]
    assert queue_command(d, 4, "CHECK_IN", v_care).status_code == 200
    assert queue_command(d, 4, "CALL_NEXT", v_care, 2, actor=3).status_code == 200
    assert outcome(cancel_visit(d, v_care, "LEFT_BEFORE_CALL", 3)) == "INVALID_TRANSITION"
    move_v3 = reschedule_visit(d, v_care, move_payload(d, 5, version=3))
    assert outcome(move_v3) == "INVALID_TRANSITION"
    assert queue_command(d, 4, "COMPLETE", v_care, 3, actor=3).status_code == 200
    assert outcome(cancel_visit(d, v_care, "OTHER", 4)) == "INVALID_TRANSITION"
    move_v4 = reschedule_visit(d, v_care, move_payload(d, 5, version=4))
    assert outcome(move_v4) == "INVALID_TRANSITION"

    # Race A: Two simultaneous cancellations on one CONFIRMED visit.
    v_two = book(d, 5, 10).json()["appointmentId"]
    k_c0, k_c1 = str(uuid4()), str(uuid4())
    r_two = race_http(
        d,
        [
            (
                f"{d.path}/{v_two}/transitions",
                {"targetStatus": "CANCELLED", "reason": "PATIENT_REQUEST", "expectedVersion": 1},
                0,
                k_c0,
            ),
            (
                f"{d.path}/{v_two}/transitions",
                {"targetStatus": "CANCELLED", "reason": "DUPLICATE", "expectedVersion": 1},
                2,
                k_c1,
            ),
        ],
    )
    assert Counter(map(outcome, r_two)) == Counter([200, "VERSION_CONFLICT"])
    assert outcome(cancel_visit(d, v_two, "PATIENT_REQUEST", 1, actor=0, key=k_c0)) == outcome(
        r_two[0]
    )
    assert outcome(cancel_visit(d, v_two, "DUPLICATE", 1, actor=2, key=k_c1)) == outcome(r_two[1])
    with d.setup.connect() as c:
        d.scope(c)
        assert (
            c.scalar(
                text(
                    "SELECT count(*) FROM appointment_history "
                    "WHERE appointment_id=:a AND status='CANCELLED'"
                ),
                {"a": v_two},
            )
            == 1
        )
        assert (
            c.scalar(
                text(
                    "SELECT count(*) FROM operation_outbox "
                    "WHERE aggregate_id=:a AND event_type='appointment.cancelled'"
                ),
                {"a": v_two},
            )
            == 1
        )

    # Race B: Simultaneous cancellation vs CHECK_IN on one CONFIRMED visit.
    v_ci = book(d, 5, 11).json()["appointmentId"]
    r_ci = race_http(
        d,
        [
            (
                f"{d.path}/{v_ci}/transitions",
                {"targetStatus": "CANCELLED", "reason": "PATIENT_REQUEST", "expectedVersion": 1},
                0,
                str(uuid4()),
            ),
            (
                f"{d.base}/sessions/{d.sessions[5]}/queue",
                {"action": "CHECK_IN", "appointmentId": v_ci, "expectedVersion": 1},
                1,
                str(uuid4()),
            ),
        ],
    )
    assert Counter(map(outcome, r_ci)) == Counter([200, "VERSION_CONFLICT"])
    if r_ci[1].status_code == 200:
        follow = cancel_visit(d, v_ci, "LEFT_BEFORE_CALL", 2)
        assert follow.status_code == 200 and follow.json()["version"] == 3

    # Race C: Simultaneous cancellation vs reschedule on one CONFIRMED visit.
    v_cm = book(d, 5, 12).json()["appointmentId"]
    r_cm = race_http(
        d,
        [
            (
                f"{d.path}/{v_cm}/transitions",
                {"targetStatus": "CANCELLED", "reason": "OTHER", "expectedVersion": 1},
                0,
                str(uuid4()),
            ),
            (f"{d.path}/{v_cm}/reschedule", move_payload(d, 6, version=1), 1, str(uuid4())),
        ],
    )
    assert Counter(map(outcome, r_cm)) == Counter([200, "VERSION_CONFLICT"])
    with d.setup.connect() as c:
        d.scope(c)
        state_cm = c.scalar(text("SELECT status FROM appointments WHERE id=:a"), {"a": v_cm})
        dst_count = c.scalar(
            text("SELECT count(*) FROM appointments WHERE session_id=:s"), {"s": d.sessions[6]}
        )
        if r_cm[0].status_code == 200:
            assert state_cm == "CANCELLED" and dst_count == 0
        else:
            assert state_cm == "RESCHEDULED" and dst_count == 1
            assert outcome(cancel_visit(d, v_cm, "OTHER", 2)) == "INVALID_TRANSITION"

    # Race D: Checked-in LEFT_BEFORE_CALL cancellation vs reschedule vs CALL_NEXT.
    v_tri = book(d, 11, 13).json()["appointmentId"]
    assert queue_command(d, 11, "CHECK_IN", v_tri).status_code == 200
    r_tri = race_http(
        d,
        [
            (
                f"{d.path}/{v_tri}/transitions",
                {"targetStatus": "CANCELLED", "reason": "LEFT_BEFORE_CALL", "expectedVersion": 2},
                0,
                str(uuid4()),
            ),
            (f"{d.path}/{v_tri}/reschedule", move_payload(d, 12, version=2), 1, str(uuid4())),
            (
                f"{d.base}/sessions/{d.sessions[11]}/queue",
                {"action": "CALL_NEXT", "appointmentId": v_tri, "expectedVersion": 2},
                3,
                str(uuid4()),
            ),
        ],
    )
    assert Counter(map(outcome, r_tri)) == Counter([200, "VERSION_CONFLICT", "VERSION_CONFLICT"])
    if r_tri[2].status_code == 200:
        assert queue_command(d, 11, "COMPLETE", v_tri, 3, actor=3).status_code == 200


def test_a12_r04_shared_target_slot_and_token_moves_vs_direct_booking(desk: Desk) -> None:
    d = desk
    # 4 source visits across 2 sessions + 4 direct bookings contend for sessions[1] 09:00 (cap 3).
    sources = [
        (book(d, 3, 0).json()["appointmentId"], 3, 0, 1, "CONFIRMED"),
        (book(d, 3, 1).json()["appointmentId"], 3, 1, 2, "CHECKED_IN"),
        (book(d, 4, 2, source="PHONE").json()["appointmentId"], 4, 2, 1, "CONFIRMED"),
        (book(d, 4, 3).json()["appointmentId"], 4, 3, 1, "CONFIRMED"),
    ]
    assert queue_command(d, 3, "CHECK_IN", sources[1][0]).status_code == 200

    calls: list[tuple[str, dict[str, object], int, str | None]] = []
    for idx, (vid, _, _, ver, _) in enumerate(sources):
        calls.append(
            (
                f"{d.path}/{vid}/reschedule",
                move_payload(d, 1, version=ver, minute=0),
                idx % 2,
                str(uuid4()),
            )
        )
    for idx in range(4):
        calls.append((d.path, d.body(1, 4 + idx, 0), idx % 2, str(uuid4())))

    responses = race_http(d, calls)
    for i, (resp, (path, body, actor, key)) in enumerate(zip(responses, calls, strict=True)):
        if outcome(resp) == "RESOURCE_BUSY":
            sleep(1)
            responses[i] = d.post(body, key=key, actor=actor, path=path)

    codes = [outcome(r) for r in responses]
    winners = [i for i, r in enumerate(responses) if r.status_code in (200, 201)]
    assert len(winners) == 1, codes
    expected_win = 200 if winners[0] < 4 else 201
    assert Counter(codes)[expected_win] == 1
    assert Counter(codes)["SLOT_TAKEN"] == 7

    avail = d.client.get(
        f"{d.base}/sessions/{d.sessions[1]}/availability", headers=d.headers()
    ).json()
    assert avail["remainingCapacity"] == 2 and len(avail["slotStarts"]) == 2

    winner_idx = winners[0]
    losing_sources = [s for idx, s in enumerate(sources) if idx != winner_idx]
    with d.setup.connect() as c:
        d.scope(c)
        assert (
            c.scalar(
                text(
                    "SELECT count(*) FROM booking_claims WHERE session_id=:s AND state='CONFIRMED'"
                ),
                {"s": d.sessions[1]},
            )
            == 1
        )
        for vid, _, _, ver, st in losing_sources:
            row = c.execute(
                text(
                    "SELECT a.status,a.version,c.state FROM appointments a "
                    "JOIN booking_claims c ON c.id=a.claim_id WHERE a.id=:id"
                ),
                {"id": vid},
            ).one()
            assert (row.status, row.version, row.state) == (st, ver, "CONFIRMED")

    # A12: Retry a losing checked-in visit to an available destination (09:15) -> succeeds once.
    retry_src = next((s for s in losing_sources if s[4] == "CHECKED_IN"), None)
    if retry_src is None:
        vid0, s_idx0, p_idx0, _, _ = losing_sources[0]
        assert queue_command(d, s_idx0, "CHECK_IN", vid0).status_code == 200
        retry_src = (vid0, s_idx0, p_idx0, 2, "CHECKED_IN")
    recovered = reschedule_visit(
        d, retry_src[0], move_payload(d, 1, version=retry_src[3], minute=15)
    )
    assert recovered.status_code == 200, recovered.text
    rec_json = recovered.json()
    assert rec_json["previousAppointmentId"] == retry_src[0]
    assert rec_json["status"] == "CONFIRMED" and rec_json["version"] == 1

    # Duplicate patient in target session rejected without altering source visit.
    dup_source = book(d, 6, retry_src[2]).json()["appointmentId"]
    dup_attempt = reschedule_visit(d, dup_source, move_payload(d, 1, version=1, minute=30))
    assert dup_attempt.status_code == 409 and outcome(dup_attempt) == "DUPLICATE_VISIT"

    # Contending moves + direct bookings for final TOKEN place in sessions[0] (capacity 1).
    remaining_moves = [s for s in losing_sources if s[0] != retry_src[0]]
    tok_calls: list[tuple[str, dict[str, object], int, str | None]] = [
        (f"{d.path}/{vid}/reschedule", move_payload(d, 0, version=ver), i % 2, str(uuid4()))
        for i, (vid, _, _, ver, _) in enumerate(remaining_moves)
    ]
    for idx in range(3):
        tok_calls.append((d.path, d.body(0, 20 + idx), idx % 2, str(uuid4())))

    tok_res = race_http(d, tok_calls)
    for i, (resp, (path, body, actor, key)) in enumerate(zip(tok_res, tok_calls, strict=True)):
        if outcome(resp) == "RESOURCE_BUSY":
            sleep(1)
            tok_res[i] = d.post(body, key=key, actor=actor, path=path)
    tok_winners = [r for r in tok_res if r.status_code in (200, 201)]
    assert len(tok_winners) == 1
    assert tok_winners[0].json()["tokenNumber"] == 1
    assert all(outcome(r) == "SESSION_FULL" for r in tok_res if r.status_code not in (200, 201))
    assert d.counts(0)[:4] == (1, 2, 1, 1)


def test_t08_r04_same_session_free_slot_at_ceiling(desk: Desk) -> None:
    d = desk
    # sessions[2] has 3 generated slots (09:00, 09:15, 09:30); cap ceiling at 2.
    with d.setup.begin() as c:
        d.scope(c)
        c.execute(text("UPDATE dated_sessions SET capacity=2 WHERE id=:s"), {"s": d.sessions[2]})
        c.execute(
            text("UPDATE practitioners SET linked_account_id=:a WHERE id=:d"),
            {"a": d.actors[3], "d": d.prac},
        )

    v0 = book(d, 2, 0, 0, source="PHONE").json()["appointmentId"]
    v1 = book(d, 2, 1, 15, source="WALK_IN").json()["appointmentId"]
    assert queue_command(d, 2, "CHECK_IN", v1).status_code == 200

    # At ceiling (2/2): direct booking and cross-session move into free 09:30 hit SESSION_FULL.
    assert outcome(d.post(d.body(2, 2, 30))) == "SESSION_FULL"
    v_other = book(d, 3, 3).json()["appointmentId"]
    cross = reschedule_visit(d, v_other, move_payload(d, 2, version=1, minute=30))
    assert cross.status_code == 409 and outcome(cross) == "SESSION_FULL"

    # Normal availability hides slots at ceiling; replacementFor exposes free 09:30.
    avail_base = f"{d.base}/sessions/{d.sessions[2]}/availability"
    normal = d.client.get(avail_base, headers=d.headers()).json()
    assert normal["capacity"] == 2 and normal["remainingCapacity"] == 0
    assert normal["slotStarts"] == []

    for vid in (v0, v1):
        rep = d.client.get(f"{avail_base}?replacementFor={vid}", headers=d.headers())
        assert rep.status_code == 200, rep.text
        rep_json = rep.json()
        assert rep_json["feePaise"] == 50000 and rep_json["remainingCapacity"] == 1
        assert [datetime.fromisoformat(s) for s in rep_json["slotStarts"]] == [
            datetime.fromisoformat(slot_iso(d, 2, 30))
        ]

    # Doctor cannot reschedule and never sees feePaise.
    doc_avail = d.client.get(avail_base, headers=d.headers(actor=3))
    assert doc_avail.status_code == 200 and "feePaise" not in doc_avail.json()
    doc_move = reschedule_visit(d, v0, move_payload(d, 2, version=1, minute=30), actor=3)
    assert doc_move.status_code == 403

    # Unchanged target and occupied same-session slot rejected without mutating v0.
    same_slot = reschedule_visit(d, v0, move_payload(d, 2, version=1, minute=0))
    assert same_slot.status_code in (409, 422) and outcome(same_slot) == "UNCHANGED_TARGET"
    same_tok = reschedule_visit(d, v_other, move_payload(d, 3, version=1))
    assert same_tok.status_code in (409, 422) and outcome(same_tok) == "UNCHANGED_TARGET"
    taken_slot = reschedule_visit(d, v0, move_payload(d, 2, version=1, minute=15))
    assert taken_slot.status_code == 409 and outcome(taken_slot) == "SLOT_TAKEN"

    # Simultaneous ceiling race: v0 (09:00->09:30) vs v1 (09:15->09:30) vs direct 09:30.
    race_res = race_http(
        d,
        [
            (
                f"{d.path}/{v0}/reschedule",
                move_payload(d, 2, version=1, minute=30),
                0,
                str(uuid4()),
            ),
            (
                f"{d.path}/{v1}/reschedule",
                move_payload(d, 2, version=2, minute=30),
                1,
                str(uuid4()),
            ),
            (d.path, d.body(2, 4, 30), 2, str(uuid4())),
        ],
    )
    assert race_res[2].status_code == 409
    assert outcome(race_res[2]) in ("SESSION_FULL", "SLOT_TAKEN")
    assert Counter(map(outcome, race_res[:2])) == Counter([200, "SLOT_TAKEN"])

    v0_won = race_res[0].status_code == 200
    win_resp = race_res[0] if v0_won else race_res[1]
    win_old, lose_old = (v0, v1) if v0_won else (v1, v0)
    vacated_min, lose_ver = (0, 2) if v0_won else (15, 1)
    expected_source = "PHONE" if v0_won else "WALK_IN"
    succ_id = win_resp.json()["appointmentId"]
    assert win_resp.json()["previousAppointmentId"] == win_old
    assert win_resp.json()["status"] == "CONFIRMED" and win_resp.json()["version"] == 1

    with d.setup.connect() as c:
        d.scope(c)
        active = c.scalar(
            text("SELECT count(*) FROM booking_claims WHERE session_id=:s AND state='CONFIRMED'"),
            {"s": d.sessions[2]},
        )
        total = c.scalar(
            text("SELECT count(*) FROM booking_claims WHERE session_id=:s"),
            {"s": d.sessions[2]},
        )
        succ_row = c.execute(
            text(
                "SELECT status,version,source,previous_appointment_id "
                "FROM appointments WHERE id=:a"
            ),
            {"a": succ_id},
        ).one()
        assert active == 2 and total == 3
        assert (succ_row.status, succ_row.version, succ_row.source) == (
            "CONFIRMED",
            1,
            expected_source,
        )
        assert str(succ_row.previous_appointment_id) == win_old

    # Loser now sees the winner's vacated slot via replacementFor and moves into it at ceiling.
    rep_after = d.client.get(f"{avail_base}?replacementFor={lose_old}", headers=d.headers()).json()
    assert [datetime.fromisoformat(s) for s in rep_after["slotStarts"]] == [
        datetime.fromisoformat(slot_iso(d, 2, vacated_min))
    ]
    second_move = reschedule_visit(
        d, lose_old, move_payload(d, 2, version=lose_ver, minute=vacated_min)
    )
    assert second_move.status_code == 200


def test_r03_t06_t07_reschedule_replay_disconnect_and_scope(desk: Desk) -> None:
    d = desk
    create_key = str(uuid4())
    created = book(d, 4, 0, source="PHONE", key=create_key)
    orig_body = created.json()
    orig_id = orig_body["appointmentId"]

    # Mode, cutoff, and fee rejections cache domain receipts without mutating the source visit.
    assert outcome(reschedule_visit(d, orig_id, move_payload(d, 9, version=1))) == "INVALID_SLOT"
    assert (
        outcome(reschedule_visit(d, orig_id, move_payload(d, 9, version=1, minute=5)))
        == "INVALID_SLOT"
    )
    assert (
        outcome(
            reschedule_visit(
                d, orig_id, {**move_payload(d, 5, version=1), "slotStart": slot_iso(d, 5, 0)}
            )
        )
        == "INVALID_SLOT"
    )

    with d.setup.begin() as c:
        d.scope(c)
        c.execute(
            text(
                "UPDATE dated_sessions SET starts_at=now()-interval '2 hours',"
                "ends_at=now()-interval '1 hour' WHERE id=:s"
            ),
            {"s": d.sessions[14]},
        )
        c.execute(
            text(
                "UPDATE dated_sessions SET starts_at=now()-interval '5 minutes',"
                "ends_at=now()+interval '55 minutes' WHERE id=:s"
            ),
            {"s": d.sessions[15]},
        )
        past_slot = c.scalar(
            text(
                "UPDATE session_places SET slot_start=now()-interval '5 minutes',"
                "slot_end=now()+interval '10 minutes' WHERE session_id=:s AND ordinal=1 "
                "RETURNING slot_start"
            ),
            {"s": d.sessions[15]},
        )
    assert outcome(reschedule_visit(d, orig_id, move_payload(d, 14, version=1))) == "SESSION_ENDED"
    assert (
        outcome(
            reschedule_visit(
                d, orig_id, {**move_payload(d, 15, version=1), "slotStart": past_slot.isoformat()}
            )
        )
        == "SLOT_PAST"
    )

    fee_key = str(uuid4())
    with d.setup.begin() as c:
        d.scope(c)
        c.execute(text("UPDATE practitioner_engagements SET fee_paise=0 WHERE id=:e"), {"e": d.eng})
    try:
        stale = reschedule_visit(d, orig_id, move_payload(d, 5, version=1, fee=50000), key=fee_key)
        assert stale.status_code == 409 and outcome(stale) == "FEE_CHANGED"
        reused = reschedule_visit(d, orig_id, move_payload(d, 5, version=1, fee=0), key=fee_key)
        assert reused.status_code == 422 and outcome(reused) == "KEY_REUSED"
    finally:
        with d.setup.begin() as c:
            d.scope(c)
            c.execute(
                text("UPDATE practitioner_engagements SET fee_paise=50000 WHERE id=:e"),
                {"e": d.eng},
            )
    # Even after fee returns to 50000, fee_key replays its cached FEE_CHANGED rejection.
    assert (
        outcome(reschedule_visit(d, orig_id, move_payload(d, 5, version=1, fee=50000), key=fee_key))
        == "FEE_CHANGED"
    )

    # Simultaneous 8-way same-key burst commits once; replays preserve MoveResult & live header.
    move_key = str(uuid4())
    target_body = move_payload(d, 5, version=1)
    burst = race_http(d, [(f"{d.path}/{orig_id}/reschedule", target_body, 0, move_key)] * 8)
    assert set(map(outcome, burst)) <= {200, "IN_PROGRESS"}
    first_ok = next(r for r in burst if r.status_code == 200)
    moved_json = first_ok.json()
    succ_id = moved_json["appointmentId"]

    # Booking recovery on original create key returns 201 + X-Appointment-Status: RESCHEDULED.
    orig_replay = d.post({**d.body(4, 0), "source": "PHONE"}, create_key)
    assert orig_replay.status_code == 201 and orig_replay.json() == orig_body
    assert orig_replay.headers["X-Appointment-Status"] == "RESCHEDULED"

    # Check in successor -> move replay returns original CONFIRMED body + CHECKED_IN header.
    assert queue_command(d, 5, "CHECK_IN", succ_id).status_code == 200
    before_s4, before_s5 = d.counts(4), d.counts(5)
    replay_ci = reschedule_visit(d, orig_id, target_body, key=move_key)
    assert replay_ci.status_code == 200 and replay_ci.json() == moved_json
    assert replay_ci.headers["X-Appointment-Status"] == "CHECKED_IN"
    assert d.counts(4) == before_s4 and d.counts(5) == before_s5

    # Chain move successor -> third session; first move replay now projects RESCHEDULED header.
    chained = reschedule_visit(d, succ_id, move_payload(d, 6, version=2))
    assert chained.status_code == 200
    replay_rs = reschedule_visit(d, orig_id, target_body, key=move_key)
    assert replay_rs.status_code == 200 and replay_rs.json() == moved_json
    assert replay_rs.headers["X-Appointment-Status"] == "RESCHEDULED"

    # Fingerprint binds resource ID and body; CSRF/Origin/scope/revocation enforced before replay.
    other_visit = book(d, 4, 1).json()["appointmentId"]
    assert outcome(reschedule_visit(d, other_visit, target_body, key=move_key)) == "KEY_REUSED"
    assert (
        outcome(reschedule_visit(d, orig_id, move_payload(d, 6, version=1), key=move_key))
        == "KEY_REUSED"
    )
    for hdr in ("Origin", CSRF_HEADER_NAME):
        bad_headers = d.headers(key=move_key)
        del bad_headers[hdr]
        assert (
            d.client.post(
                f"{d.path}/{orig_id}/reschedule", json=target_body, headers=bad_headers
            ).status_code
            == 403
        )
    foreign_path = f"{d.path.replace(str(d.branch), str(uuid4()))}/{orig_id}/reschedule"
    assert d.post(target_body, move_key, path=foreign_path).status_code == 404

    with d.setup.begin() as c:
        d.scope(c)
        c.execute(
            text(
                "UPDATE branch_grants SET status='REVOKED' WHERE membership_id=("
                "SELECT id FROM memberships WHERE account_id=:a AND org_id=:o)"
            ),
            {"a": d.actors[0], "o": d.org},
        )
    try:
        assert reschedule_visit(d, orig_id, target_body, key=move_key).status_code == 401
    finally:
        with d.setup.begin() as c:
            d.scope(c)
            c.execute(
                text(
                    "UPDATE branch_grants SET status='ACTIVE' WHERE membership_id=("
                    "SELECT id FROM memberships WHERE account_id=:a AND org_id=:o)"
                ),
                {"a": d.actors[0], "o": d.org},
            )

    # T07: Transport disconnect immediately before and after commit during reschedule.
    for p_offset, src_idx, dst_idx, committed in ((10, 12, 13, False), (11, 16, 17, True)):
        src_v = book(d, src_idx, p_offset).json()["appointmentId"]
        dk = str(uuid4())
        req_body = move_payload(d, dst_idx, version=1)
        real_commit = d.engine.dialect.do_commit

        def disconnect(connection, commit_first=committed, do_commit=real_commit):
            if commit_first:
                do_commit(connection)
            connection.driver_connection.close()
            raise psycopg.OperationalError("test transport interruption")

        with patch.object(d.engine.dialect, "do_commit", disconnect):
            lost = reschedule_visit(d, src_v, req_body, key=dk)
        assert lost.status_code == 503 and outcome(lost) == "OUTCOME_UNKNOWN"
        recovered = reschedule_visit(d, src_v, req_body, key=dk)
        assert recovered.status_code == 200
        assert recovered.json()["previousAppointmentId"] == src_v
        assert d.counts(dst_idx)[:4] == (1, 2, 1, 1)


def test_i02_i03_t05_postgres_invariants_and_atomic_rollback(desk: Desk) -> None:
    d = desk
    # T05 / A15: Mid-transaction failure at each write leaves zero partial effects.
    src_v = book(d, 7, 0).json()["appointmentId"]
    assert queue_command(d, 7, "CHECK_IN", src_v).status_code == 200
    stages = [
        ("UPDATE", "booking_claims"),
        ("INSERT INTO", "booking_claims"),
        ("UPDATE", "last_serial"),
        ("INSERT INTO", "appointments"),
        ("INSERT INTO", "appointment_history"),
        ("INSERT INTO", "audit_events"),
        ("INSERT INTO", "operation_outbox"),
        ("INSERT INTO", "operation_receipts"),
    ]
    for parts in stages:
        before_src, before_dst = d.counts(7), d.counts(8)
        fault_key = str(uuid4())

        def fail(conn, cursor, statement, params, context, many, parts=parts):
            if all(p in statement for p in parts):
                cursor.execute("SELECT 1/0")

        event.listen(d.engine, "after_cursor_execute", fail)
        try:
            res = reschedule_visit(d, src_v, move_payload(d, 8, version=2), key=fault_key)
            assert res.status_code in (500, 503), f"{parts}: {res.text}"
        finally:
            event.remove(d.engine, "after_cursor_execute", fail)
        assert d.counts(7) == before_src and d.counts(8) == before_dst

    # C06: Serialization failure (40001) retries whole transaction cleanly once.
    attempts: list[int] = []

    def serialize(conn, cursor, statement, params, context, many):
        if "INSERT INTO" in statement and "operation_outbox" in statement:
            cursor.execute("SELECT txid_current()")
            attempts.append(cursor.fetchone()[0])
            if len(attempts) == 1:
                cursor.execute("DO $$ BEGIN RAISE serialization_failure; END $$")

    retry_key = str(uuid4())
    event.listen(d.engine, "after_cursor_execute", serialize)
    try:
        ok = reschedule_visit(d, src_v, move_payload(d, 8, version=2), key=retry_key)
    finally:
        event.remove(d.engine, "after_cursor_execute", serialize)
    assert ok.status_code == 200 and len(set(attempts)) == 2
    succ_v = ok.json()["appointmentId"]

    with d.setup.connect() as c:
        d.scope(c)
        assert (
            c.scalar(
                text(
                    "SELECT count(*) FROM operation_receipts "
                    "WHERE org_id=:o AND idempotency_key_digest=:k AND status_code=200"
                ),
                {"o": d.org, "k": sha256_hex(retry_key)},
            )
            == 1
        )
        hist = c.execute(
            text(
                "SELECT appointment_id,version,previous_status,status "
                "FROM appointment_history WHERE appointment_id IN (:s,:t) "
                "ORDER BY appointment_id,version"
            ),
            {"s": src_v, "t": succ_v},
        ).all()
        by_visit = {
            vid: [
                (r.version, r.previous_status, r.status)
                for r in hist
                if str(r.appointment_id) == vid
            ]
            for vid in (src_v, succ_v)
        }
        assert by_visit[src_v] == [
            (1, None, "CONFIRMED"),
            (2, "CONFIRMED", "CHECKED_IN"),
            (3, "CHECKED_IN", "RESCHEDULED"),
        ]
        assert by_visit[succ_v] == [(1, None, "CONFIRMED")]

    # S04 / I02 / I03: Direct checks on restricted runtime role (clinic_app via d.engine).
    with d.engine.connect() as c:
        # Fail-closed RLS without scope or with foreign branch scope.
        assert c.scalar(text("SELECT count(*) FROM appointments")) == 0
        d.scope(c)
        c.execute(text("SELECT set_config('app.booking_branch',:b,true)"), {"b": str(uuid4())})
        for tbl in ("appointments", "booking_claims", "appointment_history"):
            assert c.scalar(text(f"SELECT count(*) FROM {tbl}")) == 0
        c.rollback()

    # Destructive deletes and immutable column updates denied to clinic_app.
    for forbidden_sql in (
        "DELETE FROM appointments WHERE id=:v",
        "DELETE FROM appointment_history WHERE appointment_id=:v",
        "UPDATE appointments SET fee_paise=0 WHERE id=:v",
    ):
        with d.engine.connect() as c:
            d.scope(c)
            c.execute(text("SELECT set_config('app.booking_branch',:b,true)"), {"b": str(d.branch)})
            with pytest.raises(DBAPIError):
                c.execute(text(forbidden_sql), {"v": succ_v})
            c.rollback()

    # Deferred occupancy_claim rejects RESCHEDULED appointment with active CONFIRMED claim.
    with d.engine.connect() as c:
        d.scope(c)
        c.execute(text("SELECT set_config('app.booking_branch',:b,true)"), {"b": str(d.branch)})
        c.execute(
            text("UPDATE appointments SET status='RESCHEDULED',version=2 WHERE id=:v"),
            {"v": succ_v},
        )
        with pytest.raises(IntegrityError):
            c.commit()
        c.rollback()

    # Self-link and duplicate successor for the same previous_appointment_id rejected by DB.
    with d.setup.connect() as c:
        d.scope(c)
        free_place = c.scalar(
            text("SELECT id FROM session_places WHERE session_id=:s ORDER BY ordinal LIMIT 1"),
            {"s": d.sessions[19]},
        )

    self_id, self_claim = uuid4(), uuid4()
    with d.engine.connect() as c:
        d.scope(c)
        c.execute(text("SELECT set_config('app.booking_branch',:b,true)"), {"b": str(d.branch)})
        with pytest.raises(DBAPIError):
            c.execute(
                text(
                    "INSERT INTO booking_claims"
                    "(id,org_id,branch_id,patient_id,session_id,place_id,state) "
                    "VALUES(:c,:o,:b,:p,:s,:pl,'CONFIRMED')"
                ),
                {
                    "c": self_claim,
                    "o": d.org,
                    "b": d.branch,
                    "p": d.patients[90],
                    "s": d.sessions[19],
                    "pl": free_place,
                },
            )
            c.execute(
                text(
                    "INSERT INTO appointments"
                    "(id,org_id,branch_id,session_id,claim_id,source,fee_paise,"
                    "token_number,status,version,previous_appointment_id) "
                    "VALUES(:v,:o,:b,:s,:c,'WALK_IN',50000,1,'CONFIRMED',1,:v)"
                ),
                {
                    "v": self_id,
                    "o": d.org,
                    "b": d.branch,
                    "s": d.sessions[19],
                    "c": self_claim,
                },
            )
            c.commit()
        c.rollback()

    dup_succ, dup_claim = uuid4(), uuid4()
    with d.engine.connect() as c:
        d.scope(c)
        c.execute(text("SELECT set_config('app.booking_branch',:b,true)"), {"b": str(d.branch)})
        with pytest.raises(IntegrityError):
            c.execute(
                text(
                    "INSERT INTO booking_claims"
                    "(id,org_id,branch_id,patient_id,session_id,place_id,state) "
                    "VALUES(:c,:o,:b,:p,:s,:pl,'CONFIRMED')"
                ),
                {
                    "c": dup_claim,
                    "o": d.org,
                    "b": d.branch,
                    "p": d.patients[0],
                    "s": d.sessions[19],
                    "pl": free_place,
                },
            )
            c.execute(
                text(
                    "INSERT INTO appointments"
                    "(id,org_id,branch_id,session_id,claim_id,source,fee_paise,"
                    "token_number,status,version,previous_appointment_id) "
                    "VALUES(:v,:o,:b,:s,:c,'WALK_IN',50000,1,'CONFIRMED',1,:prev)"
                ),
                {
                    "v": dup_succ,
                    "o": d.org,
                    "b": d.branch,
                    "s": d.sessions[19],
                    "c": dup_claim,
                    "prev": src_v,
                },
            )
            c.commit()
        c.rollback()

    # Checked-in history constraint rejects non-LEFT_BEFORE_CALL cancellation reason.
    v_hist = book(d, 19, 91).json()["appointmentId"]
    assert queue_command(d, 19, "CHECK_IN", v_hist).status_code == 200
    with d.engine.connect() as c:
        d.scope(c)
        c.execute(text("SELECT set_config('app.booking_branch',:b,true)"), {"b": str(d.branch)})
        with pytest.raises(IntegrityError):
            c.execute(
                text(
                    "INSERT INTO appointment_history"
                    "(appointment_id,org_id,branch_id,actor_id,version,"
                    "previous_status,status,reason,operation_id) "
                    "VALUES(:a,:o,:b,:actor,3,'CHECKED_IN','CANCELLED','PATIENT_REQUEST',:op)"
                ),
                {
                    "a": v_hist,
                    "o": d.org,
                    "b": d.branch,
                    "actor": d.actors[0],
                    "op": uuid4(),
                },
            )
            c.commit()
        c.rollback()
