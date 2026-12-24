// GENERATED from apps/api/app/schemas/academics.py by apps/api/scripts/gen_ops_types.py.
// Do not edit by hand: change the Pydantic schema and regenerate.

export type ResultRule = "all_subjects" | "overall" | "none";
export type FileGroup = "pdf" | "image" | "document" | "text";
export type AssignmentStatus = "draft" | "published" | "closed";
export type ReleaseMode = "on_review" | "together";
export type WorkStatus = "not_started" | "draft" | "submitted" | "returned" | "reviewed";
export type ExamStatus = "draft" | "published" | "cancelled";
export type SittingStatus = "active" | "cancelled";
export type MarksStatus = "draft" | "submitted" | "under_review" | "approved" | "published" | "reopened";
export type MarkStatus = "scored" | "absent" | "exempt";
export type ResultMarkStatus = "scored" | "absent" | "exempt" | "missing";
export type PassResult = "pass" | "fail";
export type RunStatus = "draft" | "in_review" | "published" | "superseded" | "discarded";
export type AgendaKind = "assignment" | "exam" | "invigilation" | "holiday" | "vacation" | "event";
export type JobStatus = "queued" | "running" | "done" | "failed";

export interface AcademicSettingsOut {
  approval_required: boolean;
  result_rule: ResultRule;
  overall_pass_percent: number | null;
  absent_counts_as_zero: boolean;
  show_rank: boolean;
  show_attendance: boolean;
  show_remarks: boolean;
  parents_see_feedback: boolean;
  max_file_mb: number;
  allowed_file_types: FileGroup[];
  support_below_percent: number | null;
  signatory_name: string | null;
  signatory_title: string | null;
  report_footer: string | null;
  accent_color: string;
  has_logo: boolean;
  updated_at: string;
}

export interface AcademicSettingsUpdate {
  approval_required?: boolean | null;
  result_rule?: ResultRule | null;
  overall_pass_percent?: number | null;
  absent_counts_as_zero?: boolean | null;
  show_rank?: boolean | null;
  show_attendance?: boolean | null;
  show_remarks?: boolean | null;
  parents_see_feedback?: boolean | null;
  max_file_mb?: number | null;
  allowed_file_types?: FileGroup[] | null;
  support_below_percent?: number | null;
  signatory_name?: string | null;
  signatory_title?: string | null;
  report_footer?: string | null;
  accent_color?: string | null;
}

/** The school calendar together with the viewer's own academic dates. */
export interface AgendaItem {
  kind: AgendaKind;
  title: string;
  detail: string | null;
  starts_on: string;
  ends_on: string;
  starts_at: string | null;
  ends_at: string | null;
  link: string | null;
}

export interface AssignmentCompletion {
  assignment_id: string;
  title: string;
  section_label: string;
  subject_name: string;
  due_at: string;
  students: number;
  submitted: number;
  reviewed: number;
}

export interface CardAttendance {
  from_date: string;
  to_date: string;
  present: number;
  absent: number;
  late: number;
  excused: number;
  percent: number | null;
}

export interface CardBand {
  label: string;
  min_percent: number;
  description: string | null;
}

/** The figures on a card, fixed when it is generated. */
export interface CardData {
  student_name: string;
  admission_number: string;
  roll_number: number | null;
  date_of_birth: string | null;
  exams: CardExam[];
  subjects: CardSubject[];
  obtained: number;
  maximum: number;
  percent: number | null;
  grade: string | null;
  result: PassResult | null;
  rank: number | null;
  attendance: CardAttendance | null;
}

export interface CardExam {
  name: string;
  weight: number;
  obtained: number;
  maximum: number;
  percent: number | null;
}

/** School identity and options, fixed when the cards are generated. */
export interface CardLayout {
  school_name: string;
  address: string | null;
  contact: string | null;
  board: string | null;
  affiliation_number: string | null;
  academic_year: string;
  term: string | null;
  section_label: string;
  class_teacher: string | null;
  signatory_name: string | null;
  signatory_title: string | null;
  footer: string | null;
  accent_color: string;
  logo: string | null;
  show_remarks: boolean;
  show_rank: boolean;
  bands: CardBand[];
}

