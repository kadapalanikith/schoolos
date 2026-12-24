// GENERATED from apps/api/app/schemas/finance.py by apps/api/scripts/gen_ops_types.py.
// Do not edit by hand: change the Pydantic schema and regenerate.

export type FeeCategory = "tuition" | "admission" | "exam" | "transport" | "lab" | "library" | "activity" | "hostel" | "other";
export type BillingFrequency = "one_time" | "annual" | "half_yearly" | "quarterly" | "monthly" | "custom";
export type PlanStatus = "draft" | "active" | "archived";
export type LateFeeKind = "none" | "fixed" | "percent";
export type ConcessionKind = "sibling" | "scholarship" | "need" | "merit" | "staff" | "custom";
export type ConcessionStatus = "pending" | "approved" | "rejected" | "revoked";
export type InvoiceKind = "plan" | "individual" | "late_fee" | "opening";
export type InvoiceStatus = "draft" | "issued" | "partially_paid" | "paid" | "overdue" | "adjusted" | "cancelled";
export type ManualMethod = "cash" | "upi" | "bank_transfer" | "cheque" | "card" | "other";
export type PaymentMethod = "cash" | "upi" | "bank_transfer" | "cheque" | "card" | "other" | "gateway";
export type PaymentStatus = "pending" | "confirmed" | "failed" | "cancelled";
export type AdjustmentKind = "credit_note" | "waiver" | "opening_credit";
export type AdjustmentStatus = "pending" | "approved" | "rejected";
export type RefundKind = "refund" | "reversal";
export type RefundMethod = "cash" | "upi" | "bank_transfer" | "cheque" | "card" | "other" | "gateway" | "none";
export type RefundStatus = "requested" | "rejected" | "processing" | "processed" | "failed";
export type OrderStatus = "created" | "open" | "paid" | "failed" | "expired" | "review";
export type GatewayProvider = "razorpay" | "simulator";
export type Currency = "INR" | "USD" | "EUR" | "GBP" | "AED" | "SGD" | "NPR" | "LKR" | "BDT" | "ZAR" | "MYR";
export type CloseStatus = "open" | "matched" | "difference" | "changed";

export interface AccountCategories {
  student_category?: string | null;
  admission_category?: string | null;
}

export interface AccountRow {
  student_id: string;
  student_name: string;
  admission_number: string;
  section_label: string | null;
  plans: number;
  balance_minor: number;
  overdue_minor: number;
}

export interface AccountSummary {
  currency: string;
  balance_minor: number;
  outstanding_minor: number;
  overdue_minor: number;
  credit_minor: number;
  next_due_on: string | null;
}

export interface AdjustmentInput {
  kind: AdjustmentKind;
  student_id: string;
  invoice_id?: string | null;
  amount_minor: number;
  reason: string;
}

export interface AdjustmentOut {
  id: string;
  number: string | null;
  kind: AdjustmentKind;
  student_id: string;
  student_name: string;
  invoice_id: string | null;
  invoice_number: string | null;
  amount_minor: number;
  reason: string;
  status: AdjustmentStatus;
  requested_by_name: string | null;
  requested_at: string;
  decided_by_name: string | null;
  decided_at: string | null;
  decision_note: string | null;
}

export interface AllocationInput {
  invoice_id: string;
  amount_minor: number;
}

/** Give the plan to everyone it applies to, or to the named students. */
export interface AssignPlanInput {
  student_ids?: string[] | null;
  starts_on?: string | null;
  reason?: string | null;
}

export interface AssignResult {
  assigned: number;
  already: number;
}

export interface BulkResult {
  done: number;
  skipped: number;
}

/** Start a plan for one student, end one, or both. Issued invoices stay as they are. */
export interface ChangePlanInput {
  plan_id?: string | null;
  ends_assignment_id?: string | null;
  starts_on?: string | null;
  reason: string;
}

export interface CheckoutInput {
  student_id: string;
  allocations: AllocationInput[];
  client?: "web" | "mobile";
  idempotency_key: string;
}

