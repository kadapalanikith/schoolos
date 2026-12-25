"""M5 models (migration 0008): secure object storage, download audits, verifiable parental
consent, and privacy / data-principal requests."""

import uuid
from datetime import date

from sqlalchemy import FetchedValue, String
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TenantScopedMixin, TimestampMixin
from app.models.academics import Created, Moment


class StoredObject(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "stored_objects"

    storage_backend: Mapped[str] = mapped_column(String(24), default="local_encrypted")
    object_key: Mapped[str] = mapped_column(String(255))
    encryption_key_id: Mapped[str] = mapped_column(String(120), default="local-v1")
    original_name: Mapped[str] = mapped_column(String(255))
    content_type: Mapped[str] = mapped_column(String(120))
    size_bytes: Mapped[int]
    sha256: Mapped[str] = mapped_column(String(64))
    scan_status: Mapped[str] = mapped_column(String(20), default="quarantined")
    scan_engine: Mapped[str] = mapped_column(String(32), default="signature")
    scan_detail: Mapped[str | None] = mapped_column(String(500), default=None)
    scanned_at: Mapped[Moment | None] = mapped_column(default=None)
    uploaded_by_user_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    entity_type: Mapped[str] = mapped_column(String(32), default="other")
    entity_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    retention_until: Mapped[Moment | None] = mapped_column(default=None)
    deleted_at: Mapped[Moment | None] = mapped_column(default=None)


class FileDownloadAudit(IdMixin, TenantScopedMixin, Base):
    __tablename__ = "file_download_audits"

    stored_object_id: Mapped[uuid.UUID]
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    actor_role: Mapped[str | None] = mapped_column(String(32), default=None)
    ip: Mapped[str | None] = mapped_column(String(64), default=None)
    outcome: Mapped[str] = mapped_column(String(32))
    created_at: Mapped[Created] = mapped_column(server_default=FetchedValue())


class GuardianConsent(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "guardian_consents"

    guardian_user_id: Mapped[uuid.UUID]
    student_id: Mapped[uuid.UUID]
    purpose: Mapped[str] = mapped_column(String(40))
    policy_version: Mapped[str] = mapped_column(String(32))
    status: Mapped[str] = mapped_column(String(16), default="granted")
    verification_method: Mapped[str] = mapped_column(String(32), default="verified_guardian_link")
    granted_at: Mapped[Moment] = mapped_column(server_default=FetchedValue())
    withdrawn_at: Mapped[Moment | None] = mapped_column(default=None)
    ip: Mapped[str | None] = mapped_column(String(64), default=None)


class PrivacyRequest(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "privacy_requests"

    requester_user_id: Mapped[uuid.UUID]
    student_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    request_type: Mapped[str] = mapped_column(String(24))
    status: Mapped[str] = mapped_column(String(16), default="submitted")
    description: Mapped[str] = mapped_column(String(2000))
    resolution_note: Mapped[str | None] = mapped_column(String(2000), default=None)
    handled_by_user_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    due_on: Mapped[date | None] = mapped_column(default=None)
    resolved_at: Mapped[Moment | None] = mapped_column(default=None)
