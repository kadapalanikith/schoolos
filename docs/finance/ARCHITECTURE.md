# M4 Finance Architecture

**Status:** Implemented on `feat/m4-finance-communications` (migration `0007`).  
**Companion docs:** [Data Model](./DATA_MODEL.md) · [Fee Calculation](./FEE_CALCULATION.md) · [Payment & Ledger Rules](./PAYMENT_AND_LEDGER_RULES.md) · [Gateway Integration](./GATEWAY_INTEGRATION.md) · [Webhook Security](./WEBHOOK_SECURITY.md) · [Reconciliation Guide](./RECONCILIATION_GUIDE.md) · [M4 Security Review](./M4_SECURITY_REVIEW.md)

## 1. Design Principles

SchoolOS M4 is built as a **ledger-first financial system**, not CRUD tables with mutable balance columns:

1. **Integer minor units everywhere:** Every monetary value in PostgreSQL (`bigint`), Python (`int`), and TypeScript (`number` safe integers up to ₹100 crore = `100_000_000_000` paise) is stored in integer minor units. Floating-point arithmetic is never used for money.
2. **Immutable financial history:** Once an invoice is issued, a payment is confirmed, a credit adjustment is approved, or a refund is processed, database triggers prevent silent updates or deletes. Corrections happen only through new adjustment/credit-note or refund records.
3. **Derived balances from validated ledger entries:** A student's financial state (total billed, collected, outstanding, unallocated credit, net balance) is computed from `fee_ledger_entries` and `fee_allocations` under a per-student row lock (`fee_accounts`).
4. **School-configurable rules, zero hardcoding:** Currency (ISO 4217, default `INR`), fiscal year start month, numbering prefixes/padding, tax labels/registration, fee heads, student/admission categories, accepted payment methods, late-fee rules, partial online payments, and dual-approval policy are all configured per school in `finance_settings`. No school's fee policy is hardcoded.
5. **Strict tenant isolation & separation of duties:** All 32 M4 tables enforce PostgreSQL `FORCE ROW LEVEL SECURITY` with composite `(school_id, ...)` foreign keys. The `accountant` role prepares plans, invoices, concessions, and records payments, while `school_admin` approves concessions/credits/refunds, activates plans, and manages gateway accounts. Optional `second_approver` enforces four-eyes approval even between administrators.
6. **Integrated with Communications:** Invoice issuance, payment confirmation, payment failure, refund processing, and scheduled due-date/overdue reminders emit in-app notifications and optional outbound email/SMS/WhatsApp deliveries through the PostgreSQL outbox worker (`python -m app.cli run-worker`). A notification failure never alters a financial transaction.

## 2. System Architecture

```mermaid
flowchart LR
    subgraph Clients
        Web["Next.js Web App<br/>(Admin, Accountant, Parent, Student)"]
        Mob["Expo Mobile App<br/>(Parent, Student, Teacher)"]
    end

    subgraph API["FastAPI Backend (schoolos_app, FORCE RLS)"]
        Setup["fees_setup.py<br/>Settings, Heads, Plans, Assignments, Concessions"]
        Billing["fees_billing.py<br/>Invoices, Payments, Credits, Refunds, Daily Close"]
        Family["fees_family.py<br/>Parent/Student Views, Online Checkout"]
        Reports["fees_reports.py<br/>Dashboards, Reports, CSV & PDF Documents"]
        Webhooks["payment_webhooks.py<br/>Public Signed Webhook Receiver"]
    end

    subgraph Services
        Money["money.py<br/>Integer Math & Tax"]
        Ledger["ledger.py<br/>Atomic Allocations & Ledger"]
        Checkout["checkout.py<br/>Provider-Neutral Gateway Flow"]
        PDF["finance_pdf.py<br/>Reproducible fpdf2 Receipts/Invoices"]
        Outbox["jobs.py + outbound.py<br/>Transactional Outbox & Reminders"]
    end

    subgraph Storage["PostgreSQL 16 + Redis"]
        DB[("PostgreSQL<br/>32 M4 Tables + Triggers + RLS")]
        Redis[("Redis<br/>Rate Limits & Dev Outbox")]
    end

    subgraph Providers["Payment Providers"]
        Sim["Built-in Simulator<br/>(Sandbox / Local E2E)"]
        Rzp["Razorpay Payment Links<br/>(Contract Adapter, Live Gated)"]
    end

    Web --> Setup & Billing & Family & Reports
    Mob --> Family & Reports
    Setup & Billing & Family --> Money & Ledger & Outbox
    Family --> Checkout
    Checkout --> Sim & Rzp
    Sim & Rzp -->|Signed HMAC Webhook| Webhooks
    Webhooks --> Checkout --> Ledger
    Reports --> PDF
    Ledger & Outbox --> DB
    Webhooks & Outbox --> Redis
```

