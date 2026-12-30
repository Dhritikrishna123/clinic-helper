"""M1-01 services: operator provisioning, invitations, acceptance, and last-owner-safe revocation.

Follows C02 Rank 1-2 lock order, C06 bounded timeouts/retries, F01 idempotency,
S01 MFA/step-up/single-use invites, S03 scoped auth, and S04 RLS isolation.
"""

from datetime import UTC, datetime, timedelta
from typing import Any, cast
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.infrastructure.db_guards import apply_tx_timeouts, guard_write, run_with_retry, sort_uuids
from app.modules.identity.provisioning_schemas import (
    AcceptInvitationResponse,
    InvitationIssuedResponse,
    ProvisionOrganizationRequest,
    ProvisionOrganizationResponse,
    RevokeInvitationResponse,
    RevokeMemberRequest,
    RevokeMemberResponse,
)
from app.modules.identity.schemas import Role
from app.modules.identity.security import (
    STEP_UP_MAX_AGE_MINUTES,
    generate_opaque_token,
    sha256_hex,
)
from app.modules.identity.service import (
    AuthenticatedContext,
    csrf_for,
    require_branch_role,
    require_owner_mfa,
)
from app.modules.operations.audit import record_audit_event
from app.modules.operations.idempotency import (
    acquire_idempotency_slot,
    compute_fingerprint,
    save_operation_receipt,
)

INVITATION_TTL_HOURS = 24


def _utcnow() -> datetime:
    return datetime.now(tz=UTC)


def _require_step_up(ctx: AuthenticatedContext) -> None:
    if ctx.mfa_strength != "phishing_resistant":
        raise AppError("MFA_STRENGTH_INSUFFICIENT", "authorization", 403)
    if (_utcnow() - ctx.mfa_verified_at) > timedelta(minutes=STEP_UP_MAX_AGE_MINUTES):
        raise AppError("STEP_UP_REQUIRED", "authorization", 403)


def _require_platform_operator(db: Session, ctx: AuthenticatedContext) -> None:
    if ctx.realm != "platform":
        record_audit_event(
            db,
            action="platform.operator_check",
            outcome="DENIED",
            actor_account_id=ctx.account_id,
            realm=ctx.realm,
            reason_code="FORBIDDEN_REALM",
        )
        db.commit()
        raise AppError("FORBIDDEN_REALM", "authorization", 403)
    _require_step_up(ctx)
    op_row = db.execute(
        text("SELECT status FROM platform_operators WHERE account_id = :a"),
        {"a": ctx.account_id},
    ).fetchone()
    if op_row is None or op_row.status != "ACTIVE":
        record_audit_event(
            db,
            action="platform.operator_check",
            outcome="DENIED",
            actor_account_id=ctx.account_id,
            realm=ctx.realm,
            reason_code="FORBIDDEN_CAPABILITY",
        )
        db.commit()
        raise AppError("FORBIDDEN_CAPABILITY", "authorization", 403)


def bound_recipient(value: str) -> str:
    try:
        return str(UUID(value))
    except ValueError as exc:
        raise AppError("RECIPIENT_ACCOUNT_REQUIRED", "validation", 422) from exc


