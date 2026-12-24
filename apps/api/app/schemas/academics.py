"""M3 academic API contracts: assignments, examinations, marks, grading, report cards,
analytics and notifications. Request bodies are `Strict`. Mirrored in
packages/types/src/academics.ts (scripts/gen_ops_types.py)."""

import uuid
from datetime import date, datetime, time
from decimal import Decimal
from typing import Annotated, Literal

from pydantic import (
    BaseModel,
    Field,
    PlainSerializer,
    WithJsonSchema,
    field_validator,
    model_validator,
)

from app.schemas.common import Strict
from app.schemas.ops import NAME

ResultRule = Literal["all_subjects", "overall", "none"]
FileGroup = Literal["pdf", "image", "document", "text"]
AssignmentStatus = Literal["draft", "published", "closed"]
ReleaseMode = Literal["on_review", "together"]
WorkStatus = Literal["not_started", "draft", "submitted", "returned", "reviewed"]
ExamStatus = Literal["draft", "published", "cancelled"]
SittingStatus = Literal["active", "cancelled"]
MarksStatus = Literal["draft", "submitted", "under_review", "approved", "published", "reopened"]
MarkStatus = Literal["scored", "absent", "exempt"]
ResultMarkStatus = Literal["scored", "absent", "exempt", "missing"]
PassResult = Literal["pass", "fail"]
RunStatus = Literal["draft", "in_review", "published", "superseded", "discarded"]
AgendaKind = Literal["assignment", "exam", "invigilation", "holiday", "vacation", "event"]
JobStatus = Literal["queued", "running", "done", "failed"]

# Exact decimals inside the API, ordinary numbers in JSON.
Num = Annotated[
    Decimal,
    PlainSerializer(float, return_type=float, when_used="json"),
    WithJsonSchema({"type": "number"}),
]
MarkValue = Annotated[Num, Field(ge=0, le=1000, decimal_places=2)]
PercentValue = Annotated[Num, Field(ge=0, le=100, decimal_places=2)]
LongText = Annotated[str, Field(max_length=8000)]
Reason = Annotated[str, Field(min_length=3, max_length=500)]


# ---- settings and grading ----------------------------------------------------------------------


class AcademicSettingsOut(BaseModel):
    approval_required: bool
    result_rule: ResultRule
    overall_pass_percent: Num | None
    absent_counts_as_zero: bool
    show_rank: bool
    show_attendance: bool
    show_remarks: bool
    parents_see_feedback: bool
    max_file_mb: int
    allowed_file_types: list[FileGroup]
    support_below_percent: Num | None
    signatory_name: str | None
    signatory_title: str | None
    report_footer: str | None
    accent_color: str
    has_logo: bool
    updated_at: datetime


class AcademicSettingsUpdate(Strict):
    approval_required: bool | None = None
    result_rule: ResultRule | None = None
    overall_pass_percent: PercentValue | None = None
    absent_counts_as_zero: bool | None = None
    show_rank: bool | None = None
    show_attendance: bool | None = None
    show_remarks: bool | None = None
    parents_see_feedback: bool | None = None
    max_file_mb: int | None = Field(None, ge=1, le=5)
    allowed_file_types: list[FileGroup] | None = Field(None, min_length=1, max_length=4)
    support_below_percent: PercentValue | None = None
    signatory_name: str | None = Field(None, max_length=120, pattern=r"^[^\x00-\x1f<>]*$")
    signatory_title: str | None = Field(None, max_length=80, pattern=r"^[^\x00-\x1f<>]*$")
    report_footer: str | None = Field(None, max_length=300, pattern=r"^[^\x00-\x1f<>]*$")
    accent_color: str | None = Field(None, pattern=r"^#[0-9a-fA-F]{6}$")


class LogoUpload(Strict):
    content_base64: str = Field(min_length=20, max_length=360_000)


class GradeBand(Strict):
    label: str = Field(min_length=1, max_length=20, pattern=NAME)
    min_percent: PercentValue
    description: str | None = Field(None, max_length=80)
    is_pass: bool | None = None


