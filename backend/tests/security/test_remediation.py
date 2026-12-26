"""M0-R verifies provider boundaries against isolated HTTP and PostgreSQL fixtures."""

import os
from datetime import UTC, datetime
from unittest.mock import patch

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.infrastructure.keycloak import Client
from app.modules.identity.security import sha256_hex
from app.modules.identity.service import handle_oidc_callback, initiate_login

ISSUER = "https://test.example/realms/clinic"
CLIENT = Client(ISSUER, "desk", "fixture", "https://desk.example/api/v1/auth/callback")


def test_r01_signed_exchange() -> None:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    now = int(datetime.now(UTC).timestamp())
    token = jwt.encode(
        {
            "iss": ISSUER,
            "aud": "desk",
            "sub": "synthetic",
            "nonce": "test",
            "exp": now + 60,
            "iat": now,
            "auth_time": now,
            "acr": "urn:clinic:loa:mfa",
        },
        key,
        algorithm="RS256",
        headers={"kid": "test"},
    )
    jwk = jwt.algorithms.RSAAlgorithm.to_jwk(key.public_key(), as_dict=True)

    def serve(req: httpx.Request) -> httpx.Response:
        if req.url.path.endswith("configuration"):
            return httpx.Response(
                200,
                json={
                    "issuer": ISSUER,
                    "authorization_endpoint": ISSUER + "/authorize",
                    "token_endpoint": ISSUER + "/token",
                    "jwks_uri": ISSUER + "/keys",
                },
            )
        if req.url.path.endswith("/token"):
            assert b"code_verifier=proof" in req.content
            return httpx.Response(200, json={"id_token": token})
        assert req.url.path.endswith("/keys")
        return httpx.Response(200, json={"keys": [{**jwk, "kid": "test", "alg": "RS256"}]})

    factory = httpx.Client
    with patch(
        "app.infrastructure.keycloak.httpx.Client",
        side_effect=lambda **kw: factory(transport=httpx.MockTransport(serve), **kw),
    ):
        assert "code_challenge_method=S256" in CLIENT.authorize_url("state", "test", "challenge")
        identity = CLIENT.exchange_and_verify(
            code="test", code_verifier="proof", redirect_uri=CLIENT.callback, expected_nonce="test"
        )
        assert identity.subject == "synthetic"
        with pytest.raises(AppError):
            CLIENT.exchange_and_verify(
                code="test",
                code_verifier="proof",
                redirect_uri=CLIENT.callback,
                expected_nonce="different",
            )


def test_r01_wrong_metadata() -> None:
    def wrong(req: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"issuer": "https://other.example"})

    with httpx.Client(transport=httpx.MockTransport(wrong)) as http, pytest.raises(ValueError):
        CLIENT.metadata(http)


@pytest.mark.integration
def test_r03_consumed_before_external_call() -> None:
    engine = create_engine(os.environ["TEST_DATABASE_URL"])
    with Session(engine) as db:
        state, _, _, cookie = initiate_login(db, realm="clinic", redirect_uri=CLIENT.callback)
        calls = []

        class Provider:
            def exchange_and_verify(self, **kwargs):
                assert not db.in_transaction()
                calls.append(True)
                raise AppError("PROVIDER_UNAVAILABLE", "server", 503)

        try:
            for expected in ("PROVIDER_UNAVAILABLE", "AUTH_CALLBACK_INVALID"):
                with pytest.raises(AppError) as error:
                    handle_oidc_callback(
                        db,
                        code="synthetic",
                        state=state,
                        auth_cookie=cookie,
                        oidc_adapter=Provider(),
                    )
                assert error.value.code == expected
            assert calls == [True]
        finally:
            with create_engine(os.environ["TEST_MIGRATION_DATABASE_URL"]).begin() as conn:
                conn.execute(
                    text("DELETE FROM auth_attempts WHERE state_digest=:digest"),
                    {"digest": sha256_hex(state)},
                )
    engine.dispose()
