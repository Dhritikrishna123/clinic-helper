"""Cryptographic and HTTP security helpers for identity & sessions (S01, S02, S05)."""

import base64
import hashlib
import hmac
import secrets
from urllib.parse import urlsplit

SESSION_COOKIE_NAME = "__Host-clinic_session"
AUTH_COOKIE_NAME = "__Host-clinic_auth"
CSRF_HEADER_NAME = "X-CSRF-Token"

IDLE_TIMEOUT_MINUTES = 15
ABSOLUTE_TIMEOUT_HOURS = 8
AUTH_ATTEMPT_TTL_SECONDS = 300
STEP_UP_MAX_AGE_MINUTES = 5
MAX_JSON_PAYLOAD_BYTES = 65536


def generate_opaque_token(nbytes: int = 32) -> str:
    """Return a URL-safe opaque token with at least 256 bits of entropy."""
    return secrets.token_urlsafe(nbytes)


def sha256_hex(value: str) -> str:
    """Return lowercase SHA-256 hex digest of a secret token or state."""
    return hashlib.sha256(value.encode("utf-8")).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode("utf-8"), b.encode("utf-8"))


def make_pkce_challenge(code_verifier: str) -> str:
    digest = hashlib.sha256(code_verifier.encode("ascii")).digest()
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")


def is_origin_allowed(origin_header: str | None, allowed_origins: list[str]) -> bool:
    """Strictly validate exact Origin header match without wildcards (S02)."""
    if not origin_header:
        return False
    parsed = urlsplit(origin_header)
    if not parsed.scheme or not parsed.netloc:
        return False
    normalized = f"{parsed.scheme}://{parsed.netloc}"
    return normalized in allowed_origins
