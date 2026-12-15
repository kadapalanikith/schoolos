"""C. Students: admission (manual or auto-numbered), profile, photo, enrollment into a
section per academic year, section changes, promotion/detention, transfer/withdrawal/
graduation with an append-only history, search/filter/sort/pagination, and a CSV bulk
import with preview, row-level errors, duplicate detection and an all-or-nothing commit."""

import base64
import hashlib
import re
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy import Select, and_, func, or_, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.school import _like, tenant
from app.auth.principal import Principal, require
from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.core.security import mask_phone
from app.models import (
    AcademicYear,
    Enrollment,
    GuardianLink,
    ImportBatch,
    Membership,
    SchoolClass,
    Section,
    Student,
    StudentPhoto,
    StudentStatusEvent,
    User,
)
from app.schemas.common import Page
from app.schemas.ops import (
    NAME,
    EnrollmentOut,
    EnrollRequest,
    HistoryEntry,
    ImportIssue,
    ImportPreview,
    ImportPreviewRequest,
    ImportRowPreview,
    LifecycleRequest,
    PhotoUpload,
    PromoteRequest,
    PromoteResult,
    StudentCreateFull,
    StudentDetail,
    StudentGuardian,
    StudentRow,
    StudentUpdate,
)
from app.services import csvio, images, ops, retention
from app.services.audit import record_tenant

router = APIRouter(prefix="/school", tags=["school-students"])

MANAGE = "school.students.manage"
MAX_IMPORT_ROWS = 2000
PHOTO_MAX = 512 * 1024
LIFECYCLE: dict[str, tuple[str, frozenset[str], str]] = {
    # action: (new status, allowed from, event)
    "transfer": ("transferred", frozenset({"active", "inactive"}), "transferred"),
    "withdraw": ("withdrawn", frozenset({"active", "inactive"}), "withdrawn"),
    "graduate": ("graduated", frozenset({"active"}), "graduated"),
    "deactivate": ("inactive", frozenset({"active"}), "deactivated"),
    "reactivate": ("active", frozenset({"inactive", "transferred", "withdrawn"}), "reactivated"),
}
END_REASON = {
    "transfer": "transferred",
    "withdraw": "withdrawn",
    "graduate": "graduated",
    "deactivate": "deactivated",
}
CONFLICTS = {
    "uq_students_school_id_admission_number": (
        "admission_number_taken",
        "Another student already has this admission number.",
    ),
    "uq_enrollments_roll": (
        "roll_number_taken",
        "Another student in this section has that roll number.",
    ),
    "uq_enrollments_active_per_year": (
        "already_enrolled",
        "This student is already enrolled for that academic year.",
    ),
}


def event(
    db: AsyncSession,
    p: Principal,
    student_id: uuid.UUID,
    name: str,
    effective_on: date,
    *,
    from_status: str | None = None,
    to_status: str | None = None,
    reason: str | None = None,
    **details: Any,
) -> None:
    db.add(
        StudentStatusEvent(
            school_id=p.school_id,
            student_id=student_id,
            event=name,
            from_status=from_status,
            to_status=to_status,
            effective_on=effective_on,
            reason=reason,
            details={
                k: (str(v) if isinstance(v, (uuid.UUID, date)) else v) for k, v in details.items()
            },
            actor_user_id=p.user_id,
        )
    )


def audit(p: Principal, db: AsyncSession, action: str, eid: Any, **meta: Any) -> None:
    record_tenant(
        db,
        school_id=p.school_id,
        actor=p.actor(),
        action=action,
        entity_type="student",
        entity_id=eid,
        metadata=meta or None,
    )


# ---- reading -------------------------------------------------------------------------------


async def student_rows(
    db: AsyncSession, students: list[Student], year_id: uuid.UUID | None
) -> list[StudentRow]:
    if not students:
        return []
    ids = [s.id for s in students]
    enrollments: dict[uuid.UUID, Enrollment] = {}
    if year_id:
        for e in (
            await db.execute(
                select(Enrollment).where(
                    Enrollment.student_id.in_(ids),
                    Enrollment.academic_year_id == year_id,
                    Enrollment.status == "active",
                )
            )
        ).scalars():
            enrollments[e.student_id] = e
    infos = await ops.section_infos(db, {e.section_id for e in enrollments.values()})
    photos = set(
        (
            await db.execute(
                select(StudentPhoto.student_id).where(StudentPhoto.student_id.in_(ids))
            )
        ).scalars()
    )
    out = []
    for s in students:
        cur = enrollments.get(s.id)
        out.append(
            StudentRow(
                id=s.id,
                admission_number=s.admission_number,
                full_name=s.full_name,
                status=s.status,
                has_login=s.user_id is not None,
                has_photo=s.id in photos,
                created_at=s.created_at,
                date_of_birth=s.date_of_birth,
                gender=s.gender,
                admission_date=s.admission_date,
                section_id=cur.section_id if cur else None,
                section_label=infos[cur.section_id].label if cur else None,
                roll_number=cur.roll_number if cur else None,
            )
        )
    return out


SortKey = Literal["name", "admission_number", "roll_number", "created_at", "class"]


