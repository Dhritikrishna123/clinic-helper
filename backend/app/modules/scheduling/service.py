"""M1-03 scheduling service: templates, sessions, breaks, slot generation, leave, and guards."""

import json
from datetime import UTC, date, datetime, time, timedelta
from typing import cast
from uuid import UUID, uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.infrastructure.db_guards import guard_write, run_with_retry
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
    GeneratedSessions,
    GenerateRequest,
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

    sorted_breaks = breaks
    for instant in [starts_at, ends_at, *(t for b in breaks for t in (b.startsAt, b.endsAt))]:
        if instant.tzinfo is None or instant.utcoffset() != instant.astimezone(tz).utcoffset():
            raise AppError("VALIDATION_ERROR", "validation", 422)
    prev_end = starts_at
    for br in sorted_breaks:
        if br.startsAt.tzinfo is None or br.endsAt.tzinfo is None:
            raise AppError("VALIDATION_ERROR", "validation", 422)
        if br.endsAt <= br.startsAt:
            raise AppError("VALIDATION_ERROR", "validation", 422)
        if br.startsAt < prev_end or br.startsAt <= starts_at or br.endsAt >= ends_at:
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
        guard_write(db, ctx, "template.create", org_id, branch_id)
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
                JOIN practitioners p ON p.id=e.practitioner_id AND p.verification_status='VERIFIED'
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
        guard_write(db, ctx, "session.create", org_id, branch_id)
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
        resp = _insert_session(db, ctx, org_id, branch_id, eng_id, body)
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
    if body.endsAt.tzinfo is None or body.startsAt.tzinfo is None or body.endsAt <= body.startsAt:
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
        guard_write(db, ctx, "leave.create", org_id, branch_id)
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
        if not db.scalar(
            text("""
           SELECT 1 FROM practitioner_engagements e JOIN engagement_branch_assignments a
           ON a.engagement_id=e.id AND a.org_id=e.org_id
           WHERE e.practitioner_id=:p AND e.org_id=:o AND a.branch_id=:b
             AND e.status='ACTIVE' FOR SHARE OF e,a
        """),
            {"p": prac_id, "o": org_id, "b": branch_id},
        ):
            raise AppError("NOT_FOUND", "not_found", 404)
        leave_id = uuid4()
        db.execute(
            text(
                """
                INSERT INTO practitioner_leaves (
                    id, org_id, practitioner_id, starts_at, ends_at, reason,branch_id
                )
                VALUES (:id, :o, :p, :st, :et, :reason,:b)
                """
            ),
            {
                "id": leave_id,
                "b": branch_id,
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
                  AND practitioner_id = :p AND branch_id=:b
                  AND status = 'OPEN'
                  AND time_range && tstzrange(:st, :et, '[)')
                RETURNING id
                """
            ),
            {"o": org_id, "b": branch_id, "p": prac_id, "st": body.startsAt, "et": body.endsAt},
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
    replacement_for: UUID | None = None,
) -> AvailabilityResponse:
    org_id, branch_id, role = require_branch_role(
        db,
        ctx,
        org_id_raw=org_id_raw,
        branch_id_raw=branch_id_raw,
        allowed_roles=("OWNER", "RECEPTION", "DOCTOR"),
        action="session.availability",
    )
    if (ctx.active_org_id, ctx.active_branch_id) != (org_id, branch_id):
        raise AppError("NOT_FOUND", "not_found", 404)
    try:
        session_id = UUID(session_id_raw)
    except ValueError as exc:
        raise AppError("NOT_FOUND", "not_found", 404) from exc

    db.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)})
    db.execute(text("SELECT set_config('app.booking_branch',:b,true)"), {"b": str(branch_id)})
    sess = db.execute(
        text("""
        SELECT s.id,s.status,s.mode,s.capacity, CASE WHEN :staff THEN e.fee_paise END AS fee,
          (SELECT count(*) FROM booking_claims c
              WHERE c.session_id=s.id AND c.state='CONFIRMED') AS used,
          s.status='OPEN' AND s.ends_at>statement_timestamp()
           AND p.verification_status='VERIFIED' AND e.status='ACTIVE' AS usable,
          ARRAY(SELECT slot_start FROM session_places sp WHERE sp.session_id=s.id
                AND sp.org_id=:o AND sp.branch_id=:b AND (sp.slot_start IS NULL
                  OR sp.slot_start>=statement_timestamp())
                AND NOT EXISTS(SELECT 1 FROM booking_claims c
                  WHERE c.place_id=sp.id AND c.state='CONFIRMED')
                ORDER BY ordinal) AS slots
        FROM dated_sessions s JOIN practitioners p ON p.id=s.practitioner_id
        JOIN practitioner_engagements e ON e.id=s.engagement_id AND e.org_id=s.org_id
        JOIN engagement_branch_assignments a ON a.engagement_id=e.id AND a.branch_id=s.branch_id
        WHERE s.id=:s AND s.org_id=:o AND s.branch_id=:b
          AND (:staff OR (p.linked_account_id=:actor AND p.verification_status='VERIFIED'))
    """),
        {
            "s": session_id,
            "o": org_id,
            "b": branch_id,
            "staff": role != "DOCTOR",
            "actor": ctx.account_id,
        },
    ).one_or_none()
    if not sess:
        raise AppError("NOT_FOUND", "not_found", 404)
    slots = list(sess.slots) if sess.usable else []
    if sess.used > sess.capacity:
        raise AppError("INVENTORY_INCONSISTENT", "unavailable", 503)
    credit = 0
    if replacement_for is not None:
        if (
            role == "DOCTOR"
            or sess.mode != "SLOT"
            or not db.scalar(
                text("""
            SELECT id FROM appointments WHERE id=:a AND session_id=:s
              AND org_id=:o AND branch_id=:b AND status IN ('CONFIRMED','CHECKED_IN')
        """),
                {"a": replacement_for, "s": session_id, "o": org_id, "b": branch_id},
            )
        ):
            raise AppError("NOT_FOUND", "not_found", 404)
        credit = 1
    remaining = min(sess.capacity - sess.used + credit, len(slots))
    if sess.mode == "TOKEN" or not remaining:
        slots = []
    return AvailabilityResponse(
        sessionId=str(sess.id),
        status=cast(SessionStatus, sess.status),
        mode=cast(BookingMode, sess.mode),
        capacity=sess.capacity,
        remainingCapacity=remaining if sess.usable else 0,
        slotStarts=slots,
        feePaise=sess.fee,
    )


def _insert_session(
    db: Session,
    ctx: AuthenticatedContext,
    org_id: UUID,
    branch_id: UUID,
    eng_id: UUID,
    body: CreateSessionRequest,
    template: UUID | None = None,
    revision: int | None = None,
) -> SessionResponse:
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

    if db.scalar(
        text("""
        SELECT 1 FROM practitioner_leaves WHERE org_id=:o AND practitioner_id=:p
        AND (branch_id IS NULL OR branch_id=:b) AND starts_at<:et AND ends_at>:st
    """),
        {"o": org_id, "p": prac_id, "b": branch_id, "st": body.startsAt, "et": body.endsAt},
    ):
        raise AppError("PRACTITIONER_UNAVAILABLE", "conflict", 409)
    if not db.scalar(
        text("""
        SELECT 1 FROM practitioner_engagements e JOIN engagement_branch_assignments a
          ON a.engagement_id=e.id AND a.org_id=e.org_id
        WHERE e.id=:e AND e.org_id=:o AND e.status='ACTIVE' AND a.branch_id=:b
        FOR SHARE OF e,a
    """),
        {"e": eng_id, "o": org_id, "b": branch_id},
    ):
        raise AppError("NOT_FOUND", "not_found", 404)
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
                        version, availability_revision,template_id,template_revision
                    ) VALUES (
                        :id, :o, :b, :e, :p,
                        CAST(:sd AS date), :tz, :st, :et, CAST(:br AS jsonb),
                        :mode, :cap, :sm, 'OPEN', 0, 1, 1,:template,:revision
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
                    "template": template,
                    "revision": revision,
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

    db.execute(
        text("""
        INSERT INTO session_places(id,org_id,branch_id,session_id,ordinal,slot_start,slot_end)
        VALUES (:id,:o,:b,:s,:ord,:ss,:se)
    """),
        [
            {
                "id": uuid4(),
                "o": org_id,
                "b": branch_id,
                "s": session_id,
                "ord": ordinal,
                "ss": ss,
                "se": se,
            }
            for ordinal, (ss, se) in enumerate(places, 1)
        ],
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
    return SessionResponse(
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


def generate_sessions(
    db: Session,
    ctx: AuthenticatedContext,
    *,
    org_id_raw: str,
    branch_id_raw: str,
    template_id: str,
    body: GenerateRequest,
    idempotency_key: str,
) -> GeneratedSessions:
    org, branch, _ = require_branch_role(
        db,
        ctx,
        org_id_raw=org_id_raw,
        branch_id_raw=branch_id_raw,
        allowed_roles=("OWNER",),
        action="template.generate",
    )
    try:
        tid = UUID(template_id)
    except ValueError as exc:
        raise AppError("NOT_FOUND", "not_found", 404) from exc
    span = (body.throughDate - body.fromDate).days
    if not 0 <= span < 90:
        raise AppError("INVALID_DATE_RANGE", "validation", 422)
    op = "template.generate"
    fp = compute_fingerprint(
        method="POST", operation=op, resource_id=str(tid), body=body.model_dump(mode="json")
    )

    def batch() -> GeneratedSessions:
        guard_write(db, ctx, op, org, branch)
        slot = acquire_idempotency_slot(
            db,
            actor_account_id=ctx.account_id,
            org_id=org,
            branch_id=branch,
            operation=op,
            raw_key=idempotency_key,
            request_fingerprint=fp,
        )
        if slot.replay_body:
            return GeneratedSessions(**slot.replay_body)
        tmpl = db.execute(
            text("""
            SELECT t.*,o.timezone FROM schedule_templates t
            JOIN organizations o ON o.id=t.org_id
            WHERE t.id=:id AND t.branch_id=:b AND t.org_id=:o AND t.status='ACTIVE'
            FOR UPDATE OF t
        """),
            {"id": tid, "b": branch, "o": org},
        ).one_or_none()
        if tmpl is None:
            raise AppError("NOT_FOUND", "not_found", 404)
        zone = ZoneInfo(tmpl.timezone)
        ids = []
        for delta in range(span + 1):
            day = body.fromDate + timedelta(days=delta)
            if day.weekday() != tmpl.weekday:
                continue
            old = db.scalar(
                text("""
                SELECT id FROM dated_sessions WHERE template_id=:tid AND template_revision=:rev
                AND service_date=:day AND org_id=:o AND branch_id=:b
            """),
                {"tid": tid, "rev": tmpl.revision, "day": day, "o": org, "b": branch},
            )
            if old:
                ids.append(str(old))
                continue

            def local(value: str, day_value: date = day) -> datetime:
                instant = datetime.combine(day_value, time.fromisoformat(value), zone)
                if (
                    instant.replace(fold=1).utcoffset() != instant.utcoffset()
                    or instant.astimezone(UTC).astimezone(zone) != instant
                ):
                    raise AppError("INVALID_LOCAL_TIME", "validation", 422)
                return instant

            request = CreateSessionRequest(
                engagementId=str(tmpl.engagement_id),
                startsAt=local(tmpl.start_time_local),
                endsAt=local(tmpl.end_time_local),
                capacity=tmpl.capacity,
                mode=tmpl.mode,
                slotMinutes=tmpl.slot_minutes,
            )
            created = _insert_session(
                db, ctx, org, branch, tmpl.engagement_id, request, tid, tmpl.revision
            )
            ids.append(created.sessionId)
        result = GeneratedSessions(sessionIds=ids)
        save_operation_receipt(
            db,
            actor_account_id=ctx.account_id,
            org_id=org,
            branch_id=branch,
            operation=op,
            slot=slot,
            status_code=201,
            safe_response_body=result.model_dump(),
        )
        db.commit()
        return result

    return run_with_retry(db, batch)