def provision_organization(
    db: Session,
    ctx: AuthenticatedContext,
    *,
    body: ProvisionOrganizationRequest,
    application_id: UUID | None = None,
    idempotency_key: str,
) -> ProvisionOrganizationResponse:
    """Provision org, initial branch, appointments entitlement, and initial owner invite."""
    _require_platform_operator(db, ctx)

    fp = compute_fingerprint(
        method="POST",
        operation="org.provision",
        resource_id=str(application_id or "platform"),
        body=body.model_dump(mode="json"),
    )

    def _tx() -> ProvisionOrganizationResponse:
        guard_write(db, ctx, "org.provision")
        slot = acquire_idempotency_slot(
            db,
            actor_account_id=ctx.account_id,
            org_id=None,
            branch_id=None,
            operation="org.provision",
            raw_key=idempotency_key,
            request_fingerprint=fp,
        )
        if slot.replay_status is not None and slot.replay_body is not None:
            return ProvisionOrganizationResponse(
                organizationId=str(slot.replay_body["organizationId"]),
                branchId=str(slot.replay_body["branchId"]),
                invitationId=str(slot.replay_body["invitationId"]),
                invitationExpiresAt=datetime.fromisoformat(
                    str(slot.replay_body["invitationExpiresAt"])
                ),
                redeemUrl=None,  # Never replay raw invitation tokens (specs/002-identity.md §4.2).
                replayed=True,
            )

        org_id = uuid4()
        if application_id:
            db.execute(
                text("SELECT set_config('app.reviewer',:a,true)"), {"a": str(ctx.account_id)}
            )
            matched = db.scalar(
                text("""
               UPDATE workspace_requests SET status='APPROVED',result_id=:org
               WHERE id=:id AND kind='CLINIC' AND status='PENDING' AND account_id=:recipient
               RETURNING id
            """),
                {
                    "id": application_id,
                    "org": org_id,
                    "recipient": UUID(body.initialOwner.intendedRecipientHint),
                },
            )
            if not matched:
                raise AppError("VERSION_CONFLICT", "conflict", 409)
        branch_id = uuid4()
        invitation_id = uuid4()
        raw_token = generate_opaque_token(32)
        expires_at = _utcnow() + timedelta(hours=INVITATION_TTL_HOURS)

        db.execute(
            text("SELECT set_config('app.org_id', :o, true)"),
            {"o": str(org_id)},
        )
        db.execute(
            text(
                """
                INSERT INTO organizations (
                    id, display_name, timezone, appointments_enabled, version
                )
                VALUES (:id, :name, :tz, :enabled, 1)
                """
            ),
            {
                "id": org_id,
                "name": body.displayName,
                "tz": body.timezone,
                "enabled": body.entitlements.appointmentsEnabled,
            },
        )
        db.execute(
            text(
                """
                INSERT INTO branches (id, org_id, code, display_name, status)
                VALUES (:id, :org_id, :code, :name, 'ACTIVE')
                """
            ),
            {
                "id": branch_id,
                "org_id": org_id,
                "code": body.initialBranch.code,
                "name": body.initialBranch.displayName,
            },
        )
        db.execute(
            text(
                """
                INSERT INTO invitations (
                    id, org_id, branch_id, token_digest, role, status,
                    issued_by_membership_id, intended_recipient_hint, expires_at
                ) VALUES (
                    :id, :org_id, :branch_id, :digest, 'OWNER', 'PENDING',
                    NULL, :hint, :expires_at
                )
                """
            ),
            {
                "id": invitation_id,
                "org_id": org_id,
                "branch_id": branch_id,
                "digest": sha256_hex(raw_token),
                "hint": bound_recipient(body.initialOwner.intendedRecipientHint),
                "expires_at": expires_at,
            },
        )
        db.execute(
            text(
                """
                INSERT INTO invitation_branches (id, org_id, invitation_id, branch_id)
                VALUES (:id, :org_id, :inv_id, :branch_id)
                """
            ),
            {
                "id": uuid4(),
                "org_id": org_id,
                "inv_id": invitation_id,
                "branch_id": branch_id,
            },
        )
        record_audit_event(
            db,
            action="org.provisioned",
            outcome="ALLOWED",
            actor_account_id=ctx.account_id,
            realm=ctx.realm,
            org_id=org_id,
            branch_id=branch_id,
            object_type="invitation",
            object_id=str(invitation_id),
        )
        safe_receipt: dict[str, Any] = {
            "organizationId": str(org_id),
            "branchId": str(branch_id),
            "invitationId": str(invitation_id),
            "invitationExpiresAt": expires_at.isoformat(),
        }
        save_operation_receipt(
            db,
            actor_account_id=ctx.account_id,
            org_id=None,
            branch_id=None,
            operation="org.provision",
            slot=slot,
            status_code=201,
            safe_response_body=safe_receipt,
        )
        db.commit()
        return ProvisionOrganizationResponse(
            organizationId=str(org_id),
            branchId=str(branch_id),
            invitationId=str(invitation_id),
            invitationExpiresAt=expires_at,
            redeemUrl=f"/en#token={raw_token}",
            replayed=False,
        )

    return run_with_retry(db, _tx)


