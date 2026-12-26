"""M1-02 practitioner verification and branch engagement tests (PRC01-PRC06, A03, S03)."""

import os
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.infrastructure.database import get_db_session
from app.main import create_app
from app.modules.identity.security import (
    CSRF_HEADER_NAME,
    SESSION_COOKIE_NAME,
    generate_opaque_token,
)
from tests.security.test_m1_01_provisioning import _make_session

ORIGIN = "http://localhost:3000"


@pytest.mark.security
@pytest.mark.integration
def test_m1_02_practitioner_verification_and_restricted_views() -> None:
    app_url = os.environ.get("TEST_DATABASE_URL")
    migrator_url = os.environ.get(
        "TEST_MIGRATION_DATABASE_URL",
        "postgresql+psycopg://clinic_migrator:local_dev_only@127.0.0.1:5433/clinic_test",
    )
    assert app_url, "TEST_DATABASE_URL must be set."
    app_engine = create_engine(app_url, pool_pre_ping=True)
    migrator_engine = create_engine(migrator_url, pool_pre_ping=True)

    org_e, org_w = uuid4(), uuid4()
    br_e, br_w = uuid4(), uuid4()
    acct_op, acct_own, acct_doc, acct_doc2 = uuid4(), uuid4(), uuid4(), uuid4()
    mem_own, mem_doc = uuid4(), uuid4()
    prac_id: UUID | None = None
    prac2_id: UUID | None = None

    with migrator_engine.begin() as conn:
        for aid, p in (
            (acct_op, "op"),
            (acct_own, "own"),
            (acct_doc, "doc"),
            (acct_doc2, "doc2"),
        ):
            conn.execute(
                text(
                    "INSERT INTO accounts (id, issuer, subject) "
                    "VALUES (:id, 'https://idp.test.example', :s)"
                ),
                {"id": aid, "s": f"{p}_{aid.hex}"},
            )
        conn.execute(
            text("INSERT INTO platform_operators (account_id, status) VALUES (:a, 'ACTIVE')"),
            {"a": acct_op},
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
        conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_e)})
        for mid, aid, role in ((mem_own, acct_own, "OWNER"), (mem_doc, acct_doc, "DOCTOR")):
            conn.execute(
                text("INSERT INTO memberships (id, org_id, account_id) VALUES (:m, :o, :a)"),
                {"m": mid, "o": org_e, "a": aid},
            )
            conn.execute(
                text(
                    "INSERT INTO branch_grants (id, org_id, branch_id, membership_id, role) "
                    "VALUES (:id, :o, :b, :m, :r)"
                ),
                {"id": uuid4(), "o": org_e, "b": br_e, "m": mid, "r": role},
            )
        _, op_sess, op_csrf = _make_session(conn, acct_id=acct_op, realm="platform")
        _, own_sess, own_csrf = _make_session(
            conn, acct_id=acct_own, realm="clinic", org_id=org_e, branch_id=br_e
        )
        _, doc_sess, _ = _make_session(
            conn,
            acct_id=acct_doc,
            realm="clinic",
            org_id=org_e,
            branch_id=br_e,
            mfa_strength="standard",
        )

    app = create_app()

    def _override_db():  # type: ignore[no-untyped-def]
        with Session(app_engine) as s:
            yield s

    app.dependency_overrides[get_db_session] = _override_db
    client = TestClient(app, base_url="https://localhost:3000")

    try:
        # PRC01: Owner registers practitioner -> PENDING; engagement blocked (409).
        client.cookies.set(SESSION_COOKIE_NAME, own_sess)
        p_res = client.post(
            f"/api/v1/organizations/{org_e}/branches/{br_e}/practitioners",
            json={
                "displayName": "Dr. Synthetic One",
                "registrationAuthority": "TEST-COUNCIL",
                "registrationNumber": f"REG-{uuid4().hex[:8]}",
            },
            headers={
                "Origin": ORIGIN,
                CSRF_HEADER_NAME: own_csrf,
                "Idempotency-Key": generate_opaque_token(16),
            },
        )
        assert p_res.status_code == 201, p_res.text
        prac_id = UUID(p_res.json()["practitionerId"])
        assert p_res.json()["verificationStatus"] == "PENDING"

        blocked = client.post(
            f"/api/v1/organizations/{org_e}/branches/{br_e}/engagements",
            json={
                "practitionerId": str(prac_id),
                "feePaise": 50000,
                "defaultMode": "TOKEN",
                "branchIds": [str(br_e)],
            },
            headers={
                "Origin": ORIGIN,
                CSRF_HEADER_NAME: own_csrf,
                "Idempotency-Key": generate_opaque_token(16),
            },
        )
        assert blocked.status_code == 409
        assert blocked.json()["error"]["code"] == "PRACTITIONER_NOT_VERIFIED"

        # PRC02: Owner cannot verify practitioner (403 FORBIDDEN_REALM).
        forbid = client.post(
            f"/api/v1/platform/practitioners/{prac_id}/verify",
            json={"expectedVersion": 1, "status": "VERIFIED"},
            headers={
                "Origin": ORIGIN,
                CSRF_HEADER_NAME: own_csrf,
                "Idempotency-Key": generate_opaque_token(16),
            },
        )
        assert forbid.status_code == 403
        assert forbid.json()["error"]["code"] == "FORBIDDEN_REALM"

        # PRC03: Operator verifies practitioner & links account; duplicate link rejected 409.
        client.cookies.clear()
        client.cookies.set(SESSION_COOKIE_NAME, op_sess)
        ver = client.post(
            f"/api/v1/platform/practitioners/{prac_id}/verify",
            json={"expectedVersion": 1, "status": "VERIFIED", "linkedAccountId": str(acct_doc)},
            headers={
                "Origin": ORIGIN,
                CSRF_HEADER_NAME: op_csrf,
                "Idempotency-Key": generate_opaque_token(16),
            },
        )
        assert ver.status_code == 200, ver.text
        assert ver.json()["verificationStatus"] == "VERIFIED"

        client.cookies.clear()
        client.cookies.set(SESSION_COOKIE_NAME, own_sess)
        p2 = client.post(
            f"/api/v1/organizations/{org_e}/branches/{br_e}/practitioners",
            json={
                "displayName": "Dr. Synthetic Two",
                "registrationAuthority": "TEST-COUNCIL",
                "registrationNumber": f"REG-{uuid4().hex[:8]}",
            },
            headers={
                "Origin": ORIGIN,
                CSRF_HEADER_NAME: own_csrf,
                "Idempotency-Key": generate_opaque_token(16),
            },
        )
        assert p2.status_code == 201
        prac2_id = UUID(p2.json()["practitionerId"])

        client.cookies.clear()
        client.cookies.set(SESSION_COOKIE_NAME, op_sess)
        dup_link = client.post(
            f"/api/v1/platform/practitioners/{prac2_id}/verify",
            json={"expectedVersion": 1, "status": "VERIFIED", "linkedAccountId": str(acct_doc)},
            headers={
                "Origin": ORIGIN,
                CSRF_HEADER_NAME: op_csrf,
                "Idempotency-Key": generate_opaque_token(16),
            },
        )
        assert dup_link.status_code == 409
        assert dup_link.json()["error"]["code"] == "ACCOUNT_ALREADY_LINKED"

        # PRC04: Owner engages verified practitioner for own branch; foreign branch rejected 404.
        client.cookies.clear()
        client.cookies.set(SESSION_COOKIE_NAME, own_sess)
        foreign = client.post(
            f"/api/v1/organizations/{org_e}/branches/{br_e}/engagements",
            json={
                "practitionerId": str(prac_id),
                "feePaise": 50000,
                "defaultMode": "TOKEN",
                "branchIds": [str(br_w)],
            },
            headers={
                "Origin": ORIGIN,
                CSRF_HEADER_NAME: own_csrf,
                "Idempotency-Key": generate_opaque_token(16),
            },
        )
        assert foreign.status_code == 404

        eng = client.post(
            f"/api/v1/organizations/{org_e}/branches/{br_e}/engagements",
            json={
                "practitionerId": str(prac_id),
                "feePaise": 50000,
                "defaultMode": "TOKEN",
                "branchIds": [str(br_e)],
            },
            headers={
                "Origin": ORIGIN,
                CSRF_HEADER_NAME: own_csrf,
                "Idempotency-Key": generate_opaque_token(16),
            },
        )
        assert eng.status_code == 201, eng.text
        assert eng.json()["feePaise"] == 50000

        # PRC05: Doctor listing excludes feePaise (S03).
        client.cookies.clear()
        client.cookies.set(SESSION_COOKIE_NAME, doc_sess)
        doc_list = client.get(f"/api/v1/organizations/{org_e}/branches/{br_e}/engagements")
        assert doc_list.status_code == 200
        assert len(doc_list.json()) == 1
        assert "feePaise" not in doc_list.json()[0]

        # PRC06: Operator suspends prac2; owner cannot engage suspended practitioner.
        client.cookies.clear()
        client.cookies.set(SESSION_COOKIE_NAME, op_sess)
        susp = client.post(
            f"/api/v1/platform/practitioners/{prac2_id}/verify",
            json={"expectedVersion": 1, "status": "SUSPENDED"},
            headers={
                "Origin": ORIGIN,
                CSRF_HEADER_NAME: op_csrf,
                "Idempotency-Key": generate_opaque_token(16),
            },
        )
        assert susp.status_code == 200
        client.cookies.clear()
        client.cookies.set(SESSION_COOKIE_NAME, own_sess)
        eng_susp = client.post(
            f"/api/v1/organizations/{org_e}/branches/{br_e}/engagements",
            json={
                "practitionerId": str(prac2_id),
                "feePaise": 40000,
                "defaultMode": "SLOT",
                "branchIds": [str(br_e)],
            },
            headers={
                "Origin": ORIGIN,
                CSRF_HEADER_NAME: own_csrf,
                "Idempotency-Key": generate_opaque_token(16),
            },
        )
        assert eng_susp.status_code == 409
        assert eng_susp.json()["error"]["code"] == "PRACTITIONER_NOT_VERIFIED"
    finally:
        with migrator_engine.begin() as conn:
            accts = [acct_op, acct_own, acct_doc, acct_doc2]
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
            conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_e)})
            conn.execute(
                text("DELETE FROM engagement_branch_assignments WHERE org_id = :o"), {"o": org_e}
            )
            conn.execute(
                text("DELETE FROM practitioner_engagements WHERE org_id = :o"), {"o": org_e}
            )
            for pid in (prac_id, prac2_id):
                if pid is not None:
                    conn.execute(text("DELETE FROM practitioners WHERE id = :p"), {"p": pid})
            conn.execute(text("DELETE FROM branch_grants WHERE org_id = :o"), {"o": org_e})
            conn.execute(text("DELETE FROM memberships WHERE org_id = :o"), {"o": org_e})
            conn.execute(
                text("DELETE FROM branches WHERE org_id IN (:e, :w)"), {"e": org_e, "w": org_w}
            )
            conn.execute(
                text("DELETE FROM organizations WHERE id IN (:e, :w)"), {"e": org_e, "w": org_w}
            )
            conn.execute(
                text("DELETE FROM platform_operators WHERE account_id = :a"), {"a": acct_op}
            )
            conn.execute(text("DELETE FROM accounts WHERE id = ANY(:a)"), {"a": accts})
        app_engine.dispose()
        migrator_engine.dispose()
