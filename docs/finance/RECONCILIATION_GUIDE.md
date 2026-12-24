# Financial Reconciliation & Reporting Guide

**Implementation:** `apps/api/app/api/v1/fees_billing.py`, `apps/api/app/api/v1/fees_reports.py`, `apps/api/app/services/fee_views.py`, `apps/api/app/services/finance_pdf.py`  
**Web UI:** `/app/fees/daily-close`, `/app/fees/payments`, `/app/fees/reports`

## 1. Daily Close & Cash Reconciliation

At the end of each collection day (in `schools.timezone`), an authorized administrator or accountant opens **Daily Close** (`/app/fees/daily-close`):

1. **System expected totals** are computed live from confirmed `fee_payments` minus processed `fee_refunds` for that local calendar date, broken down by payment method (`cash`, `upi`, `bank_transfer`, `cheque` cleared, `card`, `gateway`, `other`).
2. **Physical / bank count entry:** Staff enter the actual counted cash and notes.
3. **Variance recording:** SchoolOS computes `variance_minor = counted_minor - expected_minor` and records an **append-only** `fee_reconciliations` snapshot with actor, timestamp, expected totals, counted cash, and variance reason.
4. **Immutability:** Reconciliation records cannot be overwritten or deleted; a subsequent count creates a new dated record for auditability.

## 2. Pending Cheques & Online Order Reconciliation

- **Pending cheques:** Listed in `/app/fees/payments` with status `pending`. They do not affect student balances or daily collection totals until marked **Cleared** (enters ledger + issues receipt) or **Bounced** (status `failed`, no ledger entry).
- **Online gateway orders:** If a parent paid on the gateway page but the webhook was delayed or dropped:
  - Staff click **Check with provider** (`POST /api/v1/fees/orders/{id}/reconcile`).
  - The API calls `provider.fetch_order()` and, if paid, atomically confirms the payment, allocates it, writes the ledger entry, and issues a receipt — identically to a webhook, protected by the same unique `provider_payment_id` constraint.

## 3. Financial Reports & Exports

Available to `school_admin` and `accountant` (`fees.reports.read`) at `/app/fees/reports`:

| Report | Contents | Formats |
|---|---|---|
| **Finance Overview Dashboard** | Total billed, collected, outstanding, overdue, concessions, refunds, payment-method breakdown, collection trends, reconciliation status | JSON / Web UI |
| **Daily / Monthly Collections** | Confirmed payments less refunds grouped by day/month and method | JSON, CSV, Printable / PDF |
| **Class-wise Collection** | Billed, collected, concession, outstanding, and overdue per class/section | JSON, CSV, Printable |
| **Fee-category Collection** | Breakdown by fee head category (`tuition`, `transport`, `lab`, etc.) | JSON, CSV |
| **Outstanding & Overdue Dues** | Student-level open balances with aging | JSON, CSV |
| **Concessions & Refunds Register** | All approved/pending/revoked concessions and processed refunds with approvers | JSON, CSV |
| **Reconciliation History** | Historical daily close records and variances | JSON, CSV |

**Security & Export Integrity:**
- All figures are derived strictly from real database transactions — zero fabricated metrics.
- CSV exports escape cells starting with `=`, `+`, `-`, `@`, `\t`, `\r` (`'` prefix) to prevent spreadsheet formula injection.
- PDF documents (receipts, invoices, student ledgers, annual statements, concession records, refund receipts, bulk receipts) are generated reproducibly with `fpdf2` and bundled Noto fonts, served with `Cache-Control: private, no-store` and `X-Content-Type-Options: nosniff`.