def issue_invitation(
    db: Session,
    ctx: AuthenticatedContext,
    *,
    org_id_raw: str,
    branch_id_raw: str,
    role: Role,
    branch_ids_raw: list[str],
    intended_recipient_hint: str,
    resend_of_invitation_id: str | None,
    idempotency_key: str,
) -> InvitationIssuedResponse:
    """Issue or resend a single-use 24h staff invitation scoped to owned branches."""
    org_id, branch_id, _actor_role = require_branch_role(
        db,
        ctx,
        org_id_raw=org_id_raw,
        branch_id_raw=branch_id_raw,
        allowed_roles=("OWNER",),
        action="invitation.issue",
    )
    target_branches: list[UUID] = []
    for raw_b in branch_ids_raw:
        _, tb, _ = require_branch_role(
            db,
            ctx,
            org_id_raw=str(org_id),
            branch_id_raw=raw_b,
            allowed_roles=("OWNER",),
            action="invitation.issue",
        )
        target_branches.append(tb)
    target_branches = sort_uuids(target_branches)

    if role == "OWNER":
        _require_step_up(ctx)

    fp = compute_fingerprint(
        method="POST",
        operation="invitation.issue",
        resource_id=f"{org_id}:{branch_id}",
        body={
            "role": role,
            "branchIds": [str(b) for b in target_branches],
            "intendedRecipientHint": intended_recipient_hint,
            "resendOfInvitationId": resend_of_invitation_id,
        },
    )

    def _tx() -> InvitationIssuedResponse:
        guard_write(db, ctx, "invitation.issue", org_id, branch_id, target_branches)
        slot = acquire_idempotency_slot(
            db,
            actor_account_id=ctx.account_id,
            org_id=org_id,
            branch_id=branch_id,
            operation="invitation.issue",
            raw_key=idempotency_key,
            request_fingerprint=fp,
        )
        if slot.replay_status is not None and slot.replay_body is not None:
            return InvitationIssuedResponse(
                invitationId=str(slot.replay_body["invitationId"]),
                status="PENDING",
                expiresAt=datetime.fromisoformat(str(slot.replay_body["expiresAt"])),
                token=None,
                replayed=True,
            )

        db.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)})
        actor_mem = db.execute(
            text(
                """
                SELECT id FROM memberships
                WHERE org_id = :o AND account_id = :a AND status = 'ACTIVE'
                FOR SHARE
                """
            ),
            {"o": org_id, "a": ctx.account_id},
        ).fetchone()
        if actor_mem is None:
            raise AppError("SESSION_REVOKED", "authentication", 401)

        if resend_of_invitation_id is not None:
            try:
                old_id = UUID(resend_of_invitation_id)
            except ValueError as exc:
                raise AppError("NOT_FOUND", "not_found", 404) from exc
            sup = db.execute(
                text(
                    """
                    UPDATE invitations
                    SET status = 'SUPERSEDED'
                    WHERE id = :old_id AND org_id = :o AND status = 'PENDING'
                      AND branch_id=:b AND intended_recipient_hint=:hint
                    RETURNING id
                    """
                ),
                {
                    "old_id": old_id,
                    "o": org_id,
                    "b": branch_id,
                    "hint": bound_recipient(intended_recipient_hint),
                },
            ).fetchone()
            if sup is None:
                raise AppError("INVITATION_CONFLICT", "conflict", 409)
            record_audit_event(
                db,
                action="invitation.superseded",
                outcome="ALLOWED",
                actor_account_id=ctx.account_id,
                realm=ctx.realm,
                org_id=org_id,
                branch_id=branch_id,
                object_type="invitation",
                object_id=str(old_id),
            )

        invitation_id = uuid4()
        raw_token = generate_opaque_token(32)
        expires_at = _utcnow() + timedelta(hours=INVITATION_TTL_HOURS)
        primary_branch = branch_id if branch_id in target_branches else target_branches[0]

        db.execute(
            text(
                """
                INSERT INTO invitations (
                    id, org_id, branch_id, token_digest, role, status,
                    issued_by_membership_id, intended_recipient_hint, expires_at
                ) VALUES (
                    :id, :org_id, :branch_id, :digest, :role, 'PENDING',
                    :issued_by, :hint, :expires_at
                )
                """
            ),
            {
                "id": invitation_id,
                "org_id": org_id,
                "branch_id": primary_branch,
                "digest": sha256_hex(raw_token),
                "role": role,
                "issued_by": actor_mem.id,
                "hint": bound_recipient(intended_recipient_hint),
                "expires_at": expires_at,
            },
        )
        for tb in target_branches:
            db.execute(
                text(
                    """
                    INSERT INTO invitation_branches (id, org_id, invitation_id, branch_id)
                    VALUES (:id, :org_id, :inv_id, :branch_id)
                    """
                ),
                {"id": uuid4(), "org_id": org_id, "inv_id": invitation_id, "branch_id": tb},
            )

        record_audit_event(
            db,
            action="invitation.issued",
            outcome="ALLOWED",
            actor_account_id=ctx.account_id,
            realm=ctx.realm,
            org_id=org_id,
            branch_id=branch_id,
            object_type="invitation",
            object_id=str(invitation_id),
        )
        safe_receipt = {
            "invitationId": str(invitation_id),
            "status": "PENDING",
            "expiresAt": expires_at.isoformat(),
        }
        save_operation_receipt(
            db,
            actor_account_id=ctx.account_id,
            org_id=org_id,
            branch_id=branch_id,
            operation="invitation.issue",
            slot=slot,
            status_code=201,
            safe_response_body=safe_receipt,
        )
        db.commit()
        return InvitationIssuedResponse(
            invitationId=str(invitation_id),
            status="PENDING",
            expiresAt=expires_at,
            token=raw_token,
            replayed=False,
        )

    return run_with_retry(db, _tx)