/** Only `status: paid` means that the money arrived, as confirmed by the provider. */
export interface CheckoutOut {
  id: string;
  student_id: string;
  student_name: string;
  amount_minor: number;
  currency: string;
  status: OrderStatus;
  test_mode: boolean;
  checkout_url: string | null;
  expires_at: string;
  created_at: string;
  allocations: PaymentAllocation[];
  receipt_id: string | null;
  receipt_number: string | null;
}

export interface ChildFees {
  student_id: string;
  student_name: string;
  section_label: string | null;
  outstanding_minor: number;
  overdue_minor: number;
  next_due_on: string | null;
  currency: string;
}

export interface ConcessionInput {
  student_id: string;
  kind: ConcessionKind;
  head_id?: string | null;
  percent_bp?: number | null;
  amount_minor?: number | null;
  starts_on?: string | null;
  ends_on?: string | null;
  reason: string;
}

export interface ConcessionOut {
  id: string;
  student_id: string;
  student_name: string;
  admission_number: string;
  kind: ConcessionKind;
  head_name: string | null;
  percent_bp: number | null;
  amount_minor: number | null;
  starts_on: string;
  ends_on: string;
  reason: string;
  status: ConcessionStatus;
  requested_by_name: string | null;
  requested_at: string;
  decided_by_name: string | null;
  decided_at: string | null;
  decision_note: string | null;
  revoke_reason: string | null;
}

export interface CountInput {
  day: string;
  method: PaymentMethod;
  counted_minor: number;
  note?: string | null;
}

export interface DayClose {
  day: string;
  currency: string;
  methods: DayMethod[];
  expected_minor: number;
}

/** `changed`: the records of that day changed after it was counted. */
export interface DayMethod {
  method: PaymentMethod;
  label: string;
  payments: number;
  received_minor: number;
  refunded_minor: number;
  expected_minor: number;
  counted_minor: number | null;
  difference_minor: number | null;
  note: string | null;
  counted_by_name: string | null;
  counted_at: string | null;
  status: CloseStatus;
}

export interface Decision {
  approve: boolean;
  note?: string | null;
}

export interface FamilyAccount {
  student_id: string;
  student_name: string;
  section_label: string | null;
  summary: AccountSummary;
  plans: string[];
  concessions: string[];
  invoices: InvoiceOut[];
  upcoming: UpcomingInstallment[];
  payments: FamilyPayment[];
  refunds: FamilyRefund[];
  open_order: CheckoutOut | null;
  online_payments: boolean;
  test_mode: boolean;
  allow_partial: boolean;
  min_online_minor: number;
}

export interface FamilyPayment {
  id: string;
  amount_minor: number;
  refunded_minor: number;
  method_label: string;
  status: PaymentStatus;
  received_on: string;
  receipt_id: string | null;
  receipt_number: string | null;
}

export interface FamilyRefund {
  id: string;
  amount_minor: number;
  status: RefundStatus;
  requested_at: string;
  processed_on: string | null;
  receipt_id: string | null;
}

export interface FeeAssignmentOut {
  id: string;
  plan_id: string;
  plan_name: string;
  plan_version: number;
  academic_year: string;
  status: "active" | "ended";
  starts_on: string;
  ended_on: string | null;
  reason: string | null;
  end_reason: string | null;
  assigned_by_name: string | null;
}

/** Classes and sections of the active year, for filters and plans. */
export interface FeeClass {
  id: string;
  name: string;
  sections: FeeSection[];
}

export interface FeeHeadInput {
  name: string;
  category: FeeCategory;
  tax_rate_bp?: number;
}

export interface FeeHeadOut {
  id: string;
  name: string;
  category: FeeCategory;
  tax_rate_bp: number;
  status: "active" | "archived";
}

export interface FeeHeadStatus {
  status: "active" | "archived";
}

