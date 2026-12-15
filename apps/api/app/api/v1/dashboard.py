"""I. Role dashboards. Every figure is computed from the school's real records at request
time; when there is no data the response says so (zeros, empty lists, setup checklist) —
nothing is invented."""

import uuid
from datetime import date, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.attendance import build_student_attendance, roster_counts, session_outs
from app.api.v1.config import closure_on, upcoming_events, year_out
from app.api.v1.leave import leave_outs
from app.api.v1.school import tenant
from app.api.v1.timetable import published_version, slot_outs
from app.auth.principal import Principal, require
from app.models import (
    AttendanceRecord,
    AttendanceSession,
    ClassSubject,
    Enrollment,
    GuardianLink,
    LeaveRequest,
    Membership,
    Period,
    SchoolClass,
    Section,
    Student,
    Subject,
    TimetableSlot,
    User,
)
from app.schemas.ops import (
    AdminDashboard,
    AttendanceCounts,
    ChildSummary,
    NamedCount,
    ParentDashboard,
    SetupItem,
    StudentDashboard,
    TeacherDashboard,
    TeacherPeriod,
    TeacherSectionToday,
)
from app.services import ops

router = APIRouter(prefix="/dashboard", tags=["dashboard"])


async def _day(db: AsyncSession, school_id: uuid.UUID) -> tuple[date, bool, str | None]:
    today = await ops.school_today(db, school_id)
    settings = await ops.get_settings_row(db, school_id)
    closure = await closure_on(db, today)
    return today, today.isoweekday() in settings.working_days and closure is None, closure


