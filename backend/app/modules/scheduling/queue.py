"""Branch-local staff queue. Inventory stays occupied through absence and completion."""

from dataclasses import dataclass
from datetime import datetime
from time import monotonic
from typing import Literal, Self
from uuid import UUID, uuid4

from fastapi import APIRouter, Request, Response
from pydantic import Field, model_validator
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError

from app.core.errors import AppError
from app.infrastructure.db_guards import guard_write, run_with_retry
from app.modules.finance.policy import require_unpaid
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
from app.modules.scheduling.reservations import (
    DB,
    Params,
    busy,
    check_time,
    conflict,
    history,
    missing,
)

router = APIRouter(
    prefix="/api/v1/organizations/{org_id}/branches/{branch_id}/sessions", tags=["queue"]
)
Action = Literal["CHECK_IN", "CALL_NEXT", "COMPLETE", "NO_SHOW", "DELAY"]


class QueueCommand(StrictModel):
    action: Action
    expectedVersion: int = Field(strict=True, ge=1)
    appointmentId: UUID | None = None
    delayMinutes: int | None = Field(default=None, strict=True, ge=0, le=1440)

    @model_validator(mode="after")
    def shape(self) -> Self:
        if (self.action == "DELAY") != (self.delayMinutes is not None) or (
            self.action == "DELAY"
        ) == (self.appointmentId is not None):
            raise ValueError("Provide only the action's required target")
        return self


class QueueResult(StrictModel):
    action: Action
    version: int
    status: str


class QueueItem(StrictModel):
    appointmentId: UUID
    displayName: str
    localRef: str
    tokenNumber: int | None = None
    slotStart: datetime | None = None
    version: int
    status: str
    canNoShow: bool
    paymentHint: str | None = None


class QueueView(StrictModel):
    sessionId: UUID
    version: int
    delayMinutes: int
    status: str
    items: list[QueueItem]


def authorize(db: DB, request: Request, p: Params, operation: str, desk_only: bool = False) -> None:
    ctx = resolve_authenticated_session(
        db, raw_session_token=request.cookies.get(SESSION_COOKIE_NAME), touch_activity=False
    )
    if request.method != "GET":
        verify_csrf(ctx, request.headers.get(CSRF_HEADER_NAME))
    _, _, role = require_branch_role(
        db,
        ctx,
        org_id_raw=str(p["o"]),
        branch_id_raw=str(p["b"]),
        allowed_roles=("OWNER",)
        if operation == "session.status"
        else ("OWNER", "RECEPTION")
        if desk_only
        else ("OWNER", "RECEPTION", "DOCTOR"),
        action=operation,
    )
    if (ctx.active_org_id, ctx.active_branch_id) != (p["o"], p["b"]):
        raise missing()
    guard_write(db, ctx, operation, p["o"], p["b"], expected_role=role)
    p.update(actor=ctx.account_id, login=ctx.session_id, doctor=role == "DOCTOR")
    db.execute(text("SELECT set_config('app.booking_branch',:value,true)"), {"value": str(p["b"])})


@dataclass(frozen=True)
class SessionState:
    version: int
    status: str
    delay_minutes: int
    ends_at: datetime


def lock_session(db: DB, p: Params, *, write: bool, historical: bool = False) -> SessionState:
    candidate = db.execute(
        text("""
        SELECT practitioner_id,engagement_id FROM dated_sessions
        WHERE id=:s AND org_id=:o AND branch_id=:b
    """),
        p,
    ).one_or_none()
    if not candidate:
        raise missing()
    p.update(
        historical=historical and not p["doctor"],
        prac=candidate.practitioner_id,
        eng=candidate.engagement_id,
    )
    lock = " FOR UPDATE" if write else " FOR SHARE"
    if not db.scalar(
        text(
            """
        SELECT id FROM practitioners WHERE id=:prac
        AND (:historical OR verification_status='VERIFIED')
        AND (NOT :doctor OR linked_account_id=:actor)
    """
            + lock
        ),
        p,
    ):
        raise missing()
    if not db.scalar(
        text("""
        SELECT id FROM practitioner_engagements WHERE id=:eng AND org_id=:o
        AND practitioner_id=:prac AND (:historical OR status='ACTIVE') FOR SHARE
    """),
        p,
    ):
        raise missing()
    if not db.scalar(
        text("""
        SELECT id FROM engagement_branch_assignments WHERE engagement_id=:eng
        AND org_id=:o AND branch_id=:b FOR SHARE
    """),
        p,
    ):
        raise missing()
    row = db.execute(
        text(
            """
        SELECT version,status,delay_minutes,ends_at FROM dated_sessions
        WHERE id=:s AND org_id=:o AND branch_id=:b AND practitioner_id=:prac
        AND engagement_id=:eng
    """
            + lock
        ),
        p,
    ).one_or_none()
    if not row:
        raise missing()
    check_time(db, p)
    return SessionState(row.version, row.status, row.delay_minutes, row.ends_at)


