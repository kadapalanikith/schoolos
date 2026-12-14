"""M2 school-operations API contracts. Request bodies are `Strict` (unknown fields such as
a smuggled school_id are rejected). Mirrored in packages/types/src/operations.ts."""

import re
import uuid
from datetime import date, datetime, time
from typing import Any, Literal
from zoneinfo import available_timezones

from pydantic import BaseModel, EmailStr, Field, field_validator, model_validator

from app.core.security import InvalidPhoneError, normalize_phone
from app.schemas.common import Strict

YearStatus = Literal["planned", "active", "closed"]
CalendarKind = Literal["holiday", "vacation", "exam", "event"]
ActiveStatus = Literal["active", "inactive"]
StudentStatus = Literal["active", "inactive", "transferred", "withdrawn", "graduated"]
Gender = Literal["female", "male", "other", "undisclosed"]
BloodGroup = Literal["A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"]
AttendanceStatus = Literal["present", "absent", "late", "excused"]
AttendanceSource = Literal["manual", "qr", "teacher_assisted", "leave", "auto_absent", "correction"]
LeaveCategory = Literal["sick", "casual", "family", "medical", "official", "earned", "other"]
LeaveStatus = Literal["pending", "approved", "rejected", "cancelled"]
EmploymentStatus = Literal["active", "on_leave", "inactive", "left"]
PeriodKind = Literal["lesson", "break", "assembly"]

NAME = r"^[^\x00-\x1f<>]+$"  # printable, no angle brackets
CODE = r"^[A-Za-z0-9/_.-]+$"


def _phone(v: str | None) -> str | None:
    if v is None or not v.strip():
        return None
    try:
        return normalize_phone(v)
    except InvalidPhoneError as exc:
        raise ValueError(str(exc)) from exc


# ---- A. configuration -------------------------------------------------------------------------


class SettingsOut(BaseModel):
    working_days: list[int]
    day_starts_at: time
    day_ends_at: time
    attendance_mode: Literal["daily", "period"]
    late_after_minutes: int
    min_attendance_percent: int
    admission_auto: bool
    admission_prefix: str
    admission_next_number: int
    admission_padding: int
    employee_prefix: str
    employee_next_number: int
    qr_token_seconds: int
    qr_session_minutes: int
    class_teacher_approves_leave: bool
    updated_at: datetime


class SettingsUpdate(Strict):
    working_days: list[int] | None = Field(None, min_length=1, max_length=7)
    day_starts_at: time | None = None
    day_ends_at: time | None = None
    attendance_mode: Literal["daily", "period"] | None = None
    late_after_minutes: int | None = Field(None, ge=0, le=240)
    min_attendance_percent: int | None = Field(None, ge=0, le=100)
    admission_auto: bool | None = None
    admission_prefix: str | None = Field(None, max_length=20, pattern=r"^[A-Za-z0-9/_.-]*$")
    admission_next_number: int | None = Field(None, ge=1, le=99_999_999)
    admission_padding: int | None = Field(None, ge=1, le=10)
    employee_prefix: str | None = Field(None, max_length=20, pattern=r"^[A-Za-z0-9/_.-]*$")
    employee_next_number: int | None = Field(None, ge=1, le=99_999_999)
    qr_token_seconds: int | None = Field(None, ge=10, le=120)
    qr_session_minutes: int | None = Field(None, ge=1, le=120)
    class_teacher_approves_leave: bool | None = None

    @field_validator("working_days")
    @classmethod
    def _days(cls, v: list[int] | None) -> list[int] | None:
        if v is None:
            return v
        if any(d < 1 or d > 7 for d in v):
            raise ValueError("Days are numbered 1 (Monday) to 7 (Sunday).")
        return sorted(set(v))


