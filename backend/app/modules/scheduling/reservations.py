"""M2-02 guarded direct confirmation and versioned cancellation."""

from datetime import UTC, datetime
from time import monotonic
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request, Response
from pydantic import AwareDatetime, Field, PrivateAttr
from sqlalchemy import event, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.exc import TimeoutError as PoolTimeout
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.infrastructure.database import get_db_session
from app.infrastructure.db_guards import guard_write, run_with_retry
from app.modules.finance.policy import require_unpaid, terms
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

router = APIRouter(
    prefix="/api/v1/organizations/{org_id}/branches/{branch_id}/appointments", tags=["appointments"]
)
DB = Annotated[Session, Depends(get_db_session)]
Params = dict[str, Any]


class Reserve(StrictModel):
    patientId: UUID
    sessionId: UUID
    source: Literal["PHONE", "WALK_IN"]
    slotStart: AwareDatetime | None = None
    expectedFeePaise: int = Field(strict=True, ge=0, le=2147483647)


class Move(StrictModel):
    sessionId: UUID
    expectedVersion: int = Field(strict=True, ge=1)
    slotStart: AwareDatetime | None = None
    expectedFeePaise: int = Field(strict=True, ge=0, le=2147483647)


class Cancel(StrictModel):
    targetStatus: Literal["CANCELLED"]
    expectedVersion: int = Field(strict=True, ge=1)
    reason: Literal["PATIENT_REQUEST", "CLINIC_CLOSURE", "DUPLICATE", "OTHER", "LEFT_BEFORE_CALL"]


class Visit(StrictModel):
    _current_status: str = PrivateAttr()
    appointmentId: UUID
    sessionId: UUID
    status: Literal["CONFIRMED", "CANCELLED"]
    version: int
    feePaise: int
    tokenNumber: int | None = None
    slotStart: datetime | None = None


class MoveResult(Visit):
    previousAppointmentId: UUID


def conflict(code: str) -> AppError:
    return AppError(code, "conflict", 409)


def missing() -> AppError:
    return AppError("NOT_FOUND", "not_found", 404)


def busy() -> AppError:
    return AppError("RESOURCE_BUSY", "unavailable", 503)


def check_time(db: Session, p: Params) -> datetime:
    instant = db.scalar(
        text("""
      SELECT t.at FROM login_sessions l CROSS JOIN (SELECT clock_timestamp() AS at) t
      WHERE l.id=:login AND least(l.absolute_expires_at,l.idle_expires_at)>t.at
    """),
        p,
    )
    if not isinstance(instant, datetime):
        raise AppError("SESSION_EXPIRED", "authentication", 401)
    return instant


def lock_inventory(db: Session, p: Params, creating: bool) -> None:
    """Discover immutable parents, then lock ranks 3,4,5 and re-read after waits."""
    candidate = db.execute(
        text("""
        SELECT practitioner_id,engagement_id FROM dated_sessions
        WHERE id=:s AND org_id=:o AND branch_id=:b
    """),
        p,
    ).one_or_none()
    if not candidate:
        raise missing()
    p.update(prac=candidate.practitioner_id, eng=candidate.engagement_id)
    verified = db.scalar(
        text("""
        SELECT verification_status FROM practitioners WHERE id=:prac FOR SHARE
    """),
        p,
    )
    engagement = db.execute(
        text("""
        SELECT status,fee_paise FROM practitioner_engagements
        WHERE id=:eng AND org_id=:o AND practitioner_id=:prac FOR SHARE
    """),
        p,
    ).one_or_none()
    linked = db.scalar(
        text("""
        SELECT id FROM engagement_branch_assignments
        WHERE engagement_id=:eng AND org_id=:o AND branch_id=:b FOR SHARE
    """),
        p,
    )
    if (
        not engagement
        or not linked
        or not db.scalar(
            text("""
        SELECT id FROM patients WHERE org_id=:o AND branch_id=:b AND id=:patient FOR SHARE
    """),
            p,
        )
    ):
        raise missing()
    if not db.scalar(
        text("""
        SELECT id FROM dated_sessions WHERE id=:s AND org_id=:o AND branch_id=:b
          AND practitioner_id=:prac AND engagement_id=:eng FOR UPDATE
    """),
        p,
    ):
        raise missing()
    row = db.execute(
        text("""
        SELECT mode,ends_at,status,capacity FROM dated_sessions WHERE id=:s
    """),
        p,
    ).one()
    p.update(
        mode=row.mode,
        fee=engagement.fee_paise,
        capacity=row.capacity,
        ends=row.ends_at,
        session_status=row.status,
    )
    if creating:
        check_time(db, p)
        if row.status != "OPEN":
            raise conflict("SESSION_PAUSED" if row.status == "PAUSED" else "SESSION_CLOSED")
        if verified != "VERIFIED" or engagement.status != "ACTIVE":
            raise conflict("PRACTITIONER_UNAVAILABLE")


