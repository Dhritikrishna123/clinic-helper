"""Security & acceptance tests for A01, A02, and T09–T12 using real PostgreSQL sessions.

No fake test-header authentication backdoors exist in application code; every authenticated
request uses a real server-side session row and __Host-clinic_session cookie.
"""

import os
from collections.abc import Generator
from datetime import UTC, datetime, timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine

from app.infrastructure.database import get_db_session
from app.main import create_app
from app.modules.identity.security import (
    CSRF_HEADER_NAME,
    SESSION_COOKIE_NAME,
    generate_opaque_token,
    sha256_hex,
)

ORIGIN = "http://localhost:3000"


def _assert_error_envelope(response: object, expected_status: int, expected_code: str) -> None:
    from httpx import Response

    assert isinstance(response, Response)
    assert response.status_code == expected_status, f"Got {response.status_code}: {response.text}"
    assert response.headers.get("Cache-Control") == "no-store"
    body = response.json()
    assert isinstance(body, dict) and "error" in body, f"Missing error envelope: {body}"
    assert body["error"]["code"] == expected_code
    assert body["error"]["requestId"].startswith("req_")


@pytest.fixture()
def seeded_env() -> Generator[dict[str, object], None, None]:
    app_url = os.environ.get("TEST_DATABASE_URL")
    migrator_url = os.environ.get(
        "TEST_MIGRATION_DATABASE_URL",
        "postgresql+psycopg://clinic_migrator:local_dev_only@127.0.0.1:5433/clinic_test",
    )
    assert app_url, "TEST_DATABASE_URL must be set."

    migrator_engine = create_engine(migrator_url, pool_pre_ping=True)
    app_engine = create_engine(app_url, pool_pre_ping=True)

    org_east, org_west = uuid4(), uuid4()
    br_east_1, br_east_2, br_west_1 = uuid4(), uuid4(), uuid4()
    acct_op, acct_own_a, acct_mix, acct_rec = uuid4(), uuid4(), uuid4(), uuid4()
    mem_own_a, mem_mix, mem_rec = uuid4(), uuid4(), uuid4()

    now = datetime.now(tz=UTC)
    sessions: dict[str, tuple[str, str]] = {}

    def _insert_session(
        conn: object,
        *,
        acct_id: UUID,
        realm: str,
        org_id: UUID | None,
        branch_id: UUID | None,
    ) -> tuple[str, str]:
        from sqlalchemy.engine import Connection

        assert isinstance(conn, Connection)
        raw_sess = generate_opaque_token(32)
        from app.modules.identity.service import csrf_for

        raw_csrf = csrf_for(raw_sess, 1)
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
                    'phishing_resistant', :now, :csrf_digest,
                    :now, :idle, :abs
                )
                """
            ),
            {
                "id": uuid4(),
                "digest": sha256_hex(raw_sess),
                "acct": acct_id,
                "realm": realm,
                "org": org_id,
                "br": branch_id,
                "mem_epoch": 0 if org_id is not None else None,
                "csrf_digest": sha256_hex(raw_csrf),
                "now": now,
                "idle": now + timedelta(minutes=15),
                "abs": now + timedelta(hours=8),
            },
        )
        return raw_sess, raw_csrf

    with migrator_engine.begin() as conn:
        for aid, sub in (
            (acct_op, f"op_{acct_op.hex}"),
            (acct_own_a, f"own_{acct_own_a.hex}"),
            (acct_mix, f"mix_{acct_mix.hex}"),
            (acct_rec, f"rec_{acct_rec.hex}"),
        ):
            conn.execute(
                text(
                    "INSERT INTO accounts (id, issuer, subject) "
                    "VALUES (:id, 'https://idp.test.example', :sub)"
                ),
                {"id": aid, "sub": sub},
            )
        conn.execute(
            text(
                "INSERT INTO organizations (id, display_name, timezone, appointments_enabled) "
                "VALUES (:e, 'East', 'Asia/Kolkata', true), (:w, 'West', 'Asia/Kolkata', true)"
            ),
            {"e": org_east, "w": org_west},
        )
        conn.execute(
            text(
                "INSERT INTO branches (id, org_id, code, display_name) VALUES "
                "(:e1, :e, 'E1', 'East 1'), (:e2, :e, 'E2', 'East 2'), (:w1, :w, 'W1', 'West 1')"
            ),
            {"e": org_east, "w": org_west, "e1": br_east_1, "e2": br_east_2, "w1": br_west_1},
        )
        conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_east)})
        for mid, aid in ((mem_own_a, acct_own_a), (mem_mix, acct_mix), (mem_rec, acct_rec)):
            conn.execute(
                text("INSERT INTO memberships (id, org_id, account_id) VALUES (:m, :o, :a)"),
                {"m": mid, "o": org_east, "a": aid},
            )
        for bid, mid, role in (
            (br_east_1, mem_own_a, "OWNER"),
            (br_east_2, mem_own_a, "OWNER"),
            (br_east_1, mem_mix, "OWNER"),
            (br_east_2, mem_mix, "RECEPTION"),
            (br_east_1, mem_rec, "RECEPTION"),
        ):
            conn.execute(
                text(
                    "INSERT INTO branch_grants (id, org_id, branch_id, membership_id, role) "
                    "VALUES (:id, :o, :b, :m, :r)"
                ),
                {"id": uuid4(), "o": org_east, "b": bid, "m": mid, "r": role},
            )
        sessions["op"] = _insert_session(
            conn, acct_id=acct_op, realm="platform", org_id=None, branch_id=None
        )
        sessions["own_a"] = _insert_session(
            conn, acct_id=acct_own_a, realm="clinic", org_id=org_east, branch_id=br_east_1
        )
        sessions["mix"] = _insert_session(
            conn, acct_id=acct_mix, realm="clinic", org_id=org_east, branch_id=br_east_2
        )
        sessions["rec"] = _insert_session(
            conn, acct_id=acct_rec, realm="clinic", org_id=org_east, branch_id=br_east_1
        )

    app = create_app()

    def _override_db() -> Generator[object, None, None]:
        from sqlalchemy.orm import Session

        with Session(app_engine) as s:
            yield s

    app.dependency_overrides[get_db_session] = _override_db
    client = TestClient(app)

    try:
        yield {
            "client": client,
            "migrator_engine": migrator_engine,
            "org_east": org_east,
            "org_west": org_west,
            "br_east_1": br_east_1,
            "br_east_2": br_east_2,
            "br_west_1": br_west_1,
            "sessions": sessions,
            "accounts": (acct_op, acct_own_a, acct_mix, acct_rec),
        }
    finally:
        with migrator_engine.begin() as conn:
            conn.execute(
                text("DELETE FROM login_sessions WHERE account_id = ANY(:accts)"),
                {"accts": [acct_op, acct_own_a, acct_mix, acct_rec]},
            )
            conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_east)})
            conn.execute(text("DELETE FROM branch_grants WHERE org_id = :o"), {"o": org_east})
            conn.execute(text("DELETE FROM memberships WHERE org_id = :o"), {"o": org_east})
            conn.execute(
                text("DELETE FROM branches WHERE org_id IN (:e, :w)"),
                {"e": org_east, "w": org_west},
            )
            conn.execute(
                text("DELETE FROM organizations WHERE id IN (:e, :w)"),
                {"e": org_east, "w": org_west},
            )
            conn.execute(
                text("DELETE FROM accounts WHERE id = ANY(:accts)"),
                {"accts": [acct_op, acct_own_a, acct_mix, acct_rec]},
            )
            conn.execute(
                text("DELETE FROM audit_events WHERE actor_account_id = ANY(:accts)"),
                {"accts": [acct_op, acct_own_a, acct_mix, acct_rec]},
            )
        app_engine.dispose()
        migrator_engine.dispose()


@pytest.mark.security
def test_a01_forged_branch_and_org_rejected_with_envelope(seeded_env: dict[str, object]) -> None:
    """A01 / IDN14: Forged headers or foreign branch/org select must fail closed."""
    client = seeded_env["client"]
    sessions = seeded_env["sessions"]
    assert isinstance(client, TestClient) and isinstance(sessions, dict)
    raw_sess, raw_csrf = sessions["rec"]
    client.cookies.set(SESSION_COOKIE_NAME, raw_sess)

    response = client.post(
        "/api/v1/context/select",
        json={
            "orgId": str(seeded_env["org_west"]),
            "branchId": str(seeded_env["br_west_1"]),
        },
        headers={
            "Origin": ORIGIN,
            CSRF_HEADER_NAME: raw_csrf,
            "X-Organization-Id": str(seeded_env["org_west"]),
            "X-Branch-Id": str(seeded_env["br_west_1"]),
            "X-Role": "OWNER",
        },
    )
    _assert_error_envelope(response, 404, "NOT_FOUND")


@pytest.mark.security
def test_a02_realm_isolation_and_no_role_union(seeded_env: dict[str, object]) -> None:
    """A02 / IDN05 / IDN15: Platform/clinic realms stay isolated; roles never union."""
    client = seeded_env["client"]
    sessions = seeded_env["sessions"]
    assert isinstance(client, TestClient) and isinstance(sessions, dict)

    op_sess, _ = sessions["op"]
    client.cookies.set(SESSION_COOKIE_NAME, op_sess)
    op_on_clinic = client.get(
        f"/api/v1/organizations/{seeded_env['org_east']}/branches/{seeded_env['br_east_1']}/desk"
    )
    _assert_error_envelope(op_on_clinic, 403, "FORBIDDEN_REALM")

    mix_sess, mix_csrf = sessions["mix"]
    client.cookies.set(SESSION_COOKIE_NAME, mix_sess)
    # W02. A valid grant in another branch must not bypass the active desk.
    root = f"/api/v1/organizations/{seeded_env['org_east']}/branches"
    inactive = client.get(f"{root}/{seeded_env['br_east_1']}/desk")
    _assert_error_envelope(inactive, 404, "NOT_FOUND")
    other_team = client.get(f"{root}/{seeded_env['br_east_1']}/team")
    _assert_error_envelope(other_team, 404, "NOT_FOUND")
    own_team = client.get(f"{root}/{seeded_env['br_east_2']}/team")
    _assert_error_envelope(own_team, 403, "FORBIDDEN_CAPABILITY")
    active = client.get(f"{root}/{seeded_env['br_east_2']}/desk")
    assert active.status_code == 200 and active.json()["role"] == "RECEPTION"
    mix_on_br2 = client.post(
        f"/api/v1/organizations/{seeded_env['org_east']}/branches/{seeded_env['br_east_2']}/invitations",
        json={
            "role": "RECEPTION",
            "branchIds": [str(seeded_env["br_east_2"])],
            "intendedRecipientHint": "synthetic-hint",
        },
        headers={
            "Origin": ORIGIN,
            CSRF_HEADER_NAME: mix_csrf,
            "Idempotency-Key": generate_opaque_token(16),
        },
    )
    _assert_error_envelope(mix_on_br2, 403, "FORBIDDEN_CAPABILITY")


@pytest.mark.security
def test_t09_cross_tenant_invite_denied_without_existence_leak(
    seeded_env: dict[str, object],
) -> None:
    """T09 / IDN07: East owner cannot target West branch."""
    client = seeded_env["client"]
    sessions = seeded_env["sessions"]
    assert isinstance(client, TestClient) and isinstance(sessions, dict)
    own_sess, own_csrf = sessions["own_a"]
    client.cookies.set(SESSION_COOKIE_NAME, own_sess)

    response = client.post(
        f"/api/v1/organizations/{seeded_env['org_east']}/branches/{seeded_env['br_east_1']}/invitations",
        json={
            "role": "RECEPTION",
            "branchIds": [str(seeded_env["br_west_1"])],
            "intendedRecipientHint": "synthetic-hint",
        },
        headers={
            "Origin": ORIGIN,
            CSRF_HEADER_NAME: own_csrf,
            "Idempotency-Key": generate_opaque_token(16),
        },
    )
    _assert_error_envelope(response, 404, "NOT_FOUND")


@pytest.mark.security
@pytest.mark.integration
def test_t10_rls_enabled_and_forced_on_identity_and_tenancy_tables() -> None:
    """T10 / IDN20 / S04: Core identity/tenancy tables must exist with FORCE RLS."""
    url = os.environ.get("TEST_DATABASE_URL")
    assert url, "TEST_DATABASE_URL must be set to verify PostgreSQL RLS."
    required_tables = ("memberships", "branch_grants", "invitations")
    engine: Engine = create_engine(url, pool_pre_ping=True)
    try:
        with engine.connect() as conn:
            rows = conn.execute(
                text(
                    "SELECT relname, relrowsecurity, relforcerowsecurity "
                    "FROM pg_class "
                    "WHERE relname = ANY(:tables) AND relkind = 'r'"
                ),
                {"tables": list(required_tables)},
            ).fetchall()
    finally:
        engine.dispose()

    found = {r[0]: (bool(r[1]), bool(r[2])) for r in rows}
    assert set(found.keys()) == set(required_tables)
    for table, (rls_on, force_rls) in found.items():
        assert rls_on and force_rls, f"Table {table} must have ENABLE + FORCE ROW LEVEL SECURITY"


@pytest.mark.security
def test_t11_invalid_session_rejected_with_auth_required_envelope(
    seeded_env: dict[str, object],
) -> None:
    """T11 / IDN16 / IDN17: Missing or invalid session returns 401 AUTH_REQUIRED."""
    client = seeded_env["client"]
    assert isinstance(client, TestClient)
    client.cookies.set(SESSION_COOKIE_NAME, "invalid_synthetic_session_token")
    response = client.get("/api/v1/context")
    _assert_error_envelope(response, 401, "AUTH_REQUIRED")


@pytest.mark.security
def test_t12_invalid_oidc_callback_rejected_with_envelope(
    seeded_env: dict[str, object],
) -> None:
    """T12 / IDN01 / IDN02: Replayed or mismatched OIDC callback returns 401."""
    client = seeded_env["client"]
    assert isinstance(client, TestClient)
    response = client.get(
        "/api/v1/auth/callback",
        params={"code": "synthetic_code", "state": "replayed_or_invalid_state"},
    )
    _assert_error_envelope(response, 401, "AUTH_CALLBACK_INVALID")


def test_r04_discovery_rotation_and_owner_proof(seeded_env):
    client = seeded_env["client"]
    token, proof = seeded_env["sessions"]["own_a"]
    target = {"orgId": str(seeded_env["org_east"]), "branchId": str(seeded_env["br_east_2"])}
    with seeded_env["migrator_engine"].begin() as conn:
        conn.execute(
            text(
                "UPDATE login_sessions SET active_org_id=NULL, active_branch_id=NULL "
                "WHERE session_digest=:d"
            ),
            {"d": sha256_hex(token)},
        )
    headers = {"Cookie": f"__Host-clinic_session={token}", "Origin": ORIGIN, "X-CSRF-Token": proof}
    data = client.get("/api/v1/context", headers=headers).json()
    assert {b["branchId"] for b in data["availableBranches"]} == {
        str(seeded_env["br_east_1"]),
        target["branchId"],
    }
    assert data["csrfToken"] == proof
    response = client.post("/api/v1/context/select", json=target, headers=headers)
    assert response.status_code == 200
    new_token = response.cookies["__Host-clinic_session"]
    assert new_token != token
    assert client.get("/api/v1/context", headers=headers).status_code == 401
    headers["Cookie"] = f"__Host-clinic_session={new_token}"
    assert client.post("/api/v1/context/select", json=target, headers=headers).status_code == 403
    assert (
        client.get("/api/v1/context", headers=headers).json()["csrfToken"]
        == response.json()["csrfToken"]
    )
    with seeded_env["migrator_engine"].begin() as conn:
        conn.execute(
            text("UPDATE login_sessions SET mfa_strength='standard' WHERE session_digest=:d"),
            {"d": sha256_hex(new_token)},
        )
    assert client.get("/api/v1/context", headers=headers).status_code == 403


def test_r1_activity_limits(seeded_env):
    client = seeded_env["client"]
    token, proof = seeded_env["sessions"]["rec"]
    path = "/api/v1/context/activity"
    h = {"Cookie": f"__Host-clinic_session={token}", "Origin": ORIGIN}
    assert client.post(path, headers=h).status_code == 403
    h[CSRF_HEADER_NAME] = proof
    assert client.post(path, headers={**h, "Origin": "https://wrong.invalid"}).status_code == 403

    def query(sql):
        with seeded_env["migrator_engine"].begin() as conn:
            return conn.execute(
                text(
                    sql
                    + " WHERE session_digest=:d RETURNING idle_expires_at,"
                    "absolute_expires_at,mfa_verified_at"
                ),
                {"d": sha256_hex(token)},
            ).one()

    before = query(
        "UPDATE login_sessions SET idle_expires_at=now()+interval '1 minute',"
        "absolute_expires_at=now()+interval '3 minutes'"
    )
    assert client.post(path, headers={**h, CSRF_HEADER_NAME: "stale"}).status_code == 403
    assert client.get("/api/v1/context", headers=h).status_code == 200
    assert query("UPDATE login_sessions SET id=id") == before
    assert client.post(path, headers=h).status_code == 204
    after = query("UPDATE login_sessions SET id=id")
    assert after[0] == after[1] == before[1] and after[2] == before[2]
    query("UPDATE login_sessions SET idle_expires_at=now()-interval '1 second'")
    assert client.post(path, headers=h).status_code == 401
    query("UPDATE login_sessions SET idle_expires_at=now()+interval '1 minute', revoked_at=now()")
    assert client.post(path, headers=h).status_code == 401


def test_r2_scoped_visits(seeded_env):
    client = seeded_env["client"]
    org = seeded_env["org_east"]

    def read(who, branch, omit=False):
        token, proof = seeded_env["sessions"][who]
        return client.post(
            f"/api/v1/organizations/{org}/branches/{branch}/patients/visits",
            headers={
                "Cookie": f"__Host-clinic_session={token}",
                "Origin": ORIGIN,
                **({} if omit else {CSRF_HEADER_NAME: proof}),
            },
            json={"patientId": str(uuid4())},
        )

    assert read("rec", seeded_env["br_east_1"], True).status_code == 403
    assert read("rec", seeded_env["br_east_1"]).json() == {"visits": []}
    assert read("rec", seeded_env["br_east_2"]).status_code in (403, 404)
    with seeded_env["migrator_engine"].begin() as conn:
        conn.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org)})
        conn.execute(
            text("UPDATE branch_grants SET role='DOCTOR' WHERE branch_id=:b AND role='RECEPTION'"),
            {"b": seeded_env["br_east_2"]},
        )
    assert read("mix", seeded_env["br_east_2"]).status_code == 403
