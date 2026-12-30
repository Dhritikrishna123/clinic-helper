"""Real loopback HTTP and independent restricted PostgreSQL sessions, P04."""

import asyncio
import os
import socket
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, time, timedelta
from threading import Barrier, Thread
from time import monotonic, sleep
from unittest.mock import patch
from uuid import uuid4

import httpx
import psycopg
import pytest
import uvicorn
from scripts.seed_demo import TZ, _insert_session_with_places
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session

from app.infrastructure.database import get_db_session
from app.main import create_app
from app.modules.identity.security import CSRF_HEADER_NAME, SESSION_COOKIE_NAME, sha256_hex
from tests.security.test_m1_01_provisioning import ORIGIN, _db_urls, _make_session

pytestmark = pytest.mark.integration


class Desk:
    def __init__(self):
        url, admin = _db_urls()
        assert admin.endswith("/clinic_test") and url.endswith("/clinic_test")
        self.setup = create_engine(admin)
        self.engine = create_engine(
            url, pool_size=10, max_overflow=0, pool_timeout=1.2, hide_parameters=True
        )
        self.org, self.branch, self.prac, self.eng = [uuid4() for _ in range(4)]
        self.patients = [uuid4() for _ in range(100)]
        self.actors = [uuid4() for _ in range(4)]
        self.sessions = []
        self.logins = []
        self.start = datetime.now(TZ).date() + timedelta(days=5)
        self.base = f"/api/v1/organizations/{self.org}/branches/{self.branch}"
        self.path = self.base + "/appointments"

    def scope(self, c):
        c.execute(text("SELECT set_config('app.org_id',:o,true)"), {"o": str(self.org)})

    def seed(self):
        p = dict(o=self.org, b=self.branch, e=self.eng, d=self.prac)
        with self.setup.begin() as c:
            self.scope(c)
            c.execute(
                text("""
                INSERT INTO organizations(id,display_name,timezone,appointments_enabled)
                VALUES(:o,'Race test','Asia/Kolkata',true)
            """),
                p,
            )
            c.execute(
                text("""
                INSERT INTO branches(id,org_id,code,display_name) VALUES(:b,:o,'T','Test')
            """),
                p,
            )
            c.execute(
                text("""
                INSERT INTO practitioners(id,display_name,registration_authority,
                    registration_number,verification_status)
                VALUES(:d,'Test Doctor','Fixture',:reg,'VERIFIED')
            """),
                {**p, "reg": str(self.prac)},
            )
            c.execute(
                text("""
                INSERT INTO practitioner_engagements(id,org_id,practitioner_id,fee_paise,
                    default_mode,status,version) VALUES(:e,:o,:d,50000,'TOKEN','ACTIVE',1)
            """),
                p,
            )
            c.execute(
                text("""
                INSERT INTO engagement_branch_assignments(id,org_id,engagement_id,branch_id)
                VALUES(gen_random_uuid(),:o,:e,:b)
            """),
                p,
            )
            for i, actor in enumerate(self.actors):
                params = {
                    **p,
                    "a": actor,
                    "sub": str(actor),
                    "m": uuid4(),
                    "role": ["RECEPTION", "RECEPTION", "OWNER", "DOCTOR"][i],
                }
                c.execute(
                    text("INSERT INTO accounts(id,issuer,subject) VALUES(:a,'test',:sub)"), params
                )
                c.execute(
                    text("""
                    INSERT INTO memberships(id,org_id,account_id) VALUES(:m,:o,:a)
                """),
                    params,
                )
                c.execute(
                    text("""
                    INSERT INTO branch_grants(id,org_id,branch_id,membership_id,role)
                    VALUES(gen_random_uuid(),:o,:b,:m,:role)
                """),
                    params,
                )
                self.logins.append(
                    _make_session(
                        c,
                        acct_id=actor,
                        realm="clinic",
                        org_id=self.org,
                        branch_id=self.branch,
                        mfa_strength="phishing_resistant" if i == 2 else "standard",
                    )
                )
            c.execute(
                text("""
                INSERT INTO patients(id,org_id,branch_id,local_ref,display_name,no_phone_reason)
                VALUES(:id,:o,:b,:ref,'Synthetic','Test')
            """),
                [
                    dict(id=patient, o=self.org, b=self.branch, ref=f"PT-{i:06d}")
                    for i, patient in enumerate(self.patients)
                ],
            )
            for i, (mode, capacity) in enumerate(
                [
                    ("TOKEN", 1),
                    ("SLOT", 3),
                    ("SLOT", 3),
                    ("TOKEN", 3),
                    ("TOKEN", 3),
                    ("TOKEN", 3),
                    ("TOKEN", 3),
                    ("TOKEN", 30),
                    ("TOKEN", 10),
                    ("SLOT", 3),
                    ("TOKEN", 3),
                    ("TOKEN", 3),
                    ("TOKEN", 3),
                    ("TOKEN", 3),
                    ("TOKEN", 1),
                    ("SLOT", 3),
                    ("TOKEN", 3),
                    ("TOKEN", 3),
                    ("TOKEN", 4),
                    ("TOKEN", 3),
                ]
            ):
                self.sessions.append(
                    _insert_session_with_places(
                        c,
                        key=f"{self.org}:{i}",
                        org_id=self.org,
                        branch_id=self.branch,
                        engagement_id=self.eng,
                        practitioner_id=self.prac,
                        template_id=None,
                        service_day=self.start + timedelta(days=i),
                        start_t=time(9),
                        end_t=time(10),
                        break_pair=None,
                        mode=mode,
                        capacity=capacity,
                        slot_minutes=15 if mode == "SLOT" else None,
                    )
                )

    def cleanup(self):
        with self.setup.begin() as c:
            self.scope(c)
            params = {"o": self.org, "actors": self.actors, "d": self.prac}
            for table in (
                "payment_events",
                "payment_policy",
                "operation_outbox",
                "appointment_history",
                "appointments",
                "booking_claims",
                "session_places",
                "practitioner_leaves",
                "dated_sessions",
                "patients",
                "engagement_branch_assignments",
                "practitioner_engagements",
                "branch_grants",
                "memberships",
            ):
                c.execute(text(f"DELETE FROM {table} WHERE org_id=:o"), params)
            for table in ("operation_receipts", "audit_events"):
                c.execute(text(f"DELETE FROM {table} WHERE actor_account_id=ANY(:actors)"), params)
            c.execute(text("DELETE FROM login_sessions WHERE account_id=ANY(:actors)"), params)
            c.execute(text("DELETE FROM practitioners WHERE id=:d"), params)
            c.execute(text("DELETE FROM branches WHERE org_id=:o"), params)
            c.execute(text("DELETE FROM organizations WHERE id=:o"), params)
            c.execute(text("DELETE FROM accounts WHERE id=ANY(:actors)"), params)
        self.setup.dispose()
        self.engine.dispose()

    def headers(self, actor=0, key=None):
        _, cookie, csrf = self.logins[actor]
        return {
            "Origin": ORIGIN,
            "Cookie": f"{SESSION_COOKIE_NAME}={cookie}",
            CSRF_HEADER_NAME: csrf,
            "Idempotency-Key": key or str(uuid4()),
        }

    def body(self, i, patient=0, minute=None):
        body = dict(
            sessionId=str(self.sessions[i]),
            patientId=str(self.patients[patient]),
            source="WALK_IN",
            expectedFeePaise=50000,
        )
        if minute is not None:
            stamp = datetime.combine(self.start + timedelta(days=i), time(9, minute), TZ)
            body.update(slotStart=stamp.isoformat())
        return body

    def post(self, body, key=None, actor=0, path=None):
        return self.client.post(path or self.path, json=body, headers=self.headers(actor, key))

    def race(self, jobs):
        async def launch():
            async with httpx.AsyncClient(base_url=self.url, timeout=12, trust_env=False) as client:
                gate = asyncio.Event()

                async def send(body, actor, key):
                    await gate.wait()
                    return await client.post(self.path, json=body, headers=self.headers(actor, key))

                tasks = [asyncio.create_task(send(*job)) for job in jobs]
                await asyncio.sleep(0)
                gate.set()
                return await asyncio.gather(*tasks)

        return asyncio.run(launch())

    def counts(self, i):
        with self.setup.connect() as c:
            self.scope(c)
            return tuple(
                c.execute(
                    text("""
                SELECT last_serial,availability_revision,
                (SELECT count(*) FROM booking_claims WHERE session_id=:s),
                (SELECT count(*) FROM appointments WHERE session_id=:s),
                (SELECT count(*) FROM appointment_history h JOIN appointments a
                  ON a.id=h.appointment_id WHERE a.session_id=:s),
                (SELECT count(*) FROM operation_outbox e JOIN appointments a
                  ON a.id=e.aggregate_id WHERE a.session_id=:s),
                (SELECT count(*) FROM audit_events e JOIN appointments a
                  ON a.id::text=e.object_id WHERE a.session_id=:s AND e.outcome='ALLOWED'),
                (SELECT count(*) FROM operation_receipts r JOIN appointment_history h
                  ON r.id=h.operation_id JOIN appointments a ON a.id=h.appointment_id
                  WHERE a.session_id=:s)
                FROM dated_sessions WHERE id=:s
            """),
                    {"s": self.sessions[i]},
                ).one()
            )