def reserve(db: Session, p: Params, body: Reserve) -> None:
    p.update(
        s=body.sessionId,
        patient=body.patientId,
        start=body.slotStart,
        visit=uuid4(),
        claim=uuid4(),
        source=body.source,
        serial=None,
    )
    lock_inventory(db, p, True)
    token = p["mode"] == "TOKEN"
    if token != (body.slotStart is None):
        raise AppError("INVALID_SLOT", "validation", 422)
    p.update(predecessor=None, exclude=None)
    place = find_place(db, p, token)
    if place:
        db.execute(
            text("SELECT id FROM session_places WHERE id=:place FOR UPDATE"), {"place": place}
        )
    validate_place(db, p, body, place, token)
    create_claim(db, p, token)


def find_place(db: Session, p: Params, token: bool) -> UUID | None:
    # No SKIP LOCKED. The session serializes inventory decisions, including missing claims.
    place: UUID | None = db.scalar(
        text("""
        SELECT sp.id FROM session_places sp
        WHERE sp.org_id=:o AND sp.branch_id=:b AND sp.session_id=:s
          AND sp.slot_start IS NOT DISTINCT FROM CAST(:start AS timestamptz)
          AND (NOT :token OR NOT EXISTS(
            SELECT 1 FROM booking_claims c WHERE c.place_id=sp.id AND c.state='CONFIRMED'))
        ORDER BY sp.ordinal LIMIT 1
    """),
        {**p, "token": token},
    )
    return place


def validate_place(
    db: Session, p: Params, body: Reserve | Move, place: UUID | None, token: bool
) -> None:
    now = check_time(db, p)
    if p["ends"] <= now:
        raise conflict("SESSION_ENDED")
    if not token and not place:
        raise AppError("INVALID_SLOT", "validation", 422)
    if body.slotStart is not None and body.slotStart < now:
        raise conflict("SLOT_PAST")
    if body.expectedFeePaise != p["fee"]:
        raise conflict("FEE_CHANGED")
    p["place"] = place
    used = db.execute(
        text("""
        SELECT count(*) AS total,bool_or(patient_id=:patient) AS duplicate,
          bool_or(place_id=:place) AS occupied FROM booking_claims
        WHERE session_id=:s AND state='CONFIRMED' AND id IS DISTINCT FROM CAST(:exclude AS uuid)
    """),
        p,
    ).one()
    if used.duplicate:
        raise conflict("DUPLICATE_VISIT")
    if used.occupied:
        raise conflict("SLOT_TAKEN")
    if used.total > p["capacity"]:
        raise AppError("INVENTORY_INCONSISTENT", "unavailable", 503)
    if used.total == p["capacity"] or not place:
        raise conflict("SESSION_FULL")


def create_claim(db: Session, p: Params, token: bool) -> None:
    p["terms"] = terms(db, p)
    db.execute(
        text("""
        INSERT INTO booking_claims(id,org_id,branch_id,patient_id,session_id,place_id,state)
        VALUES (:claim,:o,:b,:patient,:s,:place,'CONFIRMED')
    """),
        p,
    )
    if token:
        p["serial"] = db.scalar(
            text("""
            UPDATE dated_sessions SET last_serial=last_serial+1 WHERE id=:s RETURNING last_serial
        """),
            p,
        )
    db.execute(
        text("""
        INSERT INTO appointments(id,org_id,branch_id,session_id,claim_id,source,fee_paise,
                                 token_number,slot_start,status,version,previous_appointment_id,money_terms)
        VALUES (:visit,:o,:b,:s,:claim,:source,:fee,:serial,:start,'CONFIRMED',1,
                :predecessor,CAST(:terms AS jsonb))
    """),
        p,
    )
    p.update(version=1, state="CONFIRMED", previous=None, reason=None)


