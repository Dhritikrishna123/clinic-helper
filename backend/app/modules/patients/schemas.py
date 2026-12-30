"""Pydantic schemas for M1-04 patient creation, search, and disambiguation."""

from pydantic import Field

from app.modules.identity.schemas import StrictModel


class CreatePatientRequest(StrictModel):
    displayName: str = Field(min_length=1, max_length=120)
    phone: str | None = Field(default=None, max_length=24)
    noPhoneReason: str | None = Field(default=None, max_length=120)
    birthYear: int | None = Field(default=None, ge=1900, le=2100)


class PatientResponse(StrictModel):
    patientId: str
    localRef: str
    displayName: str
    phoneMasked: str | None
    noPhoneReason: str | None
    birthYear: int | None
    version: int


class PatientSearchRequest(StrictModel):
    cursor: str | None = Field(default=None, max_length=128)
    query: str = Field(min_length=2, max_length=120)


class PatientCandidate(StrictModel):
    patientId: str
    localRef: str
    displayName: str
    phoneMasked: str | None
    birthYear: int | None


class PatientSearchResponse(StrictModel):
    candidates: list[PatientCandidate]
    truncated: bool
    nextCursor: str | None = None
