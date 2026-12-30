"""M4 real loopback HTTP and PostgreSQL finance API tests (P06, 020, 021, A14, A17, T17)."""

import asyncio
from datetime import timedelta
from time import sleep
from unittest.mock import patch
from uuid import uuid4

import httpx
import psycopg
import pytest
from sqlalchemy import text

from app.modules.identity.security import CSRF_HEADER_NAME
from tests.security.test_m1_01_provisioning import _make_session
from tests.security.test_reservations import queue_command, serve_desk

pytestmark = [pytest.mark.security, pytest.mark.integration]

NUMERIC_TOTALS = (
    "visits",
    "completed",
    "bookedPaise",
    "outstandingPaise",
    "collectedPaise",
    "reversedPaise",
    "netPaise",
    "doctorPaise",
    "clinicPaise",
    "unallocatedPaise",
    "unearnedPaise",
    "reviewCount",
)


@pytest.fixture
def raw_desk():
    yield from serve_desk()


@pytest.fixture
def fdesk(raw_desk):
    d = raw_desk
    owner2, platform_actor, mem2 = uuid4(), uuid4(), uuid4()
    with d.setup.begin() as c:
        d.scope(c)
        for aid in (owner2, platform_actor):
            c.execute(
                text("INSERT INTO accounts(id,issuer,subject) VALUES(:a,'test',:s)"),
                {"a": aid, "s": str(aid)},
            )
        c.execute(
            text("INSERT INTO memberships(id,org_id,account_id) VALUES(:m,:o,:a)"),
            {"m": mem2, "o": d.org, "a": owner2},
        )
        c.execute(
            text(
                "INSERT INTO branch_grants(id,org_id,branch_id,membership_id,role) "
                "VALUES(gen_random_uuid(),:o,:b,:m,'OWNER')"
            ),
            {"o": d.org, "b": d.branch, "m": mem2},
        )
        c.execute(
            text("UPDATE practitioners SET linked_account_id=:a WHERE id=:d"),
            {"a": d.actors[3], "d": d.prac},
        )
        # logins: 0,1=RECEPTION, 2=OWNER1, 3=DOCTOR, 4=OWNER2, 5=OWNER1 stale MFA, 6=PLATFORM
        d.actors.extend([owner2, platform_actor])
        d.logins.append(
            _make_session(c, acct_id=owner2, realm="clinic", org_id=d.org, branch_id=d.branch)
        )
        d.logins.append(
            _make_session(
                c,
                acct_id=d.actors[2],
                realm="clinic",
                org_id=d.org,
                branch_id=d.branch,
                mfa_age_minutes=10,
            )
        )
        d.logins.append(_make_session(c, acct_id=platform_actor, realm="platform"))
    return d


def day_str(d, idx):
    return (d.start + timedelta(days=idx)).isoformat()


def get_visit(d, target, visit_id, actor=0, *, by_day=False):
    q = f"day={target}" if by_day else f"sessionId={d.sessions[target]}"
    r = d.client.get(f"{d.base}/payments?{q}", headers=d.headers(actor))
    assert r.status_code == 200 and r.headers.get("Cache-Control") == "no-store", r.text
    return next(v for v in r.json()["items"] if v["appointmentId"] == visit_id)


def act_body(v, action, *, amount=None, appt_ver=None, **extra):
    return {
        "action": action,
        "expectedVersion": v["version"],
        "appointmentVersion": v["appointmentVersion"] if appt_ver is None else appt_ver,
        "amountPaise": v["feePaise"] if amount is None else amount,
        **extra,
    }


def collect_body(v, method="CASH", ref=None, *, amount=None, appt_ver=None, verified=True):
    extra = {"method": method, "verified": verified}
    if ref is not None:
        extra["reference"] = ref
    return act_body(v, "COLLECT", amount=amount, appt_ver=appt_ver, **extra)


def pay_cmd(d, visit_id, body, *, actor=0, key=None):
    return d.post(body, key, actor, f"{d.base}/payments/{visit_id}")


def set_settings(d, scope, values, *, actor=2, eng=None):
    s_path = f"{d.base}/payments/settings"
    ver = d.client.get(s_path, headers=d.headers(2)).json()["version"]
    body = {"expectedVersion": ver, "scope": scope, "values": values}
    if eng is not None:
        body["engagementId"] = eng
    return d.post(body, actor=actor, path=s_path)


