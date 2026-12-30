"""Authorized, allowlisted operation lookup (P07, T06, T07)."""

from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.settings import get_settings
from app.infrastructure.database import get_db_session
from app.infrastructure.db_guards import guard_write, run_with_retry
from app.modules.identity.security import CSRF_HEADER_NAME, SESSION_COOKIE_NAME, is_origin_allowed
from app.modules.identity.service import (
    require_branch_role,
    resolve_authenticated_session,
    verify_csrf,
)
from app.modules.operations.idempotency import acquire_idempotency_slot

router = APIRouter(prefix="/api/v1", tags=["operations"])


class Lookup(BaseModel):
    model_config = ConfigDict(extra="forbid")
    operation: Literal[
        "patient.create", "appointment.create", "appointment.cancel", "appointment.move"
    ]
    key: str = Field(min_length=16, max_length=128)


class Receipt(BaseModel):
    statusCode: int
    patientId: UUID | None = None
    appointmentId: UUID | None = None
    version: int | None = None
    status: str | None = None
    code: str | None = None


@router.post(
    "/organizations/{org_id}/branches/{branch_id}/operations/lookup",
    response_model_exclude_none=True,
)
def lookup(
    org_id: str,
    branch_id: str,
    body: Lookup,
    request: Request,
    response: Response,
    db: Session = Depends(get_db_session),  # noqa: B008
) -> Receipt:
    response.headers["Cache-Control"] = "no-store"
    if not is_origin_allowed(request.headers.get("Origin"), get_settings().allowed_origins):
        raise AppError("ORIGIN_INVALID", "authorization", 403)
    ctx = resolve_authenticated_session(
        db, raw_session_token=request.cookies.get(SESSION_COOKIE_NAME), touch_activity=False
    )
    verify_csrf(ctx, request.headers.get(CSRF_HEADER_NAME))
    org, branch, _ = require_branch_role(
        db,
        ctx,
        org_id_raw=org_id,
        branch_id_raw=branch_id,
        allowed_roles=("OWNER", "RECEPTION"),
        action="operation.lookup",
    )
    if (ctx.active_org_id, ctx.active_branch_id) != (org, branch):
        raise AppError("NOT_FOUND", "not_found", 404)

    def read() -> Receipt:
        guard_write(db, ctx, body.operation, org, branch)
        slot = acquire_idempotency_slot(
            db,
            actor_account_id=ctx.account_id,
            org_id=org,
            branch_id=branch,
            operation=body.operation,
            raw_key=body.key,
            request_fingerprint=None,
        )
        if not slot.replay_body or not slot.replay_status:
            raise AppError("NOT_FOUND", "not_found", 404)
        allowed = (
            ("patientId",)
            if body.operation == "patient.create"
            else ("appointmentId", "version", "status", "code")
        )
        result = Receipt(
            statusCode=slot.replay_status,
            **{k: v for k, v in slot.replay_body.items() if k in allowed},
        )
        db.commit()
        return result

    return run_with_retry(db, read)
