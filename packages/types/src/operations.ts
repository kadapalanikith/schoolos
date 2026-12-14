// GENERATED from apps/api/app/schemas/ops.py by apps/api/scripts/gen_ops_types.py.
// Do not edit by hand: change the Pydantic schema and regenerate.

export type YearStatus = "planned" | "active" | "closed";
export type CalendarKind = "holiday" | "vacation" | "exam" | "event";
export type ActiveStatus = "active" | "inactive";
export type StudentStatus = "active" | "inactive" | "transferred" | "withdrawn" | "graduated";
export type Gender = "female" | "male" | "other" | "undisclosed";
export type BloodGroup = "A+" | "A-" | "B+" | "B-" | "AB+" | "AB-" | "O+" | "O-";
export type AttendanceStatus = "present" | "absent" | "late" | "excused";
export type AttendanceSource = "manual" | "qr" | "teacher_assisted" | "leave" | "auto_absent" | "correction";
export type LeaveCategory = "sick" | "casual" | "family" | "medical" | "official" | "earned" | "other";
export type LeaveStatus = "pending" | "approved" | "rejected" | "cancelled";
export type EmploymentStatus = "active" | "on_leave" | "inactive" | "left";
export type PeriodKind = "lesson" | "break" | "assembly";

export interface AdminDashboard {
  today: string;
  is_working_day: boolean;
  closure: string | null;
  active_year: YearOut | null;
  students_active: number;
  students_unenrolled: number;
  staff_active: number;
  sections: number;
  attendance: AttendanceCounts;
  sections_marked: number;
  sections_unmarked: NamedCount[];
  absentees: NamedCount[];
  pending_student_leave: number;
  pending_staff_leave: number;
  pending_guardian_links: number;
  staff_on_leave_today: NamedCount[];
  upcoming_events: CalendarEventOut[];
  setup_checklist: SetupItem[];
}

export interface AssignmentCreate {
  section_id: string;
  subject_id: string;
  teacher_membership_id: string;
}

export interface AssignmentOut {
  id: string;
  academic_year_id: string;
  section_id: string;
  section_label: string;
  subject_id: string;
  subject_name: string;
  teacher_membership_id: string;
  teacher_name: string;
  status: "active" | "ended";
  starts_on: string;
  ended_on: string | null;
}

export interface AttendanceCounts {
  total: number;
  marked: number;
  present: number;
  absent: number;
  late: number;
  excused: number;
}

export interface AttendanceOverview {
  date: string;
  is_working_day: boolean;
  closure: string | null;
  rows: OverviewRow[];
}

export interface AttendanceSummary {
  present: number;
  absent: number;
  late: number;
  excused: number;
  total: number;
  percent: number | null;
}

export interface CalendarEventCreate {
  academic_year_id?: string | null;
  title: string;
  kind: CalendarKind;
  starts_on: string;
  ends_on: string;
  notes?: string | null;
}

export interface CalendarEventOut {
  id: string;
  academic_year_id: string;
  title: string;
  kind: CalendarKind;
  starts_on: string;
  ends_on: string;
  notes: string | null;
  status: "active" | "cancelled";
  closes_school: boolean;
}

export interface CalendarEventUpdate {
  title?: string | null;
  kind?: CalendarKind | null;
  starts_on?: string | null;
  ends_on?: string | null;
  notes?: string | null;
}

export interface ChildSummary {
  student_id: string;
  full_name: string;
  admission_number: string;
  section_label: string | null;
  today_status: AttendanceStatus | null;
  attendance: AttendanceSummary;
  pending_leave: number;
  recent_absences: StudentAttendanceDay[];
}

export interface ClassCreate {
  name: string;
  sort_order?: number;
}

export interface ClassOut {
  id: string;
  name: string;
  sort_order: number;
  status: ActiveStatus;
  section_count: number;
}

