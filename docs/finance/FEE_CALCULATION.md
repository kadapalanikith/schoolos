# Fee Calculation Specification

**Implementation:** `apps/api/app/services/money.py`, `apps/api/app/services/billing.py`, `packages/types/src/money.ts`  
**Tests:** `apps/api/tests/test_m4_billing.py`, `packages/types/test/money.test.ts`

## 1. Monetary Representation

- **Unit:** All monetary values are stored and calculated in **integer minor units** (e.g., paise for INR, cents for USD/EUR, pence for GBP). One major unit = `100` minor units.
- **No floating point:** Neither Python `float` nor JavaScript binary floating-point arithmetic is used for fee, concession, tax, late-fee, or balance calculations.
- **Bounds:** Individual amounts are constrained to `1 .. 100_000_000_000` minor units (₹100 crore), well within both PostgreSQL `bigint` and JavaScript `Number.MAX_SAFE_INTEGER` (`2^53 - 1`).
- **Percentages:** Stored in **basis points** (`1% = 100 bp`, `100% = 10_000 bp`, `12.5% = 1250 bp`).
- **Rounding:** The only rounding operation is `share(amount, basis_points)`:
  ```python
  (amount * basis_points + 5000) // 10000
  ```
  which performs exact **round half up** integer arithmetic once per line.

## 2. Line-Item Calculation Order

Given a student's fee plan installment charges (`Charge(head_id, description, category, gross, tax_bp)`) and the student's **approved, active** concessions (`Relief(id, kind, head_id, percent_bp, amount)`):

1. **Percentage concessions first:** Each approved percentage concession (`percent_bp`) is calculated against the line's **original `gross` amount** (never compounded on an already-reduced amount), for every line matching `head_id` (or all lines if `head_id is None`).
2. **Fixed-amount concessions second:** Each approved fixed concession (`amount`) is applied once per invoice across matching lines in plan-item order until exhausted.
3. **Zero floor:** A line's concession can never exceed its `gross` amount (`net = gross - concession >= 0`). No line ever goes negative.
4. **Tax on net:** If a fee head has a configured `tax_rate_bp > 0`, tax is computed on the post-concession `net` amount:
   ```text
   tax = share(net, tax_rate_bp)
   line_total = net + tax
   ```
5. **Invoice totals:**
   ```text
   invoice_gross      = sum(line.gross)
   invoice_concession = sum(line.concession)
   invoice_tax        = sum(line.tax)
   invoice_total      = sum(line.total)
   ```

> [!NOTE]
> SchoolOS does not assume any school is legally required to charge GST or any other tax on educational services. All fee heads default to `tax_rate_bp = 0`. Schools must confirm applicable tax treatment with a qualified accountant or tax advisor before configuring non-zero tax rates.

## 3. Installment & Frequency Rules

- Fee plan items specify `charged`:
  - `every`: billed on every installment of the plan (e.g., Tuition).
  - `first`: billed only on installment position `1` (e.g., Admission, Annual Lab, Library deposit).
- Supported frequencies: `one_time`, `annual`, `half_yearly`, `quarterly`, `monthly`, `custom`.
- Each installment defines `position`, `label`, `issue_on`, and `due_on` (`due_on >= issue_on`).

## 4. Late-Fee Rules

Configured per fee plan:
- `late_fee_kind = 'none'`: no late fee.
- `late_fee_kind = 'fixed'`: fixed `late_fee_minor` added once past `due_on + late_fee_grace_days`.
- `late_fee_kind = 'percent'`: `share(outstanding_minor, late_fee_bp)` applied past `due_on + late_fee_grace_days`.
- Late fees are recorded as explicit, auditable charge adjustments/entries rather than silently mutating an already-issued invoice's original lines.

## 5. Immutability & Snapshot Semantics

- Issuing an invoice snapshots all line items (`fee_invoice_lines`), including the `applied` concession breakdown (`concession_id`, `kind`, `amount_minor`).
- Updating a fee plan creates a new plan version (`version + 1`, `previous_plan_id`) and **never alters already-issued invoices**.
- Approving or revoking a concession affects **future invoices only**; retroactive relief on an issued invoice is applied via an approved **credit note / adjustment** (`fee_adjustments`).

## 6. Display Formatting

- `INR` uses Indian digit grouping (e.g., `₹1,25,000.50`).
- Other ISO currencies (`USD`, `EUR`, `GBP`, etc.) use standard thousands grouping.
- CSV exports format numeric amounts as plain decimal strings (`1234.50`) and escape any text cell beginning with `=`, `+`, `-`, `@`, `\t`, or `\r` with a leading `'` to prevent spreadsheet formula injection.
