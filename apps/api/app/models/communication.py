"""M4 communication (migration 0007): announcements, parent-school conversations, contact choices
and the log of messages sent outside the app."""

import uuid
from datetime import time
from typing import Annotated

from sqlalchemy import (
    BigInteger,
    FetchedValue,
    ForeignKey,
    Identity,
    LargeBinary,
    SmallInteger,
    String,
)
from sqlalchemy.dialects.postgresql import ARRAY, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TenantScopedMixin, TimestampMixin
from app.models.academics import Created, Json, Moment

Minor = Annotated[int, mapped_column(BigInteger)]


class CommunicationSettings(TimestampMixin, Base):
    __tablename__ = "communication_settings"

    school_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("schools.id"), primary_key=True)
    parent_messages: Mapped[bool] = mapped_column(default=True)
    teacher_messages: Mapped[bool] = mapped_column(default=True)
    email_enabled: Mapped[bool] = mapped_column(default=False)
    sms_enabled: Mapped[bool] = mapped_column(default=False)
    whatsapp_enabled: Mapped[bool] = mapped_column(default=False)
    quiet_from: Mapped[time] = mapped_column(server_default=FetchedValue())
    quiet_until: Mapped[time] = mapped_column(server_default=FetchedValue())
    updated_by: Mapped[uuid.UUID | None]


class ReminderRule(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "reminder_rules"

    kind: Mapped[str]
    enabled: Mapped[bool] = mapped_column(default=False)
    offsets: Mapped[list[int]] = mapped_column(ARRAY(SmallInteger))
    channels: Mapped[list[str]] = mapped_column(ARRAY(String), server_default=FetchedValue())
    updated_by: Mapped[uuid.UUID | None]


class Announcement(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "announcements"

    title: Mapped[str]
    body: Mapped[str]
    priority: Mapped[str] = mapped_column(default="normal")
    requires_ack: Mapped[bool] = mapped_column(default=False)
    audience: Mapped[Json]
    channels: Mapped[list[str]] = mapped_column(ARRAY(String), server_default=FetchedValue())
    status: Mapped[str] = mapped_column(default="draft")
    version: Mapped[int] = mapped_column(default=1)
    publish_at: Mapped[Moment | None]
    published_at: Mapped[Moment | None]
    expires_at: Mapped[Moment | None]
    created_by_user_id: Mapped[uuid.UUID]
    created_by_membership_id: Mapped[uuid.UUID]


class AnnouncementRecipient(IdMixin, TenantScopedMixin, Base):
    __tablename__ = "announcement_recipients"

    announcement_id: Mapped[uuid.UUID]
    membership_id: Mapped[uuid.UUID]
    student_ids: Mapped[list[uuid.UUID]] = mapped_column(
        ARRAY(UUID(as_uuid=True)), server_default=FetchedValue()
    )
    read_at: Mapped[Moment | None]
    acknowledged_at: Mapped[Moment | None]
    created_at: Mapped[Created] = mapped_column(server_default=FetchedValue())


class AnnouncementEvent(IdMixin, TenantScopedMixin, Base):
    __tablename__ = "announcement_events"

    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True))
    announcement_id: Mapped[uuid.UUID]
    event: Mapped[str]
    version: Mapped[int]
    content: Mapped[Json]
    reason: Mapped[str | None]
    actor_user_id: Mapped[uuid.UUID | None]
    created_at: Mapped[Created] = mapped_column(server_default=FetchedValue())


class Conversation(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "conversations"

    student_id: Mapped[uuid.UUID]
    parent_membership_id: Mapped[uuid.UUID]
    parent_role: Mapped[str] = mapped_column(default="parent")
    teacher_membership_id: Mapped[uuid.UUID | None]
    teacher_role: Mapped[str] = mapped_column(default="teacher")
    topic: Mapped[str]
    subject: Mapped[str]
    status: Mapped[str] = mapped_column(default="open")
    escalated_at: Mapped[Moment | None]
    escalated_by: Mapped[uuid.UUID | None]
    closed_at: Mapped[Moment | None]
    closed_by: Mapped[uuid.UUID | None]
    last_message_at: Mapped[Moment] = mapped_column(server_default=FetchedValue())


class Message(IdMixin, TenantScopedMixin, Base):
    __tablename__ = "messages"

    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True))
    conversation_id: Mapped[uuid.UUID]
    kind: Mapped[str] = mapped_column(default="message")
    sender_membership_id: Mapped[uuid.UUID]
    sender_role: Mapped[str]
    body: Mapped[str]
    created_at: Mapped[Created] = mapped_column(server_default=FetchedValue())


class ConversationRead(Base):
    __tablename__ = "conversation_reads"

    school_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("schools.id"), primary_key=True)
    conversation_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    membership_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    last_seq: Mapped[Minor]


class CommunicationFile(IdMixin, TenantScopedMixin, Base):
    __tablename__ = "communication_files"

    announcement_id: Mapped[uuid.UUID | None]
    message_id: Mapped[uuid.UUID | None]
    file_name: Mapped[str]
    content_type: Mapped[str]
    byte_size: Mapped[int]
    sha256: Mapped[str]
    data: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    stored_object_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    scan_status: Mapped[str] = mapped_column(default="clean")
    uploaded_by: Mapped[uuid.UUID]
    created_at: Mapped[Created] = mapped_column(server_default=FetchedValue())


class ContactPreference(IdMixin, TenantScopedMixin, Base):
    __tablename__ = "contact_preferences"

    membership_id: Mapped[uuid.UUID]
    channel: Mapped[str]
    allowed: Mapped[bool]
    changed_by: Mapped[uuid.UUID | None]
    changed_at: Mapped[Moment] = mapped_column(server_default=FetchedValue())
    notice_version: Mapped[str]
    verified_for: Mapped[str | None]
    blocked_reason: Mapped[str | None]
    blocked_at: Mapped[Moment | None]


class MessageDelivery(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "message_deliveries"

    membership_id: Mapped[uuid.UUID]
    kind: Mapped[str]
    channel: Mapped[str]
    template_key: Mapped[str]
    template_version: Mapped[int]
    dedupe_key: Mapped[str]
    link: Mapped[str | None]
    status: Mapped[str] = mapped_column(default="queued")
    reason: Mapped[str | None]
    provider: Mapped[str | None]
    provider_message_id: Mapped[str | None]
    attempts: Mapped[int] = mapped_column(default=0)
    sent_at: Mapped[Moment | None]
    delivered_at: Mapped[Moment | None]