@pytest.fixture(scope="module")
def desk():
    yield from serve_desk()


@pytest.fixture
def queue_desk():
    yield from serve_desk()


def serve_desk():
    d = Desk()
    d.seed()
    app = create_app()

    @app.middleware("http")
    async def timing(request, call_next):
        response = await call_next(request)
        started = request.state.deadline - 5
        response.headers["X-Test-Elapsed"] = str(monotonic() - started)
        return response

    def session():
        with Session(d.engine) as db:
            yield db

    app.dependency_overrides[get_db_session] = session
    sock = socket.socket()
    sock.bind(("127.0.0.1", 0))
    d.url = f"http://127.0.0.1:{sock.getsockname()[1]}"
    server = uvicorn.Server(
        uvicorn.Config(app, access_log=False, log_level="critical", lifespan="off", ws="none")
    )
    thread = Thread(target=server.run, kwargs={"sockets": [sock]}, daemon=True)
    thread.start()
    try:
        for _ in range(200):
            if server.started:
                break
            sleep(0.025)
        assert server.started
        with httpx.Client(base_url=d.url, timeout=10, trust_env=False) as d.client:
            yield d
    finally:
        server.should_exit = True
        thread.join(8)
        sock.close()
        d.cleanup()


def outcome(response):
    if response.status_code in (200, 201):
        return response.status_code
    return response.json()["error"]["code"]


