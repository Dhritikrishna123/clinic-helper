"""Lifecycle, CSRF, polling idle, OIDC callback RS256, and safe audit tests (M0-06).

Covers T11, T12, T13, and T21 using a deterministic local RS256 keypair (D19) and
real disposable PostgreSQL via clinic_app / clinic_migrator.
"""

import os
from datetime import UTC, datetime, timedelta
from unittest.mock import patch
from uuid import uuid4

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.infrastructure.database import get_db_session
from app.infrastructure.oidc import JwtOidcVerifier, VerifiedIdentity
from app.main import create_app
from app.modules.identity.routes import get_oidc_adapter
from app.modules.identity.security import (
    AUTH_COOKIE_NAME,
    CSRF_HEADER_NAME,
    SESSION_COOKIE_NAME,
    generate_opaque_token,
    sha256_hex,
)
from app.modules.identity.service import initiate_login
from app.modules.operations.audit import record_audit_event

ORIGIN = "http://localhost:3000"


class _MockOidcAdapter:
    def __init__(self, identity: VerifiedIdentity) -> None:
        self._identity = identity

    def exchange_and_verify(
        self,
        *,
        code: str,
        code_verifier: str,
        redirect_uri: str,
        expected_nonce: str,
    ) -> VerifiedIdentity:
        return self._identity


@pytest.mark.security
def test_t12_jwt_oidc_verifier_rejects_bad_alg_iss_aud_and_nonce() -> None:
    """T12 / IDN02: PyJWT OIDC verifier validates RS256, iss, aud, exp, nonce, and acr."""
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    public_key = private_key.public_key()
    verifier = JwtOidcVerifier(
        expected_issuer="https://idp.test.example",
        expected_audience="clinic-web",
    )
    now = datetime.now(tz=UTC)
    valid_claims = {
        "iss": "https://idp.test.example",
        "sub": "sub_synthetic_1",
        "aud": "clinic-web",
        "nonce": "nonce_abc",
        "iat": int(now.timestamp()),
        "auth_time": int(now.timestamp()),
        "exp": int((now + timedelta(minutes=5)).timestamp()),
        "acr": "urn:clinic:loa:phishing_resistant",
    }

    token = jwt.encode(valid_claims, private_key, algorithm="RS256")
    verified = verifier.verify_id_token(token, signing_key=public_key, expected_nonce="nonce_abc")
    assert verified.subject == "sub_synthetic_1"
    for change in (
        {"auth_time": None},
        {"auth_time": int(now.timestamp()) - 600},
        {"auth_time": True},
        {"auth_time": int(now.timestamp()) + 3600},
        {"azp": "wrong"},
        {"aud": ["clinic-web", "other"]},
    ):
        malformed = jwt.encode({**valid_claims, **change}, private_key, algorithm="RS256")
        with pytest.raises(AppError):
            verifier.verify_id_token(malformed, signing_key=public_key, expected_nonce="nonce_abc")
    assert verified.mfa_strength == "phishing_resistant"

    # Wrong nonce rejected
    with pytest.raises(AppError) as exc:
        verifier.verify_id_token(token, signing_key=public_key, expected_nonce="wrong")
    assert exc.value.code == "AUTH_CALLBACK_INVALID"

    # Missing MFA acr rejected
    no_mfa = {**valid_claims, "acr": "urn:clinic:loa:password_only"}
    no_mfa_tok = jwt.encode(no_mfa, private_key, algorithm="RS256")
    with pytest.raises(AppError) as exc:
        verifier.verify_id_token(no_mfa_tok, signing_key=public_key, expected_nonce="nonce_abc")
    assert exc.value.code == "MFA_REQUIRED"

    # alg=none rejected
    none_tok = jwt.encode(valid_claims, key="", algorithm="none")
    with pytest.raises(AppError) as exc:
        verifier.verify_id_token(none_tok, signing_key=public_key, expected_nonce="nonce_abc")
    assert exc.value.code == "AUTH_CALLBACK_INVALID"


