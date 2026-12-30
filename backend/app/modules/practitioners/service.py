"""M1-02 services for practitioner verification and local branch engagements (P02, S03)."""

from typing import Literal, cast
from uuid import UUID, uuid4

from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.infrastructure.db_guards import guard_write, run_with_retry, sort_uuids
from app.modules.identity.provisioning_service import _require_platform_operator
from app.modules.identity.service import AuthenticatedContext, require_branch_role
from app.modules.operations.audit import record_audit_event
from app.modules.operations.idempotency import (
    acquire_idempotency_slot,
    compute_fingerprint,
    save_operation_receipt,
)
from app.modules.practitioners.schemas import (
    BookingMode,
    CreateEngagementRequest,
    CreatePractitionerRequest,
    EngagementResponse,
    PractitionerResponse,
    VerificationStatus,
    VerifyPractitionerRequest,
)


def create_practitioner(
    db: Session,
    ctx: AuthenticatedContext,
    *,
    org_id_raw: str,
    branch_id_raw: str,
    body: CreatePractitionerRequest,
    idempotency_key: str,
) -> PractitionerResponse:
    org_id, branch_id, _ = require_branch_role(
        db,
        ctx,
        org_id_raw=org_id_raw,
        branch_id_raw=branch_id_raw,
        allowed_roles=("OWNER",),
        action="practitioner.create",
    )
    fp = compute_fingerprint(
        method="POST",
        operation="practitioner.create",
        resource_id=f"{org_id}:{branch_id}",
        body=body.model_dump(mode="json"),
    )

    def _tx() -> PractitionerResponse:
        guard_write(db, ctx, "practitioner.create", org_id, branch_id)
        slot = acquire_idempotency_slot(
            db,
            actor_account_id=ctx.account_id,
            org_id=org_id,
            branch_id=branch_id,
            operation="practitioner.create",
            raw_key=idempotency_key,
            request_fingerprint=fp,
        )
        if slot.replay_status is not None and slot.replay_body is not None:
            return PractitionerResponse(**slot.replay_body)

        prac_id = uuid4()
        try:
            with db.begin_nested():
                db.execute(
                    text(
                        """
                        INSERT INTO practitioners (
                            id, display_name, registration_authority,
                            registration_number, verification_status, version
                        ) VALUES (:id, :name, :auth, :num, 'PENDING', 1)
                        """
                    ),
                    {
                        "id": prac_id,
                        "name": body.displayName,
                        "auth": body.registrationAuthority.strip(),
                        "num": body.registrationNumber.strip(),
                    },
                )
        except IntegrityError as exc:
            raise AppError("PRACTITIONER_EXISTS", "conflict", 409) from exc

        record_audit_event(
            db,
            action="practitioner.created",
            outcome="ALLOWED",
            actor_account_id=ctx.account_id,
            realm=ctx.realm,
            org_id=org_id,
            branch_id=branch_id,
            object_type="practitioner",
            object_id=str(prac_id),
        )
        resp = PractitionerResponse(
            practitionerId=str(prac_id),
            displayName=body.displayName,
            registrationAuthority=body.registrationAuthority.strip(),
            registrationNumber=body.registrationNumber.strip(),
            verificationStatus="PENDING",
            linkedAccountId=None,
            version=1,
        )
        save_operation_receipt(
            db,
            actor_account_id=ctx.account_id,
            org_id=org_id,
            branch_id=branch_id,
            operation="practitioner.create",
            slot=slot,
            status_code=201,
            safe_response_body=resp.model_dump(mode="json"),
        )
        db.commit()
        return resp

    return run_with_retry(db, _tx)


