"""M1-03 scheduling service: templates, sessions, breaks, slot generation, leave, and guards."""

import json
from datetime import datetime, timedelta
from typing import cast
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.infrastructure.db_guards import run_with_retry
from app.modules.identity.service import AuthenticatedContext, require_branch_role
from app.modules.operations.audit import record_audit_event
from app.modules.operations.idempotency import (
    acquire_idempotency_slot,
    compute_fingerprint,
    save_operation_receipt,
)
from app.modules.scheduling.schemas import (
    AvailabilityResponse,
    BookingMode,
    BreakInterval,
    CreateLeaveRequest,
    CreateSessionRequest,
    CreateTemplateRequest,
    LeaveResponse,
    SessionResponse,
    SessionStatus,
    TemplateResponse,
)


def _validate_and_generate_slots(
    *,
    starts_at: datetime,
    ends_at: datetime,
    breaks: list[BreakInterval],
    mode: BookingMode,
    capacity: int,
    slot_minutes: int | None,
    tz_name: str,
) -> tuple[str, list[tuple[datetime | None, datetime | None]]]:
    """Validate intervals/breaks/local date and generate finite places (I01, A04)."""
    if starts_at.tzinfo is None or ends_at.tzinfo is None:
        raise AppError("VALIDATION_ERROR", "validation", 422)
    if ends_at <= starts_at:
        raise AppError("VALIDATION_ERROR", "validation", 422)

    tz = ZoneInfo(tz_name)
    local_start = starts_at.astimezone(tz)
    local_end = ends_at.astimezone(tz)
    if local_start.date() != local_end.date():
        # I01: Pilot sessions must start and end on the same branch-local date.
        raise AppError("VALIDATION_ERROR", "validation", 422)

    sorted_breaks = sorted(breaks, key=lambda b: b.startsAt)
    prev_end = starts_at
    for br in sorted_breaks:
        if br.startsAt.tzinfo is None or br.endsAt.tzinfo is None:
            raise AppError("VALIDATION_ERROR", "validation", 422)
        if br.endsAt <= br.startsAt:
            raise AppError("VALIDATION_ERROR", "validation", 422)
        if br.startsAt < prev_end or br.endsAt > ends_at:
            # Overlapping, unordered, or out-of-bounds break (I01, T14).
            raise AppError("VALIDATION_ERROR", "validation", 422)
        prev_end = br.endsAt

    if mode == "TOKEN":
        if slot_minutes is not None:
            raise AppError("VALIDATION_ERROR", "validation", 422)
        return local_start.date().isoformat(), [(None, None) for _ in range(capacity)]

    if slot_minutes is None or slot_minutes < 5:
        raise AppError("VALIDATION_ERROR", "validation", 422)

    # Build uninterrupted work intervals and generate full slots, dropping trailing partials (A04).
    segments: list[tuple[datetime, datetime]] = []
    cursor = starts_at
    for br in sorted_breaks:
        if br.startsAt > cursor:
            segments.append((cursor, br.startsAt))
        cursor = br.endsAt
    if cursor < ends_at:
        segments.append((cursor, ends_at))

    step = timedelta(minutes=slot_minutes)
    places: list[tuple[datetime | None, datetime | None]] = []
    for seg_start, seg_end in segments:
        t = seg_start
        while t + step <= seg_end and len(places) < capacity:
            places.append((t, t + step))
            t += step

    if not places:
        raise AppError("VALIDATION_ERROR", "validation", 422)
    return local_start.date().isoformat(), places