class GradingSchemeSet(Strict):
    """Replaces the scheme in force for the year, or for one subject of that year."""

    academic_year_id: uuid.UUID | None = None
    subject_id: uuid.UUID | None = None
    name: str = Field(min_length=2, max_length=80, pattern=NAME)
    bands: list[GradeBand] = Field(min_length=1, max_length=20)

    @model_validator(mode="after")
    def _bands(self) -> "GradingSchemeSet":
        limits = [b.min_percent for b in self.bands]
        if len(set(limits)) != len(limits):
            raise ValueError("Two grades start at the same percentage.")
        if min(limits) != 0:
            raise ValueError("The lowest grade must start at 0%, so every mark has a grade.")
        labels = [b.label.casefold() for b in self.bands]
        if len(set(labels)) != len(labels):
            raise ValueError("Two grades have the same name.")
        self.bands = sorted(self.bands, key=lambda b: b.min_percent, reverse=True)
        return self


class GradingSchemeOut(BaseModel):
    id: uuid.UUID
    academic_year_id: uuid.UUID
    subject_id: uuid.UUID | None
    subject_name: str | None
    name: str
    bands: list[GradeBand]
    status: Literal["active", "archived"]
    created_at: datetime


# ---- files and assignments ---------------------------------------------------------------------


class FileUpload(Strict):
    file_name: str = Field(min_length=1, max_length=200)
    content_base64: str = Field(min_length=1, max_length=7_200_000)


class FileOut(BaseModel):
    id: uuid.UUID
    file_name: str
    content_type: str
    byte_size: int
    created_at: datetime


class TeachingOption(BaseModel):
    """A section and subject the caller may set work for."""

    section_id: uuid.UUID
    section_label: str
    subject_id: uuid.UUID
    subject_name: str


class HomeworkCreate(Strict):
    section_id: uuid.UUID
    subject_id: uuid.UUID
    title: str = Field(min_length=2, max_length=160, pattern=NAME)
    instructions: LongText = ""
    issued_on: date | None = None
    due_at: datetime
    max_marks: MarkValue | None = None
    allow_late: bool = False
    late_until: datetime | None = None
    allow_resubmission: bool = True
    accepts_text: bool = True
    accepts_files: bool = True
    max_files: int = Field(3, ge=1, le=5)
    release_mode: ReleaseMode = "on_review"


class HomeworkUpdate(Strict):
    title: str | None = Field(None, min_length=2, max_length=160, pattern=NAME)
    instructions: LongText | None = None
    issued_on: date | None = None
    due_at: datetime | None = None
    max_marks: MarkValue | None = None
    allow_late: bool | None = None
    late_until: datetime | None = None
    allow_resubmission: bool | None = None
    accepts_text: bool | None = None
    accepts_files: bool | None = None
    max_files: int | None = Field(None, ge=1, le=5)
    release_mode: ReleaseMode | None = None


class HomeworkStats(BaseModel):
    students: int
    submitted: int  # handed in at least once (submitted, returned or reviewed)
    late: int
    to_review: int
    returned: int
    reviewed: int


class HomeworkOut(BaseModel):
    id: uuid.UUID
    academic_year_id: uuid.UUID
    section_id: uuid.UUID
    section_label: str
    subject_id: uuid.UUID
    subject_name: str
    title: str
    instructions: str
    issued_on: date
    due_at: datetime
    max_marks: Num | None
    allow_late: bool
    late_until: datetime | None
    allow_resubmission: bool
    accepts_text: bool
    accepts_files: bool
    max_files: int
    release_mode: ReleaseMode
    released_at: datetime | None
    status: AssignmentStatus
    published_at: datetime | None
    closed_at: datetime | None
    created_by_name: str | None
    files: list[FileOut]
    stats: HomeworkStats
    can_manage: bool


class SubmissionRow(BaseModel):
    student_id: uuid.UUID
    full_name: str
    roll_number: int | None
    submission_id: uuid.UUID | None
    status: WorkStatus
    is_late: bool
    attempt: int
    submitted_at: datetime | None
    marks: Num | None
    released: bool