def verify_practitioner(
    db: Session,
    ctx: AuthenticatedContext,
    *,
    practitioner_id_raw: str,
    body: VerifyPractitionerRequest,
    idempotency_key: str,
) -> PractitionerResponse:
    _require_platform_operator(db, ctx)
    try:
        prac_id = UUID(practitioner_id_raw)
    except ValueError as exc:
        raise AppError("NOT_FOUND", "not_found", 404) from exc

    linked_acct: UUID | None = None
    if body.linkedAccountId is not None:
        try:
            linked_acct = UUID(body.linkedAccountId)
        except ValueError as exc:
            raise AppError("VALIDATION_ERROR", "validation", 422) from exc

    fp = compute_fingerprint(
        method="POST",
        operation="practitioner.verify",
        resource_id=str(prac_id),
        body=body.model_dump(mode="json"),
    )

    def _tx() -> PractitionerResponse:
        guard_write(db, ctx, "practitioner.verify")
        slot = acquire_idempotency_slot(
            db,
            actor_account_id=ctx.account_id,
            org_id=None,
            branch_id=None,
            operation="practitioner.verify",
            raw_key=idempotency_key,
            request_fingerprint=fp,
        )
        if slot.replay_status is not None and slot.replay_body is not None:
            return PractitionerResponse(**slot.replay_body)

        row = db.execute(
            text(
                """
                SELECT id, display_name, registration_authority, registration_number,
                       verification_status, linked_account_id, version
                FROM practitioners
                WHERE id = :id
                FOR UPDATE
                """
            ),
            {"id": prac_id},
        ).fetchone()
        if row is None:
            raise AppError("NOT_FOUND", "not_found", 404)
        if int(row.version) != body.expectedVersion:
            raise AppError("VERSION_CONFLICT", "conflict", 409)

        new_version = int(row.version) + 1
        final_acct = linked_acct if body.linkedAccountId is not None else row.linked_account_id
        try:
            with db.begin_nested():
                db.execute(
                    text(
                        """
                        UPDATE practitioners
                        SET verification_status = :status,
                            linked_account_id = :acct,
                            version = :v
                        WHERE id = :id
                        """
                    ),
                    {
                        "id": prac_id,
                        "status": body.status,
                        "acct": final_acct,
                        "v": new_version,
                    },
                )
        except IntegrityError as exc:
            raise AppError("ACCOUNT_ALREADY_LINKED", "conflict", 409) from exc

        record_audit_event(
            db,
            action=f"practitioner.{body.status.lower()}",
            outcome="ALLOWED",
            actor_account_id=ctx.account_id,
            realm=ctx.realm,
            object_type="practitioner",
            object_id=str(prac_id),
        )
        resp = PractitionerResponse(
            practitionerId=str(prac_id),
            displayName=str(row.display_name),
            registrationAuthority=str(row.registration_authority),
            registrationNumber=str(row.registration_number),
            verificationStatus=cast(VerificationStatus, body.status),
            linkedAccountId=str(final_acct) if final_acct else None,
            version=new_version,
        )
        save_operation_receipt(
            db,
            actor_account_id=ctx.account_id,
            org_id=None,
            branch_id=None,
            operation="practitioner.verify",
            slot=slot,
            status_code=200,
            safe_response_body=resp.model_dump(mode="json"),
        )
        db.commit()
        return resp

    return run_with_retry(db, _tx)