export interface FeePlanInput {
  name: string;
  academic_year_id?: string | null;
  class_id?: string | null;
  section_id?: string | null;
  student_category?: string | null;
  admission_category?: string | null;
  frequency: BillingFrequency;
  effective_from: string;
  effective_to?: string | null;
  late_fee_kind?: LateFeeKind;
  late_fee_minor?: number;
  late_fee_bp?: number;
  late_fee_grace_days?: number;
  items: PlanItemInput[];
  installments: InstallmentInput[];
}

export interface FeePlanOut {
  id: string;
  name: string;
  version: number;
  academic_year_id: string;
  academic_year: string;
  class_id: string | null;
  section_id: string | null;
  applies_to: string;
  student_category: string | null;
  admission_category: string | null;
  frequency: BillingFrequency;
  effective_from: string;
  effective_to: string | null;
  late_fee_kind: LateFeeKind;
  late_fee_minor: number;
  late_fee_bp: number;
  late_fee_grace_days: number;
  status: PlanStatus;
  assigned_students: number;
  total_minor: number;
  items: PlanItemOut[];
  installments: InstallmentOut[];
}

export interface FeeReason {
  reason: string;
}

export interface FeeSection {
  id: string;
  label: string;
}

export interface FinanceDashboard {
  currency: string;
  billed_minor: number;
  collected_minor: number;
  outstanding_minor: number;
  overdue_minor: number;
  overdue_students: number;
  collected_today_minor: number;
  credits_held_minor: number;
  pending_concessions: number;
  pending_adjustments: number;
  pending_refunds: number;
  pending_payments: number;
  orders_in_review: number;
  drafts: number;
  uncounted_days: number;
  months: MonthPoint[];
}

export interface FinanceSettingsInput {
  currency?: Currency;
  invoice_prefix?: string;
  receipt_prefix?: string;
  credit_prefix?: string;
  refund_prefix?: string;
  number_padding?: number;
  year_start_month?: number;
  tax_label?: string;
  tax_registration?: string | null;
  student_categories?: string[];
  admission_categories?: string[];
  payment_methods?: ManualMethod[];
  other_method_label?: string | null;
  auto_invoice?: boolean;
  second_approver?: boolean;
  allow_partial_online?: boolean;
  min_online_minor?: number;
  students_see_fees?: boolean;
  document_footer?: string | null;
}

export interface FinanceSettingsOut {
  currency: Currency;
  currency_locked: boolean;
  invoice_prefix: string;
  receipt_prefix: string;
  credit_prefix: string;
  refund_prefix: string;
  number_padding: number;
  year_start_month: number;
  tax_label: string;
  tax_registration: string | null;
  student_categories: string[];
  admission_categories: string[];
  payment_methods: ManualMethod[];
  other_method_label: string | null;
  auto_invoice: boolean;
  second_approver: boolean;
  allow_partial_online: boolean;
  min_online_minor: number;
  students_see_fees: boolean;
  document_footer: string | null;
}

export interface GatewayActivity {
  orders: OrderRow[];
  events: PaymentEventOut[];
}

/** Every recent online order compared with the provider's own record. */
export interface GatewayCheck {
  checked: number;
  confirmed_now: number;
  closed_now: number;
  unreachable: number;
  problems: string[];
}

/** Razorpay needs all three; the simulator makes its own. */
export interface GatewayInput {
  provider: GatewayProvider;
  label: string;
  key_id?: string | null;
  key_secret?: string | null;
  webhook_secret?: string | null;
}

export interface GatewayList {
  accounts: GatewayOut[];
  simulator_available: boolean;
  live_allowed: boolean;
}

/** Secrets are never returned. */
export interface GatewayOut {
  id: string;
  provider: GatewayProvider;
  mode: "test" | "live";
  label: string;
  key_hint: string;
  active: boolean;
  webhook_url: string;
  last_webhook_at: string | null;
}

/** New secrets. The old webhook secret keeps working for late retries until the next change. */
export interface GatewayRotate {
  key_id?: string | null;
  key_secret?: string | null;
  webhook_secret?: string | null;
}