def race_http(d, jobs):
    async def launch():
        async with httpx.AsyncClient(base_url=d.url, timeout=12, trust_env=False) as client:
            gate = asyncio.Event()

            async def send(path, body, actor, key):
                await gate.wait()
                return await client.post(path, json=body, headers=d.headers(actor, key))

            tasks = [asyncio.create_task(send(*job)) for job in jobs]
            await asyncio.sleep(0)
            gate.set()
            return await asyncio.gather(*tasks)

    replies = list(asyncio.run(launch()))
    if any(r.status_code == 503 for r in replies):
        sleep(1)
        for i, (r, (path, body, actor, key)) in enumerate(zip(replies, jobs, strict=True)):
            if r.status_code == 503:
                assert r.headers.get("Retry-After") == "1"
                replies[i] = d.post(body, key, actor, path)
    return replies


def refund_visit(d, target, visit_id, *, by_day=False, req_actor=0, owner=2, method="CASH"):
    steps = (
        ("REQUEST", req_actor, {"reason": "Clinic service refund REF-700100"}),
        ("APPROVE", owner, {"reason": "Approved verified return"}),
        ("CLAIM", owner, {}),
    )
    for action, actor, extra in steps:
        v = get_visit(d, target, visit_id, actor, by_day=by_day)
        assert pay_cmd(d, visit_id, act_body(v, action, **extra), actor=actor).status_code == 200
    v = get_visit(d, target, visit_id, owner, by_day=by_day)
    assert v["state"] == "RETURNING" and v.get("claimId")
    extra = {"claimId": v["claimId"], "verified": True, "method": method}
    if method == "UPI":
        extra["reference"] = f"UPI-REV-{uuid4().hex[:8].upper()}"
    if method != v["method"]:
        extra["reason"] = "Owner verified alternate return"
    res = pay_cmd(d, visit_id, act_body(v, "REVERSE", **extra), actor=owner)
    assert res.status_code == 200, res.text
    return res.json()["id"]