export interface ClassSubjectOut {
  id: string;
  academic_year_id: string;
  class_id: string;
  subject_id: string;
  subject_code: string;
  subject_name: string;
  periods_per_week: number | null;
  status: ActiveStatus;
}

export interface ClassSubjectSet {
  academic_year_id?: string | null;
  class_id: string;
  subject_id: string;
  periods_per_week?: number | null;
  status?: ActiveStatus;
}

export interface ClassUpdate {
  name?: string | null;
  sort_order?: number | null;
  status?: ActiveStatus | null;
}

export interface CloseRequest {
  mark_unmarked_absent?: boolean;
}

export interface ConflictCheck {
  ok: boolean;
  conflicts: SlotConflict[];
  warnings: SlotConflict[];
}

export interface CorrectionOut {
  id: string;
  student_id: string;
  student_name: string;
  from_status: AttendanceStatus;
  to_status: AttendanceStatus;
  reason: string;
  corrected_by_name: string | null;
  created_at: string;
}

export interface CorrectionRequest {
  status: AttendanceStatus;
  reason: string;
}

export interface EnrollRequest {
  section_id: string;
  roll_number?: number | null;
  effective_on?: string | null;
  reason?: string | null;
}

export interface EnrollmentOut {
  id: string;
  academic_year_id: string;
  academic_year_name: string;
  section_id: string;
  section_label: string;
  roll_number: number | null;
  status: "active" | "ended";
  end_reason: string | null;
  enrolled_on: string;
  ended_on: string | null;
}

export interface GuardianChild {
  link_id: string;
  student_id: string;
  student_name: string;
  admission_number: string;
  relationship: string;
  status: "pending" | "verified" | "revoked";
}

export interface GuardianDirectoryEntry {
  membership_id: string;
  full_name: string;
  phone_masked: string | null;
  status: string;
  children: GuardianChild[];
}

export interface HistoryEntry {
  id: string;
  event: string;
  from_status: string | null;
  to_status: string | null;
  effective_on: string;
  reason: string | null;
  details: Record<string, unknown>;
  actor_name: string | null;
  created_at: string;
}

export interface ImportIssue {
  row: number;
  field: string | null;
  message: string;
  severity: "error" | "warning";
}

export interface ImportPreview {
  id: string;
  status: "previewed" | "committed" | "discarded";
  file_name: string | null;
  total_rows: number;
  valid_rows: number;
  error_rows: number;
  warning_rows: number;
  issues: ImportIssue[];
  rows: ImportRowPreview[];
  expires_at: string;
  summary: Record<string, unknown>;
}

export interface ImportPreviewRequest {
  csv_text: string;
  file_name?: string | null;
  academic_year_id?: string | null;
}

export interface ImportRowPreview {
  row: number;
  admission_number: string | null;
  full_name: string | null;
  class_section: string | null;
  status: "ok" | "warning" | "error";
}

export interface LeaveCreate {
  kind: "student" | "staff";
  student_id?: string | null;
  staff_membership_id?: string | null;
  category: LeaveCategory;
  starts_on: string;
  ends_on: string;
  reason: string;
}

export interface LeaveDecision {
  decision: "approve" | "reject";
  note?: string | null;
}

export interface LeaveOut {
  id: string;
  kind: "student" | "staff";
  student_id: string | null;
  staff_membership_id: string | null;
  subject_name: string;
  section_label: string | null;
  category: LeaveCategory;
  starts_on: string;
  ends_on: string;
  days: number;
  reason: string;
  status: LeaveStatus;
  requested_by_name: string | null;
  requested_at: string;
  decided_by_name: string | null;
  decided_at: string | null;
  decision_note: string | null;
  can_decide: boolean;
  can_cancel: boolean;
}

export interface LifecycleRequest {
  action: "transfer" | "withdraw" | "graduate" | "deactivate" | "reactivate";
  effective_on?: string | null;
  reason: string;
}

