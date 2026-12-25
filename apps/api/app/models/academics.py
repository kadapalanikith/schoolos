"""M3 academic experience (migration 0006). Every table is tenant-owned and protected by FORCE
row-level security. Schedule conflicts, the marks workflow, locked registers and the
immutability of published results are enforced by the database (exclusion constraints and
triggers in the migration); the API adds helpful messages on top."""

import uuid
from datetime import date, datetime, time
from decimal import Decimal
from typing import Annotated, Any

from sqlalchemy import ARRAY, DateTime, ForeignKey, LargeBinary, Numeric, String, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TenantScopedMixin, TimestampMixin

Moment = Annotated[datetime, mapped_column(DateTime(timezone=True))]
Created = Annotated[datetime, mapped_column(DateTime(timezone=True), server_default=func.now())]
Marks = Annotated[Decimal, mapped_column(Numeric(6, 2))]
Percent = Annotated[Decimal, mapped_column(Numeric(5, 2))]
Total = Annotated[Decimal, mapped_column(Numeric(8, 2))]
Json = Annotated[dict[str, Any], mapped_column(JSONB)]
JsonList = Annotated[list[dict[str, Any]], mapped_column(JSONB)]


class AcademicSettings(TimestampMixin, Base):
    """One row per school, created with defaults on first use."""

    __tablename__ = "academic_settings"

    school_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("schools.id"), primary_key=True)
    approval_required: Mapped[bool]
    result_rule: Mapped[str]  # all_subjects | overall | none
    overall_pass_percent: Mapped[Percent | None]
    absent_counts_as_zero: Mapped[bool]
    show_rank: Mapped[bool]
    show_attendance: Mapped[bool]
    show_remarks: Mapped[bool]
    parents_see_feedback: Mapped[bool]
    max_file_mb: Mapped[int]
    allowed_file_types: Mapped[list[str]] = mapped_column(ARRAY(String(10)))
    support_below_percent: Mapped[Percent | None]
    signatory_name: Mapped[str | None]
    signatory_title: Mapped[str | None]
    report_footer: Mapped[str | None]
    accent_color: Mapped[str]
    logo: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    logo_type: Mapped[str | None]
    updated_by: Mapped[uuid.UUID | None]


