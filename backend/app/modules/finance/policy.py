"""P06. Versioned settings. The organization guard serializes policy changes with booking."""

import json
from typing import Any, Literal, Self
from uuid import UUID

from pydantic import Field, ValidationError, model_validator
from sqlalchemy import text
from sqlalchemy.orm import Session

from app.core.errors import AppError
from app.modules.identity.schemas import StrictModel

Params = dict[str, Any]
Method = Literal["CASH", "UPI"]
Timing = Literal["BEFORE_CONSULTATION", "AFTER_CONSULTATION", "FLEXIBLE"]


def conflict(code: str) -> AppError:
    return AppError(code, "conflict", 409)


class Split(StrictModel):
    mode: Literal["OFF", "PERCENT", "DOCTOR_FIXED", "CLINIC_FIXED"] = "OFF"
    value: int = Field(default=0, strict=True, ge=0, le=2147483647)

    @model_validator(mode="after")
    def limits(self) -> Self:
        if (self.mode == "OFF" and self.value) or (self.mode == "PERCENT" and self.value > 10000):
            raise ValueError("Invalid split")
        return self


class Policy(StrictModel):
    enabled: bool = Field(default=True, strict=True)
    timing: Timing = "BEFORE_CONSULTATION"
    methods: list[Method] = Field(default=["CASH", "UPI"], min_length=1, max_length=2)
    ownerOnly: bool = Field(default=False, strict=True)
    allowAlternate: bool = Field(default=False, strict=True)
    dual: bool = Field(default=False, strict=True)
    evidence: bool = Field(default=False, strict=True)
    split: Split = Split()


class Settings(StrictModel):
    version: int = 0
    clinic: Policy = Policy()
    branch: Params = {}
    doctors: dict[str, Split] = {}

    def effective(self) -> Policy:
        return Policy.model_validate({**self.clinic.model_dump(), **self.branch})


class Change(StrictModel):
    expectedVersion: int = Field(strict=True, ge=0)
    scope: Literal["CLINIC", "BRANCH", "DOCTOR"]
    values: Params | None
    engagementId: UUID | None = None


def settings(db: Session, p: Params) -> Settings:
    result = Settings()
    result.version = (
        db.scalar(text("SELECT max(revision) FROM payment_policy WHERE org_id=:o"), p) or 0
    )
    rows = db.execute(
        text("""
       SELECT DISTINCT ON (scope,target) scope,target,settings FROM payment_policy
       WHERE org_id=:o AND (scope='CLINIC' OR branch_id=:b)
       ORDER BY scope,target,revision DESC
    """),
        p,
    )
    for row in rows:
        if row.scope == "CLINIC":
            result.clinic = Policy.model_validate(row.settings)
        elif row.scope == "BRANCH":
            result.branch = row.settings
        elif row.settings:
            result.doctors[str(row.target)] = Split.model_validate(row.settings)
    return result


def terms(db: Session, p: Params) -> str:
    current = settings(db, p)
    policy = current.effective()
    split = current.doctors.get(str(p["eng"]), policy.split)
    if policy.enabled and p["fee"] and split.mode.endswith("FIXED") and split.value > p["fee"]:
        raise conflict("SPLIT_EXCEEDS_FEE")
    return json.dumps(
        dict(
            enabled=policy.enabled,
            timing=policy.timing,
            split=split.model_dump(),
            revision=current.version,
        )
    )


def require_unpaid(db: Session, p: Params) -> None:
    if db.scalar(
        text("""SELECT 1 FROM payment_events WHERE org_id=:o AND branch_id=:b
      AND visit=:visit AND action IN ('COLLECT','REVERSE')
      GROUP BY visit HAVING count(*)=1"""),
        p,
    ):
        raise conflict("REVERSAL_REQUIRED")


