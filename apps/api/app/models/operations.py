"""M2 school operations (migration 0004). Every table is tenant-owned and protected by
FORCE row-level security; constraints, composite tenant foreign keys and conflict rules
live in the migration (the database is the authority) and are summarised here."""

import uuid
from datetime import date, datetime, time
from typing import Any

from sqlalchemy import (
    ARRAY,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    LargeBinary,
    SmallInteger,
    String,
    Text,
    Time,
    func,
)
from sqlalchemy.dialects.postgresql import INET, JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, IdMixin, TenantScopedMixin, TimestampMixin

ACADEMIC_YEAR_STATUSES = ("planned", "active", "closed")
CALENDAR_KINDS = ("holiday", "vacation", "exam", "event")
CLOSURE_KINDS = frozenset({"holiday", "vacation"})
STUDENT_STATUSES = ("active", "inactive", "transferred", "withdrawn", "graduated")
ATTENDANCE_STATUSES = ("present", "absent", "late", "excused")
LEAVE_CATEGORIES = ("sick", "casual", "family", "medical", "official", "earned", "other")


class SchoolSettings(TimestampMixin, Base):
    """One row per school, created on first read with safe defaults."""

    __tablename__ = "school_settings"

    school_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), ForeignKey("schools.id"), primary_key=True
    )
    working_days: Mapped[list[int]] = mapped_column(ARRAY(SmallInteger), nullable=False)
    day_starts_at: Mapped[time] = mapped_column(Time, nullable=False)
    day_ends_at: Mapped[time] = mapped_column(Time, nullable=False)
    attendance_mode: Mapped[str] = mapped_column(String(10), nullable=False)
    late_after_minutes: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    min_attendance_percent: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    admission_auto: Mapped[bool] = mapped_column(Boolean, nullable=False)
    admission_prefix: Mapped[str] = mapped_column(String(20), nullable=False)
    admission_next_number: Mapped[int] = mapped_column(Integer, nullable=False)
    admission_padding: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    employee_prefix: Mapped[str] = mapped_column(String(20), nullable=False)
    employee_next_number: Mapped[int] = mapped_column(Integer, nullable=False)
    qr_token_seconds: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    qr_session_minutes: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    class_teacher_approves_leave: Mapped[bool] = mapped_column(Boolean, nullable=False)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class AcademicYear(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    """Non-overlapping per school (exclusion constraint); at most one active."""

    __tablename__ = "academic_years"

    name: Mapped[str] = mapped_column(String(40), nullable=False)
    starts_on: Mapped[date] = mapped_column(Date, nullable=False)
    ends_on: Mapped[date] = mapped_column(Date, nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="planned")
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class Term(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "terms"

    academic_year_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(String(40), nullable=False)
    starts_on: Mapped[date] = mapped_column(Date, nullable=False)
    ends_on: Mapped[date] = mapped_column(Date, nullable=False)


class CalendarEvent(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    """Holidays/vacations close the school (no attendance expected); exams/events don't."""

    __tablename__ = "calendar_events"

    academic_year_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    title: Mapped[str] = mapped_column(String(120), nullable=False)
    kind: Mapped[str] = mapped_column(String(12), nullable=False)
    starts_on: Mapped[date] = mapped_column(Date, nullable=False)
    ends_on: Mapped[date] = mapped_column(Date, nullable=False)
    notes: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="active")
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class Room(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "rooms"

    name: Mapped[str] = mapped_column(String(60), nullable=False)
    capacity: Mapped[int | None] = mapped_column(SmallInteger)
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="active")


class Subject(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "subjects"

    code: Mapped[str] = mapped_column(String(20), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="active")


class SchoolClass(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    """A grade level (e.g. "Class 6"), stable across academic years."""

    __tablename__ = "classes"

    name: Mapped[str] = mapped_column(String(40), nullable=False)
    sort_order: Mapped[int] = mapped_column(SmallInteger, nullable=False, server_default="0")
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="active")


class Section(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    """A class division within one academic year (e.g. Class 6 · A in 2026-27)."""

    __tablename__ = "sections"

    academic_year_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    class_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(String(20), nullable=False)
    room_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    capacity: Mapped[int | None] = mapped_column(SmallInteger)
    class_teacher_membership_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    class_teacher_role: Mapped[str] = mapped_column(String(20), nullable=False, default="teacher")
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="active")


class ClassSubject(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "class_subjects"

    academic_year_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    class_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    subject_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    periods_per_week: Mapped[int | None] = mapped_column(SmallInteger)
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="active")


class StaffProfile(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    """HR details for a staff membership. Identity stays in users/memberships (P1)."""

    __tablename__ = "staff_profiles"

    membership_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    membership_role: Mapped[str] = mapped_column(String(20), nullable=False)
    employee_id: Mapped[str | None] = mapped_column(String(30))
    designation: Mapped[str | None] = mapped_column(String(80))
    department: Mapped[str | None] = mapped_column(String(80))
    work_phone: Mapped[str | None] = mapped_column(String(16))
    joined_on: Mapped[date | None] = mapped_column(Date)
    left_on: Mapped[date | None] = mapped_column(Date)
    employment_status: Mapped[str] = mapped_column(
        String(10), nullable=False, server_default="active"
    )
    qualifications: Mapped[str | None] = mapped_column(Text)
    notes: Mapped[str | None] = mapped_column(Text)
    updated_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class TeachingAssignment(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    """Teacher x section x subject. One active teacher per section-subject; ended rows
    are history."""

    __tablename__ = "teaching_assignments"

    academic_year_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    section_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    subject_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    teacher_membership_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    teacher_role: Mapped[str] = mapped_column(String(20), nullable=False, default="teacher")
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="active")
    starts_on: Mapped[date] = mapped_column(
        Date, nullable=False, server_default=func.current_date()
    )
    ended_on: Mapped[date | None] = mapped_column(Date)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    ended_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class StudentPhoto(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "student_photos"

    student_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    content_type: Mapped[str] = mapped_column(String(20), nullable=False)
    data: Mapped[bytes] = mapped_column(LargeBinary, nullable=False)
    byte_size: Mapped[int] = mapped_column(Integer, nullable=False)
    sha256: Mapped[str] = mapped_column(String(64), nullable=False)
    uploaded_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class StudentStatusEvent(IdMixin, TenantScopedMixin, Base):
    """Append-only student history (admission, enrollment, promotion, transfer, …)."""

    __tablename__ = "student_status_events"

    student_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    event: Mapped[str] = mapped_column(String(20), nullable=False)
    from_status: Mapped[str | None] = mapped_column(String(12))
    to_status: Mapped[str | None] = mapped_column(String(12))
    effective_on: Mapped[date] = mapped_column(Date, nullable=False)
    reason: Mapped[str | None] = mapped_column(Text)
    details: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    actor_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class Enrollment(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    """Student placement in a section for an academic year. One active per student per year."""

    __tablename__ = "enrollments"

    student_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    academic_year_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    section_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    roll_number: Mapped[int | None] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="active")
    end_reason: Mapped[str | None] = mapped_column(String(20))
    enrolled_on: Mapped[date] = mapped_column(
        Date, nullable=False, server_default=func.current_date()
    )
    # Exclusive: the first day the enrollment no longer applies. A move effective on D ends
    # the old enrollment on D and starts the new one on D, so the student is on exactly one
    # register that day. Rosters use enrolled_on <= day < ended_on.
    ended_on: Mapped[date | None] = mapped_column(Date)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    ended_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class Period(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "periods"

    academic_year_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    sequence: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    name: Mapped[str] = mapped_column(String(40), nullable=False)
    starts_at: Mapped[time] = mapped_column(Time, nullable=False)
    ends_at: Mapped[time] = mapped_column(Time, nullable=False)
    kind: Mapped[str] = mapped_column(String(10), nullable=False, server_default="lesson")


class TimetableVersion(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    """draft → published → archived. Only drafts can change (trigger on slots)."""

    __tablename__ = "timetable_versions"

    academic_year_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    name: Mapped[str] = mapped_column(String(80), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="draft")
    effective_from: Mapped[date | None] = mapped_column(Date)
    based_on_version_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    notes: Mapped[str | None] = mapped_column(Text)
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    published_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    archived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TimetableSlot(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    """Unique per (version, weekday, period) for the section, the teacher and the room."""

    __tablename__ = "timetable_slots"

    academic_year_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    version_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    weekday: Mapped[int] = mapped_column(SmallInteger, nullable=False)
    period_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    section_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    subject_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    teacher_membership_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    teacher_role: Mapped[str] = mapped_column(String(20), nullable=False, default="teacher")
    room_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    created_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))


class AttendanceSession(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    """One register per section per date (daily) or per period. mode='qr' carries a
    server-side nonce; QR tokens are HMAC-signed and rotate (see services/qr.py)."""

    __tablename__ = "attendance_sessions"

    academic_year_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    section_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    session_date: Mapped[date] = mapped_column(Date, nullable=False)
    period_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    subject_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    mode: Mapped[str] = mapped_column(String(10), nullable=False, server_default="manual")
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="open")
    opened_by_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    opened_by_membership_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    opened_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    closed_by_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    qr_nonce: Mapped[str | None] = mapped_column(String(64))
    qr_expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class AttendanceRecord(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "attendance_records"

    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    student_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False)
    source: Mapped[str] = mapped_column(String(20), nullable=False, server_default="manual")
    note: Mapped[str | None] = mapped_column(String(300))
    marked_by_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    marked_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )
    check_in_ip: Mapped[str | None] = mapped_column(INET)
    revision: Mapped[int] = mapped_column(Integer, nullable=False, server_default="1")


class AttendanceCorrection(IdMixin, TenantScopedMixin, Base):
    """Append-only: every change to a closed register, with its reason."""

    __tablename__ = "attendance_corrections"

    record_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    session_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    student_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    from_status: Mapped[str] = mapped_column(String(10), nullable=False)
    to_status: Mapped[str] = mapped_column(String(10), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    corrected_by_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), nullable=False
    )


class LeaveRequest(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "leave_requests"

    subject_kind: Mapped[str] = mapped_column(String(10), nullable=False)
    student_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    staff_membership_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    category: Mapped[str] = mapped_column(String(12), nullable=False)
    starts_on: Mapped[date] = mapped_column(Date, nullable=False)
    ends_on: Mapped[date] = mapped_column(Date, nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="pending")
    requested_by_user_id: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    requested_by_membership_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    decided_by_user_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    decision_note: Mapped[str | None] = mapped_column(Text)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ImportBatch(IdMixin, TimestampMixin, TenantScopedMixin, Base):
    __tablename__ = "import_batches"

    kind: Mapped[str] = mapped_column(String(20), nullable=False, server_default="students")
    status: Mapped[str] = mapped_column(String(10), nullable=False, server_default="previewed")
    file_name: Mapped[str | None] = mapped_column(String(200))
    academic_year_id: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    total_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    valid_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    error_rows: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    rows: Mapped[list[dict[str, Any]] | None] = mapped_column(JSONB(none_as_null=True))
    errors: Mapped[list[dict[str, Any]]] = mapped_column(JSONB, nullable=False, default=list)
    summary: Mapped[dict[str, Any]] = mapped_column(JSONB, nullable=False, default=dict)
    created_by: Mapped[uuid.UUID] = mapped_column(UUID(as_uuid=True), nullable=False)
    committed_by: Mapped[uuid.UUID | None] = mapped_column(UUID(as_uuid=True))
    committed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