class ProfileUpdate(Strict):
    name: str | None = Field(None, min_length=3, max_length=200, pattern=NAME)
    board: Literal["CBSE", "ICSE", "STATE", "IB", "IGCSE", "OTHER"] | None = None
    timezone: str | None = Field(None, max_length=64)
    address_line1: str | None = Field(None, min_length=3, max_length=200)
    address_line2: str | None = Field(None, max_length=200)
    city: str | None = Field(None, min_length=2, max_length=100)
    district: str | None = Field(None, max_length=100)
    state: str | None = Field(None, min_length=2, max_length=100)
    postal_code: str | None = Field(None, pattern=r"^[1-9][0-9]{5}$")
    contact_email: EmailStr | None = None
    contact_phone: str | None = Field(None, min_length=8, max_length=20)
    website: str | None = Field(None, max_length=200, pattern=r"^https://[^\s<>]+$")
    principal_name: str | None = Field(None, max_length=120, pattern=NAME)
    affiliation_number: str | None = Field(None, max_length=40, pattern=CODE)
    established_year: int | None = Field(None, ge=1800, le=2200)

    _p = field_validator("contact_phone")(classmethod(lambda cls, v: _phone(v)))

    @field_validator("timezone")
    @classmethod
    def _tz(cls, v: str | None) -> str | None:
        if v is not None and v not in available_timezones():
            raise ValueError("Choose a valid time zone, such as Asia/Kolkata.")
        return v


class YearCreate(Strict):
    name: str = Field(min_length=2, max_length=40, pattern=NAME)
    starts_on: date
    ends_on: date

    @model_validator(mode="after")
    def _range(self) -> "YearCreate":
        if self.ends_on <= self.starts_on:
            raise ValueError("The year must end after it starts.")
        if (self.ends_on - self.starts_on).days > 550:
            raise ValueError("An academic year can't be longer than 18 months.")
        return self


class YearUpdate(Strict):
    name: str | None = Field(None, min_length=2, max_length=40, pattern=NAME)
    starts_on: date | None = None
    ends_on: date | None = None


class TermOut(BaseModel):
    id: uuid.UUID
    academic_year_id: uuid.UUID
    name: str
    starts_on: date
    ends_on: date


class YearOut(BaseModel):
    id: uuid.UUID
    name: str
    starts_on: date
    ends_on: date
    status: YearStatus
    closed_at: datetime | None
    terms: list[TermOut] = []


class TermCreate(Strict):
    name: str = Field(min_length=2, max_length=40, pattern=NAME)
    starts_on: date
    ends_on: date

    @model_validator(mode="after")
    def _range(self) -> "TermCreate":
        if self.ends_on < self.starts_on:
            raise ValueError("The term must end on or after it starts.")
        return self


class TermUpdate(Strict):
    name: str | None = Field(None, min_length=2, max_length=40, pattern=NAME)
    starts_on: date | None = None
    ends_on: date | None = None


class CalendarEventCreate(Strict):
    academic_year_id: uuid.UUID | None = None
    title: str = Field(min_length=2, max_length=120, pattern=NAME)
    kind: CalendarKind
    starts_on: date
    ends_on: date
    notes: str | None = Field(None, max_length=1000)

    @model_validator(mode="after")
    def _range(self) -> "CalendarEventCreate":
        if self.ends_on < self.starts_on:
            raise ValueError("The end date can't be before the start date.")
        return self


class CalendarEventUpdate(Strict):
    title: str | None = Field(None, min_length=2, max_length=120, pattern=NAME)
    kind: CalendarKind | None = None
    starts_on: date | None = None
    ends_on: date | None = None
    notes: str | None = Field(None, max_length=1000)


class CalendarEventOut(BaseModel):
    id: uuid.UUID
    academic_year_id: uuid.UUID
    title: str
    kind: CalendarKind
    starts_on: date
    ends_on: date
    notes: str | None
    status: Literal["active", "cancelled"]
    closes_school: bool


class SchoolContext(BaseModel):
    """What every member of the school needs to know about 'today'."""

    school_name: str
    timezone: str
    today: date
    weekday: int
    is_working_day: bool
    closure: str | None
    active_year: YearOut | None
    attendance_mode: Literal["daily", "period"]
    working_days: list[int]
    day_starts_at: time
    day_ends_at: time
    upcoming_events: list[CalendarEventOut]


# ---- B. academic structure ---------------------------------------------------------------------


class ClassCreate(Strict):
    name: str = Field(min_length=1, max_length=40, pattern=NAME)
    sort_order: int = Field(0, ge=-100, le=1000)


class ClassUpdate(Strict):
    name: str | None = Field(None, min_length=1, max_length=40, pattern=NAME)
    sort_order: int | None = Field(None, ge=-100, le=1000)
    status: ActiveStatus | None = None


class ClassOut(BaseModel):
    id: uuid.UUID
    name: str
    sort_order: int
    status: ActiveStatus
    section_count: int = 0


