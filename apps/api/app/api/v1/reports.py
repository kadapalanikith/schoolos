"""J. Reports and exports. Each report returns a generic table (title, columns, rows) as
JSON — rendered by the web app as a printable page — or as CSV (`format=csv`) with
spreadsheet formula injection neutralised. Admins (school.reports.read) see every report;
teachers may export the class list and monthly register of their own sections."""

import calendar
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.academics import teacher_names
from app.api.v1.attendance import (
    build_section_summary,
    build_student_attendance,
    roster_students,
    session_outs,
)
from app.api.v1.school import tenant
from app.api.v1.students import require_student_visible
from app.api.v1.timetable import published_version, slot_outs
from app.auth.principal import Principal, require
from app.core.errors import AppError, ForbiddenError
from app.models import (
    AttendanceRecord,
    AttendanceSession,
    Enrollment,
    GuardianLink,
    LeaveRequest,
    Membership,
    Period,
    Section,
    StaffProfile,
    Student,
    Subject,
    TeachingAssignment,
    TimetableSlot,
    User,
)
from app.schemas.ops import Report
from app.services import csvio, ops
from app.services.audit import record_tenant

router = APIRouter(prefix="/reports", tags=["reports"])

ADMIN = "school.reports.read"
Format = Literal["json", "csv"]
LETTER = {"present": "P", "absent": "A", "late": "L", "excused": "E"}
DAYS = {1: "Mon", 2: "Tue", 3: "Wed", 4: "Thu", 5: "Fri", 6: "Sat", 7: "Sun"}


async def _emit(
    db: AsyncSession,
    principal: Principal,
    kind: str,
    title: str,
    subtitle: str | None,
    columns: list[str],
    rows: list[list[Any]],
    fmt: Format,
    notes: list[str] | None = None,
) -> Report | Response:
    record_tenant(
        db,
        school_id=principal.school_id,
        actor=principal.actor(),
        action="report.generated",
        entity_type="report",
        entity_id=kind,
        metadata={"format": fmt, "rows": len(rows)},
    )
    if fmt == "csv":
        stamp = datetime.now(UTC).strftime("%Y%m%d")
        return csvio.csv_response(f"{kind}-{stamp}.csv", columns, rows)
    school = principal.membership.school_name if principal.membership else ""
    return Report(
        kind=kind,
        title=title,
        subtitle=subtitle,
        school_name=school,
        generated_at=datetime.now(UTC),
        columns=columns,
        rows=[[v.isoformat() if isinstance(v, date) else v for v in r] for r in rows],
        notes=notes or [],
    )


async def _section_for_report(
    db: AsyncSession, principal: Principal, section_id: uuid.UUID
) -> Section:
    if ADMIN in principal.permissions:
        s = await db.get(Section, section_id)
        if s is None:
            from app.core.errors import NotFoundError

            raise NotFoundError("That section doesn't exist.")
        return s
    if "attendance.read.assigned_classes" not in principal.permissions:
        raise ForbiddenError
    return await ops.require_section_access(db, principal, section_id)


def _range(
    date_from: date | None, date_to: date | None, today: date, default_days: int = 30
) -> tuple[date, date]:
    end = date_to or today
    start = date_from or end - timedelta(days=default_days)
    if start > end or (end - start).days > 400:
        raise AppError("invalid_range", "Choose a valid range of at most 400 days.", 422)
    return start, end


# ---- directories -------------------------------------------------------------------------------


@router.get("/students", response_model=Report)
async def students_report(
    status: Literal[
        "active", "inactive", "transferred", "withdrawn", "graduated", "all"
    ] = "active",
    section_id: uuid.UUID | None = None,
    format: Format = "json",
    principal: Principal = Depends(require(ADMIN)),
) -> Report | Response:
    async with tenant(principal) as db:
        year_id = await ops.active_year_id(db)
        stmt = select(Student, Enrollment).outerjoin(
            Enrollment,
            (Enrollment.student_id == Student.id)
            & (Enrollment.status == "active")
            & (Enrollment.academic_year_id == year_id),
        )
        if status != "all":
            stmt = stmt.where(Student.status == status)
        if section_id:
            stmt = stmt.where(Enrollment.section_id == section_id)
        rows = (await db.execute(stmt.order_by(func.lower(Student.full_name)))).all()
        infos = await ops.section_infos(db, {e.section_id for _, e in rows if e})
        out = [
            [
                s.admission_number,
                s.full_name,
                infos[e.section_id].label if e else "",
                e.roll_number if e else "",
                s.gender or "",
                s.date_of_birth,
                s.admission_date,
                s.status,
            ]
            for s, e in rows
        ]
        return await _emit(
            db,
            principal,
            "student-directory",
            "Student directory",
            f"Status: {status}",
            [
                "Admission no.",
                "Name",
                "Class · Section",
                "Roll",
                "Gender",
                "Date of birth",
                "Admitted",
                "Status",
            ],
            out,
            format,
        )


