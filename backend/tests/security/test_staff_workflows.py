"""M3-03 W01-W02 staff workflows, linked doctor boundaries and role isolation (019, P05)."""

import re
from datetime import datetime, time, timedelta
from time import sleep
from uuid import UUID, uuid4

import httpx
import pytest
from scripts.seed_demo import TZ, _insert_session_with_places
from sqlalchemy import text

from app.modules.identity.security import CSRF_HEADER_NAME, SESSION_COOKIE_NAME
from tests.security.test_m1_01_provisioning import ORIGIN, _make_session
from tests.security.test_reservations import Desk, outcome, queue_command, serve_desk

pytestmark = [pytest.mark.integration, pytest.mark.security]

RECEPTION = 0
RECEPTION_ALT = 1
OWNER = 2
DOCTOR = 3


@pytest.fixture
def desk():
    yield from serve_desk()


def slot_iso(d: Desk, index: int, minute: int) -> str:
    return datetime.combine(d.start + timedelta(days=index), time(9, minute), TZ).isoformat()


def book_visit(
    d: Desk,
    index: int,
    patient_id: UUID | str,
    minute: int | None = None,
    *,
    source: str = "WALK_IN",
    fee: int = 50000,
    actor: int = RECEPTION,
    key: str | None = None,
) -> httpx.Response:
    body: dict[str, object] = {
        "sessionId": str(d.sessions[index]),
        "patientId": str(patient_id),
        "source": source,
        "expectedFeePaise": fee,
    }
    if minute is not None:
        body["slotStart"] = slot_iso(d, index, minute)
    idem = key or str(uuid4())
    resp = d.post(body, idem, actor=actor)
    if resp.status_code == 503 and outcome(resp) == "RESOURCE_BUSY":
        sleep(1)
        resp = d.post(body, idem, actor=actor)
    assert resp.status_code == 201, resp.text
    return resp


def cancel_visit(
    d: Desk,
    visit_id: str,
    reason: str,
    version: int,
    *,
    actor: int = RECEPTION,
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
    target_index: int,
    version: int,
    *,
    minute: int | None = None,
    fee: int = 50000,
    actor: int = RECEPTION,
    key: str | None = None,
) -> httpx.Response:
    payload: dict[str, object] = {
        "sessionId": str(d.sessions[target_index]),
        "expectedVersion": version,
        "expectedFeePaise": fee,
    }
    if minute is not None:
        payload["slotStart"] = slot_iso(d, target_index, minute)
    return d.post(payload, key=key, actor=actor, path=f"{d.path}/{visit_id}/reschedule")


def patch_session(
    d: Desk,
    session_id: UUID | str,
    status: str,
    version: int,
    *,
    actor: int = OWNER,
    key: str | None = None,
    base: str | None = None,
) -> httpx.Response:
    return d.client.patch(
        f"{base or d.base}/sessions/{session_id}",
        json={"status": status, "expectedVersion": version},
        headers=d.headers(actor, key),
    )


def add_clinic_actor(
    d: Desk,
    role: str,
    *,
    org_id: UUID | None = None,
    branch_id: UUID | None = None,
    mfa_strength: str = "standard",
) -> tuple[int, UUID]:
    target_org = org_id or d.org
    target_branch = branch_id or d.branch
    acct_id = uuid4()
    mem_id = uuid4()
    with d.setup.begin() as c:
        c.execute(text("SELECT set_config('app.org_id',:o,true)"), {"o": str(target_org)})
        c.execute(
            text("INSERT INTO accounts(id,issuer,subject) VALUES(:a,'test',:sub)"),
            {"a": acct_id, "sub": str(acct_id)},
        )
        c.execute(
            text("INSERT INTO memberships(id,org_id,account_id) VALUES(:m,:o,:a)"),
            {"m": mem_id, "o": target_org, "a": acct_id},
        )
        c.execute(
            text(
                "INSERT INTO branch_grants(id,org_id,branch_id,membership_id,role) "
                "VALUES(gen_random_uuid(),:o,:b,:m,:r)"
            ),
            {"o": target_org, "b": target_branch, "m": mem_id, "r": role},
        )
        login = _make_session(
            c,
            acct_id=acct_id,
            realm="clinic",
            org_id=target_org,
            branch_id=target_branch,
            mfa_strength=mfa_strength,
        )
    idx = len(d.actors)
    d.actors.append(acct_id)
    d.logins.append(login)
    return idx, acct_id


def add_practitioner_session(
    d: Desk,
    *,
    linked_account_id: UUID | None,
    day_offset: int,
    start_hour: int = 11,
    mode: str = "SLOT",
    capacity: int = 2,
    fee_paise: int = 75000,
) -> tuple[UUID, UUID, UUID]:
    prac_id, eng_id = uuid4(), uuid4()
    with d.setup.begin() as c:
        d.scope(c)
        c.execute(
            text(
                "INSERT INTO practitioners(id,display_name,registration_authority,"
                "registration_number,verification_status,linked_account_id) "
                "VALUES(:d,'Second Fixture Doctor','Fixture',:reg,'VERIFIED',:acct)"
            ),
            {"d": prac_id, "reg": str(prac_id), "acct": linked_account_id},
        )
        c.execute(
            text(
                "INSERT INTO practitioner_engagements(id,org_id,practitioner_id,fee_paise,"
                "default_mode,status,version) VALUES(:e,:o,:d,:fee,:mode,'ACTIVE',1)"
            ),
            {"e": eng_id, "o": d.org, "d": prac_id, "fee": fee_paise, "mode": mode},
        )
        c.execute(
            text(
                "INSERT INTO engagement_branch_assignments(id,org_id,engagement_id,branch_id) "
                "VALUES(gen_random_uuid(),:o,:e,:b)"
            ),
            {"o": d.org, "e": eng_id, "b": d.branch},
        )
        sess_id = _insert_session_with_places(
            c,
            key=f"{d.org}:extra:{prac_id}",
            org_id=d.org,
            branch_id=d.branch,
            engagement_id=eng_id,
            practitioner_id=prac_id,
            template_id=None,
            service_day=d.start + timedelta(days=day_offset),
            start_t=time(start_hour),
            end_t=time(start_hour + 1),
            break_pair=None,
            mode=mode,
            capacity=capacity,
            slot_minutes=15 if mode == "SLOT" else None,
        )
    return prac_id, eng_id, sess_id


def cleanup_practitioner_session(d: Desk, prac_id: UUID, eng_id: UUID, sess_id: UUID) -> None:
    with d.setup.begin() as c:
        d.scope(c)
        c.execute(
            text(
                "DELETE FROM appointment_history WHERE appointment_id IN "
                "(SELECT id FROM appointments WHERE session_id=:s)"
            ),
            {"s": sess_id},
        )
        c.execute(text("DELETE FROM appointments WHERE session_id=:s"), {"s": sess_id})
        c.execute(text("DELETE FROM booking_claims WHERE session_id=:s"), {"s": sess_id})
        c.execute(text("DELETE FROM session_places WHERE session_id=:s"), {"s": sess_id})
        c.execute(text("DELETE FROM dated_sessions WHERE id=:s"), {"s": sess_id})
        c.execute(
            text("DELETE FROM engagement_branch_assignments WHERE engagement_id=:e"),
            {"e": eng_id},
        )
        c.execute(text("DELETE FROM practitioner_engagements WHERE id=:e"), {"e": eng_id})
        c.execute(text("DELETE FROM practitioners WHERE id=:d"), {"d": prac_id})


