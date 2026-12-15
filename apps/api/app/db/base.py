"""Declarative base and model conventions.

Conventions (see docs/DATABASE_DESIGN.md):
- snake_case plural table names; UUID primary keys generated server-side.
- created_at / updated_at timestamptz on every table.
- Every tenant-owned table inherits TenantScopedMixin and gets an RLS policy
  in its migration (`enable_tenant_rls`).
"""

import uuid
from datetime import datetime
from typing import Any, ClassVar

from sqlalchemy import DateTime, ForeignKey, MetaData, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import DeclarativeBase, Mapped, declared_attr, mapped_column

NAMING_CONVENTION = {
    "ix": "ix_%(table_name)s_%(column_0_N_name)s",
    "uq": "uq_%(table_name)s_%(column_0_N_name)s",
    "ck": "ck_%(table_name)s_%(constraint_name)s",
    "fk": "fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s",
    "pk": "pk_%(table_name)s",
}


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention=NAMING_CONVENTION)


class IdMixin:
    """Ids are generated here rather than by the column's database default (which still
    exists for plain SQL): SQLAlchemy can then insert many rows in one statement."""

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


class InsertOnlyIdMixin:
    """For rows inserted from a scope that may not read them back (public registration,
    audit writes, a school creating a not-yet-member user). The id is generated
    client-side and server defaults are not fetched, so INSERT issues no RETURNING clause
    (RETURNING requires SELECT access under row-level security)."""

    __mapper_args__: ClassVar[dict[str, Any]] = {"eager_defaults": False}

    id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), primary_key=True, default=uuid.uuid4)


class TimestampMixin:
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now(), nullable=False
    )


class TenantScopedMixin:
    """Rows owned by exactly one school. school_id is always set server-side from
    the authenticated membership — never taken from client input."""

    @declared_attr
    def school_id(cls) -> Mapped[uuid.UUID]:
        return mapped_column(
            UUID(as_uuid=True),
            ForeignKey("schools.id", ondelete="RESTRICT"),
            nullable=False,
            index=True,
        )