def create_template(
    db: Session,
    ctx: AuthenticatedContext,
    *,
    org_id_raw: str,
    branch_id_raw: str,
    body: CreateTemplateRequest,
    idempotency_key: str,
) -> TemplateResponse:
    org_id, branch_id, _ = require_branch_role(
        db,
        ctx,
        org_id_raw=org_id_raw,
        branch_id_raw=branch_id_raw,
        allowed_roles=("OWNER",),
        action="template.create",
    )
    if body.mode == "TOKEN" and body.slotMinutes is not None:
        raise AppError("VALIDATION_ERROR", "validation", 422)
    if body.mode == "SLOT" and body.slotMinutes is None:
        raise AppError("VALIDATION_ERROR", "validation", 422)
    if body.endTimeLocal <= body.startTimeLocal:
        raise AppError("VALIDATION_ERROR", "validation", 422)
    try:
        eng_id = UUID(body.engagementId)
    except ValueError as exc:
        raise AppError("NOT_FOUND", "not_found", 404) from exc

    fp = compute_fingerprint(
        method="POST",
        operation="template.create",
        resource_id=f"{org_id}:{branch_id}",
        body=body.model_dump(mode="json"),
    )

    def _tx() -> TemplateResponse:
        slot = acquire_idempotency_slot(
            db,
            actor_account_id=ctx.account_id,
            org_id=org_id,
            branch_id=branch_id,
            operation="template.create",
            raw_key=idempotency_key,
            request_fingerprint=fp,
        )
        if slot.replay_status is not None and slot.replay_body is not None:
            return TemplateResponse(**slot.replay_body)

        db.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)})
        eng = db.execute(
            text(
                """
                SELECT e.id FROM practitioner_engagements e
                JOIN engagement_branch_assignments eba
                  ON eba.engagement_id = e.id AND eba.org_id = e.org_id
                WHERE e.id = :e AND e.org_id = :o AND eba.branch_id = :b AND e.status = 'ACTIVE'
                FOR SHARE
                """
            ),
            {"e": eng_id, "o": org_id, "b": branch_id},
        ).fetchone()
        if eng is None:
            raise AppError("NOT_FOUND", "not_found", 404)

        tmpl_id = uuid4()
        db.execute(
            text(
                """
                INSERT INTO schedule_templates (
                    id, org_id, branch_id, engagement_id, weekday,
                    start_time_local, end_time_local, mode, capacity, slot_minutes, revision
                ) VALUES (
                    :id, :o, :b, :e, :wd, :st, :et, :mode, :cap, :sm, 1
                )
                """
            ),
            {
                "id": tmpl_id,
                "o": org_id,
                "b": branch_id,
                "e": eng_id,
                "wd": body.weekday,
                "st": body.startTimeLocal,
                "et": body.endTimeLocal,
                "mode": body.mode,
                "cap": body.capacity,
                "sm": body.slotMinutes,
            },
        )
        record_audit_event(
            db,
            action="template.created",
            outcome="ALLOWED",
            actor_account_id=ctx.account_id,
            realm=ctx.realm,
            org_id=org_id,
            branch_id=branch_id,
            object_type="schedule_template",
            object_id=str(tmpl_id),
        )
        resp = TemplateResponse(
            templateId=str(tmpl_id),
            engagementId=str(eng_id),
            weekday=body.weekday,
            startTimeLocal=body.startTimeLocal,
            endTimeLocal=body.endTimeLocal,
            mode=body.mode,
            capacity=body.capacity,
            slotMinutes=body.slotMinutes,
            revision=1,
        )
        save_operation_receipt(
            db,
            actor_account_id=ctx.account_id,
            org_id=org_id,
            branch_id=branch_id,
            operation="template.create",
            slot=slot,
            status_code=201,
            safe_response_body=resp.model_dump(mode="json"),
        )
        db.commit()
        return resp

    return run_with_retry(db, _tx)