def assert_no_leak(resp: httpx.Response, *canaries: str) -> None:
    assert resp.headers.get("cache-control") == "no-store"
    lowered = resp.text.lower()
    # Short fee and phone markers can occur by chance inside random UUIDs.
    # Always check protected identifiers and complete phone numbers against the raw body.
    without_ids = re.sub(
        r'(?<=:)\s*"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}"', '""', lowered
    )
    for canary in canaries:
        body = without_ids if canary in {"fee", "50000", "1101", "2202", "3303"} else lowered
        assert canary.lower() not in body


def test_queue_privacy_markers_in_random_ids() -> None:
    uid = "fee01101-2202-4333-8303-500000000000"
    headers = {"cache-control": "no-store"}
    response = httpx.Response(200, json={"sessionId": uid}, headers=headers)
    assert_no_leak(response, "fee", "1101", "50000")
    with pytest.raises(AssertionError):
        assert_no_leak(response, uid)
    for key, value, marker in [
        ("feePaise", 1, "fee"), ("amount", 50000, "50000"), ("note", "***1101", "1101")
    ]:
        with pytest.raises(AssertionError):
            assert_no_leak(httpx.Response(200, json={key: value}, headers=headers), marker)


def test_w01_w02_a10_a13_integrated_reception_and_linked_doctor_workflow(desk: Desk) -> None:
    """W01 & W02: Real HTTP reception arrivals/changes and linked doctor call/complete/delay."""
    d = desk
    with d.setup.begin() as c:
        d.scope(c)
        c.execute(
            text("UPDATE practitioners SET linked_account_id=:a WHERE id=:d"),
            {"a": d.actors[DOCTOR], "d": d.prac},
        )
    doc_b_idx, doc_b_acct = add_clinic_actor(d, "DOCTOR")
    prac_b, eng_b, sess_b = add_practitioner_session(
        d,
        linked_account_id=doc_b_acct,
        day_offset=18,
        start_hour=11,
        mode="SLOT",
        capacity=2,
        fee_paise=75000,
    )
    try:
        # 1. W01 Reception registers and disambiguates returning synthetic patients.
        shared_phone = "9000001101"
        p1 = d.post(
            {
                "displayName": "Synthetic Canary One",
                "phone": f"+91 {shared_phone}",
                "birthYear": 1984,
            },
            actor=RECEPTION,
            path=f"{d.base}/patients",
        )
        p2 = d.post(
            {
                "displayName": "Synthetic Canary Two",
                "phone": shared_phone,
                "birthYear": 2012,
            },
            actor=RECEPTION,
            path=f"{d.base}/patients",
        )
        p3 = d.post(
            {
                "displayName": "Synthetic WalkIn Three",
                "noPhoneReason": "No personal handset",
            },
            actor=RECEPTION,
            path=f"{d.base}/patients",
        )
        assert (p1.status_code, p2.status_code, p3.status_code) == (201, 201, 201)
        pt1_id, pt2_id, pt3_id = (
            p1.json()["patientId"],
            p2.json()["patientId"],
            p3.json()["patientId"],
        )
        assert pt1_id != pt2_id and p1.json()["phoneMasked"] == "••••1101"

        found = d.client.post(
            f"{d.base}/patients/search",
            json={"query": shared_phone},
            headers=d.headers(RECEPTION),
        )
        assert found.status_code == 200
        assert {x["patientId"] for x in found.json()["candidates"]} == {pt1_id, pt2_id}
        assert shared_phone not in found.text

        # 2. W01 vs W02 schedule, engagement, and availability projection by role.
        day_18 = (d.start + timedelta(days=18)).isoformat()
        rec_desk = d.client.get(f"{d.base}/desk?day={day_18}", headers=d.headers(RECEPTION))
        own_desk = d.client.get(f"{d.base}/desk?day={day_18}", headers=d.headers(OWNER))
        doc_a_desk = d.client.get(f"{d.base}/desk?day={day_18}", headers=d.headers(DOCTOR))
        doc_b_desk = d.client.get(f"{d.base}/desk?day={day_18}", headers=d.headers(doc_b_idx))
        assert rec_desk.status_code == own_desk.status_code == 200
        assert doc_a_desk.status_code == doc_b_desk.status_code == 200
        assert rec_desk.json()["orgId"] == str(d.org)
        assert rec_desk.json()["branchId"] == str(d.branch)
        assert rec_desk.json()["role"] == "RECEPTION"
        assert own_desk.json()["role"] == "OWNER"
        assert [s["sessionId"] for s in rec_desk.json()["sessions"]] == [
            str(d.sessions[18]),
            str(sess_b),
        ]
        assert [s["sessionId"] for s in own_desk.json()["sessions"]] == [
            str(d.sessions[18]),
            str(sess_b),
        ]
        assert doc_a_desk.json()["role"] == "DOCTOR"
        assert [s["sessionId"] for s in doc_a_desk.json()["sessions"]] == [str(d.sessions[18])]
        assert [s["sessionId"] for s in doc_b_desk.json()["sessions"]] == [str(sess_b)]

        rec_eng = d.client.get(f"{d.base}/engagements", headers=d.headers(RECEPTION))
        doc_eng = d.client.get(f"{d.base}/engagements", headers=d.headers(DOCTOR))
        assert rec_eng.status_code == doc_eng.status_code == 200
        assert {e["feePaise"] for e in rec_eng.json()} == {50000, 75000}
        assert [e["engagementId"] for e in doc_eng.json()] == [str(d.eng)]
        assert "feePaise" not in doc_eng.json()[0] and "50000" not in doc_eng.text

        avail_path = f"{d.base}/sessions/{d.sessions[18]}/availability"
        rec_avail = d.client.get(avail_path, headers=d.headers(RECEPTION))
        doc_avail = d.client.get(avail_path, headers=d.headers(DOCTOR))
        assert rec_avail.status_code == doc_avail.status_code == 200
        assert rec_avail.json()["feePaise"] == 50000
        assert "feePaise" not in doc_avail.json()

        # 3. W01 SLOT session service order (09:00 before 09:30), same-session move, doctor care.
        v_late = book_visit(d, 1, pt2_id, minute=30, actor=RECEPTION).json()["appointmentId"]
        v_early = book_visit(d, 1, pt1_id, minute=0, actor=RECEPTION).json()["appointmentId"]
        q_slot = d.client.get(f"{d.base}/sessions/{d.sessions[1]}/queue", headers=d.headers(DOCTOR))
        assert q_slot.status_code == 200
        assert [x["appointmentId"] for x in q_slot.json()["items"]] == [v_early, v_late]
        assert_no_leak(q_slot, shared_phone, "1101", "phone", "fee", "50000")

        moved_slot = reschedule_visit(d, v_late, 1, 1, minute=15, actor=RECEPTION)
        assert moved_slot.status_code == 200
        v_mid = moved_slot.json()["appointmentId"]
        assert queue_command(d, 1, "CHECK_IN", v_early, 1, actor=RECEPTION).status_code == 200
        assert queue_command(d, 1, "CALL_NEXT", v_early, 2, actor=DOCTOR).status_code == 200
        assert queue_command(d, 1, "COMPLETE", v_early, 3, actor=DOCTOR).status_code == 200
        q_slot_after = d.client.get(
            f"{d.base}/sessions/{d.sessions[1]}/queue", headers=d.headers(DOCTOR)
        ).json()
        assert [(x["appointmentId"], x["status"]) for x in q_slot_after["items"]] == [
            (v_early, "COMPLETED"),
            (v_mid, "CONFIRMED"),
        ]

        # 4. Integrated TOKEN workflow on d.sessions[18] (cap 4): reception -> doctor -> owner.
        create_k1 = str(uuid4())
        v1 = book_visit(d, 18, pt1_id, source="PHONE", actor=RECEPTION, key=create_k1).json()[
            "appointmentId"
        ]
        v2 = book_visit(d, 18, pt2_id, actor=RECEPTION).json()["appointmentId"]
        v3 = book_visit(d, 18, pt3_id, actor=RECEPTION_ALT).json()["appointmentId"]
        v4 = book_visit(d, 18, d.patients[4], actor=RECEPTION).json()["appointmentId"]

        full_desk = d.client.get(f"{d.base}/desk?day={day_18}", headers=d.headers(DOCTOR)).json()
        assert full_desk["sessions"][0]["remainingCapacity"] == 0
        assert full_desk["sessions"][0]["delayMinutes"] == 0

        # Out-of-order arrivals: Token 3 then Token 2 arrive while Token 1 is still absent.
        assert queue_command(d, 18, "CHECK_IN", v3, 1, actor=RECEPTION).status_code == 200
        assert queue_command(d, 18, "CHECK_IN", v2, 1, actor=RECEPTION).status_code == 200

        q_doc = d.client.get(f"{d.base}/sessions/{d.sessions[18]}/queue", headers=d.headers(DOCTOR))
        assert q_doc.status_code == 200
        assert_no_leak(q_doc, shared_phone, "1101", "phone", "fee", "50000")
        q_data = q_doc.json()
        assert (q_data["version"], q_data["delayMinutes"], q_data["status"]) == (1, 0, "OPEN")
        assert [x["tokenNumber"] for x in q_data["items"]] == [1, 2, 3, 4]
        assert [x["status"] for x in q_data["items"]] == [
            "CONFIRMED",
            "CHECKED_IN",
            "CHECKED_IN",
            "CONFIRMED",
        ]
        assert all(x["canNoShow"] is False for x in q_data["items"])

        # Doctor cannot call unarrived Token 1 or skip waiting head Token 2 for Token 3.
        assert (
            outcome(queue_command(d, 18, "CALL_NEXT", v1, 1, actor=DOCTOR)) == "INVALID_TRANSITION"
        )
        assert outcome(queue_command(d, 18, "CALL_NEXT", v3, 2, actor=DOCTOR)) == "QUEUE_CHANGED"

        # Linked doctor calls head waiting Token 2; idempotent same-key replay returns same 200.
        call_k2 = str(uuid4())
        called_2 = queue_command(d, 18, "CALL_NEXT", v2, 2, actor=DOCTOR, key=call_k2)
        assert called_2.status_code == 200
        assert called_2.json() == {
            "action": "CALL_NEXT",
            "version": 3,
            "status": "IN_CONSULTATION",
        }
        replay_call_2 = queue_command(d, 18, "CALL_NEXT", v2, 2, actor=DOCTOR, key=call_k2)
        assert replay_call_2.status_code == 200 and replay_call_2.json() == called_2.json()
        assert (
            outcome(queue_command(d, 18, "CALL_NEXT", v3, 2, actor=DOCTOR, key=call_k2))
            == "KEY_REUSED"
        )

        # Token 1 arrives late; second simultaneous consultation and desk cancel/move are blocked.
        assert queue_command(d, 18, "CHECK_IN", v1, 1, actor=RECEPTION_ALT).status_code == 200
        assert (
            outcome(queue_command(d, 18, "CALL_NEXT", v1, 2, actor=DOCTOR)) == "CONSULTATION_ACTIVE"
        )
        assert (
            outcome(queue_command(d, 18, "CALL_NEXT", v1, 2, actor=RECEPTION))
            == "CONSULTATION_ACTIVE"
        )
        assert (
            outcome(cancel_visit(d, v2, "LEFT_BEFORE_CALL", 3, actor=RECEPTION))
            == "INVALID_TRANSITION"
        )
        assert outcome(reschedule_visit(d, v2, 19, 3, actor=RECEPTION)) == "INVALID_TRANSITION"

        # Linked doctor records 25-minute delay; serials stay fixed and schedule/queue reflect it.
        delayed = queue_command(d, 18, "DELAY", version=1, delay=25, actor=DOCTOR)
        assert delayed.status_code == 200
        assert delayed.json() == {"action": "DELAY", "version": 2, "status": "OPEN"}
        assert (
            outcome(queue_command(d, 18, "DELAY", version=1, delay=30, actor=DOCTOR))
            == "VERSION_CONFLICT"
        )
        for viewer in (RECEPTION, DOCTOR):
            snap_desk = d.client.get(
                f"{d.base}/desk?day={day_18}", headers=d.headers(viewer)
            ).json()
            s18_row = next(
                s for s in snap_desk["sessions"] if s["sessionId"] == str(d.sessions[18])
            )
            assert s18_row["delayMinutes"] == 25
            snap_q = d.client.get(
                f"{d.base}/sessions/{d.sessions[18]}/queue", headers=d.headers(viewer)
            ).json()
            assert (snap_q["version"], snap_q["delayMinutes"]) == (2, 25)
            assert [x["tokenNumber"] for x in snap_q["items"]] == [1, 2, 3, 4]

        # Linked doctor completes Token 2, then calls late-arrived Token 1.
        comp_2 = queue_command(d, 18, "COMPLETE", v2, 3, actor=DOCTOR)
        assert comp_2.status_code == 200
        assert comp_2.json() == {"action": "COMPLETE", "version": 4, "status": "COMPLETED"}

        called_1 = queue_command(d, 18, "CALL_NEXT", v1, 2, actor=DOCTOR)
        assert called_1.status_code == 200 and called_1.json()["status"] == "IN_CONSULTATION"

        # Reception booking recovery on Token 1 projects live IN_CONSULTATION header.
        recovered_1 = d.post(
            {
                "sessionId": str(d.sessions[18]),
                "patientId": pt1_id,
                "source": "PHONE",
                "expectedFeePaise": 50000,
            },
            create_k1,
            actor=RECEPTION,
        )
        assert recovered_1.status_code == 201
        assert recovered_1.headers["X-Appointment-Status"] == "IN_CONSULTATION"

        # Owner pauses session during care: doctor completes active visit; desk clears queue; close.
        paused = patch_session(d, d.sessions[18], "PAUSED", 2, actor=OWNER)
        assert paused.status_code == 200 and paused.json()["version"] == 3
        assert (
            outcome(queue_command(d, 18, "DELAY", version=3, delay=35, actor=DOCTOR))
            == "SESSION_PAUSED"
        )
        assert (
            outcome(patch_session(d, d.sessions[18], "CLOSED", 3, actor=OWNER))
            == "UNRESOLVED_VISITS"
        )
        assert queue_command(d, 18, "COMPLETE", v1, 3, actor=DOCTOR).status_code == 200
        assert outcome(queue_command(d, 18, "CALL_NEXT", v3, 2, actor=DOCTOR)) == "SESSION_PAUSED"
        assert cancel_visit(d, v3, "LEFT_BEFORE_CALL", 2, actor=RECEPTION).status_code == 200
        moved_4 = reschedule_visit(d, v4, 19, 1, actor=RECEPTION)
        assert moved_4.status_code == 200
        v4_succ = moved_4.json()["appointmentId"]

        closed = patch_session(d, d.sessions[18], "CLOSED", 3, actor=OWNER)
        assert closed.status_code == 200
        assert closed.json() == {
            "sessionId": str(d.sessions[18]),
            "status": "CLOSED",
            "version": 4,
        }
        assert outcome(patch_session(d, d.sessions[18], "OPEN", 4, actor=OWNER)) == "SESSION_CLOSED"

        final_q = d.client.get(
            f"{d.base}/sessions/{d.sessions[18]}/queue", headers=d.headers(DOCTOR)
        ).json()
        assert final_q["status"] == "CLOSED" and final_q["delayMinutes"] == 25
        assert [(x["tokenNumber"], x["status"]) for x in final_q["items"]] == [
            (1, "COMPLETED"),
            (2, "COMPLETED"),
        ]

        # W01 desk-executed doctor-instructed call and completion on destination session 19.
        assert queue_command(d, 19, "CHECK_IN", v4_succ, 1, actor=RECEPTION).status_code == 200
        assert queue_command(d, 19, "CALL_NEXT", v4_succ, 2, actor=RECEPTION).status_code == 200
        assert queue_command(d, 19, "COMPLETE", v4_succ, 3, actor=RECEPTION).status_code == 200

        with d.setup.connect() as c:
            d.scope(c)
            for vid in (v1, v2, v4_succ):
                statuses = list(
                    c.scalars(
                        text(
                            "SELECT status FROM appointment_history "
                            "WHERE appointment_id=:a ORDER BY version"
                        ),
                        {"a": vid},
                    )
                )
                assert statuses == ["CONFIRMED", "CHECKED_IN", "IN_CONSULTATION", "COMPLETED"]
            assert (
                c.scalar(
                    text(
                        "SELECT count(*) FROM appointments "
                        "WHERE org_id=:o AND active_practitioner IS NOT NULL"
                    ),
                    {"o": d.org},
                )
                == 0
            )
            leaked_audit = c.scalar(
                text(
                    "SELECT count(*) FROM audit_events WHERE org_id=:o AND ("
                    "action ILIKE '%canary%' OR coalesce(reason_code,'') ILIKE '%canary%' "
                    "OR coalesce(object_id,'') LIKE :ph)"
                ),
                {"o": d.org, "ph": f"%{shared_phone[-4:]}%"},
            )
            assert leaked_audit == 0
    finally:
        cleanup_practitioner_session(d, prac_b, eng_b, sess_b)


