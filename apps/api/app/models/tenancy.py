"""P0 foundation tables: the tenant registry and the audit trail.
Business tables (users, students, attendance, …) arrive in P1/P2."""

import uuid
from typing import Any

from sqlalchemy import CheckConstraint, String, Text
from sqlalchemy.dialects.postgresql import INET, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TenantScopedMixin, TimestampMixin

SCHOOL_STATUSES = ("pending_review", "active", "suspended", "rejected", "archived")


class School(IdMixin, TimestampMixin, Base):
    """A tenant. Created by open registration in `pending_review`; a platform admin approves it."""

    __tablename__ = "schools"
    __table_args__ = (CheckConstraint(f"status IN {SCHOOL_STATUSES!r}", name="status_valid"),)

    slug: Mapped[str] = mapped_column(String(63), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, server_default="pending_review")
    timezone: Mapped[str] = mapped_column(String(64), nullable=False, server_default="Asia/Kolkata")
    locale: Mapped[str] = mapped_column(String(16), nullable=False, server_default="en-IN")


class AuditEvent(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    """Append-only record of sensitive actions. The app role may INSERT/SELECT only."""

    __tablename__ = "audit_events"

    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True), nullable=True)
    action: Mapped[str] = mapped_column(String(100), nullable=False)
    entity_type: Mapped[str] = mapped_column(String(60), nullable=False)
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ip_address: Mapped[str | None] = mapped_column(INET, nullable=True)
    request_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    # Changed field NAMES and non-sensitive metadata only — never raw personal data.
    metadata_: Mapped[dict[str, Any]] = mapped_column(
        "metadata", JSONB, nullable=False, server_default="{}"
    )