export interface MyTeaching {
  year: YearOut | null;
  sections: TeachingSection[];
}

export interface NamedCount {
  id: string;
  label: string;
  detail: string | null;
}

export interface OverviewRow {
  section_id: string;
  section_label: string;
  student_count: number;
  session_id: string | null;
  session_status: "open" | "closed" | null;
  counts: AttendanceCounts | null;
}

export interface ParentDashboard {
  today: string;
  is_working_day: boolean;
  closure: string | null;
  children: ChildSummary[];
  upcoming_events: CalendarEventOut[];
}

export interface PeriodCreate {
  academic_year_id?: string | null;
  sequence: number;
  name: string;
  starts_at: string;
  ends_at: string;
  kind?: PeriodKind;
}

export interface PeriodOut {
  id: string;
  academic_year_id: string;
  sequence: number;
  name: string;
  starts_at: string;
  ends_at: string;
  kind: PeriodKind;
}

export interface PeriodUpdate {
  sequence?: number | null;
  name?: string | null;
  starts_at?: string | null;
  ends_at?: string | null;
  kind?: PeriodKind | null;
}

export interface PersonRef {
  membership_id: string;
  full_name: string;
  status: string;
}

export interface PhotoUpload {
  content_base64: string;
}

export interface ProfileUpdate {
  name?: string | null;
  board?: "CBSE" | "ICSE" | "STATE" | "IB" | "IGCSE" | "OTHER" | null;
  timezone?: string | null;
  address_line1?: string | null;
  address_line2?: string | null;
  city?: string | null;
  district?: string | null;
  state?: string | null;
  postal_code?: string | null;
  contact_email?: string | null;
  contact_phone?: string | null;
  website?: string | null;
  principal_name?: string | null;
  affiliation_number?: string | null;
  established_year?: number | null;
}

export interface PromoteRequest {
  from_section_id: string;
  to_section_id: string;
  student_ids: string[];
  outcome?: "promoted" | "detained";
  effective_on?: string | null;
}

export interface PromoteResult {
  moved: number;
  skipped: Record<string, string>[];
}

export interface PublishRequest {
  effective_from?: string | null;
}

export interface QrCheckIn {
  token: string;
}

export interface QrCheckInResult {
  status: "recorded" | "already_recorded";
  attendance_status: AttendanceStatus;
  section_label: string;
  session_date: string;
  period_name: string | null;
  recorded_at: string;
}

export interface QrToken {
  token: string;
  rotates_in: number;
  expires_at: string;
  session_status: "open" | "closed";
}

export interface RecordIn {
  student_id: string;
  status: AttendanceStatus;
  note?: string | null;
}

export interface RecordOut {
  id: string;
  status: AttendanceStatus;
  source: AttendanceSource;
  note: string | null;
  marked_at: string;
  marked_by_name: string | null;
  revision: number;
}

export interface RecordsUpdate {
  records: RecordIn[];
  reason?: string | null;
}

/** A tabular report: rendered as a printable page or downloaded as CSV. */
export interface Report {
  kind: string;
  title: string;
  subtitle: string | null;
  school_name: string;
  generated_at: string;
  columns: string[];
  rows: ((string | number | null)[])[];
  notes: string[];
}

export interface RoomCreate {
  name: string;
  capacity?: number | null;
}

export interface RoomOut {
  id: string;
  name: string;
  capacity: number | null;
  status: ActiveStatus;
}

export interface RoomUpdate {
  name?: string | null;
  capacity?: number | null;
  status?: ActiveStatus | null;
}

export interface RosterEntry {
  student_id: string;
  full_name: string;
  admission_number: string;
  roll_number: number | null;
  record: RecordOut | null;
  on_leave: LeaveCategory | null;
}