def test_w02_wrong_doctor_revoked_link_and_assignment_loss_without_leakage(desk: Desk) -> None:
    """W02: Unlinked, wrong doctor, revoked link, inactive, scope and grant loss denials."""
    d = desk
    secret_phone = "9000002202"
    pt_resp = d.post(
        {
            "displayName": "Synthetic Protected Patient",
            "phone": f"+91 {secret_phone}",
            "birthYear": 1990,
        },
        actor=RECEPTION,
        path=f"{d.base}/patients",
    )
    assert pt_resp.status_code == 201
    pt_id = pt_resp.json()["patientId"]
    pt_ref = pt_resp.json()["localRef"]

    v1 = book_visit(d, 5, pt_id, actor=RECEPTION).json()["appointmentId"]
    v2 = book_visit(d, 5, d.patients[2], actor=RECEPTION).json()["appointmentId"]
    assert queue_command(d, 5, "CHECK_IN", v1, 1, actor=RECEPTION).status_code == 200
    assert queue_command(d, 5, "CHECK_IN", v2, 1, actor=RECEPTION).status_code == 200

    canaries = ("Protected Patient", pt_ref, secret_phone, "2202", v1, v2)
    day_5 = (d.start + timedelta(days=5)).isoformat()
    q_path = f"{d.base}/sessions/{d.sessions[5]}/queue"
    avail_path = f"{d.base}/sessions/{d.sessions[5]}/availability"

    # 1. Unlinked DOCTOR account (linked_account_id IS NULL) cannot see or mutate sessions.
    unlinked_desk = d.client.get(f"{d.base}/desk?day={day_5}", headers=d.headers(DOCTOR))
    assert unlinked_desk.status_code == 200 and unlinked_desk.json()["sessions"] == []
    assert_no_leak(unlinked_desk, *canaries)
    unlinked_eng = d.client.get(f"{d.base}/engagements", headers=d.headers(DOCTOR))
    assert unlinked_eng.status_code == 200 and unlinked_eng.json() == []
    for unlinked_resp in (
        d.client.get(avail_path, headers=d.headers(DOCTOR)),
        d.client.get(q_path, headers=d.headers(DOCTOR)),
        queue_command(d, 5, "CALL_NEXT", v1, 2, actor=DOCTOR),
        queue_command(d, 5, "DELAY", version=1, delay=15, actor=DOCTOR),
    ):
        assert unlinked_resp.status_code == 404 and outcome(unlinked_resp) == "NOT_FOUND"
        assert_no_leak(unlinked_resp, *canaries)

    doc_b_idx, doc_b_acct = add_clinic_actor(d, "DOCTOR")
    prac_b, eng_b, sess_b = add_practitioner_session(
        d,
        linked_account_id=doc_b_acct,
        day_offset=5,
        start_hour=11,
        mode="TOKEN",
        capacity=2,
    )
    alt_branch = uuid4()
    orig_doc_login = d.logins[DOCTOR]
    try:
        # 2. Link Doctor A -> d.prac; Doctor A acts while Wrong Doctor B gets 404 without leak.
        with d.setup.begin() as c:
            d.scope(c)
            c.execute(
                text("UPDATE practitioners SET linked_account_id=:a WHERE id=:d"),
                {"a": d.actors[DOCTOR], "d": d.prac},
            )

        delay_key = str(uuid4())
        call_key = str(uuid4())
        ok_q = d.client.get(q_path, headers=d.headers(DOCTOR))
        assert ok_q.status_code == 200
        assert_no_leak(ok_q, secret_phone, "2202", "phone", "fee", "50000")
        assert (
            queue_command(
                d, 5, "DELAY", version=1, delay=10, actor=DOCTOR, key=delay_key
            ).status_code
            == 200
        )
        assert (
            queue_command(d, 5, "CALL_NEXT", v1, 2, actor=DOCTOR, key=call_key).status_code == 200
        )

        wrong_desk = d.client.get(f"{d.base}/desk?day={day_5}", headers=d.headers(doc_b_idx))
        assert wrong_desk.status_code == 200
        assert [s["sessionId"] for s in wrong_desk.json()["sessions"]] == [str(sess_b)]
        assert_no_leak(wrong_desk, *canaries)

        for wrong_resp in (
            d.client.get(avail_path, headers=d.headers(doc_b_idx)),
            d.client.get(q_path, headers=d.headers(doc_b_idx)),
            queue_command(d, 5, "COMPLETE", v1, 3, actor=doc_b_idx),
            queue_command(d, 5, "CALL_NEXT", v2, 2, actor=doc_b_idx),
            queue_command(d, 5, "DELAY", version=2, delay=25, actor=doc_b_idx),
        ):
            assert wrong_resp.status_code == 404 and outcome(wrong_resp) == "NOT_FOUND"
            assert_no_leak(wrong_resp, *canaries)

        # 3. Revoke practitioner link (NULL) and reassign link: blocks reads, writes AND replays.
        with d.setup.begin() as c:
            d.scope(c)
            c.execute(
                text("UPDATE practitioners SET linked_account_id=NULL WHERE id=:d"),
                {"d": d.prac},
            )
        revoked_desk = d.client.get(f"{d.base}/desk?day={day_5}", headers=d.headers(DOCTOR))
        assert revoked_desk.status_code == 200 and revoked_desk.json()["sessions"] == []
        for denied_after_unlink in (
            d.client.get(avail_path, headers=d.headers(DOCTOR)),
            d.client.get(q_path, headers=d.headers(DOCTOR)),
            queue_command(d, 5, "COMPLETE", v1, 3, actor=DOCTOR),
            queue_command(d, 5, "DELAY", version=2, delay=20, actor=DOCTOR),
            queue_command(d, 5, "DELAY", version=1, delay=10, actor=DOCTOR, key=delay_key),
            queue_command(d, 5, "CALL_NEXT", v1, 2, actor=DOCTOR, key=call_key),
        ):
            assert denied_after_unlink.status_code == 404
            assert outcome(denied_after_unlink) == "NOT_FOUND"
            assert_no_leak(denied_after_unlink, *canaries)

        # Reassign d.prac link to doc_b_acct: Doctor A stays blocked; newly linked Doctor B acts.
        with d.setup.begin() as c:
            d.scope(c)
            c.execute(
                text("UPDATE practitioners SET linked_account_id=NULL WHERE id=:pb"),
                {"pb": prac_b},
            )
            c.execute(
                text("UPDATE practitioners SET linked_account_id=:b WHERE id=:d"),
                {"b": doc_b_acct, "d": d.prac},
            )
        still_denied = d.client.get(q_path, headers=d.headers(DOCTOR))
        assert still_denied.status_code == 404 and outcome(still_denied) == "NOT_FOUND"
        assert_no_leak(still_denied, *canaries)
        assert queue_command(d, 5, "COMPLETE", v1, 3, actor=doc_b_idx).status_code == 200

        with d.setup.begin() as c:
            d.scope(c)
            c.execute(
                text("UPDATE practitioners SET linked_account_id=:a WHERE id=:d"),
                {"a": d.actors[DOCTOR], "d": d.prac},
            )
            c.execute(
                text("UPDATE practitioners SET linked_account_id=:b WHERE id=:pb"),
                {"b": doc_b_acct, "pb": prac_b},
            )

        # 4. Practitioner suspension, inactive engagement, and removed branch assignment.
        with d.setup.begin() as c:
            d.scope(c)
            c.execute(
                text("UPDATE practitioners SET verification_status='SUSPENDED' WHERE id=:d"),
                {"d": d.prac},
            )
        try:
            assert (
                d.client.get(f"{d.base}/desk?day={day_5}", headers=d.headers(DOCTOR)).json()[
                    "sessions"
                ]
                == []
            )
            for susp_resp in (
                d.client.get(q_path, headers=d.headers(DOCTOR)),
                queue_command(d, 5, "CALL_NEXT", v2, 2, actor=DOCTOR),
                queue_command(d, 5, "CALL_NEXT", v1, 2, actor=DOCTOR, key=call_key),
            ):
                assert susp_resp.status_code == 404 and outcome(susp_resp) == "NOT_FOUND"
                assert_no_leak(susp_resp, *canaries)
            # Reception retains read-only queue visibility for manual follow-up (D30).
            assert d.client.get(q_path, headers=d.headers(RECEPTION)).status_code == 200
        finally:
            with d.setup.begin() as c:
                d.scope(c)
                c.execute(
                    text("UPDATE practitioners SET verification_status='VERIFIED' WHERE id=:d"),
                    {"d": d.prac},
                )

        with d.setup.begin() as c:
            d.scope(c)
            c.execute(
                text("UPDATE practitioner_engagements SET status='INACTIVE' WHERE id=:e"),
                {"e": d.eng},
            )
        try:
            assert (
                d.client.get(f"{d.base}/desk?day={day_5}", headers=d.headers(DOCTOR)).json()[
                    "sessions"
                ]
                == []
            )
            for inact_resp in (
                d.client.get(q_path, headers=d.headers(DOCTOR)),
                queue_command(d, 5, "CALL_NEXT", v2, 2, actor=DOCTOR),
                queue_command(d, 5, "CALL_NEXT", v1, 2, actor=DOCTOR, key=call_key),
            ):
                assert inact_resp.status_code == 404 and outcome(inact_resp) == "NOT_FOUND"
                assert_no_leak(inact_resp, *canaries)
            assert d.client.get(q_path, headers=d.headers(RECEPTION)).status_code == 200
        finally:
            with d.setup.begin() as c:
                d.scope(c)
                c.execute(
                    text("UPDATE practitioner_engagements SET status='ACTIVE' WHERE id=:e"),
                    {"e": d.eng},
                )

        with d.setup.begin() as c:
            d.scope(c)
            c.execute(
                text(
                    "DELETE FROM engagement_branch_assignments "
                    "WHERE engagement_id=:e AND branch_id=:b"
                ),
                {"e": d.eng, "b": d.branch},
            )
        try:
            for unassigned in (
                d.client.get(q_path, headers=d.headers(DOCTOR)),
                queue_command(d, 5, "CALL_NEXT", v2, 2, actor=DOCTOR),
                d.client.get(q_path, headers=d.headers(RECEPTION)),
            ):
                assert unassigned.status_code == 404 and outcome(unassigned) == "NOT_FOUND"
                assert_no_leak(unassigned, *canaries)
        finally:
            with d.setup.begin() as c:
                d.scope(c)
                c.execute(
                    text(
                        "INSERT INTO engagement_branch_assignments"
                        "(id,org_id,engagement_id,branch_id) "
                        "VALUES(gen_random_uuid(),:o,:e,:b)"
                    ),
                    {"o": d.org, "e": d.eng, "b": d.branch},
                )

        # 5. Active branch switch via POST /api/v1/context/select denies stale-branch direct URLs.
        with d.setup.begin() as c:
            d.scope(c)
            c.execute(
                text(
                    "INSERT INTO branches(id,org_id,code,display_name) "
                    "VALUES(:b,:o,'ALT2','Second Branch')"
                ),
                {"b": alt_branch, "o": d.org},
            )
            c.execute(
                text(
                    "INSERT INTO branch_grants(id,org_id,branch_id,membership_id,role) "
                    "SELECT gen_random_uuid(),:o,:b,id,'DOCTOR' FROM memberships "
                    "WHERE org_id=:o AND account_id=:a"
                ),
                {"o": d.org, "b": alt_branch, "a": d.actors[DOCTOR]},
            )
        sw_out = d.client.post(
            "/api/v1/context/select",
            json={"orgId": str(d.org), "branchId": str(alt_branch)},
            headers=d.headers(DOCTOR),
        )
        assert sw_out.status_code == 200 and sw_out.json()["activeBranchId"] == str(alt_branch)
        d.logins[DOCTOR] = (
            orig_doc_login[0],
            orig_doc_login[1],
            sw_out.json()["csrfToken"],
        )
        for wrong_scope in (
            d.client.get(f"{d.base}/desk?day={day_5}", headers=d.headers(DOCTOR)),
            d.client.get(q_path, headers=d.headers(DOCTOR)),
            d.client.get(avail_path, headers=d.headers(DOCTOR)),
            queue_command(d, 5, "CALL_NEXT", v2, 2, actor=DOCTOR),
        ):
            assert wrong_scope.status_code == 404 and outcome(wrong_scope) == "NOT_FOUND"
            assert_no_leak(wrong_scope, *canaries)

        sw_back = d.client.post(
            "/api/v1/context/select",
            json={"orgId": str(d.org), "branchId": str(d.branch)},
            headers=d.headers(DOCTOR),
        )
        assert sw_back.status_code == 200 and sw_back.json()["activeBranchId"] == str(d.branch)
        d.logins[DOCTOR] = (
            orig_doc_login[0],
            orig_doc_login[1],
            sw_back.json()["csrfToken"],
        )
        assert queue_command(d, 5, "CALL_NEXT", v2, 2, actor=DOCTOR).status_code == 200
        assert queue_command(d, 5, "COMPLETE", v2, 3, actor=DOCTOR).status_code == 200

        # 6. Branch grant revocation immediately terminates doctor read, write, and replay access.
        with d.setup.begin() as c:
            d.scope(c)
            c.execute(
                text(
                    "UPDATE branch_grants SET status='REVOKED' WHERE branch_id=:b "
                    "AND membership_id=(SELECT id FROM memberships "
                    "WHERE org_id=:o AND account_id=:a)"
                ),
                {"b": d.branch, "o": d.org, "a": d.actors[DOCTOR]},
            )
        for revoked_grant in (
            d.client.get("/api/v1/context", headers=d.headers(DOCTOR)),
            d.client.get(f"{d.base}/desk?day={day_5}", headers=d.headers(DOCTOR)),
            d.client.get(q_path, headers=d.headers(DOCTOR)),
            queue_command(d, 5, "DELAY", version=2, delay=5, actor=DOCTOR),
            queue_command(d, 5, "CALL_NEXT", v1, 2, actor=DOCTOR, key=call_key),
        ):
            assert revoked_grant.status_code == 401
            assert outcome(revoked_grant) == "SESSION_REVOKED"
            assert_no_leak(revoked_grant, *canaries)
    finally:
        d.logins[DOCTOR] = orig_doc_login
        cleanup_practitioner_session(d, prac_b, eng_b, sess_b)


