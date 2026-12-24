"""M4 communication API contracts: announcements, conversations, reminders, contact choices and
delivery history. Request bodies are `Strict`. Mirrored in packages/types/src/communication.ts."""

import uuid
from datetime import datetime, time
from typing import Annotated, Literal

from pydantic import BaseModel, Field, field_validator, model_validator

from app.schemas.common import Strict

Channel = Literal["email", "sms", "whatsapp"]
AudienceRole = Literal["teacher", "student", "parent", "accountant", "school_admin"]
AudienceScope = Literal["school", "classes", "sections", "students"]
AnnouncementPriority = Literal["normal", "important", "urgent"]
AnnouncementStatus = Literal["draft", "scheduled", "published", "cancelled", "archived"]
ConversationTopic = Literal["academic", "attendance", "fees", "transport", "wellbeing", "other"]
ConversationStatus = Literal["open", "closed"]
ReminderKind = Literal[
    "fee_upcoming",
    "fee_overdue",
    "installment_upcoming",
    "exam_upcoming",
    "assignment_due",
    "announcement_expiring",
]
DeliveryStatus = Literal[
    "queued", "sending", "sent", "delivered", "read", "failed", "bounced", "skipped", "unknown"
]

Title = Annotated[str, Field(min_length=2, max_length=160)]
Explanation = Annotated[str, Field(min_length=3, max_length=500)]


def _unique[T](v: list[T]) -> list[T]:
    return list(dict.fromkeys(v))


# ---- announcements -----------------------------------------------------------------------------


class Audience(Strict):
    """Who it is for: these roles, in the whole school or only around the named classes, sections
    or students. `parent` always means guardians with a verified link."""

    roles: list[AudienceRole] = Field(min_length=1, max_length=5)
    scope: AudienceScope = "school"
    ids: list[uuid.UUID] = Field(default_factory=list, max_length=300)

    _roles = field_validator("roles")(_unique)
    _ids = field_validator("ids")(_unique)

    @model_validator(mode="after")
    def _consistent(self) -> "Audience":
        if (self.scope == "school") != (not self.ids):
            raise ValueError("Choose the classes, sections or students.")
        if self.scope != "school" and {"accountant", "school_admin"} & set(self.roles):
            raise ValueError("Office staff can only be addressed school-wide.")
        return self


class AnnouncementInput(Strict):
    title: Title
    body: str = Field(min_length=1, max_length=10_000)
    priority: AnnouncementPriority = "normal"
    requires_ack: bool = False
    audience: Audience
    channels: list[Channel] = Field(default_factory=list, max_length=3)
    expires_at: datetime | None = None

    _channels = field_validator("channels")(_unique)

    @field_validator("expires_at")
    @classmethod
    def _zone(cls, v: datetime | None) -> datetime | None:
        if v is not None and (v.tzinfo is None or not 2000 <= v.year <= 2100):
            raise ValueError("Enter a date and time with its time zone.")
        return v


class PublishInput(Strict):
    """Now, or at a time in the future."""

    at: datetime | None = None

    @field_validator("at")
    @classmethod
    def _zone(cls, v: datetime | None) -> datetime | None:
        if v is not None and (v.tzinfo is None or not 2000 <= v.year <= 2100):
            raise ValueError("Enter a date and time with its time zone.")
        return v


class ExplanationInput(Strict):
    reason: Explanation


class AttachmentInput(Strict):
    file_name: str = Field(min_length=1, max_length=160)
    data: str = Field(min_length=4, max_length=7_500_000)  # base64


class AttachmentOut(BaseModel):
    id: uuid.UUID
    file_name: str
    content_type: str
    byte_size: int


class AudiencePreview(BaseModel):
    recipients: int
    by_role: dict[str, int]


class AnnouncementRow(BaseModel):
    id: uuid.UUID
    title: str
    priority: AnnouncementPriority
    status: AnnouncementStatus
    requires_ack: bool
    audience_label: str
    author_name: str | None
    publish_at: datetime | None
    published_at: datetime | None
    expires_at: datetime | None
    expired: bool
    recipients: int
    read: int
    acknowledged: int
    updated_at: datetime


class AnnouncementEventOut(BaseModel):
    event: Literal[
        "created", "edited", "scheduled", "unscheduled", "published", "cancelled", "archived"
    ]
    version: int
    title: str
    reason: str | None
    actor_name: str | None
    created_at: datetime


class DeliveryCount(BaseModel):
    channel: Channel
    status: DeliveryStatus
    count: int


class AnnouncementDetail(BaseModel):
    summary: AnnouncementRow
    body: str
    audience: Audience
    channels: list[Channel]
    can_manage: bool
    files: list[AttachmentOut]
    history: list[AnnouncementEventOut]
    deliveries: list[DeliveryCount]


class RecipientRow(BaseModel):
    name: str
    role: AudienceRole
    read_at: datetime | None
    acknowledged_at: datetime | None