class SubmissionEventOut(BaseModel):
    event: Literal["submitted", "returned", "reviewed", "released"]
    attempt: int
    body: str | None
    file_names: list[str]
    marks: Num | None
    feedback: str | None
    actor_name: str | None
    created_at: datetime


class SubmissionDetail(BaseModel):
    id: uuid.UUID
    assignment: HomeworkOut
    student_id: uuid.UUID
    full_name: str
    status: WorkStatus
    body: str
    attempt: int
    is_late: bool
    submitted_at: datetime | None
    marks: Num | None
    feedback: str | None
    released: bool
    files: list[FileOut]
    history: list[SubmissionEventOut]


class ReviewInput(Strict):
    action: Literal["review", "return"]
    attempt: int = Field(ge=1)  # the hand-in the teacher is looking at
    marks: MarkValue | None = None
    feedback: LongText | None = None


class SubmissionSave(Strict):
    body: LongText


class StudentWork(BaseModel):
    """What a student (or a verified guardian) may see about the student's own work."""

    status: WorkStatus
    is_late: bool
    attempt: int
    submitted_at: datetime | None
    marks: Num | None
    feedback: str | None
    reviewed_at: datetime | None
    body: str | None  # None for guardians
    files: list[FileOut]
    can_edit: bool
    can_submit: bool
    can_withdraw: bool


class StudentAssignment(BaseModel):
    id: uuid.UUID
    subject_id: uuid.UUID
    subject_name: str
    section_label: str
    teacher_name: str | None
    title: str
    instructions: str
    issued_on: date
    due_at: datetime
    max_marks: Num | None
    allow_late: bool
    late_until: datetime | None
    accepts_text: bool
    accepts_files: bool
    max_files: int
    status: AssignmentStatus
    overdue: bool
    files: list[FileOut]
    work: StudentWork


class UploadLimits(BaseModel):
    max_file_mb: int
    allowed_file_types: list[FileGroup]


# ---- examinations ------------------------------------------------------------------------------


class ExamTypeInput(Strict):
    name: str = Field(min_length=2, max_length=60, pattern=NAME)
    description: str | None = Field(None, max_length=200)
    sort_order: int = Field(0, ge=0, le=1000)


class ExamTypeUpdate(Strict):
    name: str | None = Field(None, min_length=2, max_length=60, pattern=NAME)
    description: str | None = Field(None, max_length=200)
    sort_order: int | None = Field(None, ge=0, le=1000)
    status: Literal["active", "inactive"] | None = None


class ExamTypeOut(BaseModel):
    id: uuid.UUID
    name: str
    description: str | None
    sort_order: int
    status: Literal["active", "inactive"]


class ExamCreate(Strict):
    name: str = Field(min_length=2, max_length=120, pattern=NAME)
    exam_type_id: uuid.UUID
    academic_year_id: uuid.UUID | None = None
    term_id: uuid.UUID | None = None
    starts_on: date
    ends_on: date
    instructions: LongText | None = None


class ExamUpdate(Strict):
    name: str | None = Field(None, min_length=2, max_length=120, pattern=NAME)
    exam_type_id: uuid.UUID | None = None
    term_id: uuid.UUID | None = None
    starts_on: date | None = None
    ends_on: date | None = None
    instructions: LongText | None = None


class ExamOut(BaseModel):
    id: uuid.UUID
    academic_year_id: uuid.UUID
    term_id: uuid.UUID | None
    term_name: str | None
    exam_type_id: uuid.UUID
    exam_type_name: str
    name: str
    starts_on: date
    ends_on: date
    instructions: str | None
    status: ExamStatus
    schedule_version: int
    published_at: datetime | None
    cancelled_reason: str | None
    papers: int
    sittings: int
    marks_progress: dict[str, int]  # number of registers by marks status
    published_sections: int