/** A subject's marks in one of the exams on the card. */
export interface CardMark {
  status: ResultMarkStatus;
  marks: number | null;
  max_marks: number;
  grade: string | null;
}

export interface CardSubject {
  subject_id: string;
  subject_name: string;
  exams: CardMark[];
  percent: number | null;
  grade: string | null;
  grade_description: string | null;
  passed: boolean | null;
}

/** Calculated from published results only. */
export interface ExamAnalytics {
  exam_id: string;
  exam_name: string;
  sections: SectionStats[];
  subjects: SubjectStats[];
  support: SupportRow[];
  support_below_percent: number | null;
  publication: SectionResultStatus[];
}

export interface ExamCreate {
  name: string;
  exam_type_id: string;
  academic_year_id?: string | null;
  term_id?: string | null;
  starts_on: string;
  ends_on: string;
  instructions?: string | null;
}

export interface ExamDetail {
  exam: ExamOut;
  papers: PaperOut[];
  changes: ScheduleChangeOut[];
  results: SectionResultStatus[];
}

export interface ExamHistoryItem {
  exam_id: string;
  exam_name: string;
  term_name: string | null;
  academic_year_name: string;
  starts_on: string;
  percent: number | null;
  grade: string | null;
  result: PassResult | null;
}

export interface ExamOut {
  id: string;
  academic_year_id: string;
  term_id: string | null;
  term_name: string | null;
  exam_type_id: string;
  exam_type_name: string;
  name: string;
  starts_on: string;
  ends_on: string;
  instructions: string | null;
  status: ExamStatus;
  schedule_version: number;
  published_at: string | null;
  cancelled_reason: string | null;
  papers: number;
  sittings: number;
  marks_progress: Record<string, number>;
  published_sections: number;
}

/** One line of an exam timetable as students, guardians and teachers see it. */
export interface ExamSlot {
  sitting_id: string;
  exam_id: string;
  exam_name: string;
  exam_type_name: string;
  section_id: string;
  section_label: string;
  subject_name: string;
  held_on: string | null;
  starts_at: string | null;
  ends_at: string | null;
  room_name: string | null;
  max_marks: number;
  syllabus: string | null;
  instructions: string | null;
  role: "student" | "subject_teacher" | "invigilator";
}

export interface ExamTypeInput {
  name: string;
  description?: string | null;
  sort_order?: number;
}

export interface ExamTypeOut {
  id: string;
  name: string;
  description: string | null;
  sort_order: number;
  status: "active" | "inactive";
}

export interface ExamTypeUpdate {
  name?: string | null;
  description?: string | null;
  sort_order?: number | null;
  status?: "active" | "inactive" | null;
}

export interface ExamUpdate {
  name?: string | null;
  exam_type_id?: string | null;
  term_id?: string | null;
  starts_on?: string | null;
  ends_on?: string | null;
  instructions?: string | null;
}

export interface FeedbackItem {
  assignment_id: string;
  title: string;
  subject_name: string;
  marks: number | null;
  max_marks: number | null;
  feedback: string | null;
  reviewed_at: string;
}

export interface FileOut {
  id: string;
  file_name: string;
  content_type: string;
  byte_size: number;
  created_at: string;
}

export interface FileUpload {
  file_name: string;
  content_base64: string;
}

export interface GradeBand {
  label: string;
  min_percent: number;
  description?: string | null;
  is_pass?: boolean | null;
}

export interface GradeCount {
  grade: string;
  students: number;
}

export interface GradingSchemeOut {
  id: string;
  academic_year_id: string;
  subject_id: string | null;
  subject_name: string | null;
  name: string;
  bands: GradeBand[];
  status: "active" | "archived";
  created_at: string;
}

/** Replaces the scheme in force for the year, or for one subject of that year. */
export interface GradingSchemeSet {
  academic_year_id?: string | null;
  subject_id?: string | null;
  name: string;
  bands: GradeBand[];
}

export interface HomeworkCreate {
  section_id: string;
  subject_id: string;
  title: string;
  instructions?: string;
  issued_on?: string | null;
  due_at: string;
  max_marks?: number | null;
  allow_late?: boolean;
  late_until?: string | null;
  allow_resubmission?: boolean;
  accepts_text?: boolean;
  accepts_files?: boolean;
  max_files?: number;
  release_mode?: ReleaseMode;
}

