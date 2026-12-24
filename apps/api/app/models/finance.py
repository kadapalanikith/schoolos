"""M4 finance (migration 0007). All amounts are integers in minor units (paise). The database keeps
issued documents and the ledger immutable and checks every allocation and refund; the services
add helpful messages on top. See docs/finance/."""

import uuid
from datetime import date
from typing import Annotated, Any

from sqlalchemy import BigInteger, FetchedValue, ForeignKey, Identity, String
from sqlalchemy.dialects.postgresql import ARRAY, JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TenantScopedMixin, TimestampMixin
from app.models.academics import Created, Json, Moment

Minor = Annotated[int, mapped_column(BigInteger)]
JsonList = Annotated[list[dict[str, Any]], mapped_column(JSONB)]


class FinanceSettings(TimestampMixin, Base):
    __tablename__ = "finance_settings"

    school_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("schools.id"), primary_key=True)
    currency: Mapped[str] = mapped_column(default="INR")
    invoice_prefix: Mapped[str] = mapped_column(default="INV-")
    receipt_prefix: Mapped[str] = mapped_column(default="RCT-")
    credit_prefix: Mapped[str] = mapped_column(default="CRN-")
    refund_prefix: Mapped[str] = mapped_column(default="RFD-")
    number_padding: Mapped[int] = mapped_column(default=5)
    year_start_month: Mapped[int] = mapped_column(default=4)
    tax_label: Mapped[str] = mapped_column(default="Tax")
    tax_registration: Mapped[str | None]
    student_categories: Mapped[list[str]] = mapped_column(
        ARRAY(String), server_default=FetchedValue()
    )
    admission_categories: Mapped[list[str]] = mapped_column(
        ARRAY(String), server_default=FetchedValue()
    )
    payment_methods: Mapped[list[str]] = mapped_column(ARRAY(String), server_default=FetchedValue())
    other_method_label: Mapped[str | None]
    auto_invoice: Mapped[bool] = mapped_column(default=False)
    second_approver: Mapped[bool] = mapped_column(default=False)
    allow_partial_online: Mapped[bool] = mapped_column(default=True)
    min_online_minor: Mapped[Minor] = mapped_column(default=100)
    students_see_fees: Mapped[bool] = mapped_column(default=False)
    document_footer: Mapped[str | None]
    updated_by: Mapped[uuid.UUID | None]


class DocumentCounter(Base):
    __tablename__ = "document_counters"

    school_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("schools.id"), primary_key=True)
    kind: Mapped[str] = mapped_column(primary_key=True)
    period: Mapped[str] = mapped_column(primary_key=True)
    last_number: Mapped[int] = mapped_column(default=0)


class FeeHead(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "fee_heads"

    name: Mapped[str]
    category: Mapped[str]
    tax_rate_bp: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(default="active")


class FeeAccount(TimestampMixin, Base):
    __tablename__ = "fee_accounts"

    school_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("schools.id"), primary_key=True)
    student_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    student_category: Mapped[str | None]
    admission_category: Mapped[str | None]


