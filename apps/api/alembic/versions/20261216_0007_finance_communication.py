"""M4 finance and communication.

Money is stored in integer minor units (paise). The rules of M2 and M3 apply to every table:
FORCE row-level security, composite (school_id, ...) foreign keys, no rewriting of history. The
database itself also guarantees that
- an issued invoice, a confirmed payment, an approved credit and a processed refund never change,
  and each has its ledger entry when the transaction commits;
- the ledger, invoice lines, allocations and receipts can only be added to;
- an invoice is never paid beyond its total, and a payment never used beyond its amount;
- a provider's payment and a provider's event are each recorded once;
- a published announcement never changes.

Revision ID: 0007
Revises: 0006
Create Date: 2026-12-16
"""

import re
from collections.abc import Sequence

from alembic import op

revision: str = "0007"
down_revision: str | None = "0006"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

APP_ROLE = "schoolos_app"

TABLES = (
    "finance_settings",
    "document_counters",
    "fee_heads",
    "fee_accounts",
    "fee_plans",
    "fee_plan_items",
    "fee_plan_installments",
    "fee_assignments",
    "fee_concessions",
    "fee_invoices",
    "fee_invoice_lines",
    "payment_gateway_accounts",
    "payment_orders",
    "fee_payments",
    "fee_adjustments",
    "fee_refunds",
    "fee_allocations",
    "fee_ledger_entries",
    "fee_receipts",
    "payment_events",
    "fee_reconciliations",
    "communication_settings",
    "reminder_rules",
    "announcements",
    "announcement_recipients",
    "announcement_events",
    "conversations",
    "messages",
    "conversation_reads",
    "communication_files",
    "contact_preferences",
    "message_deliveries",
)
APPEND_ONLY = (
    "fee_invoice_lines",
    "fee_allocations",
    "fee_ledger_entries",
    "fee_receipts",
    "fee_reconciliations",
    "announcement_events",
    "messages",
)
# Unpublished work only: the lines of a draft plan and files of a draft announcement.
DELETABLE = ("fee_plan_items", "fee_plan_installments", "communication_files")

TS = """
  created_at timestamptz NOT NULL DEFAULT now(),
  updated_at timestamptz NOT NULL DEFAULT now()
"""
CREATED = "created_at timestamptz NOT NULL DEFAULT now()"
ID = "id uuid NOT NULL DEFAULT gen_random_uuid() PRIMARY KEY"
SCHOOL = "school_id uuid NOT NULL REFERENCES schools (id) ON DELETE RESTRICT"
MAX_MINOR = 100_000_000_000  # 100 crore rupees: far above any school fee, far below 2^53


def _sql(block: str) -> None:
    """Execute statements one at a time (asyncpg cannot run multi-statement strings).
    Semicolons inside $$ bodies are respected."""
    block = re.sub(r"--[^\n]*", "", block)
    statements, current, in_dollar = [], [], False
    for part in re.split(r"(\$\$|;)", block):
        if part == "$$":
            in_dollar = not in_dollar
        if part == ";" and not in_dollar:
            statements.append("".join(current))
            current = []
            continue
        current.append(part)
    statements.append("".join(current))
    for stmt in statements:
        if stmt.strip():
            op.execute(stmt)