/** What every member of the school needs to know about 'today'. */
export interface SchoolContext {
  school_name: string;
  timezone: string;
  today: string;
  weekday: number;
  is_working_day: boolean;
  closure: string | null;
  active_year: YearOut | null;
  attendance_mode: "daily" | "period";
  working_days: number[];
  day_starts_at: string;
  day_ends_at: string;
  upcoming_events: CalendarEventOut[];
}

export interface SectionCreate {
  academic_year_id?: string | null;
  class_id: string;
  name: string;
  room_id?: string | null;
  capacity?: number | null;
  class_teacher_membership_id?: string | null;
}

export interface SectionOut {
  id: string;
  academic_year_id: string;
  class_id: string;
  class_name: string;
  name: string;
  label: string;
  room_id: string | null;
  room_name: string | null;
  capacity: number | null;
  class_teacher_membership_id: string | null;
  class_teacher_name: string | null;
  status: ActiveStatus;
  student_count: number;
}

export interface SectionSummary {
  section_id: string;
  section_label: string;
  date_from: string;
  date_to: string;
  sessions: number;
  threshold: number;
  rows: SectionSummaryRow[];
}

export interface SectionSummaryRow {
  student_id: string;
  full_name: string;
  admission_number: string;
  roll_number: number | null;
  summary: AttendanceSummary;
  below_threshold: boolean;
}

/** Omitted fields are unchanged; an explicit null clears room / class teacher. */
export interface SectionUpdate {
  name?: string | null;
  room_id?: string | null;
  capacity?: number | null;
  class_teacher_membership_id?: string | null;
  status?: ActiveStatus | null;
}

export interface SessionDetail {
  id: string;
  academic_year_id: string;
  section_id: string;
  section_label: string;
  session_date: string;
  period_id: string | null;
  period_name: string | null;
  subject_id: string | null;
  subject_name: string | null;
  mode: "manual" | "qr";
  status: "open" | "closed";
  opened_at: string;
  opened_by_name: string | null;
  closed_at: string | null;
  qr_expires_at: string | null;
  counts: AttendanceCounts;
  roster: RosterEntry[];
  corrections: CorrectionOut[];
  can_edit: boolean;
}

export interface SessionOpen {
  section_id: string;
  session_date?: string | null;
  period_id?: string | null;
  subject_id?: string | null;
  mode?: "manual" | "qr";
}

export interface SessionOut {
  id: string;
  academic_year_id: string;
  section_id: string;
  section_label: string;
  session_date: string;
  period_id: string | null;
  period_name: string | null;
  subject_id: string | null;
  subject_name: string | null;
  mode: "manual" | "qr";
  status: "open" | "closed";
  opened_at: string;
  opened_by_name: string | null;
  closed_at: string | null;
  qr_expires_at: string | null;
  counts: AttendanceCounts;
}

export interface SettingsOut {
  working_days: number[];
  day_starts_at: string;
  day_ends_at: string;
  attendance_mode: "daily" | "period";
  late_after_minutes: number;
  min_attendance_percent: number;
  admission_auto: boolean;
  admission_prefix: string;
  admission_next_number: number;
  admission_padding: number;
  employee_prefix: string;
  employee_next_number: number;
  qr_token_seconds: number;
  qr_session_minutes: number;
  class_teacher_approves_leave: boolean;
  updated_at: string;
}

export interface SettingsUpdate {
  working_days?: number[] | null;
  day_starts_at?: string | null;
  day_ends_at?: string | null;
  attendance_mode?: "daily" | "period" | null;
  late_after_minutes?: number | null;
  min_attendance_percent?: number | null;
  admission_auto?: boolean | null;
  admission_prefix?: string | null;
  admission_next_number?: number | null;
  admission_padding?: number | null;
  employee_prefix?: string | null;
  employee_next_number?: number | null;
  qr_token_seconds?: number | null;
  qr_session_minutes?: number | null;
  class_teacher_approves_leave?: boolean | null;
}

export interface SetupItem {
  id: string;
  label: string;
  done: boolean;
  href: string;
}