def test_a17_roles_scope_headers_and_policy_hierarchy(fdesk):
    d = fdesk
    pat = d.post(
        {"displayName": "Synthetic Phone", "phone": "+919876543210"}, path=f"{d.base}/patients"
    )
    assert pat.status_code == 201
    vid = d.post({**d.body(1, 0, 0), "patientId": pat.json()["patientId"]}).json()["appointmentId"]
    s_path, r_path = f"{d.base}/payments/settings", f"{d.base}/payments/report?day={day_str(d, 1)}"
    l_path, w_path = f"{d.base}/payments?sessionId={d.sessions[1]}", f"{d.base}/payments/{vid}"

    for path in (l_path, s_path, r_path):
        assert d.client.get(path).status_code == 401
        assert d.client.get(path, headers=d.headers(3)).status_code == 403
        assert d.client.get(path, headers=d.headers(6)).status_code == 403
    assert d.client.get(s_path, headers=d.headers(0)).status_code == 403
    assert d.client.get(r_path, headers=d.headers(0)).status_code == 403
    v0 = get_visit(d, 1, vid)
    assert "9876543210" not in str(v0) and v0["appointmentVersion"] == 1 and v0["version"] == 0
    assert d.post(collect_body(v0), actor=3, path=w_path).status_code == 403
    assert d.post(collect_body(v0), actor=6, path=w_path).status_code == 403
    for hdr in ("Origin", CSRF_HEADER_NAME, "Idempotency-Key"):
        h = d.headers(2)
        del h[hdr]
        assert d.client.post(w_path, json=collect_body(v0), headers=h).status_code in (403, 422)
        assert d.client.post(s_path, json={}, headers=h).status_code in (403, 422)

    s = d.client.get(s_path, headers=d.headers(2)).json()
    assert s["clinic"]["enabled"] is True and s["clinic"]["timing"] == "BEFORE_CONSULTATION"
    assert set(s["clinic"]["methods"]) == {"CASH", "UPI"} and s["clinic"]["split"]["mode"] == "OFF"
    stale = set_settings(d, "BRANCH", {}, actor=5)
    assert stale.status_code == 403 and stale.json()["error"]["code"] == "STEP_UP_REQUIRED"
    assert set_settings(d, "BRANCH", {}, actor=0).status_code == 403
    assert set_settings(d, "CLINIC", {**s["clinic"], "methods": []}).status_code in (409, 422)
    assert set_settings(
        d, "BRANCH", {"split": {"mode": "PERCENT", "value": 10001}}
    ).status_code in (409, 422)
    bad_fix = set_settings(d, "DOCTOR", {"mode": "DOCTOR_FIXED", "value": 60000}, eng=str(d.eng))
    assert bad_fix.status_code in (409, 422)

    other_b = uuid4()
    with d.setup.begin() as c:
        d.scope(c)
        c.execute(
            text("INSERT INTO branches(id,org_id,code,display_name) VALUES(:b,:o,'B2','Two')"),
            {"b": other_b, "o": d.org},
        )
        c.execute(
            text(
                "INSERT INTO branch_grants(id,org_id,branch_id,membership_id,role) "
                "SELECT gen_random_uuid(),:o,:b,id,'RECEPTION' FROM memberships "
                "WHERE account_id=:a AND org_id=:o"
            ),
            {"o": d.org, "b": other_b, "a": d.actors[1]},
        )
        c.execute(
            text("UPDATE login_sessions SET active_branch_id=:b WHERE account_id=:a"),
            {"b": other_b, "a": d.actors[1]},
        )
    try:
        assert d.client.get(l_path, headers=d.headers(1)).status_code == 404
        assert d.post(collect_body(v0), actor=1, path=w_path).status_code == 404
        assert (
            d.client.get(l_path.replace(str(d.org), str(uuid4())), headers=d.headers(2)).status_code
            == 404
        )
        clinic_vals = {**s["clinic"], "split": {"mode": "PERCENT", "value": 6000}}
        assert set_settings(d, "CLINIC", clinic_vals).status_code == 403
        with d.setup.begin() as c:
            d.scope(c)
            c.execute(
                text(
                    "INSERT INTO branch_grants(id,org_id,branch_id,membership_id,role) "
                    "SELECT gen_random_uuid(),:o,:b,id,'OWNER' FROM memberships "
                    "WHERE account_id=:a AND org_id=:o"
                ),
                {"o": d.org, "b": other_b, "a": d.actors[2]},
            )
        assert set_settings(d, "CLINIC", clinic_vals).status_code == 200
    finally:
        with d.setup.begin() as c:
            d.scope(c)
            c.execute(
                text("UPDATE login_sessions SET active_branch_id=:b WHERE account_id=:a"),
                {"b": d.branch, "a": d.actors[1]},
            )
            c.execute(text("DELETE FROM branch_grants WHERE branch_id=:b"), {"b": other_b})
            c.execute(text("DELETE FROM branches WHERE id=:b"), {"b": other_b})

    ver = d.client.get(s_path, headers=d.headers(2)).json()["version"]
    b1 = {"expectedVersion": ver, "scope": "BRANCH", "values": {"timing": "FLEXIBLE"}}
    b2 = {"expectedVersion": ver, "scope": "BRANCH", "values": {"timing": "AFTER_CONSULTATION"}}
    r1, r2 = race_http(d, [(s_path, b1, 2, str(uuid4())), (s_path, b2, 4, str(uuid4()))])
    assert {r1.status_code, r2.status_code} == {200, 409}

    assert set_settings(d, "BRANCH", {"split": {"mode": "PERCENT", "value": 0}}).status_code == 200
    assert (
        set_settings(
            d, "DOCTOR", {"mode": "DOCTOR_FIXED", "value": 30000}, eng=str(d.eng)
        ).status_code
        == 200
    )
    assert set_settings(d, "DOCTOR", None, eng=str(d.eng)).status_code == 200
    assert set_settings(d, "BRANCH", {"enabled": False, "methods": ["CASH"]}).status_code == 200
    v_untracked = d.post(d.body(1, 1, 15)).json()["appointmentId"]
    assert get_visit(d, 1, v_untracked)["state"] == "UNTRACKED"
    v0_now = get_visit(d, 1, vid)
    assert v0_now["state"] == "DUE" and v0_now["timing"] == "BEFORE_CONSULTATION"
    assert v0_now["methods"] == ["CASH"]
    assert set_settings(d, "BRANCH", {}).status_code == 200


