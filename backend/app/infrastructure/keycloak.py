"""Keycloak authorization code flow. Only configured endpoints receive credentials."""

from dataclasses import dataclass, field
from urllib.parse import urlencode, urlsplit

import httpx
import jwt

from app.core.errors import AppError
from app.core.settings import get_settings
from app.infrastructure.oidc import JwtOidcVerifier, VerifiedIdentity


@dataclass(frozen=True)
class Client:
    issuer: str
    audience: str
    secret: str = field(repr=False)
    callback: str

    def metadata(self, http: httpx.Client) -> dict[str, str]:
        response = http.get(self.issuer + "/.well-known/openid-configuration")
        response.raise_for_status()
        doc = response.json()
        if doc["issuer"] != self.issuer:
            raise ValueError("Unexpected issuer")
        endpoints = {}
        for name in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
            url = doc[name]
            parsed = urlsplit(url)
            if (
                (parsed.scheme, parsed.netloc)
                != (urlsplit(self.issuer).scheme, urlsplit(self.issuer).netloc)
                or parsed.fragment
                or parsed.query
            ):
                raise ValueError("Unexpected endpoint")
            endpoints[name] = url
        return endpoints

    def authorize_url(
        self, state: str, nonce: str, challenge: str, method: str = "password"
    ) -> str:
        scope = "openid"
        if self.local_methods:
            route = {
                "setup": "otp",
                "register": "otp",
                "update": "continue",
                "change": "passkey",
                "device": "passkey",
                "codes": "passkey",
            }.get(method, method)
            scope += " desk-" + route
        elif method != "password":
            raise AppError("LOGIN_METHOD_UNAVAILABLE", "authentication", 400)
        try:
            with httpx.Client(timeout=5, trust_env=False) as http:
                endpoint = self.metadata(http)["authorization_endpoint"]
        except (httpx.HTTPError, KeyError, ValueError, TypeError) as exc:
            raise AppError("PROVIDER_UNAVAILABLE", "server", 503) from exc
        action = {
            "setup": "webauthn-register-passwordless",
            "device": "webauthn-register-passwordless",
            "change": "UPDATE_PASSWORD",
            "update": "UPDATE_PASSWORD",
            "codes": "CONFIGURE_TOTP",
            "register": "CONFIGURE_TOTP",
        }.get(method)
        return (
            endpoint
            + "?"
            + urlencode(
                {
                    "response_type": "code",
                    "scope": scope,
                    **({"kc_action": action} if action else {}),
                    "client_id": self.audience,
                    "redirect_uri": self.callback,
                    "state": state,
                    "nonce": nonce,
                    "code_challenge_method": "S256",
                    "code_challenge": challenge,
                    "max_age": 0,
                    "prompt": "create" if method == "register" else "login",
                }
            )
        )

    def exchange_and_verify(
        self, *, code: str, code_verifier: str, redirect_uri: str, expected_nonce: str
    ) -> VerifiedIdentity:
        if redirect_uri != self.callback:
            raise AppError("AUTH_CALLBACK_INVALID", "authentication", 401)
        try:
            with httpx.Client(timeout=5, trust_env=False) as http:
                endpoints = self.metadata(http)
                res = http.post(
                    endpoints["token_endpoint"],
                    data={
                        "grant_type": "authorization_code",
                        "code": code,
                        "redirect_uri": self.callback,
                        "client_id": self.audience,
                        "code_verifier": code_verifier,
                        "client_secret": self.secret,
                    },
                )
                res.raise_for_status()
                token = res.json()["id_token"]
                header = jwt.get_unverified_header(token)
                keys = http.get(endpoints["jwks_uri"])
                keys.raise_for_status()
                candidates = [
                    key
                    for key in keys.json()["keys"]
                    if key.get("kid") == header["kid"]
                    and key.get("use", "sig") == "sig"
                    and key.get("alg", header["alg"]) == header["alg"]
                ]
                if len(candidates) != 1 or not header["kid"]:
                    raise ValueError("Unknown signing key")
                key = jwt.PyJWK.from_dict(candidates[0])
                return JwtOidcVerifier(
                    expected_issuer=self.issuer,
                    expected_audience=self.audience,
                    require_local_webauthn=self.local_methods,
                ).verify_id_token(token, signing_key=key.key, expected_nonce=expected_nonce)
        except AppError:
            raise
        except httpx.TransportError as exc:
            raise AppError("PROVIDER_UNAVAILABLE", "server", 503) from exc
        except (
            ValueError,
            KeyError,
            TypeError,
            AttributeError,
            jwt.PyJWTError,
            httpx.HTTPStatusError,
        ) as exc:
            raise AppError("AUTH_CALLBACK_INVALID", "authentication", 401) from exc

    @property
    def local_methods(self) -> bool:
        return get_settings().environment == "development" and self.issuer in {
            "http://localhost:8080/realms/clinic-local",
            "http://localhost:8080/realms/platform-local",
        }


def configured_client(realm: str) -> Client:
    config = get_settings()
    issuer, audience, secret = (
        (config.oidc_issuer, config.oidc_client_id, config.oidc_client_secret)
        if realm == "clinic"
        else (config.platform_issuer, config.platform_client_id, config.platform_client_secret)
    )
    origin = config.public_origin.rstrip("/")
    issuer = issuer.rstrip("/")
    for url in (origin, issuer):
        parsed = urlsplit(url)
        local = config.environment in ("development", "test") and parsed.hostname in (
            "localhost",
            "127.0.0.1",
        )
        if (
            not parsed.hostname
            or parsed.username
            or parsed.query
            or parsed.fragment
            or (parsed.scheme != "https" and not (local and parsed.scheme == "http"))
        ):
            raise AppError("PROVIDER_UNAVAILABLE", "server", 503)
    if (
        not secret
        or not audience
        or realm not in ("clinic", "platform")
        or config.oidc_issuer.rstrip("/") == config.platform_issuer.rstrip("/")
        or origin not in config.allowed_origins
    ):
        raise AppError("PROVIDER_UNAVAILABLE", "server", 503)
    return Client(issuer, audience, secret, origin + "/api/v1/auth/callback")