@router.get("/class-list", response_model=Report)
async def class_list(
    section_id: uuid.UUID, format: Format = "json", principal: Principal = Depends(require())
) -> Report | Response:
    async with tenant(principal) as db:
        section = await _section_for_report(db, principal, section_id)
        info = (await ops.section_infos(db, {section.id}))[section.id]
        today = await ops.school_today(db, principal.school_id)
        students = await roster_students(db, section.id, today)
        guardians: dict[uuid.UUID, list[str]] = {}
        if students:
            for g, u in (
                await db.execute(
                    select(GuardianLink, User)
                    .join(Membership, Membership.id == GuardianLink.parent_membership_id)
                    .join(User, User.id == Membership.user_id)
                    .where(
                        GuardianLink.student_id.in_([s.id for s, _ in students]),
                        GuardianLink.status == "verified",
                    )
                )
            ).all():
                guardians.setdefault(g.student_id, []).append(f"{u.full_name} ({g.relationship})")
        teacher = (
            (await teacher_names(db, {section.class_teacher_membership_id})).get(
                section.class_teacher_membership_id
            )
            if section.class_teacher_membership_id
            else None
        )
        rows = [
            [
                e.roll_number or "",
                s.admission_number,
                s.full_name,
                s.gender or "",
                s.date_of_birth,
                "; ".join(guardians.get(s.id, [])),
            ]
            for s, e in students
        ]
        return await _emit(
            db,
            principal,
            "class-list",
            f"Class list — {info.label}",
            f"Class teacher: {teacher or 'not assigned'} · {len(rows)} students",
            ["Roll", "Admission no.", "Name", "Gender", "Date of birth", "Verified guardians"],
            rows,
            format,
        )


@router.get("/teacher-assignments", response_model=Report)
async def teacher_assignments(
    format: Format = "json", principal: Principal = Depends(require(ADMIN))
) -> Report | Response:
    async with tenant(principal) as db:
        year_id = await ops.active_year_id(db)
        rows: list[list[Any]] = []
        if year_id:
            assignments = list(
                (
                    await db.execute(
                        select(TeachingAssignment).where(
                            TeachingAssignment.academic_year_id == year_id,
                            TeachingAssignment.status == "active",
                        )
                    )
                ).scalars()
            )
            infos = await ops.section_infos(db, year_id=year_id)
            ids = {a.teacher_membership_id for a in assignments} | {
                i.class_teacher_membership_id
                for i in infos.values()
                if i.class_teacher_membership_id
            }
            names = await teacher_names(db, ids)
            emp = (
                dict(
                    (
                        await db.execute(
                            select(StaffProfile.membership_id, StaffProfile.employee_id).where(
                                StaffProfile.membership_id.in_(ids)
                            )
                        )
                    ).all()
                )
                if ids
                else {}
            )
            subjects = dict((await db.execute(select(Subject.id, Subject.name))).all())
            for a in assignments:
                rows.append(
                    [
                        names.get(a.teacher_membership_id, "—"),
                        emp.get(a.teacher_membership_id) or "",
                        infos[a.section_id].label,
                        subjects.get(a.subject_id, ""),
                        "Subject teacher",
                        a.starts_on,
                    ]
                )
            for i in infos.values():
                if i.class_teacher_membership_id:
                    rows.append(
                        [
                            names.get(i.class_teacher_membership_id, "—"),
                            emp.get(i.class_teacher_membership_id) or "",
                            i.label,
                            "",
                            "Class teacher",
                            "",
                        ]
                    )
            rows.sort(key=lambda r: (str(r[0]).lower(), str(r[2]), str(r[3])))
        return await _emit(
            db,
            principal,
            "teacher-assignments",
            "Teacher assignments",
            None,
            ["Teacher", "Employee ID", "Class · Section", "Subject", "Role", "Since"],
            rows,
            format,
        )