## 3. Core Operational Workflows

### A. Configuration & Fee Plans
- **Settings (`finance_settings`):** Currency, prefixes (`INV-`, `RCT-`, `CRN-`, `RFD-`), padding, fiscal year start month, optional tax label/registration, student/admission categories, offline payment methods, partial online payment toggle, minimum online amount, student fee visibility toggle, and optional two-person approval (`second_approver`).
- **Fee Heads (`fee_heads`):** Built-in categories (`tuition`, `admission`, `exam`, `transport`, `lab`, `library`, `activity`, `hostel`, `other`) with school-defined names and optional basis-point tax rates (`0–10000` bp). Archived heads cannot be added to new plans but remain intact on historical plans and invoices.
- **Fee Plans (`fee_plans`, `fee_plan_items`, `fee_plan_installments`):** Scoped to an academic year and optional class, section, student category, and admission category. Supports `one_time`, `annual`, `half_yearly`, `quarterly`, `monthly`, and `custom` schedules with ordered installments (`issue_on`, `due_on`) and optional late-fee rules (`none`, `fixed`, `percent` with grace days). Plans are drafted by `accountant` or `school_admin` and activated only by `school_admin` (`fees.approve`). Plan updates create a new version (`previous_plan_id`) and never mutate historical invoices.

### B. Student Assignments & Concessions
- **Assignments (`fee_assignments`):** Assign a plan to an individual student or in bulk to a class/section, with audit history. Changing a student's plan supersedes the assignment for future installments without modifying already-issued invoices.
- **Concessions (`fee_concessions`):** Supports sibling, scholarship, need-based, merit-based, waiver, and custom concessions, scoped to all heads or a specific fee head, as fixed minor units or basis points. Every concession records reason, requester, approval status (`pending`, `approved`, `rejected`, `revoked`), approver, timestamps, and audit entry. Approval requires `fees.approve` (and a second person when `second_approver = true`).

### C. Billing, Invoicing & Document Numbering
- **Concurrency-safe numbering (`document_counters`):** Sequential numbers per `(school_id, kind, fiscal_period)` allocated via row-locked atomic increment inside the issuing transaction.
- **Invoice generation (`fee_invoices`, `fee_invoice_lines`):** Supports preview, single-student issue, bulk class/section/installment generation, and idempotency so re-running a term billing run never double-bills a student for the same plan installment.
- **Statuses:** `draft`, `issued`, `partially_paid`, `paid`, `overdue`, `cancelled`, `adjusted`.
- **Corrections:** Issued invoices cannot be edited or deleted; corrections use `fee_adjustments` (credit notes / charges) requiring approval.

### D. Payments, Online Checkout & Refunds
- **Offline methods:** Cash, UPI, bank transfer, cheque (starts `pending` until bank clearance, only then entering the ledger and receipting), card, or school-named other method.
- **Online gateway:** Provider-neutral adapter (`PaymentProvider`) supporting order creation, hosted checkout, signed webhook verification, replay protection, status polling/reconciliation, and provider refunds. Production live mode is disabled by default (`SCHOOLOS_PAYMENTS_LIVE_ENABLED=false`) and refused outside `production`.
- **Receipts & Statements:** Reproducible PDFs generated on demand via `fpdf2` with bundled Noto fonts (`finance_pdf.py`), accessible only to authorized roles and verified parents.