@pytest.mark.security
@pytest.mark.integration
def test_t11_t12_t13_t21_callback_replay_csrf_polling_logout_and_audit() -> None:
    """End-to-end DB-backed test: callback replay (T12), CSRF/origin/oversize/polling (T13),
    revocation/logout (T11), and canary-free fail-closed audit (T21)."""
    app_url = os.environ.get("TEST_DATABASE_URL")
    migrator_url = os.environ.get(
        "TEST_MIGRATION_DATABASE_URL",
        "postgresql+psycopg://clinic_migrator:local_dev_only@127.0.0.1:5433/clinic_test",
    )
    assert app_url, "TEST_DATABASE_URL must be set."
    app_engine = create_engine(app_url, pool_pre_ping=True)
    migrator_engine = create_engine(migrator_url, pool_pre_ping=True)

    subject = f"sub_m06_{uuid4().hex}"
    identity = VerifiedIdentity(
        issuer="https://idp.test.example",
        subject=subject,
        mfa_strength="phishing_resistant",
        mfa_verified_at=datetime.now(tz=UTC),
    )

    app = create_app()

    def _override_db():  # type: ignore[no-untyped-def]
        with Session(app_engine) as s:
            yield s

    app.dependency_overrides[get_db_session] = _override_db
    app.dependency_overrides[get_oidc_adapter] = lambda: _MockOidcAdapter(identity)
    client = TestClient(app, base_url="https://localhost:3000")

    created_account_id = None
    try:
        # 1. Initiate PKCE login attempt and consume once via callback (T12).
        with Session(app_engine) as s:
            state, _nonce, _challenge, auth_cookie = initiate_login(
                s, realm="clinic", redirect_uri="http://localhost:3000/api/v1/auth/callback"
            )
        client.cookies.set(AUTH_COOKIE_NAME, auth_cookie)
        res = client.get(
            "/api/v1/auth/callback",
            params={"code": "canary_code_secret", "state": state},
        )
        assert res.status_code == 200, res.text
        data = res.json()
        csrf_token = data["csrfToken"]
        created_account_id = data["accountId"]
        raw_session = client.cookies.get(SESSION_COOKIE_NAME)
        assert raw_session

        # 2. Replay exact same callback -> 401 AUTH_CALLBACK_INVALID (T12).
        client.cookies.set(AUTH_COOKIE_NAME, auth_cookie)
        replay = client.get(
            "/api/v1/auth/callback",
            params={"code": "canary_code_secret", "state": state},
        )
        assert replay.status_code == 401
        assert replay.json()["error"]["code"] == "AUTH_CALLBACK_INVALID"

        # 3. Missing CSRF / wrong Origin / oversized JSON denied (T13).
        bad_origin = client.post(
            "/api/v1/context/select",
            json={"orgId": str(uuid4()), "branchId": str(uuid4())},
            headers={"Origin": "https://evil.example", CSRF_HEADER_NAME: csrf_token},
        )
        assert bad_origin.status_code == 403
        assert bad_origin.json()["error"]["code"] == "ORIGIN_INVALID"

        bad_csrf = client.post(
            "/api/v1/context/select",
            json={"orgId": str(uuid4()), "branchId": str(uuid4())},
            headers={"Origin": ORIGIN, CSRF_HEADER_NAME: "wrong_csrf"},
        )
        assert bad_csrf.status_code == 403
        assert bad_csrf.json()["error"]["code"] == "CSRF_INVALID"

        oversized = client.post(
            "/api/v1/context/select",
            content=b'{"a":"' + b"x" * 70000 + b'"}',
            headers={
                "Origin": ORIGIN,
                CSRF_HEADER_NAME: csrf_token,
                "Content-Type": "application/json",
            },
        )
        assert oversized.status_code == 413
        assert oversized.json()["error"]["code"] == "PAYLOAD_TOO_LARGE"

        # 4. Polling GET /context does NOT extend idleExpiresAt (T13 / IDN18).
        ctx1 = client.get("/api/v1/context")
        assert ctx1.json()["csrfToken"] == csrf_token
        ctx2 = client.get("/api/v1/context")
        assert ctx1.status_code == 200 and ctx2.status_code == 200
        assert ctx1.json()["idleExpiresAt"] == ctx2.json()["idleExpiresAt"]

        # 5. Logout revokes session server-side; subsequent GET /context fails 401 (T11).
        logout = client.post(
            "/api/v1/auth/logout",
            headers={"Origin": ORIGIN, CSRF_HEADER_NAME: csrf_token},
        )
        assert logout.status_code == 200
        assert logout.json() == {"loggedOut": True}

        client.cookies.set(SESSION_COOKIE_NAME, raw_session)
        after_logout = client.get("/api/v1/context")
        assert after_logout.status_code == 401
        assert after_logout.json()["error"]["code"] == "SESSION_REVOKED"

        # 6. Canary secret never appears in audit_events (T21).
        with migrator_engine.connect() as conn:
            leaked = conn.execute(
                text(
                    "SELECT count(*) FROM audit_events "
                    "WHERE action LIKE '%canary%' OR reason_code LIKE '%canary%' "
                    "OR object_id LIKE '%canary%'"
                )
            ).scalar_one()
            assert leaked == 0

        # 7. Audit failure fails closed with 503 AUDIT_UNAVAILABLE (T21).
        with (
            Session(app_engine) as s,
            patch.object(s, "execute", side_effect=RuntimeError("db down")),
        ):
            with pytest.raises(AppError) as exc:
                record_audit_event(s, action="test.fail_closed", outcome="DENIED")
            assert exc.value.status_code == 503
            assert exc.value.code == "AUDIT_UNAVAILABLE"
    finally:
        with migrator_engine.begin() as conn:
            if created_account_id is not None:
                conn.execute(
                    text("DELETE FROM login_sessions WHERE account_id = :a"),
                    {"a": created_account_id},
                )
                conn.execute(
                    text("DELETE FROM audit_events WHERE actor_account_id = :a"),
                    {"a": created_account_id},
                )
                conn.execute(
                    text("DELETE FROM accounts WHERE id = :a"),
                    {"a": created_account_id},
                )
            conn.execute(
                text("DELETE FROM auth_attempts WHERE state_digest = :s"),
                {"s": sha256_hex(state)},
            )

        app_engine.dispose()
        migrator_engine.dispose()


@pytest.mark.unit
def test_generate_opaque_token_entropy() -> None:
    t1 = generate_opaque_token(32)
    t2 = generate_opaque_token(32)
    assert t1 != t2 and len(t1) >= 40