# ---- attendance ------------------------------------------------------------------------------


@router.get("/attendance/daily", response_model=Report)
async def attendance_daily(
    on: date | None = Query(None, alias="date"),
    format: Format = "json",
    principal: Principal = Depends(require(ADMIN)),
) -> Report | Response:
    async with tenant(principal) as db:
        day = on or await ops.school_today(db, principal.school_id)
        year_id = await ops.active_year_id(db)
        infos = (
            {
                k: v
                for k, v in (await ops.section_infos(db, year_id=year_id)).items()
                if v.status == "active"
            }
            if year_id
            else {}
        )
        sessions = list(
            (
                await db.execute(
                    select(AttendanceSession)
                    .outerjoin(Period, Period.id == AttendanceSession.period_id)
                    .where(AttendanceSession.session_date == day)
                    .order_by(Period.sequence.asc().nulls_first())
                )
            ).scalars()
        )
        first: dict[uuid.UUID, AttendanceSession] = {}
        for s in sessions:
            first.setdefault(s.section_id, s)
        outs = {o.section_id: o for o in await session_outs(db, list(first.values()))}
        rows = []
        for info in ops.sorted_sections(infos):
            o = outs.get(info.id)
            total = len(await roster_students(db, info.id, day))
            if o is None:
                rows.append([info.label, total, 0, "", "", "", "", "", "Not taken"])
                continue
            c = o.counts
            counted = c.present + c.late + c.absent
            rate = round(100 * (c.present + c.late) / counted, 1) if counted else ""
            rows.append(
                [
                    info.label,
                    total,
                    c.marked,
                    c.present,
                    c.absent,
                    c.late,
                    c.excused,
                    rate,
                    o.status.title(),
                ]
            )
        return await _emit(
            db,
            principal,
            "attendance-daily",
            "Daily attendance",
            day.strftime("%A, %d %B %Y"),
            [
                "Class · Section",
                "Students",
                "Marked",
                "Present",
                "Absent",
                "Late",
                "Excused",
                "Rate %",
                "Register",
            ],
            rows,
            format,
            [
                "Rate % = (present + late) / (present + late + absent); "
                "excused days are not counted."
            ],
        )


@router.get("/attendance/monthly", response_model=Report)
async def attendance_monthly(
    section_id: uuid.UUID,
    month: str = Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
    format: Format = "json",
    principal: Principal = Depends(require()),
) -> Report | Response:
    """The register: one column per day (P/A/L/E), totals and percentage per student.
    In period mode a day shows the earliest period's status."""
    async with tenant(principal) as db:
        section = await _section_for_report(db, principal, section_id)
        info = (await ops.section_infos(db, {section.id}))[section.id]
        y, m = int(month[:4]), int(month[5:])
        start, end = date(y, m, 1), date(y, m, calendar.monthrange(y, m)[1])
        sessions = list(
            (
                await db.execute(
                    select(AttendanceSession)
                    .outerjoin(Period, Period.id == AttendanceSession.period_id)
                    .where(
                        AttendanceSession.section_id == section.id,
                        AttendanceSession.session_date.between(start, end),
                    )
                    .order_by(AttendanceSession.session_date, Period.sequence.asc().nulls_first())
                )
            ).scalars()
        )
        day_session: dict[date, uuid.UUID] = {}
        for s in sessions:
            day_session.setdefault(s.session_date, s.id)
        marks: dict[tuple[uuid.UUID, date], str] = {}
        if day_session:
            by_session = {v: k for k, v in day_session.items()}
            for sid, stu, st in (
                await db.execute(
                    select(
                        AttendanceRecord.session_id,
                        AttendanceRecord.student_id,
                        AttendanceRecord.status,
                    ).where(AttendanceRecord.session_id.in_(by_session.keys()))
                )
            ).all():
                marks[(stu, by_session[sid])] = st
        days = sorted(day_session)
        summary = await build_section_summary(db, principal.school_id, section, start, end)
        rows = []
        for r in summary.rows:
            statuses = [marks.get((r.student_id, d)) for d in days]
            letters = [LETTER.get(s, "") if s else "" for s in statuses]
            c = {k: sum(1 for s in statuses if s == k) for k in LETTER}
            counted = c["present"] + c["late"] + c["absent"]
            pct = round(100 * (c["present"] + c["late"]) / counted, 1) if counted else ""
            rows.append(
                [
                    r.roll_number or "",
                    r.full_name,
                    *letters,
                    c["present"],
                    c["absent"],
                    c["late"],
                    c["excused"],
                    pct,
                ]
            )
        return await _emit(
            db,
            principal,
            "attendance-monthly",
            f"Attendance register — {info.label}",
            start.strftime("%B %Y"),
            ["Roll", "Name", *[d.strftime("%d") for d in days], "P", "A", "L", "E", "%"],
            rows,
            format,
            ["P present · A absent · L late · E excused (approved leave)."],
        )