@pytest.mark.parametrize("index,minute,loser", [(0, None, "SESSION_FULL"), (1, 0, "SLOT_TAKEN")])
def test_t01_last_place(desk, index, minute, loser):
    d = desk
    before = monotonic()
    jobs = [(d.body(index, i, minute), i % 2, str(uuid4())) for i in range(100)]
    responses = d.race(jobs)
    results = Counter(map(outcome, responses))
    longest = max(float(r.headers["X-Test-Elapsed"]) for r in responses)
    print(
        "T01",
        loser,
        results,
        "batch",
        round(monotonic() - before, 2),
        "max API seconds",
        round(longest, 3),
    )
    assert longest < 5
    assert results[201] == 1 and results[loser] > 0
    assert set(results) <= {201, loser, "RESOURCE_BUSY"}
    if results["RESOURCE_BUSY"]:
        sleep(1)
    for resp, (body, actor, key) in zip(responses, jobs, strict=True):
        if outcome(resp) == "RESOURCE_BUSY":
            assert resp.status_code == 503 and resp.headers["Retry-After"] == "1"
            assert outcome(d.post(body, key, actor)) == loser
        if outcome(resp) == loser:
            assert resp.status_code == 409
    with d.setup.connect() as c:
        receipts = c.scalar(
            text("""
            SELECT count(*) FROM operation_receipts
            WHERE org_id=:o AND operation='appointment.create'
              AND idempotency_key_digest=ANY(:keys)
        """),
            {"o": d.org, "keys": [sha256_hex(job[2]) for job in jobs]},
        )
        assert receipts == 100
    assert d.counts(index) == (int(index == 0), 2, 1, 1, 1, 1, 1, 1)
    avail = d.client.get(
        d.base + f"/sessions/{d.sessions[index]}/availability", headers=d.headers()
    ).json()
    assert avail["remainingCapacity"] == (2 if index else 0)
    assert len(avail["slotStarts"]) == (2 if index else 0)
    day = (d.start + timedelta(days=index)).isoformat()
    listing = d.client.get(d.base + "/desk?day=" + day, headers=d.headers()).json()
    assert listing["sessions"][0]["remainingCapacity"] == avail["remainingCapacity"]


def test_b01_booking_quote_visibility(desk):
    d = desk
    with d.setup.begin() as c:
        d.scope(c)
        c.execute(
            text("UPDATE practitioners SET linked_account_id=:a WHERE id=:d"),
            {"a": d.actors[3], "d": d.prac},
        )
    path = d.base + f"/sessions/{d.sessions[11]}/availability"
    reception = d.client.get(path, headers=d.headers())
    assert reception.status_code == 200
    assert reception.json()["feePaise"] == 50000
    doctor = d.client.get(path, headers=d.headers(actor=3))
    assert doctor.status_code == 200
    assert "feePaise" not in doctor.json()


def test_a07_duplicate_patient(desk):
    d = desk
    responses = d.race([(d.body(2, 0, 0), 0, None), (d.body(2, 0, 15), 1, None)])
    assert Counter(map(outcome, responses)) == Counter([201, "DUPLICATE_VISIT"])
    assert d.counts(2) == (0, 2, 1, 1, 1, 1, 1, 1)