class SubjectCreate(Strict):
    code: str = Field(min_length=1, max_length=20, pattern=CODE)
    name: str = Field(min_length=2, max_length=80, pattern=NAME)


class SubjectUpdate(Strict):
    code: str | None = Field(None, min_length=1, max_length=20, pattern=CODE)
    name: str | None = Field(None, min_length=2, max_length=80, pattern=NAME)
    status: ActiveStatus | None = None


class SubjectOut(BaseModel):
    id: uuid.UUID
    code: str
    name: str
    status: ActiveStatus


class RoomCreate(Strict):
    name: str = Field(min_length=1, max_length=60, pattern=NAME)
    capacity: int | None = Field(None, ge=1, le=2000)


class RoomUpdate(Strict):
    name: str | None = Field(None, min_length=1, max_length=60, pattern=NAME)
    capacity: int | None = Field(None, ge=1, le=2000)
    status: ActiveStatus | None = None


class RoomOut(BaseModel):
    id: uuid.UUID
    name: str
    capacity: int | None
    status: ActiveStatus


class SectionCreate(Strict):
    academic_year_id: uuid.UUID | None = None
    class_id: uuid.UUID
    name: str = Field(min_length=1, max_length=20, pattern=NAME)
    room_id: uuid.UUID | None = None
    capacity: int | None = Field(None, ge=1, le=500)
    class_teacher_membership_id: uuid.UUID | None = None


class SectionUpdate(Strict):
    """Omitted fields are unchanged; an explicit null clears room / class teacher."""

    name: str | None = Field(None, min_length=1, max_length=20, pattern=NAME)
    room_id: uuid.UUID | None = None
    capacity: int | None = Field(None, ge=1, le=500)
    class_teacher_membership_id: uuid.UUID | None = None
    status: ActiveStatus | None = None


class SectionOut(BaseModel):
    id: uuid.UUID
    academic_year_id: uuid.UUID
    class_id: uuid.UUID
    class_name: str
    name: str
    label: str
    room_id: uuid.UUID | None
    room_name: str | None
    capacity: int | None
    class_teacher_membership_id: uuid.UUID | None
    class_teacher_name: str | None
    status: ActiveStatus
    student_count: int


class ClassSubjectSet(Strict):
    academic_year_id: uuid.UUID | None = None
    class_id: uuid.UUID
    subject_id: uuid.UUID
    periods_per_week: int | None = Field(None, ge=0, le=60)
    status: ActiveStatus = "active"


class ClassSubjectOut(BaseModel):
    id: uuid.UUID
    academic_year_id: uuid.UUID
    class_id: uuid.UUID
    subject_id: uuid.UUID
    subject_code: str
    subject_name: str
    periods_per_week: int | None
    status: ActiveStatus


class AssignmentCreate(Strict):
    section_id: uuid.UUID
    subject_id: uuid.UUID
    teacher_membership_id: uuid.UUID


class AssignmentOut(BaseModel):
    id: uuid.UUID
    academic_year_id: uuid.UUID
    section_id: uuid.UUID
    section_label: str
    subject_id: uuid.UUID
    subject_name: str
    teacher_membership_id: uuid.UUID
    teacher_name: str
    status: Literal["active", "ended"]
    starts_on: date
    ended_on: date | None


class PersonRef(BaseModel):
    membership_id: uuid.UUID
    full_name: str
    status: str


class StructureOut(BaseModel):
    """Everything an admin form needs to pick classes, sections, subjects, rooms, teachers."""

    year: YearOut | None
    years: list[YearOut]
    classes: list[ClassOut]
    sections: list[SectionOut]
    subjects: list[SubjectOut]
    rooms: list[RoomOut]
    teachers: list[PersonRef]
    class_subjects: list[ClassSubjectOut]


class TeachingSection(BaseModel):
    section_id: uuid.UUID
    label: str
    is_class_teacher: bool
    subjects: list[SubjectOut]
    student_count: int


class MyTeaching(BaseModel):
    year: YearOut | None
    sections: list[TeachingSection]


# ---- C. students ---------------------------------------------------------------------------


class StudentProfileFields(Strict):
    date_of_birth: date | None = None
    gender: Gender | None = None
    admission_date: date | None = None
    address: str | None = Field(None, max_length=500)
    blood_group: BloodGroup | None = None
    previous_school: str | None = Field(None, max_length=200, pattern=NAME)
    notes: str | None = Field(None, max_length=2000)

    @field_validator("date_of_birth")
    @classmethod
    def _dob(cls, v: date | None) -> date | None:
        if v is not None and not (date(1950, 1, 1) <= v <= date.today()):
            raise ValueError("Enter a real date of birth.")
        return v


