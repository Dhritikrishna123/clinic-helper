"""Pydantic camelCase request/response schemas for identity, context, and guarded routes."""

from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

Realm = Literal["platform", "clinic"]
Role = Literal["OWNER", "RECEPTION", "DOCTOR"]
MfaStrength = Literal["phishing_resistant", "standard"]


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class BranchProjection(StrictModel):
    orgId: str
    branchId: str
    displayName: str
    role: Role


class ContextResponse(StrictModel):
    accountId: str
    realm: Realm
    activeOrgId: str | None
    activeBranchId: str | None
    scopeVersion: int
    availableBranches: list[BranchProjection]
    mfaStrength: MfaStrength
    mfaVerifiedAt: datetime
    idleExpiresAt: datetime
    absoluteExpiresAt: datetime
    csrfToken: str


class ContextSelectRequest(StrictModel):
    orgId: str = Field(min_length=1, max_length=128)
    branchId: str = Field(min_length=1, max_length=128)


class LogoutResponse(StrictModel):
    loggedOut: bool


class InvitationIssueRequest(StrictModel):
    role: Role
    branchIds: list[str] = Field(min_length=1, max_length=20)
    intendedRecipientHint: str = Field(min_length=1, max_length=256)
    resendOfInvitationId: str | None = None


class DeskShellResponse(StrictModel):
    orgId: str
    branchId: str
    role: Role
    sessions: list[dict[str, object]]
