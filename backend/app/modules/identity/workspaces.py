"""Account and onboarding boundaries. No client-selected account or approver."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Request, Response
from pydantic import Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.infrastructure.database import get_db_session
from app.infrastructure.db_guards import guard_write, run_with_retry
from app.modules.identity.provisioning_schemas import (
    AcceptInvitationRequest,
    EntitlementsInput,
    InitialBranchInput,
    InitialOwnerInput,
    ProvisionOrganizationRequest,
    RevokeMemberRequest,
    RevokeMemberResponse,
)
from app.modules.identity.provisioning_service import (
    _require_platform_operator,
    provision_organization,
    revoke_member,
)
from app.modules.identity.routes import _enforce_origin, _enforce_payload_limit
from app.modules.identity.schemas import StrictModel
from app.modules.identity.security import CSRF_HEADER_NAME, SESSION_COOKIE_NAME, sha256_hex
from app.modules.identity.service import (
    AuthenticatedContext,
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

router = APIRouter(prefix="/api/v1/account", tags=["account"])
DB = Annotated[Session, Depends(get_db_session)]


class Application(StrictModel):
    kind: Literal["CLINIC", "DOCTOR"]
    name: str = Field(min_length=2, max_length=120, pattern=r"\S")
    detail: str = Field(min_length=2, max_length=120, pattern=r"\S")
    reference: str = Field(min_length=1, max_length=80, pattern=r"\S")


class Entry(Application):
    id: str
    accountId: str
    status: str
    resultId: str | None


class Login(StrictModel):
    id: str
    current: bool
    started: datetime
    active: datetime
    strength: str


class Account(StrictModel):
    sessions: list[Login]
    applications: list[Entry]


class Outcome(StrictModel):
    status: str
    redeemUrl: str | None = None


class Review(StrictModel):
    decision: Literal["APPROVE", "DECLINE"]


def access(request: Request, response: Response, db: DB) -> AuthenticatedContext:
    response.headers["Cache-Control"] = "no-store"
    if request.method == "POST":
        _enforce_origin(request)
        _enforce_payload_limit(request)
    ctx = resolve_authenticated_session(
        db, raw_session_token=request.cookies.get(SESSION_COOKIE_NAME)
    )
    if request.method == "POST":
        verify_csrf(ctx, request.headers.get(CSRF_HEADER_NAME))
        require_idempotency_key(request.headers.get(IDEMPOTENCY_HEADER_NAME))
    return ctx


Actor = Annotated[AuthenticatedContext, Depends(access)]


def scope(db: Session, ctx: AuthenticatedContext) -> None:
    if ctx.realm == "platform":
        if not db.scalar(
            text("SELECT 1 FROM platform_operators WHERE account_id=:a AND status='ACTIVE'"),
            {"a": ctx.account_id},
        ):
            raise AppError("FORBIDDEN_CAPABILITY", "authorization", 403)
        db.execute(text("SELECT set_config('app.reviewer',:a,true)"), {"a": str(ctx.account_id)})
    else:
        db.execute(text("SELECT set_config('app.applicant',:a,true)"), {"a": str(ctx.account_id)})


def finish(db: Session, ctx: AuthenticatedContext, action: str, obj: UUID) -> Outcome:
    record_audit_event(
        db,
        action=action,
        outcome="ALLOWED",
        actor_account_id=ctx.account_id,
        realm=ctx.realm,
        object_id=str(obj),
    )
    db.commit()
    return Outcome(status="OK")


@router.get("")
def account(db: DB, ctx: Actor) -> Account:
    scope(db, ctx)
    sessions = db.execute(
        text("""
        SELECT id,created_at,last_user_activity_at,mfa_strength
        FROM login_sessions WHERE account_id=:a AND realm=:r AND revoked_at IS NULL
        AND least(absolute_expires_at,idle_expires_at)>clock_timestamp()
        AND account_revocation_epoch=(SELECT revocation_epoch FROM accounts WHERE id=:a)
        ORDER BY created_at DESC
    """),
        {"a": ctx.account_id, "r": ctx.realm},
    )
    requests = db.execute(
        text("""
        SELECT * FROM workspace_requests WHERE :clinic OR status='PENDING'
        ORDER BY created_at DESC LIMIT 100
    """),
        {"clinic": ctx.realm == "clinic"},
    )
    return Account(
        sessions=[
            Login(
                id=str(s.id),
                current=s.id == ctx.session_id,
                started=s.created_at,
                active=s.last_user_activity_at,
                strength=s.mfa_strength,
            )
            for s in sessions
        ],
        applications=[
            Entry(
                id=str(r.id),
                accountId=str(r.account_id),
                kind=r.kind,
                name=r.name,
                detail=r.detail,
                reference=r.reference,
                status=r.status,
                resultId=str(r.result_id) if r.result_id else None,
            )
            for r in requests
        ],
    )


@router.post("/sessions/{target}/revoke")
def end_session(target: UUID, db: DB, ctx: Actor) -> Outcome:
    def work() -> Outcome:
        db.execute(
            text("""SELECT id FROM login_sessions WHERE account_id=:a
            AND realm=:r AND id IN (:s,:t) ORDER BY id FOR UPDATE"""),
            {"a": ctx.account_id, "r": ctx.realm, "s": ctx.session_id, "t": target},
        )
        guard_write(db, ctx, "account.session")
        if target == ctx.session_id or not db.scalar(
            text("""
            UPDATE login_sessions SET revoked_at=coalesce(revoked_at,clock_timestamp())
            WHERE id=:t AND account_id=:a AND realm=:r RETURNING id
        """),
            {"a": ctx.account_id, "r": ctx.realm, "t": target},
        ):
            raise AppError("NOT_FOUND", "not_found", 404)
        return finish(db, ctx, "account.session_revoked", target)

    return run_with_retry(db, work)


@router.post("/requests")
def apply(body: Application, db: DB, ctx: Actor) -> Outcome:
    if ctx.realm != "clinic":
        raise AppError("FORBIDDEN_REALM", "authorization", 403)

    def work() -> Outcome:
        guard_write(db, ctx, "account.apply")
        scope(db, ctx)
        row = db.scalar(
            text("""
            INSERT INTO workspace_requests(id,account_id,kind,name,detail,reference)
            VALUES(:id,:a,:kind,:name,:detail,:reference)
            ON CONFLICT DO NOTHING RETURNING id
        """),
            {"id": uuid4(), "a": ctx.account_id, **body.model_dump()},
        )
        if not row:
            raise AppError("APPLICATION_EXISTS", "conflict", 409)
        return finish(db, ctx, "account.requested", row)

    return run_with_retry(db, work)


@router.post("/requests/{item}/review")
def review(item: UUID, body: Review, request: Request, db: DB, ctx: Actor) -> Outcome:
    _require_platform_operator(db, ctx)
    scope(db, ctx)
    row = db.execute(text("SELECT * FROM workspace_requests WHERE id=:id"), {"id": item}).first()
    if row is None:
        raise AppError("NOT_FOUND", "not_found", 404)
    if body.decision == "APPROVE" and row.kind == "CLINIC":
        result = provision_organization(
            db,
            ctx,
            application_id=item,
            body=ProvisionOrganizationRequest(
                displayName=row.name,
                entitlements=EntitlementsInput(),
                initialBranch=InitialBranchInput(displayName=row.detail, code="MAIN"),
                initialOwner=InitialOwnerInput(
                    intendedRecipientHint=str(row.account_id), displayName=row.reference
                ),
            ),
            idempotency_key=require_idempotency_key(request.headers.get(IDEMPOTENCY_HEADER_NAME)),
        )
        return Outcome(status="APPROVED", redeemUrl=result.redeemUrl)

    def work() -> Outcome:
        guard_write(db, ctx, "account.review")
        scope(db, ctx)
        approved = body.decision == "APPROVE"
        result_id = uuid4() if approved else None
        if not db.scalar(
            text("""
            UPDATE workspace_requests SET status=:status,result_id=:result
            WHERE id=:id AND status='PENDING' RETURNING id
        """),
            {"id": item, "status": "APPROVED" if approved else "DECLINED", "result": result_id},
        ):
            raise AppError("VERSION_CONFLICT", "conflict", 409)
        if approved and (
            row.kind != "DOCTOR"
            or not db.scalar(
                text("""
                INSERT INTO practitioners(id,display_name,registration_authority,
                    registration_number,verification_status,linked_account_id,version)
                SELECT :id,:n,:d,:r,'VERIFIED',a.id,1 FROM accounts a
                WHERE a.id=:a AND a.status='ACTIVE'
                ON CONFLICT DO NOTHING RETURNING id
            """),
                {
                    "id": result_id,
                    "n": row.name.strip(),
                    "d": row.detail.strip(),
                    "r": row.reference.strip(),
                    "a": row.account_id,
                },
            )
        ):
            raise AppError("PRACTITIONER_EXISTS", "conflict", 409)
        return finish(db, ctx, "request.approved" if approved else "request.declined", item)

    return run_with_retry(db, work)


@router.post("/invitations/decline")
def decline(body: AcceptInvitationRequest, db: DB, ctx: Actor) -> Outcome:
    def work() -> Outcome:
        digest = sha256_hex(body.token)
        db.execute(text("SELECT set_config('app.invitation_digest',:d,true)"), {"d": digest})
        org = db.scalar(text("SELECT org_id FROM invitations WHERE token_digest=:d"), {"d": digest})
        db.execute(text("SELECT set_config('app.invitation_digest','',true)"))
        if not org or ctx.realm != "clinic":
            raise AppError("INVITATION_INVALID", "not_found", 404)
        guard_write(db, ctx, "invitation.decline", org)
        item = db.scalar(
            text("""
            UPDATE invitations SET status='REVOKED' WHERE org_id=:o AND token_digest=:d
            AND intended_recipient_hint=:a AND expires_at>clock_timestamp()
            AND status='PENDING' RETURNING id
        """),
            {"o": org, "d": digest, "a": str(ctx.account_id)},
        )
        if not item:
            raise AppError("INVITATION_INVALID", "not_found", 404)
        return finish(db, ctx, "invitation.declined", item)

    return run_with_retry(db, work)


@router.post("/leave")
def leave(request: Request, db: DB, ctx: Actor) -> RevokeMemberResponse:
    if ctx.realm != "clinic" or not ctx.active_org_id or not ctx.active_branch_id:
        raise AppError("NOT_FOUND", "not_found", 404)
    db.execute(text("SELECT set_config('app.org_id',:o,true)"), {"o": str(ctx.active_org_id)})
    member = db.execute(
        text("""
        SELECT id,version FROM memberships WHERE org_id=:o AND account_id=:a AND status='ACTIVE'
    """),
        {"o": ctx.active_org_id, "a": ctx.account_id},
    ).first()
    if member is None:
        raise AppError("NOT_FOUND", "not_found", 404)
    return revoke_member(
        db,
        ctx,
        org_id_raw=str(ctx.active_org_id),
        branch_id_raw=str(ctx.active_branch_id),
        membership_id_raw=str(member.id),
        body=RevokeMemberRequest(
            scope="BRANCH", reason="Voluntary departure", expectedVersion=member.version
        ),
        self_leave=True,
        idempotency_key=require_idempotency_key(request.headers.get(IDEMPOTENCY_HEADER_NAME)),
    )


class BranchInput(StrictModel):
    code: str = Field(pattern=r"^[A-Za-z0-9_-]{1,24}$")
    name: str = Field(min_length=2, max_length=120, pattern=r"\S")


@router.post("/branches")
def create_branch(body: BranchInput, request: Request, db: DB, ctx: Actor) -> Outcome:
    org = ctx.active_org_id
    source = ctx.active_branch_id
    if ctx.realm != "clinic" or not org or not source:
        raise AppError("NOT_FOUND", "not_found", 404)
    key = require_idempotency_key(request.headers.get(IDEMPOTENCY_HEADER_NAME))
    op = "branch.create"
    fp = compute_fingerprint(
        method="POST", operation=op, resource_id=str(org), body=body.model_dump()
    )

    def work() -> Outcome:
        guard_write(db, ctx, op, org, source)
        member = db.scalar(
            text("""
            SELECT m.id FROM memberships m WHERE m.org_id=:o AND m.account_id=:a
              AND m.status='ACTIVE' AND NOT EXISTS(
                SELECT 1 FROM branches b WHERE b.org_id=:o AND b.status='ACTIVE'
                AND NOT EXISTS(SELECT 1 FROM branch_grants g WHERE g.org_id=b.org_id
                    AND g.membership_id=m.id AND g.branch_id=b.id AND g.role='OWNER'
                    AND g.status='ACTIVE'))
        """),
            {"o": org, "a": ctx.account_id},
        )
        if not member:
            raise AppError("FORBIDDEN_CAPABILITY", "authorization", 403)
        slot = acquire_idempotency_slot(
            db,
            actor_account_id=ctx.account_id,
            org_id=org,
            branch_id=source,
            operation=op,
            raw_key=key,
            request_fingerprint=fp,
        )
        if slot.replay_status is not None:
            return Outcome(status="OK")
        bid = uuid4()
        if not db.scalar(
            text("""
            INSERT INTO branches(id,org_id,display_name,code) VALUES(:b,:o,:name,:code)
            ON CONFLICT DO NOTHING RETURNING id
        """),
            {"b": bid, "o": org, "name": body.name.strip(), "code": body.code.upper()},
        ):
            raise AppError("BRANCH_EXISTS", "conflict", 409)
        db.execute(
            text("""
            INSERT INTO branch_grants(id,org_id,branch_id,membership_id,role)
            VALUES(:id,:o,:b,:m,'OWNER')
        """),
            {"id": uuid4(), "o": org, "b": bid, "m": member},
        )
        save_operation_receipt(
            db,
            actor_account_id=ctx.account_id,
            org_id=org,
            branch_id=source,
            operation=op,
            slot=slot,
            status_code=200,
            safe_response_body={"branchId": str(bid)},
        )
        return finish(db, ctx, "branch.created", bid)

    return run_with_retry(db, work)