def cancel(db: Session, p: Params, body: Cancel) -> None:
    old = db.execute(
        text("""
        SELECT a.session_id,c.patient_id,c.id,c.place_id FROM appointments a
        JOIN booking_claims c ON a.claim_id=c.id
        WHERE a.id=:visit AND a.org_id=:o AND a.branch_id=:b
    """),
        p,
    ).one_or_none()
    if not old:
        raise missing()
    p.update(s=old.session_id, patient=old.patient_id, claim=old.id, place=old.place_id)
    lock_inventory(db, p, False)
    db.execute(text("SELECT id FROM session_places WHERE id=:place FOR UPDATE"), p)
    db.execute(text("SELECT id FROM booking_claims WHERE id=:claim FOR UPDATE"), p)
    row = db.execute(
        text("""
        SELECT status,version FROM appointments WHERE id=:visit AND claim_id=:claim FOR UPDATE
    """),
        p,
    ).one()
    check_time(db, p)
    if row.version != body.expectedVersion:
        raise conflict("VERSION_CONFLICT")
    if p["session_status"] == "CLOSED":
        raise conflict("SESSION_CLOSED")
    if row.status not in ("CONFIRMED", "CHECKED_IN") or (
        (row.status == "CHECKED_IN") != (body.reason == "LEFT_BEFORE_CALL")
    ):
        raise conflict("INVALID_TRANSITION")
    p.update(version=row.version + 1, state="CANCELLED", previous=row.status, reason=body.reason)
    release(db, p, body.expectedVersion)


def release(db: Session, p: Params, expected: int) -> None:
    require_unpaid(db, p)
    if not db.scalar(
        text("""
        UPDATE booking_claims SET state='CANCELLED'
        WHERE id=:claim AND place_id=:place AND state='CONFIRMED' RETURNING id
    """),
        p,
    ):
        raise conflict("VERSION_CONFLICT")
    if not db.scalar(
        text("""
        UPDATE appointments SET status=:state,version=:version
        WHERE id=:visit AND claim_id=:claim AND version=:expected AND status=:previous RETURNING id
    """),
        {**p, "expected": expected},
    ):
        raise conflict("VERSION_CONFLICT")


def lock_move_parents(db: Session, p: Params) -> None:
    """Lock the union, never source first. The patient and sessions are branch local."""
    p["sessions"] = list({p["s"], p["old_session"]})
    parents = db.execute(
        text("""
        SELECT id,practitioner_id,engagement_id FROM dated_sessions
        WHERE id=ANY(:sessions) AND org_id=:o AND branch_id=:b
    """),
        p,
    ).all()
    if len(parents) != len(p["sessions"]):
        raise missing()
    p["doctors"] = list({r.practitioner_id for r in parents})
    p["engagements"] = list({r.engagement_id for r in parents})
    doctors = dict(
        db.execute(
            text("""
        SELECT id,verification_status FROM practitioners WHERE id=ANY(:doctors)
        ORDER BY id FOR SHARE
    """),
            p,
        )
        .tuples()
        .all()
    )
    engagements = {
        r.id: r
        for r in db.execute(
            text("""
        SELECT id,practitioner_id,fee_paise,status FROM practitioner_engagements
        WHERE org_id=:o AND id=ANY(:engagements) ORDER BY id FOR SHARE
    """),
            p,
        )
    }
    assignments = set(
        db.scalars(
            text("""
        SELECT engagement_id FROM engagement_branch_assignments
        WHERE org_id=:o AND branch_id=:b AND engagement_id=ANY(:engagements)
        ORDER BY id FOR SHARE
    """),
            p,
        )
    )
    if not db.scalar(
        text("""
        SELECT id FROM patients WHERE id=:patient AND org_id=:o AND branch_id=:b FOR SHARE
    """),
        p,
    ):
        raise missing()
    rows = {
        r.id: r
        for r in db.execute(
            text("""
        SELECT id,practitioner_id,engagement_id,status,mode,capacity,ends_at FROM dated_sessions
        WHERE id=ANY(:sessions) AND org_id=:o AND branch_id=:b ORDER BY id FOR UPDATE
    """),
            p,
        )
    }
    for parent in parents:
        row = rows.get(parent.id)
        eng = engagements.get(parent.engagement_id)
        if (
            row is None
            or eng is None
            or row.engagement_id != parent.engagement_id
            or parent.engagement_id not in assignments
            or parent.practitioner_id not in doctors
            or eng.practitioner_id != parent.practitioner_id
            or row.practitioner_id != parent.practitioner_id
        ):
            raise missing()
    target = rows[p["s"]]
    quote = engagements[target.engagement_id]
    p.update(
        mode=target.mode,
        capacity=target.capacity,
        ends=target.ends_at,
        fee=quote.fee_paise,
        eng=target.engagement_id,
        session_status=target.status,
        old_status=rows[p["old_session"]].status,
        eligible=doctors[target.practitioner_id] == "VERIFIED" and quote.status == "ACTIVE",
    )


