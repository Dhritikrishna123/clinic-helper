"""M1-04 patient registration, lookup, and disambiguation service (P03, A05, S05, T21)."""

import hmac
import re
from uuid import UUID, uuid4

from sqlalchemy import text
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
from app.modules.patients.schemas import (
    CreatePatientRequest,
    PatientCandidate,
    PatientResponse,
    PatientSearchResponse,
)

MAX_SEARCH_RESULTS = 20


def normalize_phone(raw: str | None) -> str | None:
    if raw is None:
        return None
    digits = re.sub(r"\D", "", raw)
    if not digits:
        return None
    # Strip India +91 country code prefix (D06) for consistent family-phone lookup.
    if len(digits) == 12 and digits.startswith("91"):
        digits = digits[2:]
    if len(digits) < 7 or len(digits) > 15:
        raise AppError("VALIDATION_ERROR", "validation", 422)
    return digits


def mask_phone(normalized: str | None) -> str | None:
    if not normalized:
        return None
    tail = normalized[-4:] if len(normalized) >= 4 else normalized
    return f"••••{tail}"


def create_patient(
    db: Session,
    ctx: AuthenticatedContext,
    *,
    org_id_raw: str,
    branch_id_raw: str,
    body: CreatePatientRequest,
    idempotency_key: str,
) -> PatientResponse:
    """Register a local branch-scoped patient; never deduplicate or merge by phone (A05)."""
    org_id, branch_id, _ = require_branch_role(
        db,
        ctx,
        org_id_raw=org_id_raw,
        branch_id_raw=branch_id_raw,
        allowed_roles=("OWNER", "RECEPTION"),
        action="patient.create",
    )
    if (ctx.active_org_id, ctx.active_branch_id) != (org_id, branch_id):
        raise AppError("NOT_FOUND", "not_found", 404)
    phone_norm = normalize_phone(body.phone)
    reason = body.noPhoneReason.strip() if body.noPhoneReason else None
    if not body.displayName.strip() or bool(phone_norm) == bool(reason):
        raise AppError("VALIDATION_ERROR", "validation", 422)

    fp = compute_fingerprint(
        method="POST",
        operation="patient.create",
        resource_id=f"{org_id}:{branch_id}",
        body=body.model_dump(mode="json"),
    )

    def _tx() -> PatientResponse:
        guard_write(db, ctx, "patient.create", org_id, branch_id)
        slot = acquire_idempotency_slot(
            db,
            actor_account_id=ctx.account_id,
            org_id=org_id,
            branch_id=branch_id,
            operation="patient.create",
            raw_key=idempotency_key,
            request_fingerprint=fp,
        )
        if slot.replay_status is not None and slot.replay_body is not None:
            row = db.execute(
                text("""
               SELECT id, local_ref,display_name,phone_normalized,no_phone_reason,birth_year,version
               FROM patients WHERE id=:id AND org_id=:o AND branch_id=:b
            """),
                {"id": slot.replay_body["patientId"], "o": org_id, "b": branch_id},
            ).one_or_none()
            if not row:
                raise AppError("NOT_FOUND", "not_found", 404)
            record_audit_event(
                db,
                action="patient.replayed",
                outcome="ALLOWED",
                actor_account_id=ctx.account_id,
                realm=ctx.realm,
                org_id=org_id,
                branch_id=branch_id,
                object_type="patient",
                object_id=str(row.id),
            )
            response = PatientResponse(
                patientId=str(row.id),
                localRef=row.local_ref,
                displayName=row.display_name,
                phoneMasked=mask_phone(row.phone_normalized),
                noPhoneReason=row.no_phone_reason,
                birthYear=row.birth_year,
                version=row.version,
            )
            db.commit()
            return response

        patient_id = uuid4()
        local_ref = f"PT-{patient_id.hex[:8].upper()}"
        db.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)})
        db.execute(
            text(
                """
                INSERT INTO patients (
                    id, org_id, branch_id, local_ref, display_name,
                    phone_normalized, no_phone_reason, birth_year, version
                ) VALUES (
                    :id, :o, :b, :ref, :name,
                    :phone, :reason, :by, 1
                )
                """
            ),
            {
                "id": patient_id,
                "o": org_id,
                "b": branch_id,
                "ref": local_ref,
                "name": body.displayName.strip(),
                "phone": phone_norm,
                "reason": reason,
                "by": body.birthYear,
            },
        )
        # O01 / T21: Audit opaque ID only — never name, phone, or search text.
        record_audit_event(
            db,
            action="patient.created",
            outcome="ALLOWED",
            actor_account_id=ctx.account_id,
            realm=ctx.realm,
            org_id=org_id,
            branch_id=branch_id,
            object_type="patient",
            object_id=str(patient_id),
        )
        resp = PatientResponse(
            patientId=str(patient_id),
            localRef=local_ref,
            displayName=body.displayName.strip(),
            phoneMasked=mask_phone(phone_norm),
            noPhoneReason=reason,
            birthYear=body.birthYear,
            version=1,
        )
        save_operation_receipt(
            db,
            actor_account_id=ctx.account_id,
            org_id=org_id,
            branch_id=branch_id,
            operation="patient.create",
            slot=slot,
            status_code=201,
            safe_response_body={"patientId": str(patient_id)},
        )
        db.execute(
            text("""
            INSERT INTO operation_outbox
              (id,org_id,branch_id,aggregate_id,aggregate_version,event_type)
            VALUES (:id,:o,:b,:p,1,'patient.created')
        """),
            {"id": uuid4(), "o": org_id, "b": branch_id, "p": patient_id},
        )
        db.commit()
        return resp

    return run_with_retry(db, _tx)