def test_a09_t22_replacement_and_conflict_replay(desk):
    d = desk
    keys = [str(uuid4()) for _ in range(3)]
    original = [d.post(d.body(3, i), keys[i]).json() for i in range(3)]
    assert [x["tokenNumber"] for x in original] == [1, 2, 3]
    key = str(uuid4())
    draft = d.body(3, 3)
    assert outcome(d.post(draft, key)) == "SESSION_FULL"
    target = d.path + "/" + original[1]["appointmentId"] + "/transitions"
    cancel = {"targetStatus": "CANCELLED", "reason": "PATIENT_REQUEST", "expectedVersion": 1}
    cancel_key = str(uuid4())
    cancelled = d.post(cancel, cancel_key, path=target)
    assert cancelled.status_code == 200, cancelled.text
    # B07. A lost create response is recovered only after someone cancelled.
    before = d.counts(3)
    replay = d.post(d.body(3, 1), keys[1])
    assert replay.status_code == 201 and replay.json() == original[1]
    assert replay.headers["X-Appointment-Status"] == "CANCELLED"
    assert d.counts(3) == before
    assert outcome(d.post(draft, key)) == "SESSION_FULL"
    lookup = d.post(
        {"operation": "appointment.create", "key": key}, path=d.base + "/operations/lookup"
    )
    assert lookup.json() == {"code": "SESSION_FULL", "statusCode": 409}
    replacement = d.post(draft)
    assert replacement.json()["tokenNumber"] == 4
    assert d.post(cancel, cancel_key, path=target).json() == cancelled.json()
    assert outcome(d.post(cancel, path=target)) == "VERSION_CONFLICT"
    assert outcome(d.post({**cancel, "expectedVersion": 2}, path=target)) == "INVALID_TRANSITION"
    assert outcome(d.post(d.body(3, 4))) == "SESSION_FULL"
    assert d.counts(3) == (4, 6, 4, 4, 5, 5, 5, 5)
    with d.setup.connect() as c:
        d.scope(c)
        rows = c.execute(
            text("""
            SELECT a.token_number,c.state,c.place_id FROM booking_claims c
            JOIN appointments a ON a.claim_id=c.id WHERE a.session_id=:s ORDER BY a.token_number
        """),
            {"s": d.sessions[3]},
        ).all()
        assert rows[1].place_id == rows[3].place_id
        assert [r.state for r in rows] == ["CONFIRMED", "CANCELLED", "CONFIRMED", "CONFIRMED"]


def test_a08_t06_t07_recovery(desk):
    d = desk
    key = str(uuid4())
    body = d.body(4)
    replies = d.race([(body, 0, key)] * 8)
    assert set(map(outcome, replies)) <= {201, "IN_PROGRESS"}
    success = next(r.json() for r in replies if r.status_code == 201)
    assert d.post(body, key).json() == success
    assert outcome(d.post({**body, "source": "PHONE"}, key)) == "KEY_REUSED"
    lookup = {"operation": "appointment.create", "key": key}
    path = d.base + "/operations/lookup"
    receipt = d.post(lookup, path=path)
    assert d.post(body, key).headers["X-Appointment-Status"] == "CONFIRMED"
    assert receipt.json() == dict(
        appointmentId=success["appointmentId"], version=1, status="CONFIRMED", statusCode=201
    )
    assert d.post(lookup, actor=1, path=path).status_code == 404
    assert d.post(body, actor=3).status_code == 403
    assert d.post(body, path=d.path.replace(str(d.branch), str(uuid4()))).status_code == 404
    for header in ("Origin", CSRF_HEADER_NAME):
        headers = d.headers(key=key)
        del headers[header]
        assert d.client.post(d.path, json=body, headers=headers).status_code == 403
    assert d.counts(4) == (1, 2, 1, 1, 1, 1, 1, 1)
    with d.setup.begin() as c:
        d.scope(c)
        c.execute(
            text("""
          UPDATE branch_grants SET status='REVOKED' WHERE membership_id=(
           SELECT id FROM memberships WHERE account_id=:a AND org_id=:o)
        """),
            {"a": d.actors[0], "o": d.org},
        )
    try:
        assert d.post(body, key).status_code == 401
        assert d.post(lookup, path=path).status_code == 401
    finally:
        with d.setup.begin() as c:
            d.scope(c)
            c.execute(
                text("""
              UPDATE branch_grants SET status='ACTIVE' WHERE membership_id=(
               SELECT id FROM memberships WHERE account_id=:a AND org_id=:o)
            """),
                {"a": d.actors[0], "o": d.org},
            )


def test_t03_deadlock_real_transactions(desk):
    d = desk
    rendezvous = Barrier(2, timeout=3)
    locks = [uuid4().int >> 65, uuid4().int >> 65]
    attempts = []
    states = []

    def cycle(conn, cursor, statement, params, context, many):
        if "INSERT INTO booking_claims" not in statement:
            return
        cursor.execute("SELECT txid_current()")
        attempts.append(cursor.fetchone()[0])
        if len(attempts) > 2:
            return
        side = 0 if str(params["s"]) == str(d.sessions[5]) else 1
        cursor.execute("SELECT pg_advisory_xact_lock(%s)", (locks[side],))
        rendezvous.wait()
        try:
            cursor.execute("SELECT pg_advisory_xact_lock(%s)", (locks[1 - side],))
        except Exception as exc:
            states.append(exc.sqlstate)
            raise

    event.listen(d.engine, "after_cursor_execute", cycle)
    try:
        responses = d.race([(d.body(5), 0, None), (d.body(6), 1, None)])
    finally:
        event.remove(d.engine, "after_cursor_execute", cycle)
    print(
        "T03 cycle", states, "attempts", len(attempts), "HTTP", [r.status_code for r in responses]
    )
    assert all(r.status_code == 201 for r in responses)
    assert states and set(states) <= {"40P01", "55P03"}
    if os.getenv("BOOKING_DEADLOCK") == "1":
        assert "40P01" in states
    assert len(set(attempts)) == len(attempts) == 2 + len(states)
    assert d.counts(5) == d.counts(6) == (1, 2, 1, 1, 1, 1, 1, 1)