def accept_invitation(
    db: Session,
    ctx: AuthenticatedContext,
    *,
    raw_token: str,
    raw_session_token: str,
    idempotency_key: str,
) -> tuple[AcceptInvitationResponse, str]:
    """Atomically redeem a single-use invitation and rotate session ID (S01, D18)."""
    if ctx.realm != "clinic":
        raise AppError("FORBIDDEN_REALM", "authorization", 403)

    token_digest = sha256_hex(raw_token)
    fp = compute_fingerprint(
        method="POST",
        operation="invitation.accept",
        resource_id="invitations",
        body={"tokenDigest": token_digest},
    )

    def _tx() -> tuple[AcceptInvitationResponse, str]:
        # Narrow RLS policy lookup by SHA-256 digest only (discover without locking per C02).
        db.execute(
            text("SELECT set_config('app.invitation_digest', :d, true)"),
            {"d": token_digest},
        )
        discovered = db.execute(
            text(
                """
                SELECT id, org_id
                FROM invitations
                WHERE token_digest = :d
                """
            ),
            {"d": token_digest},
        ).fetchone()
        db.execute(text("SELECT set_config('app.invitation_digest', '', true)"))

        if discovered is None:
            record_audit_event(
                db,
                action="invitation.rejected",
                outcome="DENIED",
                actor_account_id=ctx.account_id,
                realm=ctx.realm,
                reason_code="INVITATION_INVALID",
            )
            db.commit()
            raise AppError("INVITATION_INVALID", "not_found", 404)

        org_id: UUID = discovered.org_id
        db.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)})
        # Lock org guard first (C02 Rank 1), then lock invitation under tenant RLS policy.
        db.execute(
            text("SELECT id FROM organizations WHERE id = :o FOR UPDATE"),
            {"o": org_id},
        )
        guard_write(db, ctx, "invitation.accept")
        slot = acquire_idempotency_slot(
            db,
            actor_account_id=ctx.account_id,
            org_id=None,
            branch_id=None,
            operation="invitation.accept",
            raw_key=idempotency_key,
            request_fingerprint=fp,
        )
        if slot.replay_status is not None and slot.replay_body is not None:
            receipt = slot.replay_body
            db.execute(
                text("SELECT set_config('app.org_id',:o,true)"), {"o": receipt["organizationId"]}
            )
            for bid in receipt["branchIds"]:
                if not db.scalar(
                    text("""
                  SELECT 1 FROM memberships m JOIN branch_grants g
                    ON g.membership_id=m.id AND g.org_id=m.org_id
                  JOIN branches b ON b.id=g.branch_id
                  WHERE m.id=:m AND m.account_id=:a AND g.branch_id=:b AND g.role=:r
                    AND m.status='ACTIVE' AND g.status='ACTIVE' AND b.status='ACTIVE'
                """),
                    {
                        "m": receipt["membershipId"],
                        "a": ctx.account_id,
                        "b": bid,
                        "r": receipt["role"],
                    },
                ):
                    raise AppError("INVITATION_INVALID", "not_found", 404)
            require_owner_mfa(ctx.mfa_strength, receipt["role"])
            return (
                AcceptInvitationResponse(
                    organizationId=str(slot.replay_body["organizationId"]),
                    branchIds=[str(b) for b in slot.replay_body["branchIds"]],
                    membershipId=str(slot.replay_body["membershipId"]),
                    role=cast(Role, slot.replay_body["role"]),
                    scopeVersion=int(slot.replay_body["scopeVersion"]),
                ),
                raw_session_token,
            )

        inv = db.execute(
            text(
                """
                SELECT id, org_id, branch_id, role, status, issued_by_membership_id, expires_at,
                       intended_recipient_hint
                FROM invitations
                WHERE id = :id AND org_id = :o AND token_digest = :d
                FOR UPDATE
                """
            ),
            {"id": discovered.id, "o": org_id, "d": token_digest},
        ).fetchone()

        if (
            inv is None
            or inv.status != "PENDING"
            or inv.expires_at <= _utcnow()
            or inv.intended_recipient_hint != str(ctx.account_id)
        ):
            reason = (
                "INVITATION_EXPIRED"
                if inv is not None and inv.expires_at <= _utcnow()
                else "INVITATION_INVALID"
            )
            record_audit_event(
                db,
                action="invitation.rejected",
                outcome="DENIED",
                actor_account_id=ctx.account_id,
                realm=ctx.realm,
                org_id=org_id,
                reason_code=reason,
            )
            db.commit()
            # Uniform 404 INVITATION_INVALID per D18.
            raise AppError("INVITATION_INVALID", "not_found", 404)

        role = cast(Role, inv.role)
        require_owner_mfa(ctx.mfa_strength, role)

        # Recheck inviter still holds active membership if issued by an owner.
        if inv.issued_by_membership_id is not None:
            inviter = db.execute(
                text("SELECT status FROM memberships WHERE id = :m AND org_id = :o FOR SHARE"),
                {"m": inv.issued_by_membership_id, "o": org_id},
            ).fetchone()
            if inviter is None or inviter.status != "ACTIVE":
                record_audit_event(
                    db,
                    action="invitation.rejected",
                    outcome="DENIED",
                    actor_account_id=ctx.account_id,
                    realm=ctx.realm,
                    org_id=org_id,
                    reason_code="INVITER_INACTIVE",
                )
                db.commit()
                raise AppError("INVITATION_INVALID", "not_found", 404)

        updated = db.execute(
            text(
                """
                UPDATE invitations
                SET status = 'ACCEPTED',
                    accepted_by_account_id = :acct,
                    accepted_at = clock_timestamp()
                WHERE id = :id AND status = 'PENDING' AND expires_at > clock_timestamp()
                RETURNING id
                """
            ),
            {"id": inv.id, "acct": ctx.account_id},
        ).fetchone()
        if updated is None:
            raise AppError("INVITATION_INVALID", "not_found", 404)

        db.execute(text("SELECT set_config('app.invitation_digest', '', true)"))

        branch_rows = db.execute(
            text(
                """
                SELECT branch_id FROM invitation_branches
                WHERE org_id = :o AND invitation_id = :inv_id
                """
            ),
            {"o": org_id, "inv_id": inv.id},
        ).fetchall()
        branch_ids = sort_uuids([r.branch_id for r in branch_rows] or [inv.branch_id])

        for bid in branch_ids:
            if not db.scalar(
                text("""
                SELECT 1 FROM branches b WHERE b.org_id=:o AND b.id=:b AND b.status='ACTIVE'
                AND (CAST(:issuer AS uuid) IS NULL OR EXISTS(
                  SELECT 1 FROM branch_grants g JOIN memberships m ON m.id=g.membership_id
                  JOIN accounts a ON a.id=m.account_id WHERE g.org_id=:o AND g.branch_id=:b
                  AND m.id=:issuer AND m.status='ACTIVE' AND a.status='ACTIVE'
                  AND g.role='OWNER' AND g.status='ACTIVE'))
            """),
                {"o": org_id, "b": bid, "issuer": inv.issued_by_membership_id},
            ):
                raise AppError("INVITATION_INVALID", "not_found", 404)
        existing_mem = db.execute(
            text(
                """
                SELECT id, status, revocation_epoch FROM memberships
                WHERE org_id = :o AND account_id = :a
                FOR UPDATE
                """
            ),
            {"o": org_id, "a": ctx.account_id},
        ).fetchone()
        if existing_mem is None:
            mem_id = uuid4()
            mem_epoch = 0
            db.execute(
                text(
                    """
                    INSERT INTO memberships (
                        id, org_id, account_id, status, revocation_epoch, version
                    )
                    VALUES (:m, :o, :a, 'ACTIVE', 0, 1)
                    """
                ),
                {"m": mem_id, "o": org_id, "a": ctx.account_id},
            )
        else:
            mem_id = existing_mem.id
            mem_epoch = int(existing_mem.revocation_epoch)
            if existing_mem.status != "ACTIVE":
                mem_epoch += 1
                db.execute(
                    text(
                        """
                        UPDATE memberships
                        SET status = 'ACTIVE',
                            revocation_epoch = :e,
                            version = version + 1
                        WHERE id = :m AND org_id = :o
                        """
                    ),
                    {"m": mem_id, "o": org_id, "e": mem_epoch},
                )

        for bid in branch_ids:
            existing_role = db.scalar(
                text("""
                SELECT role FROM branch_grants WHERE org_id=:o AND membership_id=:m
                AND branch_id=:b AND status='ACTIVE' FOR UPDATE
            """),
                {"o": org_id, "m": mem_id, "b": bid},
            )
            if existing_role is not None and existing_role != role:
                raise AppError("ROLE_CHANGE_REQUIRES_TRANSFER", "conflict", 409)
            db.execute(
                text(
                    """
                    INSERT INTO branch_grants (id, org_id, branch_id, membership_id, role, status)
                    VALUES (:id, :o, :b, :m, :r, 'ACTIVE')
                    ON CONFLICT (membership_id, branch_id)
                    DO UPDATE SET role = EXCLUDED.role, status = 'ACTIVE'
                    """
                ),
                {"id": uuid4(), "o": org_id, "b": bid, "m": mem_id, "r": role},
            )

        # Rotate session ID on org assignment/switch (S02, D18).
        new_raw_session = generate_opaque_token(32)
        new_scope_version = ctx.scope_version + 1
        new_csrf = csrf_for(new_raw_session, new_scope_version)
        new_session_id = uuid4()
        db.execute(
            text("UPDATE login_sessions SET revoked_at = clock_timestamp() WHERE id = :id"),
            {"id": ctx.session_id},
        )
        db.execute(
            text(
                """
                INSERT INTO login_sessions (
                    id, session_digest, account_id, realm,
                    active_org_id, active_branch_id, scope_version,
                    account_revocation_epoch, membership_revocation_epoch,
                    mfa_strength, mfa_verified_at, csrf_token_digest,
                    last_user_activity_at, idle_expires_at, absolute_expires_at
                ) SELECT
                    :new_id, :new_digest, account_id, realm,
                    :org_id, :branch_id, :scope_version,
                    account_revocation_epoch, :mem_epoch,
                    mfa_strength, mfa_verified_at, :csrf_digest,
                    clock_timestamp(), idle_expires_at, absolute_expires_at
                FROM login_sessions WHERE id = :old_id
                """
            ),
            {
                "new_id": new_session_id,
                "new_digest": sha256_hex(new_raw_session),
                "org_id": org_id,
                "branch_id": branch_ids[0],
                "scope_version": new_scope_version,
                "mem_epoch": mem_epoch,
                "csrf_digest": sha256_hex(new_csrf),
                "old_id": ctx.session_id,
            },
        )

        record_audit_event(
            db,
            action="invitation.accepted",
            outcome="ALLOWED",
            actor_account_id=ctx.account_id,
            realm=ctx.realm,
            org_id=org_id,
            branch_id=branch_ids[0],
            object_type="invitation",
            object_id=str(inv.id),
        )
        resp_body = {
            "organizationId": str(org_id),
            "branchIds": [str(b) for b in branch_ids],
            "membershipId": str(mem_id),
            "role": role,
            "scopeVersion": new_scope_version,
        }
        save_operation_receipt(
            db,
            actor_account_id=ctx.account_id,
            org_id=None,
            branch_id=None,
            operation="invitation.accept",
            slot=slot,
            status_code=200,
            safe_response_body=resp_body,
        )
        db.commit()
        return (
            AcceptInvitationResponse(
                organizationId=str(org_id),
                branchIds=[str(b) for b in branch_ids],
                membershipId=str(mem_id),
                role=role,
                scopeVersion=new_scope_version,
            ),
            new_raw_session,
        )

    return run_with_retry(db, _tx)


