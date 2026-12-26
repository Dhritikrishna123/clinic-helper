"""Pydantic schemas for M1-02 practitioner verification and branch engagements."""

from typing import Literal

from pydantic import Field

from app.modules.identity.schemas import StrictModel

VerificationStatus = Literal["PENDING", "VERIFIED", "SUSPENDED"]
BookingMode = Literal["SLOT", "TOKEN"]


class CreatePractitionerRequest(StrictModel):
    displayName: str = Field(min_length=1, max_length=120)
    registrationAuthority: str = Field(min_length=1, max_length=120)
    registrationNumber: str = Field(min_length=1, max_length=80)


class PractitionerResponse(StrictModel):
    practitionerId: str
    displayName: str
    registrationAuthority: str
    registrationNumber: str
    verificationStatus: VerificationStatus
    linkedAccountId: str | None
    version: int


class VerifyPractitionerRequest(StrictModel):
    expectedVersion: int = Field(ge=1)
    status: Literal["VERIFIED", "SUSPENDED"]
    linkedAccountId: str | None = None


class CreateEngagementRequest(StrictModel):
    practitionerId: str = Field(min_length=1, max_length=64)
    feePaise: int = Field(ge=0, le=10_000_000)
    defaultMode: BookingMode
    branchIds: list[str] = Field(min_length=1, max_length=20)


class EngagementResponse(StrictModel):
    engagementId: str
    orgId: str
    practitionerId: str
    displayName: str
    defaultMode: BookingMode
    status: Literal["ACTIVE", "INACTIVE"]
    branchIds: list[str]
    feePaise: int | None = None
    version: int
