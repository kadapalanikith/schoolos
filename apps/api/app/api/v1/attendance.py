"""G. Attendance — manual registers and QR check-in.

Rules:
- A register (session) belongs to one section and one school-local date (daily mode) or
  one period of that date (period mode). Opening is idempotent; the database guarantees
  one register per section/date(/period).
- Teachers work only with sections they are assigned to; admins with any section.
- The roster is the set of students whose enrollment in the section covers the date, so
  past registers stay correct after transfers and section changes.
- Writers serialise on the session row (FOR UPDATE for teachers, FOR SHARE for QR
  check-ins), so bulk marking and concurrent scans never lose or duplicate a record.
- After a register is closed, every change needs a reason and is kept as an append-only
  correction. Teachers can correct their own sections for 7 days; admins at any time.
- QR (TD-037): the code on the teacher's screen is a short-lived, HMAC-signed token bound
  to school + session; it rotates every few seconds and stops working when the session
  closes or its window ends. The code is never identity: attendance is recorded for the
  *authenticated* student who submits it, and only if they are on this register.
"""

import uuid
from collections import Counter
from collections.abc import Iterable
from datetime import UTC, date, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import exists, func, or_, select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.config import closure_on
from app.api.v1.school import tenant
from app.auth.principal import Principal, require
from app.core import ratelimit
from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.models import (
    AcademicYear,
    AttendanceCorrection,
    AttendanceRecord,
    AttendanceSession,
    Enrollment,
    LeaveRequest,
    Period,
    Section,
    Student,
    Subject,
    User,
)
from app.schemas.ops import (
    AttendanceCounts,
    AttendanceOverview,
    AttendanceSummary,
    CloseRequest,
    CorrectionOut,
    CorrectionRequest,
    OverviewRow,
    QrCheckIn,
    QrCheckInResult,
    QrToken,
    RecordOut,
    RecordsUpdate,
    RosterEntry,
    SectionSummary,
    SectionSummaryRow,
    SessionDetail,
    SessionOpen,
    SessionOut,
    StudentAttendance,
    StudentAttendanceDay,
)
from app.services import ops, qr
from app.services.audit import record_tenant, record_tenant_now

router = APIRouter(prefix="/attendance", tags=["attendance"])
me_router = APIRouter(prefix="/me", tags=["me"])

TEACHER_BACKDATE_DAYS = 7
READ_ANY = frozenset({"attendance.read.school", "attendance.read.assigned_classes"})


# ---- shared helpers --------------------------------------------------------------------------


async def roster_students(
    db: AsyncSession, section_id: uuid.UUID, on: date
) -> list[tuple[Student, Enrollment]]:
    rows = (
        await db.execute(
            select(Student, Enrollment)
            .join(Enrollment, Enrollment.student_id == Student.id)
            .where(
                Enrollment.section_id == section_id,
                Enrollment.enrolled_on <= on,
                or_(Enrollment.ended_on.is_(None), Enrollment.ended_on > on),
            )
            .order_by(Enrollment.roll_number.asc().nulls_last(), func.lower(Student.full_name))
        )
    ).all()
    seen: set[uuid.UUID] = set()
    out = []
    for s, e in rows:  # a same-day section change could list a student twice
        if s.id not in seen:
            seen.add(s.id)
            out.append((s, e))
    return out


async def roster_counts(
    db: AsyncSession, section_ids: Iterable[uuid.UUID], on: date
) -> Counter[uuid.UUID]:
    """len(roster_students(...)) for many sections in one query."""
    ids = set(section_ids)
    if not ids:
        return Counter()
    rows = await db.execute(
        select(Enrollment.section_id, func.count(Enrollment.student_id.distinct()))
        .where(
            Enrollment.section_id.in_(ids),
            Enrollment.enrolled_on <= on,
            or_(Enrollment.ended_on.is_(None), Enrollment.ended_on > on),
        )
        .group_by(Enrollment.section_id)
    )
    return Counter({section: int(n) for section, n in rows.all()})


async def approved_leave(
    db: AsyncSession, student_ids: set[uuid.UUID], on: date
) -> dict[uuid.UUID, str]:
    if not student_ids:
        return {}
    rows = (
        await db.execute(
            select(LeaveRequest.student_id, LeaveRequest.category).where(
                LeaveRequest.subject_kind == "student",
                LeaveRequest.status == "approved",
                LeaveRequest.student_id.in_(student_ids),
                LeaveRequest.starts_on <= on,
                LeaveRequest.ends_on >= on,
            )
        )
    ).all()
    return {sid: cat for sid, cat in rows if sid is not None}


def counts_of(total: int, statuses: list[str]) -> AttendanceCounts:
    c = Counter(statuses)
    return AttendanceCounts(
        total=total,
        marked=len(statuses),
        present=c["present"],
        absent=c["absent"],
        late=c["late"],
        excused=c["excused"],
    )


