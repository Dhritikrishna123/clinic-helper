"""HTTP routes for M1-04 local patient registration and lookup."""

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
from app.modules.patients.schemas import (
    CreatePatientRequest,
    PatientResponse,
    PatientSearchRequest,
    PatientSearchResponse,
)
from app.modules.patients.service import create_patient, search_patients

router = APIRouter(prefix="/api/v1", tags=["patients"])


def _enforce_origin(request: Request) -> None:
    if not is_origin_allowed(request.headers.get("Origin"), get_settings().allowed_origins):
        raise AppError("ORIGIN_INVALID", "authorization", 403)


@router.post(
    "/organizations/{org_id}/branches/{branch_id}/patients",
    response_model=PatientResponse,
    status_code=201,
)
def post_create_patient(
    org_id: str,
    branch_id: str,
    request: Request,
    body: CreatePatientRequest,
    db: Session = Depends(get_db_session),  # noqa: B008
) -> Response:
    _enforce_origin(request)
    ctx = resolve_authenticated_session(
        db, raw_session_token=request.cookies.get(SESSION_COOKIE_NAME), touch_activity=False
    )
    verify_csrf(ctx, request.headers.get(CSRF_HEADER_NAME))
    idem_key = require_idempotency_key(request.headers.get(IDEMPOTENCY_HEADER_NAME))
    res = create_patient(
        db, ctx, org_id_raw=org_id, branch_id_raw=branch_id, body=body, idempotency_key=idem_key
    )
    return JSONResponse(
        status_code=201,
        content=res.model_dump(mode="json"),
        headers={"Cache-Control": "no-store"},
    )


@router.post(
    "/organizations/{org_id}/branches/{branch_id}/patients/search",
    response_model=PatientSearchResponse,
)
def post_search_patients(
    org_id: str,
    branch_id: str,
    request: Request,
    body: PatientSearchRequest,
    db: Session = Depends(get_db_session),  # noqa: B008
) -> Response:
    _enforce_origin(request)
    ctx = resolve_authenticated_session(
        db, raw_session_token=request.cookies.get(SESSION_COOKIE_NAME), touch_activity=False
    )
    verify_csrf(ctx, request.headers.get(CSRF_HEADER_NAME))
    res = search_patients(
        db, ctx, org_id_raw=org_id, branch_id_raw=branch_id, raw_query=body.query
    )
    return JSONResponse(
        status_code=200,
        content=res.model_dump(mode="json"),
        headers={"Cache-Control": "no-store"},
    )