export interface GatewayStatusInput {
  active: boolean;
}

/** Invoices for every installment up to a date. Repeating it creates nothing twice. */
export interface GenerateInput {
  up_to?: string | null;
  plan_id?: string | null;
  class_id?: string | null;
  section_id?: string | null;
  student_ids?: string[] | null;
  issue?: boolean;
  rebill_cancelled?: boolean;
  preview?: boolean;
}

/** `remaining`: students left for the next call (each call handles a limited number). */
export interface GenerateResult {
  preview: boolean;
  students: number;
  invoices: number;
  total_minor: number;
  remaining: number;
}

export interface InstallmentInput {
  label: string;
  issue_on: string;
  due_on: string;
}

export interface InstallmentOut {
  position: number;
  label: string;
  issue_on: string;
  due_on: string;
  amount_minor: number;
}

export interface InvoiceDetail {
  invoice: InvoiceOut;
  academic_year: string;
  plan: string | null;
  gross_minor: number;
  concession_minor: number;
  tax_minor: number;
  tax_label: string;
  note: string | null;
  lines: InvoiceLineOut[];
  entries: InvoiceEntry[];
  issued_at: string | null;
  cancelled_at: string | null;
  cancel_reason: string | null;
}

/** A payment or credit applied to the invoice, or released from it. */
export interface InvoiceEntry {
  at: string;
  label: string;
  amount_minor: number;
}

export interface InvoiceIds {
  invoice_ids: string[];
}

/** An invoice for one student that doesn't come from a plan. */
export interface InvoiceInput {
  student_id: string;
  title: string;
  due_on: string;
  lines: InvoiceLineInput[];
  apply_concessions?: boolean;
  note?: string | null;
  issue?: boolean;
}

export interface InvoiceLineInput {
  head_id: string;
  amount_minor: number;
  description?: string | null;
}

export interface InvoiceLineOut {
  position: number;
  description: string;
  category: FeeCategory;
  gross_minor: number;
  concession_minor: number;
  tax_rate_bp: number;
  tax_minor: number;
  total_minor: number;
  concessions: LineConcession[];
}

export interface InvoiceList {
  items: InvoiceOut[];
  total: number;
  page: number;
  page_size: number;
  total_minor: number;
  outstanding_minor: number;
}

export interface InvoiceOut {
  id: string;
  number: string | null;
  kind: InvoiceKind;
  title: string;
  student_id: string;
  student_name: string;
  admission_number: string;
  section_label: string | null;
  issue_on: string;
  due_on: string;
  currency: string;
  total_minor: number;
  paid_minor: number;
  credited_minor: number;
  outstanding_minor: number;
  status: InvoiceStatus;
  adjusted: boolean;
  reminders_paused: boolean;
}

/** `amount_minor` above zero: the family owes more. `balance_minor`: after this entry. */
export interface LedgerLine {
  id: string;
  occurred_on: string;
  recorded_at: string;
  entry_type: "opening_balance" | "invoice" | "cancellation" | "payment" | "credit" | "refund" | "reversal";
  description: string;
  amount_minor: number;
  balance_minor: number;
  source: "staff" | "gateway" | "system";
}

export interface LineConcession {
  concession_id: string;
  kind: ConcessionKind;
  amount_minor: number;
}

export interface MonthPoint {
  month: string;
  billed_minor: number;
  collected_minor: number;
}

/** What a student owed before SchoolOS was used. */
export interface OpeningBalanceInput {
  student_id: string;
  amount_minor: number;
  due_on: string;
  note: string;
}

export interface OrderRow {
  id: string;
  student_id: string;
  student_name: string;
  amount_minor: number;
  status: OrderStatus;
  provider_order_id: string | null;
  failure_code: string | null;
  created_at: string;
}

export interface PauseInput {
  paused: boolean;
}

export interface PaymentAllocation {
  invoice_id: string;
  invoice_number: string | null;
  title: string;
  amount_minor: number;
}

