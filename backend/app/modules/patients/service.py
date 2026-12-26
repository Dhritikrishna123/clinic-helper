"""M1-04 patient registration, lookup, and disambiguation service (P03, A05, S05, T21)."""

import re
from uuid import uuid4

from sqlalchemy import text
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
    phone_norm = normalize_phone(body.phone)
    reason = body.noPhoneReason.strip() if body.noPhoneReason else None
    if phone_norm is None and not reason:
        raise AppError("VALIDATION_ERROR", "validation", 422)

    fp = compute_fingerprint(
        method="POST",
        operation="patient.create",
        resource_id=f"{org_id}:{branch_id}",
        body=body.model_dump(mode="json"),
    )

    def _tx() -> PatientResponse:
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
            return PatientResponse(**slot.replay_body)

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
            safe_response_body=resp.model_dump(mode="json"),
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
    if digits and len(digits) >= 7:
        normalized_digits = normalize_phone(digits)
        rows = db.execute(
            text(
                """
                SELECT id, local_ref, display_name, phone_normalized, birth_year
                FROM patients
                WHERE org_id = :o AND branch_id = :b
                  AND phone_normalized = :digits
                ORDER BY display_name, local_ref
                LIMIT :lim
                """
            ),
            {
                "o": org_id,
                "b": branch_id,
                "digits": normalized_digits,
                "lim": MAX_SEARCH_RESULTS + 1,
            },
        ).fetchall()
    else:
        rows = db.execute(
            text(
                """
                SELECT id, local_ref, display_name, phone_normalized, birth_year
                FROM patients
                WHERE org_id = :o AND branch_id = :b
                  AND (
                      local_ref = upper(:exact)
                      OR display_name ILIKE :pattern ESCAPE '\\'
                  )
                ORDER BY display_name, local_ref
                LIMIT :lim
                """
            ),
            {
                "o": org_id,
                "b": branch_id,
                "exact": cleaned,
                "pattern": f"%{escaped}%",
                "lim": MAX_SEARCH_RESULTS + 1,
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
    return PatientSearchResponse(candidates=candidates, truncated=truncated)