def create_session(
    db: Session,
    ctx: AuthenticatedContext,
    *,
    org_id_raw: str,
    branch_id_raw: str,
    body: CreateSessionRequest,
    idempotency_key: str,
) -> SessionResponse:
    """Create dated session under exclusive practitioner guard (C02 Rank 3, A03, A04)."""
    org_id, branch_id, _ = require_branch_role(
        db,
        ctx,
        org_id_raw=org_id_raw,
        branch_id_raw=branch_id_raw,
        allowed_roles=("OWNER",),
        action="session.create",
    )
    try:
        eng_id = UUID(body.engagementId)
    except ValueError as exc:
        raise AppError("NOT_FOUND", "not_found", 404) from exc

    fp = compute_fingerprint(
        method="POST",
        operation="session.create",
        resource_id=f"{org_id}:{branch_id}",
        body=body.model_dump(mode="json"),
    )

    def _tx() -> SessionResponse:
        slot = acquire_idempotency_slot(
            db,
            actor_account_id=ctx.account_id,
            org_id=org_id,
            branch_id=branch_id,
            operation="session.create",
            raw_key=idempotency_key,
            request_fingerprint=fp,
        )
        if slot.replay_status is not None and slot.replay_body is not None:
            return SessionResponse(**slot.replay_body)

        db.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)})
        # Discover engagement & org timezone before Rank 3 lock (C02).
        meta = db.execute(
            text(
                """
                SELECT e.practitioner_id, o.timezone
                FROM practitioner_engagements e
                JOIN engagement_branch_assignments eba
                  ON eba.engagement_id = e.id AND eba.org_id = e.org_id
                JOIN organizations o ON o.id = e.org_id
                WHERE e.id = :e AND e.org_id = :o AND eba.branch_id = :b AND e.status = 'ACTIVE'
                """
            ),
            {"e": eng_id, "o": org_id, "b": branch_id},
        ).fetchone()
        if meta is None:
            raise AppError("NOT_FOUND", "not_found", 404)

        prac_id: UUID = meta.practitioner_id
        tz_name = str(meta.timezone)
        service_date_str, places = _validate_and_generate_slots(
            starts_at=body.startsAt,
            ends_at=body.endsAt,
            breaks=body.breaks,
            mode=body.mode,
            capacity=body.capacity,
            slot_minutes=body.slotMinutes,
            tz_name=tz_name,
        )

        # C02 Rank 3: Exclusive global practitioner guard serializes cross-tenant sessions.
        prac = db.execute(
            text("SELECT verification_status FROM practitioners WHERE id = :p FOR UPDATE"),
            {"p": prac_id},
        ).fetchone()
        if prac is None or prac.verification_status != "VERIFIED":
            raise AppError("PRACTITIONER_NOT_VERIFIED", "conflict", 409)

        session_id = uuid4()
        breaks_payload = json.dumps([b.model_dump(mode="json") for b in body.breaks])
        effective_capacity = len(places)
        try:
            with db.begin_nested():
                db.execute(
                    text(
                        """
                        INSERT INTO dated_sessions (
                            id, org_id, branch_id, engagement_id, practitioner_id,
                            service_date, timezone, starts_at, ends_at, breaks_json,
                            mode, capacity, slot_minutes, status, delay_minutes,
                            version, availability_revision
                        ) VALUES (
                            :id, :o, :b, :e, :p,
                            CAST(:sd AS date), :tz, :st, :et, CAST(:br AS jsonb),
                            :mode, :cap, :sm, 'OPEN', 0, 1, 1
                        )
                        """
                    ),
                    {
                        "id": session_id,
                        "o": org_id,
                        "b": branch_id,
                        "e": eng_id,
                        "p": prac_id,
                        "sd": service_date_str,
                        "tz": tz_name,
                        "st": body.startsAt,
                        "et": body.endsAt,
                        "br": breaks_payload,
                        "mode": body.mode,
                        "cap": effective_capacity,
                        "sm": body.slotMinutes,
                    },
                )
        except IntegrityError as exc:
            # Generic conflict with ZERO cross-tenant disclosure (A03, I01).
            raise AppError("PRACTITIONER_UNAVAILABLE", "conflict", 409) from exc

        for ordinal, (s_start, s_end) in enumerate(places, start=1):
            db.execute(
                text(
                    """
                    INSERT INTO session_places (
                        id, org_id, branch_id, session_id, ordinal, slot_start, slot_end
                    ) VALUES (:id, :o, :b, :s, :ord, :ss, :se)
                    """
                ),
                {
                    "id": uuid4(),
                    "o": org_id,
                    "b": branch_id,
                    "s": session_id,
                    "ord": ordinal,
                    "ss": s_start,
                    "se": s_end,
                },
            )

        record_audit_event(
            db,
            action="session.created",
            outcome="ALLOWED",
            actor_account_id=ctx.account_id,
            realm=ctx.realm,
            org_id=org_id,
            branch_id=branch_id,
            object_type="dated_session",
            object_id=str(session_id),
        )
        slot_starts = [ss for ss, _ in places if ss is not None]
        resp = SessionResponse(
            sessionId=str(session_id),
            orgId=str(org_id),
            branchId=str(branch_id),
            engagementId=str(eng_id),
            serviceDate=service_date_str,
            timezone=tz_name,
            startsAt=body.startsAt,
            endsAt=body.endsAt,
            mode=body.mode,
            capacity=effective_capacity,
            slotMinutes=body.slotMinutes,
            status="OPEN",
            placeCount=len(places),
            slotStarts=slot_starts,
            version=1,
        )
        save_operation_receipt(
            db,
            actor_account_id=ctx.account_id,
            org_id=org_id,
            branch_id=branch_id,
            operation="session.create",
            slot=slot,
            status_code=201,
            safe_response_body=resp.model_dump(mode="json"),
        )
        db.commit()
        return resp

    return run_with_retry(db, _tx)