/** The bank cleared (or returned) a cheque or transfer. */
export interface PaymentDecision {
  outcome: "confirmed" | "failed" | "cancelled";
  on?: string | null;
  reason?: string | null;
}

export interface PaymentDetail {
  payment: PaymentOut;
  allocations: PaymentAllocation[];
  credit_minor: number;
  refundable_minor: number;
  note: string | null;
  bank_name: string | null;
  instrument_date: string | null;
  recorded_by_name: string | null;
  recorded_role: string | null;
  recorded_at: string;
  confirmed_by_name: string | null;
  confirmed_at: string | null;
  provider: string | null;
  provider_payment_id: string | null;
  refunds: RefundOut[];
}

export interface PaymentEventOut {
  id: string;
  event_type: string;
  outcome: "received" | "applied" | "already" | "ignored" | "review";
  deliveries: number;
  created_at: string;
}

/** Money the office received. `allocations` empty: the oldest dues are paid first. */
export interface PaymentInput {
  student_id: string;
  amount_minor: number;
  method: ManualMethod;
  received_on?: string | null;
  reference?: string | null;
  bank_name?: string | null;
  instrument_date?: string | null;
  note?: string | null;
  awaiting_confirmation?: boolean;
  allocations?: AllocationInput[];
  idempotency_key: string;
}

export interface PaymentOut {
  id: string;
  student_id: string;
  student_name: string;
  admission_number: string;
  amount_minor: number;
  refunded_minor: number;
  currency: string;
  method: PaymentMethod;
  method_label: string;
  source: "manual" | "gateway";
  status: PaymentStatus;
  received_on: string;
  confirmed_on: string | null;
  reference: string | null;
  receipt_id: string | null;
  receipt_number: string | null;
  failure_reason: string | null;
}

export interface PlanItemInput {
  head_id: string;
  amount_minor: number;
  charged?: "every" | "first";
}

export interface PlanItemOut {
  head_id: string;
  head_name: string;
  category: FeeCategory;
  tax_rate_bp: number;
  amount_minor: number;
  charged: "every" | "first";
}

export interface RefundDecision {
  approve: boolean;
  note?: string | null;
  reference?: string | null;
}

export interface RefundInput {
  kind?: RefundKind;
  amount_minor?: number | null;
  method?: ManualMethod | null;
  reason: string;
}

export interface RefundOut {
  id: string;
  number: string | null;
  kind: RefundKind;
  payment_id: string;
  student_id: string;
  student_name: string;
  amount_minor: number;
  currency: string;
  method: RefundMethod;
  reason: string;
  status: RefundStatus;
  reference: string | null;
  failure_code: string | null;
  requested_by_name: string | null;
  requested_at: string;
  decided_by_name: string | null;
  decided_at: string | null;
  decision_note: string | null;
  processed_on: string | null;
  receipt_id: string | null;
}

/** Reminders for these invoices, or for everything overdue. */
export interface RemindInput {
  invoice_ids?: string[] | null;
}

export interface RemindResult {
  queued: number;
}

export interface StudentAccount {
  student_id: string;
  student_name: string;
  admission_number: string;
  section_label: string | null;
  student_category: string | null;
  admission_category: string | null;
  summary: AccountSummary;
  assignments: FeeAssignmentOut[];
  concessions: ConcessionOut[];
  invoices: InvoiceOut[];
  payments: PaymentOut[];
  ledger: LedgerLine[];
}

export interface StudentFeeItem {
  title: string;
  due_on: string;
  total_minor: number;
  outstanding_minor: number;
  status: InvoiceStatus;
}

/** What a student may see: what is due and when. No payments, concessions or family data. */
export interface StudentFees {
  enabled: boolean;
  currency: string;
  items: StudentFeeItem[];
}

export interface UpcomingInstallment {
  label: string;
  plan_name: string;
  issue_on: string;
  due_on: string;
  amount_minor: number;
}