@router.get("/{session_id}/queue", response_model_exclude_none=True)
def queue_view(
    org_id: UUID, branch_id: UUID, session_id: UUID, request: Request, response: Response, db: DB
) -> QueueView:
    response.headers["Cache-Control"] = "no-store"

    def read() -> QueueView:
        p: Params = dict(o=org_id, b=branch_id, s=session_id)
        authorize(db, request, p, "queue.read")
        session = lock_session(db, p, write=False, historical=True)
        p["end"] = session.ends_at
        rows = db.execute(
            text("""
          SELECT a.id,a.version,a.status,a.token_number,a.slot_start,t.display_name,t.local_ref,
            CASE WHEN :doctor OR a.fee_paise=0 OR a.money_terms->>'enabled'='false' THEN NULL
              WHEN EXISTS(SELECT FROM payment_events WHERE visit=a.id AND action='REVERSE')
                THEN 'Refunded'
              WHEN EXISTS(SELECT FROM payment_events WHERE visit=a.id AND action='COLLECT')
                THEN 'Paid'
              WHEN a.money_terms->>'timing'='AFTER_CONSULTATION' AND a.status!='COMPLETED'
                THEN 'Pay after consultation'
              WHEN a.status='NO_SHOW' THEN NULL
              ELSE 'Payment due' END AS payment_hint,
            (a.status='CONFIRMED' AND clock_timestamp()>coalesce(a.slot_start,:end)) AS absent
          FROM appointments a JOIN booking_claims c ON c.id=a.claim_id
          JOIN patients t ON t.id=c.patient_id AND t.org_id=:o AND t.branch_id=:b
          WHERE a.session_id=:s AND a.org_id=:o AND a.branch_id=:b AND c.state='CONFIRMED'
          ORDER BY a.token_number,a.slot_start,a.id
        """),
            p,
        )
        items = [
            QueueItem(
                appointmentId=r.id,
                version=r.version,
                status=r.status,
                tokenNumber=r.token_number,
                slotStart=r.slot_start,
                displayName=r.display_name,
                localRef=r.local_ref,
                paymentHint=r.payment_hint,
                canNoShow=r.absent and session.status in ("OPEN", "PAUSED") and not p["doctor"],
            )
            for r in rows
        ]
        db.commit()
        return QueueView(
            sessionId=session_id,
            status=session.status,
            version=session.version,
            delayMinutes=session.delay_minutes,
            items=items,
        )

    return run_with_retry(db, read)