export interface SlotConflict {
  kind: "section" | "teacher" | "room" | "inactive" | "assignment";
  message: string;
  slot_id: string | null;
}

export interface SlotCreate {
  weekday: number;
  period_id: string;
  section_id: string;
  subject_id: string;
  teacher_membership_id: string;
  room_id?: string | null;
}

export interface SlotOut {
  id: string;
  version_id: string;
  weekday: number;
  period_id: string;
  period_name: string;
  period_sequence: number;
  starts_at: string;
  ends_at: string;
  section_id: string;
  section_label: string;
  subject_id: string;
  subject_code: string;
  subject_name: string;
  teacher_membership_id: string;
  teacher_name: string;
  room_id: string | null;
  room_name: string | null;
}

export interface StaffDetail {
  membership_id: string;
  user_id: string;
  full_name: string;
  role: "school_admin" | "teacher";
  access_status: string;
  email_masked: string | null;
  employee_id: string | null;
  designation: string | null;
  department: string | null;
  employment_status: EmploymentStatus;
  class_teacher_of: string[];
  subject_count: number;
  work_phone: string | null;
  joined_on: string | null;
  left_on: string | null;
  qualifications: string | null;
  notes: string | null;
  assignments: AssignmentOut[];
  weekly_periods: number;
}

export interface StaffProfileUpdate {
  employee_id?: string | null;
  designation?: string | null;
  department?: string | null;
  work_phone?: string | null;
  joined_on?: string | null;
  left_on?: string | null;
  employment_status?: EmploymentStatus | null;
  qualifications?: string | null;
  notes?: string | null;
}

export interface StaffRow {
  membership_id: string;
  user_id: string;
  full_name: string;
  role: "school_admin" | "teacher";
  access_status: string;
  email_masked: string | null;
  employee_id: string | null;
  designation: string | null;
  department: string | null;
  employment_status: EmploymentStatus;
  class_teacher_of: string[];
  subject_count: number;
}

/** Everything an admin form needs to pick classes, sections, subjects, rooms, teachers. */
export interface StructureOut {
  year: YearOut | null;
  years: YearOut[];
  classes: ClassOut[];
  sections: SectionOut[];
  subjects: SubjectOut[];
  rooms: RoomOut[];
  teachers: PersonRef[];
  class_subjects: ClassSubjectOut[];
}

export interface StudentAttendance {
  student_id: string;
  full_name: string;
  admission_number: string;
  section_label: string | null;
  summary: AttendanceSummary;
  days: StudentAttendanceDay[];
}

export interface StudentAttendanceDay {
  session_id: string;
  session_date: string;
  period_name: string | null;
  subject_name: string | null;
  status: AttendanceStatus;
  source: AttendanceSource;
  note: string | null;
}

/** Admission. admission_number may be omitted when the school auto-numbers admissions. */
export interface StudentCreateFull {
  date_of_birth?: string | null;
  gender?: Gender | null;
  admission_date?: string | null;
  address?: string | null;
  blood_group?: BloodGroup | null;
  previous_school?: string | null;
  notes?: string | null;
  admission_number?: string | null;
  full_name: string;
  section_id?: string | null;
  roll_number?: number | null;
}

export interface StudentDashboard {
  today: string;
  is_working_day: boolean;
  closure: string | null;
  full_name: string;
  admission_number: string;
  section_label: string | null;
  timetable_today: SlotOut[];
  today_status: AttendanceStatus | null;
  attendance: AttendanceSummary;
  recent: StudentAttendanceDay[];
  upcoming_events: CalendarEventOut[];
}

export interface StudentDetail {
  id: string;
  admission_number: string;
  full_name: string;
  status: StudentStatus;
  has_login: boolean;
  has_photo: boolean;
  created_at: string;
  date_of_birth: string | null;
  gender: Gender | null;
  admission_date: string | null;
  section_id: string | null;
  section_label: string | null;
  roll_number: number | null;
  address: string | null;
  blood_group: BloodGroup | null;
  previous_school: string | null;
  notes: string | null;
  login_id: string | null;
  enrollments: EnrollmentOut[];
  history: HistoryEntry[];
  guardians: StudentGuardian[];
}