class StudentCreateFull(StudentProfileFields):
    """Admission. admission_number may be omitted when the school auto-numbers admissions."""

    admission_number: str | None = Field(None, min_length=1, max_length=40, pattern=CODE)
    full_name: str = Field(min_length=2, max_length=120, pattern=NAME)
    section_id: uuid.UUID | None = None
    roll_number: int | None = Field(None, ge=1, le=9999)


class StudentUpdate(StudentProfileFields):
    admission_number: str | None = Field(None, min_length=1, max_length=40, pattern=CODE)
    full_name: str | None = Field(None, min_length=2, max_length=120, pattern=NAME)


class StudentRow(BaseModel):
    id: uuid.UUID
    admission_number: str
    full_name: str
    status: StudentStatus
    has_login: bool
    has_photo: bool = False
    created_at: datetime
    date_of_birth: date | None = None
    gender: Gender | None = None
    admission_date: date | None = None
    section_id: uuid.UUID | None = None
    section_label: str | None = None
    roll_number: int | None = None


class EnrollmentOut(BaseModel):
    id: uuid.UUID
    academic_year_id: uuid.UUID
    academic_year_name: str
    section_id: uuid.UUID
    section_label: str
    roll_number: int | None
    status: Literal["active", "ended"]
    end_reason: str | None
    enrolled_on: date
    ended_on: date | None


class HistoryEntry(BaseModel):
    id: uuid.UUID
    event: str
    from_status: str | None
    to_status: str | None
    effective_on: date
    reason: str | None
    details: dict[str, Any]
    actor_name: str | None
    created_at: datetime


class StudentGuardian(BaseModel):
    link_id: uuid.UUID
    parent_membership_id: uuid.UUID
    parent_name: str
    phone_masked: str | None
    relationship: str
    status: Literal["pending", "verified", "revoked"]


class StudentDetail(StudentRow):
    address: str | None
    blood_group: BloodGroup | None
    previous_school: str | None
    notes: str | None
    login_id: str | None
    enrollments: list[EnrollmentOut]
    history: list[HistoryEntry]
    guardians: list[StudentGuardian]


class EnrollRequest(Strict):
    section_id: uuid.UUID
    roll_number: int | None = Field(None, ge=1, le=9999)
    effective_on: date | None = None
    reason: str | None = Field(None, max_length=500)


class PromoteRequest(Strict):
    from_section_id: uuid.UUID
    to_section_id: uuid.UUID
    student_ids: list[uuid.UUID] = Field(min_length=1, max_length=500)
    outcome: Literal["promoted", "detained"] = "promoted"
    effective_on: date | None = None


class PromoteResult(BaseModel):
    moved: int
    skipped: list[dict[str, str]]


class LifecycleRequest(Strict):
    action: Literal["transfer", "withdraw", "graduate", "deactivate", "reactivate"]
    effective_on: date | None = None
    reason: str = Field(min_length=3, max_length=500)


class PhotoUpload(Strict):
    content_base64: str = Field(min_length=8, max_length=720_000)


class ImportPreviewRequest(Strict):
    csv_text: str = Field(min_length=1, max_length=2_000_000)
    file_name: str | None = Field(None, max_length=200)
    academic_year_id: uuid.UUID | None = None


class ImportIssue(BaseModel):
    row: int
    field: str | None
    message: str
    severity: Literal["error", "warning"]


class ImportRowPreview(BaseModel):
    row: int
    admission_number: str | None
    full_name: str | None
    class_section: str | None
    status: Literal["ok", "warning", "error"]


class ImportPreview(BaseModel):
    id: uuid.UUID
    status: Literal["previewed", "committed", "discarded"]
    file_name: str | None
    total_rows: int
    valid_rows: int
    error_rows: int
    warning_rows: int
    issues: list[ImportIssue]
    rows: list[ImportRowPreview]
    expires_at: datetime
    summary: dict[str, Any]


# ---- D/E. staff and guardians ---------------------------------------------------------------


