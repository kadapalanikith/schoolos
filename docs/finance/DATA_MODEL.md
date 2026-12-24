# M4 Financial & Communication Data Model

**Migration:** `apps/api/alembic/versions/20261216_0007_finance_communication.py` (`0006 → 0007`)  
**ORM Models:** `apps/api/app/models/finance.py`, `apps/api/app/models/communication.py`

## 1. Cross-Cutting Database Guarantees

Every one of the **32 new tables** in migration `0007` enforces:

1. **Forced Row-Level Security (`FORCE ROW LEVEL SECURITY`):** Accessible only to rows matching `current_setting('app.school_id')::uuid` under the non-owner runtime role `schoolos_app` (unless running in explicit platform scope for migrations/worker routing).
2. **Composite Tenant-Safe Foreign Keys:** Every cross-table reference includes `school_id` (e.g., `FOREIGN KEY (school_id, student_id) REFERENCES students (school_id, id)`), preventing cross-tenant linkage even if application logic had a bug.
3. **Append-Only Tables (UPDATE/DELETE blocked by trigger):**
   - `fee_invoice_lines`
   - `fee_allocations`
   - `fee_ledger_entries`
   - `fee_receipts`
   - `fee_reconciliations`
   - `announcement_events`
   - `messages`
4. **Immutability State-Guard Triggers:**
   - Issued invoices cannot have monetary fields or status silently mutated outside allowed transitions.
   - Confirmed payments, approved credits, and processed refunds are immutable once finalized.
   - Published announcements cannot have their title, body, or audience edited.
5. **Ledger & Allocation Integrity:**
   - Every monetary amount is `bigint` in integer minor units (capped at `MAX_MINOR = 100_000_000_000` paise = ₹100 crore).
   - `fee_accounts` provides a single lockable row `(school_id, student_id)` acquired with `SELECT ... FOR UPDATE` before any billing, payment, allocation, credit, or refund mutation.
   - Database constraints ensure an invoice is never allocated beyond its total and a payment is never allocated beyond its amount.
   - Unique provider payment IDs and unique provider webhook event IDs prevent duplicate crediting.
6. **Role Constraint Update:** `memberships.role` check constraint extended to include `'accountant'` alongside `'school_admin'`, `'teacher'`, `'student'`, and `'parent'`.

## 2. Finance Tables (21 Tables)

