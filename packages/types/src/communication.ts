// GENERATED from apps/api/app/schemas/communication.py by apps/api/scripts/gen_ops_types.py.
// Do not edit by hand: change the Pydantic schema and regenerate.

export type Channel = "email" | "sms" | "whatsapp";
export type AudienceRole = "teacher" | "student" | "parent" | "accountant" | "school_admin";
export type AudienceScope = "school" | "classes" | "sections" | "students";
export type AnnouncementPriority = "normal" | "important" | "urgent";
export type AnnouncementStatus = "draft" | "scheduled" | "published" | "cancelled" | "archived";
export type ConversationTopic = "academic" | "attendance" | "fees" | "transport" | "wellbeing" | "other";
export type ConversationStatus = "open" | "closed";
export type ReminderKind = "fee_upcoming" | "fee_overdue" | "installment_upcoming" | "exam_upcoming" | "assignment_due" | "announcement_expiring";
export type DeliveryStatus = "queued" | "sending" | "sent" | "delivered" | "read" | "failed" | "bounced" | "skipped" | "unknown";

export interface AnnouncementDetail {
  summary: AnnouncementRow;
  body: string;
  audience: Audience;
  channels: Channel[];
  can_manage: boolean;
  files: AttachmentOut[];
  history: AnnouncementEventOut[];
  deliveries: DeliveryCount[];
}

export interface AnnouncementEventOut {
  event: "created" | "edited" | "scheduled" | "unscheduled" | "published" | "cancelled" | "archived";
  version: number;
  title: string;
  reason: string | null;
  actor_name: string | null;
  created_at: string;
}

export interface AnnouncementInput {
  title: string;
  body: string;
  priority?: AnnouncementPriority;
  requires_ack?: boolean;
  audience: Audience;
  channels?: Channel[];
  expires_at?: string | null;
}

export interface AnnouncementRow {
  id: string;
  title: string;
  priority: AnnouncementPriority;
  status: AnnouncementStatus;
  requires_ack: boolean;
  audience_label: string;
  author_name: string | null;
  publish_at: string | null;
  published_at: string | null;
  expires_at: string | null;
  expired: boolean;
  recipients: number;
  read: number;
  acknowledged: number;
  updated_at: string;
}

export interface AttachmentInput {
  file_name: string;
  data: string;
}

export interface AttachmentOut {
  id: string;
  file_name: string;
  content_type: string;
  byte_size: number;
}

/** Who it is for: these roles, in the whole school or only around the named classes, sections */
export interface Audience {
  roles: AudienceRole[];
  scope?: AudienceScope;
  ids?: string[];
}

export interface AudiencePreview {
  recipients: number;
  by_role: Record<string, number>;
}

export interface ChannelPreference {
  channel: Channel;
  address_hint: string | null;
  offered: boolean;
  allowed: boolean;
  needs_confirmation: boolean;
  blocked: boolean;
  consent_text: string;
}

export interface ChannelState {
  channel: Channel;
  provider: string;
  configured: boolean;
  sends_for_real: boolean;
  note: string;
}

export interface CommunicationSettingsInput {
  parent_messages?: boolean;
  teacher_messages?: boolean;
  email_enabled?: boolean;
  sms_enabled?: boolean;
  whatsapp_enabled?: boolean;
  quiet_from?: string;
  quiet_until?: string;
}

export interface CommunicationSettingsOut {
  parent_messages: boolean;
  teacher_messages: boolean;
  email_enabled: boolean;
  sms_enabled: boolean;
  whatsapp_enabled: boolean;
  quiet_from: string;
  quiet_until: string;
  channels: ChannelState[];
  rules: ReminderRuleOut[];
}

export interface ConfirmEmail {
  code: string;
}

/** Someone the caller may write to about one student. */
export interface ContactOption {
  membership_id: string | null;
  name: string;
  detail: string;
}

/** `can_write` false: `blocked_reason` says why. */
export interface ConversationDetail {
  conversation: ConversationRow;
  messages: MessageOut[];
  can_write: boolean;
  can_escalate: boolean;
  can_close: boolean;
  blocked_reason: string | null;
}

/** A guardian writes to a teacher of the child, or to the office (no teacher). A teacher names */
export interface ConversationInput {
  student_id: string;
  teacher_membership_id?: string | null;
  guardian_membership_id?: string | null;
  topic: ConversationTopic;
  subject: string;
  body: string;
}

export interface ConversationRow {
  id: string;
  student_id: string;
  student_name: string;
  section_label: string | null;
  guardian_name: string;
  teacher_name: string | null;
  topic: ConversationTopic;
  subject: string;
  status: ConversationStatus;
  escalated: boolean;
  unread: boolean;
  last_message_at: string;
}

export interface DeliveryCount {
  channel: Channel;
  status: DeliveryStatus;
  count: number;
}

/** No address, number or message text: only who, what kind and what became of it. */
export interface DeliveryOut {
  id: string;
  recipient_name: string;
  kind: string;
  channel: Channel;
  template: string;
  status: DeliveryStatus;
  reason: string | null;
  provider: string | null;
  attempts: number;
  created_at: string;
  sent_at: string | null;
  delivered_at: string | null;
}

export interface DeliveryPage {
  items: DeliveryOut[];
  total: number;
  page: number;
  page_size: number;
  counts: DeliveryCount[];
}

export interface ExplanationInput {
  reason: string;
}

export interface MessageInput {
  body: string;
  files?: AttachmentInput[];
}

export interface MessageOut {
  id: string;
  kind: "message" | "event";
  sender_name: string;
  sender_role: "parent" | "teacher" | "school_admin";
  mine: boolean;
  body: string;
  files: AttachmentOut[];
  created_at: string;
}

/** An announcement as its reader sees it. */
export interface MyAnnouncement {
  id: string;
  title: string;
  body: string;
  priority: AnnouncementPriority;
  requires_ack: boolean;
  author_name: string | null;
  published_at: string;
  expires_at: string | null;
  read: boolean;
  acknowledged: boolean;
  files: AttachmentOut[];
}

export interface PreferenceInput {
  channel: Channel;
  allowed: boolean;
}

/** Now, or at a time in the future. */
export interface PublishInput {
  at?: string | null;
}

export interface RecipientRow {
  name: string;
  role: AudienceRole;
  read_at: string | null;
  acknowledged_at: string | null;
}

/** `offsets`: days before the date (after it for `fee_overdue`). */
export interface ReminderRuleInput {
  kind: ReminderKind;
  enabled: boolean;
  offsets: number[];
  channels?: Channel[];
}

export interface ReminderRuleOut {
  kind: ReminderKind;
  enabled: boolean;
  offsets: number[];
  channels: Channel[];
}

export interface TemplateOut {
  key: string;
  version: number;
  purpose: string;
  text: string;
  variables: string[];
  sms_mapped: boolean;
  whatsapp_mapped: boolean;
}

export interface WritableStudent {
  student_id: string;
  student_name: string;
  section_label: string | null;
  contacts: ContactOption[];
}
