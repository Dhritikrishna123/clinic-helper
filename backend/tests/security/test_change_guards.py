"""R02/R04: real HTTP on loopback, including contention after source release."""

import os
from concurrent.futures import ThreadPoolExecutor
from threading import Barrier
from uuid import uuid4

import pytest
from sqlalchemy import event, text

from tests.security.test_reservations import outcome, queue_command, serve_desk

pytestmark = pytest.mark.integration


@pytest.fixture
def changes():
    yield from serve_desk()


def session(d, index, status, version, actor=2, key=None):
    return d.client.patch(
        d.base + f"/sessions/{d.sessions[index]}",
        json={"expectedVersion": version, "status": status},
        headers=d.headers(actor, key),
    )


def test_disrupted_session(changes):
    d = changes
    key = str(uuid4())
    paused = session(d, 3, "PAUSED", 1, key=key)
    assert paused.status_code == 200
    with d.setup.begin() as c:
        d.scope(c)
        c.execute(
            text("""INSERT INTO practitioner_leaves
            (id,org_id,branch_id,practitioner_id,starts_at,ends_at,reason)
            SELECT gen_random_uuid(),org_id,branch_id,practitioner_id,starts_at,ends_at,'Test'
            FROM dated_sessions WHERE id=:s"""),
            {"s": d.sessions[3]},
        )
    assert outcome(session(d, 3, "OPEN", 2)) == "PRACTITIONER_UNAVAILABLE"
    with d.setup.begin() as c:
        d.scope(c)
        c.execute(
            text("UPDATE practitioner_engagements SET status='INACTIVE' WHERE id=:e"), {"e": d.eng}
        )
    assert session(d, 3, "PAUSED", 1, key=key).json() == paused.json()
    assert session(d, 3, "OPEN", 2).status_code == 404
    assert session(d, 3, "CLOSED", 2).status_code == 200


def test_r02_a13_t08(changes):
    d = changes
    assert session(d, 3, "PAUSED", 1, 0).status_code == 403
    bad = d.headers(2)
    del bad["Origin"]
    path = d.base + f"/sessions/{d.sessions[3]}"
    assert (
        d.client.patch(
            path, headers=bad, json={"expectedVersion": 1, "status": "PAUSED"}
        ).status_code
        == 403
    )
    appointment = d.post(d.body(3)).json()["appointmentId"]
    gate = Barrier(2, timeout=4)

    def enter(task):
        gate.wait()
        return task()

    key = str(uuid4())
    with ThreadPoolExecutor(max_workers=2) as pool:
        pause, book = list(
            pool.map(
                enter, [lambda: session(d, 3, "PAUSED", 1, key=key), lambda: d.post(d.body(3, 1))]
            )
        )
    assert pause.status_code == 200, pause.text
    assert session(d, 3, "PAUSED", 1, key=key).json() == pause.json()
    assert outcome(book) in (201, "SESSION_PAUSED")
    print("T08 pause vs booking:", outcome(pause), outcome(book))
    assert outcome(session(d, 3, "OPEN", 1)) == "VERSION_CONFLICT"
    assert outcome(d.post(d.body(3, 2))) == "SESSION_PAUSED"
    assert outcome(session(d, 3, "CLOSED", 2)) == "UNRESOLVED_VISITS"
    assert outcome(queue_command(d, 3, "CHECK_IN", appointment)) == "SESSION_PAUSED"
    assert session(d, 3, "OPEN", 2).status_code == 200
    assert queue_command(d, 3, "CHECK_IN", appointment).status_code == 200
    assert session(d, 3, "PAUSED", 3).status_code == 200
    cancel = dict(targetStatus="CANCELLED", expectedVersion=2, reason="LEFT_BEFORE_CALL")
    assert d.post(cancel, path=d.path + "/" + appointment + "/transitions").status_code == 200
    if book.status_code == 201:
        moved = d.post(
            dict(expectedVersion=1, sessionId=str(d.sessions[4]), expectedFeePaise=50000),
            path=d.path + "/" + book.json()["appointmentId"] + "/reschedule",
        )
        assert moved.status_code == 200, moved.text
    assert session(d, 3, "CLOSED", 4).status_code == 200
    assert outcome(session(d, 3, "OPEN", 5)) == "SESSION_CLOSED"
    assert outcome(d.post(d.body(3, 2))) == "SESSION_CLOSED"


def test_r04_t03_after_release(changes):
    d = changes
    visits = [d.post(d.body(i)).json()["appointmentId"] for i in (3, 5)]
    jobs = [
        (
            d.path + "/" + visits[0] + "/reschedule",
            dict(sessionId=str(d.sessions[4]), expectedVersion=1, expectedFeePaise=50000),
        ),
        (
            d.path + "/" + visits[1] + "/transitions",
            dict(targetStatus="CANCELLED", reason="PATIENT_REQUEST", expectedVersion=1),
        ),
    ]
    keys = [str(uuid4()), str(uuid4())]

    def write(i):
        path, body = jobs[i]
        return d.post(body, key=keys[i], actor=i, path=path)

    locks = [uuid4().int >> 65, uuid4().int >> 65]
    gate = Barrier(2, timeout=3)
    attempts = []
    states = []

    def cycle(conn, cursor, statement, params, context, many):
        if "UPDATE appointments SET status=" not in statement:
            return
        # A separate cursor preserves the application UPDATE RETURNING result.
        with cursor.connection.cursor() as probe:
            probe.execute("SELECT txid_current()")
            attempts.append(probe.fetchone()[0])
            if len(attempts) > 2:
                return
            side = visits.index(str(params["visit"]))
            probe.execute("SELECT pg_advisory_xact_lock(%s)", (locks[side],))
            gate.wait()
            try:
                probe.execute("SELECT pg_advisory_xact_lock(%s)", (locks[1 - side],))
            except Exception as exc:
                states.append(exc.sqlstate)
                raise

    event.listen(d.engine, "after_cursor_execute", cycle)
    try:
        with ThreadPoolExecutor(max_workers=2) as pool:
            replies = list(pool.map(write, [0, 1]))
    finally:
        event.remove(d.engine, "after_cursor_execute", cycle)
    print(
        "R04 T03 move and cancellation",
        states,
        "attempts",
        len(attempts),
        "HTTP",
        [r.status_code for r in replies],
    )
    assert states and set(states) <= {"40P01", "55P03"}
    if os.getenv("BOOKING_DEADLOCK") == "1":
        assert "40P01" in states
    assert len(set(attempts)) == len(attempts) == 2 + len(states)
    for i, r in enumerate(replies):
        assert r.status_code == 200, r.text
        assert write(i).json() == r.json()
    with d.setup.begin() as c:
        d.scope(c)
        rows = c.execute(
            text("""SELECT a.id,a.status,a.previous_appointment_id,c.state
          FROM appointments a JOIN booking_claims c ON c.id=a.claim_id
          WHERE a.org_id=:o"""),
            {"o": d.org},
        ).all()
        assert len(rows) == 3
        assert {(str(r.id), r.status, str(r.previous_appointment_id), r.state) for r in rows} == {
            (visits[0], "RESCHEDULED", "None", "CANCELLED"),
            (visits[1], "CANCELLED", "None", "CANCELLED"),
            (replies[0].json()["appointmentId"], "CONFIRMED", visits[0], "CONFIRMED"),
        }
        for table in ("appointment_history", "operation_outbox"):
            assert (
                c.scalar(text(f"SELECT count(*) FROM {table} WHERE org_id=:o"), {"o": d.org}) == 5
            )
