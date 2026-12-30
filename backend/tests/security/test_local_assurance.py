"""LD10. A legacy elevated ACR must never substitute for method evidence."""

from datetime import UTC, datetime

import jwt
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa

from app.core.errors import AppError
from app.infrastructure.oidc import JwtOidcVerifier


def test_ld10_execution_methods() -> None:
    issuer = "http://localhost:8080/realms/clinic-local"
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    verifier = JwtOidcVerifier(
        expected_issuer=issuer, expected_audience="clinic-web", require_local_webauthn=True
    )
    now = int(datetime.now(UTC).timestamp())

    def verify(methods: object) -> str:
        token = jwt.encode(
            {
                "iss": issuer,
                "aud": "clinic-web",
                "sub": "fixture",
                "nonce": "challenge",
                "exp": now + 60,
                "iat": now,
                "auth_time": now,
                "acr": "urn:clinic:loa:phishing_resistant",
                "amr": methods,
            },
            key,
            algorithm="RS256",
        )
        return verifier.verify_id_token(
            token, signing_key=key.public_key(), expected_nonce="challenge"
        ).mfa_strength

    for incomplete in (
        None,
        [],
        "pwd webauthn",
        ["pwd"],
        ["webauthn"],
        ["otp"],
        ["pwd", "webauthn"],
        ["passkey", "other"],
    ):
        with pytest.raises(AppError, match="MFA_REQUIRED"):
            verify(incomplete)
    assert verify(["pwd", "otp"]) == "standard"
    assert verify(["passkey"]) == "phishing_resistant"
    assert verify(["pwd", "passkey"]) == "phishing_resistant"
