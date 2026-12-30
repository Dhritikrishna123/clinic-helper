"""Authenticated, scoped manual desk finance."""

from datetime import date
from time import monotonic
from uuid import UUID, uuid4

from fastapi import APIRouter, Request, Response
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.errors import AppError
from app.infrastructure.db_guards import guard_write, run_with_retry
from app.modules.identity.routes import _enforce_origin, _enforce_payload_limit
from app.modules.identity.schemas import StrictModel
from app.modules.identity.security import CSRF_HEADER_NAME, SESSION_COOKIE_NAME
from app.modules.identity.service import (
    require_branch_role,
    resolve_authenticated_session,
    verify_csrf,
)
from app.modules.operations.audit import record_audit_event
from app.modules.operations.idempotency import (
    IDEMPOTENCY_HEADER_NAME,
    acquire_idempotency_slot,
    compute_fingerprint,
    require_idempotency_key,
    save_operation_receipt,
)
from app.modules.scheduling.reservations import DB, busy, missing

from .ledger import Command, Visits, post, visits
from .policy import Change, Params, Settings, change_settings, conflict, settings
from .report import Report, report

router = APIRouter(
    prefix="/api/v1/organizations/{org_id}/branches/{branch_id}/payments", tags=["payments"]
)


def authorize(
    db: DB, request: Request, response: Response, org: UUID, branch: UUID, operation: str
) -> Params:
    response.headers["Cache-Control"] = "no-store"
    ctx = resolve_authenticated_session(
        db, raw_session_token=request.cookies.get(SESSION_COOKIE_NAME), touch_activity=False
    )
    if request.method == "POST":
        verify_csrf(ctx, request.headers.get(CSRF_HEADER_NAME))
    _, _, role = require_branch_role(
        db,
        ctx,
        org_id_raw=str(org),
        branch_id_raw=str(branch),
        allowed_roles=("OWNER", "RECEPTION")
        if operation in ("payment.list", "payment.collect", "payment.request")
        else ("OWNER",),
        action=operation,
    )
    if (ctx.active_org_id, ctx.active_branch_id) != (org, branch):
        raise missing()
    guard_write(db, ctx, operation, org, branch, expected_role=role)
    db.execute(text("SELECT set_config('app.booking_branch',:b,true)"), {"b": str(branch)})
    return dict(o=org, b=branch, actor=ctx.account_id, owner=role == "OWNER")


@router.get("")
def listing(
    org_id: UUID,
    branch_id: UUID,
    request: Request,
    response: Response,
    db: DB,
    day: date | None = None,
    sessionId: UUID | None = None,
) -> Visits:
    p = authorize(db, request, response, org_id, branch_id, "payment.list")
    return visits(db, p, day, sessionId)


@router.get("/settings")
def policy(org_id: UUID, branch_id: UUID, request: Request, response: Response, db: DB) -> Settings:
    return settings(db, authorize(db, request, response, org_id, branch_id, "payment.policy"))


@router.get("/report")
def daily(
    org_id: UUID, branch_id: UUID, request: Request, response: Response, db: DB, day: date
) -> Report:
    return report(db, authorize(db, request, response, org_id, branch_id, "payment.report"), day)


class PaymentReceipt(StrictModel):
    id: UUID
    version: int
    action: str


def execute(
    org: UUID,
    branch: UUID,
    request: Request,
    response: Response,
    db: DB,
    body: Change | Command,
    visit: UUID | None = None,
) -> PaymentReceipt:
    _enforce_origin(request)
    _enforce_payload_limit(request)
    key = require_idempotency_key(request.headers.get(IDEMPOTENCY_HEADER_NAME))
    action = body.action if isinstance(body, Command) else "SETTINGS"
    operation = "payment." + action.lower()
    fingerprint = compute_fingerprint(
        method="POST",
        operation=operation,
        resource_id=f"{org}/{branch}/{visit}",
        body=body.model_dump(mode="json"),
    )
    deadline = float(request.state.deadline)

    def attempt() -> PaymentReceipt | AppError:
        p = authorize(db, request, response, org, branch, operation)
        p.update(event=uuid4(), visit=visit)
        slot = acquire_idempotency_slot(
            db,
            actor_account_id=p["actor"],
            org_id=org,
            branch_id=branch,
            operation=operation,
            raw_key=key,
            request_fingerprint=fingerprint,
        )
        if slot.replay_body is not None:
            saved = slot.replay_body
            db.commit()
            return (
                conflict(saved["code"]) if "code" in saved else PaymentReceipt.model_validate(saved)
            )
        result: PaymentReceipt | AppError
        try:
            with db.begin_nested():
                version = (
                    change_settings(db, p, body) if isinstance(body, Change) else post(db, p, body)
                )
                result = PaymentReceipt(id=p["event"], action=action, version=version)
                db.execute(
                    text("""INSERT INTO operation_outbox
                 (id,org_id,branch_id,aggregate_id,aggregate_version,event_type)
                 VALUES (:id,:o,:b,:aggregate,:v,:kind)"""),
                    {
                        **p,
                        "id": uuid4(),
                        "aggregate": visit or org,
                        "v": version,
                        "kind": "payment.event" if visit else "payment.settings",
                    },
                )
        except IntegrityError as exc:
            if (
                getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
                != "external_reference"
            ):
                raise
            result = conflict("REFERENCE_ALREADY_USED")
        except AppError as exc:
            if exc.status_code != 409:
                raise
            result = exc
        record_audit_event(
            db,
            action=operation,
            outcome="DENIED" if isinstance(result, AppError) else "ALLOWED",
            actor_account_id=p["actor"],
            realm="clinic",
            org_id=org,
            branch_id=branch,
            object_type="payment",
            object_id=str(p["event"]),
            reason_code=result.code if isinstance(result, AppError) else None,
        )
        save_operation_receipt(
            db,
            actor_account_id=p["actor"],
            org_id=org,
            branch_id=branch,
            operation=operation,
            slot=slot,
            receipt_id=p["event"],
            status_code=409 if isinstance(result, AppError) else 200,
            safe_response_body={"code": result.code}
            if isinstance(result, AppError)
            else result.model_dump(mode="json"),
        )
        if monotonic() >= deadline:
            raise busy()
        db.commit()
        return result

    result = run_with_retry(db, attempt, budget_seconds=deadline - monotonic(), pool_reserve=1.25)
    if isinstance(result, AppError):
        raise result
    return result


@router.post("/settings")
def revise(
    org_id: UUID, branch_id: UUID, request: Request, response: Response, db: DB, body: Change
) -> PaymentReceipt:
    return execute(org_id, branch_id, request, response, db, body)


@router.post("/{appointment_id}")
def submit(
    org_id: UUID,
    branch_id: UUID,
    appointment_id: UUID,
    request: Request,
    response: Response,
    db: DB,
    body: Command,
) -> PaymentReceipt:
    return execute(org_id, branch_id, request, response, db, body, appointment_id)
