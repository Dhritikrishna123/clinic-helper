"""PA01-05. Platform controls. No clinic impersonation or patient queries."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Query, Request
from pydantic import Field
from sqlalchemy import text

from app.core.errors import AppError
from app.infrastructure.db_guards import guard_write, run_with_retry, sort_uuids
from app.modules.identity.schemas import StrictModel
from app.modules.identity.workspaces import DB, Actor, scope
from app.modules.operations.audit import record_audit_event
from app.modules.operations.idempotency import (
    IDEMPOTENCY_HEADER_NAME,
    acquire_idempotency_slot,
    compute_fingerprint,
    require_idempotency_key,
    save_operation_receipt,
)

router = APIRouter(prefix="/api/v1/platform", tags=["platform"])


class Activity(StrictModel):
    time: datetime
    actor: str | None
    action: str
    outcome: str


class Item(StrictModel):
    id: UUID
    name: str
    status: str
    version: int
    detail: str


class Summary(StrictModel):
    capabilities: list[str]
    organizations: int
    branches: int
    verified: int
    pending: int
    paused: int
    items: list[Item]
    more: bool
    activity: list[Activity]


class Change(StrictModel):
    action: Literal["pause", "restore", "revoke"]
    expectedVersion: int = Field(ge=0, strict=True)


class Result(StrictModel):
    version: int
    affected: int


def capabilities(db: DB, ctx: Actor) -> list[str]:
    if ctx.realm != "platform" or ctx.mfa_strength != "phishing_resistant":
        raise AppError("FORBIDDEN_REALM", "authorization", 403)
    scope(db, ctx)
    return list(
        db.scalars(
            text("""
        SELECT capability FROM platform_capabilities WHERE account_id=:a ORDER BY capability
    """),
            {"a": ctx.account_id},
        )
    )


@router.get("/overview")
def overview(
    db: DB,
    ctx: Actor,
    view: Literal["clinics", "doctors", "security"] = "clinics",
    q: str = Query(default="", max_length=80),
    page: int = Query(default=0, ge=0, le=10000),
) -> Summary:
    caps = capabilities(db, ctx)
    if view == "security" and not {"sessions.revoke", "audit.read"}.intersection(caps):
        raise AppError("FORBIDDEN_CAPABILITY", "authorization", 403)
    counts = (
        db.execute(
            text("""
        SELECT count(*) AS organizations, count(*) FILTER(WHERE NOT appointments_enabled) AS paused,
          (SELECT count(*) FROM branches WHERE status='ACTIVE') AS branches,
          (SELECT count(*) FROM practitioners WHERE verification_status='VERIFIED') AS verified,
          (SELECT count(*) FROM workspace_requests WHERE status='PENDING') AS pending
        FROM organizations
    """)
        )
        .mappings()
        .one()
    )
    items: list[Item] = []
    activity: list[Activity] = []
    if view == "security" and "audit.read" in caps:
        activity = [
            Activity(**r)
            for r in db.execute(
                text("""
          SELECT event_time AS time,actor_account_id::text AS actor,action,outcome
          FROM audit_events WHERE realm='platform' ORDER BY event_time DESC,id LIMIT 25
        """)
            ).mappings()
        ]
    if view == "clinics":
        sql = """
          SELECT o.id,o.display_name AS name,o.version,
            CASE WHEN o.appointments_enabled THEN 'Active' ELSE 'Paused' END AS status,
            coalesce((SELECT string_agg(b.display_name,', ' ORDER BY b.display_name)
             FROM branches b WHERE b.org_id=o.id AND b.status='ACTIVE'),
             'No active branches') AS detail
          FROM organizations o WHERE strpos(lower(o.display_name),lower(:q))>0
        """
    elif view == "doctors":
        sql = """
          SELECT id,display_name AS name,verification_status AS status,version,
            registration_authority || ' / ' || registration_number AS detail
          FROM practitioners WHERE strpos(lower(display_name),lower(:q))>0
            OR strpos(lower(registration_number),lower(:q))>0
        """
    else:
        sql = """
          SELECT a.id,a.id::text AS name,a.revocation_epoch AS version,'Online' AS status,
            count(*)::text || ' active' AS detail
          FROM accounts a JOIN login_sessions s ON s.account_id=a.id
          WHERE s.realm='clinic' AND s.revoked_at IS NULL
            AND least(s.absolute_expires_at,s.idle_expires_at)>clock_timestamp()
            AND s.account_revocation_epoch=a.revocation_epoch
            AND NOT EXISTS(SELECT 1 FROM platform_operators p WHERE p.account_id=a.id)
            AND strpos(a.id::text,lower(:q))>0 GROUP BY a.id
        """
    if view != "security" or "sessions.revoke" in caps:
        items = [
            Item(**r)
            for r in db.execute(
                text(sql + " ORDER BY name,id LIMIT 11 OFFSET :offset"),
                {"q": q.strip(), "offset": page * 10},
            ).mappings()
        ]
    return Summary(
        capabilities=caps, **counts, items=items[:10], more=len(items) > 10, activity=activity
    )


@router.post("/controls/{target}")
def change(target: UUID, body: Change, request: Request, db: DB, ctx: Actor) -> Result:
    revoke = body.action == "revoke"
    permission = "sessions.revoke" if revoke else "clinics.manage"
    operation = "platform.control"
    key = require_idempotency_key(request.headers.get(IDEMPOTENCY_HEADER_NAME))
    fp = compute_fingerprint(
        method="POST",
        operation=operation,
        resource_id=str(target),
        body=body.model_dump(mode="json"),
    )

    def work() -> Result:
        if permission not in capabilities(db, ctx):
            raise AppError("FORBIDDEN_CAPABILITY", "authorization", 403)
        params = {"id": target, "v": body.expectedVersion}
        if revoke:
            if target == ctx.account_id:
                raise AppError("NOT_FOUND", "not_found", 404)
            for aid in sort_uuids([ctx.account_id, target]):
                lock = "UPDATE" if aid == target else "SHARE"
                db.execute(text("SELECT id FROM accounts WHERE id=:a FOR " + lock), {"a": aid})
        guard_write(db, ctx, operation)
        if not revoke:
            db.execute(text("SELECT id FROM organizations WHERE id=:id FOR UPDATE"), params)
        if permission not in capabilities(db, ctx):
            raise AppError("FORBIDDEN_CAPABILITY", "authorization", 403)
        slot = acquire_idempotency_slot(
            db,
            actor_account_id=ctx.account_id,
            org_id=None,
            branch_id=None,
            operation=operation,
            raw_key=key,
            request_fingerprint=fp,
        )
        if slot.replay_body is not None:
            result = Result(**slot.replay_body)
            db.commit()
            return result
        if revoke:
            if db.scalar(text("SELECT 1 FROM platform_operators WHERE account_id=:id"), params):
                raise AppError("NOT_FOUND", "not_found", 404)
            sessions = list(
                db.scalars(
                    text("""
              SELECT id FROM login_sessions WHERE account_id=:id AND realm='clinic'
                AND revoked_at IS NULL ORDER BY id FOR UPDATE
            """),
                    params,
                )
            )
            if not sessions:
                raise AppError("NOT_FOUND", "not_found", 404)
            version = db.scalar(
                text("""
              UPDATE accounts SET revocation_epoch=revocation_epoch+1
              WHERE id=:id AND revocation_epoch=:v RETURNING revocation_epoch
            """),
                params,
            )
            if version is None:
                raise AppError("VERSION_CONFLICT", "conflict", 409)
            db.execute(
                text("UPDATE login_sessions SET revoked_at=clock_timestamp() WHERE id=ANY(:ids)"),
                {"ids": sessions},
            )
            affected = len(sessions)
        else:
            current = db.execute(
                text("SELECT version,appointments_enabled FROM organizations WHERE id=:id"), params
            ).one_or_none()
            if not current:
                raise AppError("NOT_FOUND", "not_found", 404)
            enabled = body.action == "restore"
            if current.version != body.expectedVersion or current.appointments_enabled == enabled:
                raise AppError("VERSION_CONFLICT", "conflict", 409)
            version = db.scalar(
                text("""
                UPDATE organizations SET version=version+1,appointments_enabled=:enabled
                WHERE id=:id RETURNING version
            """),
                {**params, "enabled": enabled},
            )
            affected = 1
        result = Result(version=version, affected=affected)
        record_audit_event(
            db,
            action="platform." + body.action,
            outcome="ALLOWED",
            actor_account_id=ctx.account_id,
            realm="platform",
            object_id=str(target),
            object_type="account" if revoke else "organization",
        )
        save_operation_receipt(
            db,
            actor_account_id=ctx.account_id,
            org_id=None,
            branch_id=None,
            operation=operation,
            slot=slot,
            status_code=200,
            safe_response_body=result.model_dump(),
        )
        db.commit()
        return result

    return run_with_retry(db, work)
