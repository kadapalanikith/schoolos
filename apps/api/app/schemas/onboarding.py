import re
import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator

from app.core.security import InvalidPhoneError, normalize_phone
from app.schemas.common import Strict

BOARDS = ("CBSE", "ICSE", "STATE", "IB", "IGCSE", "OTHER")


class ApplicationCreate(Strict):
    school_name: str = Field(min_length=3, max_length=200)
    address_line1: str = Field(min_length=3, max_length=200)
    address_line2: str | None = Field(None, max_length=200)
    city: str = Field(min_length=2, max_length=100)
    district: str | None = Field(None, max_length=100)
    state: str = Field(min_length=2, max_length=100)
    postal_code: str = Field(pattern=r"^[1-9][0-9]{5}$", description="6-digit Indian PIN code")
    board: Literal["CBSE", "ICSE", "STATE", "IB", "IGCSE", "OTHER"] | None = None
    udise_code: str | None = Field(None, pattern=r"^[0-9]{11}$", description="11-digit UDISE+ code")
    estimated_students: int | None = Field(None, ge=1, le=100_000)
    contact_name: str = Field(min_length=2, max_length=120)
    contact_role: str = Field(
        min_length=2, max_length=80, description="e.g. Principal, Trustee, Administrator"
    )
    contact_email: EmailStr
    contact_phone: str = Field(min_length=8, max_length=20)
    authorised: bool = Field(
        description="Applicant confirms they are authorised to register this school"
    )

    @field_validator("contact_phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        try:
            return normalize_phone(v)
        except InvalidPhoneError as exc:
            raise ValueError(str(exc)) from exc

    @field_validator("authorised")
    @classmethod
    def _authorised(cls, v: bool) -> bool:
        if not v:
            raise ValueError("You must confirm you are authorised to register this school.")
        return v

    @field_validator("udise_code", "address_line2", "district", mode="before")
    @classmethod
    def _blank_to_none(cls, v: object) -> object:
        return None if isinstance(v, str) and not v.strip() else v


def normalize_school_name(name: str) -> str:
    n = re.sub(r"[^a-z0-9 ]", " ", name.lower())
    return re.sub(r"\s+", " ", n).strip()


class ApplicationReceipt(BaseModel):
    reference_code: str
    status: Literal["pending"]
    message: str


class ApplicationStatusQuery(Strict):
    reference_code: str = Field(min_length=6, max_length=20)
    contact_email: EmailStr


class ApplicationPublicStatus(BaseModel):
    reference_code: str
    status: str
    submitted_at: datetime
    decided_at: datetime | None


class ApplicationSummary(BaseModel):
    id: uuid.UUID
    reference_code: str
    status: str
    school_name: str
    city: str
    state: str
    contact_name: str
    created_at: datetime
    reviewed_at: datetime | None


class ApplicationDetail(ApplicationSummary):
    address_line1: str
    address_line2: str | None
    district: str | None
    postal_code: str
    board: str | None
    udise_code: str | None
    estimated_students: int | None
    contact_role: str
    contact_email: str
    contact_phone: str
    decision_reason: str | None
    school_id: uuid.UUID | None
    possible_duplicates: list["ApplicationSummary"] = Field(default_factory=list)


class Decision(Strict):
    reason: str | None = Field(None, max_length=1000)


class RejectDecision(Strict):
    reason: str = Field(min_length=5, max_length=1000)


class ApprovalResult(BaseModel):
    application: ApplicationDetail
    school_id: uuid.UUID
    invitation_delivered: bool
    # Present only when the invitation could not be delivered; shown once to the reviewer.
    activation_url: str | None = None


class SchoolSummary(BaseModel):
    id: uuid.UUID
    name: str
    slug: str
    status: str
    city: str | None
    state: str | None
    created_at: datetime
    onboarding_completed_at: datetime | None


class SchoolDetail(SchoolSummary):
    address_line1: str | None
    address_line2: str | None
    district: str | None
    postal_code: str | None
    contact_email: str | None
    contact_phone: str | None
    board: str | None
    udise_code: str | None
    timezone: str
    locale: str
    suspended_at: datetime | None
    suspension_reason: str | None
    member_counts: dict[str, int] = Field(default_factory=dict)


class SuspendRequest(Strict):
    reason: str = Field(min_length=5, max_length=1000)


class PlatformDashboard(BaseModel):
    applications_pending: int
    applications_total: int
    schools_by_status: dict[str, int]
    recent_events: list["AuditEntry"]


class AuditEntry(BaseModel):
    id: uuid.UUID
    created_at: datetime
    action: str
    outcome: str
    entity_type: str
    entity_id: str | None
    actor_user_id: uuid.UUID | None
    actor_role: str | None = None
    school_id: uuid.UUID | None = None
    summary: str | None
    metadata: dict[str, object]


class SetupRequest(Strict):
    name: str = Field(min_length=3, max_length=200)
    board: Literal["CBSE", "ICSE", "STATE", "IB", "IGCSE", "OTHER"] | None = None
    timezone: Literal["Asia/Kolkata"] = "Asia/Kolkata"
    address_line1: str = Field(min_length=3, max_length=200)
    address_line2: str | None = Field(None, max_length=200)
    city: str = Field(min_length=2, max_length=100)
    state: str = Field(min_length=2, max_length=100)
    postal_code: str = Field(pattern=r"^[1-9][0-9]{5}$")
    contact_email: EmailStr
    contact_phone: str = Field(min_length=8, max_length=20)

    @field_validator("contact_phone")
    @classmethod
    def _phone(cls, v: str) -> str:
        try:
            return normalize_phone(v)
        except InvalidPhoneError as exc:
            raise ValueError(str(exc)) from exc


class SchoolProfile(BaseModel):
    id: uuid.UUID
    name: str
    status: str
    board: str | None
    timezone: str
    address_line1: str | None
    address_line2: str | None
    city: str | None
    state: str | None
    postal_code: str | None
    contact_email: str | None
    contact_phone: str | None
    onboarding_completed_at: datetime | None
    district: str | None = None
    website: str | None = None
    principal_name: str | None = None
    affiliation_number: str | None = None
    established_year: int | None = None
    udise_code: str | None = None
