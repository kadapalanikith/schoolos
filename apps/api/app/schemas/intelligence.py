"""Pydantic schemas for M5 Institutional Intelligence & Analytics."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any, Literal

from pydantic import BaseModel, Field


class PeriodComparison(BaseModel):
    current_label: str
    previous_label: str
    current_value: Decimal | None = None
    previous_value: Decimal | None = None
    delta: Decimal | None = None


class ClassDistributionItem(BaseModel):
    class_id: uuid.UUID
    class_name: str
    section_count: int
    student_count: int


class MethodCollectionItem(BaseModel):
    method: str
    label: str
    payment_count: int
    received_minor: int
    refunded_minor: int
    net_minor: int


class AdminTaskSummary(BaseModel):
    pending_student_leave: int
    pending_staff_leave: int
    pending_guardian_links: int
    pending_concessions: int
    pending_adjustments: int
    pending_refunds: int
    unmarked_registers_today: int
    open_reconciliation_days: int
    failed_background_jobs: int


class AdminIntelligence(BaseModel):
    as_of: date
    date_from: date
    date_to: date
    period: Literal["daily", "weekly", "monthly"]
    academic_year_id: uuid.UUID | None
    academic_year_name: str | None
    total_students: int
    active_enrollments: int
    new_admissions: int
    withdrawals: int
    class_distribution: list[ClassDistributionItem]
    attendance_rate: Decimal | None
    attendance_comparison: PeriodComparison
    staff_active: int
    staff_on_leave_today: int
    staff_leave_requests_in_period: int
    currency: str
    invoiced_minor: int
    collected_minor: int
    outstanding_minor: int
    overdue_minor: int
    collection_by_method: list[MethodCollectionItem]
    pending_fee_approvals: int
    upcoming_exams: int
    active_assignments: int
    published_exam_pass_rate: Decimal | None
    published_exam_average: Decimal | None
    announcements_published: int
    announcement_ack_rate: Decimal | None
    outstanding_tasks: AdminTaskSummary


class SubjectPerformanceItem(BaseModel):
    subject_id: uuid.UUID
    subject_name: str
    students_scored: int
    average_percent: Decimal | None
    pass_rate: Decimal | None
    previous_average_percent: Decimal | None = None
    delta_percent: Decimal | None = None


class ClassTrendItem(BaseModel):
    section_id: uuid.UUID
    section_label: str
    exam_id: uuid.UUID
    exam_name: str
    starts_on: date
    students: int
    average_percent: Decimal | None
    pass_rate: Decimal | None


class ExamComparisonItem(BaseModel):
    exam_id: uuid.UUID
    exam_name: str
    starts_on: date
    students: int
    average_percent: Decimal | None
    pass_rate: Decimal | None
    delta_average: Decimal | None = None


class AttendanceAcademicBand(BaseModel):
    band: str
    student_count: int
    average_percent: Decimal | None
    pass_rate: Decimal | None


class GradeDistributionItem(BaseModel):
    grade: str
    count: int
    share_percent: Decimal


class AcademicIntelligence(BaseModel):
    academic_year_id: uuid.UUID | None
    academic_year_name: str | None
    ranking_enabled: bool
    published_exams_count: int
    assessment_completion_rate: Decimal | None
    assignments_total: int
    assignment_submission_rate: Decimal | None
    subjects: list[SubjectPerformanceItem]
    class_trends: list[ClassTrendItem]
    exam_comparisons: list[ExamComparisonItem]
    attendance_vs_academics: list[AttendanceAcademicBand]
    grade_distribution: list[GradeDistributionItem]


class ClassBalanceItem(BaseModel):
    section_id: uuid.UUID | None
    section_label: str
    students: int
    invoiced_minor: int
    collected_minor: int
    outstanding_minor: int
    overdue_minor: int


class CategoryBilledItem(BaseModel):
    category: str
    gross_minor: int
    concession_minor: int
    tax_minor: int
    total_minor: int


class MonthlyFinanceTrend(BaseModel):
    month: str
    invoiced_minor: int
    collected_minor: int
    refunded_minor: int


class ReconciliationSummary(BaseModel):
    matched_days: int
    open_days: int
    difference_days: int
    changed_days: int


class FinanceIntelligence(BaseModel):
    date_from: date
    date_to: date
    currency: str
    total_invoiced_minor: int
    total_collected_minor: int
    outstanding_receivables_minor: int
    overdue_installments_count: int
    overdue_amount_minor: int
    collection_rate_percent: Decimal | None
    concessions_total_minor: int
    refunds_total_minor: int
    upcoming_7d_minor: int
    upcoming_30d_minor: int
    monthly_trends: list[MonthlyFinanceTrend]
    payment_methods: list[MethodCollectionItem]
    by_class: list[ClassBalanceItem]
    by_category: list[CategoryBilledItem]
    reconciliation: ReconciliationSummary


class OperationalInsight(BaseModel):
    id: str
    category: Literal["attendance", "finance", "academics", "communication", "operations"]
    severity: Literal["info", "warning", "attention"]
    title: str
    metric_name: str
    current_value: str
    comparison_value: str | None = None
    comparison_period: str
    reason: str
    supporting_data: dict[str, Any] = Field(default_factory=dict)
    recommended_action: str
    action_href: str


class InsightsResponse(BaseModel):
    generated_at: datetime
    as_of: date
    insights: list[OperationalInsight]