def move(db: Session, p: Params, body: Move) -> None:
    old = db.execute(
        text("""
        SELECT a.session_id,a.source,a.slot_start,c.patient_id,c.id,c.place_id
        FROM appointments a JOIN booking_claims c ON c.id=a.claim_id
        WHERE a.id=:visit AND a.org_id=:o AND a.branch_id=:b
    """),
        p,
    ).one_or_none()
    if not old:
        raise missing()
    p.update(
        old_session=old.session_id,
        s=body.sessionId,
        patient=old.patient_id,
        start=body.slotStart,
        source=old.source,
        serial=None,
        exclude=old.id,
        predecessor=p["visit"],
    )
    lock_move_parents(db, p)
    token = p["mode"] == "TOKEN"
    place = find_place(db, p, token)
    db.execute(
        text("SELECT id FROM session_places WHERE id=ANY(:places) ORDER BY id FOR UPDATE"),
        {"places": [old.place_id] + ([place] if place else [])},
    ).all()
    db.execute(text("SELECT id FROM booking_claims WHERE id=:claim FOR UPDATE"), {"claim": old.id})
    current = db.execute(
        text("""
        SELECT version,status FROM appointments WHERE id=:visit AND claim_id=:exclude FOR UPDATE
    """),
        p,
    ).one()
    check_time(db, p)
    if current.version != body.expectedVersion:
        raise conflict("VERSION_CONFLICT")
    if current.status not in ("CONFIRMED", "CHECKED_IN"):
        raise conflict("INVALID_TRANSITION")
    if p["old_status"] == "CLOSED":
        raise conflict("SESSION_CLOSED")
    if p["session_status"] != "OPEN":
        raise conflict("SESSION_PAUSED" if p["session_status"] == "PAUSED" else "SESSION_CLOSED")
    if not p["eligible"]:
        raise conflict("PRACTITIONER_UNAVAILABLE")
    if token != (body.slotStart is None):
        raise AppError("INVALID_SLOT", "validation", 422)
    if old.session_id == body.sessionId and (token or old.slot_start == body.slotStart):
        raise conflict("UNCHANGED_TARGET")
    validate_place(db, p, body, place, token)
    original = {
        **p,
        "s": old.session_id,
        "claim": old.id,
        "place": old.place_id,
        "previous": current.status,
        "version": current.version + 1,
        "state": "RESCHEDULED",
        "reason": None,
    }
    release(db, original, body.expectedVersion)
    p.update(visit=uuid4(), claim=uuid4())
    create_claim(db, p, token)
    history(db, original)