@router.get("/attendance/student", response_model=Report)
async def attendance_student(
    student_id: uuid.UUID,
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    format: Format = "json",
    principal: Principal = Depends(require(ADMIN)),
) -> Report | Response:
    async with tenant(principal) as db:
        student = await require_student_visible(db, principal, student_id)
        start, end = _range(date_from, date_to, await ops.school_today(db, principal.school_id), 90)
        att = await build_student_attendance(db, student, start, end)
        rows = [
            [
                d.session_date,
                d.period_name or "",
                d.subject_name or "",
                d.status,
                d.source,
                d.note or "",
            ]
            for d in att.days
        ]
        sm = att.summary
        return await _emit(
            db,
            principal,
            "student-attendance",
            f"Attendance history — {student.full_name}",
            f"{student.admission_number} · {att.section_label or 'not enrolled'} · "
            f"{start:%d %b %Y} to {end:%d %b %Y}",
            ["Date", "Period", "Subject", "Status", "Recorded by", "Note"],
            rows,
            format,
            [
                f"Present {sm.present} · Absent {sm.absent} · Late {sm.late} · "
                f"Excused {sm.excused} · Attendance "
                f"{sm.percent if sm.percent is not None else '—'}%"
            ],
        )


@router.get("/attendance/class-summary", response_model=Report)
async def class_summary(
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    format: Format = "json",
    principal: Principal = Depends(require(ADMIN)),
) -> Report | Response:
    async with tenant(principal) as db:
        start, end = _range(date_from, date_to, await ops.school_today(db, principal.school_id))
        year_id = await ops.active_year_id(db)
        infos = await ops.section_infos(db, year_id=year_id) if year_id else {}
        rows = []
        for info in ops.sorted_sections(infos):
            section = await db.get(Section, info.id)
            assert section is not None
            s = await build_section_summary(db, principal.school_id, section, start, end)
            tot = {
                k: sum(getattr(r.summary, k) for r in s.rows)
                for k in ("present", "absent", "late", "excused")
            }
            counted = tot["present"] + tot["late"] + tot["absent"]
            avg = round(100 * (tot["present"] + tot["late"]) / counted, 1) if counted else ""
            rows.append(
                [
                    info.label,
                    len(s.rows),
                    s.sessions,
                    tot["present"],
                    tot["absent"],
                    tot["late"],
                    tot["excused"],
                    avg,
                    sum(1 for r in s.rows if r.below_threshold),
                ]
            )
        settings = await ops.get_settings_row(db, principal.school_id)
        return await _emit(
            db,
            principal,
            "class-summary",
            "Class attendance summary",
            f"{start:%d %b %Y} to {end:%d %b %Y}",
            [
                "Class · Section",
                "Students",
                "Registers",
                "Present",
                "Absent",
                "Late",
                "Excused",
                "Attendance %",
                f"Below {settings.min_attendance_percent}%",
            ],
            rows,
            format,
        )


