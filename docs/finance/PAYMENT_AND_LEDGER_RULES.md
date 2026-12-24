# Payment and Ledger Rules

**Implementation:** `apps/api/app/services/ledger.py`, `apps/api/app/services/billing.py`, `apps/api/app/services/checkout.py`  
**Tests:** `apps/api/tests/test_m4_ledger.py`, `apps/api/tests/test_m4_gateway.py`

## 1. Ledger-First Accounting Invariant

Every student has a single account row in `fee_accounts(school_id, student_id)`. Every financial mutation acquires `SELECT ... FOR UPDATE` on that `fee_accounts` row first, serializing concurrent invoices, payments, allocations, adjustments, and refunds for that student.

The canonical source of truth is `fee_ledger_entries` (append-only):

| Entry Kind | Sign of `amount_minor` | When Written |
|---|---|---|
| `opening_balance` | `+` (dues) or `-` (advance credit) | Optional carry-forward setup |
| `invoice` | `+invoice.total_minor` | When an invoice is issued |
| `payment` | `-payment.amount_minor` | Only when a payment is **confirmed** (never for `pending` or `failed`) |
| `adjustment` (credit note / waiver) | `-adjustment.amount_minor` | When an adjustment is **approved** |
| `adjustment` (charge / late fee) | `+adjustment.amount_minor` | When a charge adjustment is **approved** |
| `refund` | `+refund.amount_minor` | When a refund is **processed** (reverses the payment credit) |

**Derived Account Summary Invariants (verified in unit tests and E2E):**
```text
balance_minor     == sum(ledger_entries.amount_minor)
outstanding_minor == sum(max(0, invoice.total_minor - invoice.allocated_minor)) for active invoices
credit_minor      == sum(unallocated confirmed payments + unallocated credits)
balance_minor     == outstanding_minor - credit_minor
```
SchoolOS never trusts a standalone mutable balance column; balances are always derived from validated ledger entries and allocations.

## 2. Payment Lifecycle & Methods

| Method | Initial Status | Ledger Entry Created | Receipt Issued |
|---|---|---|---|
| `cash`, `upi`, `bank_transfer`, `card`, `other` (manual staff entry) | `confirmed` | Immediately, in same transaction | Immediately |
| `cheque` | `pending` | **No** (excluded from balance) | **No** |
| `cheque` → cleared by authorized staff | `confirmed` | On clearance | On clearance |
| `cheque` → bounced | `failed` | **No** | **No** |
| `gateway` (online checkout) | Order `created`; no payment row until provider confirms | Only on verified webhook or provider API reconciliation | On confirmation |

Every manual payment records `recorded_by` (authenticated staff membership) and `source = 'manual'`. Every confirmed payment is immutable at the database level; mistakes are corrected only via an approved refund or adjustment entry.

## 3. Allocation Rules & Double-Allocation Prevention

- A confirmed payment can be allocated to:
  - A specific invoice or installment (full or partial payment),
  - Multiple invoices in a single transaction, or
  - Auto-allocated to the oldest unpaid/partially-paid invoices in due-date order.
- Any remainder stays as unallocated `credit_minor` on the student's account.
- **Database & service guards:**
  - `fee_allocations` is append-only.
  - Sum of allocations against an invoice can never exceed `invoice.total_minor`.
  - Sum of allocations from a payment can never exceed `payment.amount_minor`.
  - Invoice status automatically transitions: `issued` → `partially_paid` → `paid` (and `overdue` when `due_on < today` in school timezone with remaining balance).

## 4. Idempotency & Concurrency Protection

- **Manual payments & online orders:** Require an `idempotency_key` unique per `(school_id, idempotency_key)`. Re-submitting the same key returns the original payment/order without creating a duplicate.
- **Online provider payments:** Unique constraint on `(school_id, gateway_account_id, provider_payment_id)` guarantees a provider payment can be credited **at most once**, even if a webhook and a manual reconciliation poll race concurrently.
- **Bulk invoice runs:** Unique constraint on `(school_id, student_id, plan_id, installment_id)` for non-cancelled invoices guarantees re-running term billing never double-bills a student.

## 5. Credits, Reversals & Refunds

- **Credit note / adjustment (`fee_adjustments`):** Reduces an invoice or account balance without editing the original invoice. Requires `fees.approve` (and a second approver if `second_approver = true`).
- **Refund (`fee_refunds`):** Linked to a confirmed payment. Cannot exceed `payment.amount_minor - already_refunded_minor`. Requires `fees.approve` (and second approver if enabled).
  - For manual payments: records offline refund mode (`cash`/`bank_transfer`/`upi`/`cheque`), writes a `+refund.amount_minor` ledger entry, and issues a sequential refund receipt (`RFD-...`).
  - For gateway payments: calls the provider's idempotent refund API (`X-Refund-Idempotency`), stores `provider_refund_id`, writes the ledger entry, and issues a refund receipt.
- **Original payment preservation:** Refunds never delete or overwrite the original `fee_payments` row or its original receipt.