| Table | Purpose | Key Constraints / Immutability |
|---|---|---|
| `finance_settings` | Per-school currency, numbering prefixes/padding, fiscal year start, tax label/reg, categories, payment methods, online payment rules, `second_approver`, `students_see_fees` | PK `(school_id)`; ISO 4217 currency regex; method allowlist |
| `document_counters` | Concurrency-safe sequential counters per `(school_id, kind, period)` | PK `(school_id, kind, period)`; `kind` in `invoice/receipt/credit/refund` |
| `fee_heads` | School-defined fee heads (`tuition`, `admission`, `exam`, `transport`, `lab`, `library`, `activity`, `hostel`, `other`) + `tax_rate_bp` | Case-insensitive unique name per school; archive-only |
| `fee_accounts` | Per-student financial account & lock target; stores `student_category` and `admission_category` | PK `(school_id, student_id)` |
| `fee_plans` | Versioned fee structures scoped to academic year, optional class/section/categories, frequency, effective dates, late-fee config | `status` in `draft/active/archived`; activation requires `activated_by`; `previous_plan_id` chain |
| `fee_plan_items` | Fee heads & amounts attached to a plan (`charged`: `every` or `first`) | Unique `(school_id, plan_id, head_id)`; editable while plan is `draft` |
| `fee_plan_installments` | Ordered billing schedule (`position`, `label`, `issue_on`, `due_on`) | Unique `(school_id, plan_id, position)`; `due_on >= issue_on` |
| `fee_assignments` | Links students to fee plans with effective dates and audit trail | Composite FKs to `students`, `fee_plans`, `academic_years` |
| `fee_concessions` | Student-specific concessions/scholarships/waivers with approval workflow | `status` in `pending/approved/rejected/revoked`; records requester, approver, reason, timestamps |
| `fee_invoices` | Issued/draft student invoices with snapshotted gross, concession, tax, total, due date, status | Unique `(school_id, invoice_number)`; idempotency on `(school_id, student_id, plan_id, installment_id)` |
| `fee_invoice_lines` | Snapshotted line items per invoice (head, description, gross, concession, tax, total, applied concessions JSON) | **Append-only** |
| `payment_gateway_accounts` | School's payment gateway connections (`simulator`, `razorpay`), encrypted credentials, mode (`sandbox`/`live`), active flag | Secrets encrypted at rest via `SCHOOLOS_SECRET_KEY`; one active account per school |
| `payment_orders` | Online checkout orders created with a gateway provider (`created`, `paid`, `failed`, `expired`) | Unique `(school_id, provider_order_id)` and idempotency key; never trusted from browser redirect |
| `fee_payments` | Recorded payments (cash, UPI, bank transfer, cheque, card, gateway, other) with actor, source, idempotency key, status (`pending`, `confirmed`, `failed`, `reversed`) | Unique `(school_id, idempotency_key)` and unique provider payment ID; immutable once confirmed |
| `fee_adjustments` | Credit notes, fee waivers, and post-issue charges against an account/invoice | Approval workflow; immutable once approved; generates ledger entry |
| `fee_refunds` | Refunds linked to a confirmed payment, with approval, mode, provider refund ID, and receipt number | Approval workflow; total refunded cannot exceed payment amount; generates ledger entry |
| `fee_allocations` | Maps confirmed payments/credits to specific invoices (`amount_minor`) | **Append-only**; prevents double allocation and over-allocation |
| `fee_ledger_entries` | Canonical double-entry-style student ledger (`invoice`, `payment`, `adjustment`, `refund`, `opening_balance`) | **Append-only**; signed `amount_minor` (+ increases dues, - reduces dues); sum equals student balance |
| `fee_receipts` | Immutable receipt records bound to confirmed payments/refunds with sequential receipt number and snapshot metadata | **Append-only**; unique `(school_id, receipt_number)` |
| `payment_events` | Raw verified webhook/provider event log for replay & duplicate protection | Unique `(school_id, gateway_account_id, provider_event_id)` |
| `fee_reconciliations` | Daily close / reconciliation snapshots comparing expected vs counted cash/cheque/gateway totals | **Append-only**; records actor, date, variance, and notes |

## 3. Communication Tables (11 Tables)

| Table | Purpose | Key Constraints / Immutability |
|---|---|---|
| `communication_settings` | Per-school channel toggles (`email_enabled`, `sms_enabled`, `whatsapp_enabled`), quiet hours, sender/template config | PK `(school_id)` |
| `reminder_rules` | School-configurable scheduled reminder rules (`fee_due`, `fee_overdue`, `installment_upcoming`, `unpaid_balance`, `announcement_expiring`, `exam_upcoming`, `assignment_due`) | Per-school days offset, channels, active toggle |
| `announcements` | School/class/section/role-targeted announcements with draft/scheduled/published/archived lifecycle, priority, expiry, `requires_ack` | Published content immutable; audience stored explicitly |
| `announcement_recipients` | Resolved recipient list per published announcement with `read_at` and `acknowledged_at` timestamps | Unique `(school_id, announcement_id, membership_id)` |
| `announcement_events` | Audit trail of draft/edit/schedule/publish/cancel/archive actions | **Append-only** |
| `conversations` | Controlled parent–school / parent–teacher threads bound to a verified student (`open`, `escalated`, `closed`) | Composite FK to `students`; students have no access |
| `messages` | Individual messages inside a conversation | **Append-only** |
| `conversation_reads` | Per-participant read watermarks (`last_read_at`) | PK `(school_id, conversation_id, membership_id)` |
| `communication_files` | Attachments for announcements and conversations (type-sniffed, size-limited, metadata-stripped, access-controlled) | Deletable only while parent announcement is draft |
| `contact_preferences` | Per-user channel opt-in/opt-out & WhatsApp consent timestamp/version | Tracks explicit parent consent |
| `message_deliveries` | Per-recipient, per-channel outbound delivery log (`queued`, `sending`, `sent`, `delivered`, `failed`, `bounced`, `unknown`) with provider ID, attempts, error | Unique `(school_id, dedupe_key, membership_id, channel)`; separates delivery state from domain events |