class StaffProfileUpdate(Strict):
    employee_id: str | None = Field(None, min_length=1, max_length=30, pattern=CODE)
    designation: str | None = Field(None, max_length=80, pattern=NAME)
    department: str | None = Field(None, max_length=80, pattern=NAME)
    work_phone: str | None = Field(None, max_length=20)
    joined_on: date | None = None
    left_on: date | None = None
    employment_status: EmploymentStatus | None = None
    qualifications: str | None = Field(None, max_length=1000)
    notes: str | None = Field(None, max_length=2000)

    _p = field_validator("work_phone")(classmethod(lambda cls, v: _phone(v)))


class StaffRow(BaseModel):
    membership_id: uuid.UUID
    user_id: uuid.UUID
    full_name: str
    role: Literal["school_admin", "teacher"]
    access_status: str
    email_masked: str | None
    employee_id: str | None
    designation: str | None
    department: str | None
    employment_status: EmploymentStatus
    class_teacher_of: list[str]
    subject_count: int


class StaffDetail(StaffRow):
    work_phone: str | None
    joined_on: date | None
    left_on: date | None
    qualifications: str | None
    notes: str | None
    assignments: list[AssignmentOut]
    weekly_periods: int


class GuardianChild(BaseModel):
    link_id: uuid.UUID
    student_id: uuid.UUID
    student_name: str
    admission_number: str
    relationship: str
    status: Literal["pending", "verified", "revoked"]


class GuardianDirectoryEntry(BaseModel):
    membership_id: uuid.UUID
    full_name: str
    phone_masked: str | None
    status: str
    children: list[GuardianChild]


# ---- F. timetable ----------------------------------------------------------------------------


class PeriodCreate(Strict):
    academic_year_id: uuid.UUID | None = None
    sequence: int = Field(ge=1, le=30)
    name: str = Field(min_length=1, max_length=40, pattern=NAME)
    starts_at: time
    ends_at: time
    kind: PeriodKind = "lesson"

    @model_validator(mode="after")
    def _range(self) -> "PeriodCreate":
        if self.ends_at <= self.starts_at:
            raise ValueError("A period must end after it starts.")
        return self


class PeriodUpdate(Strict):
    sequence: int | None = Field(None, ge=1, le=30)
    name: str | None = Field(None, min_length=1, max_length=40, pattern=NAME)
    starts_at: time | None = None
    ends_at: time | None = None
    kind: PeriodKind | None = None


class PeriodOut(BaseModel):
    id: uuid.UUID
    academic_year_id: uuid.UUID
    sequence: int
    name: str
    starts_at: time
    ends_at: time
    kind: PeriodKind


class VersionCreate(Strict):
    academic_year_id: uuid.UUID | None = None
    name: str = Field(min_length=2, max_length=80, pattern=NAME)
    copy_from_version_id: uuid.UUID | None = None
    notes: str | None = Field(None, max_length=1000)


class VersionOut(BaseModel):
    id: uuid.UUID
    academic_year_id: uuid.UUID
    name: str
    status: Literal["draft", "published", "archived"]
    effective_from: date | None
    based_on_version_id: uuid.UUID | None
    notes: str | None
    published_at: datetime | None
    archived_at: datetime | None
    created_at: datetime
    slot_count: int


class PublishRequest(Strict):
    effective_from: date | None = None


class SlotCreate(Strict):
    weekday: int = Field(ge=1, le=7)
    period_id: uuid.UUID
    section_id: uuid.UUID
    subject_id: uuid.UUID
    teacher_membership_id: uuid.UUID
    room_id: uuid.UUID | None = None


class SlotOut(BaseModel):
    id: uuid.UUID
    version_id: uuid.UUID
    weekday: int
    period_id: uuid.UUID
    period_name: str
    period_sequence: int
    starts_at: time
    ends_at: time
    section_id: uuid.UUID
    section_label: str
    subject_id: uuid.UUID
    subject_code: str
    subject_name: str
    teacher_membership_id: uuid.UUID
    teacher_name: str
    room_id: uuid.UUID | None
    room_name: str | None


class SlotConflict(BaseModel):
    kind: Literal["section", "teacher", "room", "inactive", "assignment"]
    message: str
    slot_id: uuid.UUID | None = None


class ConflictCheck(BaseModel):
    ok: bool
    conflicts: list[SlotConflict]
    warnings: list[SlotConflict]


class TimetableView(BaseModel):
    version: VersionOut | None
    periods: list[PeriodOut]
    working_days: list[int]
    slots: list[SlotOut]


