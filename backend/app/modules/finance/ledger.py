"""A14. Appointment row is the serialization point for all postings and releases."""

import json
import re
from datetime import date, datetime
from typing import Literal
from uuid import UUID

from pydantic import Field
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.identity.schemas import StrictModel

from .policy import Method, Params, Policy, conflict, settings


class Command(StrictModel):
    action: Literal[
        "COLLECT", "REQUEST", "APPROVE", "REJECT", "CLAIM", "REVERSE", "UNCERTAIN", "RESUME"
    ]
    expectedVersion: int = Field(strict=True, ge=0)
    appointmentVersion: int = Field(strict=True, ge=1)
    amountPaise: int = Field(strict=True, gt=0, le=2147483647)
    method: Method | None = None
    verified: bool = Field(False, strict=True)
    reason: str | None = Field(None, max_length=160)
    reference: str | None = Field(None, pattern=r"^[A-Za-z0-9-]{6,64}$")
    claimId: UUID | None = None


class PaymentVisit(StrictModel):
    appointmentId: UUID
    displayName: str
    localRef: str
    practitioner: str
    status: str
    feePaise: int
    state: str
    version: int
    appointmentVersion: int
    timing: str
    methods: list[Method]
    canRequest: bool
    canApprove: bool
    allowAlternate: bool
    method: Method | None
    receipt: UUID | None
    collectedAt: datetime | None
    serviceDay: date
    reason: str | None
    claimId: UUID | None
    refundReceipt: UUID | None


class Visits(StrictModel):
    items: list[PaymentVisit]


STATES = {
    "COLLECT": "PAID",
    "REQUEST": "REQUESTED",
    "APPROVE": "APPROVED",
    "REJECT": "PAID",
    "CLAIM": "RETURNING",
    "UNCERTAIN": "REVIEW",
    "RESUME": "RETURNING",
    "REVERSE": "REVERSED",
}
REQUIRED = {
    "COLLECT": "DUE",
    "REQUEST": "PAID",
    "APPROVE": "REQUESTED",
    "REJECT": "REQUESTED",
    "CLAIM": "APPROVED",
    "UNCERTAIN": "RETURNING",
    "RESUME": "REVIEW",
    "REVERSE": "RETURNING",
}

QUERY = """
SELECT a.id,a.fee_paise,a.status,a.version AS appointment_version,a.money_terms,
 t.display_name,t.local_ref,pr.display_name AS practitioner,
 s.service_date,col.posted_at AS collected_at,
 col.id AS receipt,col.method,last.id AS latest,last.actor,last.action,last.version,last.reason,
 req.actor AS requester,req.rules AS requested_rules
FROM appointments a JOIN dated_sessions s ON s.id=a.session_id
JOIN practitioners pr ON pr.id=s.practitioner_id
JOIN booking_claims c ON c.id=a.claim_id
JOIN patients t ON t.id=c.patient_id AND t.org_id=:o AND t.branch_id=:b
LEFT JOIN payment_events col ON col.visit=a.id AND col.action='COLLECT'
LEFT JOIN LATERAL (SELECT * FROM payment_events WHERE visit=a.id
 ORDER BY version DESC LIMIT 1) last ON true
LEFT JOIN LATERAL (SELECT actor,rules FROM payment_events WHERE visit=a.id
 AND action='REQUEST' ORDER BY version DESC LIMIT 1) req ON true
WHERE a.org_id=:o AND a.branch_id=:b
"""


def project(row: Params, policy: Policy, p: Params) -> PaymentVisit:
    terms = row["money_terms"] or {"enabled": True, "timing": "FLEXIBLE"}
    state = STATES.get(row["action"], "DUE")
    if not row["action"]:
        if not row["fee_paise"]:
            state = "FREE"
        elif not terms["enabled"]:
            state = "UNTRACKED"
        elif row["status"] in ("CANCELLED", "RESCHEDULED", "NO_SHOW"):
            state = "VOID"
    separate = policy.dual or (row["requested_rules"] or {}).get("dual", False)
    return PaymentVisit(
        appointmentId=row["id"],
        displayName=row["display_name"],
        localRef=row["local_ref"],
        practitioner=row["practitioner"],
        status=row["status"],
        feePaise=row["fee_paise"],
        state=state,
        version=row["version"] or 0,
        appointmentVersion=row["appointment_version"],
        timing=terms["timing"],
        methods=policy.methods,
        canRequest=p["owner"] or not policy.ownerOnly,
        canApprove=p["owner"] and (not separate or row["requester"] != p["actor"]),
        allowAlternate=policy.allowAlternate,
        method=row["method"],
        receipt=row["receipt"],
        collectedAt=row["collected_at"],
        serviceDay=row["service_date"],
        reason=row["reason"],
        claimId=row["latest"]
        if state == "RETURNING" and p["owner"] and row["actor"] == p["actor"]
        else None,
        refundReceipt=row["latest"] if state == "REVERSED" else None,
    )


