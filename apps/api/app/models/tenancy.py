"""Tenant registry, onboarding applications and audit trails."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import CheckConstraint, DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.dialects.postgresql import INET, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, InsertOnlyIdMixin, TenantScopedMixin, TimestampMixin

SCHOOL_STATUSES = ("approved", "active", "suspended", "archived")
APPLICATION_STATUSES = ("pending", "approved", "rejected")
AUDIT_OUTCOMES = ("success", "denied", "failure")


class School(IdMixin, TimestampMixin, Base):
    """A tenant. Created only by platform approval of a SchoolApplication.
    approved → (admin completes setup) → active ⇄ suspended → archived."""

    __tablename__ = "schools"
    __table_args__ = (CheckConstraint(f"status IN {SCHOOL_STATUSES!r}", name="status_valid"),)

    slug: Mapped[str] = mapped_column(String(63), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="approved")
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, server_default="Asia/Kolkata")
    locale: Mapped[str] = mapped_column(String(16), nullable=False, server_default="en-IN")
    address_line1: Mapped[str | None] = mapped_column(String(200))
    address_line2: Mapped[str | None] = mapped_column(String(200))
    city: Mapped[str | None] = mapped_column(String(100))
    district: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str | None] = mapped_column(String(100))
    postal_code: Mapped[str | None] = mapped_column(String(10))
    contact_email: Mapped[str | None] = mapped_column(String(254))
    contact_phone: Mapped[str | None] = mapped_column(String(16))
    board: Mapped[str | None] = mapped_column(String(40))
    udise_code: Mapped[str | None] = mapped_column(String(11), unique=True)
    application_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    onboarding_completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    suspended_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    suspension_reason: Mapped[str | None] = mapped_column(Text)
    website: Mapped[str | None] = mapped_column(String(200))
    principal_name: Mapped[str | None] = mapped_column(String(120))
    affiliation_number: Mapped[str | None] = mapped_column(String(40))
    established_year: Mapped[int | None] = mapped_column(Integer)


class SchoolApplication(InsertOnlyIdMixin, TimestampMixin, Base):
    """Public registration. Global table (no tenant yet); platform code paths only."""

    __tablename__ = "school_applications"
    __table_args__ = (CheckConstraint(f"status IN {APPLICATION_STATUSES!r}", name="status_valid"),)

    reference_code: Mapped[str] = mapped_column(String(20), unique=True, nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="pending")
    school_name: Mapped[str] = mapped_column(String(200), nullable=False)
    normalized_name: Mapped[str] = mapped_column(String(200), nullable=False)
    address_line1: Mapped[str] = mapped_column(String(200), nullable=False)
    address_line2: Mapped[str | None] = mapped_column(String(200))
    city: Mapped[str] = mapped_column(String(100), nullable=False)
    district: Mapped[str | None] = mapped_column(String(100))
    state: Mapped[str] = mapped_column(String(100), nullable=False)
    postal_code: Mapped[str] = mapped_column(String(10), nullable=False)
    board: Mapped[str | None] = mapped_column(String(40))
    udise_code: Mapped[str | None] = mapped_column(String(11))
    estimated_students: Mapped[int | None] = mapped_column(Integer)
    contact_name: Mapped[str] = mapped_column(String(120), nullable=False)
    contact_role: Mapped[str] = mapped_column(String(80), nullable=False)
    contact_email: Mapped[str] = mapped_column(String(254), nullable=False)
    contact_phone: Mapped[str] = mapped_column(String(16), nullable=False)
    submitted_ip: Mapped[str | None] = mapped_column(INET)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("users.id")
    )
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_reason: Mapped[str | None] = mapped_column(Text)
    school_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True), ForeignKey("schools.id")
    )


class AuditEvent(InsertOnlyIdMixin, TimestampMixin, TenantScopedMixin, Base):
    """Append-only, tenant-scoped. App role: SELECT + INSERT; a trigger blocks UPDATE/DELETE."""

    __tablename__ = "audit_events"
    __table_args__ = (CheckConstraint(f"outcome IN {AUDIT_OUTCOMES!r}", name="outcome_valid"),)

    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    actor_membership_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    actor_role: Mapped[str | None] = mapped_column(String(40))
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(60), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    outcome: Mapped[str] = mapped_column(String(10), nullable=False, server_default="success")
    ip_address: Mapped[str | None] = mapped_column(INET, nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    metadata_: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, server_default="{}"
    )


class PlatformAuditEvent(InsertOnlyIdMixin, TimestampMixin, Base):
    """Append-only platform-scope trail (platform admin actions, authentication events)."""

    __tablename__ = "platform_audit_events"
    __table_args__ = (CheckConstraint(f"outcome IN {AUDIT_OUTCOMES!r}", name="outcome_valid"),)

    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(60), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(64))
    school_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    outcome: Mapped[str] = mapped_column(String(10), nullable=False, server_default="success")
    ip_address: Mapped[str | None] = mapped_column(INET)
    request_id: Mapped[str | None] = mapped_column(String(64))
    summary: Mapped[str | None] = mapped_column(Text)
    metadata_: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, server_default="{}"
    )