class FeePlan(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "fee_plans"

    academic_year_id: Mapped[uuid.UUID]
    name: Mapped[str]
    version: Mapped[int] = mapped_column(default=1)
    previous_plan_id: Mapped[uuid.UUID | None]
    class_id: Mapped[uuid.UUID | None]
    section_id: Mapped[uuid.UUID | None]
    student_category: Mapped[str | None]
    admission_category: Mapped[str | None]
    frequency: Mapped[str]
    effective_from: Mapped[date]
    effective_to: Mapped[date | None]
    late_fee_kind: Mapped[str] = mapped_column(default="none")
    late_fee_minor: Mapped[Minor] = mapped_column(default=0)
    late_fee_bp: Mapped[int] = mapped_column(default=0)
    late_fee_grace_days: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(default="draft")
    created_by: Mapped[uuid.UUID]
    activated_by: Mapped[uuid.UUID | None]
    activated_at: Mapped[Moment | None]


class FeePlanItem(IdMixin, TenantScopedMixin, Base):
    __tablename__ = "fee_plan_items"

    plan_id: Mapped[uuid.UUID]
    head_id: Mapped[uuid.UUID]
    position: Mapped[int]
    amount_minor: Mapped[Minor]
    charged: Mapped[str] = mapped_column(default="every")


class FeePlanInstallment(IdMixin, TenantScopedMixin, Base):
    __tablename__ = "fee_plan_installments"

    plan_id: Mapped[uuid.UUID]
    position: Mapped[int]
    label: Mapped[str]
    issue_on: Mapped[date]
    due_on: Mapped[date]


class FeeAssignment(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "fee_assignments"

    student_id: Mapped[uuid.UUID]
    academic_year_id: Mapped[uuid.UUID]
    plan_id: Mapped[uuid.UUID]
    starts_on: Mapped[date]
    ended_on: Mapped[date | None]
    status: Mapped[str] = mapped_column(default="active")
    reason: Mapped[str | None]
    end_reason: Mapped[str | None]
    assigned_by: Mapped[uuid.UUID]
    ended_by: Mapped[uuid.UUID | None]


class FeeConcession(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "fee_concessions"

    student_id: Mapped[uuid.UUID]
    academic_year_id: Mapped[uuid.UUID]
    kind: Mapped[str]
    head_id: Mapped[uuid.UUID | None]
    percent_bp: Mapped[int | None]
    amount_minor: Mapped[Minor | None]
    starts_on: Mapped[date]
    ends_on: Mapped[date]
    reason: Mapped[str]
    status: Mapped[str] = mapped_column(default="pending")
    requested_by: Mapped[uuid.UUID]
    decided_by: Mapped[uuid.UUID | None]
    decided_at: Mapped[Moment | None]
    decision_note: Mapped[str | None]
    revoked_by: Mapped[uuid.UUID | None]
    revoked_at: Mapped[Moment | None]
    revoke_reason: Mapped[str | None]


class FeeInvoice(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "fee_invoices"

    student_id: Mapped[uuid.UUID]
    academic_year_id: Mapped[uuid.UUID]
    number: Mapped[str | None]
    kind: Mapped[str]
    title: Mapped[str]
    assignment_id: Mapped[uuid.UUID | None]
    installment: Mapped[int | None]
    section_id: Mapped[uuid.UUID | None]
    parent_invoice_id: Mapped[uuid.UUID | None]
    issue_on: Mapped[date]
    due_on: Mapped[date]
    currency: Mapped[str]
    gross_minor: Mapped[Minor]
    concession_minor: Mapped[Minor]
    tax_minor: Mapped[Minor]
    total_minor: Mapped[Minor]
    snapshot: Mapped[Json]
    note: Mapped[str | None]
    status: Mapped[str] = mapped_column(default="draft")
    created_by: Mapped[uuid.UUID | None]
    issued_by: Mapped[uuid.UUID | None]
    issued_at: Mapped[Moment | None]
    cancelled_by: Mapped[uuid.UUID | None]
    cancelled_at: Mapped[Moment | None]
    cancel_reason: Mapped[str | None]
    reminders_paused: Mapped[bool] = mapped_column(default=False)


class FeeInvoiceLine(IdMixin, TenantScopedMixin, Base):
    __tablename__ = "fee_invoice_lines"

    invoice_id: Mapped[uuid.UUID]
    position: Mapped[int]
    head_id: Mapped[uuid.UUID | None]
    description: Mapped[str]
    category: Mapped[str]
    gross_minor: Mapped[Minor]
    concession_minor: Mapped[Minor]
    tax_rate_bp: Mapped[int]
    tax_minor: Mapped[Minor]
    total_minor: Mapped[Minor]
    concessions: Mapped[JsonList] = mapped_column(default=list)


class PaymentGatewayAccount(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "payment_gateway_accounts"

    provider: Mapped[str]
    mode: Mapped[str] = mapped_column(default="test")
    label: Mapped[str]
    key_id: Mapped[str]
    key_secret_encrypted: Mapped[str]
    webhook_secret_encrypted: Mapped[str]
    previous_webhook_secret_encrypted: Mapped[str | None]
    status: Mapped[str] = mapped_column(default="inactive")
    last_webhook_at: Mapped[Moment | None]
    updated_by: Mapped[uuid.UUID | None]


class PaymentOrder(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "payment_orders"

    student_id: Mapped[uuid.UUID]
    account_id: Mapped[uuid.UUID]
    amount_minor: Mapped[Minor]
    currency: Mapped[str]
    allocations: Mapped[JsonList]
    client: Mapped[str] = mapped_column(default="web")
    status: Mapped[str] = mapped_column(default="created")
    idempotency_key: Mapped[str]
    provider_order_id: Mapped[str | None]
    checkout_url: Mapped[str | None]
    expires_at: Mapped[Moment]
    last_checked_at: Mapped[Moment | None]
    failure_code: Mapped[str | None]
    created_by_membership_id: Mapped[uuid.UUID]


class FeePayment(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "fee_payments"

    student_id: Mapped[uuid.UUID]
    amount_minor: Mapped[Minor]
    currency: Mapped[str]
    method: Mapped[str]
    method_label: Mapped[str]
    source: Mapped[str]
    status: Mapped[str]
    received_on: Mapped[date]
    reference: Mapped[str | None]
    bank_name: Mapped[str | None]
    instrument_date: Mapped[date | None]
    note: Mapped[str | None]
    planned: Mapped[JsonList] = mapped_column(default=list)
    idempotency_key: Mapped[str]
    request_hash: Mapped[str]
    order_id: Mapped[uuid.UUID | None]
    provider: Mapped[str | None]
    provider_payment_id: Mapped[str | None]
    recorded_by: Mapped[uuid.UUID | None]
    recorded_role: Mapped[str | None]
    confirmed_by: Mapped[uuid.UUID | None]
    confirmed_at: Mapped[Moment | None]
    confirmed_on: Mapped[date | None]
    closed_by: Mapped[uuid.UUID | None]
    closed_at: Mapped[Moment | None]
    failure_reason: Mapped[str | None]


class FeeAdjustment(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "fee_adjustments"

    student_id: Mapped[uuid.UUID]
    invoice_id: Mapped[uuid.UUID | None]
    number: Mapped[str | None]
    kind: Mapped[str]
    amount_minor: Mapped[Minor]
    currency: Mapped[str]
    reason: Mapped[str]
    status: Mapped[str] = mapped_column(default="pending")
    requested_by: Mapped[uuid.UUID]
    decided_by: Mapped[uuid.UUID | None]
    decided_at: Mapped[Moment | None]
    decided_on: Mapped[date | None]
    decision_note: Mapped[str | None]


class FeeRefund(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "fee_refunds"

    student_id: Mapped[uuid.UUID]
    payment_id: Mapped[uuid.UUID]
    number: Mapped[str | None]
    kind: Mapped[str]
    method: Mapped[str]
    amount_minor: Mapped[Minor]
    currency: Mapped[str]
    reason: Mapped[str]
    status: Mapped[str] = mapped_column(default="requested")
    reference: Mapped[str | None]
    provider_refund_id: Mapped[str | None]
    failure_code: Mapped[str | None]
    requested_by: Mapped[uuid.UUID]
    decided_by: Mapped[uuid.UUID | None]
    decided_at: Mapped[Moment | None]
    decision_note: Mapped[str | None]
    processed_at: Mapped[Moment | None]
    processed_on: Mapped[date | None]


class FeeAllocation(IdMixin, TenantScopedMixin, Base):
    __tablename__ = "fee_allocations"

    student_id: Mapped[uuid.UUID]
    invoice_id: Mapped[uuid.UUID]
    payment_id: Mapped[uuid.UUID | None]
    adjustment_id: Mapped[uuid.UUID | None]
    amount_minor: Mapped[Minor]
    cause: Mapped[str]
    refund_id: Mapped[uuid.UUID | None]
    created_at: Mapped[Created] = mapped_column(server_default=FetchedValue())


class FeeLedgerEntry(IdMixin, TenantScopedMixin, Base):
    __tablename__ = "fee_ledger_entries"

    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True))
    student_id: Mapped[uuid.UUID]
    academic_year_id: Mapped[uuid.UUID | None]
    entry_type: Mapped[str]
    amount_minor: Mapped[Minor]
    currency: Mapped[str]
    occurred_on: Mapped[date]
    description: Mapped[str]
    invoice_id: Mapped[uuid.UUID | None]
    payment_id: Mapped[uuid.UUID | None]
    adjustment_id: Mapped[uuid.UUID | None]
    refund_id: Mapped[uuid.UUID | None]
    actor_user_id: Mapped[uuid.UUID | None]
    source: Mapped[str]
    created_at: Mapped[Created] = mapped_column(server_default=FetchedValue())


class FeeReceipt(IdMixin, TenantScopedMixin, Base):
    __tablename__ = "fee_receipts"

    student_id: Mapped[uuid.UUID]
    number: Mapped[str]
    kind: Mapped[str]
    payment_id: Mapped[uuid.UUID | None]
    refund_id: Mapped[uuid.UUID | None]
    amount_minor: Mapped[Minor]
    issued_on: Mapped[date]
    document: Mapped[Json]
    created_at: Mapped[Created] = mapped_column(server_default=FetchedValue())


class PaymentEvent(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "payment_events"

    account_id: Mapped[uuid.UUID]
    provider_event_id: Mapped[str]
    event_type: Mapped[str]
    body_sha256: Mapped[str]
    facts: Mapped[Json]
    outcome: Mapped[str] = mapped_column(default="received")
    deliveries: Mapped[int] = mapped_column(default=1)
    processed_at: Mapped[Moment | None]


class FeeReconciliation(IdMixin, TenantScopedMixin, Base):
    __tablename__ = "fee_reconciliations"

    seq: Mapped[int] = mapped_column(BigInteger, Identity(always=True))
    day: Mapped[date]
    method: Mapped[str]
    expected_minor: Mapped[Minor]
    counted_minor: Mapped[Minor]
    difference_minor: Mapped[int] = mapped_column(BigInteger, FetchedValue())
    payment_count: Mapped[int]
    details: Mapped[Json] = mapped_column(default=dict)
    note: Mapped[str | None]
    actor_user_id: Mapped[uuid.UUID | None]
    created_at: Mapped[Created] = mapped_column(server_default=FetchedValue())
