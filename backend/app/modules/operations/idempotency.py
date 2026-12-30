"""Idempotency key validation, advisory locking, and receipt replay (F01, C02 Rank 2)."""

import hashlib
import hmac
import json
from dataclasses import dataclass
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.identity.security import sha256_hex

IDEMPOTENCY_HEADER_NAME = "Idempotency-Key"
API_VERSION = "v1"
RECEIPT_RETENTION_DAYS = 7


@dataclass(frozen=True)
class IdempotencySlot:
    key_digest: str
    request_fingerprint: str
    replay_status: int | None
    replay_body: dict[str, Any] | None


def require_idempotency_key(raw_key: str | None) -> str:
    if not raw_key or len(raw_key.strip()) < 16 or len(raw_key) > 128:
        raise AppError("IDEMPOTENCY_KEY_REQUIRED", "validation", 422)
    return raw_key.strip()


def compute_fingerprint(
    *,
    method: str,
    operation: str,
    resource_id: str,
    body: dict[str, Any],
) -> str:
    canonical = json.dumps(
        {
            "method": method.upper(),
            "operation": operation,
            "resourceId": resource_id,
            "body": body,
        },
        sort_keys=True,
        separators=(",", ":"),
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def acquire_idempotency_slot(
    db: Session,
    *,
    actor_account_id: UUID,
    org_id: UUID | None,
    branch_id: UUID | None,
    operation: str,
    raw_key: str,
    request_fingerprint: str | None,
) -> IdempotencySlot:
    """Acquire nonblocking tx-scoped advisory lock (Rank 2) and check durable receipt (F01)."""
    db.execute(
        text("""
        SELECT set_config('app.receipt_actor',:a,true),set_config('app.receipt_org',:o,true),
               set_config('app.receipt_branch',:b,true)
    """),
        {"a": str(actor_account_id), "o": str(org_id or ""), "b": str(branch_id or "")},
    )
    raw_key = require_idempotency_key(raw_key)
    key_digest = sha256_hex(raw_key)
    # The random command key never enters the database. Preserve legacy
    # unkeyed rows for their existing replay window only.
    legacy = request_fingerprint
    if request_fingerprint is not None:
        request_fingerprint = (
            "v2:" + hmac.digest(raw_key.encode(), request_fingerprint.encode(), "sha256").hex()
        )
    lock_material = (
        f"{actor_account_id}:{org_id or ''}:{branch_id or ''}:"
        f"{API_VERSION}:{operation}:{key_digest}"
    )
    acquired = db.execute(
        text("SELECT pg_try_advisory_xact_lock(hashtextextended(:m, 0))"),
        {"m": lock_material},
    ).scalar_one()
    if not acquired:
        raise AppError("IN_PROGRESS", "conflict", 409)

    existing = db.execute(
        text(
            """
            SELECT request_fingerprint, status_code, response_json,
                   expires_at <= clock_timestamp() AS expired
            FROM operation_receipts
            WHERE actor_account_id = :actor
              AND org_id IS NOT DISTINCT FROM CAST(:o AS uuid)
              AND branch_id IS NOT DISTINCT FROM CAST(:b AS uuid)
              AND api_version = :api_version
              AND operation = :operation
              AND idempotency_key_digest = :key_digest
            """
        ),
        {
            "actor": actor_account_id,
            "o": org_id,
            "b": branch_id,
            "api_version": API_VERSION,
            "operation": operation,
            "key_digest": key_digest,
        },
    ).fetchone()

    if existing is None:
        if request_fingerprint is None:
            raise AppError("NOT_FOUND", "not_found", 404)
        return IdempotencySlot(
            key_digest=key_digest,
            request_fingerprint=request_fingerprint,
            replay_status=None,
            replay_body=None,
        )

    if existing.expired:
        raise AppError("KEY_EXPIRED", "conflict", 409)

    if request_fingerprint is None:
        request_fingerprint = str(existing.request_fingerprint)
    elif not hmac.compare_digest(str(existing.request_fingerprint), request_fingerprint) and (
        str(existing.request_fingerprint).startswith("v2:")
        or legacy != existing.request_fingerprint
    ):
        raise AppError("KEY_REUSED", "validation", 422)

    body_data = existing.response_json if isinstance(existing.response_json, dict) else {}
    return IdempotencySlot(
        key_digest=key_digest,
        request_fingerprint=request_fingerprint,
        replay_status=int(existing.status_code),
        replay_body=body_data,
    )


def save_operation_receipt(
    db: Session,
    *,
    actor_account_id: UUID,
    org_id: UUID | None,
    branch_id: UUID | None,
    operation: str,
    slot: IdempotencySlot,
    status_code: int,
    safe_response_body: dict[str, Any],
    receipt_id: UUID | None = None,
) -> None:
    """Persist minimal receipt inside the business transaction (never store raw tokens/PII)."""
    db.execute(
        text(
            """
            INSERT INTO operation_receipts (
                id, actor_account_id, org_id, branch_id, api_version,
                operation, idempotency_key_digest, request_fingerprint,
                status_code, response_json, expires_at
            ) VALUES (
                :id, :actor, :org_id, :branch_id, :api_version,
                :operation, :key_digest, :fingerprint,
                :status_code, CAST(:response_json AS jsonb),
                clock_timestamp() + make_interval(days => :days)
            )
            """
        ),
        {
            "id": receipt_id or uuid4(),
            "actor": actor_account_id,
            "org_id": org_id,
            "branch_id": branch_id,
            "api_version": API_VERSION,
            "operation": operation,
            "key_digest": slot.key_digest,
            "fingerprint": slot.request_fingerprint,
            "status_code": status_code,
            "response_json": json.dumps(safe_response_body),
            "days": RECEIPT_RETENTION_DAYS,
        },
    )