export interface HomeworkOut {
  id: string;
  academic_year_id: string;
  section_id: string;
  section_label: string;
  subject_id: string;
  subject_name: string;
  title: string;
  instructions: string;
  issued_on: string;
  due_at: string;
  max_marks: number | null;
  allow_late: boolean;
  late_until: string | null;
  allow_resubmission: boolean;
  accepts_text: boolean;
  accepts_files: boolean;
  max_files: number;
  release_mode: ReleaseMode;
  released_at: string | null;
  status: AssignmentStatus;
  published_at: string | null;
  closed_at: string | null;
  created_by_name: string | null;
  files: FileOut[];
  stats: HomeworkStats;
  can_manage: boolean;
}

export interface HomeworkStats {
  students: number;
  submitted: number;
  late: number;
  to_review: number;
  returned: number;
  reviewed: number;
}

export interface HomeworkUpdate {
  title?: string | null;
  instructions?: string | null;
  issued_on?: string | null;
  due_at?: string | null;
  max_marks?: number | null;
  allow_late?: boolean | null;
  late_until?: string | null;
  allow_resubmission?: boolean | null;
  accepts_text?: boolean | null;
  accepts_files?: boolean | null;
  max_files?: number | null;
  release_mode?: ReleaseMode | null;
}

export interface JobOut {
  id: string;
  kind: string;
  status: JobStatus;
  attempts: number;
  max_attempts: number;
  run_at: string;
  last_error: string | null;
  finished_at: string | null;
}

export interface JobsHealth {
  waiting: number;
  scheduled: number;
  failed: number;
  worker_seen_at: string | null;
  overdue_minutes: number;
  problems: JobOut[];
}

export interface LogoUpload {
  content_base64: string;
}

export interface MarkEntry {
  student_id: string;
  status: MarkStatus;
  marks?: number | null;
  remark?: string | null;
  revision?: number;
}

export interface MarkHistoryOut {
  event: "mark" | "workflow";
  student_name: string | null;
  from_status: string | null;
  to_status: string | null;
  from_marks: number | null;
  to_marks: number | null;
  reason: string | null;
  actor_name: string | null;
  actor_role: string | null;
  created_at: string;
}

export interface MarkRow {
  student_id: string;
  full_name: string;
  admission_number: string;
  roll_number: number | null;
  status: MarkStatus | null;
  marks: number | null;
  remark: string | null;
  revision: number;
}

export interface MarksSave {
  entries: MarkEntry[];
  reason?: string | null;
}

export interface NotificationList {
  unread: number;
  items: NotificationOut[];
}

export interface NotificationOut {
  id: string;
  kind: string;
  title: string;
  body: string;
  link: string | null;
  read: boolean;
  created_at: string;
}

export interface PaperOut {
  id: string;
  class_id: string;
  class_name: string;
  subject_id: string;
  subject_name: string;
  max_marks: number;
  pass_marks: number | null;
  syllabus: string | null;
  sittings: SittingOut[];
}

export interface PaperUpdate {
  max_marks?: number | null;
  pass_marks?: number | null;
  syllabus?: string | null;
}

export interface PapersAdd {
  class_id: string;
  subject_ids: string[];
  section_ids?: string[] | null;
  max_marks: number;
  pass_marks?: number | null;
}

export interface PublicationOut {
  id: string;
  version: number;
  reason: string | null;
  published_at: string;
  published_by_name: string | null;
  superseded_at: string | null;
  students: number;
}

export interface ReasonInput {
  reason: string;
}

export interface RegisterDetail {
  info: RegisterOut;
  rows: MarkRow[];
  summary: RegisterSummary;
  history: MarkHistoryOut[];
}

/** A marks register: one section's paper. */
export interface RegisterOut {
  sitting_id: string;
  exam_id: string;
  exam_name: string;
  section_id: string;
  section_label: string;
  subject_id: string;
  subject_name: string;
  teacher_name: string | null;
  held_on: string | null;
  max_marks: number;
  pass_marks: number | null;
  marks_status: MarksStatus;
  students: number;
  entered: number;
  submitted_at: string | null;
  can_enter: boolean;
  can_review: boolean;
}

