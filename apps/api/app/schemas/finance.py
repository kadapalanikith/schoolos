"""M4 finance API contracts. Amounts are integers in minor units (paise), named `*_minor`.
Request bodies are `Strict`. Mirrored in packages/types/src/finance.ts."""

import re
import uuid
from datetime import date, datetime
from typing import Annotated, Literal

from pydantic import AfterValidator, BaseModel, Field, field_validator, model_validator

from app.schemas.common import Strict

FeeCategory = Literal[
    "tuition", "admission", "exam", "transport", "lab", "library", "activity", "hostel", "other"
]
BillingFrequency = Literal["one_time", "annual", "half_yearly", "quarterly", "monthly", "custom"]
PlanStatus = Literal["draft", "active", "archived"]
LateFeeKind = Literal["none", "fixed", "percent"]
ConcessionKind = Literal["sibling", "scholarship", "need", "merit", "staff", "custom"]
ConcessionStatus = Literal["pending", "approved", "rejected", "revoked"]
InvoiceKind = Literal["plan", "individual", "late_fee", "opening"]
InvoiceStatus = Literal[
    "draft", "issued", "partially_paid", "paid", "overdue", "adjusted", "cancelled"
]
ManualMethod = Literal["cash", "upi", "bank_transfer", "cheque", "card", "other"]
PaymentMethod = Literal["cash", "upi", "bank_transfer", "cheque", "card", "other", "gateway"]
PaymentStatus = Literal["pending", "confirmed", "failed", "cancelled"]
AdjustmentKind = Literal["credit_note", "waiver", "opening_credit"]
AdjustmentStatus = Literal["pending", "approved", "rejected"]
RefundKind = Literal["refund", "reversal"]
RefundMethod = Literal["cash", "upi", "bank_transfer", "cheque", "card", "other", "gateway", "none"]
RefundStatus = Literal["requested", "rejected", "processing", "processed", "failed"]
OrderStatus = Literal["created", "open", "paid", "failed", "expired", "review"]
GatewayProvider = Literal["razorpay", "simulator"]
# Every one has two decimals, which the arithmetic relies on.
Currency = Literal["INR", "USD", "EUR", "GBP", "AED", "SGD", "NPR", "LKR", "BDT", "ZAR", "MYR"]


def _real_date(d: date) -> date:
    if not 2000 <= d.year <= 2100:
        raise ValueError("Enter a real date.")
    return d


Day = Annotated[date, AfterValidator(_real_date)]
Amount = Annotated[int, Field(ge=1, le=10_000_000_000)]  # up to 10 crore rupees
BasisPoints = Annotated[int, Field(ge=1, le=10_000)]
Why = Annotated[str, Field(min_length=3, max_length=500)]
Note = Annotated[str, Field(max_length=300)]
Category = Annotated[str, Field(min_length=1, max_length=40)]
IdempotencyKey = Annotated[str, Field(pattern=r"^[A-Za-z0-9_-]{8,64}$")]
Prefix = Annotated[str, Field(min_length=1, max_length=12, pattern=r"^[A-Za-z0-9/_.-]+$")]
Ids = Annotated[list[uuid.UUID], Field(min_length=1, max_length=200)]


# ---- configuration -----------------------------------------------------------------------------