def revoke_invitation(
    db: Session,
    ctx: AuthenticatedContext,
    *,
    org_id_raw: str,
    branch_id_raw: str,
    invitation_id_raw: str,
    idempotency_key: str,
) -> RevokeInvitationResponse:
    org_id, branch_id, _ = require_branch_role(
        db,
        ctx,
        org_id_raw=org_id_raw,
        branch_id_raw=branch_id_raw,
        allowed_roles=("OWNER",),
        action="invitation.revoke",
    )
    try:
        invitation_id = UUID(invitation_id_raw)
    except ValueError as exc:
        raise AppError("NOT_FOUND", "not_found", 404) from exc

    fp = compute_fingerprint(
        method="POST",
        operation="invitation.revoke",
        resource_id=f"{org_id}:{branch_id}:{invitation_id}",
        body={},
    )

    def _tx() -> RevokeInvitationResponse:
        guard_write(db, ctx, "invitation.revoke", org_id, branch_id)
        slot = acquire_idempotency_slot(
            db,
            actor_account_id=ctx.account_id,
            org_id=org_id,
            branch_id=branch_id,
            operation="invitation.revoke",
            raw_key=idempotency_key,
            request_fingerprint=fp,
        )
        if slot.replay_status is not None:
            return RevokeInvitationResponse(invitationId=str(invitation_id), status="REVOKED")

        db.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)})
        row = db.execute(
            text(
                """
                SELECT id, status FROM invitations
                WHERE id = :id AND org_id = :o AND branch_id = :b
                FOR UPDATE
                """
            ),
            {"id": invitation_id, "o": org_id, "b": branch_id},
        ).fetchone()
        if row is None:
            raise AppError("NOT_FOUND", "not_found", 404)
        if row.status != "PENDING":
            raise AppError("INVITATION_NOT_PENDING", "conflict", 409)

        db.execute(
            text("UPDATE invitations SET status = 'REVOKED' WHERE id = :id AND org_id = :o"),
            {"id": invitation_id, "o": org_id},
        )
        record_audit_event(
            db,
            action="invitation.revoked",
            outcome="ALLOWED",
            actor_account_id=ctx.account_id,
            realm=ctx.realm,
            org_id=org_id,
            branch_id=branch_id,
            object_type="invitation",
            object_id=str(invitation_id),
        )
        save_operation_receipt(
            db,
            actor_account_id=ctx.account_id,
            org_id=org_id,
            branch_id=branch_id,
            operation="invitation.revoke",
            slot=slot,
            status_code=200,
            safe_response_body={"invitationId": str(invitation_id), "status": "REVOKED"},
        )
        db.commit()
        return RevokeInvitationResponse(invitationId=str(invitation_id), status="REVOKED")

    return run_with_retry(db, _tx)