def test_a14_t17_collection_validation_recovery_and_revocation(fdesk):
    d = fdesk
    v1_id, v2_id, v3_id = [d.post(d.body(2, i, i * 15)).json()["appointmentId"] for i in range(3)]
    v1 = get_visit(d, 2, v1_id)
    for bad in (
        collect_body(v1, amount=0),
        collect_body(v1, amount=25000),
        collect_body(v1, amount=60000),
        collect_body(v1, verified=False),
        collect_body(v1, "CASH", "UPI-EXTRA-1"),
        collect_body(v1, "UPI"),
        collect_body(v1, "UPI", "bad!"),
    ):
        assert pay_cmd(d, v1_id, bad).status_code in (409, 422)

    assert queue_command(d, 2, "CHECK_IN", v1_id, 1).status_code == 200
    assert pay_cmd(d, v1_id, collect_body(v1, "UPI", "UPI-REF-1001")).status_code == 409
    v1 = get_visit(d, 2, v1_id)
    assert v1["appointmentVersion"] == 2
    assert pay_cmd(d, v1_id, collect_body(v1, "UPI", "UPI-REF-1001")).status_code == 200
    v2 = get_visit(d, 2, v2_id)
    assert pay_cmd(d, v2_id, collect_body(v2, "UPI", "UPI-REF-1001")).status_code == 409

    w_path = f"{d.base}/payments/{v2_id}"
    c1, c2 = race_http(
        d,
        [(w_path, collect_body(v2), 0, str(uuid4())), (w_path, collect_body(v2), 1, str(uuid4()))],
    )
    assert {c1.status_code, c2.status_code} == {200, 409}
    assert get_visit(d, 2, v2_id)["state"] == "PAID" and get_visit(d, 2, v2_id)["version"] == 1

    v3 = get_visit(d, 2, v3_id)
    key, body, real_commit = str(uuid4()), collect_body(v3), d.engine.dialect.do_commit

    def drop_after_commit(connection):
        real_commit(connection)
        connection.driver_connection.close()
        raise psycopg.OperationalError("simulated lost reply")

    with patch.object(d.engine.dialect, "do_commit", drop_after_commit):
        assert pay_cmd(d, v3_id, body, key=key).status_code == 503
    recovered = get_visit(d, 2, v3_id)
    assert recovered["state"] == "PAID" and recovered["receipt"]
    replayed = pay_cmd(d, v3_id, body, key=key)
    assert replayed.status_code == 200 and replayed.json()["id"] == recovered["receipt"]
    assert pay_cmd(d, v3_id, collect_body(v3, "UPI", "UPI-DIFF-99"), key=key).status_code == 422

    grant_sql = (
        "UPDATE branch_grants SET status=:st WHERE membership_id=("
        "SELECT id FROM memberships WHERE account_id=:a AND org_id=:o)"
    )
    with d.setup.begin() as c:
        d.scope(c)
        c.execute(text(grant_sql), {"st": "REVOKED", "a": d.actors[0], "o": d.org})
    try:
        q_url = f"{d.base}/payments?sessionId={d.sessions[2]}"
        assert d.client.get(q_url, headers=d.headers(0)).status_code == 401
        assert pay_cmd(d, v3_id, body, actor=0, key=key).status_code == 401
    finally:
        with d.setup.begin() as c:
            d.scope(c)
            c.execute(text(grant_sql), {"st": "ACTIVE", "a": d.actors[0], "o": d.org})