class FinanceSettingsInput(Strict):
    currency: Currency = "INR"
    invoice_prefix: Prefix = "INV-"
    receipt_prefix: Prefix = "RCT-"
    credit_prefix: Prefix = "CRN-"
    refund_prefix: Prefix = "RFD-"
    number_padding: int = Field(5, ge=1, le=10)
    year_start_month: int = Field(4, ge=1, le=12)
    tax_label: str = Field("Tax", min_length=1, max_length=20)
    tax_registration: str | None = Field(None, max_length=40)
    student_categories: list[Category] = Field(default_factory=list, max_length=30)
    admission_categories: list[Category] = Field(default_factory=list, max_length=30)
    payment_methods: list[ManualMethod] = Field(
        default=["cash", "upi", "bank_transfer", "cheque"], min_length=1, max_length=6
    )
    other_method_label: str | None = Field(None, max_length=40)
    auto_invoice: bool = False
    second_approver: bool = False
    allow_partial_online: bool = True
    min_online_minor: int = Field(100, ge=100, le=10_000_000_000)
    students_see_fees: bool = False
    document_footer: str | None = Field(None, max_length=300)

    @model_validator(mode="after")
    def _consistent(self) -> "FinanceSettingsInput":
        prefixes = [self.invoice_prefix, self.receipt_prefix, self.credit_prefix]
        if len({p.lower() for p in [*prefixes, self.refund_prefix]}) < 4:
            raise ValueError("Use a different prefix for each kind of document.")
        if "other" in self.payment_methods and not self.other_method_label:
            raise ValueError("Give the other payment method a name.")
        return self


class FinanceSettingsOut(BaseModel):
    currency: Currency
    currency_locked: bool
    invoice_prefix: str
    receipt_prefix: str
    credit_prefix: str
    refund_prefix: str
    number_padding: int
    year_start_month: int
    tax_label: str
    tax_registration: str | None
    student_categories: list[str]
    admission_categories: list[str]
    payment_methods: list[ManualMethod]
    other_method_label: str | None
    auto_invoice: bool
    second_approver: bool
    allow_partial_online: bool
    min_online_minor: int
    students_see_fees: bool
    document_footer: str | None


class FeeSection(BaseModel):
    id: uuid.UUID
    label: str


class FeeClass(BaseModel):
    """Classes and sections of the active year, for filters and plans."""

    id: uuid.UUID
    name: str
    sections: list[FeeSection]


class FeeHeadInput(Strict):
    name: str = Field(min_length=2, max_length=80)
    category: FeeCategory
    tax_rate_bp: int = Field(0, ge=0, le=10_000)


class FeeHeadOut(BaseModel):
    id: uuid.UUID
    name: str
    category: FeeCategory
    tax_rate_bp: int
    status: Literal["active", "archived"]


class FeeHeadStatus(Strict):
    status: Literal["active", "archived"]


# ---- plans -------------------------------------------------------------------------------------


class PlanItemInput(Strict):
    head_id: uuid.UUID
    amount_minor: Amount
    charged: Literal["every", "first"] = "every"


class InstallmentInput(Strict):
    label: str = Field(min_length=1, max_length=60)
    issue_on: Day
    due_on: Day

    @model_validator(mode="after")
    def _order(self) -> "InstallmentInput":
        if self.due_on < self.issue_on:
            raise ValueError("An installment can't be due before it is issued.")
        return self


class FeePlanInput(Strict):
    name: str = Field(min_length=2, max_length=120)
    academic_year_id: uuid.UUID | None = None
    class_id: uuid.UUID | None = None
    section_id: uuid.UUID | None = None
    student_category: Category | None = None
    admission_category: Category | None = None
    frequency: BillingFrequency
    effective_from: Day
    effective_to: Day | None = None
    late_fee_kind: LateFeeKind = "none"
    late_fee_minor: int = Field(0, ge=0, le=10_000_000_000)
    late_fee_bp: int = Field(0, ge=0, le=10_000)
    late_fee_grace_days: int = Field(0, ge=0, le=180)
    items: list[PlanItemInput] = Field(min_length=1, max_length=40)
    installments: list[InstallmentInput] = Field(min_length=1, max_length=36)

    @model_validator(mode="after")
    def _consistent(self) -> "FeePlanInput":
        if self.section_id and not self.class_id:
            raise ValueError("Choose the class of this section.")
        if self.effective_to and self.effective_to < self.effective_from:
            raise ValueError("The plan can't end before it starts.")
        if len({i.head_id for i in self.items}) < len(self.items):
            raise ValueError("Each fee head can be used once in a plan.")
        dues = [i.due_on for i in self.installments]
        if dues != sorted(dues):
            raise ValueError("List the installments in order of their due date.")
        if (self.late_fee_kind == "fixed") != (self.late_fee_minor > 0) or (
            self.late_fee_kind == "percent"
        ) != (self.late_fee_bp > 0):
            raise ValueError("Enter the late fee for the rule you chose.")
        needed = {"one_time": 1, "annual": 1, "half_yearly": 2, "quarterly": 4}.get(self.frequency)
        if needed and len(self.installments) != needed:
            raise ValueError(f"This billing frequency needs {needed} installment(s).")
        last = self.effective_to
        if any(
            i.issue_on < self.effective_from or (last and i.issue_on > last)
            for i in self.installments
        ):
            raise ValueError("Every installment must be issued while the plan is in effect.")
        return self


