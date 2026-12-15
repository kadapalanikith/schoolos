"""Shared M2 domain helpers: school-local time, settings, the academic year in force,
section labels, constraint-violation mapping and resource-level access rules.

Authorization model (layered on the RBAC permission check of each endpoint):
- admins (school.* / attendance.read.school) act on any resource in their school;
- teachers act only on sections they are assigned to (class teacher, an active teaching
  assignment, or a slot in the published timetable);
- students see only their own record; parents only children with a *verified* link.
Every query also runs inside a tenant transaction, so RLS confines it to the school.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from sqlalchemy import exists, or_, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.principal import Principal
from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.models import (
    AcademicYear,
    Enrollment,
    GuardianLink,
    School,
    SchoolClass,
    SchoolSettings,
    Section,
    Student,
    TeachingAssignment,
    TimetableSlot,
    TimetableVersion,
)

# ---- time ------------------------------------------------------------------------------------


def school_zone(tz_name: str | None) -> ZoneInfo:
    try:
        return ZoneInfo(tz_name or "Asia/Kolkata")
    except (ZoneInfoNotFoundError, ValueError):
        return ZoneInfo("Asia/Kolkata")


async def school_now(db: AsyncSession, school_id: uuid.UUID) -> datetime:
    """Current time in the school's own time zone (attendance dates are school-local)."""
    tz = (await db.execute(select(School.timezone).where(School.id == school_id))).scalar_one()
    return datetime.now(UTC).astimezone(school_zone(tz))


async def school_today(db: AsyncSession, school_id: uuid.UUID) -> date:
    return (await school_now(db, school_id)).date()


MAX_RANGE_DAYS = 400


def date_range(
    start: date | None, end: date | None, today: date, default_days: int = 30
) -> tuple[date, date]:
    """Validated reporting range. Years outside 1900-2200 can't be real school dates and
    would overflow date arithmetic."""
    for d in (start, end):
        if d is not None and not 1900 <= d.year <= 2200:
            raise AppError("invalid_range", "Enter a real date.", 422)
    last = end or today
    first = start or last - timedelta(days=default_days)
    if first > last:
        raise AppError("invalid_range", "The start date must be before the end date.", 422)
    if (last - first).days > MAX_RANGE_DAYS:
        raise AppError("range_too_long", f"Choose a range of at most {MAX_RANGE_DAYS} days.", 422)
    return first, last


# ---- settings / academic year ------------------------------------------------------------------


async def get_settings_row(db: AsyncSession, school_id: uuid.UUID) -> SchoolSettings:
    """The school's settings, created with defaults on first use."""
    await db.execute(
        text("INSERT INTO school_settings (school_id) VALUES (:s) ON CONFLICT DO NOTHING"),
        {"s": str(school_id)},
    )
    row = (
        await db.execute(select(SchoolSettings).where(SchoolSettings.school_id == school_id))
    ).scalar_one()
    return row


class NoActiveYear(AppError):
    def __init__(self) -> None:
        super().__init__(
            "no_active_year",
            "There is no active academic year. An administrator needs to set one up first.",
            409,
        )


async def resolve_year(
    db: AsyncSession, year_id: uuid.UUID | None, *, required: bool = True
) -> AcademicYear | None:
    """The requested academic year (must exist in this school) or the active one."""
    if year_id is not None:
        year = await db.get(AcademicYear, year_id)
        if year is None:
            raise NotFoundError("That academic year doesn't exist.")
        return year
    year = (
        await db.execute(select(AcademicYear).where(AcademicYear.status == "active"))
    ).scalar_one_or_none()
    if year is None and required:
        raise NoActiveYear
    return year


async def active_year_id(db: AsyncSession) -> uuid.UUID | None:
    return (
        await db.execute(select(AcademicYear.id).where(AcademicYear.status == "active"))
    ).scalar_one_or_none()


# ---- labels ---------------------------------------------------------------------------------


@dataclass(frozen=True)
class SectionInfo:
    id: uuid.UUID
    academic_year_id: uuid.UUID
    class_id: uuid.UUID
    class_name: str
    name: str
    sort_order: int
    class_teacher_membership_id: uuid.UUID | None
    status: str

    @property
    def label(self) -> str:
        return f"{self.class_name} · {self.name}"


async def section_infos(
    db: AsyncSession, ids: set[uuid.UUID] | None = None, *, year_id: uuid.UUID | None = None
) -> dict[uuid.UUID, SectionInfo]:
    stmt = select(Section, SchoolClass).join(SchoolClass, SchoolClass.id == Section.class_id)
    if ids is not None:
        if not ids:
            return {}
        stmt = stmt.where(Section.id.in_(ids))
    if year_id is not None:
        stmt = stmt.where(Section.academic_year_id == year_id)
    out: dict[uuid.UUID, SectionInfo] = {}
    for s, c in (await db.execute(stmt)).all():
        out[s.id] = SectionInfo(
            s.id,
            s.academic_year_id,
            c.id,
            c.name,
            s.name,
            c.sort_order,
            s.class_teacher_membership_id,
            s.status,
        )
    return out


def sorted_sections(infos: dict[uuid.UUID, SectionInfo]) -> list[SectionInfo]:
    return sorted(infos.values(), key=lambda i: (i.sort_order, i.class_name, i.name))


# ---- database error mapping --------------------------------------------------------------------


def constraint_name(exc: DBAPIError) -> str:
    """Name of the violated constraint (asyncpg exposes it on the driver exception)."""
    orig = getattr(exc, "orig", None)
    for candidate in (orig, getattr(orig, "__cause__", None)):
        name = getattr(candidate, "constraint_name", None)
        if name:
            return str(name)
    return ""