def test_w01_w02_s03_doctor_denied_desk_and_role_boundaries(desk: Desk) -> None:
    """W01, W02 & S03: Doctor denied desk/directory/admin; reception, owner, operator & tenant."""
    d = desk
    op_acct = uuid4()
    west_org, west_branch = uuid4(), uuid4()
    with d.setup.begin() as c:
        d.scope(c)
        c.execute(
            text("UPDATE practitioners SET linked_account_id=:a WHERE id=:d"),
            {"a": d.actors[DOCTOR], "d": d.prac},
        )
        c.execute(
            text("INSERT INTO accounts(id,issuer,subject) VALUES(:a,'test',:sub)"),
            {"a": op_acct, "sub": str(op_acct)},
        )
        c.execute(
            text("INSERT INTO platform_operators(account_id,status) VALUES(:a,'ACTIVE')"),
            {"a": op_acct},
        )
        op_login = _make_session(
            c,
            acct_id=op_acct,
            realm="platform",
            mfa_strength="phishing_resistant",
        )
        c.execute(
            text(
                "INSERT INTO organizations(id,display_name,timezone,appointments_enabled) "
                "VALUES(:wo,'West Synthetic Clinic','Asia/Kolkata',true)"
            ),
            {"wo": west_org},
        )
        c.execute(
            text("SELECT set_config('app.org_id',:wo,true)"),
            {"wo": str(west_org)},
        )
        c.execute(
            text(
                "INSERT INTO branches(id,org_id,code,display_name) "
                "VALUES(:wb,:wo,'W1','West Main')"
            ),
            {"wb": west_branch, "wo": west_org},
        )
    op_idx = len(d.actors)
    d.actors.append(op_acct)
    d.logins.append(op_login)
    weak_owner_idx, _ = add_clinic_actor(d, "OWNER", mfa_strength="standard")
    west_idx, _ = add_clinic_actor(
        d, "RECEPTION", org_id=west_org, branch_id=west_branch, mfa_strength="standard"
    )

    try:
        pt_key = str(uuid4())
        pt_phone = "9000003303"
        pt_created = d.post(
            {"displayName": "Synthetic Boundary Patient", "phone": f"+91 {pt_phone}"},
            key=pt_key,
            actor=RECEPTION,
            path=f"{d.base}/patients",
        )
        assert pt_created.status_code == 201
        pt_id = pt_created.json()["patientId"]

        appt_key = str(uuid4())
        v_slot = book_visit(d, 2, pt_id, minute=0, actor=RECEPTION, key=appt_key).json()[
            "appointmentId"
        ]

        rec1_key = str(uuid4())
        v_tok1 = book_visit(d, 6, pt_id, actor=RECEPTION_ALT, key=rec1_key).json()["appointmentId"]
        v_tok2 = book_visit(d, 6, d.patients[5], actor=RECEPTION).json()["appointmentId"]
        assert queue_command(d, 6, "CHECK_IN", v_tok1, 1, actor=RECEPTION).status_code == 200

        # Positive proof: Linked doctor IS authorized for own queue read and DELAY on session 6.
        assert (
            d.client.get(
                f"{d.base}/sessions/{d.sessions[6]}/queue", headers=d.headers(DOCTOR)
            ).status_code
            == 200
        )
        assert queue_command(d, 6, "DELAY", version=1, delay=5, actor=DOCTOR).status_code == 200

        # 1. Linked doctor denied desk arrival, no-show, booking, cancel, move, lookup, directory.
        doc_checkin = queue_command(d, 6, "CHECK_IN", v_tok2, 1, actor=DOCTOR)
        assert doc_checkin.status_code == 403 and outcome(doc_checkin) == "FORBIDDEN_CAPABILITY"

        v_past = book_visit(d, 14, d.patients[6], actor=RECEPTION).json()["appointmentId"]
        with d.setup.begin() as c:
            d.scope(c)
            c.execute(
                text(
                    "UPDATE dated_sessions SET starts_at=now()-interval '2 hours',"
                    "ends_at=now()-interval '1 hour' WHERE id=:s"
                ),
                {"s": d.sessions[14]},
            )
        rec_past_q = d.client.get(
            f"{d.base}/sessions/{d.sessions[14]}/queue", headers=d.headers(RECEPTION)
        ).json()
        doc_past_q = d.client.get(
            f"{d.base}/sessions/{d.sessions[14]}/queue", headers=d.headers(DOCTOR)
        ).json()
        assert rec_past_q["items"][0]["canNoShow"] is True
        assert doc_past_q["items"][0]["canNoShow"] is False

        doc_noshow = queue_command(d, 14, "NO_SHOW", v_past, 1, actor=DOCTOR)
        assert doc_noshow.status_code == 403 and outcome(doc_noshow) == "FORBIDDEN_CAPABILITY"
        assert queue_command(d, 14, "NO_SHOW", v_past, 1, actor=RECEPTION).status_code == 200

        for doc_desk_denied in (
            d.post(d.body(4, 10), actor=DOCTOR),
            cancel_visit(d, v_slot, "PATIENT_REQUEST", 1, actor=DOCTOR),
            cancel_visit(d, v_tok1, "LEFT_BEFORE_CALL", 2, actor=DOCTOR),
            reschedule_visit(d, v_slot, 2, 1, minute=15, actor=DOCTOR),
            d.post(
                {"operation": "patient.create", "key": pt_key},
                actor=DOCTOR,
                path=f"{d.base}/operations/lookup",
            ),
            d.post(
                {"operation": "appointment.create", "key": appt_key},
                actor=DOCTOR,
                path=f"{d.base}/operations/lookup",
            ),
            d.post(
                {"displayName": "Doctor Register Attempt", "noPhoneReason": "Denied"},
                actor=DOCTOR,
                path=f"{d.base}/patients",
            ),
            d.client.post(
                f"{d.base}/patients/search",
                json={"query": pt_phone},
                headers=d.headers(DOCTOR),
            ),
        ):
            assert doc_desk_denied.status_code == 403
            assert outcome(doc_desk_denied) == "FORBIDDEN_CAPABILITY"

        rep_quote = d.client.get(
            f"{d.base}/sessions/{d.sessions[2]}/availability?replacementFor={v_slot}",
            headers=d.headers(DOCTOR),
        )
        assert rep_quote.status_code == 404 and outcome(rep_quote) == "NOT_FOUND"

        # 2. Both RECEPTION and DOCTOR denied owner-only session status, schedule, team, platform.
        sess_day = d.start + timedelta(days=40)
        leave_day = d.start + timedelta(days=41)
        for non_owner in (RECEPTION, DOCTOR):
            for owner_only in (
                patch_session(d, d.sessions[3], "PAUSED", 1, actor=non_owner),
                patch_session(d, d.sessions[3], "CLOSED", 1, actor=non_owner),
                d.post(
                    {
                        "engagementId": str(d.eng),
                        "startsAt": datetime.combine(sess_day, time(14, 0), TZ).isoformat(),
                        "endsAt": datetime.combine(sess_day, time(15, 0), TZ).isoformat(),
                        "capacity": 4,
                        "mode": "TOKEN",
                    },
                    actor=non_owner,
                    path=f"{d.base}/sessions",
                ),
                d.post(
                    {
                        "engagementId": str(d.eng),
                        "weekday": 1,
                        "startTimeLocal": "14:00",
                        "endTimeLocal": "15:00",
                        "mode": "TOKEN",
                        "capacity": 4,
                    },
                    actor=non_owner,
                    path=f"{d.base}/templates",
                ),
                d.post(
                    {
                        "fromDate": d.start.isoformat(),
                        "throughDate": (d.start + timedelta(days=7)).isoformat(),
                    },
                    actor=non_owner,
                    path=f"{d.base}/templates/{uuid4()}/generate",
                ),
                d.post(
                    {
                        "practitionerId": str(d.prac),
                        "startsAt": datetime.combine(leave_day, time(9, 0), TZ).isoformat(),
                        "endsAt": datetime.combine(leave_day, time(10, 0), TZ).isoformat(),
                        "reason": "Synthetic leave",
                    },
                    actor=non_owner,
                    path=f"{d.base}/leave",
                ),
                d.post(
                    {
                        "displayName": "Unauthorized Doctor",
                        "registrationAuthority": "Fixture",
                        "registrationNumber": f"REG-{non_owner}",
                    },
                    actor=non_owner,
                    path=f"{d.base}/practitioners",
                ),
                d.post(
                    {
                        "practitionerId": str(d.prac),
                        "feePaise": 40000,
                        "defaultMode": "TOKEN",
                        "branchIds": [str(d.branch)],
                    },
                    actor=non_owner,
                    path=f"{d.base}/engagements",
                ),
                d.client.get(f"{d.base}/team", headers=d.headers(non_owner)),
                d.post(
                    {
                        "role": "RECEPTION",
                        "branchIds": [str(d.branch)],
                        "intendedRecipientHint": str(uuid4()),
                    },
                    actor=non_owner,
                    path=f"{d.base}/invitations",
                ),
                d.post(
                    {"code": f"NOPE{non_owner}", "name": "Unauthorized Branch"},
                    actor=non_owner,
                    path="/api/v1/account/branches",
                ),
            ):
                assert owner_only.status_code == 403
                assert outcome(owner_only) == "FORBIDDEN_CAPABILITY"

            for platform_only in (
                d.client.get("/api/v1/platform/overview", headers=d.headers(non_owner)),
                d.post(
                    {"expectedVersion": 1, "status": "VERIFIED"},
                    actor=non_owner,
                    path=f"/api/v1/platform/practitioners/{d.prac}/verify",
                ),
            ):
                assert platform_only.status_code == 403
                assert outcome(platform_only) == "FORBIDDEN_REALM"

        # 3. Owner MFA assurance enforced; phishing-resistant owner controls session status.
        for weak_resp in (
            d.client.get(f"{d.base}/desk", headers=d.headers(weak_owner_idx)),
            d.client.get(
                f"{d.base}/sessions/{d.sessions[3]}/queue", headers=d.headers(weak_owner_idx)
            ),
            patch_session(d, d.sessions[3], "PAUSED", 1, actor=weak_owner_idx),
        ):
            assert weak_resp.status_code == 403
            assert outcome(weak_resp) == "MFA_STRENGTH_INSUFFICIENT"

        assert patch_session(d, d.sessions[3], "PAUSED", 1, actor=OWNER).status_code == 200
        assert patch_session(d, d.sessions[3], "OPEN", 2, actor=OWNER).status_code == 200
        assert patch_session(d, d.sessions[3], "CLOSED", 3, actor=OWNER).status_code == 200
        assert d.client.get(f"{d.base}/team", headers=d.headers(OWNER)).status_code == 200
        assert (
            outcome(d.client.get("/api/v1/platform/overview", headers=d.headers(OWNER)))
            == "FORBIDDEN_REALM"
        )

        # 4. Role downgrade (RECEPTION -> DOCTOR) revokes desk booking replay, lookup, and search.
        with d.setup.begin() as c:
            d.scope(c)
            c.execute(
                text(
                    "UPDATE branch_grants SET role='DOCTOR' WHERE branch_id=:b "
                    "AND membership_id=(SELECT id FROM memberships "
                    "WHERE org_id=:o AND account_id=:a)"
                ),
                {"b": d.branch, "o": d.org, "a": d.actors[RECEPTION_ALT]},
            )
        try:
            downgraded_body = {
                "sessionId": str(d.sessions[6]),
                "patientId": pt_id,
                "source": "WALK_IN",
                "expectedFeePaise": 50000,
            }
            for downgraded in (
                d.post(downgraded_body, rec1_key, actor=RECEPTION_ALT),
                d.post(
                    {"operation": "appointment.create", "key": rec1_key},
                    actor=RECEPTION_ALT,
                    path=f"{d.base}/operations/lookup",
                ),
                d.client.post(
                    f"{d.base}/patients/search",
                    json={"query": pt_phone},
                    headers=d.headers(RECEPTION_ALT),
                ),
                queue_command(d, 6, "CHECK_IN", v_tok2, 1, actor=RECEPTION_ALT),
            ):
                assert downgraded.status_code == 403
                assert outcome(downgraded) == "FORBIDDEN_CAPABILITY"
        finally:
            with d.setup.begin() as c:
                d.scope(c)
                c.execute(
                    text(
                        "UPDATE branch_grants SET role='RECEPTION' WHERE branch_id=:b "
                        "AND membership_id=(SELECT id FROM memberships "
                        "WHERE org_id=:o AND account_id=:a)"
                    ),
                    {"b": d.branch, "o": d.org, "a": d.actors[RECEPTION_ALT]},
                )

        # 5. Platform operator & cross-tenant staff isolation, disabled entitlement & pilot gates.
        op_overview = d.client.get("/api/v1/platform/overview", headers=d.headers(op_idx))
        assert op_overview.status_code == 200
        assert_no_leak(op_overview, "Boundary Patient", pt_phone, "3303", v_slot)
        for op_clinic in (
            d.client.get(f"{d.base}/desk", headers=d.headers(op_idx)),
            d.client.get(f"{d.base}/sessions/{d.sessions[6]}/queue", headers=d.headers(op_idx)),
            queue_command(d, 6, "CALL_NEXT", v_tok1, 2, actor=op_idx),
            d.client.post(
                f"{d.base}/patients/search",
                json={"query": pt_phone},
                headers=d.headers(op_idx),
            ),
            d.post(d.body(4, 15), actor=op_idx),
            patch_session(d, d.sessions[4], "PAUSED", 1, actor=op_idx),
        ):
            assert op_clinic.status_code == 403 and outcome(op_clinic) == "FORBIDDEN_REALM"

        for cross_tenant in (
            d.client.get(f"{d.base}/desk", headers=d.headers(west_idx)),
            d.client.get(f"{d.base}/sessions/{d.sessions[6]}/queue", headers=d.headers(west_idx)),
            queue_command(d, 6, "CHECK_IN", v_tok2, 1, actor=west_idx),
            d.client.get(
                f"{d.base}/sessions/{d.sessions[2]}/availability", headers=d.headers(west_idx)
            ),
            d.client.post(
                f"{d.base}/patients/search",
                json={"query": pt_phone},
                headers=d.headers(west_idx),
            ),
            d.post(d.body(4, 16), actor=west_idx),
            cancel_visit(d, v_slot, "PATIENT_REQUEST", 1, actor=west_idx),
            reschedule_visit(d, v_slot, 2, 1, minute=15, actor=west_idx),
            patch_session(d, d.sessions[4], "PAUSED", 1, actor=west_idx),
        ):
            assert cross_tenant.status_code == 404 and outcome(cross_tenant) == "NOT_FOUND"
            assert_no_leak(cross_tenant, "Boundary Patient", pt_phone, "3303")

        with d.setup.begin() as c:
            d.scope(c)
            c.execute(
                text("UPDATE organizations SET appointments_enabled=false WHERE id=:o"),
                {"o": d.org},
            )
        try:
            for role_actor in (RECEPTION, OWNER, DOCTOR):
                assert (
                    outcome(d.client.get(f"{d.base}/desk", headers=d.headers(role_actor)))
                    == "FEATURE_DISABLED"
                )
                assert (
                    outcome(
                        d.client.get(
                            f"{d.base}/sessions/{d.sessions[6]}/queue",
                            headers=d.headers(role_actor),
                        )
                    )
                    == "FEATURE_DISABLED"
                )
            assert (
                outcome(queue_command(d, 6, "CALL_NEXT", v_tok1, 2, actor=DOCTOR))
                == "FEATURE_DISABLED"
            )
            assert outcome(d.post(d.body(4, 17), actor=RECEPTION)) == "FEATURE_DISABLED"
            assert (
                outcome(patch_session(d, d.sessions[4], "PAUSED", 1, actor=OWNER))
                == "FEATURE_DISABLED"
            )
        finally:
            with d.setup.begin() as c:
                d.scope(c)
                c.execute(
                    text("UPDATE organizations SET appointments_enabled=true WHERE id=:o"),
                    {"o": d.org},
                )

        # Unauthenticated, Origin, CSRF, Idempotency-Key, and unmounted payment/correction/holds.
        assert d.client.get(f"{d.base}/desk").status_code == 401
        assert d.client.get(f"{d.base}/sessions/{d.sessions[6]}/queue").status_code == 401
        unauth_post = d.client.post(
            f"{d.base}/sessions/{d.sessions[6]}/queue",
            json={"action": "CALL_NEXT", "appointmentId": v_tok1, "expectedVersion": 2},
            headers={"Origin": ORIGIN, "Idempotency-Key": str(uuid4())},
        )
        assert unauth_post.status_code == 401 and outcome(unauth_post) == "AUTH_REQUIRED"

        for missing_hdr in ("Origin", CSRF_HEADER_NAME):
            doc_hdrs = d.headers(DOCTOR)
            del doc_hdrs[missing_hdr]
            assert (
                d.client.post(
                    f"{d.base}/sessions/{d.sessions[6]}/queue",
                    json={"action": "CALL_NEXT", "appointmentId": v_tok1, "expectedVersion": 2},
                    headers=doc_hdrs,
                ).status_code
                == 403
            )
            own_hdrs = d.headers(OWNER)
            del own_hdrs[missing_hdr]
            assert (
                d.client.patch(
                    f"{d.base}/sessions/{d.sessions[4]}",
                    json={"status": "PAUSED", "expectedVersion": 1},
                    headers=own_hdrs,
                ).status_code
                == 403
            )

        no_key_hdrs = {
            "Origin": ORIGIN,
            "Cookie": f"{SESSION_COOKIE_NAME}={d.logins[DOCTOR][1]}",
            CSRF_HEADER_NAME: d.logins[DOCTOR][2],
        }
        no_key_resp = d.client.post(
            f"{d.base}/sessions/{d.sessions[6]}/queue",
            json={"action": "CALL_NEXT", "appointmentId": v_tok1, "expectedVersion": 2},
            headers=no_key_hdrs,
        )
        assert no_key_resp.status_code == 422
        assert outcome(no_key_resp) == "IDEMPOTENCY_KEY_REQUIRED"

        assert (
            d.post(
                {"expectedVersion": 1, "amountPaise": 50000, "method": "CASH"},
                actor=RECEPTION,
                path=f"{d.path}/{v_slot}/payments",
            ).status_code
            == 404
        )
        assert (
            d.post(
                {"expectedVersion": 1, "reasonCode": "CALL_ENTERED_IN_ERROR"},
                actor=OWNER,
                path=f"{d.path}/{v_slot}/correct-call",
            ).status_code
            == 404
        )
        assert (
            d.post(
                {"patientId": pt_id, "sessionId": str(d.sessions[4]), "expectedFeePaise": 50000},
                actor=RECEPTION,
                path=f"{d.base}/holds",
            ).status_code
            == 404
        )
    finally:
        with d.setup.begin() as c:
            c.execute(text("DELETE FROM login_sessions WHERE active_org_id=:wo"), {"wo": west_org})
            c.execute(text("SELECT set_config('app.org_id',:wo,true)"), {"wo": str(west_org)})
            c.execute(text("DELETE FROM branch_grants WHERE org_id=:wo"), {"wo": west_org})
            c.execute(text("DELETE FROM memberships WHERE org_id=:wo"), {"wo": west_org})
            c.execute(text("DELETE FROM branches WHERE org_id=:wo"), {"wo": west_org})
            c.execute(text("DELETE FROM organizations WHERE id=:wo"), {"wo": west_org})
            c.execute(text("DELETE FROM platform_operators WHERE account_id=:op"), {"op": op_acct})