class PlanItemOut(BaseModel):
    head_id: uuid.UUID
    head_name: str
    category: FeeCategory
    tax_rate_bp: int
    amount_minor: int
    charged: Literal["every", "first"]


class InstallmentOut(BaseModel):
    position: int
    label: str
    issue_on: date
    due_on: date
    amount_minor: int


class FeePlanOut(BaseModel):
    id: uuid.UUID
    name: str
    version: int
    academic_year_id: uuid.UUID
    academic_year: str
    class_id: uuid.UUID | None
    section_id: uuid.UUID | None
    applies_to: str
    student_category: str | None
    admission_category: str | None
    frequency: BillingFrequency
    effective_from: date
    effective_to: date | None
    late_fee_kind: LateFeeKind
    late_fee_minor: int
    late_fee_bp: int
    late_fee_grace_days: int
    status: PlanStatus
    assigned_students: int
    total_minor: int  # for a full year, before tax and concessions
    items: list[PlanItemOut]
    installments: list[InstallmentOut]


class AssignPlanInput(Strict):
    """Give the plan to everyone it applies to, or to the named students."""

    student_ids: Ids | None = None
    starts_on: Day | None = None
    reason: Note | None = None


class AssignResult(BaseModel):
    assigned: int
    already: int


class ChangePlanInput(Strict):
    """Start a plan for one student, end one, or both. Issued invoices stay as they are."""

    plan_id: uuid.UUID | None = None
    ends_assignment_id: uuid.UUID | None = None
    starts_on: Day | None = None
    reason: Annotated[str, Field(min_length=3, max_length=300)]

    @model_validator(mode="after")
    def _something(self) -> "ChangePlanInput":
        if not self.plan_id and not self.ends_assignment_id:
            raise ValueError("Choose a plan to start or to end.")
        return self


class AccountCategories(Strict):
    student_category: Category | None = None
    admission_category: Category | None = None


class FeeAssignmentOut(BaseModel):
    id: uuid.UUID
    plan_id: uuid.UUID
    plan_name: str
    plan_version: int
    academic_year: str
    status: Literal["active", "ended"]
    starts_on: date
    ended_on: date | None
    reason: str | None
    end_reason: str | None
    assigned_by_name: str | None


# ---- concessions and adjustments ---------------------------------------------------------------


class ConcessionInput(Strict):
    student_id: uuid.UUID
    kind: ConcessionKind
    head_id: uuid.UUID | None = None
    percent_bp: BasisPoints | None = None
    amount_minor: Amount | None = None
    starts_on: Day | None = None
    ends_on: Day | None = None
    reason: Why

    @model_validator(mode="after")
    def _one_value(self) -> "ConcessionInput":
        if (self.percent_bp is None) == (self.amount_minor is None):
            raise ValueError("Enter a percentage or an amount, not both.")
        return self


class Decision(Strict):
    approve: bool
    note: str | None = Field(None, max_length=500)

    @model_validator(mode="after")
    def _why(self) -> "Decision":
        if not self.approve and len(self.note or "") < 3:
            raise ValueError("Say why it is rejected.")
        return self


class FeeReason(Strict):
    reason: Why


class ConcessionOut(BaseModel):
    id: uuid.UUID
    student_id: uuid.UUID
    student_name: str
    admission_number: str
    kind: ConcessionKind
    head_name: str | None
    percent_bp: int | None
    amount_minor: int | None
    starts_on: date
    ends_on: date
    reason: str
    status: ConcessionStatus
    requested_by_name: str | None
    requested_at: datetime
    decided_by_name: str | None
    decided_at: datetime | None
    decision_note: str | None
    revoke_reason: str | None