def history(db: Session, p: Params) -> None:
    db.execute(
        text("""
        UPDATE dated_sessions SET availability_revision=availability_revision+1 WHERE id=:s
    """),
        p,
    )
    db.execute(
        text("""
        INSERT INTO appointment_history(appointment_id,org_id,branch_id,actor_id,version,
            previous_status,status,reason,operation_id)
        VALUES (:visit,:o,:b,:actor,:version,:previous,:state,:reason,:receipt)
    """),
        p,
    )
    action = "appointment." + p["state"].lower()
    record_audit_event(
        db,
        action=action,
        outcome="ALLOWED",
        actor_account_id=p["actor"],
        realm="clinic",
        org_id=p["o"],
        branch_id=p["b"],
        object_type="appointment",
        object_id=str(p["visit"]),
        reason_code=p["reason"],
    )
    db.execute(
        text("""
        INSERT INTO operation_outbox(id,org_id,branch_id,aggregate_id,aggregate_version,event_type)
        VALUES (:event,:o,:b,:visit,:version,:action)
    """),
        {**p, "event": uuid4(), "action": action},
    )


def project(db: Session, p: Params, receipt: Params) -> Visit:
    # Use immutable terms and the original version, even after subsequent cancellation.
    row = db.execute(
        text("""
        SELECT id,session_id,fee_paise,token_number,slot_start,status FROM appointments
        WHERE id=:aid AND org_id=:o AND branch_id=:b
    """),
        {**p, "aid": receipt["appointmentId"]},
    ).one()
    visit = Visit(
        appointmentId=row.id,
        sessionId=row.session_id,
        status=receipt["status"],
        version=receipt["version"],
        feePaise=row.fee_paise,
        slotStart=row.slot_start,
        tokenNumber=row.token_number,
    )
    visit._current_status = row.status
    return visit


def command(
    db: Session,
    request: Request,
    org_id: UUID,
    branch_id: UUID,
    body: Reserve | Cancel | Move,
    visit_id: UUID | None = None,
) -> Visit:
    _enforce_origin(request)
    _enforce_payload_limit(request)
    key = require_idempotency_key(request.headers.get(IDEMPOTENCY_HEADER_NAME))
    operation = (
        "appointment.create"
        if isinstance(body, Reserve)
        else "appointment.move"
        if isinstance(body, Move)
        else "appointment.cancel"
    )
    normalized = body.model_dump(mode="json")
    if isinstance(body, Reserve | Move) and body.slotStart:
        normalized["slotStart"] = body.slotStart.astimezone(UTC).isoformat()
    fingerprint = compute_fingerprint(
        method="POST",
        operation=operation,
        resource_id=f"{org_id}/{branch_id}/{visit_id or ''}",
        body=normalized,
    )
    deadline = float(request.state.deadline)

    def attempt() -> Visit | AppError:
        ctx = resolve_authenticated_session(
            db, raw_session_token=request.cookies.get(SESSION_COOKIE_NAME)
        )
        verify_csrf(ctx, request.headers.get(CSRF_HEADER_NAME))
        require_branch_role(
            db,
            ctx,
            org_id_raw=str(org_id),
            branch_id_raw=str(branch_id),
            allowed_roles=("OWNER", "RECEPTION"),
            action=operation,
        )
        if (ctx.active_org_id, ctx.active_branch_id) != (org_id, branch_id):
            raise missing()
        guard_write(db, ctx, operation, org_id, branch_id)
        db.execute(text("SELECT set_config('app.booking_branch',:b,true)"), {"b": str(branch_id)})
        slot = acquire_idempotency_slot(
            db,
            actor_account_id=ctx.account_id,
            org_id=org_id,
            branch_id=branch_id,
            operation=operation,
            raw_key=key,
            request_fingerprint=fingerprint,
        )
        p: Params = dict(
            o=org_id,
            b=branch_id,
            login=ctx.session_id,
            actor=ctx.account_id,
            receipt=uuid4(),
            visit=visit_id,
        )
        check_time(db, p)
        if slot.replay_body is not None:
            if "code" in slot.replay_body:
                code = slot.replay_body["code"]
                return (
                    AppError(code, "validation", 422)
                    if slot.replay_status == 422
                    else conflict(code)
                )
            return project(db, p, slot.replay_body)
        rejection: AppError | None = None
        try:
            with db.begin_nested():
                if isinstance(body, Reserve):
                    reserve(db, p, body)
                elif isinstance(body, Move):
                    move(db, p, body)
                else:
                    cancel(db, p, body)
                history(db, p)
        except IntegrityError as exc:
            name = getattr(getattr(exc.orig, "diag", None), "constraint_name", None)
            if name not in ("current_patient", "current_place"):
                raise
            rejection = conflict("DUPLICATE_VISIT" if name == "current_patient" else "SLOT_TAKEN")
        except AppError as exc:
            if exc.status_code not in (409, 422):
                raise
            rejection = exc
        if rejection:
            receipt: Params = {"code": rejection.code}
            status = rejection.status_code
            record_audit_event(
                db,
                action=operation,
                outcome="DENIED",
                actor_account_id=ctx.account_id,
                realm=ctx.realm,
                org_id=org_id,
                branch_id=branch_id,
                reason_code=rejection.code,
            )
        else:
            receipt = {
                "appointmentId": str(p["visit"]),
                "status": p["state"],
                "version": p["version"],
            }
            status = 201 if isinstance(body, Reserve) else 200
        save_operation_receipt(
            db,
            actor_account_id=ctx.account_id,
            org_id=org_id,
            branch_id=branch_id,
            operation=operation,
            slot=slot,
            status_code=status,
            safe_response_body=receipt,
            receipt_id=p["receipt"],
        )
        return rejection or project(db, p, receipt)

    def bounded() -> Visit | AppError:
        limit = min(deadline, db.info["attempt_started"] + 2)
        conn = db.connection()

        def before_sql(connection: Any, cursor: Any, sql: str, *args: Any) -> None:
            # Do not obstruct cleanup of a statement that already failed.
            if sql.startswith("ROLLBACK"):
                return
            remaining = int((limit - monotonic()) * 1000)
            if remaining <= 0:
                raise busy()
            if remaining < 1500:
                cursor.execute(f"SET LOCAL statement_timeout={remaining}")

        event.listen(conn, "before_cursor_execute", before_sql)
        try:
            result = attempt()
            if monotonic() >= limit:
                raise busy()
            db.commit()
            return result
        finally:
            event.remove(conn, "before_cursor_execute", before_sql)

    if deadline - monotonic() < 0.55:
        raise busy()
    try:
        result = run_with_retry(
            db, bounded, budget_seconds=deadline - monotonic(), pool_reserve=1.25
        )
    except DBAPIError as exc:
        raise AppError("BOOKING_UNAVAILABLE", "unavailable", 503) from exc
    except PoolTimeout as exc:
        db.rollback()
        raise busy() from exc
    if isinstance(result, AppError):
        raise result
    return result


