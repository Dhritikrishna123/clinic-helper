"""HTTP routes for M1-04 local patient registration and lookup."""

from uuid import UUID

from fastapi import APIRouter, Depends, Request, Response
from fastapi.responses import JSONResponse
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.core.settings import get_settings
from app.infrastructure.database import get_db_session
from app.infrastructure.db_guards import guard_write
from app.modules.identity.security import (
    CSRF_HEADER_NAME,
    SESSION_COOKIE_NAME,
    is_origin_allowed,
)
from app.modules.identity.service import (
    require_branch_role,
    resolve_authenticated_session,
    verify_csrf,
)
from app.modules.operations.audit import record_audit_event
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
        db,
        ctx,
        org_id_raw=org_id,
        branch_id_raw=branch_id,
        raw_query=body.query,
        cursor=body.cursor,
    )
    return JSONResponse(
        status_code=200,
        content=res.model_dump(mode="json"),
        headers={"Cache-Control": "no-store"},
    )


@router.post("/organizations/{org_id}/branches/{branch_id}/patients/visits")
def patient_visits(
    org_id: UUID,
    branch_id: UUID,
    request: Request,
    body: dict[str, UUID],
    db: Session = Depends(get_db_session),  # noqa: B008
) -> Response:
    _enforce_origin(request)
    ctx = resolve_authenticated_session(
        db, raw_session_token=request.cookies.get(SESSION_COOKIE_NAME)
    )
    verify_csrf(ctx, request.headers.get(CSRF_HEADER_NAME))
    if set(body) != {"patientId"}:
        raise AppError("VALIDATION_ERROR", "validation", 422)
    _, _, role = require_branch_role(
        db,
        ctx,
        org_id_raw=str(org_id),
        branch_id_raw=str(branch_id),
        allowed_roles=("OWNER", "RECEPTION"),
        action="patient.visits",
    )
    if (ctx.active_org_id, ctx.active_branch_id) != (org_id, branch_id):
        raise AppError("NOT_FOUND", "not_found", 404)
    guard_write(db, ctx, "patient.visits", org_id, branch_id, expected_role=role)
    db.execute(text("SELECT set_config('app.booking_branch',:b,true)"), {"b": str(branch_id)})
    rows = db.execute(
        text("""
        SELECT a.id, a.status, a.slot_start, a.token_number, s.service_date,
               pr.display_name, pay.id AS receipt, refund.id AS refund,
               pay.amount, pay.method, pay.posted_at
        FROM appointments a
        JOIN booking_claims c ON c.id=a.claim_id AND c.org_id=:o AND c.branch_id=:b
        JOIN patients p ON p.id=c.patient_id AND p.org_id=:o AND p.branch_id=:b
        JOIN dated_sessions s ON s.id=a.session_id AND s.org_id=:o AND s.branch_id=:b
        JOIN practitioners pr ON pr.id=s.practitioner_id
        LEFT JOIN payment_events pay ON pay.visit=a.id AND pay.action='COLLECT'
        LEFT JOIN payment_events refund ON refund.visit=a.id AND refund.action='REVERSE'
        WHERE a.org_id=:o AND a.branch_id=:b AND c.patient_id=:p
        ORDER BY s.service_date DESC, c.created_at DESC, a.id DESC LIMIT 20
    """),
        {"o": org_id, "b": branch_id, "p": body["patientId"]},
    ).all()
    record_audit_event(
        db,
        action="patient.visits",
        outcome="ALLOWED",
        actor_account_id=ctx.account_id,
        realm=ctx.realm,
        org_id=org_id,
        branch_id=branch_id,
        object_id=str(body["patientId"]),
    )
    db.commit()
    return JSONResponse(
        {
            "visits": [
                {
                    "id": str(r.id),
                    "day": r.service_date.isoformat(),
                    "doctor": r.display_name,
                    "slot": r.slot_start.isoformat() if r.slot_start else None,
                    "token": r.token_number,
                    "status": r.status,
                    "receipt": str(r.receipt) if r.receipt else None,
                    "refunded": bool(r.refund),
                    "amount": r.amount,
                    "method": r.method,
                    "collectedAt": r.posted_at.isoformat() if r.posted_at else None,
                    "refundReceipt": str(r.refund) if r.refund else None,
                }
                for r in rows
            ]
        },
        headers={"Cache-Control": "no-store"},
    )