# ---- G. attendance -------------------------------------------------------------------------


class SessionOpen(Strict):
    section_id: uuid.UUID
    session_date: date | None = None
    period_id: uuid.UUID | None = None
    subject_id: uuid.UUID | None = None
    mode: Literal["manual", "qr"] = "manual"


class RecordIn(Strict):
    student_id: uuid.UUID
    status: AttendanceStatus
    note: str | None = Field(None, max_length=300)


class RecordsUpdate(Strict):
    records: list[RecordIn] = Field(min_length=1, max_length=500)
    reason: str | None = Field(None, min_length=3, max_length=500)


class CloseRequest(Strict):
    mark_unmarked_absent: bool = True


class CorrectionRequest(Strict):
    status: AttendanceStatus
    reason: str = Field(min_length=3, max_length=500)


class RecordOut(BaseModel):
    id: uuid.UUID
    status: AttendanceStatus
    source: AttendanceSource
    note: str | None
    marked_at: datetime
    marked_by_name: str | None
    revision: int


class CorrectionOut(BaseModel):
    id: uuid.UUID
    student_id: uuid.UUID
    student_name: str
    from_status: AttendanceStatus
    to_status: AttendanceStatus
    reason: str
    corrected_by_name: str | None
    created_at: datetime


class RosterEntry(BaseModel):
    student_id: uuid.UUID
    full_name: str
    admission_number: str
    roll_number: int | None
    record: RecordOut | None
    on_leave: LeaveCategory | None


class AttendanceCounts(BaseModel):
    total: int
    marked: int
    present: int
    absent: int
    late: int
    excused: int


class SessionOut(BaseModel):
    id: uuid.UUID
    academic_year_id: uuid.UUID
    section_id: uuid.UUID
    section_label: str
    session_date: date
    period_id: uuid.UUID | None
    period_name: str | None
    subject_id: uuid.UUID | None
    subject_name: str | None
    mode: Literal["manual", "qr"]
    status: Literal["open", "closed"]
    opened_at: datetime
    opened_by_name: str | None
    closed_at: datetime | None
    qr_expires_at: datetime | None
    counts: AttendanceCounts


class SessionDetail(SessionOut):
    roster: list[RosterEntry]
    corrections: list[CorrectionOut]
    can_edit: bool


class QrToken(BaseModel):
    token: str
    rotates_in: int
    expires_at: datetime
    session_status: Literal["open", "closed"]


class QrCheckIn(Strict):
    token: str = Field(min_length=10, max_length=200)


class QrCheckInResult(BaseModel):
    status: Literal["recorded", "already_recorded"]
    attendance_status: AttendanceStatus
    section_label: str
    session_date: date
    period_name: str | None
    recorded_at: datetime


class StudentAttendanceDay(BaseModel):
    session_id: uuid.UUID
    session_date: date
    period_name: str | None
    subject_name: str | None
    status: AttendanceStatus
    source: AttendanceSource
    note: str | None


class AttendanceSummary(BaseModel):
    present: int
    absent: int
    late: int
    excused: int
    total: int
    percent: float | None


class StudentAttendance(BaseModel):
    student_id: uuid.UUID
    full_name: str
    admission_number: str
    section_label: str | None
    summary: AttendanceSummary
    days: list[StudentAttendanceDay]


class SectionSummaryRow(BaseModel):
    student_id: uuid.UUID
    full_name: str
    admission_number: str
    roll_number: int | None
    summary: AttendanceSummary
    below_threshold: bool


class SectionSummary(BaseModel):
    section_id: uuid.UUID
    section_label: str
    date_from: date
    date_to: date
    sessions: int
    threshold: int
    rows: list[SectionSummaryRow]


class OverviewRow(BaseModel):
    section_id: uuid.UUID
    section_label: str
    student_count: int
    session_id: uuid.UUID | None
    session_status: Literal["open", "closed"] | None
    counts: AttendanceCounts | None


class AttendanceOverview(BaseModel):
    date: date
    is_working_day: bool
    closure: str | None
    rows: list[OverviewRow]


# ---- H. leave --------------------------------------------------------------------------------


