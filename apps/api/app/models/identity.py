"""Identity: global users, sessions, platform roles, account tokens; tenant memberships,
invitations, students and guardian links."""

import uuid
from datetime import date, datetime

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    text,
)
from sqlalchemy.dialects.postgresql import INET, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, InsertOnlyIdMixin, TenantScopedMixin, TimestampMixin

USER_STATUSES = ("invited", "active", "suspended")
MEMBERSHIP_STATUSES = ("invited", "active", "suspended", "revoked")
SCHOOL_ROLE_VALUES = ("school_admin", "accountant", "teacher", "student", "parent")
GUARDIAN_STATUSES = ("pending", "verified", "revoked")
RELATIONSHIPS = ("mother", "father", "guardian", "grandparent", "other")


class User(InsertOnlyIdMixin, TimestampMixin, Base):
    """A person. Global (no school_id). Access to school data comes only from memberships.
    Written only from the identity/platform scopes; a school may insert an un-activated
    invitee but never update a person (migration 0003). Credentials: UserCredential.

    Inserted without RETURNING (client-side id): a school creating a new member cannot
    see the user row until the membership exists, by design of the users RLS policy."""

    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(f"status IN {USER_STATUSES!r}", name="status_valid"),
        CheckConstraint(
            "email IS NOT NULL OR phone IS NOT NULL OR login_id IS NOT NULL", name="has_identifier"
        ),
    )

    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    email: Mapped[str | None] = mapped_column(String(254), unique=True)  # stored lower-case
    phone: Mapped[str | None] = mapped_column(String(16), unique=True)  # E.164
    login_id: Mapped[str | None] = mapped_column(
        String(80), unique=True
    )  # school-issued (students)
    status: Mapped[str] = mapped_column(String(12), nullable=False, server_default="invited")
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class UserCredential(TimestampMixin, Base):
    """Secrets for a global user (migration 0003). Readable and writable only from the
    identity and platform database scopes — never inside a school (tenant) transaction,
    so no school can see or change a credential used at another school."""

    __tablename__ = "user_credentials"
    __table_args__ = (
        CheckConstraint(
            "(totp_secret_enc IS NULL) = (totp_enabled_at IS NULL)", name="totp_consistent"
        ),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    password_hash: Mapped[str | None] = mapped_column(Text)
    password_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    totp_secret_enc: Mapped[str | None] = mapped_column(Text)
    totp_enabled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    totp_last_step: Mapped[int | None] = mapped_column(Integer)


class PlatformRoleAssignment(IdMixin, TimestampMixin, Base):
    __tablename__ = "platform_role_assignments"
    __table_args__ = (
        UniqueConstraint("user_id", "role"),
        CheckConstraint("role IN ('platform_super_admin')", name="role_valid"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(40), nullable=False)
    granted_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class AuthSession(IdMixin, TimestampMixin, Base):
    """Server-side session. Only the token hash is stored."""

    __tablename__ = "sessions"
    __table_args__ = (
        CheckConstraint("client IN ('web', 'mobile')", name="client_valid"),
        CheckConstraint("auth_method IN ('password', 'otp')", name="auth_method_valid"),
        Index("ix_sessions_user_active", "user_id", postgresql_where=text("revoked_at IS NULL")),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    # web: hash of the session cookie value; mobile: hash of the current refresh token.
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    # mobile only: refresh token replaced by the last rotation (reuse => session revoked).
    previous_token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    # mobile only: short-lived bearer access token.
    access_token_hash: Mapped[str | None] = mapped_column(String(64), unique=True)
    access_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    client: Mapped[str] = mapped_column(String(10), nullable=False)
    auth_method: Mapped[str] = mapped_column(String(10), nullable=False)
    mfa_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_reauth_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    active_membership_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    active_school_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    platform_active: Mapped[bool] = mapped_column(Boolean, nullable=False, server_default="false")
    last_seen_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), nullable=False, server_default=text("now()")
    )
    idle_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    absolute_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    rotated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_reason: Mapped[str | None] = mapped_column(String(40))
    ip_address: Mapped[str | None] = mapped_column(INET)
    user_agent: Mapped[str | None] = mapped_column(String(300))


class AccountToken(IdMixin, TimestampMixin, Base):
    """Single-use account tokens (platform admin activation, password reset)."""

    __tablename__ = "account_tokens"
    __table_args__ = (
        CheckConstraint("purpose IN ('activation', 'password_reset')", name="purpose_valid"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False, index=True
    )
    purpose: Mapped[str] = mapped_column(String(20), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class Membership(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    """A user's role in one school — the unit of authorization.

    Guarded by the `memberships_guard` trigger (migration 0003): school_id, user_id and role
    are immutable; accepted_at is set only by the member (or the platform scope) and never
    changes; a non-parent membership is 'active' only once accepted."""

    __tablename__ = "memberships"
    __table_args__ = (
        UniqueConstraint("school_id", "user_id", "role"),
        UniqueConstraint("school_id", "id"),  # target for tenant-safe composite FKs
        UniqueConstraint("school_id", "id", "user_id", "role"),  # invitations FK
        UniqueConstraint("school_id", "id", "role"),  # guardian_links FK (parent role)
        CheckConstraint(f"role IN {SCHOOL_ROLE_VALUES!r}", name="role_valid"),
        CheckConstraint(f"status IN {MEMBERSHIP_STATUSES!r}", name="status_valid"),
        Index("ix_memberships_user_id", "user_id"),
    )

    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(12), nullable=False, server_default="invited")
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    suspended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Invitation(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    """Single-use, expiring invitation to activate a membership (password roles)."""

    __tablename__ = "invitations"
    __table_args__ = (
        ForeignKeyConstraint(
            ["school_id", "membership_id", "user_id", "role"],
            [
                "memberships.school_id",
                "memberships.id",
                "memberships.user_id",
                "memberships.role",
            ],
            name="fk_invitations_school_id_memberships",
        ),
        Index("ix_invitations_membership", "school_id", "membership_id"),
    )

    membership_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    user_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id"), nullable=False
    )
    role: Mapped[str] = mapped_column(String(20), nullable=False)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    superseded_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    sent_count: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")


class Student(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    """A student record (profile + lifecycle status). Placement in a section per academic
    year lives in `enrollments`; history in `student_status_events` (migration 0004)."""

    __tablename__ = "students"
    __table_args__ = (
        UniqueConstraint("school_id", "admission_number"),
        UniqueConstraint("school_id", "id"),
        CheckConstraint(
            "status IN ('active', 'inactive', 'transferred', 'withdrawn', 'graduated')",
            name="status_valid",
        ),
    )

    admission_number: Mapped[str] = mapped_column(String(40), nullable=False)
    full_name: Mapped[str] = mapped_column(String(120), nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), ForeignKey("users.id"))
    status: Mapped[str] = mapped_column(String(12), nullable=False, server_default="active")
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    date_of_birth: Mapped[date | None] = mapped_column(Date)
    gender: Mapped[str | None] = mapped_column(String(12))
    admission_date: Mapped[date | None] = mapped_column(Date)
    address: Mapped[str | None] = mapped_column(Text)
    blood_group: Mapped[str | None] = mapped_column(String(5))
    previous_school: Mapped[str | None] = mapped_column(String(200))
    notes: Mapped[str | None] = mapped_column(Text)
    status_changed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class GuardianLink(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    """Parent ↔ student relationship. Grants access only when status = 'verified'."""

    __tablename__ = "guardian_links"
    __table_args__ = (
        ForeignKeyConstraint(["school_id", "student_id"], ["students.school_id", "students.id"]),
        ForeignKeyConstraint(
            ["school_id", "parent_membership_id", "parent_role"],
            ["memberships.school_id", "memberships.id", "memberships.role"],
            name="fk_guardian_links_school_id_memberships",
        ),
        CheckConstraint("parent_role = 'parent'", name="parent_role_valid"),
        CheckConstraint(f"status IN {GUARDIAN_STATUSES!r}", name="status_valid"),
        CheckConstraint(f"relationship IN {RELATIONSHIPS!r}", name="relationship_valid"),
        CheckConstraint(
            "(status <> 'verified') OR (verified_by IS NOT NULL AND verified_at IS NOT NULL)",
            name="verified_has_actor",
        ),
        Index(
            "uq_guardian_links_live",
            "school_id",
            "student_id",
            "parent_membership_id",
            unique=True,
            postgresql_where=text("status <> 'revoked'"),
        ),
        Index("ix_guardian_links_parent", "school_id", "parent_membership_id", "status"),
    )

    student_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    parent_membership_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    # Constant 'parent': part of the composite FK so a link can only target a parent membership.
    parent_role: Mapped[str] = mapped_column(String(20), nullable=False, default="parent")
    relationship: Mapped[str] = mapped_column(String(20), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="pending")
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    verified_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revoked_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revocation_reason: Mapped[str | None] = mapped_column(Text)
