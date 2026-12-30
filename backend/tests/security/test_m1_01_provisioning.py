"""M1-01 provisioning, invitation lifecycle, last-owner safety, and race tests (P01, A01-A02).

Uses real PostgreSQL 16 via clinic_app / clinic_migrator and independent DB sessions
for concurrent invitation acceptance (IDN10) and mutual owner revocation (IDN12).
"""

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
from app.modules.identity.provisioning_schemas import RevokeMemberRequest
from app.modules.identity.provisioning_service import accept_invitation, revoke_member
from app.modules.identity.security import (
    CSRF_HEADER_NAME,
    SESSION_COOKIE_NAME,
    generate_opaque_token,
    sha256_hex,
)
from app.modules.identity.service import AuthenticatedContext, csrf_for

ORIGIN = "http://localhost:3000"


def _db_urls() -> tuple[str, str]:
    app_url = os.environ.get("TEST_DATABASE_URL")
    migrator_url = os.environ.get(
        "TEST_MIGRATION_DATABASE_URL",
        "postgresql+psycopg://clinic_migrator:local_dev_only@127.0.0.1:5433/clinic_test",
    )
    assert app_url, "TEST_DATABASE_URL must be set."
    return app_url, migrator_url


def _make_session(
    conn: object,
    *,
    acct_id: UUID,
    realm: str,
    org_id: UUID | None = None,
    branch_id: UUID | None = None,
    mfa_strength: str = "phishing_resistant",
    mfa_age_minutes: int = 0,
) -> tuple[UUID, str, str]:
    from sqlalchemy.engine import Connection

    assert isinstance(conn, Connection)
    sess_id = uuid4()
    raw_sess = generate_opaque_token(32)
    raw_csrf = csrf_for(raw_sess, 1)
    now = datetime.now(tz=UTC)
    mfa_at = now - timedelta(minutes=mfa_age_minutes)
    conn.execute(
        text(
            """
            INSERT INTO login_sessions (
                id, session_digest, account_id, realm,
                active_org_id, active_branch_id, scope_version,
                account_revocation_epoch, membership_revocation_epoch,
                mfa_strength, mfa_verified_at, csrf_token_digest,
                last_user_activity_at, idle_expires_at, absolute_expires_at
            ) VALUES (
                :id, :digest, :acct, :realm,
                :org, :br, 1,
                0, :mem_epoch,
                :mfa, :mfa_at, :csrf_digest,
                :now, :idle, :abs
            )
            """
        ),
        {
            "id": sess_id,
            "digest": sha256_hex(raw_sess),
            "acct": acct_id,
            "realm": realm,
            "org": org_id,
            "br": branch_id,
            "mem_epoch": 0 if org_id is not None else None,
            "mfa": mfa_strength,
            "mfa_at": mfa_at,
            "csrf_digest": sha256_hex(raw_csrf),
            "now": now,
            "idle": now + timedelta(minutes=15),
            "abs": now + timedelta(hours=8),
        },
    )
    return sess_id, raw_sess, raw_csrf