def create_engagement(
    db: Session,
    ctx: AuthenticatedContext,
    *,
    org_id_raw: str,
    branch_id_raw: str,
    body: CreateEngagementRequest,
    idempotency_key: str,
) -> EngagementResponse:
    org_id, branch_id, _ = require_branch_role(
        db,
        ctx,
        org_id_raw=org_id_raw,
        branch_id_raw=branch_id_raw,
        allowed_roles=("OWNER",),
        action="engagement.create",
    )
    target_branches: list[UUID] = []
    for raw_b in body.branchIds:
        _, tb, _ = require_branch_role(
            db,
            ctx,
            org_id_raw=str(org_id),
            branch_id_raw=raw_b,
            allowed_roles=("OWNER",),
            action="engagement.create",
        )
        target_branches.append(tb)
    target_branches = sort_uuids(target_branches)

    try:
        prac_id = UUID(body.practitionerId)
    except ValueError as exc:
        raise AppError("NOT_FOUND", "not_found", 404) from exc

    fp = compute_fingerprint(
        method="POST",
        operation="engagement.create",
        resource_id=f"{org_id}:{branch_id}",
        body={
            "practitionerId": str(prac_id),
            "feePaise": body.feePaise,
            "defaultMode": body.defaultMode,
            "branchIds": [str(b) for b in target_branches],
        },
    )

    def _tx() -> EngagementResponse:
        guard_write(db, ctx, "engagement.create", org_id, branch_id, target_branches)
        slot = acquire_idempotency_slot(
            db,
            actor_account_id=ctx.account_id,
            org_id=org_id,
            branch_id=branch_id,
            operation="engagement.create",
            raw_key=idempotency_key,
            request_fingerprint=fp,
        )
        if slot.replay_status is not None and slot.replay_body is not None:
            return EngagementResponse(**slot.replay_body)

        # C02 Rank 3: lock global practitioner guard shared before creating local engagement.
        prac = db.execute(
            text(
                "SELECT id, display_name, verification_status "
                "FROM practitioners WHERE id = :id FOR SHARE"
            ),
            {"id": prac_id},
        ).fetchone()
        if prac is None:
            raise AppError("NOT_FOUND", "not_found", 404)
        if prac.verification_status != "VERIFIED":
            raise AppError("PRACTITIONER_NOT_VERIFIED", "conflict", 409)

        db.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)})
        eng_id = uuid4()
        try:
            with db.begin_nested():
                db.execute(
                    text(
                        """
                        INSERT INTO practitioner_engagements (
                            id, org_id, practitioner_id, fee_paise, default_mode, status, version
                        ) VALUES (:id, :o, :p, :fee, :mode, 'ACTIVE', 1)
                        """
                    ),
                    {
                        "id": eng_id,
                        "o": org_id,
                        "p": prac_id,
                        "fee": body.feePaise,
                        "mode": body.defaultMode,
                    },
                )
        except IntegrityError as exc:
            raise AppError("ENGAGEMENT_EXISTS", "conflict", 409) from exc

        for tb in target_branches:
            db.execute(
                text(
                    """
                    INSERT INTO engagement_branch_assignments (id, org_id, engagement_id, branch_id)
                    VALUES (:id, :o, :e, :b)
                    """
                ),
                {"id": uuid4(), "o": org_id, "e": eng_id, "b": tb},
            )

        record_audit_event(
            db,
            action="engagement.created",
            outcome="ALLOWED",
            actor_account_id=ctx.account_id,
            realm=ctx.realm,
            org_id=org_id,
            branch_id=branch_id,
            object_type="engagement",
            object_id=str(eng_id),
        )
        resp = EngagementResponse(
            engagementId=str(eng_id),
            orgId=str(org_id),
            practitionerId=str(prac_id),
            displayName=str(prac.display_name),
            defaultMode=body.defaultMode,
            status="ACTIVE",
            branchIds=[str(b) for b in target_branches],
            feePaise=body.feePaise,
            version=1,
        )
        save_operation_receipt(
            db,
            actor_account_id=ctx.account_id,
            org_id=org_id,
            branch_id=branch_id,
            operation="engagement.create",
            slot=slot,
            status_code=201,
            safe_response_body=resp.model_dump(mode="json"),
        )
        db.commit()
        return resp

    return run_with_retry(db, _tx)


def list_branch_engagements(
    db: Session,
    ctx: AuthenticatedContext,
    *,
    org_id_raw: str,
    branch_id_raw: str,
) -> list[EngagementResponse]:
    org_id, branch_id, role = require_branch_role(
        db,
        ctx,
        org_id_raw=org_id_raw,
        branch_id_raw=branch_id_raw,
        allowed_roles=("OWNER", "RECEPTION", "DOCTOR"),
        action="engagement.list",
    )
    db.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)})
    rows = db.execute(
        text(
            """
            SELECT e.id, e.org_id, e.practitioner_id, p.display_name,
                   e.default_mode, e.status, e.fee_paise, e.version
            FROM practitioner_engagements e
            JOIN engagement_branch_assignments eba
              ON eba.engagement_id = e.id AND eba.org_id = e.org_id
            JOIN practitioners p ON p.id = e.practitioner_id
            WHERE e.org_id = :o AND eba.branch_id = :b AND e.status = 'ACTIVE'
              AND (:all_staff OR (p.linked_account_id=:actor AND p.verification_status='VERIFIED'))
            ORDER BY p.display_name
            """
        ),
        {"o": org_id, "b": branch_id, "all_staff": role != "DOCTOR", "actor": ctx.account_id},
    ).fetchall()
    include_fee = role in ("OWNER", "RECEPTION")  # S03: Doctor responses exclude fees.
    return [
        EngagementResponse(
            engagementId=str(r.id),
            orgId=str(r.org_id),
            practitionerId=str(r.practitioner_id),
            displayName=str(r.display_name),
            defaultMode=cast(BookingMode, r.default_mode),
            status=cast(Literal["ACTIVE", "INACTIVE"], r.status),
            branchIds=[str(branch_id)],
            feePaise=int(r.fee_paise) if include_fee else None,
            version=int(r.version),
        )
        for r in rows
    ]
