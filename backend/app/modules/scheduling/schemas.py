"""Pydantic schemas for M1-03 schedule templates, sessions, leave, and availability."""

from datetime import date, datetime
from typing import Literal

from pydantic import Field

from app.modules.identity.schemas import StrictModel

BookingMode = Literal["SLOT", "TOKEN"]
SessionStatus = Literal["OPEN", "PAUSED", "CLOSED"]


class BreakInterval(StrictModel):
    startsAt: datetime
    endsAt: datetime


class CreateTemplateRequest(StrictModel):
    engagementId: str = Field(min_length=1, max_length=64)
    weekday: int = Field(ge=0, le=6)
    startTimeLocal: str = Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    endTimeLocal: str = Field(pattern=r"^(?:[01]\d|2[0-3]):[0-5]\d$")
    mode: BookingMode
    capacity: int = Field(ge=1, le=500)
    slotMinutes: int | None = Field(default=None, ge=5, le=240)


class TemplateResponse(StrictModel):
    templateId: str
    engagementId: str
    weekday: int
    startTimeLocal: str
    endTimeLocal: str
    mode: BookingMode
    capacity: int
    slotMinutes: int | None
    revision: int


class CreateSessionRequest(StrictModel):
    engagementId: str = Field(min_length=1, max_length=64)
    startsAt: datetime
    endsAt: datetime
    breaks: list[BreakInterval] = Field(default_factory=list, max_length=10)
    capacity: int = Field(ge=1, le=500)
    mode: BookingMode
    slotMinutes: int | None = Field(default=None, ge=5, le=240)


class SessionResponse(StrictModel):
    sessionId: str
    orgId: str
    branchId: str
    engagementId: str
    serviceDate: str
    timezone: str
    startsAt: datetime
    endsAt: datetime
    mode: BookingMode
    capacity: int
    slotMinutes: int | None
    status: SessionStatus
    placeCount: int
    slotStarts: list[datetime]
    version: int


class CreateLeaveRequest(StrictModel):
    practitionerId: str = Field(min_length=1, max_length=64)
    startsAt: datetime
    endsAt: datetime
    reason: str = Field(min_length=1, max_length=256)


class LeaveResponse(StrictModel):
    leaveId: str
    practitionerId: str
    startsAt: datetime
    endsAt: datetime
    pausedSessionIds: list[str]


class AvailabilityResponse(StrictModel):
    sessionId: str
    status: SessionStatus
    mode: BookingMode
    capacity: int
    remainingCapacity: int
    feePaise: int | None = None
    slotStarts: list[datetime]


class GenerateRequest(StrictModel):
    fromDate: date
    throughDate: date


class GeneratedSessions(StrictModel):
    sessionIds: list[str]