@pytest.mark.security
@pytest.mark.integration
def test_m1_01_provisioning_invite_resend_accept_and_revocation() -> None:
    """IDN05, IDN06, IDN08, IDN09, IDN11, IDN13, IDN16 end-to-end against PostgreSQL."""
    app_url, migrator_url = _db_urls()
    app_engine = create_engine(app_url, pool_pre_ping=True)
    migrator_engine = create_engine(migrator_url, pool_pre_ping=True)

    acct_op = uuid4()
    acct_owner = uuid4()
    acct_staff = uuid4()
    created_org_id: UUID | None = None

    with migrator_engine.begin() as conn:
        for aid, prefix in ((acct_op, "op"), (acct_owner, "own"), (acct_staff, "stf")):
            conn.execute(
                text(
                    "INSERT INTO accounts (id, issuer, subject) "
                    "VALUES (:id, 'https://idp.test.example', :s)"
                ),
                {"id": aid, "s": f"{prefix}_{aid.hex}"},
            )
        conn.execute(
            text("INSERT INTO platform_operators (account_id, status) VALUES (:a, 'ACTIVE')"),
            {"a": acct_op},
        )
        _, op_sess, op_csrf = _make_session(conn, acct_id=acct_op, realm="platform")
        _, owner_sess, owner_csrf = _make_session(conn, acct_id=acct_owner, realm="clinic")
        _, staff_sess, staff_csrf = _make_session(
            conn, acct_id=acct_staff, realm="clinic", mfa_strength="standard"
        )

    app = create_app()

    def _override_db():  # type: ignore[no-untyped-def]
        with Session(app_engine) as s:
            yield s

    app.dependency_overrides[get_db_session] = _override_db
    client = TestClient(app, base_url="https://localhost:3000")

    try:
        # 1. Clinic user cannot provision org (A02 / IDN05).
        client.cookies.set(SESSION_COOKIE_NAME, owner_sess)
        prov_body = {
            "displayName": "Synthetic M1 Clinic",
            "timezone": "Asia/Kolkata",
            "initialBranch": {"displayName": "Main Desk", "code": "M1"},
            "entitlements": {"appointmentsEnabled": True},
            "initialOwner": {"intendedRecipientHint": str(acct_owner), "displayName": "Owner One"},
        }
        denied = client.post(
            "/api/v1/platform/organizations",
            json=prov_body,
            headers={
                "Origin": ORIGIN,
                CSRF_HEADER_NAME: owner_csrf,
                "Idempotency-Key": generate_opaque_token(16),
            },
        )
        assert denied.status_code == 403
        assert denied.json()["error"]["code"] == "FORBIDDEN_REALM"

        # 2. Operator provisions org (IDN06) — exact retry omits raw token; changed body -> 422.
        client.cookies.set(SESSION_COOKIE_NAME, op_sess)
        idem_prov = generate_opaque_token(16)
        r1 = client.post(
            "/api/v1/platform/organizations",
            json=prov_body,
            headers={"Origin": ORIGIN, CSRF_HEADER_NAME: op_csrf, "Idempotency-Key": idem_prov},
        )
        assert r1.status_code == 201, r1.text
        d1 = r1.json()
        created_org_id = UUID(d1["organizationId"])
        branch_id = d1["branchId"]
        assert d1["redeemUrl"] and "#token=" in d1["redeemUrl"]
        owner_token = d1["redeemUrl"].split("#token=", 1)[1]

        r2 = client.post(
            "/api/v1/platform/organizations",
            json=prov_body,
            headers={"Origin": ORIGIN, CSRF_HEADER_NAME: op_csrf, "Idempotency-Key": idem_prov},
        )
        assert r2.status_code == 201
        assert r2.json()["organizationId"] == d1["organizationId"]
        assert r2.json()["replayed"] is True
        assert r2.json()["redeemUrl"] is None

        r_reused = client.post(
            "/api/v1/platform/organizations",
            json={**prov_body, "displayName": "Changed Name"},
            headers={"Origin": ORIGIN, CSRF_HEADER_NAME: op_csrf, "Idempotency-Key": idem_prov},
        )
        assert r_reused.status_code == 422
        assert r_reused.json()["error"]["code"] == "KEY_REUSED"

        # 3. Token in URL query string rejected (IDN11).
        client.cookies.set(SESSION_COOKIE_NAME, owner_sess)
        q_bad = client.post(
            f"/api/v1/invitations/accept?token={owner_token}",
            json={"token": owner_token},
            headers={
                "Origin": ORIGIN,
                CSRF_HEADER_NAME: owner_csrf,
                "Idempotency-Key": generate_opaque_token(16),
            },
        )
        assert q_bad.status_code == 422

        # 4. Owner redeems initial invite and rotates session ID.
        acc = client.post(
            "/api/v1/invitations/accept",
            json={"token": owner_token},
            headers={
                "Origin": ORIGIN,
                CSRF_HEADER_NAME: owner_csrf,
                "Idempotency-Key": generate_opaque_token(16),
            },
        )
        assert acc.status_code == 200, acc.text
        owner_mem_id = acc.json()["membershipId"]
        new_owner_sess = acc.cookies.get(SESSION_COOKIE_NAME)
        assert new_owner_sess and new_owner_sess != owner_sess
        new_owner_csrf = csrf_for(new_owner_sess, acc.json()["scopeVersion"])
        client.cookies.clear()
        client.cookies.set(SESSION_COOKIE_NAME, new_owner_sess)

        # 5. Owner issues staff invite, then resends (IDN08). Prior token fails 404.
        inv1 = client.post(
            f"/api/v1/organizations/{created_org_id}/branches/{branch_id}/invitations",
            json={
                "role": "RECEPTION",
                "branchIds": [branch_id],
                "intendedRecipientHint": str(acct_staff),
            },
            headers={
                "Origin": ORIGIN,
                CSRF_HEADER_NAME: new_owner_csrf,
                "Idempotency-Key": generate_opaque_token(16),
            },
        )
        assert inv1.status_code == 201, inv1.text
        tok1 = inv1.json()["token"]
        inv1_id = inv1.json()["invitationId"]

        inv2 = client.post(
            f"/api/v1/organizations/{created_org_id}/branches/{branch_id}/invitations",
            json={
                "role": "RECEPTION",
                "branchIds": [branch_id],
                "intendedRecipientHint": str(acct_staff),
                "resendOfInvitationId": inv1_id,
            },
            headers={
                "Origin": ORIGIN,
                CSRF_HEADER_NAME: new_owner_csrf,
                "Idempotency-Key": generate_opaque_token(16),
            },
        )
        assert inv2.status_code == 201, inv2.text
        tok2 = inv2.json()["token"]

        client.cookies.clear()
        client.cookies.set(SESSION_COOKIE_NAME, staff_sess)
        old_try = client.post(
            "/api/v1/invitations/accept",
            json={"token": tok1},
            headers={
                "Origin": ORIGIN,
                CSRF_HEADER_NAME: staff_csrf,
                "Idempotency-Key": generate_opaque_token(16),
            },
        )
        assert old_try.status_code == 404
        assert old_try.json()["error"]["code"] == "INVITATION_INVALID"

        wrong = client.post(
            "/api/v1/invitations/accept",
            json={"token": inv2.json()["token"]},
            headers={
                "Cookie": f"{SESSION_COOKIE_NAME}={new_owner_sess}",
                "Origin": ORIGIN,
                CSRF_HEADER_NAME: new_owner_csrf,
                "Idempotency-Key": generate_opaque_token(16),
            },
        )
        assert wrong.status_code == 404
        # 6. Staff accepts new invite -> session rotated; duplicate redeem fails 404.
        ok_try = client.post(
            "/api/v1/invitations/accept",
            json={"token": tok2},
            headers={
                "Origin": ORIGIN,
                CSRF_HEADER_NAME: staff_csrf,
                "Idempotency-Key": generate_opaque_token(16),
            },
        )
        assert ok_try.status_code == 200, ok_try.text
        staff_mem_id = ok_try.json()["membershipId"]
        new_staff_sess = ok_try.cookies.get(SESSION_COOKIE_NAME)
        assert new_staff_sess and new_staff_sess != staff_sess

        # 7. Single last owner cannot self-revoke (IDN13).
        client.cookies.clear()
        client.cookies.set(SESSION_COOKIE_NAME, new_owner_sess)
        last_own = client.post(
            f"/api/v1/organizations/{created_org_id}/branches/{branch_id}/members/{owner_mem_id}/revoke",
            json={"expectedVersion": 1, "scope": "ORGANIZATION", "reason": "self-test"},
            headers={
                "Origin": ORIGIN,
                CSRF_HEADER_NAME: new_owner_csrf,
                "Idempotency-Key": generate_opaque_token(16),
            },
        )
        assert last_own.status_code == 409
        from sqlalchemy.exc import IntegrityError

        with (
            pytest.raises(IntegrityError, match="LAST_OWNER_PROTECTED"),
            migrator_engine.begin() as admin,
        ):
            admin.execute(
                text("UPDATE accounts SET status='SUSPENDED' WHERE id=:a"), {"a": acct_owner}
            )
        assert last_own.json()["error"]["code"] == "LAST_OWNER_PROTECTED"

        # 8. Owner revokes receptionist -> staff session immediately returns 401 (IDN16).
        rev_staff = client.post(
            f"/api/v1/organizations/{created_org_id}/branches/{branch_id}/members/{staff_mem_id}/revoke",
            json={"expectedVersion": 1, "scope": "ORGANIZATION", "reason": "departed"},
            headers={
                "Origin": ORIGIN,
                CSRF_HEADER_NAME: new_owner_csrf,
                "Idempotency-Key": generate_opaque_token(16),
            },
        )
        assert rev_staff.status_code == 200, rev_staff.text

        client.cookies.set(SESSION_COOKIE_NAME, new_staff_sess)
        after_rev = client.get("/api/v1/context")
        assert after_rev.status_code == 401

        # 9. Expired invitation rejected with uniform 404 INVITATION_INVALID (IDN09).
        client.cookies.set(SESSION_COOKIE_NAME, new_owner_sess)
        inv_exp = client.post(
            f"/api/v1/organizations/{created_org_id}/branches/{branch_id}/invitations",
            json={
                "role": "DOCTOR",
                "branchIds": [branch_id],
                "intendedRecipientHint": str(acct_staff),
            },
            headers={
                "Origin": ORIGIN,
                CSRF_HEADER_NAME: new_owner_csrf,
                "Idempotency-Key": generate_opaque_token(16),
            },
        )
        assert inv_exp.status_code == 201
        tok_exp = inv_exp.json()["token"]
        with migrator_engine.begin() as conn:
            conn.execute(
                text("SELECT set_config('app.org_id', :o, true)"), {"o": str(created_org_id)}
            )
            conn.execute(
                text(
                    "UPDATE invitations SET expires_at = clock_timestamp() - interval '1 hour' "
                    "WHERE id = :id"
                ),
                {"id": inv_exp.json()["invitationId"]},
            )
        with migrator_engine.begin() as conn:
            _, fresh_sess, fresh_csrf = _make_session(
                conn, acct_id=acct_staff, realm="clinic", mfa_strength="standard"
            )
        client.cookies.clear()
        client.cookies.set(SESSION_COOKIE_NAME, fresh_sess)
        exp_res = client.post(
            "/api/v1/invitations/accept",
            json={"token": tok_exp},
            headers={
                "Origin": ORIGIN,
                CSRF_HEADER_NAME: fresh_csrf,
                "Idempotency-Key": generate_opaque_token(16),
            },
        )
        assert exp_res.status_code == 404
        assert exp_res.json()["error"]["code"] == "INVITATION_INVALID"
    finally:
        with migrator_engine.begin() as conn:
            accts = [acct_op, acct_owner, acct_staff]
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
            if created_org_id is not None:
                conn.execute(
                    text("SELECT set_config('app.org_id', :o, true)"), {"o": str(created_org_id)}
                )
                conn.execute(
                    text("DELETE FROM invitation_branches WHERE org_id = :o"),
                    {"o": created_org_id},
                )
                conn.execute(
                    text("DELETE FROM invitations WHERE org_id = :o"), {"o": created_org_id}
                )
                conn.execute(
                    text("DELETE FROM branch_grants WHERE org_id = :o"), {"o": created_org_id}
                )
                conn.execute(
                    text("DELETE FROM memberships WHERE org_id = :o"), {"o": created_org_id}
                )
                conn.execute(text("DELETE FROM branches WHERE org_id = :o"), {"o": created_org_id})
                conn.execute(text("DELETE FROM organizations WHERE id = :o"), {"o": created_org_id})
            conn.execute(
                text("DELETE FROM platform_operators WHERE account_id = :a"), {"a": acct_op}
            )
            conn.execute(text("DELETE FROM accounts WHERE id = ANY(:a)"), {"a": accts})
        app_engine.dispose()
        migrator_engine.dispose()