def test_t17_concurrent_money_vs_cancel_move_and_noshow(fdesk):
    d = fdesk
    cancel_req = lambda ver, rsn="PATIENT_REQUEST": {  # noqa: E731
        "targetStatus": "CANCELLED",
        "reason": rsn,
        "expectedVersion": ver,
    }
    move_req = lambda dst, ver: {  # noqa: E731
        "sessionId": str(d.sessions[dst]),
        "expectedVersion": ver,
        "expectedFeePaise": 50000,
    }

    vc_id = d.post(d.body(3, 0)).json()["appointmentId"]
    vc = get_visit(d, 3, vc_id)
    rp, rc = race_http(
        d,
        [
            (f"{d.base}/payments/{vc_id}", collect_body(vc), 0, str(uuid4())),
            (
                f"{d.path}/{vc_id}/transitions",
                cancel_req(vc["appointmentVersion"]),
                1,
                str(uuid4()),
            ),
        ],
    )
    assert {rp.status_code, rc.status_code} == {200, 409}
    vc_now = get_visit(d, day_str(d, 3), vc_id, by_day=True)
    if rp.status_code == 200:
        assert (
            d.post(
                cancel_req(vc_now["appointmentVersion"]), path=f"{d.path}/{vc_id}/transitions"
            ).status_code
            == 409
        )
        refund_visit(d, day_str(d, 3), vc_id, by_day=True)
        vc_rev = get_visit(d, day_str(d, 3), vc_id, by_day=True)
        assert (
            d.post(
                cancel_req(vc_rev["appointmentVersion"]), path=f"{d.path}/{vc_id}/transitions"
            ).status_code
            == 200
        )
    else:
        assert vc_now["status"] == "CANCELLED" and vc_now["state"] == "VOID"
        assert pay_cmd(d, vc_id, collect_body(vc_now)).status_code == 409

    vm_id = d.post(d.body(4, 0)).json()["appointmentId"]
    vm = get_visit(d, 4, vm_id)
    rp, rm = race_http(
        d,
        [
            (f"{d.base}/payments/{vm_id}", collect_body(vm), 0, str(uuid4())),
            (
                f"{d.path}/{vm_id}/reschedule",
                move_req(5, vm["appointmentVersion"]),
                1,
                str(uuid4()),
            ),
        ],
    )
    assert {rp.status_code, rm.status_code} == {200, 409}
    vm_now = get_visit(d, day_str(d, 4), vm_id, by_day=True)
    if rp.status_code == 200:
        assert (
            d.post(
                move_req(5, vm_now["appointmentVersion"]), path=f"{d.path}/{vm_id}/reschedule"
            ).status_code
            == 409
        )
        refund_visit(d, day_str(d, 4), vm_id, by_day=True)
        vm_rev = get_visit(d, day_str(d, 4), vm_id, by_day=True)
        assert (
            d.post(
                move_req(5, vm_rev["appointmentVersion"]), path=f"{d.path}/{vm_id}/reschedule"
            ).status_code
            == 200
        )
    else:
        assert vm_now["status"] == "RESCHEDULED" and vm_now["state"] == "VOID"
        assert pay_cmd(d, vm_id, collect_body(vm_now)).status_code == 409

    vn_id = d.post(d.body(6, 0)).json()["appointmentId"]
    vp_id = d.post(d.body(11, 0)).json()["appointmentId"]
    assert pay_cmd(d, vp_id, collect_body(get_visit(d, 11, vp_id))).status_code == 200
    with d.setup.begin() as c:
        d.scope(c)
        c.execute(
            text(
                "UPDATE dated_sessions SET starts_at=now()-interval '2 hours', "
                "ends_at=now()-interval '1 hour' WHERE id=:s"
            ),
            {"s": d.sessions[6]},
        )
    vn = get_visit(d, 6, vn_id)
    ns_body = {
        "action": "NO_SHOW",
        "appointmentId": vn_id,
        "expectedVersion": vn["appointmentVersion"],
    }
    rp, rn = race_http(
        d,
        [
            (f"{d.base}/payments/{vn_id}", collect_body(vn), 0, str(uuid4())),
            (f"{d.base}/sessions/{d.sessions[6]}/queue", ns_body, 1, str(uuid4())),
        ],
    )
    assert {rp.status_code, rn.status_code} == {200, 409}
    if rp.status_code == 200:
        vn_p = get_visit(d, 6, vn_id)
        assert queue_command(d, 6, "NO_SHOW", vn_id, vn_p["appointmentVersion"]).status_code == 409
        refund_visit(d, 6, vn_id)
        vn_r = get_visit(d, 6, vn_id)
        assert queue_command(d, 6, "NO_SHOW", vn_id, vn_r["appointmentVersion"]).status_code == 200

    vp = get_visit(d, 11, vp_id)
    assert (
        d.post(
            move_req(12, vp["appointmentVersion"]), path=f"{d.path}/{vp_id}/reschedule"
        ).status_code
        == 409
    )
    assert queue_command(d, 11, "CHECK_IN", vp_id, vp["appointmentVersion"]).status_code == 200
    for step, actor, extra in (
        ("REQUEST", 0, {"reason": "Left early REF-110011"}),
        ("APPROVE", 2, {"reason": "Approved departure refund"}),
        ("CLAIM", 2, {}),
    ):
        cur = get_visit(d, 11, vp_id, actor)
        assert pay_cmd(d, vp_id, act_body(cur, step, **extra), actor=actor).status_code == 200
        chk = get_visit(d, 11, vp_id, 2)
        c_res = d.post(
            cancel_req(chk["appointmentVersion"], "LEFT_BEFORE_CALL"),
            path=f"{d.path}/{vp_id}/transitions",
        )
        assert c_res.status_code == 409
    chk = get_visit(d, 11, vp_id, 2)
    rev_req = act_body(chk, "REVERSE", claimId=chk["claimId"], verified=True, method="CASH")
    assert pay_cmd(d, vp_id, rev_req, actor=2).status_code == 200
    done = get_visit(d, 11, vp_id, 2)
    c_ok = d.post(
        cancel_req(done["appointmentVersion"], "LEFT_BEFORE_CALL"),
        path=f"{d.path}/{vp_id}/transitions",
    )
    assert c_ok.status_code == 200
    hist = get_visit(d, day_str(d, 11), vp_id, by_day=True)
    assert hist["status"] == "CANCELLED" and hist["state"] == "REVERSED" and hist["refundReceipt"]