def record_leave(
    db: Session,
    ctx: AuthenticatedContext,
    *,
    org_id_raw: str,
    branch_id_raw: str,
    body: CreateLeaveRequest,
    idempotency_key: str,
) -> LeaveResponse:
    """Record practitioner leave and pause overlapping OPEN sessions in own org (A04)."""
    org_id, branch_id, _ = require_branch_role(
        db,
        ctx,
        org_id_raw=org_id_raw,
        branch_id_raw=branch_id_raw,
        allowed_roles=("OWNER",),
        action="leave.create",
    )
    if body.endsAt <= body.startsAt:
        raise AppError("VALIDATION_ERROR", "validation", 422)
    try:
        prac_id = UUID(body.practitionerId)
    except ValueError as exc:
        raise AppError("NOT_FOUND", "not_found", 404) from exc

    fp = compute_fingerprint(
        method="POST",
        operation="leave.create",
        resource_id=f"{org_id}:{branch_id}:{prac_id}",
        body=body.model_dump(mode="json"),
    )

    def _tx() -> LeaveResponse:
        slot = acquire_idempotency_slot(
            db,
            actor_account_id=ctx.account_id,
            org_id=org_id,
            branch_id=branch_id,
            operation="leave.create",
            raw_key=idempotency_key,
            request_fingerprint=fp,
        )
        if slot.replay_status is not None and slot.replay_body is not None:
            return LeaveResponse(**slot.replay_body)

        # C02 Rank 3: exclusive practitioner guard before pausing sessions.
        db.execute(text("SELECT id FROM practitioners WHERE id = :p FOR UPDATE"), {"p": prac_id})
        db.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)})
        leave_id = uuid4()
        db.execute(
            text(
                """
                INSERT INTO practitioner_leaves (
                    id, org_id, practitioner_id, starts_at, ends_at, reason
                )
                VALUES (:id, :o, :p, :st, :et, :reason)
                """
            ),
            {
                "id": leave_id,
                "o": org_id,
                "p": prac_id,
                "st": body.startsAt,
                "et": body.endsAt,
                "reason": body.reason,
            },
        )
        paused_rows = db.execute(
            text(
                """
                UPDATE dated_sessions
                SET status = 'PAUSED',
                    version = version + 1,
                    availability_revision = availability_revision + 1
                WHERE org_id = :o
                  AND practitioner_id = :p
                  AND status = 'OPEN'
                  AND time_range && tstzrange(:st, :et, '[)')
                RETURNING id
                """
            ),
            {"o": org_id, "p": prac_id, "st": body.startsAt, "et": body.endsAt},
        ).fetchall()
        paused_ids = [str(r.id) for r in paused_rows]

        record_audit_event(
            db,
            action="leave.created",
            outcome="ALLOWED",
            actor_account_id=ctx.account_id,
            realm=ctx.realm,
            org_id=org_id,
            branch_id=branch_id,
            object_type="practitioner_leave",
            object_id=str(leave_id),
        )
        resp = LeaveResponse(
            leaveId=str(leave_id),
            practitionerId=str(prac_id),
            startsAt=body.startsAt,
            endsAt=body.endsAt,
            pausedSessionIds=paused_ids,
        )
        save_operation_receipt(
            db,
            actor_account_id=ctx.account_id,
            org_id=org_id,
            branch_id=branch_id,
            operation="leave.create",
            slot=slot,
            status_code=201,
            safe_response_body=resp.model_dump(mode="json"),
        )
        db.commit()
        return resp

    return run_with_retry(db, _tx)


def get_session_availability(
    db: Session,
    ctx: AuthenticatedContext,
    *,
    org_id_raw: str,
    branch_id_raw: str,
    session_id_raw: str,
) -> AvailabilityResponse:
    org_id, branch_id, _ = require_branch_role(
        db,
        ctx,
        org_id_raw=org_id_raw,
        branch_id_raw=branch_id_raw,
        allowed_roles=("OWNER", "RECEPTION", "DOCTOR"),
        action="session.availability",
    )
    try:
        session_id = UUID(session_id_raw)
    except ValueError as exc:
        raise AppError("NOT_FOUND", "not_found", 404) from exc

    db.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)})
    sess = db.execute(
        text(
            """
            SELECT id, status, mode, capacity
            FROM dated_sessions
            WHERE id = :s AND org_id = :o AND branch_id = :b
            """
        ),
        {"s": session_id, "o": org_id, "b": branch_id},
    ).fetchone()
    if sess is None:
        raise AppError("NOT_FOUND", "not_found", 404)

    slots = db.execute(
        text(
            """
            SELECT slot_start FROM session_places
            WHERE org_id = :o AND session_id = :s AND slot_start IS NOT NULL
            ORDER BY ordinal
            """
        ),
        {"o": org_id, "s": session_id},
    ).scalars().all()
    remaining = int(sess.capacity) if sess.status == "OPEN" else 0
    return AvailabilityResponse(
        sessionId=str(sess.id),
        status=cast(SessionStatus, sess.status),
        mode=cast(BookingMode, sess.mode),
        capacity=int(sess.capacity),
        remainingCapacity=remaining,
        slotStarts=list(slots),
    )
