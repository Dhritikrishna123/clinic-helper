"""Safe append-only audit event writer (O01, T21).

Only allowlisted opaque fields are accepted. Raw tokens, cookies, request bodies,
search strings, phone numbers, and patient names are never logged or persisted.
"""

from typing import Literal
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.request_context import get_request_id

AuditOutcome = Literal["ALLOWED", "DENIED", "ERROR"]


def record_audit_event(
    db: Session,
    *,
    action: str,
    outcome: AuditOutcome,
    actor_account_id: UUID | None = None,
    realm: str | None = None,
    org_id: UUID | None = None,
    branch_id: UUID | None = None,
    object_type: str | None = None,
    object_id: str | None = None,
    reason_code: str | None = None,
    request_id: str | None = None,
) -> UUID:
    """Persist an allowlisted append-only audit row; fail closed if audit write fails."""
    event_id = uuid4()
    req_id = request_id or get_request_id()
    try:
        db.execute(
            text(
                """
                INSERT INTO audit_events (
                    id, actor_account_id, realm, org_id, branch_id,
                    action, outcome, object_type, object_id, reason_code, request_id
                ) VALUES (
                    :id, :actor_account_id, :realm, :org_id, :branch_id,
                    :action, :outcome, :object_type, :object_id, :reason_code, :request_id
                )
                """
            ),
            {
                "id": event_id,
                "actor_account_id": actor_account_id,
                "realm": realm,
                "org_id": org_id,
                "branch_id": branch_id,
                "action": action,
                "outcome": outcome,
                "object_type": object_type,
                "object_id": object_id,
                "reason_code": reason_code,
                "request_id": req_id,
            },
        )
    except DBAPIError as exc:
        if getattr(exc.orig,"sqlstate",None) in {"40P01","40001","55P03","57014"}:
            raise
        raise AppError("AUDIT_UNAVAILABLE","unavailable",503) from exc
    except Exception as exc:
        raise AppError("AUDIT_UNAVAILABLE", "unavailable", 503) from exc
    return event_id
