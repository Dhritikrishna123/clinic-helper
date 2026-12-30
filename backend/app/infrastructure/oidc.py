"""OIDC protocol verifier adapter (S01, D16, D17, D19).

Uses PyJWT to verify RS256 ID tokens against configured issuer, audience, expiry,
nonce, and allowed algorithms (rejecting alg=none and symmetric confusion).
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any, Protocol

import jwt

from app.core.errors import AppError

ALLOWED_ID_TOKEN_ALGORITHMS = ("RS256", "ES256")


@dataclass(frozen=True)
class VerifiedIdentity:
    issuer: str
    subject: str
    mfa_strength: str  # "phishing_resistant" | "standard"
    mfa_verified_at: datetime


class OidcProviderAdapter(Protocol):
    def exchange_and_verify(
        self,
        *,
        code: str,
        code_verifier: str,
        redirect_uri: str,
        expected_nonce: str,
    ) -> VerifiedIdentity: ...


class JwtOidcVerifier:
    """Validate OIDC ID tokens using PyJWT and a static/JWKS public key provider."""

    def __init__(
        self,
        *,
        expected_issuer: str,
        expected_audience: str,
        require_local_webauthn: bool = False,
        phishing_resistant_acr: str = "urn:clinic:loa:phishing_resistant",
        standard_mfa_acr: str = "urn:clinic:loa:mfa",
    ) -> None:
        self.expected_issuer = expected_issuer
        self.require_local_webauthn = require_local_webauthn
        self.expected_audience = expected_audience
        self.phishing_resistant_acr = phishing_resistant_acr
        self.standard_mfa_acr = standard_mfa_acr

    def verify_id_token(
        self,
        raw_id_token: str,
        *,
        signing_key: Any,
        expected_nonce: str,
    ) -> VerifiedIdentity:
        try:
            header = jwt.get_unverified_header(raw_id_token)
            alg = header.get("alg")
            if alg not in ALLOWED_ID_TOKEN_ALGORITHMS:
                raise AppError("AUTH_CALLBACK_INVALID", "authentication", 401)

            claims = jwt.decode(
                raw_id_token,
                key=signing_key,
                algorithms=list(ALLOWED_ID_TOKEN_ALGORITHMS),
                issuer=self.expected_issuer,
                audience=self.expected_audience,
                options={"require": ["iss", "sub", "aud", "exp", "iat", "nonce"]},
                leeway=30,
            )
        except AppError:
            raise
        except Exception as exc:
            raise AppError("AUTH_CALLBACK_INVALID", "authentication", 401) from exc

        if claims.get("nonce") != expected_nonce:
            raise AppError("AUTH_CALLBACK_INVALID", "authentication", 401)

        issuer = claims.get("iss")
        subject = claims.get("sub")
        if not isinstance(issuer, str) or not isinstance(subject, str) or not subject:
            raise AppError("AUTH_CALLBACK_INVALID", "authentication", 401)

        if (
            "azp" in claims or isinstance(claims["aud"], list) and len(claims["aud"]) > 1
        ) and claims.get("azp") != self.expected_audience:
            raise AppError("AUTH_CALLBACK_INVALID", "authentication", 401)
        acr = claims.get("acr")
        if self.require_local_webauthn:
            methods = claims.get("amr")
            if not isinstance(methods, list) or not all(isinstance(m, str) for m in methods):
                raise AppError("MFA_REQUIRED", "authentication", 401)
            if set(methods) in ({"passkey"}, {"pwd", "passkey"}):
                mfa_strength = "phishing_resistant"
            elif set(methods) == {"pwd", "otp"} and issuer.endswith("/clinic-local"):
                mfa_strength = "standard"
            else:
                raise AppError("MFA_REQUIRED", "authentication", 401)
        elif acr == self.phishing_resistant_acr:
            mfa_strength = "phishing_resistant"
        elif acr == self.standard_mfa_acr:
            mfa_strength = "standard"
        else:
            # S01: Reject non-MFA logins for all staff.
            raise AppError("MFA_REQUIRED", "authentication", 401)

        auth_time_raw = claims.get("auth_time")
        now = datetime.now(tz=UTC).timestamp()
        if type(auth_time_raw) is not int or not 0 < auth_time_raw <= now + 30:
            raise AppError("AUTH_CALLBACK_INVALID", "authentication", 401)
        if now - auth_time_raw > 300:
            raise AppError("MFA_REQUIRED", "authentication", 401)
        mfa_verified_at = datetime.fromtimestamp(auth_time_raw, tz=UTC)

        return VerifiedIdentity(
            issuer=issuer,
            subject=subject,
            mfa_strength=mfa_strength,
            mfa_verified_at=mfa_verified_at,
        )