async def _count(db: AsyncSession, stmt: object) -> int:
    return int((await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one())  # type: ignore[attr-defined]


@router.get("/admin", response_model=AdminDashboard)
async def admin_dashboard(
    principal: Principal = Depends(require("attendance.read.school")),
) -> AdminDashboard:
    async with tenant(principal) as db:
        today, working, closure = await _day(db, principal.school_id)
        year = await ops.resolve_year(db, None, required=False)
        students_active = await _count(db, select(Student.id).where(Student.status == "active"))
        enrolled = (
            await _count(
                db,
                select(Enrollment.student_id)
                .join(Student, Student.id == Enrollment.student_id)
                .where(
                    Enrollment.academic_year_id == year.id,
                    Enrollment.status == "active",
                    Student.status == "active",
                ),
            )
            if year
            else 0
        )
        staff_active = await _count(
            db,
            select(Membership.id).where(
                Membership.role.in_(("school_admin", "teacher")), Membership.status == "active"
            ),
        )
        infos = (
            {
                k: v
                for k, v in (await ops.section_infos(db, year_id=year.id)).items()
                if v.status == "active"
            }
            if year
            else {}
        )
        sessions = (
            list(
                (
                    await db.execute(
                        select(AttendanceSession)
                        .outerjoin(Period, Period.id == AttendanceSession.period_id)
                        .where(AttendanceSession.session_date == today)
                        .order_by(Period.sequence.asc().nulls_first())
                    )
                ).scalars()
            )
            if infos
            else []
        )
        first: dict[uuid.UUID, AttendanceSession] = {}
        for s in sessions:
            first.setdefault(s.section_id, s)
        outs = await session_outs(db, list(first.values()))
        totals = AttendanceCounts(total=0, marked=0, present=0, absent=0, late=0, excused=0)
        for o in outs:
            for f in ("marked", "present", "absent", "late", "excused"):
                setattr(totals, f, getattr(totals, f) + getattr(o.counts, f))
        rosters = await roster_counts(db, infos, today)
        taken = {o.section_id: o.counts.total for o in outs}
        totals.total = sum(taken.get(i, rosters[i]) for i in infos)
        unmarked = [
            NamedCount(id=i.id, label=i.label)
            for i in ops.sorted_sections(infos)
            if i.id not in first
        ]
        absentees_rows = (
            (
                await db.execute(
                    select(Student, AttendanceRecord.session_id)
                    .join(AttendanceRecord, AttendanceRecord.student_id == Student.id)
                    .where(
                        AttendanceRecord.session_id.in_([s.id for s in first.values()]),
                        AttendanceRecord.status == "absent",
                    )
                    .order_by(Student.full_name)
                    .limit(25)
                )
            ).all()
            if first
            else []
        )
        section_of = {s.id: s.section_id for s in first.values()}
        absentees = [
            NamedCount(
                id=s.id,
                label=s.full_name,
                detail=infos[section_of[sid]].label if section_of[sid] in infos else None,
            )
            for s, sid in absentees_rows
        ]
        pending_student = await _count(
            db,
            select(LeaveRequest.id).where(
                LeaveRequest.status == "pending", LeaveRequest.subject_kind == "student"
            ),
        )
        pending_staff = await _count(
            db,
            select(LeaveRequest.id).where(
                LeaveRequest.status == "pending", LeaveRequest.subject_kind == "staff"
            ),
        )
        pending_links = await _count(
            db, select(GuardianLink.id).where(GuardianLink.status == "pending")
        )
        on_leave = (
            await db.execute(
                select(LeaveRequest.id, User.full_name, LeaveRequest.category)
                .join(Membership, Membership.id == LeaveRequest.staff_membership_id)
                .join(User, User.id == Membership.user_id)
                .where(
                    LeaveRequest.status == "approved",
                    LeaveRequest.subject_kind == "staff",
                    LeaveRequest.starts_on <= today,
                    LeaveRequest.ends_on >= today,
                )
            )
        ).all()
        checklist = await _checklist(db, year)
        return AdminDashboard(
            today=today,
            is_working_day=working,
            closure=closure,
            active_year=year_out(year) if year else None,
            students_active=students_active,
            students_unenrolled=max(0, students_active - enrolled) if year else students_active,
            staff_active=staff_active,
            sections=len(infos),
            attendance=totals,
            sections_marked=len(first),
            sections_unmarked=unmarked if working else [],
            absentees=absentees,
            pending_student_leave=pending_student,
            pending_staff_leave=pending_staff,
            pending_guardian_links=pending_links,
            staff_on_leave_today=[NamedCount(id=i, label=n, detail=c) for i, n, c in on_leave],
            upcoming_events=await upcoming_events(db, today),
            setup_checklist=checklist,
        )


async def _checklist(db: AsyncSession, year: object) -> list[SetupItem]:
    from app.models import TimetableVersion

    year_id = getattr(year, "id", None)

    async def exists(stmt: object) -> bool:
        return bool((await db.execute(stmt.limit(1))).first())  # type: ignore[attr-defined]

    items = [
        ("year", "Create and activate an academic year", year is not None, "/app/school/settings"),
        ("classes", "Add classes", await exists(select(SchoolClass.id)), "/app/school/classes"),
        (
            "sections",
            "Add sections for this year",
            bool(year_id)
            and await exists(select(Section.id).where(Section.academic_year_id == year_id)),
            "/app/school/classes",
        ),
        ("subjects", "Add subjects", await exists(select(Subject.id)), "/app/school/classes"),
        (
            "class_subjects",
            "Link subjects to classes",
            bool(year_id)
            and await exists(
                select(ClassSubject.id).where(ClassSubject.academic_year_id == year_id)
            ),
            "/app/school/classes",
        ),
        (
            "teachers",
            "Invite teachers",
            await exists(select(Membership.id).where(Membership.role == "teacher")),
            "/app/school/people",
        ),
        (
            "students",
            "Admit and enroll students",
            bool(year_id)
            and await exists(select(Enrollment.id).where(Enrollment.academic_year_id == year_id)),
            "/app/school/students",
        ),
        (
            "periods",
            "Set the bell schedule",
            bool(year_id)
            and await exists(select(Period.id).where(Period.academic_year_id == year_id)),
            "/app/timetable",
        ),
        (
            "timetable",
            "Publish a timetable",
            bool(year_id)
            and await exists(
                select(TimetableVersion.id).where(
                    TimetableVersion.academic_year_id == year_id,
                    TimetableVersion.status == "published",
                )
            ),
            "/app/timetable",
        ),
    ]
    return [SetupItem(id=i, label=label, done=done, href=href) for i, label, done, href in items]


@router.get("/teacher", response_model=TeacherDashboard)
async def teacher_dashboard(
    principal: Principal = Depends(require("attendance.read.assigned_classes")),
) -> TeacherDashboard:
    assert principal.membership is not None
    me = principal.membership.id
    async with tenant(principal) as db:
        today, working, closure = await _day(db, principal.school_id)
        settings = await ops.get_settings_row(db, principal.school_id)
        year_id = await ops.active_year_id(db)
        version = await published_version(db, year_id)
        slots = (
            list(
                (
                    await db.execute(
                        select(TimetableSlot).where(
                            TimetableSlot.version_id == version.id,
                            TimetableSlot.teacher_membership_id == me,
                            TimetableSlot.weekday == today.isoweekday(),
                        )
                    )
                ).scalars()
            )
            if version and working
            else []
        )
        section_ids = await ops.teacher_section_ids(db, me, year_id)
        sessions = (
            list(
                (
                    await db.execute(
                        select(AttendanceSession).where(
                            AttendanceSession.session_date == today,
                            AttendanceSession.section_id.in_(section_ids),
                        )
                    )
                ).scalars()
            )
            if section_ids
            else []
        )
        outs = {o.id: o for o in await session_outs(db, sessions)}
        by_period = {(s.section_id, s.period_id): s for s in sessions}
        periods = [
            TeacherPeriod(
                slot=slot,
                session_id=by_period[(slot.section_id, slot.period_id)].id
                if (slot.section_id, slot.period_id) in by_period
                else None,
                session_status=by_period[(slot.section_id, slot.period_id)].status
                if (slot.section_id, slot.period_id) in by_period
                else None,
            )
            for slot in await slot_outs(db, slots)
        ]
        infos = await ops.section_infos(db, section_ids)
        daily = {s.section_id: s for s in sessions if s.period_id is None}
        students = await roster_counts(db, infos, today)
        sections = []
        for info in ops.sorted_sections(infos):
            s = daily.get(info.id)
            sections.append(
                TeacherSectionToday(
                    section_id=info.id,
                    label=info.label,
                    is_class_teacher=info.class_teacher_membership_id == me,
                    student_count=students[info.id],
                    session_id=s.id if s else None,
                    session_status=s.status if s else None,
                    counts=outs[s.id].counts if s else None,
                )
            )
        class_sections = {i.id for i in infos.values() if i.class_teacher_membership_id == me}
        pending = 0
        if class_sections and settings.class_teacher_approves_leave:
            pending = await _count(
                db,
                select(LeaveRequest.id)
                .join(Enrollment, Enrollment.student_id == LeaveRequest.student_id)
                .where(
                    LeaveRequest.status == "pending",
                    Enrollment.section_id.in_(class_sections),
                    Enrollment.status == "active",
                ),
            )
        mine = list(
            (
                await db.execute(
                    select(LeaveRequest)
                    .where(
                        LeaveRequest.staff_membership_id == me,
                        LeaveRequest.ends_on >= today - timedelta(days=30),
                    )
                    .order_by(LeaveRequest.starts_on.desc())
                    .limit(5)
                )
            ).scalars()
        )
        return TeacherDashboard(
            today=today,
            is_working_day=working,
            closure=closure,
            attendance_mode=settings.attendance_mode,
            periods_today=periods,
            sections=sections,
            pending_leave_approvals=pending,
            my_leave=await leave_outs(db, principal, mine),
            upcoming_events=await upcoming_events(db, today),
        )


async def _year_start(db: AsyncSession, today: date) -> date:
    year = await ops.resolve_year(db, None, required=False)
    return year.starts_on if year else today - timedelta(days=60)


@router.get("/student", response_model=StudentDashboard)
async def student_dashboard(
    principal: Principal = Depends(require("attendance.read.self")),
) -> StudentDashboard:
    async with tenant(principal) as db:
        today, working, closure = await _day(db, principal.school_id)
        student = await ops.own_student(db, principal)
        year_id = await ops.active_year_id(db)
        e = await ops.active_enrollment(db, student.id, year_id)
        version = await published_version(db, year_id)
        slots = (
            list(
                (
                    await db.execute(
                        select(TimetableSlot).where(
                            TimetableSlot.version_id == version.id,
                            TimetableSlot.section_id == e.section_id,
                            TimetableSlot.weekday == today.isoweekday(),
                        )
                    )
                ).scalars()
            )
            if version and e and working
            else []
        )
        att = await build_student_attendance(db, student, await _year_start(db, today), today)
        today_rows = [d for d in att.days if d.session_date == today]
        return StudentDashboard(
            today=today,
            is_working_day=working,
            closure=closure,
            full_name=student.full_name,
            admission_number=student.admission_number,
            section_label=att.section_label,
            timetable_today=await slot_outs(db, slots),
            today_status=today_rows[-1].status if today_rows else None,
            attendance=att.summary,
            recent=att.days[:10],
            upcoming_events=await upcoming_events(db, today),
        )


@router.get("/parent", response_model=ParentDashboard)
async def parent_dashboard(
    principal: Principal = Depends(require("students.read.linked_children")),
) -> ParentDashboard:
    async with tenant(principal) as db:
        today, working, closure = await _day(db, principal.school_id)
        start = await _year_start(db, today)
        children = []
        ids = await ops.linked_student_ids(db, principal)
        for s in (
            (
                await db.execute(
                    select(Student).where(Student.id.in_(ids)).order_by(Student.full_name)
                )
            ).scalars()
            if ids
            else []
        ):
            att = await build_student_attendance(db, s, start, today)
            today_rows = [d for d in att.days if d.session_date == today]
            pending = await _count(
                db,
                select(LeaveRequest.id).where(
                    LeaveRequest.student_id == s.id, LeaveRequest.status == "pending"
                ),
            )
            children.append(
                ChildSummary(
                    student_id=s.id,
                    full_name=s.full_name,
                    admission_number=s.admission_number,
                    section_label=att.section_label,
                    today_status=today_rows[-1].status if today_rows else None,
                    attendance=att.summary,
                    pending_leave=pending,
                    recent_absences=[d for d in att.days if d.status == "absent"][:5],
                )
            )
        return ParentDashboard(
            today=today,
            is_working_day=working,
            closure=closure,
            children=children,
            upcoming_events=await upcoming_events(db, today),
        )
