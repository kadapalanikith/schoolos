import uuid
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, Field

from app.schemas.common import Strict

ClientKind = Literal["web", "mobile"]


class LoginRequest(Strict):
    identifier: str = Field(
        min_length=3, max_length=254, description="Email, phone or school login ID"
    )
    password: str = Field(min_length=1, max_length=256)
    client: ClientKind = "web"


class OtpRequest(Strict):
    phone: str = Field(min_length=8, max_length=20)


class OtpRequestAccepted(BaseModel):
    status: Literal["sent_if_eligible"] = "sent_if_eligible"
    retry_after: int


class OtpVerify(Strict):
    phone: str = Field(min_length=8, max_length=20)
    code: str = Field(min_length=1, max_length=12)
    client: ClientKind = "web"


class MfaVerify(Strict):
    mfa_token: str = Field(min_length=10, max_length=200)
    code: str = Field(min_length=6, max_length=6, pattern=r"^\d{6}$")


class MfaTokenOnly(Strict):
    mfa_token: str = Field(min_length=10, max_length=200)


class MfaEnrollment(BaseModel):
    secret: str
    otpauth_uri: str


class RefreshRequest(Strict):
    refresh_token: str = Field(min_length=10, max_length=200)


class ContextOption(BaseModel):
    kind: Literal["platform", "school"]
    membership_id: uuid.UUID | None = None
    school_id: uuid.UUID | None = None
    school_name: str | None = None
    school_status: str | None = None
    role: str
    available: bool
    unavailable_reason: str | None = None


class ActiveContext(BaseModel):
    kind: Literal["platform", "school"]
    role: str
    membership_id: uuid.UUID | None = None
    school_id: uuid.UUID | None = None
    school_name: str | None = None
    school_status: str | None = None


class SessionUser(BaseModel):
    id: uuid.UUID
    full_name: str
    email_masked: str | None
    phone_masked: str | None
    mfa_enabled: bool


class SessionInfo(BaseModel):
    user: SessionUser
    session_id: uuid.UUID
    client: ClientKind
    auth_method: str
    context: ActiveContext | None
    contexts: list[ContextOption]
    permissions: list[str]


class MobileTokens(BaseModel):
    access_token: str
    refresh_token: str
    access_expires_at: datetime
    session_expires_at: datetime


class AuthResult(BaseModel):
    """status=authenticated carries the session (and tokens for mobile);
    mfa_required / mfa_enrollment_required carry a short-lived mfa_token."""

    status: Literal["authenticated", "mfa_required", "mfa_enrollment_required"]
    mfa_token: str | None = None
    session: SessionInfo | None = None
    tokens: MobileTokens | None = None


class SelectContext(Strict):
    kind: Literal["platform", "school"]
    membership_id: uuid.UUID | None = None


class SessionSummary(BaseModel):
    id: uuid.UUID
    client: ClientKind
    auth_method: str
    created_at: datetime
    last_seen_at: datetime
    user_agent: str | None
    current: bool


class InvitationPreview(BaseModel):
    school_name: str
    role: str
    full_name: str
    email_masked: str | None
    requires_new_password: bool
    expires_at: datetime


class InvitationToken(Strict):
    token: str = Field(min_length=10, max_length=200)


class AcceptInvitation(Strict):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(min_length=1, max_length=256)


class TokenPassword(Strict):
    token: str = Field(min_length=10, max_length=200)
    password: str = Field(min_length=1, max_length=256)


class ForgotPassword(Strict):
    email: str = Field(min_length=3, max_length=254)


class ChangePassword(Strict):
    current_password: str = Field(min_length=1, max_length=256)
    new_password: str = Field(min_length=1, max_length=256)


class ReauthenticateRequest(Strict):
    password: str | None = Field(default=None, min_length=1, max_length=256)
    totp_code: str | None = Field(default=None, min_length=6, max_length=10)


class StatusMessage(BaseModel):
    status: str
    message: str | None = None