def change_settings(db: Session, p: Params, body: Change) -> int:
    current = settings(db, p)
    if body.expectedVersion != current.version:
        raise conflict("VERSION_CONFLICT")
    if (body.scope == "DOCTOR") != (body.engagementId is not None):
        raise conflict("INVALID_SCOPE")
    values = body.values
    target = p["b"]
    try:
        if body.scope == "DOCTOR":
            target = body.engagementId
            fee = db.scalar(
                text("""SELECT e.fee_paise FROM practitioner_engagements e
              JOIN engagement_branch_assignments a ON a.engagement_id=e.id AND a.org_id=e.org_id
              WHERE e.org_id=:o AND e.id=:eng AND a.branch_id=:b AND e.status='ACTIVE'
            """),
                {**p, "eng": target},
            )
            if fee is None:
                raise conflict("UNKNOWN_ENGAGEMENT")
            split = current.effective().split
            if values is not None:
                split = Split.model_validate(values)
                if split.mode.endswith("FIXED") and fee and split.value > fee:
                    raise conflict("SPLIT_EXCEEDS_FEE")
                values = split.model_dump()
            elif split.mode.endswith("FIXED") and fee and split.value > fee:
                raise conflict("SPLIT_EXCEEDS_FEE")
        else:
            if values is None:
                raise conflict("INVALID_SETTINGS")
            if body.scope == "CLINIC":
                target = p["o"]
                if set(values) != set(Policy.model_fields):
                    raise conflict("INCOMPLETE_POLICY")
                current.clinic = Policy.model_validate(values)
                values = current.clinic.model_dump()
            else:
                current.branch = values
                current.effective()
            # Check all affected branches, including branches inheriting only one field.
            rows = db.execute(
                text("""SELECT b.id,
              EXISTS(SELECT FROM memberships m JOIN branch_grants g ON g.membership_id=m.id
              WHERE m.account_id=:actor AND m.org_id=:o AND g.branch_id=b.id AND g.org_id=:o
              AND m.status='ACTIVE' AND g.status='ACTIVE' AND g.role='OWNER') AS owned,
              (SELECT count(DISTINCT m.account_id) FROM memberships m
              JOIN branch_grants g ON g.membership_id=m.id JOIN accounts a ON a.id=m.account_id
              WHERE m.org_id=:o AND g.branch_id=b.id AND g.org_id=:o AND m.status='ACTIVE'
              AND a.status='ACTIVE' AND g.status='ACTIVE' AND g.role='OWNER') AS owners,
              (SELECT settings FROM payment_policy WHERE org_id=:o AND branch_id=b.id
              AND scope='BRANCH' ORDER BY revision DESC LIMIT 1) AS overrides
              FROM branches b WHERE b.org_id=:o AND b.status='ACTIVE' AND (:all_org OR b.id=:b)
            """),
                {**p, "all_org": body.scope == "CLINIC"},
            )
            for row in rows:
                if not row.owned:
                    raise AppError("FORBIDDEN_CAPABILITY", "authorization", 403)
                overlay = current.branch if row.id == p["b"] else row.overrides or {}
                policy = Policy.model_validate({**current.clinic.model_dump(), **overlay})
                if len(set(policy.methods)) != len(policy.methods):
                    raise conflict("INVALID_METHODS")
                if (
                    policy.enabled
                    and policy.split.mode.endswith("FIXED")
                    and db.scalar(
                        text("""SELECT 1 FROM practitioner_engagements e
                        JOIN engagement_branch_assignments a ON a.engagement_id=e.id
                        WHERE e.org_id=:o AND a.org_id=:o AND a.branch_id=:branch
                        AND e.status='ACTIVE' AND e.fee_paise>0 AND e.fee_paise<:minimum
                        AND (SELECT settings->>'mode' FROM payment_policy
                          WHERE org_id=:o AND branch_id=:branch AND scope='DOCTOR'
                          AND target=e.id ORDER BY revision DESC LIMIT 1)
                          IS NOT DISTINCT FROM NULL LIMIT 1"""),
                        {**p, "branch": row.id, "minimum": policy.split.value},
                    )
                ):
                    raise conflict("SPLIT_EXCEEDS_FEE")
                if policy.dual and row.owners < 2:
                    raise conflict("SECOND_OWNER_REQUIRED")
    except ValidationError as exc:
        raise conflict("INVALID_SETTINGS") from exc
    version = current.version + 1
    db.execute(
        text("""INSERT INTO payment_policy
        (id,org_id,branch_id,actor,revision,scope,target,settings)
        VALUES(:event,:o,:b,:actor,:v,:scope,:target,CAST(:values AS jsonb))"""),
        {**p, "v": version, "scope": body.scope, "target": target, "values": json.dumps(values)},
    )
    return version