export interface RegisterReview {
  action: "start_review" | "approve" | "reopen";
  reason?: string | null;
}

export interface RegisterSummary {
  scored: number;
  absent: number;
  exempt: number;
  average_percent: number | null;
  highest: number | null;
  lowest: number | null;
  below_pass: number | null;
}

export interface RemarksInput {
  teacher_remark?: string | null;
  achievements?: string | null;
  improvements?: string | null;
  revision: number;
}

export interface ReportCardListItem {
  id: string;
  student_id: string;
  title: string;
  version: number;
  academic_year: string;
  term: string | null;
  section_label: string;
  percent: number | null;
  grade: string | null;
  result: PassResult | null;
  published_at: string;
}

export interface ReportCardOut {
  id: string;
  run_id: string;
  title: string;
  version: number;
  status: RunStatus;
  published_at: string | null;
  approved_by_name: string | null;
  layout: CardLayout;
  data: CardData;
  teacher_remark: string | null;
  achievements: string | null;
  improvements: string | null;
}

export interface ReportCardRow {
  id: string;
  student_id: string;
  student_name: string;
  roll_number: number | null;
  percent: number | null;
  grade: string | null;
  result: PassResult | null;
  teacher_remark: string | null;
  achievements: string | null;
  improvements: string | null;
  revision: number;
}

export interface ResultOut {
  id: string;
  exam_id: string;
  exam_name: string;
  exam_type_name: string;
  academic_year_name: string;
  term_name: string | null;
  section_label: string;
  student_id: string;
  student_name: string;
  version: number;
  published_at: string;
  superseded: boolean;
  subjects: SubjectResult[];
  obtained: number;
  maximum: number;
  percent: number | null;
  grade: string | null;
  result: PassResult | null;
  rank: number | null;
}

export interface ResultsPublish {
  section_ids: string[];
  reason?: string | null;
}

export interface ResultsWithdraw {
  section_id: string;
  reason: string;
}

export interface ReviewInput {
  action: "review" | "return";
  attempt: number;
  marks?: number | null;
  feedback?: string | null;
}

export interface RunCreate {
  section_id: string;
  title: string;
  term_id?: string | null;
  exams: RunExamInput[];
  attendance_from?: string | null;
  attendance_to?: string | null;
}

export interface RunDetail {
  run: RunOut;
  cards: ReportCardRow[];
  outdated: boolean;
}

export interface RunExamInput {
  exam_id: string;
  weight?: number;
}

export interface RunOut {
  id: string;
  section_id: string;
  section_label: string;
  academic_year_name: string;
  term_name: string | null;
  title: string;
  version: number;
  status: RunStatus;
  exams: string[];
  students: number;
  remarks_done: number;
  reason: string | null;
  created_at: string;
  published_at: string | null;
  can_remark: boolean;
  can_publish: boolean;
}

export interface ScheduleChangeOut {
  id: string;
  schedule_version: number;
  summary: string;
  reason: string;
  actor_name: string | null;
  created_at: string;
}

/** Places every paper that has no date yet on the exam's working days. */
export interface ScheduleGenerate {
  sessions: SessionTime[];
  papers_per_day?: number;
  assign_rooms?: boolean;
  assign_invigilators?: boolean;
}

/** Each change states the sitting's complete new slot. Applied together or not at all, so */
export interface ScheduleUpdate {
  changes: SittingChange[];
  reason?: string | null;
}

export interface SectionResultStatus {
  section_id: string;
  section_label: string;
  registers: number;
  approved: number;
  published_version: number | null;
  published_at: string | null;
  ready: boolean;
}

export interface SectionResults {
  exam_id: string;
  exam_name: string;
  section_id: string;
  section_label: string;
  publications: PublicationOut[];
  results: ResultOut[];
}

export interface SectionStats {
  section_id: string;
  section_label: string;
  students: number;
  average_percent: number | null;
  passed: number;
  failed: number;
  undecided: number;
  grades: GradeCount[];
}

export interface SessionTime {
  starts_at: string;
  ends_at: string;
}

export interface SittingChange {
  sitting_id: string;
  held_on?: string | null;
  starts_at?: string | null;
  ends_at?: string | null;
  room_id?: string | null;
  invigilator_membership_id?: string | null;
  status?: SittingStatus;
}

