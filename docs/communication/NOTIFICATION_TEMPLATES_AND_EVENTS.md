# Notification Templates and Event Catalogue

**Implementation:** `apps/api/app/services/outbound.py`, `apps/api/app/services/notices.py`, `apps/api/app/services/reminders.py`

## 1. Template Privacy Policy

Every external template in `outbound.TEMPLATES` allows **only** `variables = ("school",)`.

- **Allowed:** School display name (`{school}`).
- **Forbidden in external SMS / WhatsApp / Email bodies:** Student names, parent names, class/section, marks/grades, fee amounts, invoice numbers, phone numbers, or sensitive medical/disciplinary notes.
- **Versioning:** Because India DLT (SMS) and Meta (WhatsApp) approve template text word-for-word, changing copy requires incrementing `version` and registering the new approved template ID in environment configuration.

## 2. Approved External Templates (`outbound.TEMPLATES`)

| Template Key | Version | Purpose | Canonical Text | Allowed Variables |
|---|---|---|---|---|
| `fee_invoice` | 1 | New fee invoice issued | `{school}: a new fee invoice is ready. Sign in to SchoolOS.` | `school` |
| `fee_reminder` | 1 | Upcoming or overdue fee reminder | `{school}: a fee payment needs your attention. Sign in to SchoolOS.` | `school` |
| `payment_update` | 1 | Payment confirmed, failed, or refund processed | `{school}: there is an update on a fee payment. Sign in to SchoolOS.` | `school` |
| `announcement` | 1 | School or class announcement published / expiring | `{school}: there is a new announcement. Sign in to SchoolOS.` | `school` |
| `academic_update` | 1 | Assignments, exam schedules, marks, report cards | `{school}: there is a new academic update. Sign in to SchoolOS.` | `school` |
| `school_message` | 1 | New reply in parent–school conversation | `{school}: you have a new message. Sign in to SchoolOS.` | `school` |

## 3. Event Catalogue (`TEMPLATE_OF_KIND`)

| Event Kind | Trigger | In-App Notice | External Template Key | Deep Link Target |
|---|---|---|---|---|
| `fee_invoice` | Fee invoice issued | ✅ | `fee_invoice` | `/app/fees/invoices/{id}` |
| `fee_reminder` | Scheduled `fee_upcoming` or `fee_overdue` rule | ✅ | `fee_reminder` | `/app/fees` |
| `installment_upcoming` | Scheduled upcoming installment rule | ✅ | `fee_reminder` | `/app/fees` |
| `payment_received` | Payment confirmed (manual, cheque cleared, or gateway) | ✅ | `payment_update` | `/app/fees` |
| `payment_failed` | Gateway payment failed or cheque bounced | ✅ | `payment_update` | `/app/fees` |
| `refund_processed` | Refund approved and processed | ✅ | `payment_update` | `/app/fees` |
| `announcement` | Announcement published to audience | ✅ | `announcement` | `/app/announcements` |
| `announcement_expiring` | Scheduled announcement expiry reminder | ✅ | `announcement` | `/app/announcements` |
| `message` | New message in parent–school conversation | ✅ | `school_message` | `/app/messages?id={id}` |
| `assignment` | Assignment published | ✅ | `academic_update` | `/app/assignments/{id}` |
| `assignment_due` | Upcoming assignment deadline | ✅ | `academic_update` | `/app/assignments/{id}` |
| `exam_schedule` | Examination schedule published / updated | ✅ | `academic_update` | `/app/exams/{id}` |
| `exam_reminder` | Upcoming examination reminder | ✅ | `academic_update` | `/app/exams/{id}` |
| `results` | Exam marks/results published | ✅ | `academic_update` | `/app/results` |
| `report_card` | Report card published | ✅ | `academic_update` | `/app/report-cards/{id}` |
| `leave` | Leave request submitted / approved / rejected | ✅ | In-app only | `/app/leave` |

## 4. Consent, Channels & Delivery States

- **Consent (`contact_preferences`):** Each user controls `email_opt_in`, `sms_opt_in`, and `whatsapp_opt_in` (recorded with `consent_version = "2026-12"` and timestamp). WhatsApp defaults to opted-out until explicit parent opt-in.
- **Verified recipients only:** Sensitive account and financial notifications are dispatched only to verified guardian phone numbers / verified email addresses.
- **Delivery states (`message_deliveries.status`):** `queued` → `sending` → `sent` → `delivered` | `failed` | `bounced` | `unknown`.
- **Bounce handling:** Hard bounces from Amazon SES/SNS mark the delivery `bounced` and suppress further sends to that address until updated.