def visits(db: Session, p: Params, day: date | None, session: UUID | None) -> Visits:
    if (day is None) == (session is None):
        raise AppError("INVALID_FILTER", "validation", 422)
    policy = settings(db, p).effective()
    clause = "s.service_date=:day" if day else "s.id=:session"
    rows = db.execute(
        text(QUERY + " AND " + clause + " ORDER BY s.starts_at,a.slot_start,a.token_number,a.id"),
        {**p, "day": day, "session": session},
    ).mappings()
    return Visits(items=[project(dict(r), policy, p) for r in rows])


def post(db: Session, p: Params, body: Command) -> int:
    if not db.scalar(
        text("""SELECT id FROM appointments WHERE id=:visit AND org_id=:o
        AND branch_id=:b FOR UPDATE"""),
        p,
    ):
        raise AppError("NOT_FOUND", "not_found", 404)
    # A separate read after the wait sees the winner under READ COMMITTED.
    row = db.execute(text(QUERY + " AND a.id=:visit"), p).mappings().one()
    policy = settings(db, p).effective()
    item = project(dict(row), policy, p)
    action = body.action
    if action == "REQUEST" and not item.canRequest:
        raise AppError("FORBIDDEN_CAPABILITY", "authorization", 403)
    if action == "APPROVE" and not item.canApprove:
        raise conflict("SECOND_OWNER_REQUIRED")
    if item.version != body.expectedVersion or item.appointmentVersion != body.appointmentVersion:
        raise conflict("VERSION_CONFLICT")
    if body.amountPaise != item.feePaise:
        raise conflict("AMOUNT_MISMATCH")
    if item.state != REQUIRED[action]:
        raise conflict("INVALID_PAYMENT_STATE")
    reason = (body.reason or "").strip()
    if action in ("REQUEST", "APPROVE", "REJECT", "UNCERTAIN", "RESUME") and len(reason) < 3:
        raise conflict("REASON_REQUIRED")
    if (
        action == "REQUEST"
        and policy.evidence
        and not re.search(r"(?i)\bREF-[a-z0-9-]{4,64}\b", reason)
    ):
        raise conflict("EVIDENCE_REQUIRED")
    if action in ("COLLECT", "REVERSE"):
        if not body.verified or not body.method:
            raise conflict("VERIFICATION_REQUIRED")
        if (body.method == "UPI") != (body.reference is not None):
            raise conflict("INVALID_REFERENCE")
        if action == "COLLECT" and body.method not in policy.methods:
            raise conflict("METHOD_DISABLED")
        if action == "REVERSE":
            if not item.claimId or body.claimId != item.claimId:
                raise conflict("CLAIM_REQUIRED")
            if item.method != body.method and (not policy.allowAlternate or len(reason) < 3):
                raise conflict("ALTERNATE_NOT_ALLOWED")
    elif body.method or body.reference or body.claimId:
        raise conflict("INVALID_FIELDS")
    if action == "RESUME" and not body.verified:
        raise conflict("VERIFICATION_REQUIRED")
    version = item.version + 1
    db.execute(
        text("""
        WITH stamp AS (SELECT clock_timestamp() AS posted)
        INSERT INTO payment_events(id,org_id,branch_id,visit,actor,version,appointment_version,
            action,amount,method,reference,reason,collection,posted_at,local_day,rules)
        SELECT :event,:o,:b,:visit,:actor,:v,:av,:action,:amount,:method,:ref,:reason,
          :collection,posted,(posted AT TIME ZONE timezone)::date,CAST(:rules AS jsonb)
        FROM stamp,organizations WHERE id=:o
    """),
        {
            **p,
            "v": version,
            "av": item.appointmentVersion,
            "action": action,
            "amount": item.feePaise,
            "method": body.method,
            "ref": body.reference.upper() if body.reference else None,
            "reason": reason or None,
            "collection": item.receipt,
            "rules": json.dumps(policy.model_dump(exclude={"split"})),
        },
    )
    return version