def test_t05_faults_and_serialization(desk):
    d = desk
    injections = [
        "INSERT INTO booking_claims",
        "SET last_serial=",
        "INSERT INTO appointments",
        "INSERT INTO appointment_history",
        "INSERT INTO audit_events",
        "INSERT INTO operation_outbox",
        "INSERT INTO operation_receipts",
    ]
    for index, marker in enumerate(injections):
        before = d.counts(7)
        key = str(uuid4())
        body = d.body(7, index)

        def fail(conn, cursor, statement, params, context, many, marker=marker):
            if marker in statement:
                cursor.execute("SELECT 1/0")

        event.listen(d.engine, "after_cursor_execute", fail)
        try:
            result = d.post(body, key)
            assert result.status_code in (500, 503), result.text
        finally:
            event.remove(d.engine, "after_cursor_execute", fail)
        assert before == d.counts(7)
        result = d.post(body, key)
        assert result.status_code == 201 and result.json()["tokenNumber"] == index + 1
        assert d.counts(7) == (index + 1, index + 2, *([index + 1] * 6))

    attempts = []

    def serialize(conn, cursor, statement, params, context, many):
        if "INSERT INTO operation_outbox" in statement:
            cursor.execute("SELECT txid_current()")
            attempts.append(cursor.fetchone()[0])
            if len(attempts) == 1:
                cursor.execute("DO $$ BEGIN RAISE serialization_failure; END $$")

    event.listen(d.engine, "after_cursor_execute", serialize)
    try:
        result = d.post(d.body(7, 20))
    finally:
        event.remove(d.engine, "after_cursor_execute", serialize)
    assert result.status_code == 201 and len(set(attempts)) == 2
    assert d.counts(7) == (8, 9, 8, 8, 8, 8, 8, 8)
    print("T05 rollback points", len(injections), "T03 serialization attempts", len(attempts))


def test_t04_lock_and_pool(desk):
    d = desk
    with d.setup.begin() as c:
        d.scope(c)
        c.execute(
            text("SELECT id FROM dated_sessions WHERE id=:s FOR UPDATE"), {"s": d.sessions[8]}
        )
        start = monotonic()
        result = d.post(d.body(8))
        elapsed = monotonic() - start
        assert outcome(result) == "RESOURCE_BUSY" and result.headers["Retry-After"] == "1"
        assert elapsed < 5 and d.counts(8) == (0, 1, 0, 0, 0, 0, 0, 0)
        assert d.engine.pool.checkedout() == 0
        assert not c.scalar(
            text("""
          SELECT count(*) FROM pg_locks
          WHERE NOT granted AND relation='dated_sessions'::regclass
        """)
        )
    connections = [d.engine.connect() for _ in range(10)]
    try:
        start = monotonic()
        result = d.post(d.body(8))
        pooled = monotonic() - start
        assert result.status_code == 503 and outcome(result) == "RESOURCE_BUSY" and pooled < 5
    finally:
        for conn in connections:
            conn.close()
    assert d.post(d.body(8)).status_code == 201
    print("T04 lock / pool seconds", round(elapsed, 2), round(pooled, 2))


def test_a09_fee_and_mode(desk):
    d = desk
    assert outcome(d.post(d.body(9))) == "INVALID_SLOT"
    assert outcome(d.post(d.body(9, 0, 5))) == "INVALID_SLOT"
    assert outcome(d.post(d.body(10, 0, 0))) == "INVALID_SLOT"
    body = d.body(9, 0, 0)
    with d.setup.begin() as c:
        d.scope(c)
        c.execute(text("UPDATE practitioner_engagements SET fee_paise=0 WHERE id=:e"), {"e": d.eng})
    try:
        key = str(uuid4())
        assert outcome(d.post(body, key)) == "FEE_CHANGED"
        assert outcome(d.post({**body, "expectedFeePaise": 0}, key)) == "KEY_REUSED"
        response = d.post({**body, "expectedFeePaise": 0}, actor=2)
        assert response.status_code == 201 and response.json()["feePaise"] == 0
    finally:
        with d.setup.begin() as c:
            d.scope(c)
            c.execute(
                text("UPDATE practitioner_engagements SET fee_paise=50000 WHERE id=:e"),
                {"e": d.eng},
            )


def test_t04_pause_wins_and_scoped_reads(desk):
    d = desk
    # Pause while the HTTP request waits. Synchronize on an actual blocked database backend.
    with ThreadPoolExecutor(max_workers=1) as pool:
        with d.setup.begin() as c:
            d.scope(c)
            c.execute(
                text("""
                UPDATE dated_sessions SET status='PAUSED' WHERE id=:s
            """),
                {"s": d.sessions[10]},
            )
            work = pool.submit(d.post, d.body(10))
            for _ in range(100):
                if c.scalar(
                    text("""
                    SELECT EXISTS (SELECT 1 FROM pg_locks
                      WHERE NOT granted AND pg_backend_pid()=ANY(pg_blocking_pids(pid)))
                """)
                ):
                    break
                sleep(0.01)
            else:
                pytest.fail("Expected booking writer waiting on session lock")
        assert outcome(work.result()) == "SESSION_PAUSED"
    assert d.counts(10) == (0, 1, 0, 0, 0, 0, 0, 0)
    body = d.body(11)
    assert d.post(body).status_code == 201
    with d.engine.connect() as c:
        d.scope(c)
        for branch, expected in ((uuid4(), 0), (d.branch, 1)):
            c.execute(text("SELECT set_config('app.booking_branch',:b,true)"), {"b": str(branch)})
            for table in ("appointments", "booking_claims"):
                assert (
                    c.scalar(
                        text(f"SELECT count(*) FROM {table} WHERE session_id=:s"),
                        {"s": d.sessions[11]},
                    )
                    == expected
                )
    assert outcome(d.post({**body, "patientId": str(uuid4())})) == "NOT_FOUND"