def upgrade() -> None:
    # ---- the accountant role, configuration and plans ---------------------------------------
    _sql(
        f"""
        ALTER TABLE memberships DROP CONSTRAINT ck_memberships_role_valid;
        ALTER TABLE memberships ADD CONSTRAINT ck_memberships_role_valid
          CHECK (role IN ('school_admin', 'accountant', 'teacher', 'student', 'parent'));

        CREATE TABLE finance_settings (
          school_id uuid NOT NULL PRIMARY KEY REFERENCES schools (id) ON DELETE RESTRICT,
          currency varchar(3) NOT NULL DEFAULT 'INR',
          invoice_prefix varchar(12) NOT NULL DEFAULT 'INV-',
          receipt_prefix varchar(12) NOT NULL DEFAULT 'RCT-',
          credit_prefix varchar(12) NOT NULL DEFAULT 'CRN-',
          refund_prefix varchar(12) NOT NULL DEFAULT 'RFD-',
          number_padding smallint NOT NULL DEFAULT 5,
          year_start_month smallint NOT NULL DEFAULT 4,
          tax_label varchar(20) NOT NULL DEFAULT 'Tax',
          tax_registration varchar(40),
          student_categories varchar(40)[] NOT NULL DEFAULT '{{}}',
          admission_categories varchar(40)[] NOT NULL DEFAULT '{{}}',
          payment_methods varchar(20)[] NOT NULL DEFAULT '{{cash,upi,bank_transfer,cheque}}',
          other_method_label varchar(40),
          auto_invoice boolean NOT NULL DEFAULT false,
          second_approver boolean NOT NULL DEFAULT false,
          allow_partial_online boolean NOT NULL DEFAULT true,
          min_online_minor bigint NOT NULL DEFAULT 100,
          students_see_fees boolean NOT NULL DEFAULT false,
          document_footer varchar(300),
          updated_by uuid,
          {TS},
          CONSTRAINT ck_finance_settings_currency_valid CHECK (currency ~ '^[A-Z]{{3}}$'),
          CONSTRAINT ck_finance_settings_prefix_valid CHECK (
            (invoice_prefix || receipt_prefix || credit_prefix || refund_prefix) ~ '^[A-Za-z0-9/_.-]*$'),
          CONSTRAINT ck_finance_settings_numbers_valid CHECK (
            number_padding BETWEEN 1 AND 10 AND year_start_month BETWEEN 1 AND 12
            AND min_online_minor BETWEEN 100 AND {MAX_MINOR}),
          CONSTRAINT ck_finance_settings_methods_valid CHECK (
            payment_methods <@ '{{cash,upi,bank_transfer,cheque,card,other}}'::varchar(20)[]
            AND (NOT 'other' = ANY (payment_methods) OR other_method_label IS NOT NULL))
        );

        CREATE TABLE document_counters (
          school_id uuid NOT NULL REFERENCES schools (id) ON DELETE RESTRICT,
          kind varchar(10) NOT NULL,
          period varchar(7) NOT NULL,
          last_number integer NOT NULL DEFAULT 0,
          PRIMARY KEY (school_id, kind, period),
          CONSTRAINT ck_document_counters_kind_valid CHECK (kind IN ('invoice', 'receipt', 'credit', 'refund')),
          CONSTRAINT ck_document_counters_positive CHECK (last_number >= 0)
        );

        CREATE TABLE fee_heads (
          {ID}, {SCHOOL},
          name varchar(80) NOT NULL,
          category varchar(12) NOT NULL,
          tax_rate_bp integer NOT NULL DEFAULT 0,
          status varchar(10) NOT NULL DEFAULT 'active',
          {TS},
          CONSTRAINT uq_fee_heads_school_id_id UNIQUE (school_id, id),
          CONSTRAINT ck_fee_heads_name CHECK (length(btrim(name)) >= 2),
          CONSTRAINT ck_fee_heads_category_valid CHECK (category IN (
            'tuition', 'admission', 'exam', 'transport', 'lab', 'library', 'activity', 'hostel', 'other')),
          CONSTRAINT ck_fee_heads_tax_valid CHECK (tax_rate_bp BETWEEN 0 AND 10000),
          CONSTRAINT ck_fee_heads_status_valid CHECK (status IN ('active', 'archived'))
        );
        CREATE UNIQUE INDEX uq_fee_heads_name ON fee_heads (school_id, lower(name));

        -- One row per student. Every change to a student's account locks it first.
        CREATE TABLE fee_accounts (
          school_id uuid NOT NULL REFERENCES schools (id) ON DELETE RESTRICT,
          student_id uuid NOT NULL,
          student_category varchar(40),
          admission_category varchar(40),
          {TS},
          PRIMARY KEY (school_id, student_id),
          CONSTRAINT fk_fee_accounts_student FOREIGN KEY (school_id, student_id) REFERENCES students (school_id, id)
        );

        CREATE TABLE fee_plans (
          {ID}, {SCHOOL},
          academic_year_id uuid NOT NULL,
          name varchar(120) NOT NULL,
          version integer NOT NULL DEFAULT 1,
          previous_plan_id uuid,
          class_id uuid,
          section_id uuid,
          student_category varchar(40),
          admission_category varchar(40),
          frequency varchar(12) NOT NULL,
          effective_from date NOT NULL,
          effective_to date,
          late_fee_kind varchar(8) NOT NULL DEFAULT 'none',
          late_fee_minor bigint NOT NULL DEFAULT 0,
          late_fee_bp integer NOT NULL DEFAULT 0,
          late_fee_grace_days smallint NOT NULL DEFAULT 0,
          status varchar(10) NOT NULL DEFAULT 'draft',
          created_by uuid NOT NULL,
          activated_by uuid,
          activated_at timestamptz,
          {TS},
          CONSTRAINT uq_fee_plans_school_id_id UNIQUE (school_id, id),
          CONSTRAINT uq_fee_plans_year_id UNIQUE (school_id, academic_year_id, id),
          CONSTRAINT fk_fee_plans_year FOREIGN KEY (school_id, academic_year_id) REFERENCES academic_years (school_id, id),
          CONSTRAINT fk_fee_plans_class FOREIGN KEY (school_id, class_id) REFERENCES classes (school_id, id),
          CONSTRAINT fk_fee_plans_section FOREIGN KEY (school_id, academic_year_id, class_id, section_id)
            REFERENCES sections (school_id, academic_year_id, class_id, id),
          CONSTRAINT fk_fee_plans_previous FOREIGN KEY (school_id, previous_plan_id) REFERENCES fee_plans (school_id, id),
          CONSTRAINT ck_fee_plans_section_class CHECK (section_id IS NULL OR class_id IS NOT NULL),
          CONSTRAINT ck_fee_plans_frequency_valid CHECK (frequency IN (
            'one_time', 'annual', 'half_yearly', 'quarterly', 'monthly', 'custom')),
          CONSTRAINT ck_fee_plans_range_valid CHECK (effective_to IS NULL OR effective_to >= effective_from),
          CONSTRAINT ck_fee_plans_late_fee_valid CHECK (
            late_fee_grace_days BETWEEN 0 AND 180
            AND ((late_fee_kind = 'none' AND late_fee_minor = 0 AND late_fee_bp = 0)
              OR (late_fee_kind = 'fixed' AND late_fee_minor BETWEEN 1 AND {MAX_MINOR} AND late_fee_bp = 0)
              OR (late_fee_kind = 'percent' AND late_fee_bp BETWEEN 1 AND 10000 AND late_fee_minor = 0))),
          CONSTRAINT ck_fee_plans_status_valid CHECK (status IN ('draft', 'active', 'archived')),
          CONSTRAINT ck_fee_plans_activated CHECK (status <> 'active' OR activated_by IS NOT NULL)
        );
        CREATE UNIQUE INDEX uq_fee_plans_name ON fee_plans (school_id, academic_year_id, lower(name), version);

        CREATE TABLE fee_plan_items (
          {ID}, {SCHOOL},
          plan_id uuid NOT NULL,
          head_id uuid NOT NULL,
          position smallint NOT NULL,
          amount_minor bigint NOT NULL,
          charged varchar(6) NOT NULL DEFAULT 'every',
          CONSTRAINT uq_fee_plan_items_head UNIQUE (school_id, plan_id, head_id),
          CONSTRAINT fk_fee_plan_items_plan FOREIGN KEY (school_id, plan_id) REFERENCES fee_plans (school_id, id),
          CONSTRAINT fk_fee_plan_items_head FOREIGN KEY (school_id, head_id) REFERENCES fee_heads (school_id, id),
          CONSTRAINT ck_fee_plan_items_amount_valid CHECK (amount_minor BETWEEN 1 AND {MAX_MINOR}),
          CONSTRAINT ck_fee_plan_items_charged_valid CHECK (charged IN ('every', 'first'))
        );

        CREATE TABLE fee_plan_installments (
          {ID}, {SCHOOL},
          plan_id uuid NOT NULL,
          position smallint NOT NULL,
          label varchar(60) NOT NULL,
          issue_on date NOT NULL,
          due_on date NOT NULL,
          CONSTRAINT uq_fee_plan_installments_position UNIQUE (school_id, plan_id, position),
          CONSTRAINT fk_fee_plan_installments_plan FOREIGN KEY (school_id, plan_id) REFERENCES fee_plans (school_id, id),
          CONSTRAINT ck_fee_plan_installments_valid CHECK (position BETWEEN 1 AND 36 AND due_on >= issue_on)
        );

        CREATE TABLE fee_assignments (
          {ID}, {SCHOOL},
          student_id uuid NOT NULL,
          academic_year_id uuid NOT NULL,
          plan_id uuid NOT NULL,
          starts_on date NOT NULL,
          ended_on date,
          status varchar(8) NOT NULL DEFAULT 'active',
          reason varchar(300),
          end_reason varchar(300),
          assigned_by uuid NOT NULL,
          ended_by uuid,
          {TS},
          CONSTRAINT uq_fee_assignments_student_id UNIQUE (school_id, student_id, id),
          CONSTRAINT fk_fee_assignments_student FOREIGN KEY (school_id, student_id) REFERENCES students (school_id, id),
          CONSTRAINT fk_fee_assignments_plan FOREIGN KEY (school_id, academic_year_id, plan_id)
            REFERENCES fee_plans (school_id, academic_year_id, id),
          CONSTRAINT ck_fee_assignments_status_valid CHECK (status IN ('active', 'ended')),
          CONSTRAINT ck_fee_assignments_ended CHECK (
            (status = 'ended') = (ended_on IS NOT NULL AND ended_by IS NOT NULL AND end_reason IS NOT NULL))
        );
        CREATE UNIQUE INDEX uq_fee_assignments_active ON fee_assignments (school_id, student_id, plan_id)
          WHERE status = 'active';
        CREATE INDEX ix_fee_assignments_plan ON fee_assignments (school_id, plan_id, status);

        CREATE TABLE fee_concessions (
          {ID}, {SCHOOL},
          student_id uuid NOT NULL,
          academic_year_id uuid NOT NULL,
          kind varchar(12) NOT NULL,
          head_id uuid,
          percent_bp integer,
          amount_minor bigint,
          starts_on date NOT NULL,
          ends_on date NOT NULL,
          reason varchar(500) NOT NULL,
          status varchar(10) NOT NULL DEFAULT 'pending',
          requested_by uuid NOT NULL,
          decided_by uuid,
          decided_at timestamptz,
          decision_note varchar(500),
          revoked_by uuid,
          revoked_at timestamptz,
          revoke_reason varchar(500),
          {TS},
          CONSTRAINT fk_fee_concessions_student FOREIGN KEY (school_id, student_id) REFERENCES students (school_id, id),
          CONSTRAINT fk_fee_concessions_year FOREIGN KEY (school_id, academic_year_id)
            REFERENCES academic_years (school_id, id),
          CONSTRAINT fk_fee_concessions_head FOREIGN KEY (school_id, head_id) REFERENCES fee_heads (school_id, id),
          CONSTRAINT ck_fee_concessions_kind_valid CHECK (
            kind IN ('sibling', 'scholarship', 'need', 'merit', 'staff', 'custom')),
          CONSTRAINT ck_fee_concessions_value CHECK (
            (percent_bp BETWEEN 1 AND 10000 AND amount_minor IS NULL)
            OR (percent_bp IS NULL AND amount_minor BETWEEN 1 AND {MAX_MINOR})),
          CONSTRAINT ck_fee_concessions_range_valid CHECK (ends_on >= starts_on),
          CONSTRAINT ck_fee_concessions_reason CHECK (length(btrim(reason)) >= 3),
          CONSTRAINT ck_fee_concessions_status_valid CHECK (status IN ('pending', 'approved', 'rejected', 'revoked')),
          CONSTRAINT ck_fee_concessions_decided CHECK (
            (status = 'pending') = (decided_by IS NULL) AND (decided_by IS NULL) = (decided_at IS NULL)
            AND (status = 'revoked') = (revoked_by IS NOT NULL))
        );
        CREATE INDEX ix_fee_concessions_student ON fee_concessions (school_id, student_id, status);
        CREATE INDEX ix_fee_concessions_status ON fee_concessions (school_id, status, created_at);
        """
    )

    # ---- invoices, payments, credits, refunds, ledger --------------------------------------------
    _sql(
        f"""
        CREATE TABLE fee_invoices (
          {ID}, {SCHOOL},
          student_id uuid NOT NULL,
          academic_year_id uuid NOT NULL,
          number varchar(40),
          kind varchar(10) NOT NULL,
          title varchar(160) NOT NULL,
          assignment_id uuid,
          installment smallint,
          section_id uuid,
          parent_invoice_id uuid,
          issue_on date NOT NULL,
          due_on date NOT NULL,
          currency varchar(3) NOT NULL,
          gross_minor bigint NOT NULL,
          concession_minor bigint NOT NULL,
          tax_minor bigint NOT NULL,
          total_minor bigint NOT NULL,
          snapshot jsonb NOT NULL,
          note varchar(500),
          status varchar(10) NOT NULL DEFAULT 'draft',
          created_by uuid,
          issued_by uuid,
          issued_at timestamptz,
          cancelled_by uuid,
          cancelled_at timestamptz,
          cancel_reason varchar(500),
          reminders_paused boolean NOT NULL DEFAULT false,
          {TS},
          CONSTRAINT uq_fee_invoices_student_id UNIQUE (school_id, student_id, id),
          CONSTRAINT uq_fee_invoices_school_id_id UNIQUE (school_id, id),
          CONSTRAINT uq_fee_invoices_number UNIQUE (school_id, number),
          CONSTRAINT fk_fee_invoices_student FOREIGN KEY (school_id, student_id) REFERENCES students (school_id, id),
          CONSTRAINT fk_fee_invoices_year FOREIGN KEY (school_id, academic_year_id)
            REFERENCES academic_years (school_id, id),
          CONSTRAINT fk_fee_invoices_section FOREIGN KEY (school_id, section_id) REFERENCES sections (school_id, id),
          CONSTRAINT fk_fee_invoices_assignment FOREIGN KEY (school_id, student_id, assignment_id)
            REFERENCES fee_assignments (school_id, student_id, id),
          CONSTRAINT fk_fee_invoices_parent FOREIGN KEY (school_id, student_id, parent_invoice_id)
            REFERENCES fee_invoices (school_id, student_id, id),
          CONSTRAINT ck_fee_invoices_kind_valid CHECK (kind IN ('plan', 'individual', 'late_fee', 'opening')),
          CONSTRAINT ck_fee_invoices_source CHECK (
            (kind = 'plan') = (assignment_id IS NOT NULL AND installment IS NOT NULL)
            AND (kind = 'late_fee') = (parent_invoice_id IS NOT NULL)),
          CONSTRAINT ck_fee_invoices_due_valid CHECK (due_on >= issue_on),
          CONSTRAINT ck_fee_invoices_total_valid CHECK (
            gross_minor BETWEEN 1 AND {MAX_MINOR} AND concession_minor BETWEEN 0 AND gross_minor
            AND tax_minor >= 0 AND total_minor = gross_minor - concession_minor + tax_minor),
          CONSTRAINT ck_fee_invoices_status_valid CHECK (status IN ('draft', 'issued', 'cancelled')),
          CONSTRAINT ck_fee_invoices_issued CHECK (
            (number IS NULL) = (issued_at IS NULL) AND (status <> 'issued' OR number IS NOT NULL)
            AND (status <> 'draft' OR number IS NULL)),
          CONSTRAINT ck_fee_invoices_cancelled CHECK (
            (status = 'cancelled') = (cancelled_at IS NOT NULL AND cancel_reason IS NOT NULL))
        );
        -- An installment is never billed twice, and a late fee is charged once per invoice.
        CREATE UNIQUE INDEX uq_fee_invoices_installment ON fee_invoices (school_id, assignment_id, installment)
          WHERE kind = 'plan' AND status <> 'cancelled';
        CREATE UNIQUE INDEX uq_fee_invoices_late_fee ON fee_invoices (school_id, parent_invoice_id)
          WHERE kind = 'late_fee';
        CREATE INDEX ix_fee_invoices_student ON fee_invoices (school_id, student_id, status, due_on);
        CREATE INDEX ix_fee_invoices_due ON fee_invoices (school_id, status, due_on);
        CREATE INDEX ix_fee_invoices_section ON fee_invoices (school_id, section_id);

        CREATE TABLE fee_invoice_lines (
          {ID}, {SCHOOL},
          invoice_id uuid NOT NULL,
          position smallint NOT NULL,
          head_id uuid,
          description varchar(160) NOT NULL,
          category varchar(12) NOT NULL,
          gross_minor bigint NOT NULL,
          concession_minor bigint NOT NULL,
          tax_rate_bp integer NOT NULL,
          tax_minor bigint NOT NULL,
          total_minor bigint NOT NULL,
          concessions jsonb NOT NULL DEFAULT '[]'::jsonb,
          CONSTRAINT uq_fee_invoice_lines_position UNIQUE (school_id, invoice_id, position),
          CONSTRAINT fk_fee_invoice_lines_invoice FOREIGN KEY (school_id, invoice_id)
            REFERENCES fee_invoices (school_id, id),
          CONSTRAINT fk_fee_invoice_lines_head FOREIGN KEY (school_id, head_id) REFERENCES fee_heads (school_id, id),
          CONSTRAINT ck_fee_invoice_lines_total_valid CHECK (
            gross_minor > 0 AND concession_minor BETWEEN 0 AND gross_minor AND tax_minor >= 0
            AND tax_rate_bp BETWEEN 0 AND 10000 AND total_minor = gross_minor - concession_minor + tax_minor)
        );

        CREATE TABLE payment_gateway_accounts (
          {ID}, {SCHOOL},
          provider varchar(12) NOT NULL,
          mode varchar(4) NOT NULL DEFAULT 'test',
          label varchar(80) NOT NULL,
          key_id varchar(80) NOT NULL,
          key_secret_encrypted text NOT NULL,
          webhook_secret_encrypted text NOT NULL,
          previous_webhook_secret_encrypted text,
          status varchar(8) NOT NULL DEFAULT 'inactive',
          last_webhook_at timestamptz,
          updated_by uuid,
          {TS},
          CONSTRAINT uq_payment_gateway_accounts_school_id_id UNIQUE (school_id, id),
          CONSTRAINT ck_payment_gateway_accounts_provider_valid CHECK (provider IN ('razorpay', 'simulator')),
          CONSTRAINT ck_payment_gateway_accounts_mode_valid CHECK (
            mode IN ('test', 'live') AND (provider <> 'simulator' OR mode = 'test')),
          CONSTRAINT ck_payment_gateway_accounts_status_valid CHECK (status IN ('active', 'inactive'))
        );
        CREATE UNIQUE INDEX uq_payment_gateway_accounts_active ON payment_gateway_accounts (school_id)
          WHERE status = 'active';

        CREATE TABLE payment_orders (
          {ID}, {SCHOOL},
          student_id uuid NOT NULL,
          account_id uuid NOT NULL,
          amount_minor bigint NOT NULL,
          currency varchar(3) NOT NULL,
          allocations jsonb NOT NULL,
          client varchar(6) NOT NULL DEFAULT 'web',
          status varchar(8) NOT NULL DEFAULT 'created',
          idempotency_key varchar(64) NOT NULL,
          provider_order_id varchar(80),
          checkout_url varchar(500),
          expires_at timestamptz NOT NULL,
          last_checked_at timestamptz,
          failure_code varchar(60),
          created_by_membership_id uuid NOT NULL,
          {TS},
          CONSTRAINT uq_payment_orders_student_id UNIQUE (school_id, student_id, id),
          CONSTRAINT uq_payment_orders_idempotency UNIQUE (school_id, created_by_membership_id, idempotency_key),
          CONSTRAINT uq_payment_orders_provider UNIQUE (school_id, account_id, provider_order_id),
          CONSTRAINT fk_payment_orders_student FOREIGN KEY (school_id, student_id) REFERENCES students (school_id, id),
          CONSTRAINT fk_payment_orders_account FOREIGN KEY (school_id, account_id)
            REFERENCES payment_gateway_accounts (school_id, id),
          CONSTRAINT fk_payment_orders_member FOREIGN KEY (school_id, created_by_membership_id)
            REFERENCES memberships (school_id, id),
          CONSTRAINT ck_payment_orders_amount_valid CHECK (amount_minor BETWEEN 100 AND {MAX_MINOR}),
          CONSTRAINT ck_payment_orders_client_valid CHECK (client IN ('web', 'mobile')),
          -- review: the provider reports something the order didn't ask for, so a person decides.
          CONSTRAINT ck_payment_orders_status_valid CHECK (
            status IN ('created', 'open', 'paid', 'failed', 'expired', 'review'))
        );
        CREATE INDEX ix_payment_orders_student ON payment_orders (school_id, student_id, created_at DESC);
        CREATE INDEX ix_payment_orders_status ON payment_orders (school_id, status, expires_at);

        CREATE TABLE fee_payments (
          {ID}, {SCHOOL},
          student_id uuid NOT NULL,
          amount_minor bigint NOT NULL,
          currency varchar(3) NOT NULL,
          method varchar(20) NOT NULL,
          method_label varchar(40) NOT NULL,
          source varchar(8) NOT NULL,
          status varchar(10) NOT NULL,
          received_on date NOT NULL,
          reference varchar(80),
          bank_name varchar(80),
          instrument_date date,
          note varchar(300),
          planned jsonb NOT NULL DEFAULT '[]'::jsonb,
          idempotency_key varchar(80) NOT NULL,
          request_hash varchar(64) NOT NULL,
          order_id uuid,
          provider varchar(12),
          provider_payment_id varchar(80),
          recorded_by uuid,
          recorded_role varchar(20),
          confirmed_by uuid,
          confirmed_at timestamptz,
          confirmed_on date,
          closed_by uuid,
          closed_at timestamptz,
          failure_reason varchar(300),
          {TS},
          CONSTRAINT uq_fee_payments_student_id UNIQUE (school_id, student_id, id),
          CONSTRAINT uq_fee_payments_idempotency UNIQUE (school_id, idempotency_key),
          CONSTRAINT uq_fee_payments_provider UNIQUE (school_id, provider, provider_payment_id),
          CONSTRAINT fk_fee_payments_student FOREIGN KEY (school_id, student_id) REFERENCES students (school_id, id),
          CONSTRAINT fk_fee_payments_order FOREIGN KEY (school_id, student_id, order_id)
            REFERENCES payment_orders (school_id, student_id, id),
          CONSTRAINT ck_fee_payments_amount_valid CHECK (amount_minor BETWEEN 1 AND {MAX_MINOR}),
          CONSTRAINT ck_fee_payments_method_valid CHECK (
            method IN ('cash', 'upi', 'bank_transfer', 'cheque', 'card', 'other', 'gateway')),
          CONSTRAINT ck_fee_payments_source_valid CHECK (
            (source = 'manual' AND recorded_by IS NOT NULL AND provider_payment_id IS NULL AND method <> 'gateway')
            OR (source = 'gateway' AND provider_payment_id IS NOT NULL AND order_id IS NOT NULL AND method = 'gateway')),
          CONSTRAINT ck_fee_payments_status_valid CHECK (status IN ('pending', 'confirmed', 'failed', 'cancelled')),
          CONSTRAINT ck_fee_payments_confirmed CHECK (
            (status = 'confirmed') = (confirmed_at IS NOT NULL AND confirmed_on IS NOT NULL))
        );
        CREATE INDEX ix_fee_payments_student ON fee_payments (school_id, student_id, received_on DESC);
        CREATE INDEX ix_fee_payments_day ON fee_payments (school_id, confirmed_on, method);
        CREATE INDEX ix_fee_payments_status ON fee_payments (school_id, status, created_at);

        CREATE TABLE fee_adjustments (
          {ID}, {SCHOOL},
          student_id uuid NOT NULL,
          invoice_id uuid,
          number varchar(40),
          kind varchar(14) NOT NULL,
          amount_minor bigint NOT NULL,
          currency varchar(3) NOT NULL,
          reason varchar(500) NOT NULL,
          status varchar(10) NOT NULL DEFAULT 'pending',
          requested_by uuid NOT NULL,
          decided_by uuid,
          decided_at timestamptz,
          decided_on date,
          decision_note varchar(500),
          {TS},
          CONSTRAINT uq_fee_adjustments_student_id UNIQUE (school_id, student_id, id),
          CONSTRAINT uq_fee_adjustments_number UNIQUE (school_id, number),
          CONSTRAINT fk_fee_adjustments_student FOREIGN KEY (school_id, student_id) REFERENCES students (school_id, id),
          CONSTRAINT fk_fee_adjustments_invoice FOREIGN KEY (school_id, student_id, invoice_id)
            REFERENCES fee_invoices (school_id, student_id, id),
          CONSTRAINT ck_fee_adjustments_kind_valid CHECK (
            kind IN ('credit_note', 'waiver', 'opening_credit')
            AND (kind = 'opening_credit') = (invoice_id IS NULL)),
          CONSTRAINT ck_fee_adjustments_amount_valid CHECK (amount_minor BETWEEN 1 AND {MAX_MINOR}),
          CONSTRAINT ck_fee_adjustments_reason CHECK (length(btrim(reason)) >= 3),
          CONSTRAINT ck_fee_adjustments_status_valid CHECK (status IN ('pending', 'approved', 'rejected')),
          CONSTRAINT ck_fee_adjustments_decided CHECK (
            (status = 'pending') = (decided_by IS NULL) AND (status = 'approved') = (number IS NOT NULL)
            AND (status = 'approved') = (decided_on IS NOT NULL))
        );
        CREATE INDEX ix_fee_adjustments_status ON fee_adjustments (school_id, status, created_at);
        CREATE INDEX ix_fee_adjustments_invoice ON fee_adjustments (school_id, invoice_id);

        CREATE TABLE fee_refunds (
          {ID}, {SCHOOL},
          student_id uuid NOT NULL,
          payment_id uuid NOT NULL,
          number varchar(40),
          kind varchar(8) NOT NULL,
          method varchar(20) NOT NULL,
          amount_minor bigint NOT NULL,
          currency varchar(3) NOT NULL,
          reason varchar(500) NOT NULL,
          status varchar(10) NOT NULL DEFAULT 'requested',
          reference varchar(80),
          provider_refund_id varchar(80),
          failure_code varchar(60),
          requested_by uuid NOT NULL,
          decided_by uuid,
          decided_at timestamptz,
          decision_note varchar(500),
          processed_at timestamptz,
          processed_on date,
          {TS},
          CONSTRAINT uq_fee_refunds_student_id UNIQUE (school_id, student_id, id),
          CONSTRAINT uq_fee_refunds_number UNIQUE (school_id, number),
          CONSTRAINT uq_fee_refunds_provider UNIQUE (school_id, provider_refund_id),
          CONSTRAINT fk_fee_refunds_payment FOREIGN KEY (school_id, student_id, payment_id)
            REFERENCES fee_payments (school_id, student_id, id),
          CONSTRAINT ck_fee_refunds_kind_valid CHECK (kind IN ('refund', 'reversal')),
          CONSTRAINT ck_fee_refunds_method_valid CHECK (
            method IN ('cash', 'upi', 'bank_transfer', 'cheque', 'card', 'other', 'gateway', 'none')
            AND (kind = 'reversal') = (method = 'none')),
          CONSTRAINT ck_fee_refunds_amount_valid CHECK (amount_minor BETWEEN 1 AND {MAX_MINOR}),
          CONSTRAINT ck_fee_refunds_reason CHECK (length(btrim(reason)) >= 3),
          CONSTRAINT ck_fee_refunds_status_valid CHECK (
            status IN ('requested', 'rejected', 'processing', 'processed', 'failed')),
          CONSTRAINT ck_fee_refunds_decided CHECK ((status = 'requested') = (decided_by IS NULL)),
          CONSTRAINT ck_fee_refunds_processed CHECK (
            (status = 'processed') = (number IS NOT NULL AND processed_at IS NOT NULL AND processed_on IS NOT NULL))
        );
        CREATE INDEX ix_fee_refunds_payment ON fee_refunds (school_id, payment_id);
        CREATE INDEX ix_fee_refunds_status ON fee_refunds (school_id, status, created_at);

        -- Money applied to an invoice (positive) or released from it again (negative).
        CREATE TABLE fee_allocations (
          {ID}, {SCHOOL},
          student_id uuid NOT NULL,
          invoice_id uuid NOT NULL,
          payment_id uuid,
          adjustment_id uuid,
          amount_minor bigint NOT NULL,
          cause varchar(10) NOT NULL,
          refund_id uuid,
          {CREATED},
          CONSTRAINT fk_fee_allocations_invoice FOREIGN KEY (school_id, student_id, invoice_id)
            REFERENCES fee_invoices (school_id, student_id, id),
          CONSTRAINT fk_fee_allocations_payment FOREIGN KEY (school_id, student_id, payment_id)
            REFERENCES fee_payments (school_id, student_id, id),
          CONSTRAINT fk_fee_allocations_adjustment FOREIGN KEY (school_id, student_id, adjustment_id)
            REFERENCES fee_adjustments (school_id, student_id, id),
          CONSTRAINT fk_fee_allocations_refund FOREIGN KEY (school_id, student_id, refund_id)
            REFERENCES fee_refunds (school_id, student_id, id),
          CONSTRAINT ck_fee_allocations_source CHECK ((payment_id IS NULL) <> (adjustment_id IS NULL)),
          CONSTRAINT ck_fee_allocations_cause_valid CHECK (
            (cause = 'applied' AND amount_minor > 0 AND refund_id IS NULL)
            OR (cause = 'refund' AND amount_minor < 0 AND refund_id IS NOT NULL)
            OR (cause = 'released' AND amount_minor < 0 AND refund_id IS NULL))
        );
        CREATE INDEX ix_fee_allocations_invoice ON fee_allocations (school_id, invoice_id);
        CREATE INDEX ix_fee_allocations_payment ON fee_allocations (school_id, payment_id);
        CREATE INDEX ix_fee_allocations_adjustment ON fee_allocations (school_id, adjustment_id);

        -- Positive: the family owes more. Negative: they owe less. The balance is the sum.
        CREATE TABLE fee_ledger_entries (
          {ID}, {SCHOOL},
          seq bigint GENERATED ALWAYS AS IDENTITY,
          student_id uuid NOT NULL,
          academic_year_id uuid,
          entry_type varchar(16) NOT NULL,
          amount_minor bigint NOT NULL,
          currency varchar(3) NOT NULL,
          occurred_on date NOT NULL,
          description varchar(200) NOT NULL,
          invoice_id uuid,
          payment_id uuid,
          adjustment_id uuid,
          refund_id uuid,
          actor_user_id uuid,
          source varchar(10) NOT NULL,
          {CREATED},
          CONSTRAINT fk_fee_ledger_entries_student FOREIGN KEY (school_id, student_id)
            REFERENCES students (school_id, id),
          CONSTRAINT fk_fee_ledger_entries_invoice FOREIGN KEY (school_id, student_id, invoice_id)
            REFERENCES fee_invoices (school_id, student_id, id),
          CONSTRAINT fk_fee_ledger_entries_payment FOREIGN KEY (school_id, student_id, payment_id)
            REFERENCES fee_payments (school_id, student_id, id),
          CONSTRAINT fk_fee_ledger_entries_adjustment FOREIGN KEY (school_id, student_id, adjustment_id)
            REFERENCES fee_adjustments (school_id, student_id, id),
          CONSTRAINT fk_fee_ledger_entries_refund FOREIGN KEY (school_id, student_id, refund_id)
            REFERENCES fee_refunds (school_id, student_id, id),
          CONSTRAINT ck_fee_ledger_entries_source_valid CHECK (source IN ('staff', 'gateway', 'system')),
          CONSTRAINT ck_fee_ledger_entries_type_valid CHECK (
            num_nonnulls(invoice_id, payment_id, adjustment_id, refund_id) = 1 AND (
              (entry_type = 'opening_balance' AND ((invoice_id IS NOT NULL AND amount_minor > 0)
                OR (adjustment_id IS NOT NULL AND amount_minor < 0)))
              OR (entry_type = 'invoice' AND invoice_id IS NOT NULL AND amount_minor >= 0)
              OR (entry_type = 'cancellation' AND invoice_id IS NOT NULL AND amount_minor <= 0)
              OR (entry_type = 'payment' AND payment_id IS NOT NULL AND amount_minor < 0)
              OR (entry_type = 'credit' AND adjustment_id IS NOT NULL AND amount_minor < 0)
              OR (entry_type IN ('refund', 'reversal') AND refund_id IS NOT NULL AND amount_minor > 0)))
        );
        CREATE UNIQUE INDEX uq_fee_ledger_entries_invoice ON fee_ledger_entries (school_id, invoice_id)
          WHERE entry_type <> 'cancellation';
        CREATE UNIQUE INDEX uq_fee_ledger_entries_cancel ON fee_ledger_entries (school_id, invoice_id)
          WHERE entry_type = 'cancellation';
        CREATE UNIQUE INDEX uq_fee_ledger_entries_payment ON fee_ledger_entries (school_id, payment_id);
        CREATE UNIQUE INDEX uq_fee_ledger_entries_adjustment ON fee_ledger_entries (school_id, adjustment_id);
        CREATE UNIQUE INDEX uq_fee_ledger_entries_refund ON fee_ledger_entries (school_id, refund_id);
        CREATE INDEX ix_fee_ledger_entries_student ON fee_ledger_entries (school_id, student_id, seq);
        CREATE INDEX ix_fee_ledger_entries_day ON fee_ledger_entries (school_id, occurred_on);

        -- What a receipt said when it was issued. Its PDF is always drawn from this.
        CREATE TABLE fee_receipts (
          {ID}, {SCHOOL},
          student_id uuid NOT NULL,
          number varchar(40) NOT NULL,
          kind varchar(8) NOT NULL,
          payment_id uuid,
          refund_id uuid,
          amount_minor bigint NOT NULL,
          issued_on date NOT NULL,
          document jsonb NOT NULL,
          {CREATED},
          CONSTRAINT uq_fee_receipts_number UNIQUE (school_id, number),
          CONSTRAINT uq_fee_receipts_payment UNIQUE (school_id, payment_id),
          CONSTRAINT uq_fee_receipts_refund UNIQUE (school_id, refund_id),
          CONSTRAINT fk_fee_receipts_payment FOREIGN KEY (school_id, student_id, payment_id)
            REFERENCES fee_payments (school_id, student_id, id),
          CONSTRAINT fk_fee_receipts_refund FOREIGN KEY (school_id, student_id, refund_id)
            REFERENCES fee_refunds (school_id, student_id, id),
          CONSTRAINT ck_fee_receipts_kind_valid CHECK (
            (kind = 'payment' AND payment_id IS NOT NULL AND refund_id IS NULL)
            OR (kind = 'refund' AND refund_id IS NOT NULL AND payment_id IS NULL))
        );
        CREATE INDEX ix_fee_receipts_student ON fee_receipts (school_id, student_id, created_at);

        CREATE TABLE payment_events (
          {ID}, {SCHOOL},
          account_id uuid NOT NULL,
          provider_event_id varchar(120) NOT NULL,
          event_type varchar(60) NOT NULL,
          body_sha256 varchar(64) NOT NULL,
          facts jsonb NOT NULL,
          outcome varchar(12) NOT NULL DEFAULT 'received',
          deliveries integer NOT NULL DEFAULT 1,
          processed_at timestamptz,
          {TS},
          CONSTRAINT uq_payment_events_once UNIQUE (school_id, account_id, provider_event_id),
          CONSTRAINT fk_payment_events_account FOREIGN KEY (school_id, account_id)
            REFERENCES payment_gateway_accounts (school_id, id),
          CONSTRAINT ck_payment_events_outcome_valid CHECK (
            outcome IN ('received', 'applied', 'already', 'ignored', 'review'))
        );
        CREATE INDEX ix_payment_events_recent ON payment_events (school_id, created_at DESC);

        -- What was counted against what was recorded. A correction is a new row.
        CREATE TABLE fee_reconciliations (
          {ID}, {SCHOOL},
          seq bigint GENERATED ALWAYS AS IDENTITY,
          day date NOT NULL,
          method varchar(20) NOT NULL,
          expected_minor bigint NOT NULL,
          counted_minor bigint NOT NULL,
          difference_minor bigint GENERATED ALWAYS AS (counted_minor - expected_minor) STORED,
          payment_count integer NOT NULL,
          details jsonb NOT NULL DEFAULT '{{}}'::jsonb,
          note varchar(500),
          actor_user_id uuid,
          {CREATED},
          CONSTRAINT ck_fee_reconciliations_note CHECK (counted_minor = expected_minor OR note IS NOT NULL)
        );
        CREATE INDEX ix_fee_reconciliations_day ON fee_reconciliations (school_id, day, method, seq DESC);
        """
    )

    # ---- communication ---------------------------------------------------------------------------
    _sql(
        f"""
        CREATE TABLE communication_settings (
          school_id uuid NOT NULL PRIMARY KEY REFERENCES schools (id) ON DELETE RESTRICT,
          parent_messages boolean NOT NULL DEFAULT true,
          teacher_messages boolean NOT NULL DEFAULT true,
          email_enabled boolean NOT NULL DEFAULT false,
          sms_enabled boolean NOT NULL DEFAULT false,
          whatsapp_enabled boolean NOT NULL DEFAULT false,
          quiet_from time NOT NULL DEFAULT '20:00',
          quiet_until time NOT NULL DEFAULT '08:00',
          updated_by uuid,
          {TS}
        );

        CREATE TABLE reminder_rules (
          {ID}, {SCHOOL},
          kind varchar(24) NOT NULL,
          enabled boolean NOT NULL DEFAULT false,
          offsets smallint[] NOT NULL,
          channels varchar(10)[] NOT NULL DEFAULT '{{}}',
          updated_by uuid,
          {TS},
          CONSTRAINT uq_reminder_rules_kind UNIQUE (school_id, kind),
          CONSTRAINT ck_reminder_rules_kind_valid CHECK (kind IN (
            'fee_upcoming', 'fee_overdue', 'installment_upcoming', 'exam_upcoming', 'assignment_due',
            'announcement_expiring')),
          CONSTRAINT ck_reminder_rules_offsets_valid CHECK (
            cardinality(offsets) BETWEEN 1 AND 6 AND 0 <= ALL (offsets) AND 90 >= ALL (offsets)),
          CONSTRAINT ck_reminder_rules_channels_valid CHECK (
            channels <@ '{{email,sms,whatsapp}}'::varchar(10)[])
        );

        CREATE TABLE announcements (
          {ID}, {SCHOOL},
          title varchar(160) NOT NULL,
          body text NOT NULL,
          priority varchar(10) NOT NULL DEFAULT 'normal',
          requires_ack boolean NOT NULL DEFAULT false,
          audience jsonb NOT NULL,
          channels varchar(10)[] NOT NULL DEFAULT '{{}}',
          status varchar(10) NOT NULL DEFAULT 'draft',
          version integer NOT NULL DEFAULT 1,
          publish_at timestamptz,
          published_at timestamptz,
          expires_at timestamptz,
          created_by_user_id uuid NOT NULL,
          created_by_membership_id uuid NOT NULL,
          {TS},
          CONSTRAINT uq_announcements_school_id_id UNIQUE (school_id, id),
          CONSTRAINT fk_announcements_author FOREIGN KEY (school_id, created_by_membership_id)
            REFERENCES memberships (school_id, id),
          CONSTRAINT ck_announcements_text CHECK (length(btrim(title)) >= 2 AND length(body) BETWEEN 1 AND 10000),
          CONSTRAINT ck_announcements_priority_valid CHECK (priority IN ('normal', 'important', 'urgent')),
          CONSTRAINT ck_announcements_channels_valid CHECK (channels <@ '{{email,sms,whatsapp}}'::varchar(10)[]),
          CONSTRAINT ck_announcements_status_valid CHECK (
            status IN ('draft', 'scheduled', 'published', 'cancelled', 'archived')),
          CONSTRAINT ck_announcements_scheduled CHECK (status <> 'scheduled' OR publish_at IS NOT NULL),
          CONSTRAINT ck_announcements_published CHECK (
            status NOT IN ('published', 'archived') OR published_at IS NOT NULL)
        );
        CREATE INDEX ix_announcements_status ON announcements (school_id, status, published_at DESC);

        -- Who it was addressed to, fixed when it was published. This alone decides who can see it.
        CREATE TABLE announcement_recipients (
          {ID}, {SCHOOL},
          announcement_id uuid NOT NULL,
          membership_id uuid NOT NULL,
          -- For guardians: the children that made them a recipient. Access ends with the links.
          student_ids uuid[] NOT NULL DEFAULT '{{}}',
          read_at timestamptz,
          acknowledged_at timestamptz,
          {CREATED},
          CONSTRAINT uq_announcement_recipients_once UNIQUE (school_id, announcement_id, membership_id),
          CONSTRAINT fk_announcement_recipients_announcement FOREIGN KEY (school_id, announcement_id)
            REFERENCES announcements (school_id, id),
          CONSTRAINT fk_announcement_recipients_membership FOREIGN KEY (school_id, membership_id)
            REFERENCES memberships (school_id, id)
        );
        CREATE INDEX ix_announcement_recipients_member ON announcement_recipients (school_id, membership_id);

        CREATE TABLE announcement_events (
          {ID}, {SCHOOL},
          seq bigint GENERATED ALWAYS AS IDENTITY,
          announcement_id uuid NOT NULL,
          event varchar(12) NOT NULL,
          version integer NOT NULL,
          content jsonb NOT NULL,
          reason varchar(500),
          actor_user_id uuid,
          {CREATED},
          CONSTRAINT fk_announcement_events_announcement FOREIGN KEY (school_id, announcement_id)
            REFERENCES announcements (school_id, id),
          CONSTRAINT ck_announcement_events_event_valid CHECK (event IN (
            'created', 'edited', 'scheduled', 'unscheduled', 'published', 'cancelled', 'archived'))
        );
        CREATE INDEX ix_announcement_events_announcement ON announcement_events (school_id, announcement_id, seq);

        CREATE TABLE conversations (
          {ID}, {SCHOOL},
          student_id uuid NOT NULL,
          parent_membership_id uuid NOT NULL,
          parent_role varchar(20) NOT NULL DEFAULT 'parent',
          -- NULL: with the school office.
          teacher_membership_id uuid,
          teacher_role varchar(20) NOT NULL DEFAULT 'teacher',
          topic varchar(12) NOT NULL,
          subject varchar(160) NOT NULL,
          status varchar(10) NOT NULL DEFAULT 'open',
          escalated_at timestamptz,
          escalated_by uuid,
          closed_at timestamptz,
          closed_by uuid,
          last_message_at timestamptz NOT NULL DEFAULT now(),
          {TS},
          CONSTRAINT uq_conversations_school_id_id UNIQUE (school_id, id),
          CONSTRAINT fk_conversations_student FOREIGN KEY (school_id, student_id) REFERENCES students (school_id, id),
          CONSTRAINT fk_conversations_parent FOREIGN KEY (school_id, parent_membership_id, parent_role)
            REFERENCES memberships (school_id, id, role),
          CONSTRAINT fk_conversations_teacher FOREIGN KEY (school_id, teacher_membership_id, teacher_role)
            REFERENCES memberships (school_id, id, role),
          CONSTRAINT ck_conversations_roles CHECK (parent_role = 'parent' AND teacher_role = 'teacher'),
          CONSTRAINT ck_conversations_topic_valid CHECK (
            topic IN ('academic', 'attendance', 'fees', 'transport', 'wellbeing', 'other')),
          CONSTRAINT ck_conversations_status_valid CHECK (status IN ('open', 'closed')),
          CONSTRAINT ck_conversations_closed CHECK ((status = 'closed') = (closed_at IS NOT NULL))
        );
        CREATE INDEX ix_conversations_parent ON conversations (school_id, parent_membership_id, last_message_at DESC);
        CREATE INDEX ix_conversations_teacher ON conversations (school_id, teacher_membership_id, last_message_at DESC);
        CREATE INDEX ix_conversations_recent ON conversations (school_id, status, last_message_at DESC);

        CREATE TABLE messages (
          {ID}, {SCHOOL},
          seq bigint GENERATED ALWAYS AS IDENTITY,
          conversation_id uuid NOT NULL,
          kind varchar(8) NOT NULL DEFAULT 'message',
          sender_membership_id uuid NOT NULL,
          sender_role varchar(20) NOT NULL,
          body varchar(4000) NOT NULL,
          {CREATED},
          CONSTRAINT uq_messages_school_id_id UNIQUE (school_id, id),
          CONSTRAINT fk_messages_conversation FOREIGN KEY (school_id, conversation_id)
            REFERENCES conversations (school_id, id),
          CONSTRAINT fk_messages_sender FOREIGN KEY (school_id, sender_membership_id, sender_role)
            REFERENCES memberships (school_id, id, role),
          -- A student can never take part, whatever the application does.
          CONSTRAINT ck_messages_sender_valid CHECK (sender_role IN ('parent', 'teacher', 'school_admin')),
          CONSTRAINT ck_messages_kind_valid CHECK (kind IN ('message', 'event'))
        );
        CREATE INDEX ix_messages_conversation ON messages (school_id, conversation_id, seq);

        CREATE TABLE conversation_reads (
          school_id uuid NOT NULL REFERENCES schools (id) ON DELETE RESTRICT,
          conversation_id uuid NOT NULL,
          membership_id uuid NOT NULL,
          last_seq bigint NOT NULL,
          PRIMARY KEY (school_id, conversation_id, membership_id),
          CONSTRAINT fk_conversation_reads_conversation FOREIGN KEY (school_id, conversation_id)
            REFERENCES conversations (school_id, id),
          CONSTRAINT fk_conversation_reads_membership FOREIGN KEY (school_id, membership_id)
            REFERENCES memberships (school_id, id)
        );

        CREATE TABLE communication_files (
          {ID}, {SCHOOL},
          announcement_id uuid,
          message_id uuid,
          file_name varchar(160) NOT NULL,
          content_type varchar(100) NOT NULL,
          byte_size integer NOT NULL,
          sha256 varchar(64) NOT NULL,
          data bytea NOT NULL,
          uploaded_by uuid NOT NULL,
          {CREATED},
          CONSTRAINT fk_communication_files_announcement FOREIGN KEY (school_id, announcement_id)
            REFERENCES announcements (school_id, id),
          CONSTRAINT fk_communication_files_message FOREIGN KEY (school_id, message_id)
            REFERENCES messages (school_id, id),
          CONSTRAINT ck_communication_files_owner CHECK ((announcement_id IS NULL) <> (message_id IS NULL)),
          CONSTRAINT ck_communication_files_size_valid CHECK (
            byte_size BETWEEN 1 AND 5242880 AND octet_length(data) = byte_size)
        );
        CREATE INDEX ix_communication_files_announcement ON communication_files (school_id, announcement_id);
        CREATE INDEX ix_communication_files_message ON communication_files (school_id, message_id);

        CREATE TABLE contact_preferences (
          {ID}, {SCHOOL},
          membership_id uuid NOT NULL,
          channel varchar(10) NOT NULL,
          allowed boolean NOT NULL,
          changed_by uuid,
          changed_at timestamptz NOT NULL DEFAULT now(),
          notice_version varchar(20) NOT NULL,
          -- Set when the provider reports a permanent failure (a bounce or a complaint).
          -- Keyed hash of the address the person confirmed; a changed address needs a new check.
          verified_for varchar(64),
          blocked_reason varchar(30),
          blocked_at timestamptz,
          CONSTRAINT uq_contact_preferences_once UNIQUE (school_id, membership_id, channel),
          CONSTRAINT fk_contact_preferences_membership FOREIGN KEY (school_id, membership_id)
            REFERENCES memberships (school_id, id),
          CONSTRAINT ck_contact_preferences_channel_valid CHECK (channel IN ('email', 'sms', 'whatsapp'))
        );

        -- Each attempt to reach someone outside the app. The event itself is the notification.
        CREATE TABLE message_deliveries (
          {ID}, {SCHOOL},
          membership_id uuid NOT NULL,
          kind varchar(30) NOT NULL,
          channel varchar(10) NOT NULL,
          template_key varchar(60) NOT NULL,
          template_version smallint NOT NULL,
          dedupe_key varchar(160) NOT NULL,
          link varchar(200),
          status varchar(10) NOT NULL DEFAULT 'queued',
          reason varchar(40),
          provider varchar(20),
          provider_message_id varchar(200),
          attempts smallint NOT NULL DEFAULT 0,
          sent_at timestamptz,
          delivered_at timestamptz,
          {TS},
          CONSTRAINT uq_message_deliveries_once UNIQUE (school_id, membership_id, channel, dedupe_key),
          CONSTRAINT fk_message_deliveries_membership FOREIGN KEY (school_id, membership_id)
            REFERENCES memberships (school_id, id),
          CONSTRAINT ck_message_deliveries_channel_valid CHECK (channel IN ('email', 'sms', 'whatsapp')),
          CONSTRAINT ck_message_deliveries_status_valid CHECK (status IN (
            'queued', 'sending', 'sent', 'delivered', 'read', 'failed', 'bounced', 'skipped', 'unknown'))
        );
        CREATE INDEX ix_message_deliveries_recent ON message_deliveries (school_id, created_at DESC);
        """
    )

    # ---- guards ----------------------------------------------------------------------------------
    _sql(
        """
        -- Shared by every record with a life cycle: the status only moves along the steps given as
        -- 'from>to', and only the named columns can change.
        CREATE FUNCTION app.guard_record() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE before jsonb := to_jsonb(OLD); after jsonb := to_jsonb(NEW); col text; steps text[];
        BEGIN
          steps := string_to_array(TG_ARGV[0], ' ');
          IF OLD.status IS DISTINCT FROM NEW.status AND NOT ((OLD.status || '>' || NEW.status) = ANY (steps)) THEN
            RAISE EXCEPTION 'invalid status change' USING ERRCODE = 'check_violation',
              CONSTRAINT = 'guard_' || TG_TABLE_NAME || '_status';
          END IF;
          -- Columns that can change at any time.
          FOREACH col IN ARRAY string_to_array(TG_ARGV[1], ' ') LOOP
            before := before - col; after := after - col;
          END LOOP;
          -- Columns that are filled in by a status change, once, and by nothing else.
          IF OLD.status IS DISTINCT FROM NEW.status THEN
            FOREACH col IN ARRAY string_to_array(TG_ARGV[2], ' ') LOOP
              IF (before -> col) = 'null'::jsonb THEN before := before - col; after := after - col; END IF;
            END LOOP;
          END IF;
          IF (before - 'status' - 'updated_at') IS DISTINCT FROM (after - 'status' - 'updated_at') THEN
            RAISE EXCEPTION 'this record is immutable' USING ERRCODE = 'check_violation',
              CONSTRAINT = 'guard_' || TG_TABLE_NAME || '_immutable';
          END IF;
          RETURN NEW;
        END $$;

        CREATE TRIGGER fee_concessions_guard BEFORE UPDATE ON fee_concessions FOR EACH ROW EXECUTE FUNCTION
          app.guard_record('pending>approved pending>rejected approved>revoked', '',
            'decided_by decided_at decision_note revoked_by revoked_at revoke_reason');
        CREATE TRIGGER fee_assignments_guard BEFORE UPDATE ON fee_assignments FOR EACH ROW EXECUTE FUNCTION
          app.guard_record('active>ended', '', 'ended_on ended_by end_reason');
        CREATE TRIGGER fee_invoices_guard BEFORE UPDATE ON fee_invoices FOR EACH ROW EXECUTE FUNCTION
          app.guard_record('draft>issued draft>cancelled issued>cancelled', 'reminders_paused',
            'number issued_by issued_at cancelled_by cancelled_at cancel_reason');
        CREATE TRIGGER fee_payments_guard BEFORE UPDATE ON fee_payments FOR EACH ROW EXECUTE FUNCTION
          app.guard_record('pending>confirmed pending>failed pending>cancelled', '',
            'confirmed_by confirmed_at confirmed_on closed_by closed_at failure_reason');
        CREATE TRIGGER fee_adjustments_guard BEFORE UPDATE ON fee_adjustments FOR EACH ROW EXECUTE FUNCTION
          app.guard_record('pending>approved pending>rejected', '',
            'number decided_by decided_at decided_on decision_note');
        CREATE TRIGGER fee_refunds_guard BEFORE UPDATE ON fee_refunds FOR EACH ROW EXECUTE FUNCTION
          app.guard_record('requested>rejected requested>processing requested>processed processing>processed processing>failed',
            'provider_refund_id reference',
            'number decided_by decided_at decision_note processed_at processed_on failure_code');
        -- A provider can confirm a payment after our order ran out or was marked failed.
        CREATE TRIGGER payment_orders_guard BEFORE UPDATE ON payment_orders FOR EACH ROW EXECUTE FUNCTION
          app.guard_record('created>open created>failed created>expired created>paid created>review open>paid open>failed open>expired open>review failed>paid failed>review expired>paid expired>review review>paid',
            'provider_order_id checkout_url last_checked_at failure_code', '');

        CREATE FUNCTION app.guard_fee_plan() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF OLD.status <> 'draft' AND (
               (to_jsonb(NEW) - 'status' - 'updated_at') IS DISTINCT FROM (to_jsonb(OLD) - 'status' - 'updated_at')
               OR (NEW.status <> OLD.status AND NOT (OLD.status = 'active' AND NEW.status = 'archived'))) THEN
            RAISE EXCEPTION 'a plan in use is immutable' USING ERRCODE = 'check_violation',
              CONSTRAINT = 'guard_fee_plans_immutable';
          END IF;
          RETURN NEW;
        END $$;
        CREATE TRIGGER fee_plans_guard BEFORE UPDATE ON fee_plans
          FOR EACH ROW EXECUTE FUNCTION app.guard_fee_plan();

        CREATE FUNCTION app.guard_fee_plan_part() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE st text; r record;
        BEGIN
          IF TG_OP = 'DELETE' THEN r := OLD; ELSE r := NEW; END IF;
          SELECT p.status INTO st FROM fee_plans p WHERE p.school_id = r.school_id AND p.id = r.plan_id FOR SHARE;
          IF st IS DISTINCT FROM 'draft' OR TG_OP = 'UPDATE' THEN
            RAISE EXCEPTION 'a plan in use is immutable' USING ERRCODE = 'check_violation',
              CONSTRAINT = 'guard_fee_plans_immutable';
          END IF;
          RETURN r;
        END $$;
        CREATE TRIGGER fee_plan_items_guard BEFORE INSERT OR UPDATE OR DELETE ON fee_plan_items
          FOR EACH ROW EXECUTE FUNCTION app.guard_fee_plan_part();
        CREATE TRIGGER fee_plan_installments_guard BEFORE INSERT OR UPDATE OR DELETE ON fee_plan_installments
          FOR EACH ROW EXECUTE FUNCTION app.guard_fee_plan_part();

        CREATE FUNCTION app.guard_fee_invoice_line() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE st text;
        BEGIN
          SELECT i.status INTO st FROM fee_invoices i
            WHERE i.school_id = NEW.school_id AND i.id = NEW.invoice_id FOR SHARE;
          IF st IS DISTINCT FROM 'draft' THEN
            RAISE EXCEPTION 'an issued invoice is immutable' USING ERRCODE = 'check_violation',
              CONSTRAINT = 'guard_fee_invoices_immutable';
          END IF;
          RETURN NEW;
        END $$;
        CREATE TRIGGER fee_invoice_lines_guard BEFORE INSERT ON fee_invoice_lines
          FOR EACH ROW EXECUTE FUNCTION app.guard_fee_invoice_line();

        CREATE FUNCTION app.guard_fee_allocation() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE st text; top bigint; available bigint; used bigint; pair bigint; total bigint;
        BEGIN
          SELECT i.status, i.total_minor INTO st, top FROM fee_invoices i
            WHERE i.school_id = NEW.school_id AND i.id = NEW.invoice_id FOR UPDATE;
          IF st IS DISTINCT FROM 'issued' THEN
            RAISE EXCEPTION 'invoice is not open' USING ERRCODE = 'check_violation',
              CONSTRAINT = 'guard_fee_allocations_invoice';
          END IF;
          IF NEW.payment_id IS NOT NULL THEN
            SELECT p.amount_minor INTO available FROM fee_payments p WHERE p.school_id = NEW.school_id
              AND p.id = NEW.payment_id AND p.status = 'confirmed' FOR UPDATE;
            available := available - (SELECT coalesce(sum(r.amount_minor), 0) FROM fee_refunds r
              WHERE r.school_id = NEW.school_id AND r.payment_id = NEW.payment_id AND r.status = 'processed');
          ELSE
            SELECT a.amount_minor INTO available FROM fee_adjustments a WHERE a.school_id = NEW.school_id
              AND a.id = NEW.adjustment_id AND a.status = 'approved' FOR UPDATE;
          END IF;
          SELECT coalesce(sum(a.amount_minor), 0),
                 coalesce(sum(a.amount_minor) FILTER (WHERE a.invoice_id = NEW.invoice_id), 0)
            INTO used, pair FROM fee_allocations a
            WHERE a.school_id = NEW.school_id AND (a.payment_id = NEW.payment_id OR a.adjustment_id = NEW.adjustment_id);
          SELECT coalesce(sum(a.amount_minor), 0) INTO total FROM fee_allocations a
            WHERE a.school_id = NEW.school_id AND a.invoice_id = NEW.invoice_id;
          IF available IS NULL OR (NEW.amount_minor > 0 AND used + NEW.amount_minor > available)
             OR pair + NEW.amount_minor < 0 OR total + NEW.amount_minor NOT BETWEEN 0 AND top THEN
            RAISE EXCEPTION 'allocation exceeds what is available' USING ERRCODE = 'check_violation',
              CONSTRAINT = 'guard_fee_allocations_amount';
          END IF;
          RETURN NEW;
        END $$;
        CREATE TRIGGER fee_allocations_guard BEFORE INSERT ON fee_allocations
          FOR EACH ROW EXECUTE FUNCTION app.guard_fee_allocation();

        -- Money promised back never exceeds what was paid, counting requests still open.
        CREATE FUNCTION app.guard_fee_refund() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE paid bigint; st text; others bigint; returned bigint; allocated bigint;
        BEGIN
          IF NEW.status IN ('rejected', 'failed') THEN RETURN NEW; END IF;
          SELECT p.amount_minor, p.status INTO paid, st FROM fee_payments p
            WHERE p.school_id = NEW.school_id AND p.id = NEW.payment_id FOR UPDATE;
          SELECT coalesce(sum(r.amount_minor), 0),
                 coalesce(sum(r.amount_minor) FILTER (WHERE r.status = 'processed'), 0)
            INTO others, returned FROM fee_refunds r
            WHERE r.school_id = NEW.school_id AND r.payment_id = NEW.payment_id AND r.id <> NEW.id
              AND r.status NOT IN ('rejected', 'failed');
          IF st IS DISTINCT FROM 'confirmed' OR others + NEW.amount_minor > paid THEN
            RAISE EXCEPTION 'refund exceeds the payment' USING ERRCODE = 'check_violation',
              CONSTRAINT = 'guard_fee_refunds_amount';
          END IF;
          IF NEW.status = 'processed' THEN
            SELECT coalesce(sum(a.amount_minor), 0) INTO allocated FROM fee_allocations a
              WHERE a.school_id = NEW.school_id AND a.payment_id = NEW.payment_id;
            IF allocated + returned + NEW.amount_minor > paid THEN
              RAISE EXCEPTION 'refunded money is still applied to an invoice' USING ERRCODE = 'check_violation',
                CONSTRAINT = 'guard_fee_refunds_allocated';
            END IF;
          END IF;
          RETURN NEW;
        END $$;
        CREATE TRIGGER fee_refunds_amount BEFORE INSERT OR UPDATE ON fee_refunds
          FOR EACH ROW EXECUTE FUNCTION app.guard_fee_refund();

        -- At commit: whatever counts as money has its ledger entry, with the right amount.
        CREATE FUNCTION app.check_ledger() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE posted bigint; expected bigint; lines bigint; cancelled boolean; doc jsonb := to_jsonb(NEW);
        BEGIN
          IF TG_TABLE_NAME = 'fee_invoices' THEN
            IF doc ->> 'number' IS NULL THEN RETURN NULL; END IF;
            expected := (doc ->> 'total_minor')::bigint;
            SELECT sum(l.amount_minor) FILTER (WHERE l.entry_type <> 'cancellation'),
                   coalesce(bool_or(l.entry_type = 'cancellation'), false)
              INTO posted, cancelled FROM fee_ledger_entries l
              WHERE l.school_id = NEW.school_id AND l.invoice_id = NEW.id;
            SELECT sum(x.total_minor) INTO lines FROM fee_invoice_lines x
              WHERE x.school_id = NEW.school_id AND x.invoice_id = NEW.id;
            IF lines IS DISTINCT FROM expected OR cancelled <> (NEW.status = 'cancelled') THEN posted := NULL; END IF;
          ELSE
            IF NEW.status NOT IN ('confirmed', 'approved', 'processed') THEN RETURN NULL; END IF;
            expected := (doc ->> 'amount_minor')::bigint;
            SELECT abs(sum(l.amount_minor)) INTO posted FROM fee_ledger_entries l
              WHERE l.school_id = NEW.school_id AND CASE TG_TABLE_NAME
                WHEN 'fee_payments' THEN l.payment_id = NEW.id
                WHEN 'fee_adjustments' THEN l.adjustment_id = NEW.id
                ELSE l.refund_id = NEW.id END;
          END IF;
          IF posted IS DISTINCT FROM expected THEN
            RAISE EXCEPTION 'the ledger does not match' USING ERRCODE = 'check_violation',
              CONSTRAINT = 'guard_fee_ledger';
          END IF;
          RETURN NULL;
        END $$;
        CREATE CONSTRAINT TRIGGER fee_invoices_ledger AFTER INSERT OR UPDATE ON fee_invoices
          DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.check_ledger();
        CREATE CONSTRAINT TRIGGER fee_payments_ledger AFTER INSERT OR UPDATE ON fee_payments
          DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.check_ledger();
        CREATE CONSTRAINT TRIGGER fee_adjustments_ledger AFTER INSERT OR UPDATE ON fee_adjustments
          DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.check_ledger();
        CREATE CONSTRAINT TRIGGER fee_refunds_ledger AFTER INSERT OR UPDATE ON fee_refunds
          DEFERRABLE INITIALLY DEFERRED FOR EACH ROW EXECUTE FUNCTION app.check_ledger();

        CREATE FUNCTION app.guard_announcement() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
          IF OLD.status IN ('published', 'cancelled', 'archived') AND NOT (
               (to_jsonb(NEW) - 'status' - 'updated_at') = (to_jsonb(OLD) - 'status' - 'updated_at')
               AND (NEW.status = OLD.status OR (OLD.status = 'published' AND NEW.status = 'archived'))) THEN
            RAISE EXCEPTION 'a published announcement is immutable' USING ERRCODE = 'check_violation',
              CONSTRAINT = 'guard_announcements_immutable';
          END IF;
          RETURN NEW;
        END $$;
        CREATE TRIGGER announcements_guard BEFORE UPDATE ON announcements
          FOR EACH ROW EXECUTE FUNCTION app.guard_announcement();

        CREATE FUNCTION app.guard_communication_file() RETURNS trigger LANGUAGE plpgsql AS $$
        DECLARE r record; st text;
        BEGIN
          IF TG_OP = 'DELETE' THEN r := OLD; ELSE r := NEW; END IF;
          IF r.announcement_id IS NOT NULL THEN
            SELECT a.status INTO st FROM announcements a
              WHERE a.school_id = r.school_id AND a.id = r.announcement_id FOR SHARE;
          END IF;
          IF TG_OP = 'UPDATE' OR (r.message_id IS NOT NULL AND TG_OP = 'DELETE')
             OR (r.announcement_id IS NOT NULL AND coalesce(st, '') NOT IN ('draft', 'scheduled')) THEN
            RAISE EXCEPTION 'attachments cannot change after sending' USING ERRCODE = 'check_violation',
              CONSTRAINT = 'guard_announcements_immutable';
          END IF;
          RETURN r;
        END $$;
        CREATE TRIGGER communication_files_guard BEFORE INSERT OR UPDATE OR DELETE ON communication_files
          FOR EACH ROW EXECUTE FUNCTION app.guard_communication_file();
        """
    )

    # ---- row-level security + grants ---------------------------------------------------------------
    for table in TABLES:
        _sql(
            f"""
            ALTER TABLE {table} ENABLE ROW LEVEL SECURITY;
            ALTER TABLE {table} FORCE ROW LEVEL SECURITY;
            CREATE POLICY tenant_isolation ON {table}
              USING (school_id = app.current_school_id())
              WITH CHECK (school_id = app.current_school_id());
            """
        )
    mutable = ", ".join(t for t in TABLES if t not in APPEND_ONLY)
    _sql(
        f"""
        DO $$ BEGIN
          IF EXISTS (SELECT 1 FROM pg_roles WHERE rolname = '{APP_ROLE}') THEN
            GRANT SELECT, INSERT, UPDATE ON {mutable} TO {APP_ROLE};
            GRANT SELECT, INSERT ON {", ".join(APPEND_ONLY)} TO {APP_ROLE};
            GRANT DELETE ON {", ".join(DELETABLE)} TO {APP_ROLE};
          END IF;
        END $$
        """
    )


def downgrade() -> None:
    _sql(
        f"""
        DROP TABLE IF EXISTS {", ".join(reversed(TABLES))};
        DROP FUNCTION IF EXISTS app.guard_record();
        DROP FUNCTION IF EXISTS app.guard_fee_plan();
        DROP FUNCTION IF EXISTS app.guard_fee_plan_part();
        DROP FUNCTION IF EXISTS app.guard_fee_invoice_line();
        DROP FUNCTION IF EXISTS app.guard_fee_allocation();
        DROP FUNCTION IF EXISTS app.guard_fee_refund();
        DROP FUNCTION IF EXISTS app.check_ledger();
        DROP FUNCTION IF EXISTS app.guard_announcement();
        DROP FUNCTION IF EXISTS app.guard_communication_file();
        ALTER TABLE memberships DROP CONSTRAINT ck_memberships_role_valid;
        -- Fails if accountants exist: they must be removed on purpose, never silently.
        ALTER TABLE memberships ADD CONSTRAINT ck_memberships_role_valid
          CHECK (role IN ('school_admin', 'teacher', 'student', 'parent'));
        """
    )