class LeaveCreate(Strict):
    kind: Literal["student", "staff"]
    student_id: uuid.UUID | None = None
    staff_membership_id: uuid.UUID | None = None
    category: LeaveCategory
    starts_on: date
    ends_on: date
    reason: str = Field(min_length=3, max_length=1000)

    @model_validator(mode="after")
    def _shape(self) -> "LeaveCreate":
        if self.ends_on < self.starts_on:
            raise ValueError("The leave must end on or after it starts.")
        if (self.ends_on - self.starts_on).days > 180:
            raise ValueError("A single leave request can't be longer than 180 days.")
        if self.kind == "student" and self.student_id is None:
            raise ValueError("Choose the student this leave is for.")
        if self.kind == "student" and self.staff_membership_id is not None:
            raise ValueError("A student leave can't name a staff member.")
        if self.kind == "staff" and self.student_id is not None:
            raise ValueError("A staff leave can't name a student.")
        return self


class LeaveDecision(Strict):
    decision: Literal["approve", "reject"]
    note: str | None = Field(None, max_length=500)

    @model_validator(mode="after")
    def _note(self) -> "LeaveDecision":
        if self.decision == "reject" and not (self.note and len(self.note.strip()) >= 3):
            raise ValueError("Give a short reason when rejecting a leave request.")
        return self


class LeaveOut(BaseModel):
    id: uuid.UUID
    kind: Literal["student", "staff"]
    student_id: uuid.UUID | None
    staff_membership_id: uuid.UUID | None
    subject_name: str
    section_label: str | None
    category: LeaveCategory
    starts_on: date
    ends_on: date
    days: int
    reason: str
    status: LeaveStatus
    requested_by_name: str | None
    requested_at: datetime
    decided_by_name: str | None
    decided_at: datetime | None
    decision_note: str | None
    can_decide: bool
    can_cancel: bool


# ---- I. dashboards -------------------------------------------------------------------------


class NamedCount(BaseModel):
    id: uuid.UUID
    label: str
    detail: str | None = None


class SetupItem(BaseModel):
    id: str
    label: str
    done: bool
    href: str


class AdminDashboard(BaseModel):
    today: date
    is_working_day: bool
    closure: str | None
    active_year: YearOut | None
    students_active: int
    students_unenrolled: int
    staff_active: int
    sections: int
    attendance: AttendanceCounts
    sections_marked: int
    sections_unmarked: list[NamedCount]
    absentees: list[NamedCount]
    pending_student_leave: int
    pending_staff_leave: int
    pending_guardian_links: int
    staff_on_leave_today: list[NamedCount]
    upcoming_events: list[CalendarEventOut]
    setup_checklist: list[SetupItem]


class TeacherPeriod(BaseModel):
    slot: SlotOut
    session_id: uuid.UUID | None
    session_status: Literal["open", "closed"] | None


class TeacherSectionToday(BaseModel):
    section_id: uuid.UUID
    label: str
    is_class_teacher: bool
    student_count: int
    session_id: uuid.UUID | None
    session_status: Literal["open", "closed"] | None
    counts: AttendanceCounts | None


class TeacherDashboard(BaseModel):
    today: date
    is_working_day: bool
    closure: str | None
    attendance_mode: Literal["daily", "period"]
    periods_today: list[TeacherPeriod]
    sections: list[TeacherSectionToday]
    pending_leave_approvals: int
    my_leave: list[LeaveOut]
    upcoming_events: list[CalendarEventOut]


class StudentDashboard(BaseModel):
    today: date
    is_working_day: bool
    closure: str | None
    full_name: str
    admission_number: str
    section_label: str | None
    timetable_today: list[SlotOut]
    today_status: AttendanceStatus | None
    attendance: AttendanceSummary
    recent: list[StudentAttendanceDay]
    upcoming_events: list[CalendarEventOut]


class ChildSummary(BaseModel):
    student_id: uuid.UUID
    full_name: str
    admission_number: str
    section_label: str | None
    today_status: AttendanceStatus | None
    attendance: AttendanceSummary
    pending_leave: int
    recent_absences: list[StudentAttendanceDay]


class ParentDashboard(BaseModel):
    today: date
    is_working_day: bool
    closure: str | None
    children: list[ChildSummary]
    upcoming_events: list[CalendarEventOut]


def slugify(value: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", value.lower()).strip("-")[:60] or "export"


class Report(BaseModel):
    """A tabular report: rendered as a printable page or downloaded as CSV."""

    kind: str
    title: str
    subtitle: str | None
    school_name: str
    generated_at: datetime
    columns: list[str]
    rows: list[list[str | int | float | None]]
    notes: list[str] = []