class PapersAdd(Strict):
    class_id: uuid.UUID
    subject_ids: list[uuid.UUID] = Field(min_length=1, max_length=40)
    section_ids: list[uuid.UUID] | None = Field(None, min_length=1, max_length=40)
    max_marks: MarkValue
    pass_marks: MarkValue | None = None

    @model_validator(mode="after")
    def _range(self) -> "PapersAdd":
        if self.max_marks <= 0:
            raise ValueError("The maximum marks must be more than zero.")
        if self.pass_marks is not None and self.pass_marks > self.max_marks:
            raise ValueError("The pass marks can't be more than the maximum marks.")
        return self


class PaperUpdate(Strict):
    max_marks: MarkValue | None = None
    pass_marks: MarkValue | None = None
    syllabus: LongText | None = None


class SittingOut(BaseModel):
    id: uuid.UUID
    paper_id: uuid.UUID
    section_id: uuid.UUID
    section_label: str
    held_on: date | None
    starts_at: time | None
    ends_at: time | None
    room_id: uuid.UUID | None
    room_name: str | None
    invigilator_membership_id: uuid.UUID | None
    invigilator_name: str | None
    status: SittingStatus
    marks_status: MarksStatus
    teacher_name: str | None


class PaperOut(BaseModel):
    id: uuid.UUID
    class_id: uuid.UUID
    class_name: str
    subject_id: uuid.UUID
    subject_name: str
    max_marks: Num
    pass_marks: Num | None
    syllabus: str | None
    sittings: list[SittingOut]


class ScheduleChangeOut(BaseModel):
    id: uuid.UUID
    schedule_version: int
    summary: str
    reason: str
    actor_name: str | None
    created_at: datetime


class SectionResultStatus(BaseModel):
    section_id: uuid.UUID
    section_label: str
    registers: int
    approved: int
    published_version: int | None
    published_at: datetime | None
    ready: bool


class ExamDetail(BaseModel):
    exam: ExamOut
    papers: list[PaperOut]
    changes: list[ScheduleChangeOut]
    results: list[SectionResultStatus]


class SittingChange(Strict):
    sitting_id: uuid.UUID
    held_on: date | None = None
    starts_at: time | None = None
    ends_at: time | None = None
    room_id: uuid.UUID | None = None
    invigilator_membership_id: uuid.UUID | None = None
    status: SittingStatus = "active"

    @model_validator(mode="after")
    def _times(self) -> "SittingChange":
        given = [v is not None for v in (self.held_on, self.starts_at, self.ends_at)]
        if any(given) and not all(given):
            raise ValueError("Enter the date, start time and end time together.")
        if self.starts_at and self.ends_at and self.ends_at <= self.starts_at:
            raise ValueError("The paper must end after it starts.")
        return self


class ScheduleUpdate(Strict):
    """Each change states the sitting's complete new slot. Applied together or not at all, so
    two papers can swap places."""

    changes: list[SittingChange] = Field(min_length=1, max_length=300)
    reason: str | None = Field(None, max_length=500)


class SessionTime(Strict):
    starts_at: time
    ends_at: time

    @model_validator(mode="after")
    def _order(self) -> "SessionTime":
        if self.ends_at <= self.starts_at:
            raise ValueError("A session must end after it starts.")
        return self


class ScheduleGenerate(Strict):
    """Places every paper that has no date yet on the exam's working days."""

    sessions: list[SessionTime] = Field(min_length=1, max_length=4)
    papers_per_day: int = Field(1, ge=1, le=4)
    assign_rooms: bool = True
    assign_invigilators: bool = True


class ReasonInput(Strict):
    reason: Reason


class ExamSlot(BaseModel):
    """One line of an exam timetable as students, guardians and teachers see it."""

    sitting_id: uuid.UUID
    exam_id: uuid.UUID
    exam_name: str
    exam_type_name: str
    section_id: uuid.UUID
    section_label: str
    subject_name: str
    held_on: date | None
    starts_at: time | None
    ends_at: time | None
    room_name: str | None
    max_marks: Num
    syllabus: str | None
    instructions: str | None
    role: Literal["student", "subject_teacher", "invigilator"]