class MyAnnouncement(BaseModel):
    """An announcement as its reader sees it."""

    id: uuid.UUID
    title: str
    body: str
    priority: AnnouncementPriority
    requires_ack: bool
    author_name: str | None
    published_at: datetime
    expires_at: datetime | None
    read: bool
    acknowledged: bool
    files: list[AttachmentOut]


# ---- conversations -----------------------------------------------------------------------------


class ConversationInput(Strict):
    """A guardian writes to a teacher of the child, or to the office (no teacher). A teacher names
    the guardian."""

    student_id: uuid.UUID
    teacher_membership_id: uuid.UUID | None = None
    guardian_membership_id: uuid.UUID | None = None
    topic: ConversationTopic
    subject: Title
    body: str = Field(min_length=1, max_length=4000)


class MessageInput(Strict):
    body: str = Field(min_length=1, max_length=4000)
    files: list[AttachmentInput] = Field(default_factory=list, max_length=3)


class ContactOption(BaseModel):
    """Someone the caller may write to about one student."""

    membership_id: uuid.UUID | None  # None: the school office
    name: str
    detail: str


class WritableStudent(BaseModel):
    student_id: uuid.UUID
    student_name: str
    section_label: str | None
    contacts: list[ContactOption]


class ConversationRow(BaseModel):
    id: uuid.UUID
    student_id: uuid.UUID
    student_name: str
    section_label: str | None
    guardian_name: str
    teacher_name: str | None  # None: the school office
    topic: ConversationTopic
    subject: str
    status: ConversationStatus
    escalated: bool
    unread: bool
    last_message_at: datetime


class MessageOut(BaseModel):
    id: uuid.UUID
    kind: Literal["message", "event"]
    sender_name: str
    sender_role: Literal["parent", "teacher", "school_admin"]
    mine: bool
    body: str
    files: list[AttachmentOut]
    created_at: datetime


class ConversationDetail(BaseModel):
    """`can_write` false: `blocked_reason` says why."""

    conversation: ConversationRow
    messages: list[MessageOut]
    can_write: bool
    can_escalate: bool
    can_close: bool
    blocked_reason: str | None


# ---- settings, reminders, preferences, delivery history ----------------------------------------


class ChannelState(BaseModel):
    channel: Channel
    provider: str
    configured: bool
    sends_for_real: bool
    note: str


class CommunicationSettingsInput(Strict):
    parent_messages: bool = True
    teacher_messages: bool = True
    email_enabled: bool = False
    sms_enabled: bool = False
    whatsapp_enabled: bool = False
    quiet_from: time = time(20, 0)
    quiet_until: time = time(8, 0)


class ReminderRuleInput(Strict):
    """`offsets`: days before the date (after it for `fee_overdue`)."""

    kind: ReminderKind
    enabled: bool
    offsets: list[Annotated[int, Field(ge=0, le=90)]] = Field(min_length=1, max_length=6)
    channels: list[Channel] = Field(default_factory=list, max_length=3)

    _offsets = field_validator("offsets")(lambda v: sorted(set(v)))
    _channels = field_validator("channels")(_unique)

    @model_validator(mode="after")
    def _one_day_before(self) -> "ReminderRuleInput":
        if self.kind == "assignment_due" and min(self.offsets) < 2:
            raise ValueError("Everyone is already reminded the day before. Choose 2 or more days.")
        if self.kind == "fee_overdue" and min(self.offsets) < 1:
            raise ValueError("A fee is overdue from the day after its due date.")
        return self


class ReminderRuleOut(BaseModel):
    kind: ReminderKind
    enabled: bool
    offsets: list[int]
    channels: list[Channel]


class CommunicationSettingsOut(BaseModel):
    parent_messages: bool
    teacher_messages: bool
    email_enabled: bool
    sms_enabled: bool
    whatsapp_enabled: bool
    quiet_from: time
    quiet_until: time
    channels: list[ChannelState]
    rules: list[ReminderRuleOut]


class DeliveryOut(BaseModel):
    """No address, number or message text: only who, what kind and what became of it."""

    id: uuid.UUID
    recipient_name: str
    kind: str
    channel: Channel
    template: str
    status: DeliveryStatus
    reason: str | None
    provider: str | None
    attempts: int
    created_at: datetime
    sent_at: datetime | None
    delivered_at: datetime | None


class DeliveryPage(BaseModel):
    items: list[DeliveryOut]
    total: int
    page: int
    page_size: int
    counts: list[DeliveryCount]


class ChannelPreference(BaseModel):
    channel: Channel
    address_hint: str | None
    offered: bool  # the school uses it and the person has an address
    allowed: bool
    needs_confirmation: bool  # an email address that was never confirmed
    blocked: bool  # the provider reported that the address doesn't work
    consent_text: str


class PreferenceInput(Strict):
    channel: Channel
    allowed: bool


class ConfirmEmail(Strict):
    code: str = Field(pattern=r"^\d{6}$")


class TemplateOut(BaseModel):
    key: str
    version: int
    purpose: str
    text: str
    variables: list[str]
    sms_mapped: bool
    whatsapp_mapped: bool