@pytest.mark.parametrize("i,committed", [(12, False), (13, True)])
def test_t07_disconnect_at_commit(desk, i, committed):
    d = desk
    body = d.body(i)
    key = str(uuid4())
    commit = d.engine.dialect.do_commit

    def disconnect(connection):
        if committed:
            commit(connection)
        connection.driver_connection.close()
        raise psycopg.OperationalError("test transport interruption")

    with patch.object(d.engine.dialect, "do_commit", disconnect):
        lost = d.post(body, key)
    assert lost.status_code == 503 and outcome(lost) == "OUTCOME_UNKNOWN"
    receipt = d.post(
        {"operation": "appointment.create", "key": key}, path=d.base + "/operations/lookup"
    )
    assert receipt.status_code == (200 if committed else 404)
    resolved = d.post(body, key)
    assert resolved.status_code == 201
    if committed:
        assert resolved.json()["appointmentId"] == receipt.json()["appointmentId"]
    assert d.counts(i) == (1, 2, 1, 1, 1, 1, 1, 1)


def test_a07_cutoffs(desk):
    d = desk
    with d.setup.begin() as c:
        d.scope(c)
        c.execute(
            text("""
            UPDATE dated_sessions SET starts_at=now()-interval '2 hours',
              ends_at=now()-interval '1 hour' WHERE id=:s
        """),
            {"s": d.sessions[14]},
        )
        c.execute(
            text("""
            UPDATE dated_sessions SET starts_at=now()-interval '5 minutes',
              ends_at=now()+interval '55 minutes' WHERE id=:s
        """),
            {"s": d.sessions[15]},
        )
        starts = (
            c.execute(
                text("""
            UPDATE session_places SET slot_start=now()-interval '5 minutes'
              + (ordinal-1)*interval '15 minutes',
              slot_end=now()+interval '10 minutes'+(ordinal-1)*interval '15 minutes'
            WHERE session_id=:s RETURNING slot_start
        """),
                {"s": d.sessions[15]},
            )
            .scalars()
            .all()
        )
    assert outcome(d.post(d.body(14))) == "SESSION_ENDED"
    draft = {**d.body(15), "slotStart": min(starts).isoformat()}
    assert outcome(d.post(draft)) == "SLOT_PAST"
    assert d.post({**draft, "slotStart": max(starts).isoformat()}).status_code == 201


def test_t03_repeated_abort_stops(desk):
    d = desk
    attempts = []

    def abort(conn, cursor, statement, params, context, many):
        if "INSERT INTO audit_events" in statement:
            attempts.append(1)
            cursor.execute("DO $$ BEGIN RAISE serialization_failure; END $$")

    event.listen(d.engine, "after_cursor_execute", abort)
    try:
        result = d.post(d.body(16))
    finally:
        event.remove(d.engine, "after_cursor_execute", abort)
    assert result.status_code == 503 and outcome(result) == "RESOURCE_BUSY"
    assert len(attempts) == 3 and d.counts(16) == (0, 1, 0, 0, 0, 0, 0, 0)


def test_b08_scope_and_downgrade(desk):
    d = desk
    idx = 17
    key = str(uuid4())
    body = d.body(idx)
    lookup = {"operation": "appointment.create", "key": key}
    path = d.base + "/operations/lookup"
    quote = d.base + f"/sessions/{d.sessions[idx]}/availability"
    assert d.post(body, key).status_code == 201
    params = dict(o=d.org, b=d.branch, other=uuid4(), a=d.actors[0], doc=d.prac)

    def update(*statements):
        with d.setup.begin() as c:
            d.scope(c)
            for statement in statements:
                c.execute(text(statement), params)

    grant = """ WHERE branch_id=:b AND membership_id=(
        SELECT id FROM memberships WHERE account_id=:a AND org_id=:o)"""
    try:
        update(
            "INSERT INTO branches(id,org_id,code,display_name) VALUES(:other,:o,'ALT','Other')",
            """INSERT INTO branch_grants(id,org_id,branch_id,membership_id,role)
            SELECT gen_random_uuid(),:o,:other,id,'RECEPTION' FROM memberships
            WHERE account_id=:a AND org_id=:o""",
            "UPDATE login_sessions SET active_branch_id=:other WHERE account_id=:a",
        )
        assert d.client.get(quote, headers=d.headers()).status_code == 404
        assert d.post(body, key).status_code == 404
        assert d.post(lookup, path=path).status_code == 404
        update(
            "UPDATE login_sessions SET active_branch_id=:b WHERE account_id=:a",
            "UPDATE practitioners SET linked_account_id=:a WHERE id=:doc",
            "UPDATE branch_grants SET role='DOCTOR'" + grant,
        )
        response = d.client.get(quote, headers=d.headers())
        assert response.status_code == 200 and "feePaise" not in response.json()
        assert d.post(body, key).status_code == 403
        assert d.post(lookup, path=path).status_code == 403
    finally:
        update(
            "UPDATE login_sessions SET active_branch_id=:b WHERE account_id=:a",
            "UPDATE branch_grants SET role='RECEPTION'" + grant,
            "UPDATE practitioners SET linked_account_id=NULL WHERE id=:doc",
        )