# ---- marks -------------------------------------------------------------------------------------


class RegisterOut(BaseModel):
    """A marks register: one section's paper."""

    sitting_id: uuid.UUID
    exam_id: uuid.UUID
    exam_name: str
    section_id: uuid.UUID
    section_label: str
    subject_id: uuid.UUID
    subject_name: str
    teacher_name: str | None
    held_on: date | None
    max_marks: Num
    pass_marks: Num | None
    marks_status: MarksStatus
    students: int
    entered: int
    submitted_at: datetime | None
    can_enter: bool
    can_review: bool


class MarkRow(BaseModel):
    student_id: uuid.UUID
    full_name: str
    admission_number: str
    roll_number: int | None
    status: MarkStatus | None
    marks: Num | None
    remark: str | None
    revision: int


class MarkHistoryOut(BaseModel):
    event: Literal["mark", "workflow"]
    student_name: str | None
    from_status: str | None
    to_status: str | None
    from_marks: Num | None
    to_marks: Num | None
    reason: str | None
    actor_name: str | None
    actor_role: str | None
    created_at: datetime


class RegisterSummary(BaseModel):
    scored: int
    absent: int
    exempt: int
    average_percent: Num | None
    highest: Num | None
    lowest: Num | None
    below_pass: int | None


class RegisterDetail(BaseModel):
    info: RegisterOut
    rows: list[MarkRow]
    summary: RegisterSummary
    history: list[MarkHistoryOut]


class MarkEntry(Strict):
    student_id: uuid.UUID
    status: MarkStatus
    marks: MarkValue | None = None
    remark: str | None = Field(None, max_length=300)
    revision: int = Field(0, ge=0)  # 0 = no mark was recorded when the form was opened

    @model_validator(mode="after")
    def _marks(self) -> "MarkEntry":
        if self.status == "scored" and self.marks is None:
            raise ValueError("Enter the marks, or choose absent or exempt.")
        if self.status != "scored" and self.marks is not None:
            raise ValueError("An absent or exempt student has no marks.")
        return self


class MarksSave(Strict):
    entries: list[MarkEntry] = Field(min_length=1, max_length=300)
    reason: str | None = Field(None, max_length=500)  # required while a register is reopened

    @field_validator("entries")
    @classmethod
    def _once(cls, v: list[MarkEntry]) -> list[MarkEntry]:
        if len({e.student_id for e in v}) != len(v):
            raise ValueError("A student is listed twice.")
        return v


class RegisterReview(Strict):
    action: Literal["start_review", "approve", "reopen"]
    reason: str | None = Field(None, max_length=500)


# ---- results -----------------------------------------------------------------------------------


class ResultsPublish(Strict):
    section_ids: list[uuid.UUID] = Field(min_length=1, max_length=60)
    reason: str | None = Field(None, max_length=500)  # required for a corrected version


class ResultsWithdraw(Strict):
    section_id: uuid.UUID
    reason: Reason


class SubjectResult(BaseModel):
    subject_id: uuid.UUID
    subject_name: str
    max_marks: Num
    pass_marks: Num | None
    status: ResultMarkStatus
    marks: Num | None
    percent: Num | None
    grade: str | None
    grade_description: str | None
    passed: bool | None
    remark: str | None


class ResultOut(BaseModel):
    id: uuid.UUID
    exam_id: uuid.UUID
    exam_name: str
    exam_type_name: str
    academic_year_name: str
    term_name: str | None
    section_label: str
    student_id: uuid.UUID
    student_name: str
    version: int
    published_at: datetime
    superseded: bool
    subjects: list[SubjectResult]
    obtained: Num
    maximum: Num
    percent: Num | None
    grade: str | None
    result: PassResult | None
    rank: int | None


class PublicationOut(BaseModel):
    id: uuid.UUID
    version: int
    reason: str | None
    published_at: datetime
    published_by_name: str | None
    superseded_at: datetime | None
    students: int


class SectionResults(BaseModel):
    exam_id: uuid.UUID
    exam_name: str
    section_id: uuid.UUID
    section_label: str
    publications: list[PublicationOut]
    results: list[ResultOut]