class GradingScheme(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    """subject_id NULL = the scheme for the whole year; otherwise an override for a subject.
    A change archives the old scheme and adds a new one."""

    __tablename__ = "grading_schemes"

    academic_year_id: Mapped[uuid.UUID]
    subject_id: Mapped[uuid.UUID | None]
    name: Mapped[str]
    bands: Mapped[JsonList]
    status: Mapped[str] = mapped_column(default="active")
    created_by: Mapped[uuid.UUID | None]


class Assignment(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "assignments"

    academic_year_id: Mapped[uuid.UUID]
    section_id: Mapped[uuid.UUID]
    subject_id: Mapped[uuid.UUID]
    title: Mapped[str]
    instructions: Mapped[str] = mapped_column(default="")
    issued_on: Mapped[date]
    due_at: Mapped[Moment]
    max_marks: Mapped[Marks | None]
    allow_late: Mapped[bool] = mapped_column(default=False)
    late_until: Mapped[Moment | None]
    allow_resubmission: Mapped[bool] = mapped_column(default=True)
    accepts_text: Mapped[bool] = mapped_column(default=True)
    accepts_files: Mapped[bool] = mapped_column(default=True)
    max_files: Mapped[int] = mapped_column(default=3)
    release_mode: Mapped[str] = mapped_column(default="on_review")  # on_review | together
    released_at: Mapped[Moment | None]
    status: Mapped[str] = mapped_column(default="draft")  # draft | published | closed
    published_at: Mapped[Moment | None]
    closed_at: Mapped[Moment | None]
    created_by_user_id: Mapped[uuid.UUID]
    created_by_membership_id: Mapped[uuid.UUID | None]


class Submission(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    """One per student per assignment; every hand-in and review is kept in SubmissionEvent."""

    __tablename__ = "submissions"

    assignment_id: Mapped[uuid.UUID]
    student_id: Mapped[uuid.UUID]
    status: Mapped[str] = mapped_column(default="draft")  # draft|submitted|returned|reviewed
    body: Mapped[str] = mapped_column(default="")
    attempt: Mapped[int] = mapped_column(default=1)
    is_late: Mapped[bool] = mapped_column(default=False)
    submitted_at: Mapped[Moment | None]
    marks: Mapped[Marks | None]
    feedback: Mapped[str | None]
    reviewed_by_user_id: Mapped[uuid.UUID | None]
    reviewed_at: Mapped[Moment | None]
    released_at: Mapped[Moment | None]


class SubmissionEvent(IdMixin, TenantScopedMixin, Base):
    __tablename__ = "submission_events"

    submission_id: Mapped[uuid.UUID]
    event: Mapped[str]
    attempt: Mapped[int]
    body: Mapped[str | None]
    files: Mapped[JsonList] = mapped_column(default=list)
    marks: Mapped[Marks | None]
    feedback: Mapped[str | None]
    actor_user_id: Mapped[uuid.UUID | None]
    created_at: Mapped[Created]


class AcademicFile(IdMixin, TenantScopedMixin, Base):
    __tablename__ = "academic_files"

    assignment_id: Mapped[uuid.UUID | None]
    submission_id: Mapped[uuid.UUID | None]
    file_name: Mapped[str]
    content_type: Mapped[str]
    byte_size: Mapped[int]
    sha256: Mapped[str]
    data: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    stored_object_id: Mapped[uuid.UUID | None] = mapped_column(default=None)
    scan_status: Mapped[str] = mapped_column(default="clean")
    uploaded_by: Mapped[uuid.UUID]
    created_at: Mapped[Created]


class ExamType(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "exam_types"

    name: Mapped[str]
    description: Mapped[str | None]
    sort_order: Mapped[int] = mapped_column(default=0)
    status: Mapped[str] = mapped_column(default="active")


class Exam(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "exams"

    academic_year_id: Mapped[uuid.UUID]
    term_id: Mapped[uuid.UUID | None]
    exam_type_id: Mapped[uuid.UUID]
    name: Mapped[str]
    starts_on: Mapped[date]
    ends_on: Mapped[date]
    instructions: Mapped[str | None]
    status: Mapped[str] = mapped_column(default="draft")  # draft | published | cancelled
    schedule_version: Mapped[int] = mapped_column(default=0)
    published_at: Mapped[Moment | None]
    published_by: Mapped[uuid.UUID | None]
    cancelled_reason: Mapped[str | None]
    created_by: Mapped[uuid.UUID | None]


class ExamPaper(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    """A subject examined for a class; its sittings are the sections that write it."""

    __tablename__ = "exam_papers"

    academic_year_id: Mapped[uuid.UUID]
    exam_id: Mapped[uuid.UUID]
    class_id: Mapped[uuid.UUID]
    subject_id: Mapped[uuid.UUID]
    max_marks: Mapped[Marks]
    pass_marks: Mapped[Marks | None]
    syllabus: Mapped[str | None]


class ExamSitting(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    """One section writing one paper, and the marks register for it. No two active sittings
    share a section, room or invigilator at the same time (exclusion constraints)."""

    __tablename__ = "exam_sittings"

    academic_year_id: Mapped[uuid.UUID]
    exam_id: Mapped[uuid.UUID]
    paper_id: Mapped[uuid.UUID]
    class_id: Mapped[uuid.UUID]
    section_id: Mapped[uuid.UUID]
    held_on: Mapped[date | None]
    starts_at: Mapped[time | None]
    ends_at: Mapped[time | None]
    room_id: Mapped[uuid.UUID | None]
    invigilator_membership_id: Mapped[uuid.UUID | None]
    invigilator_role: Mapped[str] = mapped_column(default="teacher")
    status: Mapped[str] = mapped_column(default="active")  # active | cancelled
    # draft → submitted → under_review → approved → published, with reopened as the way back
    marks_status: Mapped[str] = mapped_column(default="draft")
    submitted_by: Mapped[uuid.UUID | None]
    submitted_at: Mapped[Moment | None]
    approved_by: Mapped[uuid.UUID | None]
    approved_at: Mapped[Moment | None]


class ExamScheduleChange(IdMixin, TenantScopedMixin, Base):
    """Append-only: what changed after the schedule was published, and why."""

    __tablename__ = "exam_schedule_changes"

    exam_id: Mapped[uuid.UUID]
    sitting_id: Mapped[uuid.UUID | None]
    schedule_version: Mapped[int]
    before: Mapped[Json | None]
    after: Mapped[Json | None]
    reason: Mapped[str]
    actor_user_id: Mapped[uuid.UUID]
    created_at: Mapped[Created]


class ExamMark(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    """Absent and exempt are statuses, never a zero."""

    __tablename__ = "exam_marks"

    sitting_id: Mapped[uuid.UUID]
    paper_id: Mapped[uuid.UUID]
    student_id: Mapped[uuid.UUID]
    status: Mapped[str]  # scored | absent | exempt
    marks: Mapped[Marks | None]
    remark: Mapped[str | None]
    revision: Mapped[int] = mapped_column(default=1)
    entered_by: Mapped[uuid.UUID]


class MarksHistory(IdMixin, TenantScopedMixin, Base):
    """Append-only: every mark change and every workflow step."""

    __tablename__ = "marks_history"

    sitting_id: Mapped[uuid.UUID]
    student_id: Mapped[uuid.UUID | None]
    event: Mapped[str]  # mark | workflow
    from_status: Mapped[str | None]
    to_status: Mapped[str | None]
    from_marks: Mapped[Marks | None]
    to_marks: Mapped[Marks | None]
    reason: Mapped[str | None]
    actor_user_id: Mapped[uuid.UUID]
    actor_role: Mapped[str | None]
    created_at: Mapped[Created]


class ResultPublication(IdMixin, TenantScopedMixin, Base):
    """A section's published results for an exam, with the rules they were calculated under.
    Immutable: a correction is a new version that supersedes this one."""

    __tablename__ = "result_publications"

    exam_id: Mapped[uuid.UUID]
    section_id: Mapped[uuid.UUID]
    version: Mapped[int]
    rules: Mapped[Json]
    reason: Mapped[str | None]
    published_by: Mapped[uuid.UUID]
    published_at: Mapped[Created]
    superseded_at: Mapped[Moment | None]


class ExamResult(IdMixin, TenantScopedMixin, Base):
    __tablename__ = "exam_results"

    publication_id: Mapped[uuid.UUID]
    exam_id: Mapped[uuid.UUID]
    section_id: Mapped[uuid.UUID]
    student_id: Mapped[uuid.UUID]
    subjects: Mapped[JsonList]
    obtained: Mapped[Total]
    maximum: Mapped[Total]
    percent: Mapped[Percent | None]
    grade: Mapped[str | None]
    result: Mapped[str | None]  # pass | fail | None (not decided)
    rank: Mapped[int | None]
    created_at: Mapped[Created]


class ReportCardRun(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    """Report cards for a section: draft → in_review → published → superseded."""

    __tablename__ = "report_card_runs"

    academic_year_id: Mapped[uuid.UUID]
    term_id: Mapped[uuid.UUID | None]
    section_id: Mapped[uuid.UUID]
    title: Mapped[str]
    version: Mapped[int] = mapped_column(default=1)
    previous_run_id: Mapped[uuid.UUID | None]
    status: Mapped[str] = mapped_column(default="draft")
    attendance_from: Mapped[date | None]
    attendance_to: Mapped[date | None]
    layout: Mapped[Json]  # school identity, rules and options as they were at generation
    reason: Mapped[str | None]
    created_by: Mapped[uuid.UUID]
    published_by: Mapped[uuid.UUID | None]
    published_at: Mapped[Moment | None]


class ReportCardExam(IdMixin, TenantScopedMixin, Base):
    __tablename__ = "report_card_exams"

    run_id: Mapped[uuid.UUID]
    exam_id: Mapped[uuid.UUID]
    publication_id: Mapped[uuid.UUID]
    weight: Mapped[Percent]
    position: Mapped[int]


class ReportCard(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "report_cards"

    run_id: Mapped[uuid.UUID]
    student_id: Mapped[uuid.UUID]
    data: Mapped[Json]
    teacher_remark: Mapped[str | None]
    achievements: Mapped[str | None]
    improvements: Mapped[str | None]
    revision: Mapped[int] = mapped_column(default=1)
    remarks_by: Mapped[uuid.UUID | None]


class Notification(IdMixin, TenantScopedMixin, Base):
    __tablename__ = "notifications"

    membership_id: Mapped[uuid.UUID]
    kind: Mapped[str]
    title: Mapped[str]
    body: Mapped[str]
    link: Mapped[str | None]
    dedupe_key: Mapped[str]
    read_at: Mapped[Moment | None]
    created_at: Mapped[Created]


class BackgroundJob(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    """Written in the same transaction as the change it announces (transactional outbox), so a
    job exists exactly when the change was committed. Payloads hold ids only."""

    __tablename__ = "background_jobs"

    kind: Mapped[str]
    payload: Mapped[Json] = mapped_column(default=dict)
    dedupe_key: Mapped[str]
    status: Mapped[str] = mapped_column(default="queued")  # queued | running | done | failed
    run_at: Mapped[Created]
    attempts: Mapped[int] = mapped_column(default=0)
    max_attempts: Mapped[int] = mapped_column(default=6)
    locked_until: Mapped[Moment | None]
    last_error: Mapped[str | None]
    finished_at: Mapped[Moment | None]
