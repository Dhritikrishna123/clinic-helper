"""HTTP routes for M1-02 practitioner verification and branch engagements."""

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
from app.modules.practitioners.schemas import (
    CreateEngagementRequest,
    CreatePractitionerRequest,
    EngagementResponse,
    PractitionerResponse,
    VerifyPractitionerRequest,
)
from app.modules.practitioners.service import (
    create_engagement,
    create_practitioner,
    list_branch_engagements,
    verify_practitioner,
)

router = APIRouter(prefix="/api/v1", tags=["practitioners"])


def _enforce_origin(request: Request) -> None:
    if not is_origin_allowed(request.headers.get("Origin"), get_settings().allowed_origins):
        raise AppError("ORIGIN_INVALID", "authorization", 403)


@router.post(
    "/organizations/{org_id}/branches/{branch_id}/practitioners",
    response_model=PractitionerResponse,
    status_code=201,
)
def post_create_practitioner(
    org_id: str,
    branch_id: str,
    request: Request,
    body: CreatePractitionerRequest,
    db: Session = Depends(get_db_session),  # noqa: B008
) -> Response:
    _enforce_origin(request)
    ctx = resolve_authenticated_session(
        db, raw_session_token=request.cookies.get(SESSION_COOKIE_NAME), touch_activity=False
    )
    verify_csrf(ctx, request.headers.get(CSRF_HEADER_NAME))
    idem_key = require_idempotency_key(request.headers.get(IDEMPOTENCY_HEADER_NAME))
    res = create_practitioner(
        db, ctx, org_id_raw=org_id, branch_id_raw=branch_id, body=body, idempotency_key=idem_key
    )
    return JSONResponse(
        status_code=201,
        content=res.model_dump(mode="json"),
        headers={"Cache-Control": "no-store"},
    )


@router.post(
    "/platform/practitioners/{practitioner_id}/verify",
    response_model=PractitionerResponse,
)
def post_verify_practitioner(
    practitioner_id: str,
    request: Request,
    body: VerifyPractitionerRequest,
    db: Session = Depends(get_db_session),  # noqa: B008
) -> Response:
    _enforce_origin(request)
    ctx = resolve_authenticated_session(
        db, raw_session_token=request.cookies.get(SESSION_COOKIE_NAME), touch_activity=False
    )
    verify_csrf(ctx, request.headers.get(CSRF_HEADER_NAME))
    idem_key = require_idempotency_key(request.headers.get(IDEMPOTENCY_HEADER_NAME))
    res = verify_practitioner(
        db, ctx, practitioner_id_raw=practitioner_id, body=body, idempotency_key=idem_key
    )
    return JSONResponse(
        status_code=200,
        content=res.model_dump(mode="json"),
        headers={"Cache-Control": "no-store"},
    )


@router.post(
    "/organizations/{org_id}/branches/{branch_id}/engagements",
    response_model=EngagementResponse,
    status_code=201,
)
def post_create_engagement(
    org_id: str,
    branch_id: str,
    request: Request,
    body: CreateEngagementRequest,
    db: Session = Depends(get_db_session),  # noqa: B008
) -> Response:
    _enforce_origin(request)
    ctx = resolve_authenticated_session(
        db, raw_session_token=request.cookies.get(SESSION_COOKIE_NAME), touch_activity=False
    )
    verify_csrf(ctx, request.headers.get(CSRF_HEADER_NAME))
    idem_key = require_idempotency_key(request.headers.get(IDEMPOTENCY_HEADER_NAME))
    res = create_engagement(
        db, ctx, org_id_raw=org_id, branch_id_raw=branch_id, body=body, idempotency_key=idem_key
    )
    return JSONResponse(
        status_code=201,
        content=res.model_dump(mode="json"),
        headers={"Cache-Control": "no-store"},
    )


@router.get(
    "/organizations/{org_id}/branches/{branch_id}/engagements",
    response_model=list[EngagementResponse],
)
def get_list_engagements(
    org_id: str,
    branch_id: str,
    request: Request,
    db: Session = Depends(get_db_session),  # noqa: B008
) -> Response:
    ctx = resolve_authenticated_session(
        db, raw_session_token=request.cookies.get(SESSION_COOKIE_NAME), touch_activity=False
    )
    res = list_branch_engagements(db, ctx, org_id_raw=org_id, branch_id_raw=branch_id)
    return JSONResponse(
        status_code=200,
        content=[item.model_dump(mode="json", exclude_none=True) for item in res],
        headers={"Cache-Control": "no-store"},
    )
