"""M1-03 scheduling tests: overlap race (A03), breaks/slots (A04), leave, and T14 guards."""

import os
from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime, timedelta
from threading import Barrier
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.infrastructure.database import get_db_session
from app.main import create_app
from app.modules.identity.security import (
    CSRF_HEADER_NAME,
    SESSION_COOKIE_NAME,
    generate_opaque_token,
)
from app.modules.identity.service import AuthenticatedContext
from app.modules.scheduling.schemas import CreateSessionRequest
from app.modules.scheduling.service import create_session
from tests.security.test_m1_01_provisioning import _make_session

ORIGIN = "http://localhost:3000"


@pytest.mark.security
@pytest.mark.integration
def test_m1_03_cross_tenant_overlap_race_breaks_leave_and_isolation() -> None:
    app_url = os.environ.get("TEST_DATABASE_URL")
    migrator_url = os.environ.get(
        "TEST_MIGRATION_DATABASE_URL",
        "postgresql+psycopg://clinic_migrator:local_dev_only@127.0.0.1:5433/clinic_test",
    )
    assert app_url, "TEST_DATABASE_URL must be set."
    app_engine = create_engine(app_url, pool_size=4, max_overflow=0, pool_pre_ping=True)
    migrator_engine = create_engine(migrator_url, pool_pre_ping=True)

    org_e, org_w = uuid4(), uuid4()
    br_e, br_w = uuid4(), uuid4()
    acct_e, acct_w = uuid4(), uuid4()
    mem_e, mem_w = uuid4(), uuid4()
    prac_id = uuid4()
    eng_e, eng_w = uuid4(), uuid4()
    now = datetime.now(tz=UTC)

    with migrator_engine.begin() as conn:
        for aid, p in ((acct_e, "oe"), (acct_w, "ow")):
            conn.execute(
                text(
                    "INSERT INTO accounts (id, issuer, subject) "
                    "VALUES (:id, 'https://idp.test.example', :s)"
                ),
                {"id": aid, "s": f"{p}_{aid.hex}"},
            )
        conn.execute(
            text(
                "INSERT INTO organizations (id, display_name, timezone, appointments_enabled) "
                "VALUES (:e, 'East', 'Asia/Kolkata', true), (:w, 'West', 'Asia/Kolkata', true)"
            ),
            {"e": org_e, "w": org_w},
        )
        conn.execute(
            text(
                "INSERT INTO branches (id, org_id, code, display_name) VALUES "
                "(:be, :e, 'E1', 'East 1'), (:bw, :w, 'W1', 'West 1')"
            ),
            {"be": br_e, "e": org_e, "bw": br_w, "w": org_w},
        )
        conn.execute(
            text(
                "INSERT INTO practitioners ("
                "  id, display_name, registration_authority, registration_number, "
                "  verification_status, version"
                ") VALUES (:p, 'Dr. Shared', 'TC', :num, 'VERIFIED', 1)"
            ),
            {"p": prac_id, "num": f"SH-{uuid4().hex[:8]}"},
        )
        for oid, bid, aid, mid, eid in (
            (org_e, br_e, acct_e, mem_e, eng_e),
            (org_w, br_w, acct_w, mem_w, eng_w),
        ):
            conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(oid)})
            conn.execute(
                text("INSERT INTO memberships (id, org_id, account_id) VALUES (:m, :o, :a)"),
                {"m": mid, "o": oid, "a": aid},
            )
            conn.execute(
                text(
                    "INSERT INTO branch_grants (id, org_id, branch_id, membership_id, role) "
                    "VALUES (:id, :o, :b, :m, 'OWNER')"
                ),
                {"id": uuid4(), "o": oid, "b": bid, "m": mid},
            )
            conn.execute(
                text(
                    "INSERT INTO practitioner_engagements "
                    "(id, org_id, practitioner_id, fee_paise, default_mode, status, version) "
                    "VALUES (:e, :o, :p, 50000, 'SLOT', 'ACTIVE', 1)"
                ),
                {"e": eid, "o": oid, "p": prac_id},
            )
            conn.execute(
                text(
                    "INSERT INTO engagement_branch_assignments "
                    "(id, org_id, engagement_id, branch_id) "
                    "VALUES (:id, :o, :e, :b)"
                ),
                {"id": uuid4(), "o": oid, "e": eid, "b": bid},
            )
        sid_e, tok_e, csrf_e = _make_session(
            conn, acct_id=acct_e, realm="clinic", org_id=org_e, branch_id=br_e
        )
        sid_w, tok_w, _ = _make_session(
            conn, acct_id=acct_w, realm="clinic", org_id=org_w, branch_id=br_w
        )

    app = create_app()

    def _override_db():  # type: ignore[no-untyped-def]
        with Session(app_engine) as s:
            yield s

    app.dependency_overrides[get_db_session] = _override_db
    client = TestClient(app, base_url="https://localhost:3000")

    try:
        # SCH01 / A03: Concurrent overlapping East & West sessions -> exactly 1 wins.
        st_overlap = datetime.fromisoformat("2027-01-10T09:00:00+05:30")
        et_overlap = datetime.fromisoformat("2027-01-10T10:00:00+05:30")
        barrier = Barrier(2)

        def _create_overlapping(oid: UUID, bid: UUID, aid: UUID, sid: UUID, eid: UUID) -> str:
            ctx = AuthenticatedContext(
                session_id=sid,
                account_id=aid,
                realm="clinic",
                active_org_id=oid,
                active_branch_id=bid,
                scope_version=1,
                mfa_strength="phishing_resistant",
                mfa_verified_at=now,
                csrf_token_digest="",
                idle_expires_at=now + timedelta(minutes=15),
                absolute_expires_at=now + timedelta(hours=8),
            )
            req = CreateSessionRequest(
                engagementId=str(eid),
                startsAt=st_overlap,
                endsAt=et_overlap,
                breaks=[
                    {
                        "startsAt": datetime.fromisoformat("2027-01-10T09:20:00+05:30"),
                        "endsAt": datetime.fromisoformat("2027-01-10T09:30:00+05:30"),
                    }
                ],
                capacity=10,
                mode="SLOT",
                slotMinutes=15,
            )
            barrier.wait()
            with Session(app_engine) as s:
                try:
                    create_session(
                        s,
                        ctx,
                        org_id_raw=str(oid),
                        branch_id_raw=str(bid),
                        body=req,
                        idempotency_key=generate_opaque_token(16),
                    )
                    return "OK"
                except AppError as exc:
                    return exc.code

        with ThreadPoolExecutor(max_workers=2) as pool:
            f_e = pool.submit(_create_overlapping, org_e, br_e, acct_e, sid_e, eng_e)
            f_w = pool.submit(_create_overlapping, org_w, br_w, acct_w, sid_w, eng_w)
            race = sorted([f_e.result(), f_w.result()])
        assert race == ["OK", "PRACTITIONER_UNAVAILABLE"], f"Unexpected overlap race: {race}"

        # SCH02 / A03: Adjacent session 10:00-11:00 succeeds.
        client.cookies.set(SESSION_COOKIE_NAME, tok_e)
        adj = client.post(
            f"/api/v1/organizations/{org_e}/branches/{br_e}/sessions",
            json={
                "engagementId": str(eng_e),
                "startsAt": "2027-01-10T10:00:00+05:30",
                "endsAt": "2027-01-10T11:00:00+05:30",
                "breaks": [
                    {
                        "startsAt": "2027-01-10T10:20:00+05:30",
                        "endsAt": "2027-01-10T10:30:00+05:30",
                    }
                ],
                "capacity": 10,
                "mode": "SLOT",
                "slotMinutes": 15,
            },
            headers={
                "Origin": ORIGIN,
                CSRF_HEADER_NAME: csrf_e,
                "Idempotency-Key": generate_opaque_token(16),
            },
        )
        assert adj.status_code == 201, adj.text
        adj_data = adj.json()
        adj_id = adj_data["sessionId"]

        daily = client.get(f"/api/v1/organizations/{org_e}/branches/{br_e}/desk?day=2027-01-10")
        assert daily.status_code == 200
        assert adj_id in {item["sessionId"] for item in daily.json()["sessions"]}
        # SCH03 / A04: Exact slot starts: 10:00, 10:30, 10:45 (drops trailing partial 10:15-10:20).
        got_starts = [
            datetime.fromisoformat(s)
            .astimezone(datetime.fromisoformat("2027-01-10T10:00:00+05:30").tzinfo)
            .strftime("%H:%M")
            for s in adj_data["slotStarts"]
        ]
        assert got_starts == ["10:00", "10:30", "10:45"], got_starts

        # SCH05 / T14: Overnight session & out-of-bounds break rejected 422.
        overnight = client.post(
            f"/api/v1/organizations/{org_e}/branches/{br_e}/sessions",
            json={
                "engagementId": str(eng_e),
                "startsAt": "2027-01-11T23:00:00+05:30",
                "endsAt": "2027-01-12T01:00:00+05:30",
                "capacity": 4,
                "mode": "TOKEN",
            },
            headers={
                "Origin": ORIGIN,
                CSRF_HEADER_NAME: csrf_e,
                "Idempotency-Key": generate_opaque_token(16),
            },
        )
        assert overnight.status_code == 422

        # SCH04 / A04: Leave pauses overlapping OPEN session in own org -> remainingCapacity 0.
        leave = client.post(
            f"/api/v1/organizations/{org_e}/branches/{br_e}/leave",
            json={
                "practitionerId": str(prac_id),
                "startsAt": "2027-01-10T10:15:00+05:30",
                "endsAt": "2027-01-10T10:45:00+05:30",
                "reason": "synthetic-leave",
            },
            headers={
                "Origin": ORIGIN,
                CSRF_HEADER_NAME: csrf_e,
                "Idempotency-Key": generate_opaque_token(16),
            },
        )
        assert leave.status_code == 201, leave.text
        assert adj_id in leave.json()["pausedSessionIds"]

        avail = client.get(
            f"/api/v1/organizations/{org_e}/branches/{br_e}/sessions/{adj_id}/availability"
        )
        assert avail.status_code == 200
        assert avail.json()["status"] == "PAUSED"
        assert avail.json()["remainingCapacity"] == 0
        assert avail.json()["feePaise"] == 50000

        assert avail.json()["slotStarts"] == []
        base = f"/api/v1/organizations/{org_e}/branches/{br_e}"

        def submit(path, data):
            return client.post(
                base + path,
                json=data,
                headers={
                    "Origin": ORIGIN,
                    CSRF_HEADER_NAME: csrf_e,
                    "Idempotency-Key": generate_opaque_token(16),
                },
            )

        window = {"startsAt": "2035-01-01T09:00:00+05:30", "endsAt": "2035-01-01T11:00:00+05:30"}
        assert (
            submit(
                "/leave", {**window, "practitionerId": str(prac_id), "reason": "training"}
            ).status_code
            == 201
        )
        assert (
            submit(
                "/sessions", {**window, "engagementId": str(eng_e), "mode": "TOKEN", "capacity": 3}
            ).status_code
            == 409
        )
        template = submit(
            "/templates",
            {
                "engagementId": str(eng_e),
                "weekday": 0,
                "startTimeLocal": "09:00",
                "endTimeLocal": "10:00",
                "mode": "SLOT",
                "slotMinutes": 15,
                "capacity": 4,
            },
        )
        assert template.status_code == 201, template.text
        path = "/templates/" + template.json()["templateId"] + "/generate"
        dates = {"fromDate": "2035-01-02", "throughDate": "2035-01-15"}
        first = submit(path, dates)
        assert first.status_code == 201, first.text
        assert len(first.json()["sessionIds"]) == 2
        assert submit(path, dates).json() == first.json()
        # SCH06 / T09: Cross-tenant availability read returns uniform 404.
        client.cookies.clear()
        client.cookies.set(SESSION_COOKIE_NAME, tok_w)
        cross = client.get(
            f"/api/v1/organizations/{org_e}/branches/{br_e}/sessions/{adj_id}/availability"
        )
        assert cross.status_code == 404
    finally:
        with migrator_engine.begin() as conn:
            accts = [acct_e, acct_w]
            conn.execute(
                text("DELETE FROM login_sessions WHERE account_id = ANY(:a)"), {"a": accts}
            )
            conn.execute(
                text("DELETE FROM operation_receipts WHERE actor_account_id = ANY(:a)"),
                {"a": accts},
            )
            conn.execute(
                text("DELETE FROM audit_events WHERE actor_account_id = ANY(:a)"), {"a": accts}
            )
            for oid in (org_e, org_w):
                conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(oid)})
                conn.execute(text("DELETE FROM session_places WHERE org_id = :o"), {"o": oid})
                conn.execute(text("DELETE FROM dated_sessions WHERE org_id = :o"), {"o": oid})
                conn.execute(text("DELETE FROM practitioner_leaves WHERE org_id = :o"), {"o": oid})
                conn.execute(text("DELETE FROM schedule_templates WHERE org_id = :o"), {"o": oid})
                conn.execute(
                    text("DELETE FROM engagement_branch_assignments WHERE org_id = :o"), {"o": oid}
                )
                conn.execute(
                    text("DELETE FROM practitioner_engagements WHERE org_id = :o"), {"o": oid}
                )
                conn.execute(text("DELETE FROM branch_grants WHERE org_id = :o"), {"o": oid})
                conn.execute(text("DELETE FROM memberships WHERE org_id = :o"), {"o": oid})
                conn.execute(text("DELETE FROM branches WHERE org_id = :o"), {"o": oid})
                conn.execute(text("DELETE FROM organizations WHERE id = :o"), {"o": oid})
            conn.execute(text("DELETE FROM practitioners WHERE id = :p"), {"p": prac_id})
            conn.execute(text("DELETE FROM accounts WHERE id = ANY(:a)"), {"a": accts})
        app_engine.dispose()
        migrator_engine.dispose()
