"""HTTP routes for M1-03 templates, dated sessions, leave, and availability."""

from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.settings import get_settings
from app.infrastructure.database import get_db_session
from app.modules.identity.security import (
    CSRF_HEADER_NAME,
    SESSION_COOKIE_NAME,
    is_origin_allowed,
)
from app.modules.identity.service import resolve_authenticated_session, verify_csrf
from app.modules.operations.idempotency import IDEMPOTENCY_HEADER_NAME, require_idempotency_key
from app.modules.scheduling.schemas import (
    AvailabilityResponse,
    CreateLeaveRequest,
    CreateSessionRequest,
    CreateTemplateRequest,
    GeneratedSessions,
    GenerateRequest,
    LeaveResponse,
    SessionResponse,
    TemplateResponse,
)
from app.modules.scheduling.service import (
    create_session,
    create_template,
    generate_sessions,
    get_session_availability,
    record_leave,
)

router = APIRouter(prefix="/api/v1", tags=["scheduling"])


def _enforce_origin(request: Request) -> None:
    if not is_origin_allowed(request.headers.get("Origin"), get_settings().allowed_origins):
        raise AppError("ORIGIN_INVALID", "authorization", 403)


@router.post(
    "/organizations/{org_id}/branches/{branch_id}/templates",
    response_model=TemplateResponse,
    status_code=201,
)
def post_create_template(
    org_id: str,
    branch_id: str,
    request: Request,
    body: CreateTemplateRequest,
    db: Session = Depends(get_db_session),  # noqa: B008
) -> Response:
    _enforce_origin(request)
    ctx = resolve_authenticated_session(
        db, raw_session_token=request.cookies.get(SESSION_COOKIE_NAME), touch_activity=False
    )
    verify_csrf(ctx, request.headers.get(CSRF_HEADER_NAME))
    idem_key = require_idempotency_key(request.headers.get(IDEMPOTENCY_HEADER_NAME))
    res = create_template(
        db, ctx, org_id_raw=org_id, branch_id_raw=branch_id, body=body, idempotency_key=idem_key
    )
    return JSONResponse(
        status_code=201,
        content=res.model_dump(mode="json"),
        headers={"Cache-Control": "no-store"},
    )


@router.post(
    "/organizations/{org_id}/branches/{branch_id}/sessions",
    response_model=SessionResponse,
    status_code=201,
)
def post_create_session(
    org_id: str,
    branch_id: str,
    request: Request,
    body: CreateSessionRequest,
    db: Session = Depends(get_db_session),  # noqa: B008
) -> Response:
    _enforce_origin(request)
    ctx = resolve_authenticated_session(
        db, raw_session_token=request.cookies.get(SESSION_COOKIE_NAME), touch_activity=False
    )
    verify_csrf(ctx, request.headers.get(CSRF_HEADER_NAME))
    idem_key = require_idempotency_key(request.headers.get(IDEMPOTENCY_HEADER_NAME))
    res = create_session(
        db, ctx, org_id_raw=org_id, branch_id_raw=branch_id, body=body, idempotency_key=idem_key
    )
    return JSONResponse(
        status_code=201,
        content=res.model_dump(mode="json"),
        headers={"Cache-Control": "no-store"},
    )


@router.post(
    "/organizations/{org_id}/branches/{branch_id}/leave",
    response_model=LeaveResponse,
    status_code=201,
)
def post_record_leave(
    org_id: str,
    branch_id: str,
    request: Request,
    body: CreateLeaveRequest,
    db: Session = Depends(get_db_session),  # noqa: B008
) -> Response:
    _enforce_origin(request)
    ctx = resolve_authenticated_session(
        db, raw_session_token=request.cookies.get(SESSION_COOKIE_NAME), touch_activity=False
    )
    verify_csrf(ctx, request.headers.get(CSRF_HEADER_NAME))
    idem_key = require_idempotency_key(request.headers.get(IDEMPOTENCY_HEADER_NAME))
    res = record_leave(
        db, ctx, org_id_raw=org_id, branch_id_raw=branch_id, body=body, idempotency_key=idem_key
    )
    return JSONResponse(
        status_code=201,
        content=res.model_dump(mode="json"),
        headers={"Cache-Control": "no-store"},
    )


@router.get(
    "/organizations/{org_id}/branches/{branch_id}/sessions/{session_id}/availability",
    response_model=AvailabilityResponse,
)
def get_availability(
    org_id: str,
    branch_id: str,
    session_id: str,
    request: Request,
    db: Session = Depends(get_db_session),  # noqa: B008
    replacementFor: UUID | None = None,
) -> Response:
    ctx = resolve_authenticated_session(
        db, raw_session_token=request.cookies.get(SESSION_COOKIE_NAME), touch_activity=False
    )
    res = get_session_availability(
        db,
        ctx,
        org_id_raw=org_id,
        branch_id_raw=branch_id,
        session_id_raw=session_id,
        replacement_for=replacementFor,
    )
    return JSONResponse(
        status_code=200,
        content=res.model_dump(mode="json", exclude_none=True),
        headers={"Cache-Control": "no-store"},
    )


@router.post(
    "/organizations/{org_id}/branches/{branch_id}/templates/{template_id}/generate",
    response_model=GeneratedSessions,
    status_code=201,
)
def post_generate_sessions(
    org_id: str,
    branch_id: str,
    template_id: str,
    request: Request,
    body: GenerateRequest,
    db: Session = Depends(get_db_session),  # noqa: B008
) -> Response:
    _enforce_origin(request)
    ctx = resolve_authenticated_session(
        db, raw_session_token=request.cookies.get(SESSION_COOKIE_NAME), touch_activity=False
    )
    verify_csrf(ctx, request.headers.get(CSRF_HEADER_NAME))
    idem_key = require_idempotency_key(request.headers.get(IDEMPOTENCY_HEADER_NAME))
    res = generate_sessions(
        db,
        ctx,
        template_id=template_id,
        org_id_raw=org_id,
        branch_id_raw=branch_id,
        body=body,
        idempotency_key=idem_key,
    )
    return JSONResponse(
        status_code=201,
        content=res.model_dump(mode="json"),
        headers={"Cache-Control": "no-store"},
    )
