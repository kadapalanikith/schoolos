import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from app.core.security import InvalidPhoneError, normalize_phone
from app.schemas.common import Strict

SchoolRole = Literal["school_admin", "accountant", "teacher", "student", "parent"]
Relationship = Literal["mother", "father", "guardian", "grandparent", "other"]


class MemberInvite(Strict):
    """Invite staff by email, or add a parent by phone. Students are invited from their
    student record (they receive a school-issued login ID)."""

    role: Literal["school_admin", "accountant", "teacher", "parent"]
    full_name: str = Field(min_length=2, max_length=120)
    email: EmailStr | None = None
    phone: str | None = Field(None, min_length=8, max_length=20)

    @field_validator("phone")
    @classmethod
    def _phone(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        try:
            return normalize_phone(v)
        except InvalidPhoneError as exc:
            raise ValueError(str(exc)) from exc

    @model_validator(mode="after")
    def _channel(self) -> "MemberInvite":
        if self.role == "parent" and not self.phone:
            raise ValueError("A parent needs a mobile number (they sign in with a one-time code).")
        if self.role in ("school_admin", "accountant", "teacher") and not self.email:
            raise ValueError("Staff need an email address to receive their invitation.")
        return self


class MemberOut(BaseModel):
    membership_id: uuid.UUID
    user_id: uuid.UUID
    full_name: str
    role: SchoolRole
    status: str
    email_masked: str | None
    phone_masked: str | None
    login_id: str | None
    created_at: datetime
    invitation_expires_at: datetime | None = None


class InviteResult(BaseModel):
    member: MemberOut
    invitation_delivered: bool
    # One-time handover link when no delivery channel exists (shown once, never stored).
    activation_url: str | None = None


class RecoveryResult(BaseModel):
    delivered: bool
    reset_url: str | None = None


class StudentCreate(Strict):
    admission_number: str = Field(min_length=1, max_length=40, pattern=r"^[A-Za-z0-9/_.-]+$")
    full_name: str = Field(min_length=2, max_length=120)


class StudentOut(BaseModel):
    id: uuid.UUID
    admission_number: str
    full_name: str
    status: str
    has_login: bool
    created_at: datetime


class GuardianLinkCreate(Strict):
    student_id: uuid.UUID
    parent_membership_id: uuid.UUID
    relationship: Relationship


class GuardianLinkOut(BaseModel):
    id: uuid.UUID
    student_id: uuid.UUID
    student_name: str
    admission_number: str
    parent_membership_id: uuid.UUID
    parent_name: str
    parent_phone_masked: str | None
    relationship: Relationship
    status: Literal["pending", "verified", "revoked"]
    verified_by: uuid.UUID | None
    verified_at: datetime | None
    revoked_at: datetime | None
    revocation_reason: str | None
    created_at: datetime


class RevokeRequest(Strict):
    reason: str = Field(min_length=3, max_length=500)


class ChildOut(BaseModel):
    student_id: uuid.UUID
    full_name: str
    admission_number: str
    relationship: Relationship
    school_name: str
    verified_at: datetime