def summarise(statuses: Iterable[str] | Counter[str]) -> AttendanceSummary:
    """Percentage = (present + late) / (present + late + absent). Excused (approved
    leave) days are excluded from the denominator (TD-038)."""
    c = Counter(statuses)
    attended = c["present"] + c["late"]
    counted = attended + c["absent"]
    return AttendanceSummary(
        present=c["present"],
        absent=c["absent"],
        late=c["late"],
        excused=c["excused"],
        total=c.total(),
        percent=round(100 * attended / counted, 1) if counted else None,
    )


async def _names(db: AsyncSession, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    clean = {i for i in ids if i}
    if not clean:
        return {}
    return dict((await db.execute(select(User.id, User.full_name).where(User.id.in_(clean)))).all())


async def session_outs(db: AsyncSession, sessions: list[AttendanceSession]) -> list[SessionOut]:
    if not sessions:
        return []
    infos = await ops.section_infos(db, {s.section_id for s in sessions})
    period_ids = {s.period_id for s in sessions if s.period_id}
    periods = (
        {
            p.id: p
            for p in (await db.execute(select(Period).where(Period.id.in_(period_ids)))).scalars()
        }
        if period_ids
        else {}
    )
    subject_ids = {s.subject_id for s in sessions if s.subject_id}
    subjects = (
        dict(
            (
                await db.execute(
                    select(Subject.id, Subject.name).where(Subject.id.in_(subject_ids))
                )
            ).all()
        )
        if subject_ids
        else {}
    )
    names = await _names(db, {s.opened_by_user_id for s in sessions})
    statuses: dict[uuid.UUID, list[str]] = {s.id: [] for s in sessions}
    for sid, st in (
        await db.execute(
            select(AttendanceRecord.session_id, AttendanceRecord.status).where(
                AttendanceRecord.session_id.in_(statuses.keys())
            )
        )
    ).all():
        statuses[sid].append(st)
    totals = {
        day: await roster_counts(db, {s.section_id for s in sessions if s.session_date == day}, day)
        for day in {s.session_date for s in sessions}
    }
    # A student marked earlier in the day and then moved or transferred is still on that
    # register, so the total must include them ("2 of 1 marked" otherwise).
    left = dict(
        (
            await db.execute(
                select(AttendanceRecord.session_id, func.count())
                .join(AttendanceSession, AttendanceSession.id == AttendanceRecord.session_id)
                .where(
                    AttendanceRecord.session_id.in_(statuses.keys()),
                    ~exists().where(
                        Enrollment.student_id == AttendanceRecord.student_id,
                        Enrollment.section_id == AttendanceSession.section_id,
                        Enrollment.enrolled_on <= AttendanceSession.session_date,
                        or_(
                            Enrollment.ended_on.is_(None),
                            Enrollment.ended_on > AttendanceSession.session_date,
                        ),
                    ),
                )
                .group_by(AttendanceRecord.session_id)
            )
        ).all()
    )
    out = []
    for s in sessions:
        total = totals[s.session_date][s.section_id] + left.get(s.id, 0)
        out.append(
            SessionOut(
                id=s.id,
                academic_year_id=s.academic_year_id,
                section_id=s.section_id,
                section_label=infos[s.section_id].label,
                session_date=s.session_date,
                period_id=s.period_id,
                period_name=periods[s.period_id].name if s.period_id else None,
                subject_id=s.subject_id,
                subject_name=subjects.get(s.subject_id) if s.subject_id else None,
                mode=s.mode,
                status=s.status,
                opened_at=s.opened_at,
                opened_by_name=names.get(s.opened_by_user_id),
                closed_at=s.closed_at,
                qr_expires_at=s.qr_expires_at,
                counts=counts_of(total, statuses[s.id]),
            )
        )
    return out


async def _session(
    db: AsyncSession, principal: Principal, session_id: uuid.UUID, lock: str | None = None
) -> AttendanceSession:
    stmt = select(AttendanceSession).where(AttendanceSession.id == session_id)
    if lock == "update":
        stmt = stmt.with_for_update()
    elif lock == "share":
        stmt = stmt.with_for_update(read=True)
    s = (await db.execute(stmt)).scalar_one_or_none()
    if s is None:
        raise NotFoundError("That register doesn't exist.")
    allowed = await ops.accessible_section_ids(db, principal, s.academic_year_id)
    if allowed is not None and s.section_id not in allowed:
        raise ForbiddenError("You aren't assigned to this class.")
    return s


async def can_edit(db: AsyncSession, principal: Principal, s: AttendanceSession) -> bool:
    if "attendance.mark" not in principal.permissions:
        return False
    if ops.is_school_wide(principal):
        return True
    # The same limit for open registers: otherwise never closing one would keep it editable
    # for ever, without a reason or a correction record.
    today = await ops.school_today(db, principal.school_id)
    return (today - s.session_date).days <= TEACHER_BACKDATE_DAYS


async def session_detail(
    db: AsyncSession, principal: Principal, s: AttendanceSession
) -> SessionDetail:
    base = (await session_outs(db, [s]))[0]
    students = await roster_students(db, s.section_id, s.session_date)
    records = {
        r.student_id: r
        for r in (
            await db.execute(select(AttendanceRecord).where(AttendanceRecord.session_id == s.id))
        ).scalars()
    }
    leave = await approved_leave(db, {st.id for st, _ in students}, s.session_date)
    corrections = list(
        (
            await db.execute(
                select(AttendanceCorrection)
                .where(AttendanceCorrection.session_id == s.id)
                .order_by(AttendanceCorrection.created_at.desc())
            )
        ).scalars()
    )
    names = await _names(
        db,
        {r.marked_by_user_id for r in records.values()}
        | {c.corrected_by_user_id for c in corrections},
    )
    student_names = {st.id: st.full_name for st, _ in students}
    missing = {c.student_id for c in corrections} - set(student_names)
    if missing:
        student_names.update(
            dict(
                (
                    await db.execute(
                        select(Student.id, Student.full_name).where(Student.id.in_(missing))
                    )
                ).all()
            )
        )
    return SessionDetail(
        **base.model_dump(),
        roster=[
            RosterEntry(
                student_id=st.id,
                full_name=st.full_name,
                admission_number=st.admission_number,
                roll_number=e.roll_number,
                record=RecordOut(
                    id=records[st.id].id,
                    status=records[st.id].status,
                    source=records[st.id].source,
                    note=records[st.id].note,
                    marked_at=records[st.id].marked_at,
                    marked_by_name=names.get(records[st.id].marked_by_user_id),
                    revision=records[st.id].revision,
                )
                if st.id in records
                else None,
                on_leave=leave.get(st.id),
            )
            for st, e in students
        ],
        corrections=[
            CorrectionOut(
                id=c.id,
                student_id=c.student_id,
                student_name=student_names.get(c.student_id, "—"),
                from_status=c.from_status,
                to_status=c.to_status,
                reason=c.reason,
                corrected_by_name=names.get(c.corrected_by_user_id),
                created_at=c.created_at,
            )
            for c in corrections
        ],
        can_edit=await can_edit(db, principal, s),
    )


def _audit(p: Principal, db: AsyncSession, action: str, eid: Any, **meta: Any) -> None:
    record_tenant(
        db,
        school_id=p.school_id,
        actor=p.actor(),
        action=action,
        entity_type="attendance_session",
        entity_id=eid,
        metadata=meta or None,
    )


# ---- opening / listing -------------------------------------------------------------------


@router.post("/sessions", response_model=SessionDetail)
async def open_session(
    body: SessionOpen, principal: Principal = Depends(require("attendance.mark"))
) -> SessionDetail:
    """Open (or return the already-open) register for a section on a date/period."""
    if body.mode == "qr" and "attendance.qr.issue" not in principal.permissions:
        raise ForbiddenError
    for attempt in range(2):
        try:
            async with tenant(principal) as db:
                section = await ops.require_section_access(db, principal, body.section_id)
                year = await db.get(AcademicYear, section.academic_year_id)
                assert year is not None
                today = await ops.school_today(db, principal.school_id)
                day = body.session_date or today
                if day > today:
                    raise AppError(
                        "future_date", "You can't take attendance for a future date.", 422
                    )
                if not ops.is_school_wide(principal) and (today - day).days > TEACHER_BACKDATE_DAYS:
                    raise AppError(
                        "too_old",
                        f"Teachers can open registers up to {TEACHER_BACKDATE_DAYS} days back. "
                        "Ask an administrator.",
                        403,
                    )
                if year.status == "closed":
                    raise AppError("year_closed", "This academic year is closed.", 409)
                if not (year.starts_on <= day <= year.ends_on):
                    raise AppError("outside_year", f"{day:%d %b %Y} is outside {year.name}.", 422)
                if section.status != "active":
                    raise AppError("section_inactive", "This section is inactive.", 409)
                settings = await ops.get_settings_row(db, principal.school_id)
                if day.isoweekday() not in settings.working_days:
                    raise AppError("school_closed", f"{day:%A} isn't a working day.", 409)
                closure = await closure_on(db, day)
                if closure:
                    raise AppError(
                        "school_closed", f"The school is closed on {day:%d %b} ({closure}).", 409
                    )
                if settings.attendance_mode == "period" and body.period_id is None:
                    raise AppError(
                        "period_required", "Choose the period you're taking attendance for.", 422
                    )
                if settings.attendance_mode == "daily" and body.period_id is not None:
                    raise AppError(
                        "daily_mode",
                        "Your school takes attendance once a day, not per period.",
                        422,
                    )
                if body.period_id:
                    period = await db.get(Period, body.period_id)
                    if (
                        period is None
                        or period.academic_year_id != year.id
                        or period.kind != "lesson"
                    ):
                        raise AppError(
                            "invalid_reference", "Choose a lesson period of this year.", 422
                        )
                stmt = (
                    select(AttendanceSession)
                    .where(
                        AttendanceSession.section_id == section.id,
                        AttendanceSession.session_date == day,
                        AttendanceSession.period_id == body.period_id
                        if body.period_id
                        else AttendanceSession.period_id.is_(None),
                    )
                    .with_for_update()
                )
                s = (await db.execute(stmt)).scalar_one_or_none()
                now = datetime.now(UTC)
                created = False
                if s is None:
                    s = AttendanceSession(
                        school_id=principal.school_id,
                        academic_year_id=year.id,
                        section_id=section.id,
                        session_date=day,
                        period_id=body.period_id,
                        subject_id=body.subject_id,
                        mode="manual",
                        status="open",
                        opened_by_user_id=principal.user_id,
                        opened_by_membership_id=principal.membership.id
                        if principal.membership
                        else None,
                    )
                    db.add(s)
                    created = True
                if body.mode == "qr" and s.status == "open":
                    if day != today:
                        raise AppError(
                            "qr_today_only", "QR attendance works only for today's register.", 422
                        )
                    if s.mode != "qr" or not s.qr_expires_at or s.qr_expires_at <= now:
                        s.mode, s.qr_nonce = "qr", qr.new_nonce()
                        s.qr_expires_at = now + timedelta(minutes=settings.qr_session_minutes)
                        if not created:
                            _audit(principal, db, "attendance.qr_started", s.id)
                await db.flush()
                if created:
                    _audit(
                        principal, db, "attendance.session_opened", s.id, mode=s.mode, date=str(day)
                    )
                return await session_detail(db, principal, s)
        except IntegrityError:
            if attempt == 1:
                raise AppError(
                    "conflict",
                    "Someone else opened this register at the same moment. Try again.",
                    409,
                ) from None
    raise AssertionError("unreachable")


@router.get("/sessions", response_model=list[SessionOut])
async def list_sessions(
    session_date: date | None = Query(None, alias="date"),
    section_id: uuid.UUID | None = None,
    principal: Principal = Depends(require()),
) -> list[SessionOut]:
    if not principal.permissions & READ_ANY:
        raise ForbiddenError
    async with tenant(principal) as db:
        day = session_date or await ops.school_today(db, principal.school_id)
        allowed = await ops.accessible_section_ids(db, principal, await ops.active_year_id(db))
        stmt = select(AttendanceSession).where(AttendanceSession.session_date == day)
        if section_id:
            stmt = stmt.where(AttendanceSession.section_id == section_id)
        rows = [
            s
            for s in (await db.execute(stmt.order_by(AttendanceSession.opened_at))).scalars()
            if allowed is None or s.section_id in allowed
        ]
        return await session_outs(db, rows)


@router.get("/sessions/{session_id}", response_model=SessionDetail)
async def get_session(
    session_id: uuid.UUID, principal: Principal = Depends(require())
) -> SessionDetail:
    if not principal.permissions & READ_ANY:
        raise ForbiddenError
    async with tenant(principal) as db:
        return await session_detail(db, principal, await _session(db, principal, session_id))


# ---- marking -----------------------------------------------------------------------------


@router.put("/sessions/{session_id}/records", response_model=SessionDetail)
async def mark_records(
    session_id: uuid.UUID,
    body: RecordsUpdate,
    principal: Principal = Depends(require("attendance.mark")),
) -> SessionDetail:
    """Bulk mark. Unchanged records are left alone; changes after closing need a reason
    and are recorded as corrections."""
    async with tenant(principal) as db:
        s = await _session(db, principal, session_id, lock="update")
        if not await can_edit(db, principal, s):
            raise AppError(
                "correction_window_passed",
                "This register is too old for you to change. Ask an administrator.",
                403,
            )
        closed = s.status == "closed"
        if closed and not body.reason:
            raise AppError("reason_required", "Give a reason for changing a closed register.", 422)
        roster = {st.id for st, _ in await roster_students(db, s.section_id, s.session_date)}
        unknown = [str(r.student_id) for r in body.records if r.student_id not in roster]
        if unknown:
            raise AppError(
                "not_on_register",
                "Some students aren't on this register.",
                422,
                {"student_ids": unknown},
            )
        existing = {
            r.student_id: r
            for r in (
                await db.execute(
                    select(AttendanceRecord)
                    .where(AttendanceRecord.session_id == s.id)
                    .with_for_update()
                )
            ).scalars()
        }
        now = datetime.now(UTC)
        changed = corrections = added = 0
        for item in {r.student_id: r for r in body.records}.values():
            rec = existing.get(item.student_id)
            if rec is None:
                db.add(
                    AttendanceRecord(
                        school_id=principal.school_id,
                        session_id=s.id,
                        student_id=item.student_id,
                        status=item.status,
                        source="manual",
                        note=item.note,
                        marked_by_user_id=principal.user_id,
                        marked_at=now,
                    )
                )
                changed += 1
                added += 1
                continue
            if rec.status == item.status and (rec.note or None) == (item.note or None):
                continue
            if closed and rec.status != item.status:
                db.add(
                    AttendanceCorrection(
                        school_id=principal.school_id,
                        record_id=rec.id,
                        session_id=s.id,
                        student_id=rec.student_id,
                        from_status=rec.status,
                        to_status=item.status,
                        reason=body.reason or "",
                        corrected_by_user_id=principal.user_id,
                    )
                )
                corrections += 1
            rec.status, rec.note = item.status, item.note
            rec.source = (
                "correction" if closed else ("teacher_assisted" if s.mode == "qr" else "manual")
            )
            rec.marked_by_user_id, rec.marked_at, rec.revision = (
                principal.user_id,
                now,
                rec.revision + 1,
            )
            changed += 1
        await db.flush()
        if changed:
            # Corrections keep their own history row; a mark added later, or a changed note,
            # has none, so the reason is kept here too.
            _audit(
                principal,
                db,
                "attendance.marked",
                s.id,
                changed=changed,
                added=added,
                corrections=corrections,
                **({"reason": body.reason, "after_closing": True} if closed else {}),
            )
        return await session_detail(db, principal, s)


@router.post("/sessions/{session_id}/close", response_model=SessionDetail)
async def close_session(
    session_id: uuid.UUID,
    body: CloseRequest,
    principal: Principal = Depends(require("attendance.mark")),
) -> SessionDetail:
    """Close the register: students on approved leave become excused; anyone else still
    unmarked becomes absent (or stays unmarked if mark_unmarked_absent is false)."""
    async with tenant(principal) as db:
        s = await _session(db, principal, session_id, lock="update")
        if s.status == "closed":
            return await session_detail(db, principal, s)
        if not await can_edit(db, principal, s):
            raise AppError(
                "correction_window_passed",
                "This register is too old for you to change. Ask an administrator.",
                403,
            )
        students = await roster_students(db, s.section_id, s.session_date)
        marked = set(
            (
                await db.execute(
                    select(AttendanceRecord.student_id).where(AttendanceRecord.session_id == s.id)
                )
            ).scalars()
        )
        leave = await approved_leave(db, {st.id for st, _ in students}, s.session_date)
        now = datetime.now(UTC)
        auto = excused = 0
        for st, _ in students:
            if st.id in marked:
                continue
            if st.id in leave:
                status, source = "excused", "leave"
                excused += 1
            elif body.mark_unmarked_absent:
                status, source = "absent", "auto_absent"
                auto += 1
            else:
                continue
            db.add(
                AttendanceRecord(
                    school_id=principal.school_id,
                    session_id=s.id,
                    student_id=st.id,
                    status=status,
                    source=source,
                    marked_by_user_id=principal.user_id,
                    marked_at=now,
                )
            )
        s.status, s.closed_at, s.closed_by_user_id = "closed", now, principal.user_id
        if s.qr_expires_at and s.qr_expires_at > now:
            s.qr_expires_at = now
        await db.flush()
        _audit(principal, db, "attendance.session_closed", s.id, auto_absent=auto, excused=excused)
        return await session_detail(db, principal, s)


@router.post("/records/{record_id}/correct", response_model=SessionDetail)
async def correct_record(
    record_id: uuid.UUID,
    body: CorrectionRequest,
    principal: Principal = Depends(require("attendance.mark")),
) -> SessionDetail:
    async with tenant(principal) as db:
        rec = await db.get(AttendanceRecord, record_id)
        if rec is None:
            raise NotFoundError("That attendance record doesn't exist.")
        s = await _session(db, principal, rec.session_id, lock="update")
        if not await can_edit(db, principal, s):
            raise AppError(
                "correction_window_passed",
                "This register is too old for you to change. Ask an administrator.",
                403,
            )
        rec = (
            await db.execute(
                select(AttendanceRecord).where(AttendanceRecord.id == record_id).with_for_update()
            )
        ).scalar_one()
        if rec.status == body.status:
            raise AppError("no_change", "The record already has this status.", 409)
        db.add(
            AttendanceCorrection(
                school_id=principal.school_id,
                record_id=rec.id,
                session_id=s.id,
                student_id=rec.student_id,
                from_status=rec.status,
                to_status=body.status,
                reason=body.reason,
                corrected_by_user_id=principal.user_id,
            )
        )
        rec.status, rec.source = body.status, "correction"
        rec.marked_by_user_id, rec.marked_at, rec.revision = (
            principal.user_id,
            datetime.now(UTC),
            rec.revision + 1,
        )
        await db.flush()
        _audit(
            principal, db, "attendance.corrected", s.id, record=str(rec.id), to_status=body.status
        )
        return await session_detail(db, principal, s)


# ---- QR ----------------------------------------------------------------------------------


@router.get("/sessions/{session_id}/qr", response_model=QrToken)
async def qr_token(
    session_id: uuid.UUID, principal: Principal = Depends(require("attendance.qr.issue"))
) -> QrToken:
    """The current rotating code for the teacher's screen (poll every `rotates_in` s)."""
    async with tenant(principal) as db:
        s = await _session(db, principal, session_id)
        now = datetime.now(UTC)
        if s.mode != "qr" or not s.qr_nonce or not s.qr_expires_at:
            raise AppError("qr_not_enabled", "Start QR attendance for this register first.", 409)
        if s.status != "open":
            raise AppError("session_closed", "This register is closed.", 409)
        if s.qr_expires_at <= now:
            raise AppError("qr_expired", "The QR window has ended. Restart it to continue.", 409)
        settings = await ops.get_settings_row(db, principal.school_id)
        token, rotates_in = qr.issue(
            principal.school_id, s.id, s.qr_nonce, settings.qr_token_seconds
        )
        return QrToken(
            token=token, rotates_in=rotates_in, expires_at=s.qr_expires_at, session_status="open"
        )


@router.post("/sessions/{session_id}/qr/restart", response_model=SessionDetail)
async def qr_restart(
    session_id: uuid.UUID, principal: Principal = Depends(require("attendance.qr.issue"))
) -> SessionDetail:
    """New nonce (every earlier code stops working) and a fresh time window."""
    async with tenant(principal) as db:
        s = await _session(db, principal, session_id, lock="update")
        if s.status != "open":
            raise AppError("session_closed", "This register is closed.", 409)
        today = await ops.school_today(db, principal.school_id)
        if s.session_date != today:
            raise AppError("qr_today_only", "QR attendance works only for today's register.", 422)
        settings = await ops.get_settings_row(db, principal.school_id)
        s.mode, s.qr_nonce = "qr", qr.new_nonce()
        s.qr_expires_at = datetime.now(UTC) + timedelta(minutes=settings.qr_session_minutes)
        await db.flush()
        _audit(principal, db, "attendance.qr_restarted", s.id)
        return await session_detail(db, principal, s)


async def _deny(principal: Principal, reason: str, session_id: uuid.UUID | None = None) -> None:
    await record_tenant_now(
        school_id=principal.school_id,
        actor=principal.actor(),
        action="attendance.qr_check_in",
        entity_type="attendance_session",
        entity_id=session_id,
        outcome="denied",
        metadata={"reason": reason},
    )


@router.post("/qr/check-in", response_model=QrCheckInResult)
async def qr_check_in(
    body: QrCheckIn, principal: Principal = Depends(require("attendance.qr.check_in"))
) -> QrCheckInResult:
    """Record the signed-in student as present for the scanned session. Idempotent."""
    limited = await ratelimit.hit("qr_check_in", str(principal.user_id), 12, 60)
    if not limited.allowed:
        raise AppError(
            "rate_limited",
            "Too many scans. Wait a moment and try again.",
            429,
            {"retry_after": limited.retry_after},
        )
    parsed = qr.parse(body.token)
    if parsed is None:
        await _deny(principal, "malformed")
        raise AppError("qr_invalid", "This isn't a SchoolOS attendance code.", 400)
    failure: tuple[str, str, str, int] | None = None  # (audit reason, code, message, status)
    try:
        async with tenant(principal) as db:
            s = (
                await db.execute(
                    select(AttendanceSession)
                    .where(AttendanceSession.id == parsed.session_id)
                    .with_for_update(read=True)
                )
            ).scalar_one_or_none()
            if s is None or not s.qr_nonce:  # other schools' sessions are invisible (RLS)
                failure = (
                    "unknown_session",
                    "qr_invalid",
                    "This code isn't valid for your school.",
                    400,
                )
                raise _Abort
            settings = await ops.get_settings_row(db, principal.school_id)
            verdict = qr.verify(
                parsed,
                school_id=principal.school_id,
                nonce=s.qr_nonce,
                token_seconds=settings.qr_token_seconds,
            )
            now = datetime.now(UTC)
            if verdict == "invalid":
                failure = (
                    "bad_signature",
                    "qr_invalid",
                    "This code isn't valid. Scan the code on your teacher's screen.",
                    400,
                )
                raise _Abort
            if s.status != "open":
                failure = (
                    "session_closed",
                    "session_closed",
                    "Attendance for this class has closed.",
                    409,
                )
                raise _Abort
            if verdict == "expired" or not s.qr_expires_at or s.qr_expires_at <= now:
                failure = (
                    "expired",
                    "qr_expired",
                    "This code has expired. Scan the code on the screen again.",
                    409,
                )
                raise _Abort
            student = await ops.own_student(db, principal)
            if student.status != "active":
                failure = (
                    "student_inactive",
                    "student_inactive",
                    "Your student record isn't active.",
                    403,
                )
                raise _Abort
            enrolled = (
                await db.execute(
                    select(Enrollment.id).where(
                        Enrollment.student_id == student.id,
                        Enrollment.section_id == s.section_id,
                        Enrollment.enrolled_on <= s.session_date,
                        or_(Enrollment.ended_on.is_(None), Enrollment.ended_on > s.session_date),
                    )
                )
            ).first()
            if not enrolled:
                failure = (
                    "not_on_register",
                    "not_on_register",
                    "You're not on this class's register.",
                    403,
                )
                raise _Abort
            status = await _qr_status(db, s, settings, now)
            inserted = (
                await db.execute(
                    pg_insert(AttendanceRecord)
                    .values(
                        id=uuid.uuid4(),
                        school_id=principal.school_id,
                        session_id=s.id,
                        student_id=student.id,
                        status=status,
                        source="qr",
                        marked_by_user_id=principal.user_id,
                        marked_at=now,
                        check_in_ip=principal.ip,
                    )
                    .on_conflict_do_nothing(constraint="uq_attendance_records_once")
                    .returning(AttendanceRecord.id)
                )
            ).first()
            rec = (
                await db.execute(
                    select(AttendanceRecord).where(
                        AttendanceRecord.session_id == s.id,
                        AttendanceRecord.student_id == student.id,
                    )
                )
            ).scalar_one()
            info = (await ops.section_infos(db, {s.section_id}))[s.section_id]
            period = await db.get(Period, s.period_id) if s.period_id else None
            if inserted:
                _audit(principal, db, "attendance.qr_check_in", s.id, status=status)
            return QrCheckInResult(
                status="recorded" if inserted else "already_recorded",
                attendance_status=rec.status,
                section_label=info.label,
                session_date=s.session_date,
                period_name=period.name if period else None,
                recorded_at=rec.marked_at,
            )
    except _Abort:
        assert failure is not None
        await _deny(principal, failure[0], parsed.session_id)
        raise AppError(failure[1], failure[2], failure[3]) from None


class _Abort(Exception):
    """Leave the transaction (rolled back) and report a denied check-in."""


async def _qr_status(db: AsyncSession, s: AttendanceSession, settings: Any, now: datetime) -> str:
    """'late' when scanning after the start (period or school day) + the late allowance."""
    local = await ops.school_now(db, s.school_id)
    if s.session_date != local.date():
        return "present"
    start = settings.day_starts_at
    if s.period_id:
        period = await db.get(Period, s.period_id)
        if period:
            start = period.starts_at
    cutoff = datetime.combine(local.date(), start, tzinfo=local.tzinfo) + timedelta(
        minutes=settings.late_after_minutes
    )
    return "late" if local > cutoff else "present"


# ---- reading -----------------------------------------------------------------------------


@router.get("/overview", response_model=AttendanceOverview)
async def overview(
    on: date | None = Query(None, alias="date"),
    period_id: uuid.UUID | None = None,
    principal: Principal = Depends(require()),
) -> AttendanceOverview:
    """One row per section the caller can see: has today's register been taken?
    With `period_id`, that period's registers; otherwise the day's earliest one."""
    if not principal.permissions & READ_ANY:
        raise ForbiddenError
    async with tenant(principal) as db:
        day = on or await ops.school_today(db, principal.school_id)
        year_id = await ops.active_year_id(db)
        settings = await ops.get_settings_row(db, principal.school_id)
        closure = await closure_on(db, day)
        working = day.isoweekday() in settings.working_days and closure is None
        if year_id is None:
            return AttendanceOverview(date=day, is_working_day=working, closure=closure, rows=[])
        allowed = await ops.accessible_section_ids(db, principal, year_id)
        infos = {
            k: v
            for k, v in (await ops.section_infos(db, year_id=year_id)).items()
            if v.status == "active" and (allowed is None or k in allowed)
        }
        sessions = (
            list(
                (
                    await db.execute(
                        select(AttendanceSession)
                        .outerjoin(Period, Period.id == AttendanceSession.period_id)
                        .where(
                            AttendanceSession.session_date == day,
                            AttendanceSession.section_id.in_(infos.keys()),
                            *([AttendanceSession.period_id == period_id] if period_id else []),
                        )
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
        outs = {o.id: o for o in await session_outs(db, list(first.values()))}
        totals = await roster_counts(db, infos, day)
        rows = []
        for info in ops.sorted_sections(infos):
            found = first.get(info.id)
            total = outs[found.id].counts.total if found else totals[info.id]
            rows.append(
                OverviewRow(
                    section_id=info.id,
                    section_label=info.label,
                    student_count=total,
                    session_id=found.id if found else None,
                    session_status=found.status if found else None,
                    counts=outs[found.id].counts if found else None,
                )
            )
        return AttendanceOverview(date=day, is_working_day=working, closure=closure, rows=rows)


@router.get("/sections/{section_id}/summary", response_model=SectionSummary)
async def section_summary(
    section_id: uuid.UUID,
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    principal: Principal = Depends(require()),
) -> SectionSummary:
    if not principal.permissions & READ_ANY:
        raise ForbiddenError
    async with tenant(principal) as db:
        section = await ops.require_section_access(db, principal, section_id)
        start, end = ops.date_range(
            date_from, date_to, await ops.school_today(db, principal.school_id)
        )
        return await build_section_summary(db, principal.school_id, section, start, end)


async def build_section_summary(
    db: AsyncSession, school_id: uuid.UUID, section: Section, start: date, end: date
) -> SectionSummary:
    return (await build_section_summaries(db, school_id, {section.id}, start, end))[section.id]


async def build_section_summaries(
    db: AsyncSession, school_id: uuid.UUID, section_ids: set[uuid.UUID], start: date, end: date
) -> dict[uuid.UUID, SectionSummary]:
    """Summaries for many sections with a fixed number of queries; the counting happens in
    the database, so a term of a whole school stays cheap."""
    infos = await ops.section_infos(db, section_ids)
    settings = await ops.get_settings_row(db, school_id)
    in_range = AttendanceSession.session_date.between(start, end)
    session_counts: dict[uuid.UUID, int] = dict(
        (
            await db.execute(
                select(AttendanceSession.section_id, func.count())
                .where(AttendanceSession.section_id.in_(section_ids), in_range)
                .group_by(AttendanceSession.section_id)
            )
        ).all()
    )
    tallies: dict[tuple[uuid.UUID, uuid.UUID], Counter[str]] = {}
    for sec, student, status, n in (
        await db.execute(
            select(
                AttendanceSession.section_id,
                AttendanceRecord.student_id,
                AttendanceRecord.status,
                func.count(),
            )
            .join(AttendanceSession, AttendanceSession.id == AttendanceRecord.session_id)
            .where(AttendanceSession.section_id.in_(section_ids), in_range)
            .group_by(
                AttendanceSession.section_id, AttendanceRecord.student_id, AttendanceRecord.status
            )
        )
    ).all():
        tallies.setdefault((sec, student), Counter())[status] = n
    out = {
        sid: SectionSummary(
            section_id=sid,
            section_label=info.label,
            date_from=start,
            date_to=end,
            sessions=session_counts.get(sid, 0),
            threshold=settings.min_attendance_percent,
            rows=[],
        )
        for sid, info in infos.items()
    }
    seen: set[tuple[uuid.UUID, uuid.UUID]] = set()
    for stu_id, name, number, roll, sec in (
        await db.execute(
            select(
                Student.id,
                Student.full_name,
                Student.admission_number,
                Enrollment.roll_number,
                Enrollment.section_id,
            )
            .join(Enrollment, Enrollment.student_id == Student.id)
            .where(
                Enrollment.section_id.in_(section_ids),
                Enrollment.enrolled_on <= end,
                or_(Enrollment.ended_on.is_(None), Enrollment.ended_on > start),
            )
            .order_by(Enrollment.roll_number.asc().nulls_last(), func.lower(Student.full_name))
        )
    ).all():
        if (sec, stu_id) in seen:
            continue
        seen.add((sec, stu_id))
        summary = summarise(tallies.get((sec, stu_id), Counter()))
        out[sec].rows.append(
            SectionSummaryRow(
                student_id=stu_id,
                full_name=name,
                admission_number=number,
                roll_number=roll,
                summary=summary,
                below_threshold=summary.percent is not None
                and summary.percent < settings.min_attendance_percent,
            )
        )
    return out


async def build_student_attendance(
    db: AsyncSession, student: Student, start: date, end: date
) -> StudentAttendance:
    rows = (
        await db.execute(
            select(AttendanceRecord, AttendanceSession)
            .join(AttendanceSession, AttendanceSession.id == AttendanceRecord.session_id)
            .where(
                AttendanceRecord.student_id == student.id,
                AttendanceSession.session_date.between(start, end),
            )
            .order_by(AttendanceSession.session_date.desc(), AttendanceSession.opened_at.desc())
        )
    ).all()
    period_ids = {s.period_id for _, s in rows if s.period_id}
    periods = (
        dict(
            (
                await db.execute(select(Period.id, Period.name).where(Period.id.in_(period_ids)))
            ).all()
        )
        if period_ids
        else {}
    )
    subject_ids = {s.subject_id for _, s in rows if s.subject_id}
    subjects = (
        dict(
            (
                await db.execute(
                    select(Subject.id, Subject.name).where(Subject.id.in_(subject_ids))
                )
            ).all()
        )
        if subject_ids
        else {}
    )
    year_id = await ops.active_year_id(db)
    e = await ops.active_enrollment(db, student.id, year_id)
    label = (await ops.section_infos(db, {e.section_id}))[e.section_id].label if e else None
    return StudentAttendance(
        student_id=student.id,
        full_name=student.full_name,
        admission_number=student.admission_number,
        section_label=label,
        summary=summarise([r.status for r, _ in rows]),
        days=[
            StudentAttendanceDay(
                session_id=s.id,
                session_date=s.session_date,
                period_name=periods.get(s.period_id) if s.period_id else None,
                subject_name=subjects.get(s.subject_id) if s.subject_id else None,
                status=r.status,
                source=r.source,
                note=r.note,
            )
            for r, s in rows
        ],
    )


@router.get("/students/{student_id}", response_model=StudentAttendance)
async def student_attendance(
    student_id: uuid.UUID,
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    principal: Principal = Depends(require()),
) -> StudentAttendance:
    """Admins: anyone. Teachers: students of their sections. Parents: verified children.
    Students: themselves. Anything else looks like 'not found'."""
    from app.api.v1.students import require_student_visible

    readers = READ_ANY | {"attendance.read.linked_children", "attendance.read.self"}
    if not principal.permissions & readers:
        raise ForbiddenError
    async with tenant(principal) as db:
        student = await require_student_visible(db, principal, student_id)
        start, end = ops.date_range(
            date_from, date_to, await ops.school_today(db, principal.school_id)
        )
        return await build_student_attendance(db, student, start, end)


@me_router.get("/attendance", response_model=StudentAttendance)
async def my_attendance(
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    principal: Principal = Depends(require("attendance.read.self")),
) -> StudentAttendance:
    async with tenant(principal) as db:
        student = await ops.own_student(db, principal)
        start, end = ops.date_range(
            date_from, date_to, await ops.school_today(db, principal.school_id)
        )
        return await build_student_attendance(db, student, start, end)