@router.get("/attendance/absence", response_model=Report)
async def absence_report(
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    format: Format = "json",
    principal: Principal = Depends(require(ADMIN)),
) -> Report | Response:
    """Students below the school's minimum attendance, with their absence count."""
    async with tenant(principal) as db:
        start, end = _range(date_from, date_to, await ops.school_today(db, principal.school_id))
        year_id = await ops.active_year_id(db)
        infos = await ops.section_infos(db, year_id=year_id) if year_id else {}
        settings = await ops.get_settings_row(db, principal.school_id)
        rows = []
        for info in ops.sorted_sections(infos):
            section = await db.get(Section, info.id)
            assert section is not None
            for r in (
                await build_section_summary(db, principal.school_id, section, start, end)
            ).rows:
                if r.below_threshold or (r.summary.absent and r.summary.percent is None):
                    rows.append(
                        [
                            r.full_name,
                            r.admission_number,
                            info.label,
                            r.summary.present + r.summary.late,
                            r.summary.absent,
                            r.summary.excused,
                            r.summary.percent if r.summary.percent is not None else "",
                        ]
                    )
        rows.sort(key=lambda r: (float(r[6]) if r[6] != "" else 0.0, -float(r[4])))  # type: ignore[arg-type]
        return await _emit(
            db,
            principal,
            "absence",
            f"Students below {settings.min_attendance_percent}% attendance",
            f"{start:%d %b %Y} to {end:%d %b %Y}",
            [
                "Name",
                "Admission no.",
                "Class · Section",
                "Attended",
                "Absent",
                "Excused",
                "Attendance %",
            ],
            rows,
            format,
        )


# ---- leave, timetable --------------------------------------------------------------------------


@router.get("/leave", response_model=Report)
async def leave_report(
    kind: Literal["student", "staff", "all"] = "all",
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    format: Format = "json",
    principal: Principal = Depends(require(ADMIN)),
) -> Report | Response:
    async with tenant(principal) as db:
        start, end = _range(date_from, date_to, await ops.school_today(db, principal.school_id), 90)
        stmt = select(LeaveRequest).where(
            LeaveRequest.ends_on >= start, LeaveRequest.starts_on <= end
        )
        if kind != "all":
            stmt = stmt.where(LeaveRequest.subject_kind == kind)
        from app.api.v1.leave import leave_outs

        items = await leave_outs(
            db, principal, list((await db.execute(stmt.order_by(LeaveRequest.starts_on))).scalars())
        )
        rows = [
            [
                i.subject_name,
                i.kind,
                i.section_label or "",
                i.category,
                i.starts_on,
                i.ends_on,
                i.days,
                i.status,
                i.requested_by_name or "",
                i.decided_by_name or "",
                i.decision_note or "",
            ]
            for i in items
        ]
        return await _emit(
            db,
            principal,
            "leave",
            "Leave report",
            f"{start:%d %b %Y} to {end:%d %b %Y}",
            [
                "Name",
                "Type",
                "Class · Section",
                "Category",
                "From",
                "To",
                "Days",
                "Status",
                "Requested by",
                "Decided by",
                "Note",
            ],
            rows,
            format,
        )


@router.get("/timetable", response_model=Report)
async def timetable_report(
    section_id: uuid.UUID | None = None,
    teacher_membership_id: uuid.UUID | None = None,
    format: Format = "json",
    principal: Principal = Depends(require(ADMIN)),
) -> Report | Response:
    async with tenant(principal) as db:
        year_id = await ops.active_year_id(db)
        version = await published_version(db, year_id)
        slots: list[TimetableSlot] = []
        subtitle = "No published timetable"
        if version:
            stmt = select(TimetableSlot).where(TimetableSlot.version_id == version.id)
            if section_id:
                stmt = stmt.where(TimetableSlot.section_id == section_id)
            if teacher_membership_id:
                stmt = stmt.where(TimetableSlot.teacher_membership_id == teacher_membership_id)
            slots = list((await db.execute(stmt)).scalars())
            subtitle = (
                f"{version.name} · published {version.published_at:%d %b %Y}"
                if version.published_at
                else version.name
            )
        rows = [
            [
                DAYS[s.weekday],
                s.period_name,
                f"{s.starts_at:%H:%M}-{s.ends_at:%H:%M}",
                s.section_label,
                s.subject_name,
                s.teacher_name,
                s.room_name or "",
            ]
            for s in await slot_outs(db, slots)
        ]
        return await _emit(
            db,
            principal,
            "timetable",
            "Timetable",
            subtitle,
            ["Day", "Period", "Time", "Class · Section", "Subject", "Teacher", "Room"],
            rows,
            format,
        )