# ---- report cards ------------------------------------------------------------------------------


class RunExamInput(Strict):
    exam_id: uuid.UUID
    weight: Annotated[Num, Field(gt=0, le=100, decimal_places=2)] = Decimal(100)


class RunCreate(Strict):
    section_id: uuid.UUID
    title: str = Field(min_length=2, max_length=120, pattern=NAME)
    term_id: uuid.UUID | None = None
    exams: list[RunExamInput] = Field(min_length=1, max_length=6)
    attendance_from: date | None = None
    attendance_to: date | None = None

    @model_validator(mode="after")
    def _once(self) -> "RunCreate":
        if len({e.exam_id for e in self.exams}) != len(self.exams):
            raise ValueError("An exam is listed twice.")
        if (self.attendance_from is None) != (self.attendance_to is None):
            raise ValueError("Enter both attendance dates, or neither.")
        return self


class RunOut(BaseModel):
    id: uuid.UUID
    section_id: uuid.UUID
    section_label: str
    academic_year_name: str
    term_name: str | None
    title: str
    version: int
    status: RunStatus
    exams: list[str]
    students: int
    remarks_done: int
    reason: str | None
    created_at: datetime
    published_at: datetime | None
    can_remark: bool
    can_publish: bool


class CardMark(BaseModel):
    """A subject's marks in one of the exams on the card."""

    status: ResultMarkStatus
    marks: Num | None
    max_marks: Num
    grade: str | None


class CardSubject(BaseModel):
    subject_id: uuid.UUID
    subject_name: str
    exams: list[CardMark]
    percent: Num | None
    grade: str | None
    grade_description: str | None
    passed: bool | None


class CardExam(BaseModel):
    name: str
    weight: Num
    obtained: Num
    maximum: Num
    percent: Num | None


class CardAttendance(BaseModel):
    from_date: date
    to_date: date
    present: int
    absent: int
    late: int
    excused: int
    percent: Num | None


class CardBand(BaseModel):
    label: str
    min_percent: Num
    description: str | None


class CardData(BaseModel):
    """The figures on a card, fixed when it is generated."""

    student_name: str
    admission_number: str
    roll_number: int | None
    date_of_birth: date | None
    exams: list[CardExam]
    subjects: list[CardSubject]
    obtained: Num
    maximum: Num
    percent: Num | None
    grade: str | None
    result: PassResult | None
    rank: int | None
    attendance: CardAttendance | None


class CardLayout(BaseModel):
    """School identity and options, fixed when the cards are generated."""

    school_name: str
    address: str | None
    contact: str | None
    board: str | None
    affiliation_number: str | None
    academic_year: str
    term: str | None
    section_label: str
    class_teacher: str | None
    signatory_name: str | None
    signatory_title: str | None
    footer: str | None
    accent_color: str
    logo: str | None  # data: URL
    show_remarks: bool
    show_rank: bool
    bands: list[CardBand]


class ReportCardRow(BaseModel):
    id: uuid.UUID
    student_id: uuid.UUID
    student_name: str
    roll_number: int | None
    percent: Num | None
    grade: str | None
    result: PassResult | None
    teacher_remark: str | None
    achievements: str | None
    improvements: str | None
    revision: int


class RunDetail(BaseModel):
    run: RunOut
    cards: list[ReportCardRow]
    outdated: bool  # results were corrected after these cards were generated


class ReportCardOut(BaseModel):
    id: uuid.UUID
    run_id: uuid.UUID
    title: str
    version: int
    status: RunStatus
    published_at: datetime | None
    approved_by_name: str | None
    layout: CardLayout
    data: CardData
    teacher_remark: str | None
    achievements: str | None
    improvements: str | None


class ReportCardListItem(BaseModel):
    id: uuid.UUID
    student_id: uuid.UUID
    title: str
    version: int
    academic_year: str
    term: str | None
    section_label: str
    percent: Num | None
    grade: str | None
    result: PassResult | None
    published_at: datetime