@router.get("/students", response_model=Page[StudentRow])
async def list_students(
    q: str | None = Query(None, max_length=100),
    status: Literal["active", "inactive", "transferred", "withdrawn", "graduated", "all"] = "all",
    section_id: uuid.UUID | None = None,
    class_id: uuid.UUID | None = None,
    academic_year_id: uuid.UUID | None = None,
    unenrolled: bool = False,
    sort: SortKey = "name",
    order: Literal["asc", "desc"] = "asc",
    page: int = Query(1, ge=1, le=10_000),
    page_size: int = Query(20, ge=1, le=200),
    principal: Principal = Depends(require(MANAGE)),
) -> Page[StudentRow]:
    async with tenant(principal) as db:
        year = await ops.resolve_year(db, academic_year_id, required=False)
        year_id = year.id if year else None
        enr = and_(
            Enrollment.student_id == Student.id,
            Enrollment.status == "active",
            Enrollment.academic_year_id == year_id,
        )
        stmt: Select[Any] = (
            select(Student)
            .outerjoin(Enrollment, enr)
            .outerjoin(Section, Section.id == Enrollment.section_id)
            .outerjoin(SchoolClass, SchoolClass.id == Section.class_id)
        )
        if q:
            stmt = stmt.where(
                or_(Student.full_name.ilike(_like(q)), Student.admission_number.ilike(_like(q)))
            )
        if status != "all":
            stmt = stmt.where(Student.status == status)
        if section_id:
            stmt = stmt.where(Enrollment.section_id == section_id)
        if class_id:
            stmt = stmt.where(Section.class_id == class_id)
        if unenrolled:
            stmt = stmt.where(Enrollment.id.is_(None))
        total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
        cols: list[Any] = {  # type: ignore[assignment]
            "name": [func.lower(Student.full_name)],
            "admission_number": [Student.admission_number],
            "roll_number": [Enrollment.roll_number, func.lower(Student.full_name)],
            "created_at": [Student.created_at],
            "class": [
                SchoolClass.sort_order,
                Section.name,
                Enrollment.roll_number,
                func.lower(Student.full_name),
            ],
        }[sort]
        ordering = [
            c.desc().nulls_last() if order == "desc" else c.asc().nulls_last() for c in cols
        ]
        rows = list(
            (
                await db.execute(
                    stmt.order_by(*ordering, Student.id)
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            ).scalars()
        )
        return Page(
            items=await student_rows(db, rows, year_id), total=total, page=page, page_size=page_size
        )


@router.get("/sections/{section_id}/students", response_model=list[StudentRow])
async def section_students(
    section_id: uuid.UUID, principal: Principal = Depends(require())
) -> list[StudentRow]:
    """Class list. Admins see any section; teachers only sections they're assigned to."""
    if not principal.permissions & {MANAGE, "students.read.assigned_classes"}:
        raise ForbiddenError
    async with tenant(principal) as db:
        if MANAGE in principal.permissions:
            section = await db.get(Section, section_id)
            if section is None:
                raise NotFoundError("That class section doesn't exist.")
        else:
            section = await ops.require_section_access(db, principal, section_id)
        rows = list(
            (
                await db.execute(
                    select(Student)
                    .join(Enrollment, Enrollment.student_id == Student.id)
                    .where(Enrollment.section_id == section.id, Enrollment.status == "active")
                    .order_by(
                        Enrollment.roll_number.asc().nulls_last(), func.lower(Student.full_name)
                    )
                )
            ).scalars()
        )
        return await student_rows(db, rows, section.academic_year_id)


async def student_detail(db: AsyncSession, s: Student) -> StudentDetail:
    year_id = await ops.active_year_id(db)
    row = (await student_rows(db, [s], year_id))[0]
    enrollments = list(
        (
            await db.execute(
                select(Enrollment, AcademicYear)
                .join(AcademicYear, AcademicYear.id == Enrollment.academic_year_id)
                .where(Enrollment.student_id == s.id)
                .order_by(Enrollment.enrolled_on.desc(), Enrollment.created_at.desc())
            )
        ).all()
    )
    infos = await ops.section_infos(db, {e.section_id for e, _ in enrollments})
    history = (
        await db.execute(
            select(StudentStatusEvent, User.full_name)
            .outerjoin(User, User.id == StudentStatusEvent.actor_user_id)
            .where(StudentStatusEvent.student_id == s.id)
            .order_by(StudentStatusEvent.created_at.desc())
            .limit(200)
        )
    ).all()
    guardians = (
        await db.execute(
            select(GuardianLink, User)
            .join(Membership, Membership.id == GuardianLink.parent_membership_id)
            .join(User, User.id == Membership.user_id)
            .where(GuardianLink.student_id == s.id)
            .order_by(GuardianLink.created_at)
        )
    ).all()
    login_id = None
    if s.user_id:
        login_id = (
            await db.execute(select(User.login_id).where(User.id == s.user_id))
        ).scalar_one_or_none()
    return StudentDetail(
        **row.model_dump(),
        address=s.address,
        blood_group=s.blood_group,
        previous_school=s.previous_school,
        notes=s.notes,
        login_id=login_id,
        enrollments=[
            EnrollmentOut(
                id=e.id,
                academic_year_id=e.academic_year_id,
                academic_year_name=y.name,
                section_id=e.section_id,
                section_label=infos[e.section_id].label,
                roll_number=e.roll_number,
                status=e.status,
                end_reason=e.end_reason,
                enrolled_on=e.enrolled_on,
                ended_on=e.ended_on,
            )
            for e, y in enrollments
        ],
        history=[
            HistoryEntry(
                id=h.id,
                event=h.event,
                from_status=h.from_status,
                to_status=h.to_status,
                effective_on=h.effective_on,
                reason=h.reason,
                details=h.details,
                actor_name=name,
                created_at=h.created_at,
            )
            for h, name in history
        ],
        guardians=[
            StudentGuardian(
                link_id=g.id,
                parent_membership_id=g.parent_membership_id,
                parent_name=u.full_name,
                phone_masked=mask_phone(u.phone) if u.phone else None,
                relationship=g.relationship,
                status=g.status,
            )
            for g, u in guardians
        ],
    )


async def _load(db: AsyncSession, student_id: uuid.UUID, lock: bool = False) -> Student:
    stmt = select(Student).where(Student.id == student_id)
    if lock:
        stmt = stmt.with_for_update()
    s = (await db.execute(stmt)).scalar_one_or_none()
    if s is None:
        raise NotFoundError("That student doesn't exist.")
    return s


# ---- admission & profile --------------------------------------------------------------------


async def next_admission_numbers(
    db: AsyncSession, school_id: uuid.UUID, count: int, reserved: frozenset[str] = frozenset()
) -> list[str]:
    """Allocate numbers from the school's sequence (the row lock serialises concurrent
    admissions); skips numbers already taken manually or `reserved` by the caller."""
    await ops.get_settings_row(db, school_id)
    out: list[str] = []
    for _ in range(100):
        if len(out) >= count:
            return out
        want = count - len(out)
        first, prefix, pad = (
            await db.execute(
                text(
                    "UPDATE school_settings SET admission_next_number = admission_next_number + :n "
                    "WHERE school_id = :s RETURNING admission_next_number - :n, admission_prefix, "
                    "admission_padding"
                ),
                {"s": str(school_id), "n": want},
            )
        ).one()
        candidates = [f"{prefix}{str(first + k).zfill(pad)}" for k in range(want)]
        taken = reserved | set(
            (
                await db.execute(
                    select(Student.admission_number).where(Student.admission_number.in_(candidates))
                )
            ).scalars()
        )
        out += [c for c in candidates if c not in taken]
    if len(out) >= count:
        return out
    raise AppError("admission_sequence_exhausted", "Couldn't allocate an admission number.", 409)


async def lock_section(db: AsyncSession, section_id: uuid.UUID) -> Section | None:
    """Serialises everyone adding students to this section, so its capacity holds. Take
    this lock before locking any student (one order everywhere, so no deadlocks)."""
    return await db.get(Section, section_id, with_for_update={"key_share": True})


async def check_section_for_enrollment(
    db: AsyncSession, section_id: uuid.UUID
) -> tuple[Section, AcademicYear]:
    section = await lock_section(db, section_id)
    if section is None:
        raise NotFoundError("That class section doesn't exist.")
    year = await db.get(AcademicYear, section.academic_year_id)
    assert year is not None
    if year.status == "closed":
        raise AppError("year_closed", "You can't enroll into a closed academic year.", 409)
    if section.status != "active":
        raise AppError("section_inactive", "This section is inactive.", 409)
    if section.capacity:
        count = (
            await db.execute(
                select(func.count())
                .select_from(Enrollment)
                .where(Enrollment.section_id == section.id, Enrollment.status == "active")
            )
        ).scalar_one()
        if count >= section.capacity:
            raise AppError("section_full", "This section is full.", 409)
    return section, year


def check_effective(effective_on: date | None, year: AcademicYear) -> None:
    if effective_on and not year.starts_on <= effective_on <= year.ends_on:
        raise AppError("outside_year", f"The date must be within {year.name}.", 422)


def enrol_from(admitted: date | None, year: AcademicYear, today: date) -> date:
    """An admission recorded after the fact (a school moving its existing roll into
    SchoolOS) enrolls from the admission date, within the year and never in the future,
    so registers for earlier days include the student."""
    start = max(admitted or today, year.starts_on)
    return min(start, today) if year.starts_on <= today else year.starts_on


async def enroll(
    db: AsyncSession,
    p: Principal,
    s: Student,
    section: Section,
    year: AcademicYear,
    roll_number: int | None,
    effective_on: date,
    reason: str | None = None,
) -> str:
    """Create (or move) the student's enrollment for the section's year. Returns the event."""
    current = await ops.active_enrollment(db, s.id, year.id)
    if current is not None and current.section_id == section.id:
        if roll_number is not None and roll_number != current.roll_number:
            current.roll_number = roll_number
            await db.flush()
        return "unchanged"
    name = "enrolled"
    if current is not None:
        current.status, current.end_reason = "ended", "section_changed"
        current.ended_on, current.ended_by = max(effective_on, current.enrolled_on), p.user_id
        await db.flush()
        name = "section_changed"
    db.add(
        Enrollment(
            school_id=p.school_id,
            student_id=s.id,
            academic_year_id=year.id,
            section_id=section.id,
            roll_number=roll_number,
            enrolled_on=effective_on,
            created_by=p.user_id,
        )
    )
    await db.flush()
    event(
        db,
        p,
        s.id,
        name,
        effective_on,
        reason=reason,
        academic_year=year.name,
        section_id=section.id,
        from_section_id=current.section_id if current else None,
        roll_number=roll_number,
    )
    return name


@router.post("/students", response_model=StudentRow, status_code=201)
async def create_student(
    body: StudentCreateFull, principal: Principal = Depends(require(MANAGE))
) -> StudentRow:
    try:
        async with tenant(principal) as db:
            settings = await ops.get_settings_row(db, principal.school_id)
            today = await ops.school_today(db, principal.school_id)
            number = body.admission_number
            if not number:
                if not settings.admission_auto:
                    raise AppError(
                        "admission_number_required",
                        "Enter an admission number (automatic numbering is off).",
                        422,
                    )
                [number] = await next_admission_numbers(db, principal.school_id, 1)
            section_year = (
                await check_section_for_enrollment(db, body.section_id) if body.section_id else None
            )
            s = Student(
                school_id=principal.school_id,
                admission_number=number,
                full_name=body.full_name,
                created_by=principal.user_id,
                date_of_birth=body.date_of_birth,
                gender=body.gender,
                admission_date=body.admission_date or today,
                address=body.address,
                blood_group=body.blood_group,
                previous_school=body.previous_school,
                notes=body.notes,
                status_changed_at=datetime.now(UTC),
            )
            db.add(s)
            await db.flush()
            event(db, principal, s.id, "admitted", s.admission_date or today, to_status="active")
            if section_year:
                await enroll(
                    db,
                    principal,
                    s,
                    *section_year,
                    body.roll_number,
                    enrol_from(s.admission_date, section_year[1], today),
                )
            audit(principal, db, "student.created", s.id, auto_number=not body.admission_number)
            return (
                await student_rows(
                    db, [s], section_year[1].id if section_year else await ops.active_year_id(db)
                )
            )[0]
    except (IntegrityError, DBAPIError) as exc:
        raise ops.conflict(exc, CONFLICTS) from exc


@router.get("/students/import/template")
async def import_template(principal: Principal = Depends(require(MANAGE))) -> Response:
    return csvio.csv_response(
        "student-import-template.csv",
        IMPORT_COLUMNS,
        [
            [
                "",
                "Example Student",
                "2014-06-15",
                "female",
                "2026-06-01",
                "Class 6",
                "A",
                "1",
                "",
                "",
                "",
                "",
            ],
        ],
    )


# ---- CSV import ------------------------------------------------------------------------------

IMPORT_COLUMNS = [
    "admission_number",
    "full_name",
    "date_of_birth",
    "gender",
    "admission_date",
    "class",
    "section",
    "roll_number",
    "address",
    "blood_group",
    "previous_school",
    "notes",
]
GENDERS = {
    "f": "female",
    "female": "female",
    "girl": "female",
    "m": "male",
    "male": "male",
    "boy": "male",
    "other": "other",
    "o": "other",
    "undisclosed": "undisclosed",
    "prefer not to say": "undisclosed",
}
BLOOD = {"A+", "A-", "B+", "B-", "AB+", "AB-", "O+", "O-"}


def parse_date(v: str) -> date | None:
    for fmt in ("%Y-%m-%d", "%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y"):
        try:
            return datetime.strptime(v, fmt).date()
        except ValueError:
            continue
    raise ValueError("Use a date like 2014-06-15 or 15/06/2014.")


async def validate_import(
    db: AsyncSession, raw_rows: list[dict[str, str]], year: AcademicYear | None, auto: bool
) -> tuple[list[dict[str, Any]], list[ImportIssue]]:
    """Validate every row against the file itself and the current database."""
    issues: list[ImportIssue] = []
    rows: list[dict[str, Any]] = []
    sections: dict[tuple[str, str], Section] = {}
    capacity_left: dict[uuid.UUID, int | None] = {}
    if year is not None:
        for sec_row, cls_row in (
            await db.execute(
                select(Section, SchoolClass)
                .join(SchoolClass, SchoolClass.id == Section.class_id)
                .where(Section.academic_year_id == year.id, Section.status == "active")
            )
        ).all():
            sections[(cls_row.name.strip().lower(), sec_row.name.strip().lower())] = sec_row
    numbers = [
        r.get("admission_number", "").strip()
        for r in raw_rows
        if r.get("admission_number", "").strip()
    ]
    existing_numbers = (
        set(
            (
                await db.execute(
                    select(Student.admission_number).where(Student.admission_number.in_(numbers))
                )
            ).scalars()
        )
        if numbers
        else set()
    )
    existing_people = {
        (n.lower(), d)
        for n, d in (await db.execute(select(Student.full_name, Student.date_of_birth))).all()
        if d is not None
    }
    taken_rolls: set[tuple[uuid.UUID, int]] = set()
    if sections:
        for sid, roll_no in (
            await db.execute(
                select(Enrollment.section_id, Enrollment.roll_number).where(
                    Enrollment.section_id.in_({s.id for s in sections.values()}),
                    Enrollment.status == "active",
                    Enrollment.roll_number.is_not(None),
                )
            )
        ).all():
            if roll_no is not None:
                taken_rolls.add((sid, roll_no))
        counts = dict(
            (
                await db.execute(
                    select(Enrollment.section_id, func.count())
                    .where(
                        Enrollment.section_id.in_({s.id for s in sections.values()}),
                        Enrollment.status == "active",
                    )
                    .group_by(Enrollment.section_id)
                )
            ).all()
        )
        for s in sections.values():
            capacity_left[s.id] = (
                None if s.capacity is None else s.capacity - int(counts.get(s.id, 0))
            )
    seen_numbers: dict[str, int] = {}
    seen_people: dict[tuple[str, date], int] = {}

    for i, raw in enumerate(raw_rows, start=2):  # row 1 is the header
        errs: list[ImportIssue] = []
        warns: list[ImportIssue] = []

        def err(field: str | None, msg: str, i: int = i, errs: list[ImportIssue] = errs) -> None:
            errs.append(ImportIssue(row=i, field=field, message=msg, severity="error"))

        def warn(field: str | None, msg: str, i: int = i, warns: list[ImportIssue] = warns) -> None:
            warns.append(ImportIssue(row=i, field=field, message=msg, severity="warning"))

        out: dict[str, Any] = {"row": i, "raw": {c: raw.get(c, "") for c in IMPORT_COLUMNS}}
        name = re.sub(r"\s+", " ", raw.get("full_name", "")).strip()
        if not (2 <= len(name) <= 120) or not re.match(NAME, name):
            err("full_name", "Full name is required (2 to 120 characters).")
        out["full_name"] = name
        number = raw.get("admission_number", "").strip()
        if number:
            if len(number) > 40 or not re.match(r"^[A-Za-z0-9/_.-]+$", number):
                err("admission_number", "Use letters, numbers and / _ . - only (max 40).")
            elif number in existing_numbers:
                err("admission_number", f"Admission number {number} already exists in your school.")
            elif number in seen_numbers:
                err("admission_number", f"Duplicate of row {seen_numbers[number]} in this file.")
            else:
                seen_numbers[number] = i
        elif not auto:
            err("admission_number", "Admission number is required (automatic numbering is off).")
        out["admission_number"] = number or None
        for field in ("date_of_birth", "admission_date"):
            v = raw.get(field, "").strip()
            out[field] = None
            if v:
                try:
                    d = parse_date(v)
                    if (
                        field == "date_of_birth"
                        and d
                        and not (date(1950, 1, 1) <= d <= date.today())
                    ):
                        raise ValueError("Enter a real date of birth.")
                    out[field] = d.isoformat() if d else None
                except ValueError as exc:
                    err(field, str(exc))
        g = raw.get("gender", "").strip().lower()
        out["gender"] = GENDERS.get(g) if g else None
        if g and g not in GENDERS:
            err("gender", "Use female, male, other or undisclosed.")
        bg = raw.get("blood_group", "").strip().upper().replace(" ", "")
        out["blood_group"] = bg or None
        if bg and bg not in BLOOD:
            err("blood_group", "Use A+, A-, B+, B-, AB+, AB-, O+ or O-.")
        for field, limit in (("address", 500), ("previous_school", 200), ("notes", 2000)):
            v = raw.get(field, "").strip()
            if len(v) > limit:
                err(field, f"Keep this under {limit} characters.")
            out[field] = v or None
        cls, sec = raw.get("class", "").strip(), raw.get("section", "").strip()
        out["section_id"], out["class_section"], out["roll_number"] = None, None, None
        if cls or sec:
            if not (cls and sec):
                err("section", "Give both class and section, or leave both empty.")
            elif year is None:
                err("class", "There's no active academic year to enroll into.")
            else:
                target = sections.get((cls.lower(), sec.lower()))
                out["class_section"] = f"{cls} · {sec}"
                if target is None:
                    err("section", f"No active section {sec} in {cls} for {year.name}.")
                else:
                    out["section_id"] = str(target.id)
                    left = capacity_left.get(target.id)
                    if left is not None:
                        if left <= 0:
                            warn("section", f"{cls} · {sec} is over capacity.")
                        capacity_left[target.id] = left - 1
        roll = raw.get("roll_number", "").strip()
        if roll:
            if not (roll.isascii() and roll.isdigit() and len(roll) <= 4) or not (
                1 <= int(roll) <= 9999
            ):
                err("roll_number", "Roll number must be a whole number from 1 to 9999.")
            elif out["section_id"]:
                key = (uuid.UUID(out["section_id"]), int(roll))
                if key in taken_rolls:
                    err(
                        "roll_number",
                        f"Roll number {roll} is already used in {out['class_section']}.",
                    )
                else:
                    taken_rolls.add(key)
                    out["roll_number"] = int(roll)
            else:
                err("roll_number", "A roll number needs a class and section.")
        dob = out.get("date_of_birth")
        if name and dob:
            person = (name.lower(), date.fromisoformat(dob))
            if person in existing_people:
                warn("full_name", "A student with this name and date of birth already exists.")
            elif person in seen_people:
                warn("full_name", f"Same name and date of birth as row {seen_people[person]}.")
            else:
                seen_people[person] = i
        out["status"] = "error" if errs else ("warning" if warns else "ok")
        issues.extend(errs + warns)
        rows.append(out)
    return rows, issues


def preview_out(b: ImportBatch, issues: list[ImportIssue] | None = None) -> ImportPreview:
    issue_list = issues if issues is not None else [ImportIssue(**x) for x in b.errors]
    rows = b.rows or []
    return ImportPreview(
        id=b.id,
        status=b.status,
        file_name=b.file_name,
        total_rows=b.total_rows,
        valid_rows=b.valid_rows,
        error_rows=b.error_rows,
        warning_rows=sum(1 for r in rows if r.get("status") == "warning")
        if rows
        else int(b.summary.get("warning_rows", 0)),
        issues=issue_list[:500],
        rows=[
            ImportRowPreview(
                row=r["row"],
                admission_number=r.get("admission_number"),
                full_name=r.get("full_name"),
                class_section=r.get("class_section"),
                status=r["status"],
            )
            for r in rows[:500]
        ],
        expires_at=b.expires_at,
        summary=b.summary,
    )


@router.post("/students/import/preview", response_model=ImportPreview, status_code=201)
async def import_preview(
    body: ImportPreviewRequest, principal: Principal = Depends(require(MANAGE))
) -> ImportPreview:
    try:
        header, raw_rows = csvio.read_csv(body.csv_text, max_rows=MAX_IMPORT_ROWS)
    except (ValueError, UnicodeError) as exc:
        raise AppError("invalid_csv", str(exc) or "The file couldn't be read as CSV.", 422) from exc
    missing = [c for c in ("full_name",) if c not in header]
    if missing:
        raise AppError(
            "invalid_csv",
            "The header row must include full_name. Download the template to see every column.",
            422,
            {"missing": missing},
        )
    unknown = [h for h in header if h and h not in IMPORT_COLUMNS]
    if not raw_rows:
        raise AppError("invalid_csv", "The file has a header but no student rows.", 422)
    async with tenant(principal) as db:
        await retention.erase_expired_previews(db)
        year = await ops.resolve_year(db, body.academic_year_id, required=False)
        if year is not None and year.status == "closed":
            raise AppError("year_closed", "You can't import into a closed academic year.", 409)
        settings = await ops.get_settings_row(db, principal.school_id)
        rows, issues = await validate_import(db, raw_rows, year, settings.admission_auto)
        if unknown:
            issues.insert(
                0,
                ImportIssue(
                    row=1,
                    field=None,
                    message=f"Ignored unknown columns: {', '.join(unknown)}.",
                    severity="warning",
                ),
            )
        errors = sum(1 for r in rows if r["status"] == "error")
        b = ImportBatch(
            school_id=principal.school_id,
            kind="students",
            status="previewed",
            file_name=body.file_name,
            academic_year_id=year.id if year else None,
            total_rows=len(rows),
            valid_rows=len(rows) - errors,
            error_rows=errors,
            rows=rows,
            errors=[i.model_dump() for i in issues[:2000]],
            summary={"warning_rows": sum(1 for r in rows if r["status"] == "warning")},
            created_by=principal.user_id,
            expires_at=datetime.now(UTC) + timedelta(hours=24),
        )
        db.add(b)
        await db.flush()
        record_tenant(
            db,
            school_id=principal.school_id,
            actor=principal.actor(),
            action="student_import.previewed",
            entity_type="import_batch",
            entity_id=b.id,
            metadata={"rows": len(rows), "errors": errors},
        )
        return preview_out(b, issues)


async def _batch(db: AsyncSession, batch_id: uuid.UUID, lock: bool = False) -> ImportBatch:
    stmt = select(ImportBatch).where(ImportBatch.id == batch_id)
    if lock:
        stmt = stmt.with_for_update()
    b = (await db.execute(stmt)).scalar_one_or_none()
    if b is None:
        raise NotFoundError("That import doesn't exist.")
    return b


@router.get("/students/import/{batch_id}", response_model=ImportPreview)
async def import_get(
    batch_id: uuid.UUID, principal: Principal = Depends(require(MANAGE))
) -> ImportPreview:
    async with tenant(principal) as db:
        return preview_out(await _batch(db, batch_id))


@router.post("/students/import/{batch_id}/discard", response_model=ImportPreview)
async def import_discard(
    batch_id: uuid.UUID, principal: Principal = Depends(require(MANAGE))
) -> ImportPreview:
    async with tenant(principal) as db:
        b = await _batch(db, batch_id, lock=True)
        if b.status == "previewed":
            b.status, b.rows = "discarded", None
            await db.flush()
        return preview_out(b)


@router.post("/students/import/{batch_id}/commit", response_model=ImportPreview)
async def import_commit(
    batch_id: uuid.UUID, principal: Principal = Depends(require(MANAGE))
) -> ImportPreview:
    """Imports every valid row in ONE transaction: if anything fails, nothing is imported.
    Rows are re-validated against the database as it is now (it may have changed since the
    preview); rows with errors are skipped and reported."""
    try:
        async with tenant(principal) as db:
            b = await _batch(db, batch_id, lock=True)
            if b.status != "previewed":
                raise AppError("import_not_pending", f"This import was already {b.status}.", 409)
            if b.expires_at < datetime.now(UTC):
                raise AppError(
                    "import_expired", "This preview expired. Upload the file again.", 409
                )
            year = await db.get(AcademicYear, b.academic_year_id) if b.academic_year_id else None
            if year is not None and year.status == "closed":
                raise AppError("year_closed", "That academic year has been closed.", 409)
            settings = await ops.get_settings_row(db, principal.school_id)
            raw = [r["raw"] for r in (b.rows or [])]
            rows, issues = await validate_import(db, raw, year, settings.admission_auto)
            today = await ops.school_today(db, principal.school_id)
            good = [r for r in rows if r["status"] != "error"]
            given = frozenset(r["admission_number"] for r in good if r["admission_number"])
            missing = sum(1 for r in good if not r["admission_number"])
            numbers = iter(
                await next_admission_numbers(db, principal.school_id, missing, given)
                if missing
                else []
            )
            # Written in batches (students, then what refers to them): a 2,000-row file takes
            # a few dozen statements instead of many thousands.
            new = [
                (
                    r,
                    Student(
                        school_id=principal.school_id,
                        admission_number=r["admission_number"] or next(numbers),
                        full_name=r["full_name"],
                        date_of_birth=date.fromisoformat(r["date_of_birth"])
                        if r["date_of_birth"]
                        else None,
                        gender=r["gender"],
                        admission_date=date.fromisoformat(r["admission_date"])
                        if r["admission_date"]
                        else today,
                        address=r["address"],
                        blood_group=r["blood_group"],
                        previous_school=r["previous_school"],
                        notes=r["notes"],
                        created_by=principal.user_id,
                        status_changed_at=datetime.now(UTC),
                    ),
                )
                for r in good
            ]
            db.add_all([s for _, s in new])
            await db.flush()  # assigns the ids used below
            created, enrolled = len(new), 0
            for r, s in new:
                admitted = s.admission_date or today
                event(
                    db,
                    principal,
                    s.id,
                    "imported",
                    admitted,
                    to_status="active",
                    batch=str(b.id),
                )
                if r["section_id"] and year is not None:
                    enrolled_on = enrol_from(s.admission_date, year, today)
                    db.add(
                        Enrollment(
                            school_id=principal.school_id,
                            student_id=s.id,
                            academic_year_id=year.id,
                            section_id=uuid.UUID(r["section_id"]),
                            roll_number=r["roll_number"],
                            enrolled_on=enrolled_on,
                            created_by=principal.user_id,
                        )
                    )
                    event(
                        db,
                        principal,
                        s.id,
                        "enrolled",
                        enrolled_on,
                        academic_year=year.name,
                        section_id=r["section_id"],
                        from_section_id=None,
                        roll_number=r["roll_number"],
                    )
                    enrolled += 1
            await db.flush()
            skipped = sum(1 for r in rows if r["status"] == "error")
            b.status, b.rows = "committed", None  # don't keep a second copy of personal data
            b.committed_by, b.committed_at = principal.user_id, datetime.now(UTC)
            b.errors = [i.model_dump() for i in issues[:2000]]
            b.valid_rows, b.error_rows = len(rows) - skipped, skipped
            b.summary = {
                **b.summary,
                "created": created,
                "enrolled": enrolled,
                "skipped": skipped,
                "warning_rows": sum(1 for r in rows if r["status"] == "warning"),
            }
            await db.flush()
            record_tenant(
                db,
                school_id=principal.school_id,
                actor=principal.actor(),
                action="student_import.committed",
                entity_type="import_batch",
                entity_id=b.id,
                metadata={"created": created, "enrolled": enrolled, "skipped": skipped},
            )
            return preview_out(b, issues)
    except (IntegrityError, DBAPIError) as exc:
        raise AppError(
            "import_failed",
            "Nothing was imported: the data changed while importing. Preview the file again.",
            409,
        ) from exc


async def _refuse_over_capacity(db: AsyncSession, section: Section) -> None:
    if not section.capacity:
        return
    count = (
        await db.execute(
            select(func.count())
            .select_from(Enrollment)
            .where(Enrollment.section_id == section.id, Enrollment.status == "active")
        )
    ).scalar_one()
    if count > section.capacity:
        raise AppError(
            "section_full",
            f"Nobody was moved: the section holds {section.capacity} students and would have "
            f"{count}.",
            409,
        )


# ---- promotion (declared before /students/{id} routes) ---------------------------------------


@router.post("/students/promote", response_model=PromoteResult)
async def promote(
    body: PromoteRequest, principal: Principal = Depends(require(MANAGE))
) -> PromoteResult:
    """Move students from a section of one academic year to a section of a later year
    (promoted to the next class, or detained in the same class). All or nothing."""
    try:
        async with tenant(principal) as db:
            src = await db.get(Section, body.from_section_id)
            if src is None:
                raise NotFoundError("The source section doesn't exist.")
            dst, dst_year = await check_section_for_enrollment(db, body.to_section_id)
            check_effective(body.effective_on, dst_year)
            src_year = await db.get(AcademicYear, src.academic_year_id)
            assert src_year is not None
            if dst_year.id == src_year.id or dst_year.starts_on <= src_year.starts_on:
                raise AppError(
                    "invalid_promotion", "Promote into a section of a later academic year.", 422
                )
            today = await ops.school_today(db, principal.school_id)
            effective = body.effective_on or max(today, dst_year.starts_on)
            moved, skipped = 0, []
            for sid in dict.fromkeys(body.student_ids):
                s = (
                    await db.execute(select(Student).where(Student.id == sid).with_for_update())
                ).scalar_one_or_none()
                if s is None:
                    skipped.append({"student_id": str(sid), "reason": "not found"})
                    continue
                current = await ops.active_enrollment(db, s.id, src_year.id)
                if current is None or current.section_id != src.id:
                    skipped.append({"student_id": str(sid), "reason": "not in the source section"})
                    continue
                if s.status != "active":
                    skipped.append({"student_id": str(sid), "reason": f"student is {s.status}"})
                    continue
                if await ops.active_enrollment(db, s.id, dst_year.id) is not None:
                    skipped.append({"student_id": str(sid), "reason": "already enrolled next year"})
                    continue
                current.status, current.end_reason = "ended", body.outcome
                # Exclusive end: on the source register through today (or the year's end).
                last_day = min(today, src_year.ends_on)
                current.ended_on = max(current.enrolled_on, last_day + timedelta(days=1))
                current.ended_by = principal.user_id
                db.add(
                    Enrollment(
                        school_id=principal.school_id,
                        student_id=s.id,
                        academic_year_id=dst_year.id,
                        section_id=dst.id,
                        enrolled_on=effective,
                        created_by=principal.user_id,
                    )
                )
                await db.flush()
                event(
                    db,
                    principal,
                    s.id,
                    body.outcome,
                    effective,
                    from_section_id=src.id,
                    section_id=dst.id,
                    academic_year=dst_year.name,
                )
                moved += 1
            if moved:  # counts the students just added; over capacity undoes everything
                await _refuse_over_capacity(db, dst)
            record_tenant(
                db,
                school_id=principal.school_id,
                actor=principal.actor(),
                action=f"students.{body.outcome}",
                entity_type="section",
                entity_id=src.id,
                metadata={"to_section": str(dst.id), "moved": moved, "skipped": len(skipped)},
            )
            return PromoteResult(moved=moved, skipped=skipped)
    except (IntegrityError, DBAPIError) as exc:
        raise ops.conflict(exc, CONFLICTS) from exc


# ---- single student -----------------------------------------------------------------------


@router.get("/students/{student_id}", response_model=StudentDetail)
async def get_student(
    student_id: uuid.UUID, principal: Principal = Depends(require(MANAGE))
) -> StudentDetail:
    async with tenant(principal) as db:
        return await student_detail(db, await _load(db, student_id))


@router.patch("/students/{student_id}", response_model=StudentDetail)
async def update_student(
    student_id: uuid.UUID, body: StudentUpdate, principal: Principal = Depends(require(MANAGE))
) -> StudentDetail:
    try:
        async with tenant(principal) as db:
            s = await _load(db, student_id, lock=True)
            changes = body.model_dump(exclude_unset=True)
            for required in ("full_name", "admission_number"):
                if required in changes and changes[required] is None:
                    changes.pop(required)
            if (
                "admission_number" in changes
                and changes["admission_number"] != s.admission_number
                and s.user_id
            ):
                raise AppError(
                    "admission_number_locked",
                    "This student has a sign-in tied to the admission number, so it can't change.",
                    409,
                )
            changed = sorted(k for k, v in changes.items() if getattr(s, k) != v)
            for k in changed:
                setattr(s, k, changes[k])
            s.updated_by = principal.user_id
            await db.flush()
            if changed:
                audit(principal, db, "student.updated", s.id, fields=changed)
            return await student_detail(db, s)
    except (IntegrityError, DBAPIError) as exc:
        raise ops.conflict(exc, CONFLICTS) from exc


@router.post("/students/{student_id}/enrollment", response_model=StudentDetail)
async def set_enrollment(
    student_id: uuid.UUID, body: EnrollRequest, principal: Principal = Depends(require(MANAGE))
) -> StudentDetail:
    """Enroll into a section, or move to another section of the same year (history kept)."""
    try:
        async with tenant(principal) as db:
            await lock_section(db, body.section_id)
            s = await _load(db, student_id, lock=True)
            if s.status != "active":
                raise AppError(
                    "student_not_active", f"A {s.status} student can't be enrolled.", 409
                )
            current_section = None
            section = await db.get(Section, body.section_id)
            if section is not None:
                cur = await ops.active_enrollment(db, s.id, section.academic_year_id)
                current_section = cur.section_id if cur else None
            if current_section == body.section_id:
                section, year = section, await db.get(AcademicYear, section.academic_year_id)  # type: ignore[union-attr]
                assert section is not None and year is not None
            else:
                section, year = await check_section_for_enrollment(db, body.section_id)
            check_effective(body.effective_on, year)
            today = await ops.school_today(db, principal.school_id)
            effective = body.effective_on or max(today, year.starts_on)
            result = await enroll(
                db, principal, s, section, year, body.roll_number, effective, body.reason
            )
            audit(principal, db, f"student.{result}", s.id, section=str(section.id))
            return await student_detail(db, s)
    except (IntegrityError, DBAPIError) as exc:
        raise ops.conflict(exc, CONFLICTS) from exc


@router.post("/students/{student_id}/lifecycle", response_model=StudentDetail)
async def lifecycle(
    student_id: uuid.UUID, body: LifecycleRequest, principal: Principal = Depends(require(MANAGE))
) -> StudentDetail:
    async with tenant(principal) as db:
        s = await _load(db, student_id, lock=True)
        new_status, allowed, event_name = LIFECYCLE[body.action]
        if s.status not in allowed:
            raise AppError(
                "invalid_transition", f"A {s.status} student can't be marked {new_status}.", 409
            )
        today = await ops.school_today(db, principal.school_id)
        effective = body.effective_on or today
        ended = 0
        if body.action in END_REASON:
            for e in (
                await db.execute(
                    select(Enrollment).where(
                        Enrollment.student_id == s.id, Enrollment.status == "active"
                    )
                )
            ).scalars():
                e.status, e.end_reason = "ended", END_REASON[body.action]
                e.ended_on, e.ended_by = max(e.enrolled_on, effective), principal.user_id
                ended += 1
        login_suspended = False
        if s.user_id and new_status != "active":
            m = (
                await db.execute(
                    select(Membership).where(
                        Membership.user_id == s.user_id,
                        Membership.role == "student",
                        Membership.status.in_(("active", "invited")),
                    )
                )
            ).scalar_one_or_none()
            if m is not None:
                m.status, m.suspended_at = "suspended", datetime.now(UTC)
                login_suspended = True
        old = s.status
        s.status, s.status_changed_at, s.updated_by = (
            new_status,
            datetime.now(UTC),
            principal.user_id,
        )
        await db.flush()
        event(
            db,
            principal,
            s.id,
            event_name,
            effective,
            from_status=old,
            to_status=new_status,
            reason=body.reason,
            enrollments_ended=ended,
            login_suspended=login_suspended,
        )
        audit(principal, db, f"student.{event_name}", s.id, from_status=old, to_status=new_status)
        return await student_detail(db, s)


# ---- photos ------------------------------------------------------------------------------


def sniff_image(data: bytes) -> str | None:
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    return None


@router.put("/students/{student_id}/photo", response_model=StudentDetail)
async def upload_photo(
    student_id: uuid.UUID, body: PhotoUpload, principal: Principal = Depends(require(MANAGE))
) -> StudentDetail:
    """JPEG, PNG or WebP up to 512 KB. The type is decided from the bytes, not a claim, and
    EXIF/XMP metadata (GPS, device, time) is stripped before storing."""
    try:
        data = base64.b64decode(body.content_base64.split(",")[-1], validate=True)
    except ValueError as exc:
        raise AppError("invalid_photo", "The photo couldn't be read.", 422) from exc
    if not data or len(data) > PHOTO_MAX:
        raise AppError("photo_too_large", "Photos must be smaller than 512 KB.", 422)
    kind = sniff_image(data)
    if kind is None:
        raise AppError("invalid_photo", "Upload a JPEG, PNG or WebP image.", 422)
    try:
        # Never store location/device metadata from a phone camera (personal data).
        data = images.strip_metadata(data, kind)
    except images.ImageMetadataError as exc:
        raise AppError("invalid_photo", "The photo couldn't be read.", 422) from exc
    async with tenant(principal) as db:
        s = await _load(db, student_id, lock=True)
        photo = (
            await db.execute(select(StudentPhoto).where(StudentPhoto.student_id == s.id))
        ).scalar_one_or_none()
        if photo is None:
            photo = StudentPhoto(school_id=principal.school_id, student_id=s.id)
            db.add(photo)
        photo.content_type, photo.data, photo.byte_size = kind, data, len(data)
        photo.sha256, photo.uploaded_by = hashlib.sha256(data).hexdigest(), principal.user_id
        await db.flush()
        audit(principal, db, "student.photo_updated", s.id, bytes=len(data))
        return await student_detail(db, s)


@router.get("/students/{student_id}/photo")
async def get_photo(student_id: uuid.UUID, principal: Principal = Depends(require())) -> Response:
    """Visible to admins, the student's teachers, verified guardians and the student."""
    async with tenant(principal) as db:
        await require_student_visible(db, principal, student_id)
        photo = (
            await db.execute(select(StudentPhoto).where(StudentPhoto.student_id == student_id))
        ).scalar_one_or_none()
        if photo is None:
            raise NotFoundError("No photo yet.")
        return Response(
            content=photo.data,
            media_type=photo.content_type,
            headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"},
        )


async def require_student_visible(
    db: AsyncSession, principal: Principal, student_id: uuid.UUID
) -> Student:
    """Resource check shared by student-scoped reads (photo, attendance history)."""
    perms = principal.permissions
    if MANAGE in perms or "attendance.read.school" in perms:
        return await _load(db, student_id)
    if "students.read.assigned_classes" in perms and principal.membership:
        year_id = await ops.active_year_id(db)
        sections = await ops.teacher_section_ids(db, principal.membership.id, year_id)
        if await ops.student_in_sections(db, student_id, sections):
            return await _load(db, student_id)
        raise NotFoundError
    if "students.read.linked_children" in perms:
        return await ops.require_linked_student(db, principal, student_id)
    if "attendance.read.self" in perms:
        own = await ops.own_student(db, principal)
        if own.id == student_id:
            return own
    raise NotFoundError