class AdjustmentInput(Strict):
    kind: AdjustmentKind
    student_id: uuid.UUID
    invoice_id: uuid.UUID | None = None
    amount_minor: Amount
    reason: Why

    @model_validator(mode="after")
    def _target(self) -> "AdjustmentInput":
        if (self.kind == "opening_credit") != (self.invoice_id is None):
            raise ValueError("Credit notes and waivers belong to an invoice.")
        return self


class AdjustmentOut(BaseModel):
    id: uuid.UUID
    number: str | None
    kind: AdjustmentKind
    student_id: uuid.UUID
    student_name: str
    invoice_id: uuid.UUID | None
    invoice_number: str | None
    amount_minor: int
    reason: str
    status: AdjustmentStatus
    requested_by_name: str | None
    requested_at: datetime
    decided_by_name: str | None
    decided_at: datetime | None
    decision_note: str | None


# ---- invoices ----------------------------------------------------------------------------------


class InvoiceLineInput(Strict):
    head_id: uuid.UUID
    amount_minor: Amount
    description: str | None = Field(None, max_length=160)


class InvoiceInput(Strict):
    """An invoice for one student that doesn't come from a plan."""

    student_id: uuid.UUID
    title: str = Field(min_length=2, max_length=160)
    due_on: Day
    lines: list[InvoiceLineInput] = Field(min_length=1, max_length=30)
    apply_concessions: bool = True
    note: str | None = Field(None, max_length=500)
    issue: bool = False


class OpeningBalanceInput(Strict):
    """What a student owed before SchoolOS was used."""

    student_id: uuid.UUID
    amount_minor: Amount
    due_on: Day
    note: Why


class GenerateInput(Strict):
    """Invoices for every installment up to a date. Repeating it creates nothing twice."""

    up_to: Day | None = None
    plan_id: uuid.UUID | None = None
    class_id: uuid.UUID | None = None
    section_id: uuid.UUID | None = None
    student_ids: Ids | None = None
    issue: bool = False
    rebill_cancelled: bool = False
    preview: bool = False


class GenerateResult(BaseModel):
    """`remaining`: students left for the next call (each call handles a limited number)."""

    preview: bool
    students: int
    invoices: int
    total_minor: int
    remaining: int


class InvoiceIds(Strict):
    invoice_ids: Ids


class BulkResult(BaseModel):
    done: int
    skipped: int


class InvoiceOut(BaseModel):
    id: uuid.UUID
    number: str | None
    kind: InvoiceKind
    title: str
    student_id: uuid.UUID
    student_name: str
    admission_number: str
    section_label: str | None
    issue_on: date
    due_on: date
    currency: str
    total_minor: int
    paid_minor: int
    credited_minor: int
    outstanding_minor: int
    status: InvoiceStatus
    adjusted: bool
    reminders_paused: bool


class LineConcession(BaseModel):
    concession_id: uuid.UUID
    kind: ConcessionKind
    amount_minor: int


class InvoiceLineOut(BaseModel):
    position: int
    description: str
    category: FeeCategory
    gross_minor: int
    concession_minor: int
    tax_rate_bp: int
    tax_minor: int
    total_minor: int
    concessions: list[LineConcession]


class InvoiceEntry(BaseModel):
    """A payment or credit applied to the invoice, or released from it."""

    at: datetime
    label: str
    amount_minor: int


class InvoiceDetail(BaseModel):
    invoice: InvoiceOut
    academic_year: str
    plan: str | None
    gross_minor: int
    concession_minor: int
    tax_minor: int
    tax_label: str
    note: str | None
    lines: list[InvoiceLineOut]
    entries: list[InvoiceEntry]
    issued_at: datetime | None
    cancelled_at: datetime | None
    cancel_reason: str | None