class RemarksInput(Strict):
    teacher_remark: str | None = Field(None, max_length=600)
    achievements: str | None = Field(None, max_length=600)
    improvements: str | None = Field(None, max_length=600)
    revision: int = Field(ge=1)


# ---- analytics ---------------------------------------------------------------------------------


class GradeCount(BaseModel):
    grade: str
    students: int


class SubjectStats(BaseModel):
    section_id: uuid.UUID
    section_label: str
    subject_id: uuid.UUID
    subject_name: str
    scored: int
    absent: int
    exempt: int
    average_percent: Num | None
    highest_percent: Num | None
    lowest_percent: Num | None
    passed: int
    failed: int
    grades: list[GradeCount]


class SectionStats(BaseModel):
    section_id: uuid.UUID
    section_label: str
    students: int
    average_percent: Num | None
    passed: int
    failed: int
    undecided: int
    grades: list[GradeCount]


class SupportRow(BaseModel):
    student_id: uuid.UUID
    student_name: str
    section_label: str
    percent: Num | None
    failed_subjects: list[str]


class ExamAnalytics(BaseModel):
    """Calculated from published results only."""

    exam_id: uuid.UUID
    exam_name: str
    sections: list[SectionStats]
    subjects: list[SubjectStats]
    support: list[SupportRow]
    support_below_percent: Num | None
    publication: list[SectionResultStatus]


class TrendPoint(BaseModel):
    exam_id: uuid.UUID
    exam_name: str
    term_name: str | None
    starts_on: date
    section_id: uuid.UUID
    section_label: str
    students: int
    average_percent: Num | None
    passed: int
    failed: int


class AssignmentCompletion(BaseModel):
    assignment_id: uuid.UUID
    title: str
    section_label: str
    subject_name: str
    due_at: datetime
    students: int
    submitted: int
    reviewed: int


class TeacherAnalytics(BaseModel):
    pending_marks: list[RegisterOut]
    to_review: int
    assignments: list[AssignmentCompletion]


class ExamHistoryItem(BaseModel):
    exam_id: uuid.UUID
    exam_name: str
    term_name: str | None
    academic_year_name: str
    starts_on: date
    percent: Num | None
    grade: str | None
    result: PassResult | None


class SubjectTrend(BaseModel):
    subject_id: uuid.UUID
    subject_name: str
    points: list[ExamHistoryItem]


class FeedbackItem(BaseModel):
    assignment_id: uuid.UUID
    title: str
    subject_name: str
    marks: Num | None
    max_marks: Num | None
    feedback: str | None
    reviewed_at: datetime


class StudentProgress(BaseModel):
    """One student's own published record. Never contains other students' figures."""

    student_id: uuid.UUID
    student_name: str
    section_label: str | None
    exams: list[ExamHistoryItem]
    subjects: list[SubjectTrend]
    assignments_set: int
    assignments_submitted: int
    assignments_overdue: int
    feedback: list[FeedbackItem]


# ---- agenda, notifications, jobs ---------------------------------------------------------------


class AgendaItem(BaseModel):
    """The school calendar together with the viewer's own academic dates."""

    kind: AgendaKind
    title: str
    detail: str | None
    starts_on: date
    ends_on: date
    starts_at: time | None
    ends_at: time | None
    link: str | None


class NotificationOut(BaseModel):
    id: uuid.UUID
    kind: str
    title: str
    body: str
    link: str | None
    read: bool
    created_at: datetime


class NotificationList(BaseModel):
    unread: int
    items: list[NotificationOut]


class JobOut(BaseModel):
    id: uuid.UUID
    kind: str
    status: JobStatus
    attempts: int
    max_attempts: int
    run_at: datetime
    last_error: str | None
    finished_at: datetime | None


class JobsHealth(BaseModel):
    waiting: int
    scheduled: int
    failed: int
    worker_seen_at: datetime | None  # when a worker last looked for work
    overdue_minutes: int  # how long the oldest due job has waited; above 5 the worker is down
    problems: list[JobOut]