def search_patients(
    db: Session,
    ctx: AuthenticatedContext,
    *,
    org_id_raw: str,
    branch_id_raw: str,
    raw_query: str,
    cursor: str | None = None,
) -> PatientSearchResponse:
    """Bounded branch-local lookup with masked phone and wildcard protection (S05, T13, T21)."""
    org_id, branch_id, _ = require_branch_role(
        db,
        ctx,
        org_id_raw=org_id_raw,
        branch_id_raw=branch_id_raw,
        allowed_roles=("OWNER", "RECEPTION"),
        action="patient.search",
    )
    cleaned = raw_query.strip()

    db.execute(text("SELECT set_config('app.window_actor',:a,true)"), {"a": str(ctx.account_id)})
    window = db.execute(
        text("""
        INSERT INTO request_windows(actor,action,started,used)
        VALUES (:a,'patient.search',clock_timestamp(),1)
        ON CONFLICT(actor,action) DO UPDATE SET
          used=CASE WHEN request_windows.started<=clock_timestamp()-interval '1 minute'
                    THEN 1 ELSE request_windows.used+1 END,
          started=CASE WHEN request_windows.started<=clock_timestamp()-interval '1 minute'
                       THEN clock_timestamp() ELSE request_windows.started END
        RETURNING used, cursor_secret
    """),
        {"a": ctx.account_id},
    ).one()
    if window.used > 30:
        raise AppError("RATE_LIMITED", "rate_limited", 429)

    def encode_cursor(key: UUID) -> str:
        message = f"{ctx.account_id}:{org_id}:{branch_id}:{key}:{cleaned}".encode()
        return f"{key.hex}." + hmac.digest(window.cursor_secret.bytes, message, "sha256").hex()

    after = None
    if cursor is not None:
        try:
            after = UUID(cursor.split(".")[0])
        except ValueError as exc:
            raise AppError("INVALID_CURSOR", "validation", 422) from exc
        if not hmac.compare_digest(cursor.encode(), encode_cursor(after).encode()):
            raise AppError("INVALID_CURSOR", "validation", 422)
    if len(cleaned) < 2 or set(cleaned).issubset({"%", "_", "*", " "}):
        raise AppError("VALIDATION_ERROR", "validation", 422)

    escaped = cleaned.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
    digits = re.sub(r"\D", "", cleaned)

    db.execute(text("SELECT set_config('app.org_id', :o, true)"), {"o": str(org_id)})
    # O01 / T21: Audit search action without raw query text.
    record_audit_event(
        db,
        action="patient.searched",
        outcome="ALLOWED",
        actor_account_id=ctx.account_id,
        realm=ctx.realm,
        org_id=org_id,
        branch_id=branch_id,
    )
    phone = (
        normalize_phone(digits)
        if len(digits) >= 7 and not cleaned.upper().startswith("PT-")
        else None
    )
    rows = db.execute(
        text("""
        SELECT id,local_ref,display_name,phone_normalized,birth_year
        FROM patients WHERE org_id=:o AND branch_id=:b
        AND (CAST(:after AS uuid) IS NULL OR id > CAST(:after AS uuid))
        AND ((CAST(:digits AS text) IS NOT NULL AND phone_normalized=:digits)
          OR (CAST(:digits AS text) IS NULL AND
              (local_ref=upper(:exact) OR display_name ILIKE :pattern)))
        ORDER BY id LIMIT :lim
    """),
        {
            "o": org_id,
            "b": branch_id,
            "digits": phone,
            "exact": cleaned,
            "pattern": f"%{escaped}%",
            "lim": MAX_SEARCH_RESULTS + 1,
            "after": after,
        },
    ).fetchall()
    db.commit()

    truncated = len(rows) > MAX_SEARCH_RESULTS
    candidates = [
        PatientCandidate(
            patientId=str(r.id),
            localRef=str(r.local_ref),
            displayName=str(r.display_name),
            phoneMasked=mask_phone(r.phone_normalized),
            birthYear=int(r.birth_year) if r.birth_year is not None else None,
        )
        for r in rows[:MAX_SEARCH_RESULTS]
    ]
    return PatientSearchResponse(
        candidates=candidates,
        truncated=truncated,
        nextCursor=encode_cursor(rows[MAX_SEARCH_RESULTS - 1].id) if truncated else None,
    )