class InvoiceList(BaseModel):
    items: list[InvoiceOut]
    total: int
    page: int
    page_size: int
    total_minor: int
    outstanding_minor: int


class PauseInput(Strict):
    paused: bool


# ---- payments ----------------------------------------------------------------------------------


class AllocationInput(Strict):
    invoice_id: uuid.UUID
    amount_minor: Amount


def _distinct(v: list[AllocationInput]) -> list[AllocationInput]:
    if len({a.invoice_id for a in v}) < len(v):
        raise ValueError("Each invoice can be listed once.")
    return v


def _looks_like_card(text: str) -> bool:
    for run in re.findall(r"(?<!\d)(?:\d[ -]?){14,18}\d(?!\d)", text):
        digits = [int(c) for c in run if c.isdigit()]
        if digits[0] in (3, 4, 5, 6) and 15 <= len(digits) <= 19:
            doubled = [d * 2 - 9 if d > 4 else d * 2 for d in digits[-2::-2]]
            if (sum(digits[-1::-2]) + sum(doubled)) % 10 == 0:
                return True
    return False


class PaymentInput(Strict):
    """Money the office received. `allocations` empty: the oldest dues are paid first."""

    student_id: uuid.UUID
    amount_minor: Amount
    method: ManualMethod
    received_on: Day | None = None
    reference: str | None = Field(None, max_length=80)
    bank_name: str | None = Field(None, max_length=80)
    instrument_date: Day | None = None
    note: Note | None = None
    # A cheque always waits for clearing. Use this for a transfer that isn't visible yet.
    awaiting_confirmation: bool = False
    allocations: list[AllocationInput] = Field(default_factory=list, max_length=30)
    idempotency_key: IdempotencyKey

    _once = field_validator("allocations")(_distinct)

    @model_validator(mode="after")
    def _sane(self) -> "PaymentInput":
        if sum(a.amount_minor for a in self.allocations) > self.amount_minor:
            raise ValueError("More is allocated than was received.")
        if self.method in ("upi", "bank_transfer", "cheque", "card") and not self.reference:
            raise ValueError("Enter the transaction or cheque number.")
        # A card number must never be stored, even by mistake.
        if any(t and _looks_like_card(t) for t in (self.reference, self.note, self.bank_name)):
            raise ValueError("This looks like a card number. Never enter card numbers here.")
        return self


class PaymentDecision(Strict):
    """The bank cleared (or returned) a cheque or transfer."""

    outcome: Literal["confirmed", "failed", "cancelled"]
    on: Day | None = None
    reason: str | None = Field(None, max_length=300)

    @model_validator(mode="after")
    def _why(self) -> "PaymentDecision":
        if self.outcome != "confirmed" and len(self.reason or "") < 3:
            raise ValueError("Say what happened.")
        return self


class PaymentAllocation(BaseModel):
    invoice_id: uuid.UUID
    invoice_number: str | None
    title: str
    amount_minor: int


class PaymentOut(BaseModel):
    id: uuid.UUID
    student_id: uuid.UUID
    student_name: str
    admission_number: str
    amount_minor: int
    refunded_minor: int
    currency: str
    method: PaymentMethod
    method_label: str
    source: Literal["manual", "gateway"]
    status: PaymentStatus
    received_on: date
    confirmed_on: date | None
    reference: str | None
    receipt_id: uuid.UUID | None
    receipt_number: str | None
    failure_reason: str | None


class RefundInput(Strict):
    kind: RefundKind = "refund"
    amount_minor: Amount | None = None  # None: everything that is left
    method: ManualMethod | None = None  # None for an online payment or a reversal
    reason: Why


class RefundDecision(Decision):
    reference: str | None = Field(None, max_length=80)


class RefundOut(BaseModel):
    id: uuid.UUID
    number: str | None
    kind: RefundKind
    payment_id: uuid.UUID
    student_id: uuid.UUID
    student_name: str
    amount_minor: int
    currency: str
    method: RefundMethod
    reason: str
    status: RefundStatus
    reference: str | None
    failure_code: str | None
    requested_by_name: str | None
    requested_at: datetime
    decided_by_name: str | None
    decided_at: datetime | None
    decision_note: str | None
    processed_on: date | None
    receipt_id: uuid.UUID | None