def queue_command(d, i, action, visit=None, version=1, actor=0, key=None, delay=None, base=None):
    path = (base or d.base) + f"/sessions/{d.sessions[i]}/queue"
    payload = {"action": action, "expectedVersion": version}
    if visit:
        payload["appointmentId"] = visit
    if delay is not None:
        payload["delayMinutes"] = delay
    return d.post(payload, key, actor, path)


def test_q09_a10_a11(queue_desk):
    d = queue_desk
    path = d.base + f"/sessions/{d.sessions[18]}/queue"
    ids = [d.post(d.body(18, i)).json()["appointmentId"] for i in range(4)]

    def act(action, i, version=1, **kwargs):
        return queue_command(d, 18, action, ids[i], version, **kwargs)

    assert d.client.get(path, headers=d.headers(3)).status_code == 404
    with d.setup.begin() as c:
        d.scope(c)
        c.execute(
            text("UPDATE practitioners SET linked_account_id=:a WHERE id=:d"),
            {"a": d.actors[3], "d": d.prac},
        )
    for header in ("Origin", CSRF_HEADER_NAME):
        headers = d.headers()
        del headers[header]
        denied = d.client.post(
            path,
            headers=headers,
            json={"action": "CHECK_IN", "appointmentId": ids[0], "expectedVersion": 1},
        )
        assert denied.status_code == 403
    assert queue_command(d, 18, "DELAY", delay=1441).status_code == 422
    assert act("CHECK_IN", 0, actor=3).status_code == 403
    assert outcome(act("CALL_NEXT", 0)) == "INVALID_TRANSITION"
    assert outcome(act("NO_SHOW", 3)) == "TOO_EARLY"
    assert act("CHECK_IN", 2).status_code == 200
    key = str(uuid4())
    assert act("CHECK_IN", 1, key=key).status_code == 200
    assert act("CHECK_IN", 1, key=key).status_code == 200
    assert outcome(act("CHECK_IN", 0, key=key)) == "KEY_REUSED"
    with d.setup.begin() as c:
        d.scope(c)
        assert (
            c.scalar(
                text("""SELECT count(*) FROM appointment_history
            WHERE appointment_id=:a AND status='CHECKED_IN'"""),
                {"a": ids[1]},
            )
            == 1
        )
        assert (
            c.scalar(
                text("""SELECT count(*) FROM operation_outbox
            WHERE aggregate_id=:a AND event_type='appointment.checked_in'"""),
                {"a": ids[1]},
            )
            == 1
        )
    assert outcome(act("CHECK_IN", 1)) == "VERSION_CONFLICT"
    assert outcome(act("CALL_NEXT", 2, 2)) == "QUEUE_CHANGED"
    assert act("CALL_NEXT", 1, 2, actor=3).status_code == 200
    assert act("CHECK_IN", 0).status_code == 200
    assert outcome(act("CALL_NEXT", 0, 2)) == "CONSULTATION_ACTIVE"
    assert act("COMPLETE", 1, 3, actor=3).status_code == 200
    assert act("CALL_NEXT", 0, 2).status_code == 200
    assert queue_command(d, 18, "DELAY", delay=20, actor=3).status_code == 200
    assert outcome(queue_command(d, 18, "DELAY", delay=30)) == "VERSION_CONFLICT"
    with d.setup.begin() as c:
        d.scope(c)
        c.execute(
            text("""UPDATE dated_sessions SET starts_at=now()-interval '2 hours',
            ends_at=now()-interval '1 hour', status='PAUSED' WHERE id=:s"""),
            {"s": d.sessions[18]},
        )
    assert act("COMPLETE", 0, 3).status_code == 200
    assert outcome(act("CALL_NEXT", 2, 2)) == "SESSION_PAUSED"
    with d.setup.begin() as c:
        d.scope(c)
        c.execute(
            text("UPDATE dated_sessions SET status='OPEN' WHERE id=:s"), {"s": d.sessions[18]}
        )
    assert act("NO_SHOW", 3).status_code == 200
    view = d.client.get(path, headers=d.headers(3))
    assert view.status_code == 200 and "phone" not in view.text.lower() and "fee" not in view.text
    data = view.json()
    assert data["delayMinutes"] == 20
    day = (d.start + timedelta(days=18)).isoformat()
    for actor in (0, 3):
        schedule = d.client.get(d.base + "/desk?day=" + day, headers=d.headers(actor))
        assert schedule.status_code == 200
        row = next(s for s in schedule.json()["sessions"] if s["sessionId"] == str(d.sessions[18]))
        assert row["delayMinutes"] == 20 and "feePaise" not in row
    assert [v["tokenNumber"] for v in data["items"]] == [1, 2, 3, 4]
    assert [v["status"] for v in data["items"]] == [
        "COMPLETED",
        "COMPLETED",
        "CHECKED_IN",
        "NO_SHOW",
    ]
    assert outcome(d.post(d.body(18, 5))) == "SESSION_ENDED"
    availability = d.client.get(path.replace("/queue", "/availability"), headers=d.headers())
    assert availability.json()["remainingCapacity"] == 0
    with d.engine.connect() as c:
        d.scope(c)
        c.execute(text("SELECT set_config('app.booking_branch',:b,true)"), {"b": str(d.branch)})
        assert (
            c.scalar(
                text(
                    "SELECT count(*) FROM booking_claims WHERE session_id=:s AND state='CONFIRMED'"
                ),
                {"s": d.sessions[18]},
            )
            == 4
        )