def test_a14_a17_claims_reversals_dual_control_and_uncertain_review(fdesk):
    d = fdesk
    pol = {"ownerOnly": True, "dual": True, "evidence": True, "allowAlternate": True}
    assert set_settings(d, "BRANCH", pol).status_code == 200
    vid = d.post(d.body(13, 0)).json()["appointmentId"]
    assert (
        pay_cmd(d, vid, collect_body(get_visit(d, 13, vid), "UPI", "UPI-CLM-0001")).status_code
        == 200
    )
    assert not get_visit(d, 13, vid, 0)["canRequest"] and get_visit(d, 13, vid, 2)["canRequest"]
    vp = get_visit(d, 13, vid, 2)
    assert (
        pay_cmd(d, vid, act_body(vp, "REQUEST", reason="Ref REF-500100"), actor=0).status_code
        == 403
    )
    assert pay_cmd(d, vid, act_body(vp, "REQUEST", reason="abc"), actor=2).status_code in (409, 422)
    assert (
        pay_cmd(d, vid, act_body(vp, "REQUEST", reason="Issue REF-500100"), actor=2).status_code
        == 200
    )

    vr = get_visit(d, 13, vid, 4)
    assert pay_cmd(d, vid, act_body(vr, "APPROVE", reason="Nope"), actor=0).status_code == 403
    stale = pay_cmd(d, vid, act_body(vr, "APPROVE", reason="Stale"), actor=5)
    assert stale.status_code == 403 and stale.json()["error"]["code"] == "STEP_UP_REQUIRED"
    assert not get_visit(d, 13, vid, 2)["canApprove"] and vr["canApprove"]
    assert pay_cmd(d, vid, act_body(vr, "APPROVE", reason="Self"), actor=2).status_code in (
        403,
        409,
    )
    assert pay_cmd(d, vid, act_body(vr, "REJECT", reason="Delivered"), actor=4).status_code == 200
    assert get_visit(d, 13, vid, 2)["state"] == "PAID"

    assert set_settings(d, "BRANCH", {**pol, "ownerOnly": False}).status_code == 200
    vp2 = get_visit(d, 13, vid, 0)
    assert (
        pay_cmd(d, vid, act_body(vp2, "REQUEST", reason="Desk REF-500200"), actor=0).status_code
        == 200
    )
    va = get_visit(d, 13, vid, 2)
    app_body = act_body(va, "APPROVE", reason="Dual approved")
    a1, a2 = race_http(
        d,
        [
            (f"{d.base}/payments/{vid}", app_body, 2, str(uuid4())),
            (f"{d.base}/payments/{vid}", app_body, 4, str(uuid4())),
        ],
    )
    assert {a1.status_code, a2.status_code} == {200, 409}

    vc = get_visit(d, 13, vid, 2)
    clm_body = act_body(vc, "CLAIM")
    c1, c2 = race_http(
        d,
        [
            (f"{d.base}/payments/{vid}", clm_body, 2, str(uuid4())),
            (f"{d.base}/payments/{vid}", clm_body, 4, str(uuid4())),
        ],
    )
    assert {c1.status_code, c2.status_code} == {200, 409}
    winner, loser = (2, 4) if c1.status_code == 200 else (4, 2)
    vw = get_visit(d, 13, vid, winner)
    assert vw["claimId"] and get_visit(d, 13, vid, loser).get("claimId") is None
    assert get_visit(d, 13, vid, 0).get("claimId") is None
    wrong_owner = act_body(
        vw, "REVERSE", claimId=vw["claimId"], verified=True, method="CASH", reason="Alt"
    )
    assert pay_cmd(d, vid, wrong_owner, actor=loser).status_code in (403, 409)

    assert (
        pay_cmd(d, vid, act_body(vw, "UNCERTAIN", reason="UPI timeout"), actor=winner).status_code
        == 200
    )
    v_rev = get_visit(d, 13, vid, winner)
    assert v_rev["state"] == "REVIEW"
    assert pay_cmd(d, vid, act_body(v_rev, "CLAIM"), actor=loser).status_code == 409
    res_req = act_body(v_rev, "RESUME", reason="Bank statement confirmed return", verified=True)
    assert pay_cmd(d, vid, res_req, actor=loser).status_code == 200
    v_res = get_visit(d, 13, vid, loser)
    assert v_res["state"] == "RETURNING" and v_res["claimId"] and v_res["claimId"] != vw["claimId"]
    no_rsn = act_body(v_res, "REVERSE", claimId=v_res["claimId"], verified=True, method="CASH")
    assert pay_cmd(d, vid, no_rsn, actor=loser).status_code in (409, 422)
    rev_body = act_body(
        v_res,
        "REVERSE",
        claimId=v_res["claimId"],
        verified=True,
        method="CASH",
        reason="Cash handover",
    )
    rv1, rv2 = race_http(
        d,
        [
            (f"{d.base}/payments/{vid}", rev_body, loser, str(uuid4())),
            (f"{d.base}/payments/{vid}", rev_body, loser, str(uuid4())),
        ],
    )
    assert {rv1.status_code, rv2.status_code} == {200, 409}
    v_final = get_visit(d, 13, vid, loser)
    assert v_final["state"] == "REVERSED" and v_final["refundReceipt"]
    assert pay_cmd(d, vid, collect_body(v_final), actor=0).status_code == 409


