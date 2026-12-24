import type { AnnouncementPriority, Channel, ConversationTopic, DeliveryStatus } from "./communication";
import type { ConcessionKind, FeeCategory, InvoiceStatus, OrderStatus, PaymentStatus, RefundStatus } from "./finance";

/** Amounts are whole minor units (paise) everywhere; every supported currency has two decimals. */
export function formatMoney(minor: number | null | undefined, currency = "INR"): string {
  if (minor === null || minor === undefined) return "—";
  return new Intl.NumberFormat("en-IN", { style: "currency", currency }).format(minor / 100);
}

/**
 * What someone typed as an amount, in minor units, or null if it isn't one. Works on the digits,
 * never on a floating-point number. Also used for percentages (12.5 → 1250 basis points).
 */
export function parseAmount(text: string): number | null {
  const m = /^(\d{1,9})(?:\.(\d{1,2}))?$/.exec(text.trim().replace(/,/g, ""));
  if (!m) return null;
  return Number(m[1]) * 100 + Number((m[2] ?? "").padEnd(2, "0"));
}

/** The amount as it is typed into a field: no symbol, no grouping. */
export const plainAmount = (minor: number): string => `${Math.trunc(minor / 100)}.${String(Math.abs(minor % 100)).padStart(2, "0")}`;
export const percentOf = (bp: number): string => `${String(Number((bp / 100).toFixed(2)))}%`;

export type Tone = "neutral" | "outline" | "primary" | "success" | "warning" | "danger" | "info";

export const INVOICE_STATUS: Record<InvoiceStatus, [string, Tone]> = {
  draft: ["Draft", "outline"],
  issued: ["Due", "info"],
  partially_paid: ["Partly paid", "warning"],
  paid: ["Paid", "success"],
  overdue: ["Overdue", "danger"],
  adjusted: ["Settled by credit", "success"],
  cancelled: ["Cancelled", "neutral"],
};
export const PAYMENT_STATUS: Record<PaymentStatus, [string, Tone]> = {
  pending: ["Awaiting confirmation", "warning"],
  confirmed: ["Received", "success"],
  failed: ["Failed", "danger"],
  cancelled: ["Cancelled", "neutral"],
};
export const REFUND_STATUS: Record<RefundStatus, [string, Tone]> = {
  requested: ["Waiting for approval", "warning"],
  rejected: ["Rejected", "neutral"],
  processing: ["Being processed", "info"],
  processed: ["Completed", "success"],
  failed: ["Failed", "danger"],
};
export const ORDER_STATUS: Record<OrderStatus, [string, Tone]> = {
  created: ["Starting", "info"],
  open: ["Waiting for payment", "warning"],
  paid: ["Paid", "success"],
  failed: ["Not paid", "danger"],
  expired: ["Expired", "neutral"],
  review: ["Being checked by the school", "warning"],
};
export const CONCESSION_KIND: Record<ConcessionKind, string> = {
  sibling: "Sibling",
  scholarship: "Scholarship",
  need: "Need-based",
  merit: "Merit-based",
  staff: "Staff child",
  custom: "Other",
};
export const FEE_CATEGORY: Record<FeeCategory, string> = {
  tuition: "Tuition",
  admission: "Admission",
  exam: "Exam",
  transport: "Transport",
  lab: "Laboratory",
  library: "Library",
  activity: "Activity",
  hostel: "Hostel",
  other: "Other",
};
export const CHANNEL_LABEL: Record<Channel, string> = { email: "Email", sms: "SMS", whatsapp: "WhatsApp" };
export const PRIORITY: Record<AnnouncementPriority, [string, Tone]> = {
  normal: ["Normal", "neutral"],
  important: ["Important", "warning"],
  urgent: ["Urgent", "danger"],
};
export const TOPIC_LABEL: Record<ConversationTopic, string> = {
  academic: "Studies",
  attendance: "Attendance",
  fees: "Fees",
  transport: "Transport",
  wellbeing: "Wellbeing",
  other: "Something else",
};
export const DELIVERY_STATUS: Record<DeliveryStatus, [string, Tone]> = {
  queued: ["Waiting", "info"],
  sending: ["Sending", "info"],
  sent: ["Sent", "info"],
  delivered: ["Delivered", "success"],
  read: ["Read", "success"],
  failed: ["Failed", "danger"],
  bounced: ["Address rejected it", "danger"],
  skipped: ["Not sent", "neutral"],
  unknown: ["Outcome unknown", "warning"],
};