class PaymentDetail(BaseModel):
    payment: PaymentOut
    allocations: list[PaymentAllocation]
    credit_minor: int  # not applied to an invoice
    refundable_minor: int
    note: str | None
    bank_name: str | None
    instrument_date: date | None
    recorded_by_name: str | None
    recorded_role: str | None
    recorded_at: datetime
    confirmed_by_name: str | None
    confirmed_at: datetime | None
    provider: str | None
    provider_payment_id: str | None
    refunds: list[RefundOut]


# ---- ledger and student account ----------------------------------------------------------------


class LedgerLine(BaseModel):
    """`amount_minor` above zero: the family owes more. `balance_minor`: after this entry."""

    id: uuid.UUID
    occurred_on: date
    recorded_at: datetime
    entry_type: Literal[
        "opening_balance", "invoice", "cancellation", "payment", "credit", "refund", "reversal"
    ]
    description: str
    amount_minor: int
    balance_minor: int
    source: Literal["staff", "gateway", "system"]


class AccountSummary(BaseModel):
    currency: str
    balance_minor: int  # sum of the ledger: below zero is money held for the family
    outstanding_minor: int  # of open invoices
    overdue_minor: int
    credit_minor: int  # received but not yet applied
    next_due_on: date | None


class UpcomingInstallment(BaseModel):
    label: str
    plan_name: str
    issue_on: date
    due_on: date
    amount_minor: int  # with the concessions approved today; the invoice decides


class StudentAccount(BaseModel):
    student_id: uuid.UUID
    student_name: str
    admission_number: str
    section_label: str | None
    student_category: str | None
    admission_category: str | None
    summary: AccountSummary
    assignments: list[FeeAssignmentOut]
    concessions: list[ConcessionOut]
    invoices: list[InvoiceOut]
    payments: list[PaymentOut]
    ledger: list[LedgerLine]


class AccountRow(BaseModel):
    student_id: uuid.UUID
    student_name: str
    admission_number: str
    section_label: str | None
    plans: int
    balance_minor: int
    overdue_minor: int


# ---- online payments ---------------------------------------------------------------------------

KeyId = Annotated[str, Field(max_length=80, pattern=r"^[A-Za-z0-9_]+$")]
Secret = Annotated[str, Field(min_length=8, max_length=200)]


class GatewayInput(Strict):
    """Razorpay needs all three; the simulator makes its own."""

    provider: GatewayProvider
    label: str = Field(min_length=2, max_length=80)
    key_id: KeyId | None = None
    key_secret: Secret | None = Field(None, repr=False)
    webhook_secret: Secret | None = Field(None, repr=False)


class GatewayRotate(Strict):
    """New secrets. The old webhook secret keeps working for late retries until the next change."""

    key_id: KeyId | None = None
    key_secret: Secret | None = Field(None, repr=False)
    webhook_secret: Secret | None = Field(None, repr=False)


class GatewayStatusInput(Strict):
    active: bool


class GatewayOut(BaseModel):
    """Secrets are never returned."""

    id: uuid.UUID
    provider: GatewayProvider
    mode: Literal["test", "live"]
    label: str
    key_hint: str
    active: bool
    webhook_url: str
    last_webhook_at: datetime | None


class GatewayList(BaseModel):
    accounts: list[GatewayOut]
    simulator_available: bool
    live_allowed: bool


class CheckoutInput(Strict):
    student_id: uuid.UUID
    allocations: list[AllocationInput] = Field(min_length=1, max_length=20)
    client: Literal["web", "mobile"] = "web"
    idempotency_key: IdempotencyKey

    _once = field_validator("allocations")(_distinct)


class CheckoutOut(BaseModel):
    """Only `status: paid` means that the money arrived, as confirmed by the provider."""

    id: uuid.UUID
    student_id: uuid.UUID
    student_name: str
    amount_minor: int
    currency: str
    status: OrderStatus
    test_mode: bool
    checkout_url: str | None
    expires_at: datetime
    created_at: datetime
    allocations: list[PaymentAllocation]
    receipt_id: uuid.UUID | None
    receipt_number: str | None