def test_a17_commission_splits_recognition_orders_and_reports(fdesk):
    d = fdesk
    with d.setup.begin() as c:
        d.scope(c)
        today = c.scalar(
            text("SELECT (clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date")
        ).isoformat()
        c.execute(
            text(
                "UPDATE dated_sessions SET "
                "service_date=(clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date, "
                "starts_at=GREATEST(clock_timestamp()-interval '5 minutes', "
                "((clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date + time '00:00:01') "
                "AT TIME ZONE 'Asia/Kolkata'), "
                "ends_at=LEAST(clock_timestamp()+interval '50 minutes', "
                "((clock_timestamp() AT TIME ZONE 'Asia/Kolkata')::date + time '23:59:59') "
                "AT TIME ZONE 'Asia/Kolkata') WHERE id=:s"
            ),
            {"s": d.sessions[7]},
        )

    def set_fee(paise):
        with d.setup.begin() as c:
            d.scope(c)
            c.execute(
                text("UPDATE practitioner_engagements SET fee_paise=:f WHERE id=:e"),
                {"f": paise, "e": d.eng},
            )

    def complete_visit(vid):
        for act, actor in (("CHECK_IN", 0), ("CALL_NEXT", 3), ("COMPLETE", 3)):
            v = get_visit(d, 7, vid)
            assert (
                queue_command(d, 7, act, vid, v["appointmentVersion"], actor=actor).status_code
                == 200
            )

    def report(day=today):
        r = d.client.get(f"{d.base}/payments/report?day={day}", headers=d.headers(2))
        assert r.status_code == 200
        return r.json()

    assert (
        set_settings(d, "BRANCH", {"split": {"mode": "PERCENT", "value": 7000}}).status_code == 200
    )
    v1 = d.post(d.body(7, 0)).json()["appointmentId"]
    c1_id = pay_cmd(d, v1, collect_body(get_visit(d, 7, v1))).json()["id"]
    assert report()["total"]["unearnedPaise"] == 50000 and report()["total"]["doctorPaise"] == 0
    complete_visit(v1)
    assert report()["total"]["unearnedPaise"] == 0 and report()["total"]["doctorPaise"] == 35000

    set_fee(50001)
    pol2 = {"timing": "AFTER_CONSULTATION", "split": {"mode": "PERCENT", "value": 5000}}
    assert set_settings(d, "BRANCH", pol2).status_code == 200
    v2 = d.post({**d.body(7, 1), "expectedFeePaise": 50001}).json()["appointmentId"]
    complete_visit(v2)
    assert (
        report()["total"]["outstandingPaise"] == 50001 and report()["total"]["doctorPaise"] == 35000
    )
    assert (
        pay_cmd(d, v2, collect_body(get_visit(d, 7, v2), "UPI", "UPI-RPT-0002")).status_code == 200
    )
    assert report()["total"]["doctorPaise"] == 60001 and report()["total"]["clinicPaise"] == 40000

    set_fee(50000)
    splits = (
        {"mode": "DOCTOR_FIXED", "value": 32000},
        {"mode": "CLINIC_FIXED", "value": 12000},
        {"mode": "OFF", "value": 0},
    )
    for idx, split in enumerate(splits, start=2):
        assert set_settings(d, "BRANCH", {"split": split}).status_code == 200
        vid = d.post(d.body(7, idx)).json()["appointmentId"]
        assert pay_cmd(d, vid, collect_body(get_visit(d, 7, vid))).status_code == 200
        complete_visit(vid)

    set_fee(0)
    v_free = d.post({**d.body(7, 5), "expectedFeePaise": 0}).json()["appointmentId"]
    vf = get_visit(d, 7, v_free)
    assert vf["state"] == "FREE" and pay_cmd(d, v_free, collect_body(vf)).status_code in (409, 422)
    complete_visit(v_free)

    # Pre-recognition refund (uncompleted) + post-recognition refund after policy edit.
    set_fee(50000)
    assert (
        set_settings(d, "BRANCH", {"split": {"mode": "PERCENT", "value": 1000}}).status_code == 200
    )
    v_pre = d.post(d.body(7, 6)).json()["appointmentId"]
    assert pay_cmd(d, v_pre, collect_body(get_visit(d, 7, v_pre))).status_code == 200
    assert report()["total"]["unearnedPaise"] == 50000
    # Pending request & approval never alter net cash before REVERSE.
    vp_req = get_visit(d, 7, v_pre)
    assert (
        pay_cmd(d, v_pre, act_body(vp_req, "REQUEST", reason="Cancel REF-770011")).status_code
        == 200
    )
    vp_app = get_visit(d, 7, v_pre, 2)
    assert (
        pay_cmd(d, v_pre, act_body(vp_app, "APPROVE", reason="Approved"), actor=2).status_code
        == 200
    )
    assert report()["total"]["reversedPaise"] == 0
    vp_clm = get_visit(d, 7, v_pre, 2)
    assert pay_cmd(d, v_pre, act_body(vp_clm, "CLAIM"), actor=2).status_code == 200
    vp_rev = get_visit(d, 7, v_pre, 2)
    assert (
        pay_cmd(
            d,
            v_pre,
            act_body(vp_rev, "REVERSE", claimId=vp_rev["claimId"], verified=True, method="CASH"),
            actor=2,
        ).status_code
        == 200
    )
    assert report()["total"]["unearnedPaise"] == 0

    r1_id = refund_visit(d, 7, v1)
    rep = report()
    tot = rep["total"]
    assert (
        tot["doctorPaise"] == 25001 + 32000 + 38000 and tot["clinicPaise"] == 25000 + 18000 + 12000
    )
    assert (
        tot["unallocatedPaise"] == 50000
        and tot["reversedPaise"] == 100000
        and tot["reviewCount"] >= 1
    )
    assert tot["collectedPaise"] - tot["reversedPaise"] == tot["netPaise"] == 200001
    assert (
        tot["netPaise"]
        == tot["doctorPaise"] + tot["clinicPaise"] + tot["unallocatedPaise"] + tot["unearnedPaise"]
    )
    for field in NUMERIC_TOTALS:
        assert sum(row[field] for row in rep["rows"]) == tot[field]
    assert {c1_id, r1_id} <= {e["id"] for e in rep["entries"]}
    assert all(e["amountPaise"] > 0 and e["method"] in ("CASH", "UPI") for e in rep["entries"])

    future = day_str(d, 8)
    vf_paid = d.post(d.body(8, 7)).json()["appointmentId"]
    assert pay_cmd(d, vf_paid, collect_body(get_visit(d, 8, vf_paid))).status_code == 200
    rep_future = report(future)
    assert rep_future["total"]["visits"] == 1 and rep_future["total"]["bookedPaise"] == 50000
    assert (
        rep_future["total"]["collectedPaise"] == 0 and rep_future["total"]["outstandingPaise"] == 0
    )
    assert report(today)["total"]["collectedPaise"] == tot["collectedPaise"] + 50000