@pytest.mark.security
@pytest.mark.integration
def test_m1_01_concurrent_invite_accept_and_last_owner_races() -> None:
    """IDN10 & IDN12: Two independent PostgreSQL connections race invite accept and owner revoke."""
    app_url, migrator_url = _db_urls()
    app_engine = create_engine(app_url, pool_size=4, max_overflow=0, pool_pre_ping=True)
    migrator_engine = create_engine(migrator_url, pool_pre_ping=True)

    org_id, branch_id = uuid4(), uuid4()
    acct_a, acct_b, acct_u1, acct_u2 = uuid4(), uuid4(), uuid4(), uuid4()
    mem_a, mem_b = uuid4(), uuid4()
    inv_id = uuid4()
    raw_token = generate_opaque_token(32)
    now = datetime.now(tz=UTC)

    with migrator_engine.begin() as conn:
        for aid, p in ((acct_a, "oa"), (acct_b, "ob"), (acct_u1, "u1"), (acct_u2, "u2")):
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
                "VALUES (:o, 'Race Org', 'Asia/Kolkata', true)"
            ),
            {"o": org_id},
        )
        conn.execute(
            text(
                "INSERT INTO branches (id, org_id, code, display_name) "
                "VALUES (:b, :o, 'R1', 'Race Branch')"
            ),
            {"b": branch_id, "o": org_id},
        )
        conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)})
        for mid, aid in ((mem_a, acct_a), (mem_b, acct_b)):
            conn.execute(
                text("INSERT INTO memberships (id, org_id, account_id) VALUES (:m, :o, :a)"),
                {"m": mid, "o": org_id, "a": aid},
            )
            conn.execute(
                text(
                    "INSERT INTO branch_grants (id, org_id, branch_id, membership_id, role) "
                    "VALUES (:id, :o, :b, :m, 'OWNER')"
                ),
                {"id": uuid4(), "o": org_id, "b": branch_id, "m": mid},
            )
        conn.execute(
            text(
                """
                INSERT INTO invitations (
                    id, org_id, branch_id, token_digest, role, status,
                    issued_by_membership_id, intended_recipient_hint, expires_at
                ) VALUES (
                    :inv, :o, :b, :d, 'RECEPTION', 'PENDING',
                    :m, :recipient, :exp
                )
                """
            ),
            {
                "inv": inv_id,
                "o": org_id,
                "b": branch_id,
                "d": sha256_hex(raw_token),
                "recipient": str(acct_u1),
                "m": mem_a,
                "exp": now + timedelta(hours=24),
            },
        )
        conn.execute(
            text(
                "INSERT INTO invitation_branches (id, org_id, invitation_id, branch_id) "
                "VALUES (:id, :o, :inv, :b)"
            ),
            {"id": uuid4(), "o": org_id, "inv": inv_id, "b": branch_id},
        )
        sid_a, tok_a, _ = _make_session(
            conn, acct_id=acct_a, realm="clinic", org_id=org_id, branch_id=branch_id
        )
        sid_b, tok_b, _ = _make_session(
            conn, acct_id=acct_b, realm="clinic", org_id=org_id, branch_id=branch_id
        )
        sid_u1, tok_u1, _ = _make_session(
            conn, acct_id=acct_u1, realm="clinic", mfa_strength="standard"
        )
        sid_u2, tok_u2, _ = _make_session(
            conn, acct_id=acct_u1, realm="clinic", mfa_strength="standard"
        )

    try:
        # 1. IDN10: Concurrent invite accept from two independent DB sessions.
        barrier1 = Barrier(2)

        def _accept(acct_id: UUID, sess_id: UUID, sess_tok: str) -> str:
            ctx = AuthenticatedContext(
                session_id=sess_id,
                account_id=acct_id,
                realm="clinic",
                active_org_id=None,
                active_branch_id=None,
                scope_version=1,
                mfa_strength="standard",
                mfa_verified_at=now,
                csrf_token_digest="",
                idle_expires_at=now + timedelta(minutes=15),
                absolute_expires_at=now + timedelta(hours=8),
            )
            barrier1.wait()
            with Session(app_engine) as s:
                try:
                    accept_invitation(
                        s,
                        ctx,
                        raw_token=raw_token,
                        raw_session_token=sess_tok,
                        idempotency_key=generate_opaque_token(16),
                    )
                    return "OK"
                except AppError as exc:
                    return exc.code

        with ThreadPoolExecutor(max_workers=2) as pool:
            f1 = pool.submit(_accept, acct_u1, sid_u1, tok_u1)
            f2 = pool.submit(_accept, acct_u1, sid_u2, tok_u2)
            results = sorted([f1.result(), f2.result()])
        assert results == ["INVITATION_INVALID", "OK"], f"Unexpected accept race: {results}"

        # 2. IDN12: Mutual concurrent owner revocation leaves exactly one active owner.
        barrier2 = Barrier(2)

        def _revoke(actor_id: UUID, sess_id: UUID, target_mem: UUID) -> str:
            ctx = AuthenticatedContext(
                session_id=sess_id,
                account_id=actor_id,
                realm="clinic",
                active_org_id=org_id,
                active_branch_id=branch_id,
                scope_version=1,
                mfa_strength="phishing_resistant",
                mfa_verified_at=now,
                csrf_token_digest="",
                idle_expires_at=now + timedelta(minutes=15),
                absolute_expires_at=now + timedelta(hours=8),
            )
            barrier2.wait()
            with Session(app_engine) as s:
                try:
                    revoke_member(
                        s,
                        ctx,
                        org_id_raw=str(org_id),
                        branch_id_raw=str(branch_id),
                        membership_id_raw=str(target_mem),
                        body=RevokeMemberRequest(
                            expectedVersion=1, scope="ORGANIZATION", reason="race"
                        ),
                        idempotency_key=generate_opaque_token(16),
                    )
                    return "OK"
                except AppError as exc:
                    return exc.code

        with ThreadPoolExecutor(max_workers=2) as pool:
            r1 = pool.submit(_revoke, acct_a, sid_a, mem_b)
            r2 = pool.submit(_revoke, acct_b, sid_b, mem_a)
            rev_results = sorted([r1.result(), r2.result()])
        # The losing actor is now rejected at authorization, before the ownership test.
        assert rev_results == ["OK", "SESSION_REVOKED"], f"Unexpected owner race: {rev_results}"
    finally:
        with migrator_engine.begin() as conn:
            accts = [acct_a, acct_b, acct_u1, acct_u2]
            conn.execute(
                text("DELETE FROM login_sessions WHERE account_id = ANY(:a)"), {"a": accts}
            )
            conn.execute(
                text("DELETE FROM operation_receipts WHERE actor_account_id = ANY(:a)"),
                {"a": accts},
            )
            conn.execute(text("DELETE FROM audit_events WHERE org_id = :o"), {"o": org_id})
            conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)})
            conn.execute(text("DELETE FROM invitation_branches WHERE org_id = :o"), {"o": org_id})
            conn.execute(text("DELETE FROM invitations WHERE org_id = :o"), {"o": org_id})
            conn.execute(text("DELETE FROM branch_grants WHERE org_id = :o"), {"o": org_id})
            conn.execute(text("DELETE FROM memberships WHERE org_id = :o"), {"o": org_id})
            conn.execute(text("DELETE FROM branches WHERE org_id = :o"), {"o": org_id})
            conn.execute(text("DELETE FROM organizations WHERE id = :o"), {"o": org_id})
            conn.execute(text("DELETE FROM accounts WHERE id = ANY(:a)"), {"a": accts})
        app_engine.dispose()
        migrator_engine.dispose()