class OrderRow(BaseModel):
    id: uuid.UUID
    student_id: uuid.UUID
    student_name: str
    amount_minor: int
    status: OrderStatus
    provider_order_id: str | None
    failure_code: str | None
    created_at: datetime


class PaymentEventOut(BaseModel):
    id: uuid.UUID
    event_type: str
    outcome: Literal["received", "applied", "already", "ignored", "review"]
    deliveries: int
    created_at: datetime


class GatewayActivity(BaseModel):
    orders: list[OrderRow]
    events: list[PaymentEventOut]


# ---- family view -------------------------------------------------------------------------------


class FamilyPayment(BaseModel):
    id: uuid.UUID
    amount_minor: int
    refunded_minor: int
    method_label: str
    status: PaymentStatus
    received_on: date
    receipt_id: uuid.UUID | None
    receipt_number: str | None


class FamilyRefund(BaseModel):
    id: uuid.UUID
    amount_minor: int
    status: RefundStatus
    requested_at: datetime
    processed_on: date | None
    receipt_id: uuid.UUID | None


class FamilyAccount(BaseModel):
    student_id: uuid.UUID
    student_name: str
    section_label: str | None
    summary: AccountSummary
    plans: list[str]
    concessions: list[str]
    invoices: list[InvoiceOut]
    upcoming: list[UpcomingInstallment]
    payments: list[FamilyPayment]
    refunds: list[FamilyRefund]
    open_order: CheckoutOut | None
    online_payments: bool
    test_mode: bool
    allow_partial: bool
    min_online_minor: int


class ChildFees(BaseModel):
    student_id: uuid.UUID
    student_name: str
    section_label: str | None
    outstanding_minor: int
    overdue_minor: int
    next_due_on: date | None
    currency: str


class StudentFeeItem(BaseModel):
    title: str
    due_on: date
    total_minor: int
    outstanding_minor: int
    status: InvoiceStatus


class StudentFees(BaseModel):
    """What a student may see: what is due and when. No payments, concessions or family data."""

    enabled: bool
    currency: str
    items: list[StudentFeeItem]


# ---- desk, reports, reconciliation -------------------------------------------------------------


class MonthPoint(BaseModel):
    month: str
    billed_minor: int
    collected_minor: int


class FinanceDashboard(BaseModel):
    currency: str
    billed_minor: int
    collected_minor: int
    outstanding_minor: int
    overdue_minor: int
    overdue_students: int
    collected_today_minor: int
    credits_held_minor: int
    pending_concessions: int
    pending_adjustments: int
    pending_refunds: int
    pending_payments: int
    orders_in_review: int
    drafts: int
    uncounted_days: int
    months: list[MonthPoint]


CloseStatus = Literal["open", "matched", "difference", "changed"]


class DayMethod(BaseModel):
    """`changed`: the records of that day changed after it was counted."""

    method: PaymentMethod
    label: str
    payments: int
    received_minor: int
    refunded_minor: int
    expected_minor: int
    counted_minor: int | None
    difference_minor: int | None
    note: str | None
    counted_by_name: str | None
    counted_at: datetime | None
    status: CloseStatus


class DayClose(BaseModel):
    day: date
    currency: str
    methods: list[DayMethod]
    expected_minor: int


class CountInput(Strict):
    day: Day
    method: PaymentMethod
    counted_minor: int = Field(ge=-10_000_000_000, le=100_000_000_000)
    note: str | None = Field(None, max_length=500)


class GatewayCheck(BaseModel):
    """Every recent online order compared with the provider's own record."""

    checked: int
    confirmed_now: int
    closed_now: int
    unreachable: int
    problems: list[str]


class RemindInput(Strict):
    """Reminders for these invoices, or for everything overdue."""

    invoice_ids: Ids | None = None


class RemindResult(BaseModel):
    queued: int
