# M4 Communication Architecture

**Status:** Implemented on `feat/m4-finance-communications` (migration `0007`).  
**Companion docs:** [Notification Templates & Events](./NOTIFICATION_TEMPLATES_AND_EVENTS.md) · [MSG91 SMS](../integrations/SMS_PROVIDER_MSG91.md) · [WhatsApp Cloud API](../integrations/WHATSAPP_CLOUD.md) · [Amazon SES Email](../integrations/EMAIL_SES.md)

## 1. Core Principles

1. **Domain events are independent of message delivery:** An invoice, payment, announcement, or message exists in the database regardless of whether an external SMS/WhatsApp/email succeeds or fails. Delivery failures never roll back or alter financial transactions.
2. **Privacy by construction:** External notifications (SMS, WhatsApp, email) never contain student names, fee amounts, marks, phone numbers, or sensitive details. They state only which school has an update and direct the recipient to sign into SchoolOS.
3. **Zero unauthorized child-adult messaging:** Students cannot privately message adults or unknown users. Parent–school conversations are strictly anchored to a verified guardian–student relationship, and teachers can only communicate with verified guardians of students in their actively assigned sections.
4. **No duplicate external sends:** Each outbound delivery row (`message_deliveries`) is transitioned to `sending` and committed **before** invoking the external provider. If the worker crashes mid-call, the row transitions to `unknown` rather than blindly sending a duplicate SMS/WhatsApp message.
5. **Development safety:** In `development` and `test` modes, SMS, WhatsApp, and Email write only to Redis dev outboxes — zero real messages leave the machine.

## 2. Subsystems

### A. Announcement Management (`announcements.py`, `services/announcements.py`)
- **Audience targeting:** Entire school, specific classes, specific sections, teachers, students, parents, specific verified guardians, or role combinations. Teachers with `notices.publish` are restricted to their assigned sections; `school_admin` (`notices.manage`) can target any school audience.
- **Lifecycle:** `draft` → `scheduled` (cancellable before publish) → `published` (immutable content; recipients resolved into `announcement_recipients`) → `archived` / `expired`.
- **Features:** Priority levels, expiry date, attachments (`communication_files`, type-sniffed & access-controlled), acknowledgement tracking (`requires_ack`, `read_at`, `acknowledged_at`), and append-only `announcement_events` audit history.
- **Visibility:** Users see only published announcements whose `announcement_recipients` includes their active membership.

### B. Parent–School Communication (`conversations.py`)
- **Participants:** Verified parents (`messages.linked_children`), teachers assigned to the child's active section (`messages.assigned_classes`), and school administrators (`messages.oversee`).
- **Safety boundaries:**
  - Parents can start enquiries only for their own verified children.
  - Teachers see and reply only to conversations for students in their assigned sections.
  - Students have no access to conversations (`403`).
  - Administrators have oversight, escalation (`escalated`), and closure (`closed`) controls.
- **Messages & attachments:** `messages` is append-only; attachments are scoped strictly to conversation participants and school admins.

### C. In-App Notification Center (`notifications.py`, `services/notices.py`)
- Central feed of all academic, finance, leave, announcement, and conversation events.
- Supports unread count, read/unread toggle, mark all as read, deep links to the relevant web/mobile screen, and per-user channel preferences (`contact_preferences`).

### D. Scheduled Reminders & Worker Reliability (`services/reminders.py`, `services/jobs.py`, `services/outbound.py`)
- **Configurable rules (`reminder_rules`):** Per-school rules for the 6 implemented reminder kinds: `fee_upcoming`, `fee_overdue`, `installment_upcoming`, `exam_upcoming`, `assignment_due`, and `announcement_expiring`.
- **Execution:** Runs inside the existing PostgreSQL transactional outbox worker (`python -m app.cli run-worker`) using `SELECT ... FOR UPDATE SKIP LOCKED`.
- **Reliability & rate controls:**
  - Idempotent `dedupe_key` per `(school_id, dedupe_key, membership_id, channel)`.
  - Exponential backoff up to `MAX_ATTEMPTS = 5`, after which failed jobs remain visible in the admin communication dashboard (`/app/school/communication`) for inspection and authorized manual retry.
  - School quiet hours (in `schools.timezone`) defer non-urgent outbound messages until the next open window.
  - Per-person daily cap (`PERSON_DAILY_LIMIT = 10` per channel) and separate SMS notice hourly/daily budgets (`SCHOOLOS_SMS_NOTICE_HOURLY_BUDGET=200`, `SCHOOLOS_SMS_NOTICE_DAILY_BUDGET=1000`) protect sign-in OTP capacity.
  - Worker health & delivery history visible to school admins in `/app/school/communication`.
