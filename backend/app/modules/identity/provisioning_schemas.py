"""Pydantic schemas for M1-01 operator provisioning, invitations, and revocation."""

from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator

from app.modules.identity.schemas import Role, StrictModel


class InitialBranchInput(StrictModel):
    displayName: str = Field(min_length=1, max_length=120)
    code: str = Field(min_length=1, max_length=24)


class EntitlementsInput(StrictModel):
    appointmentsEnabled: bool = True


class InitialOwnerInput(StrictModel):
    intendedRecipientHint: str = Field(min_length=1, max_length=256)
    displayName: str = Field(min_length=1, max_length=120)


class ProvisionOrganizationRequest(StrictModel):
    displayName: str = Field(min_length=1, max_length=120)
    timezone: str = Field(default="Asia/Kolkata", min_length=1, max_length=64)
    initialBranch: InitialBranchInput
    entitlements: EntitlementsInput
    initialOwner: InitialOwnerInput

    @field_validator("timezone")
    @classmethod
    def valid_zone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ValueError, ZoneInfoNotFoundError) as exc:
            raise ValueError("Unknown time zone") from exc
        return value


class ProvisionOrganizationResponse(StrictModel):
    organizationId: str
    branchId: str
    invitationId: str
    invitationExpiresAt: datetime
    redeemUrl: str | None = None
    replayed: bool = False


class InvitationIssuedResponse(StrictModel):
    invitationId: str
    status: Literal["PENDING"] = "PENDING"
    expiresAt: datetime
    token: str | None = None
    replayed: bool = False


class AcceptInvitationRequest(StrictModel):
    token: str = Field(min_length=16, max_length=256)


class AcceptInvitationResponse(StrictModel):
    organizationId: str
    branchIds: list[str]
    membershipId: str
    role: Role
    scopeVersion: int


class RevokeInvitationRequest(StrictModel):
    reason: str = Field(min_length=1, max_length=256)


class RevokeInvitationResponse(StrictModel):
    invitationId: str
    status: Literal["REVOKED"] = "REVOKED"


class RevokeMemberRequest(StrictModel):
    expectedVersion: int = Field(ge=1)
    scope: Literal["BRANCH", "ORGANIZATION"]
    reason: str = Field(min_length=1, max_length=256)


class RevokeMemberResponse(StrictModel):
    membershipId: str
    version: int
    status: Literal["ACTIVE", "REVOKED"]
    revokedBranchIds: list[str]
