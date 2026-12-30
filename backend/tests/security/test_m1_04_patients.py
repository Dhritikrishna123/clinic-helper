"""M1-04 patient registration, shared-phone disambiguation, anti-enumeration, and audit tests."""

import os
from unittest.mock import patch
from uuid import uuid4

import psycopg
import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, event, text
from sqlalchemy.orm import Session

from app.infrastructure.database import get_db_session
from app.main import create_app
from app.modules.identity.security import (
    CSRF_HEADER_NAME,
    SESSION_COOKIE_NAME,
    generate_opaque_token,
)
from app.modules.operations.idempotency import acquire_idempotency_slot
from tests.security.test_m1_01_provisioning import _make_session

ORIGIN = "http://localhost:3000"


@pytest.mark.security
@pytest.mark.integration
def test_m1_04_patients_shared_phone_isolation_wildcard_and_safe_audit() -> None:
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
    acct_rec, acct_doc, acct_w = uuid4(), uuid4(), uuid4()
    mem_rec, mem_doc, mem_w = uuid4(), uuid4(), uuid4()

    with migrator_engine.begin() as conn:
        for aid, p in ((acct_rec, "rec"), (acct_doc, "doc"), (acct_w, "w")):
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
        for oid, bid, mid, aid, role in (
            (org_e, br_e, mem_rec, acct_rec, "RECEPTION"),
            (org_e, br_e, mem_doc, acct_doc, "DOCTOR"),
            (org_w, br_w, mem_w, acct_w, "RECEPTION"),
        ):
            conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(oid)})
            conn.execute(
                text("INSERT INTO memberships (id, org_id, account_id) VALUES (:m, :o, :a)"),
                {"m": mid, "o": oid, "a": aid},
            )
            conn.execute(
                text(
                    "INSERT INTO branch_grants (id, org_id, branch_id, membership_id, role) "
                    "VALUES (:id, :o, :b, :m, :r)"
                ),
                {"id": uuid4(), "o": oid, "b": bid, "m": mid, "r": role},
            )
        _, rec_sess, rec_csrf = _make_session(
            conn,
            acct_id=acct_rec,
            realm="clinic",
            org_id=org_e,
            branch_id=br_e,
            mfa_strength="standard",
        )
        _, doc_sess, doc_csrf = _make_session(
            conn,
            acct_id=acct_doc,
            realm="clinic",
            org_id=org_e,
            branch_id=br_e,
            mfa_strength="standard",
        )
        _, w_sess, w_csrf = _make_session(
            conn,
            acct_id=acct_w,
            realm="clinic",
            org_id=org_w,
            branch_id=br_w,
            mfa_strength="standard",
        )

    app = create_app()

    def _override_db():  # type: ignore[no-untyped-def]
        with Session(app_engine) as s:
            yield s

    app.dependency_overrides[get_db_session] = _override_db
    client = TestClient(app, base_url="https://localhost:3000")

    canary_phone = "9876543210"
    canary_name = "CanaryRelativeAlpha"

    try:
        client.cookies.set(SESSION_COOKIE_NAME, rec_sess)
        headers = {
            "Origin": ORIGIN,
            CSRF_HEADER_NAME: rec_csrf,
        }

        # PAT01 / A05: Two family members sharing one phone + walk-in with noPhoneReason.
        original_key = generate_opaque_token(16)
        p1 = client.post(
            f"/api/v1/organizations/{org_e}/branches/{br_e}/patients",
            json={"displayName": canary_name, "phone": f"+91 {canary_phone}", "birthYear": 1985},
            headers={**headers, "Idempotency-Key": original_key},
        )
        assert p1.status_code == 201, p1.text
        p2 = client.post(
            f"/api/v1/organizations/{org_e}/branches/{br_e}/patients",
            json={"displayName": "CanaryRelativeBeta", "phone": canary_phone, "birthYear": 2014},
            headers={**headers, "Idempotency-Key": generate_opaque_token(16)},
        )
        assert p2.status_code == 201, p2.text
        assert p1.json()["patientId"] != p2.json()["patientId"]
        assert p1.json()["phoneMasked"] == "••••3210"

        p3 = client.post(
            f"/api/v1/organizations/{org_e}/branches/{br_e}/patients",
            json={"displayName": "WalkInNoPhone", "noPhoneReason": "Device left at home"},
            headers={**headers, "Idempotency-Key": generate_opaque_token(16)},
        )
        assert p3.status_code == 201, p3.text

        with migrator_engine.connect() as inspect:
            receipt = inspect.execute(
                text(
                    "SELECT response_json FROM operation_receipts WHERE actor_account_id=:a "
                    "AND response_json->>'patientId'=:p"
                ),
                {"a": acct_rec, "p": p1.json()["patientId"]},
            ).scalar_one()
            assert receipt == {"patientId": p1.json()["patientId"]}
        base = f"/api/v1/organizations/{org_e}/branches/{br_e}/patients"
        replay = client.post(
            base,
            json={"displayName": canary_name, "phone": f"+91 {canary_phone}", "birthYear": 1985},
            headers={**headers, "Idempotency-Key": original_key},
        )
        assert replay.status_code == 201 and replay.json() == p1.json()
        with app_engine.connect() as check:
            assert not check.scalar(text("SELECT 1 FROM operation_receipts LIMIT 1"))
        # T06a and T07a. Read the outcome without a response or patient fields.
        lookup_url = base.removesuffix("patients") + "operations/lookup"
        query = {"operation": "patient.create", "key": original_key}
        recovered = client.post(lookup_url, headers=headers, json=query)
        assert recovered.json() == {"statusCode": 201, "patientId": p1.json()["patientId"]}
        assert recovered.headers["cache-control"] == "no-store"
        assert client.post(lookup_url, json=query, headers={"Origin": ORIGIN}).status_code == 403
        changed = client.post(
            base,
            json={"displayName": "Changed", "phone": canary_phone},
            headers={**headers, "Idempotency-Key": original_key},
        )
        assert changed.status_code == 422 and changed.json()["error"]["code"] == "KEY_REUSED"
        other = {**query, "key": generate_opaque_token(16)}
        with Session(app_engine) as locked:
            acquire_idempotency_slot(
                locked,
                actor_account_id=acct_rec,
                org_id=org_e,
                branch_id=br_e,
                operation="patient.create",
                raw_key=other["key"],
                request_fingerprint="a" * 64,
            )
            busy = client.post(lookup_url, json=other, headers=headers)
            assert busy.status_code == 409 and busy.json()["error"]["code"] == "IN_PROGRESS"
        assert client.post(lookup_url, json=other, headers=headers).status_code == 404
        with migrator_engine.begin() as inspect:
            inspect.execute(
                text(
                    "UPDATE operation_receipts SET expires_at=clock_timestamp() "
                    "WHERE actor_account_id=:a AND response_json->>'patientId'=:p"
                ),
                {"a": acct_rec, "p": p1.json()["patientId"]},
            )
        expired = client.post(lookup_url, json=query, headers=headers)
        assert expired.status_code == 409 and expired.json()["error"]["code"] == "KEY_EXPIRED"

        # T05a. Fail after each actual INSERT. A retry must commit exactly once.
        for table in ("patients", "audit_events", "operation_receipts", "operation_outbox"):
            retry_headers = {**headers, "Idempotency-Key": generate_opaque_token(16)}
            draft = {"displayName": "Rollback " + table, "noPhoneReason": "Test"}

            def interrupt(conn, cursor, statement, parameters, context, many, table=table):  # type: ignore[no-untyped-def]
                if statement.strip().startswith("INSERT INTO " + table):
                    raise RuntimeError("fault injection")

            event.listen(app_engine, "after_cursor_execute", interrupt)
            try:
                if table == "audit_events":
                    assert client.post(base, json=draft, headers=retry_headers).status_code == 503
                else:
                    with pytest.raises(RuntimeError, match="fault injection"):
                        client.post(base, json=draft, headers=retry_headers)
            finally:
                event.remove(app_engine, "after_cursor_execute", interrupt)
            assert client.post(base, json=draft, headers=retry_headers).status_code == 201
        with migrator_engine.connect() as inspect:
            inspect.execute(text("SELECT set_config('app.org_id',:o,true)"), {"o": str(org_e)})
            for table in ("operation_outbox", "operation_receipts", "patients"):
                assert (
                    inspect.scalar(
                        text("SELECT count(*) FROM " + table + " WHERE org_id=:o"), {"o": org_e}
                    )
                    == 7
                )
            assert (
                inspect.scalar(
                    text(
                        "SELECT count(*) FROM audit_events WHERE org_id=:o "
                        "AND action='patient.created'"
                    ),
                    {"o": org_e},
                )
                == 7
            )
        # T07a. Disconnect the actual driver on either side of the commit.
        for committed in (False, True):
            recovery_key = generate_opaque_token(16)
            recovery_headers = {**headers, "Idempotency-Key": recovery_key}
            draft = {"displayName": "Lost connection", "noPhoneReason": "Test"}
            recovery_query = {**query, "key": recovery_key}
            original_commit = app_engine.dialect.do_commit

            def disconnect(connection, committed=committed, commit=original_commit):  # type: ignore[no-untyped-def]
                if committed:
                    commit(connection)
                connection.driver_connection.close()
                raise psycopg.OperationalError("test disconnect")

            with patch.object(app_engine.dialect, "do_commit", disconnect):
                lost = client.post(base, json=draft, headers=recovery_headers)
                assert lost.status_code == 503 and lost.json()["error"]["code"] == "OUTCOME_UNKNOWN"
            status = client.post(lookup_url, headers=headers, json=recovery_query)
            assert status.status_code == (200 if committed else 404)
            resolved = client.post(base, json=draft, headers=recovery_headers)
            assert resolved.status_code == 201
            if committed:
                assert status.json()["patientId"] == resolved.json()["patientId"]
        with migrator_engine.connect() as inspect:
            assert (
                inspect.scalar(
                    text("SELECT count(*) FROM operation_outbox WHERE org_id=:o"), {"o": org_e}
                )
                == 9
            )
        # PAT02: Missing both phone and noPhoneReason rejected 422.
        bad = client.post(
            f"/api/v1/organizations/{org_e}/branches/{br_e}/patients",
            json={"displayName": "InvalidPatient"},
            headers={**headers, "Idempotency-Key": generate_opaque_token(16)},
        )
        assert bad.status_code == 422

        # PAT03 / A05 / S05: Shared phone returns both relatives distinctly; wildcard rejected 422.
        found = client.post(
            f"/api/v1/organizations/{org_e}/branches/{br_e}/patients/search",
            json={"query": canary_phone},
            headers=headers,
        )
        assert found.status_code == 200, found.text
        assert len(found.json()["candidates"]) == 2
        ids = {c["patientId"] for c in found.json()["candidates"]}
        assert ids == {p1.json()["patientId"], p2.json()["patientId"]}

        wild = client.post(
            f"/api/v1/organizations/{org_e}/branches/{br_e}/patients/search",
            json={"query": "%%%"},
            headers=headers,
        )
        assert wild.status_code == 422

        with migrator_engine.begin() as seed:
            seed.execute(text("SELECT set_config('app.org_id',:o,true)"), {"o": str(org_e)})
            seed.execute(
                text("""
              INSERT INTO patients(id,org_id,branch_id,local_ref,display_name,phone_normalized)
              SELECT gen_random_uuid(),:o,:b,'PX-'||n,'Paged test','1234567890'
              FROM generate_series(1,21) n
            """),
                {"o": org_e, "b": br_e},
            )

        def lookup(q, cursor=None):
            return client.post(
                base + "/search", json={"query": q, "cursor": cursor}, headers=headers
            )

        first = lookup("Paged").json()
        assert len(first["candidates"]) == 20
        second = lookup("Paged", first["nextCursor"]).json()
        assert len(second["candidates"]) == 1 and not second["truncated"]
        assert second["candidates"][0] not in first["candidates"]
        assert lookup("Other", first["nextCursor"]).status_code == 422
        for _ in range(27):
            assert lookup("Missing").status_code == 200
        limited = lookup("Missing")
        assert limited.status_code == 429 and "Retry-After" in limited.headers
        # PAT04 / S03 / T09: Doctor denied 403; West user denied 404.
        client.cookies.clear()
        client.cookies.set(SESSION_COOKIE_NAME, doc_sess)
        assert (
            client.post(
                lookup_url, headers={"Origin": ORIGIN, CSRF_HEADER_NAME: doc_csrf}, json=query
            ).status_code
            == 403
        )
        doc_search = client.post(
            f"/api/v1/organizations/{org_e}/branches/{br_e}/patients/search",
            json={"query": canary_phone},
            headers={"Origin": ORIGIN, CSRF_HEADER_NAME: doc_csrf},
        )
        assert doc_search.status_code == 403
        assert doc_search.json()["error"]["code"] == "FORBIDDEN_CAPABILITY"

        client.cookies.clear()
        client.cookies.set(SESSION_COOKIE_NAME, w_sess)
        cross_search = client.post(
            f"/api/v1/organizations/{org_e}/branches/{br_e}/patients/search",
            json={"query": canary_phone},
            headers={"Origin": ORIGIN, CSRF_HEADER_NAME: w_csrf},
        )
        assert cross_search.status_code == 404

        # PAT05 / T21: Zero canary name/phone strings in audit_events.
        with migrator_engine.connect() as conn:
            leaks = conn.execute(
                text(
                    "SELECT count(*) FROM audit_events "
                    "WHERE action LIKE '%Canary%' OR reason_code LIKE '%Canary%' "
                    "OR object_id LIKE '%Canary%' OR object_id LIKE :ph"
                ),
                {"ph": f"%{canary_phone}%"},
            ).scalar_one()
            assert leaks == 0
    finally:
        with migrator_engine.begin() as conn:
            accts = [acct_rec, acct_doc, acct_w]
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
                conn.execute(text("DELETE FROM operation_outbox WHERE org_id=:o"), {"o": oid})
                conn.execute(text("DELETE FROM patients WHERE org_id = :o"), {"o": oid})
                conn.execute(text("DELETE FROM branch_grants WHERE org_id = :o"), {"o": oid})
                conn.execute(text("DELETE FROM memberships WHERE org_id = :o"), {"o": oid})
                conn.execute(text("DELETE FROM branches WHERE org_id = :o"), {"o": oid})
                conn.execute(text("DELETE FROM organizations WHERE id = :o"), {"o": oid})
            conn.execute(text("DELETE FROM accounts WHERE id = ANY(:a)"), {"a": accts})
        app_engine.dispose()
        migrator_engine.dispose()