export interface StudentGuardian {
  link_id: string;
  parent_membership_id: string;
  parent_name: string;
  phone_masked: string | null;
  relationship: string;
  status: "pending" | "verified" | "revoked";
}

export interface StudentProfileFields {
  date_of_birth?: string | null;
  gender?: Gender | null;
  admission_date?: string | null;
  address?: string | null;
  blood_group?: BloodGroup | null;
  previous_school?: string | null;
  notes?: string | null;
}

export interface StudentRow {
  id: string;
  admission_number: string;
  full_name: string;
  status: StudentStatus;
  has_login: boolean;
  has_photo: boolean;
  created_at: string;
  date_of_birth: string | null;
  gender: Gender | null;
  admission_date: string | null;
  section_id: string | null;
  section_label: string | null;
  roll_number: number | null;
}

export interface StudentUpdate {
  date_of_birth?: string | null;
  gender?: Gender | null;
  admission_date?: string | null;
  address?: string | null;
  blood_group?: BloodGroup | null;
  previous_school?: string | null;
  notes?: string | null;
  admission_number?: string | null;
  full_name?: string | null;
}

export interface SubjectCreate {
  code: string;
  name: string;
}

export interface SubjectOut {
  id: string;
  code: string;
  name: string;
  status: ActiveStatus;
}

export interface SubjectUpdate {
  code?: string | null;
  name?: string | null;
  status?: ActiveStatus | null;
}

export interface TeacherDashboard {
  today: string;
  is_working_day: boolean;
  closure: string | null;
  attendance_mode: "daily" | "period";
  periods_today: TeacherPeriod[];
  sections: TeacherSectionToday[];
  pending_leave_approvals: number;
  my_leave: LeaveOut[];
  upcoming_events: CalendarEventOut[];
}

export interface TeacherPeriod {
  slot: SlotOut;
  session_id: string | null;
  session_status: "open" | "closed" | null;
}

export interface TeacherSectionToday {
  section_id: string;
  label: string;
  is_class_teacher: boolean;
  student_count: number;
  session_id: string | null;
  session_status: "open" | "closed" | null;
  counts: AttendanceCounts | null;
}

export interface TeachingSection {
  section_id: string;
  label: string;
  is_class_teacher: boolean;
  subjects: SubjectOut[];
  student_count: number;
}

export interface TermCreate {
  name: string;
  starts_on: string;
  ends_on: string;
}

export interface TermOut {
  id: string;
  academic_year_id: string;
  name: string;
  starts_on: string;
  ends_on: string;
}

export interface TermUpdate {
  name?: string | null;
  starts_on?: string | null;
  ends_on?: string | null;
}

export interface TimetableView {
  version: VersionOut | null;
  periods: PeriodOut[];
  working_days: number[];
  slots: SlotOut[];
}

export interface VersionCreate {
  academic_year_id?: string | null;
  name: string;
  copy_from_version_id?: string | null;
  notes?: string | null;
}

export interface VersionOut {
  id: string;
  academic_year_id: string;
  name: string;
  status: "draft" | "published" | "archived";
  effective_from: string | null;
  based_on_version_id: string | null;
  notes: string | null;
  published_at: string | null;
  archived_at: string | null;
  created_at: string;
  slot_count: number;
}

export interface YearCreate {
  name: string;
  starts_on: string;
  ends_on: string;
}

export interface YearOut {
  id: string;
  name: string;
  starts_on: string;
  ends_on: string;
  status: YearStatus;
  closed_at: string | null;
  terms: TermOut[];
}

export interface YearUpdate {
  name?: string | null;
  starts_on?: string | null;
  ends_on?: string | null;
}