export interface SittingOut {
  id: string;
  paper_id: string;
  section_id: string;
  section_label: string;
  held_on: string | null;
  starts_at: string | null;
  ends_at: string | null;
  room_id: string | null;
  room_name: string | null;
  invigilator_membership_id: string | null;
  invigilator_name: string | null;
  status: SittingStatus;
  marks_status: MarksStatus;
  teacher_name: string | null;
}

export interface StudentAssignment {
  id: string;
  subject_id: string;
  subject_name: string;
  section_label: string;
  teacher_name: string | null;
  title: string;
  instructions: string;
  issued_on: string;
  due_at: string;
  max_marks: number | null;
  allow_late: boolean;
  late_until: string | null;
  accepts_text: boolean;
  accepts_files: boolean;
  max_files: number;
  status: AssignmentStatus;
  overdue: boolean;
  files: FileOut[];
  work: StudentWork;
}

/** One student's own published record. Never contains other students' figures. */
export interface StudentProgress {
  student_id: string;
  student_name: string;
  section_label: string | null;
  exams: ExamHistoryItem[];
  subjects: SubjectTrend[];
  assignments_set: number;
  assignments_submitted: number;
  assignments_overdue: number;
  feedback: FeedbackItem[];
}

/** What a student (or a verified guardian) may see about the student's own work. */
export interface StudentWork {
  status: WorkStatus;
  is_late: boolean;
  attempt: number;
  submitted_at: string | null;
  marks: number | null;
  feedback: string | null;
  reviewed_at: string | null;
  body: string | null;
  files: FileOut[];
  can_edit: boolean;
  can_submit: boolean;
  can_withdraw: boolean;
}

export interface SubjectResult {
  subject_id: string;
  subject_name: string;
  max_marks: number;
  pass_marks: number | null;
  status: ResultMarkStatus;
  marks: number | null;
  percent: number | null;
  grade: string | null;
  grade_description: string | null;
  passed: boolean | null;
  remark: string | null;
}

export interface SubjectStats {
  section_id: string;
  section_label: string;
  subject_id: string;
  subject_name: string;
  scored: number;
  absent: number;
  exempt: number;
  average_percent: number | null;
  highest_percent: number | null;
  lowest_percent: number | null;
  passed: number;
  failed: number;
  grades: GradeCount[];
}

export interface SubjectTrend {
  subject_id: string;
  subject_name: string;
  points: ExamHistoryItem[];
}

export interface SubmissionDetail {
  id: string;
  assignment: HomeworkOut;
  student_id: string;
  full_name: string;
  status: WorkStatus;
  body: string;
  attempt: number;
  is_late: boolean;
  submitted_at: string | null;
  marks: number | null;
  feedback: string | null;
  released: boolean;
  files: FileOut[];
  history: SubmissionEventOut[];
}

export interface SubmissionEventOut {
  event: "submitted" | "returned" | "reviewed" | "released";
  attempt: number;
  body: string | null;
  file_names: string[];
  marks: number | null;
  feedback: string | null;
  actor_name: string | null;
  created_at: string;
}

export interface SubmissionRow {
  student_id: string;
  full_name: string;
  roll_number: number | null;
  submission_id: string | null;
  status: WorkStatus;
  is_late: boolean;
  attempt: number;
  submitted_at: string | null;
  marks: number | null;
  released: boolean;
}

export interface SubmissionSave {
  body: string;
}

export interface SupportRow {
  student_id: string;
  student_name: string;
  section_label: string;
  percent: number | null;
  failed_subjects: string[];
}

export interface TeacherAnalytics {
  pending_marks: RegisterOut[];
  to_review: number;
  assignments: AssignmentCompletion[];
}

/** A section and subject the caller may set work for. */
export interface TeachingOption {
  section_id: string;
  section_label: string;
  subject_id: string;
  subject_name: string;
}

export interface TrendPoint {
  exam_id: string;
  exam_name: string;
  term_name: string | null;
  starts_on: string;
  section_id: string;
  section_label: string;
  students: number;
  average_percent: number | null;
  passed: number;
  failed: number;
}

export interface UploadLimits {
  max_file_mb: number;
  allowed_file_types: FileGroup[];
}