def revoke_member(
    db: Session,
    ctx: AuthenticatedContext,
    *,
    org_id_raw: str,
    branch_id_raw: str,
    membership_id_raw: str,
    body: RevokeMemberRequest,
    self_leave: bool = False,
    idempotency_key: str,
) -> RevokeMemberResponse:
    """Revoke branch grant or full org membership with exclusive org last-owner guard (S01)."""
    org_id, branch_id, _ = require_branch_role(
        db,
        ctx,
        org_id_raw=org_id_raw,
        branch_id_raw=branch_id_raw,
        allowed_roles=("OWNER", "RECEPTION", "DOCTOR") if self_leave else ("OWNER",),
        action="member.revoke",
    )
    try:
        target_membership_id = UUID(membership_id_raw)
    except ValueError as exc:
        raise AppError("NOT_FOUND", "not_found", 404) from exc

    fp = compute_fingerprint(
        method="POST",
        operation="member.revoke",
        resource_id=f"{org_id}:{branch_id}:{target_membership_id}",
        body=body.model_dump(mode="json"),
    )

    def _tx() -> RevokeMemberResponse:
        apply_tx_timeouts(db)
        if self_leave:
            if (
                body.scope != "BRANCH"
                or ctx.active_org_id != org_id
                or ctx.active_branch_id != branch_id
            ):
                raise AppError("NOT_FOUND", "not_found", 404)
            db.execute(text("SELECT set_config('app.org_id',:o,true)"), {"o": str(org_id)})
            db.execute(text("SELECT id FROM organizations WHERE id=:o FOR UPDATE"), {"o": org_id})
            guard_write(db, ctx, "member.leave")
        else:
            guard_write(db, ctx, "member.revoke", org_id, branch_id)
        slot = acquire_idempotency_slot(
            db,
            actor_account_id=ctx.account_id,
            org_id=org_id,
            branch_id=branch_id,
            operation="member.revoke",
            raw_key=idempotency_key,
            request_fingerprint=fp,
        )
        if slot.replay_status is not None and slot.replay_body is not None:
            return RevokeMemberResponse(
                membershipId=str(slot.replay_body["membershipId"]),
                version=int(slot.replay_body["version"]),
                status=cast(Any, slot.replay_body["status"]),
                revokedBranchIds=[str(b) for b in slot.replay_body["revokedBranchIds"]],
            )

        db.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)})
        # C02 Rank 1: exclusive organization guard serializes concurrent last-owner changes!
        db.execute(
            text("SELECT id FROM organizations WHERE id = :o FOR UPDATE"),
            {"o": org_id},
        )

        target = db.execute(
            text(
                """
                SELECT id, account_id, status, version, revocation_epoch
                FROM memberships
                WHERE id = :m AND org_id = :o
                FOR UPDATE
                """
            ),
            {"m": target_membership_id, "o": org_id},
        ).fetchone()
        if target is None or (self_leave and target.account_id != ctx.account_id):
            raise AppError("NOT_FOUND", "not_found", 404)
        if body.scope == "BRANCH" and not db.scalar(
            text("""SELECT 1 FROM branch_grants WHERE org_id=:o AND membership_id=:m
                  AND branch_id=:b AND status='ACTIVE'"""),
            {"o": org_id, "m": target_membership_id, "b": branch_id},
        ):
            raise AppError("NOT_FOUND", "not_found", 404)
        if int(target.version) != body.expectedVersion:
            raise AppError("VERSION_CONFLICT", "conflict", 409)

        if body.scope == "ORGANIZATION" and db.scalar(
            text("""
            SELECT 1 FROM branch_grants g WHERE g.org_id=:o AND g.membership_id=:m
            AND g.status='ACTIVE' AND NOT EXISTS (
                SELECT 1 FROM memberships m JOIN branch_grants actor
                    ON actor.membership_id=m.id AND actor.org_id=m.org_id
                WHERE m.account_id=:a AND m.status='ACTIVE' AND m.org_id=:o
                  AND actor.branch_id=g.branch_id AND actor.role='OWNER'
                  AND actor.status='ACTIVE')
        """),
            {"o": org_id, "m": target_membership_id, "a": ctx.account_id},
        ):
            raise AppError("FORBIDDEN_CAPABILITY", "authorization", 403)
        # Check if target holds any active OWNER grant in this org.
        owner_grants = db.execute(
            text(
                """
                SELECT branch_id FROM branch_grants
                WHERE org_id = :o AND membership_id = :m
                  AND role = 'OWNER' AND status = 'ACTIVE'
                """
            ),
            {"o": org_id, "m": target_membership_id},
        ).fetchall()
        affects_owner = bool(owner_grants) and (
            body.scope == "ORGANIZATION" or any(r.branch_id == branch_id for r in owner_grants)
        )

        if affects_owner:
            _require_step_up(ctx)
            # Recount distinct active OWNER memberships with ACTIVE accounts excluding target.
            remaining_owners = db.execute(
                text(
                    """
                    SELECT count(DISTINCT m.id)
                    FROM memberships m
                    JOIN accounts a ON a.id = m.account_id
                    JOIN branch_grants bg
                      ON bg.membership_id = m.id AND bg.org_id = m.org_id
                    WHERE m.org_id = :o
                      AND m.status = 'ACTIVE'
                      AND a.status = 'ACTIVE'
                      AND bg.role = 'OWNER'
                      AND bg.status = 'ACTIVE'
                      AND (m.id <> :target_m OR (:partial AND bg.branch_id<>:branch))
                      AND EXISTS (SELECT 1 FROM branches active_branch
                          WHERE active_branch.id=bg.branch_id AND active_branch.status='ACTIVE')
                    """
                ),
                {
                    "o": org_id,
                    "target_m": target_membership_id,
                    "partial": body.scope == "BRANCH",
                    "branch": branch_id,
                },
            ).scalar_one()
            if int(remaining_owners) < 1:
                record_audit_event(
                    db,
                    action="member.revoke",
                    outcome="DENIED",
                    actor_account_id=ctx.account_id,
                    realm=ctx.realm,
                    org_id=org_id,
                    branch_id=branch_id,
                    object_type="membership",
                    object_id=str(target_membership_id),
                    reason_code="LAST_OWNER_PROTECTED",
                )
                db.commit()
                raise AppError("LAST_OWNER_PROTECTED", "conflict", 409)

        new_version = int(target.version) + 1
        new_epoch = int(target.revocation_epoch) + 1
        revoked_branches: list[UUID] = []

        if body.scope == "ORGANIZATION":
            grant_rows = db.execute(
                text(
                    """
                    UPDATE branch_grants
                    SET status = 'REVOKED'
                    WHERE org_id = :o AND membership_id = :m AND status = 'ACTIVE'
                    RETURNING branch_id
                    """
                ),
                {"o": org_id, "m": target_membership_id},
            ).fetchall()
            revoked_branches = [r.branch_id for r in grant_rows]
            new_status = "REVOKED"
            db.execute(
                text(
                    """
                    UPDATE memberships
                    SET status = 'REVOKED', version = :v, revocation_epoch = :e
                    WHERE id = :m AND org_id = :o
                    """
                ),
                {"m": target_membership_id, "o": org_id, "v": new_version, "e": new_epoch},
            )
            # S01: Revoke unused pending invitations issued by revoked member.
            db.execute(
                text(
                    """
                    UPDATE invitations
                    SET status = 'REVOKED'
                    WHERE org_id = :o AND issued_by_membership_id = :m AND status = 'PENDING'
                    """
                ),
                {"o": org_id, "m": target_membership_id},
            )
        else:
            row = db.execute(
                text(
                    """
                    UPDATE branch_grants
                    SET status = 'REVOKED'
                    WHERE org_id = :o AND membership_id = :m
                      AND branch_id = :b AND status = 'ACTIVE'
                    RETURNING branch_id
                    """
                ),
                {"o": org_id, "m": target_membership_id, "b": branch_id},
            ).fetchone()
            if row is not None:
                revoked_branches = [row.branch_id]
            new_status = str(target.status)
            db.execute(
                text(
                    """
                    UPDATE memberships
                    SET version = :v, revocation_epoch = :e
                    WHERE id = :m AND org_id = :o
                    """
                ),
                {"m": target_membership_id, "o": org_id, "v": new_version, "e": new_epoch},
            )

        # Immediately revoke active sessions belonging to target account in this org.
        db.execute(
            text(
                """
                UPDATE login_sessions
                SET revoked_at = clock_timestamp()
                WHERE account_id = :a AND active_org_id = :o AND revoked_at IS NULL
                """
            ),
            {"a": target.account_id, "o": org_id},
        )

        record_audit_event(
            db,
            action="membership.revoked" if body.scope == "ORGANIZATION" else "branch_grant.revoked",
            outcome="ALLOWED",
            actor_account_id=ctx.account_id,
            realm=ctx.realm,
            org_id=org_id,
            branch_id=branch_id,
            object_type="membership",
            object_id=str(target_membership_id),
        )
        resp_body = {
            "membershipId": str(target_membership_id),
            "version": new_version,
            "status": new_status,
            "revokedBranchIds": [str(b) for b in revoked_branches],
        }
        save_operation_receipt(
            db,
            actor_account_id=ctx.account_id,
            org_id=org_id,
            branch_id=branch_id,
            operation="member.revoke",
            slot=slot,
            status_code=200,
            safe_response_body=resp_body,
        )
        db.commit()
        return RevokeMemberResponse(
            membershipId=str(target_membership_id),
            version=new_version,
            status=cast(Any, new_status),
            revokedBranchIds=[str(b) for b in revoked_branches],
        )

    return run_with_retry(db, _tx)