def sqlstate(exc: DBAPIError) -> str:
    orig = getattr(exc, "orig", None)
    for candidate in (orig, getattr(orig, "__cause__", None)):
        code = getattr(candidate, "sqlstate", None)
        if code:
            return str(code)
    return ""


def conflict(exc: IntegrityError | DBAPIError, messages: dict[str, tuple[str, str]]) -> AppError:
    """Translate a constraint violation into a stable 409 (or 422 for bad references)."""
    name = constraint_name(exc)
    for key, (code, message) in messages.items():
        if key in name:
            return AppError(code, message, 409)
    if sqlstate(exc) == "23503":
        return AppError(
            "invalid_reference", "Something this refers to doesn't exist in your school.", 422
        )
    if sqlstate(exc) == "23P01":
        return AppError("overlap", "This overlaps with an existing entry.", 409)
    return AppError("conflict", "This conflicts with existing data.", 409)


# ---- resource access ---------------------------------------------------------------------------


def is_school_wide(principal: Principal) -> bool:
    """Admins (attendance.read.school) act on every section of their school."""
    return "attendance.read.school" in principal.permissions


async def teacher_section_ids(
    db: AsyncSession, membership_id: uuid.UUID, year_id: uuid.UUID | None
) -> set[uuid.UUID]:
    """Sections a teacher may work with: class teacher, active assignment, or a slot in
    the published timetable of the year."""
    if year_id is None:
        return set()
    class_teacher = select(Section.id).where(
        Section.academic_year_id == year_id,
        Section.class_teacher_membership_id == membership_id,
        Section.status == "active",
    )
    assigned = select(TeachingAssignment.section_id).where(
        TeachingAssignment.academic_year_id == year_id,
        TeachingAssignment.teacher_membership_id == membership_id,
        TeachingAssignment.status == "active",
    )
    timetabled = (
        select(TimetableSlot.section_id)
        .join(TimetableVersion, TimetableVersion.id == TimetableSlot.version_id)
        .where(
            TimetableSlot.academic_year_id == year_id,
            TimetableSlot.teacher_membership_id == membership_id,
            TimetableVersion.status == "published",
        )
    )
    rows = (await db.execute(class_teacher.union(assigned, timetabled))).scalars()
    return set(rows)


async def class_teacher_section_ids(
    db: AsyncSession, membership_id: uuid.UUID, year_id: uuid.UUID | None
) -> set[uuid.UUID]:
    if year_id is None:
        return set()
    return set(
        (
            await db.execute(
                select(Section.id).where(
                    Section.academic_year_id == year_id,
                    Section.class_teacher_membership_id == membership_id,
                )
            )
        ).scalars()
    )


async def accessible_section_ids(
    db: AsyncSession, principal: Principal, year_id: uuid.UUID | None
) -> set[uuid.UUID] | None:
    """None means "every section" (school-wide roles)."""
    if is_school_wide(principal):
        return None
    assert principal.membership is not None
    return await teacher_section_ids(db, principal.membership.id, year_id)


async def require_section_access(
    db: AsyncSession, principal: Principal, section_id: uuid.UUID
) -> Section:
    section = await db.get(Section, section_id)
    if section is None:
        raise NotFoundError("That class section doesn't exist.")
    allowed = await accessible_section_ids(db, principal, section.academic_year_id)
    if allowed is not None and section.id not in allowed:
        raise ForbiddenError("You aren't assigned to this class.")
    return section


async def own_student(db: AsyncSession, principal: Principal) -> Student:
    """The student record whose sign-in is the caller's."""
    s = (
        await db.execute(select(Student).where(Student.user_id == principal.user_id))
    ).scalar_one_or_none()
    if s is None:
        raise NotFoundError("Your student record wasn't found. Contact your school office.")
    return s


async def linked_student_ids(db: AsyncSession, principal: Principal) -> set[uuid.UUID]:
    """Students verified as the caller's children (a pending or revoked link grants nothing)."""
    assert principal.membership is not None
    return set(
        (
            await db.execute(
                select(GuardianLink.student_id).where(
                    GuardianLink.parent_membership_id == principal.membership.id,
                    GuardianLink.status == "verified",
                )
            )
        ).scalars()
    )


async def require_linked_student(
    db: AsyncSession, principal: Principal, student_id: uuid.UUID
) -> Student:
    if student_id not in await linked_student_ids(db, principal):
        raise NotFoundError  # unrelated, pending, revoked and other-school look the same
    s = await db.get(Student, student_id)
    if s is None:
        raise NotFoundError
    return s


async def active_enrollment(
    db: AsyncSession, student_id: uuid.UUID, year_id: uuid.UUID | None
) -> Enrollment | None:
    if year_id is None:
        return None
    return (
        await db.execute(
            select(Enrollment).where(
                Enrollment.student_id == student_id,
                Enrollment.academic_year_id == year_id,
                Enrollment.status == "active",
            )
        )
    ).scalar_one_or_none()


async def student_in_sections(
    db: AsyncSession, student_id: uuid.UUID, sections: set[uuid.UUID] | None
) -> bool:
    """Is the student actively enrolled in any of these sections (None = any)?"""
    if sections is None:
        return True
    if not sections:
        return False
    return bool(
        (
            await db.execute(
                select(
                    exists().where(
                        Enrollment.student_id == student_id,
                        Enrollment.status == "active",
                        or_(*(Enrollment.section_id == s for s in sections)),
                    )
                )
            )
        ).scalar()
    )