def test_q09_t15_competing_branches(queue_desk):
    d = queue_desk
    other, patient = uuid4(), uuid4()
    params = dict(o=d.org, b=other, p=patient, a=d.actors[1], e=d.eng)
    with d.setup.begin() as c:
        d.scope(c)
        for sql in [
            "INSERT INTO branches(id,org_id,code,display_name) VALUES(:b,:o,'SECOND','Second')",
            """INSERT INTO branch_grants(id,org_id,branch_id,membership_id,role)
            SELECT gen_random_uuid(),:o,:b,id,'RECEPTION' FROM memberships
            WHERE account_id=:a AND org_id=:o""",
            """INSERT INTO engagement_branch_assignments(id,org_id,engagement_id,branch_id)
            VALUES(gen_random_uuid(),:o,:e,:b)""",
            """INSERT INTO patients(id,org_id,branch_id,local_ref,display_name,no_phone_reason)
            VALUES(:p,:o,:b,'PT-X','Private other','Test')""",
            "UPDATE login_sessions SET active_branch_id=:b WHERE account_id=:a",
        ]:
            c.execute(text(sql), params)
        second = _insert_session_with_places(
            c,
            key=str(other),
            org_id=d.org,
            branch_id=other,
            engagement_id=d.eng,
            practitioner_id=d.prac,
            template_id=None,
            service_day=d.start + timedelta(days=30),
            start_t=time(9),
            end_t=time(10),
            break_pair=None,
            mode="TOKEN",
            capacity=3,
            slot_minutes=None,
        )
    d.sessions.append(second)
    try:
        bases = [d.base, d.base.replace(str(d.branch), str(other))]
        ids = []
        for actor, base in enumerate(bases):
            draft = d.body(19 + actor)
            if actor:
                draft["patientId"] = str(patient)
            # Admission may refuse fixture setup on a loaded developer machine.
            # Keep the exact same key. The actual competing calls below get one attempt.
            key = str(uuid4())
            visit = d.post(draft, key, actor=actor, path=base + "/appointments")
            if visit.status_code == 503 and outcome(visit) == "RESOURCE_BUSY":
                sleep(1)
                visit = d.post(draft, key, actor=actor, path=base + "/appointments")
            assert visit.status_code == 201, visit.text
            ids.append(visit.json()["appointmentId"])
            assert (
                queue_command(
                    d, 19 + actor, "CHECK_IN", ids[actor], actor=actor, base=base
                ).status_code
                == 200
            )
        barrier = Barrier(2)

        def call(actor):
            barrier.wait(timeout=5)
            return queue_command(
                d, 19 + actor, "CALL_NEXT", ids[actor], 2, actor, base=bases[actor]
            )

        with ThreadPoolExecutor(max_workers=2) as pool:
            results = list(pool.map(call, [0, 1]))
        assert Counter(map(outcome, results)) == Counter([200, "CONSULTATION_ACTIVE"])
        for i, result in enumerate(results):
            assert str(d.branch) not in result.text and str(other) not in result.text
            assert ids[1 - i] not in result.text and "Private other" not in result.text
        with d.setup.begin() as c:
            d.scope(c)
            assert (
                c.scalar(
                    text("""SELECT count(*) FROM appointments
               WHERE active_practitioner=:d"""),
                    {"d": d.prac},
                )
                == 1
            )
        winner = next(i for i, r in enumerate(results) if r.status_code == 200)
        assert (
            queue_command(
                d, 19 + winner, "COMPLETE", ids[winner], 3, winner, base=bases[winner]
            ).status_code
            == 200
        )
    finally:
        d.sessions.pop()
        with d.setup.begin() as c:
            d.scope(c)
            c.execute(
                text("UPDATE login_sessions SET active_branch_id=:b WHERE account_id=:a"),
                {"b": d.branch, "a": d.actors[1]},
            )