def apply_action(db: DB, p: Params, body: QueueCommand, session: SessionState) -> QueueResult:
    if session.status == "CLOSED" or (
        session.status == "PAUSED" and body.action not in ("COMPLETE", "NO_SHOW")
    ):
        raise conflict("SESSION_PAUSED" if session.status == "PAUSED" else "SESSION_CLOSED")
    if body.action == "DELAY":
        if body.expectedVersion != session.version:
            raise conflict("VERSION_CONFLICT")
        version = db.scalar(
            text("""
          UPDATE dated_sessions SET version=version+1,delay_minutes=:delay
          WHERE id=:s AND org_id=:o AND branch_id=:b
          RETURNING version
        """),
            {**p, "delay": body.delayMinutes},
        )
        record_audit_event(
            db,
            action="session.delay",
            outcome="ALLOWED",
            actor_account_id=p["actor"],
            realm="clinic",
            org_id=p["o"],
            branch_id=p["b"],
            object_type="session",
            object_id=str(p["s"]),
        )
        db.execute(
            text("""
            INSERT INTO operation_outbox
              (id,org_id,branch_id,aggregate_id,aggregate_version,event_type)
            VALUES (:event,:o,:b,:s,:version,'session.delay')
        """),
            {**p, "event": uuid4(), "version": version},
        )
        return QueueResult(action=body.action, version=version, status=session.status)

    row = db.execute(
        text("""
        SELECT status,version,slot_start FROM appointments
        WHERE id=:visit AND session_id=:s AND org_id=:o AND branch_id=:b FOR UPDATE
    """),
        p,
    ).one_or_none()
    if not row:
        raise missing()
    now = check_time(db, p)
    if row.version != body.expectedVersion:
        raise conflict("VERSION_CONFLICT")
    previous, target = {
        "CHECK_IN": ("CONFIRMED", "CHECKED_IN"),
        "NO_SHOW": ("CONFIRMED", "NO_SHOW"),
        "CALL_NEXT": ("CHECKED_IN", "IN_CONSULTATION"),
        "COMPLETE": ("IN_CONSULTATION", "COMPLETED"),
    }[body.action]
    if row.status != previous:
        raise conflict("INVALID_TRANSITION")
    if body.action == "NO_SHOW":
        require_unpaid(db, p)
    if body.action == "NO_SHOW" and now <= (row.slot_start or session.ends_at):
        raise conflict("TOO_EARLY")
    if body.action == "CALL_NEXT":
        head = db.scalar(
            text("""
            SELECT id FROM appointments WHERE session_id=:s AND status='CHECKED_IN'
            AND org_id=:o AND branch_id=:b
            ORDER BY token_number,slot_start,id LIMIT 1
        """),
            p,
        )
        if head != body.appointmentId:
            raise conflict("QUEUE_CHANGED")
    p.update(
        previous=previous,
        state=target,
        reason=None,
        version=row.version + 1,
        active=p["prac"] if body.action == "CALL_NEXT" else None,
    )
    if not db.scalar(
        text("""
        UPDATE appointments SET status=:state,version=:version,active_practitioner=:active
        WHERE id=:visit AND session_id=:s AND org_id=:o AND branch_id=:b
        AND status=:previous AND version=:expected RETURNING id
    """),
        {**p, "expected": body.expectedVersion},
    ):
        raise conflict("VERSION_CONFLICT")
    history(db, p)
    return QueueResult(action=body.action, status=target, version=p["version"])


class ChangeSession(StrictModel):
    expectedVersion: int = Field(strict=True, ge=1)
    status: Literal["OPEN", "PAUSED", "CLOSED"]


class SessionResult(StrictModel):
    sessionId: UUID
    status: str
    version: int


def apply_session(db: DB, p: Params, body: ChangeSession, session: SessionState) -> SessionResult:
    if body.expectedVersion != session.version:
        raise conflict("VERSION_CONFLICT")
    if session.status == "CLOSED":
        raise conflict("SESSION_CLOSED")
    if session.status == body.status:
        raise conflict("INVALID_TRANSITION")
    if body.status == "CLOSED" and db.scalar(
        text("""
        SELECT 1 FROM appointments WHERE session_id=:s AND org_id=:o AND branch_id=:b
        AND status IN ('CONFIRMED','CHECKED_IN','IN_CONSULTATION') LIMIT 1
    """),
        p,
    ):
        raise conflict("UNRESOLVED_VISITS")
    if body.status == "OPEN" and db.scalar(
        text("""
        SELECT 1 FROM dated_sessions s JOIN practitioner_leaves l
        ON l.org_id=s.org_id AND l.practitioner_id=s.practitioner_id
        AND (l.branch_id IS NULL OR l.branch_id=s.branch_id)
        AND l.starts_at<s.ends_at AND l.ends_at>s.starts_at
        WHERE s.id=:s AND s.org_id=:o AND s.branch_id=:b
    """),
        p,
    ):
        raise conflict("PRACTITIONER_UNAVAILABLE")
    version = db.scalar(
        text("""
        UPDATE dated_sessions SET status=:target,version=version+1,
        availability_revision=availability_revision+1
        WHERE id=:s AND org_id=:o AND branch_id=:b AND version=:expected RETURNING version
    """),
        {**p, "target": body.status, "expected": body.expectedVersion},
    )
    if not version:
        raise conflict("VERSION_CONFLICT")
    action = "session." + body.status.lower()
    record_audit_event(
        db,
        action=action,
        outcome="ALLOWED",
        actor_account_id=p["actor"],
        realm="clinic",
        org_id=p["o"],
        branch_id=p["b"],
        object_type="session",
        object_id=str(p["s"]),
    )
    db.execute(
        text("""
        INSERT INTO operation_outbox(id,org_id,branch_id,aggregate_id,aggregate_version,event_type)
        VALUES (:event,:o,:b,:s,:version,:action)
    """),
        {**p, "event": uuid4(), "version": version, "action": action},
    )
    return SessionResult(sessionId=p["s"], version=version, status=body.status)


