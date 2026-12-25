export interface PeriodComparison {
  current_label: string;
  previous_label: string;
  current_value: string | null;
  previous_value: string | null;
  delta: string | null;
}

export interface ClassDistributionItem {
  class_id: string;
  class_name: string;
  section_count: number;
  student_count: number;
}

export interface MethodCollectionItem {
  method: string;
  label: string;
  payment_count: number;
  received_minor: number;
  refunded_minor: number;
  net_minor: number;
}

export interface AdminTaskSummary {
  pending_student_leave: number;
  pending_staff_leave: number;
  pending_guardian_links: number;
  pending_concessions: number;
  pending_adjustments: number;
  pending_refunds: number;
  unmarked_registers_today: number;
  open_reconciliation_days: number;
  failed_background_jobs: number;
}

export interface AdminIntelligence {
  as_of: string;
  date_from: string;
  date_to: string;
  period: "daily" | "weekly" | "monthly";
  academic_year_id: string | null;
  academic_year_name: string | null;
  total_students: number;
  active_enrollments: number;
  new_admissions: number;
  withdrawals: number;
  class_distribution: ClassDistributionItem[];
  attendance_rate: string | null;
  attendance_comparison: PeriodComparison;
  staff_active: number;
  staff_on_leave_today: number;
  staff_leave_requests_in_period: number;
  currency: string;
  invoiced_minor: number;
  collected_minor: number;
  outstanding_minor: number;
  overdue_minor: number;
  collection_by_method: MethodCollectionItem[];
  pending_fee_approvals: number;
  upcoming_exams: number;
  active_assignments: number;
  published_exam_pass_rate: string | null;
  published_exam_average: string | null;
  announcements_published: number;
  announcement_ack_rate: string | null;
  outstanding_tasks: AdminTaskSummary;
}

export interface AcademicIntelligence {
  academic_year_id: string | null;
  academic_year_name: string | null;
  ranking_enabled: boolean;
  published_exams_count: number;
  assessment_completion_rate: string | null;
  assignments_total: number;
  assignment_submission_rate: string | null;
  subjects: {
    subject_id: string;
    subject_name: string;
    students_scored: number;
    average_percent: string | null;
    pass_rate: string | null;
    previous_average_percent: string | null;
    delta_percent: string | null;
  }[];
  class_trends: {
    section_id: string;
    section_label: string;
    exam_id: string;
    exam_name: string;
    starts_on: string;
    students: number;
    average_percent: string | null;
    pass_rate: string | null;
  }[];
  exam_comparisons: {
    exam_id: string;
    exam_name: string;
    starts_on: string;
    students: number;
    average_percent: string | null;
    pass_rate: string | null;
    delta_average: string | null;
  }[];
  attendance_vs_academics: {
    band: string;
    student_count: number;
    average_percent: string | null;
    pass_rate: string | null;
  }[];
  grade_distribution: {
    grade: string;
    count: number;
    share_percent: string;
  }[];
}

export interface FinanceIntelligence {
  date_from: string;
  date_to: string;
  currency: string;
  total_invoiced_minor: number;
  total_collected_minor: number;
  outstanding_receivables_minor: number;
  overdue_installments_count: number;
  overdue_amount_minor: number;
  collection_rate_percent: string | null;
  concessions_total_minor: number;
  refunds_total_minor: number;
  upcoming_7d_minor: number;
  upcoming_30d_minor: number;
  monthly_trends: {
    month: string;
    invoiced_minor: number;
    collected_minor: number;
    refunded_minor: number;
  }[];
  payment_methods: MethodCollectionItem[];
  by_class: {
    section_id: string | null;
    section_label: string;
    students: number;
    invoiced_minor: number;
    collected_minor: number;
    outstanding_minor: number;
    overdue_minor: number;
  }[];
  by_category: {
    category: string;
    gross_minor: number;
    concession_minor: number;
    tax_minor: number;
    total_minor: number;
  }[];
  reconciliation: {
    matched_days: number;
    open_days: number;
    difference_days: number;
    changed_days: number;
  };
}

export interface OperationalInsight {
  id: string;
  category: "attendance" | "finance" | "academics" | "communication" | "operations";
  severity: "info" | "warning" | "attention";
  title: string;
  metric_name: string;
  current_value: string;
  comparison_value: string | null;
  comparison_period: string;
  reason: string;
  supporting_data: Record<string, unknown>;
  recommended_action: string;
  action_href: string;
}

export interface InsightsResponse {
  generated_at: string;
  as_of: string;
  insights: OperationalInsight[];
}

export interface GuardianConsentOut {
  id: string;
  student_id: string;
  purpose: string;
  policy_version: string;
  status: "granted" | "withdrawn";
  verification_method: string;
  granted_at: string;
  withdrawn_at: string | null;
}

export interface PrivacyRequestOut {
  id: string;
  requester_user_id: string;
  student_id: string | null;
  request_type: "access_export" | "correction" | "erasure" | "grievance";
  status: "submitted" | "in_review" | "completed" | "rejected";
  description: string;
  resolution_note: string | null;
  due_on: string | null;
  resolved_at: string | null;
  created_at: string;
}