@router.post(
    "",
    status_code=201,
    response_model_exclude_none=True,
    responses={
        201: {
            "headers": {
                "X-Appointment-Status": {
                    "description": "Status when projecting the appointment.",
                    "schema": {
                        "type": "string",
                        "enum": [
                            "CONFIRMED",
                            "CANCELLED",
                            "CHECKED_IN",
                            "IN_CONSULTATION",
                            "COMPLETED",
                            "NO_SHOW",
                            "RESCHEDULED",
                        ],
                    },
                }
            }
        }
    },
)
def create_visit(
    org_id: UUID, branch_id: UUID, body: Reserve, request: Request, response: Response, db: DB
) -> Visit:
    response.headers["Cache-Control"] = "no-store"
    visit = command(db, request, org_id, branch_id, body)
    response.headers["X-Appointment-Status"] = visit._current_status
    return visit


@router.post("/{visit_id}/transitions", response_model_exclude_none=True)
def transition(
    org_id: UUID,
    branch_id: UUID,
    visit_id: UUID,
    body: Cancel,
    request: Request,
    response: Response,
    db: DB,
) -> Visit:
    response.headers["Cache-Control"] = "no-store"
    return command(db, request, org_id, branch_id, body, visit_id)


@router.post(
    "/{visit_id}/reschedule",
    response_model_exclude_none=True,
    responses={200: {"headers": {"X-Appointment-Status": {"schema": {"type": "string"}}}}},
)
def reschedule(
    org_id: UUID,
    branch_id: UUID,
    visit_id: UUID,
    body: Move,
    request: Request,
    response: Response,
    db: DB,
) -> MoveResult:
    response.headers["Cache-Control"] = "no-store"
    result = command(db, request, org_id, branch_id, body, visit_id)
    response.headers["X-Appointment-Status"] = result._current_status
    return MoveResult(previousAppointmentId=visit_id, **result.model_dump())