@router.patch("/{session_id}")
def change_session(
    org_id: UUID,
    branch_id: UUID,
    session_id: UUID,
    body: ChangeSession,
    request: Request,
    response: Response,
    db: DB,
) -> SessionResult:
    return SessionResult.model_validate(
        dispatch(org_id, branch_id, session_id, body, request, response, db)
    )


@router.post("/{session_id}/queue")
def queue_action(
    org_id: UUID,
    branch_id: UUID,
    session_id: UUID,
    body: QueueCommand,
    request: Request,
    response: Response,
    db: DB,
) -> QueueResult:
    return QueueResult.model_validate(
        dispatch(org_id, branch_id, session_id, body, request, response, db)
    )


def dispatch(
    org_id: UUID,
    branch_id: UUID,
    session_id: UUID,
    body: ChangeSession | QueueCommand,
    request: Request,
    response: Response,
    db: DB,
) -> QueueResult | SessionResult:
    response.headers["Cache-Control"] = "no-store"
    _enforce_origin(request)
    _enforce_payload_limit(request)
    key = require_idempotency_key(request.headers.get(IDEMPOTENCY_HEADER_NAME))
    operation = "session.status" if isinstance(body, ChangeSession) else "queue.action"
    fingerprint = compute_fingerprint(
        method=request.method,
        operation=operation,
        resource_id=f"{org_id}/{branch_id}/{session_id}",
        body=body.model_dump(mode="json"),
    )
    deadline = float(request.state.deadline)

    def attempt() -> QueueResult | SessionResult | AppError:
        p: Params = dict(
            o=org_id,
            b=branch_id,
            s=session_id,
            visit=body.appointmentId if isinstance(body, QueueCommand) else None,
            receipt=uuid4(),
        )
        authorize(
            db,
            request,
            p,
            operation,
            isinstance(body, QueueCommand) and body.action in ("CHECK_IN", "NO_SHOW"),
        )
        slot = acquire_idempotency_slot(
            db,
            actor_account_id=p["actor"],
            org_id=org_id,
            branch_id=branch_id,
            operation=operation,
            raw_key=key,
            request_fingerprint=fingerprint,
        )
        historical = slot.replay_body is not None or (
            isinstance(body, ChangeSession) and body.status != "OPEN"
        )
        session = lock_session(db, p, write=True, historical=historical)
        if slot.replay_body is not None:
            saved = slot.replay_body
            db.commit()
            return (
                conflict(saved["code"])
                if "code" in saved
                else (
                    SessionResult.model_validate(saved)
                    if isinstance(body, ChangeSession)
                    else QueueResult.model_validate(saved)
                )
            )
        try:
            with db.begin_nested():
                result: QueueResult | SessionResult | AppError = (
                    apply_session(db, p, body, session)
                    if isinstance(body, ChangeSession)
                    else apply_action(db, p, body, session)
                )
        except IntegrityError as exc:
            if (
                getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
                != "one_consultation"
            ):
                raise
            result = conflict("CONSULTATION_ACTIVE")
        except AppError as exc:
            if exc.status_code != 409:
                raise
            result = exc
        if isinstance(result, AppError):
            record_audit_event(
                db,
                action=operation,
                outcome="DENIED",
                actor_account_id=p["actor"],
                realm="clinic",
                org_id=org_id,
                branch_id=branch_id,
                reason_code=result.code,
            )
        save_operation_receipt(
            db,
            actor_account_id=p["actor"],
            org_id=org_id,
            branch_id=branch_id,
            operation=operation,
            slot=slot,
            receipt_id=p["receipt"],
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
