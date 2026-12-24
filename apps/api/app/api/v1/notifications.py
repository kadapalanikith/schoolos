"""The signed-in person's notices, the academic agenda (the school calendar plus their own
assignment and exam dates), and the health of the background worker for admins."""

import uuid
from datetime import UTC, date, datetime, time, timedelta

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select, tuple_, update

from app.api.v1 import exams
from app.api.v1.assignments import _visible_stmt as visible_assignments
from app.api.v1.school import tenant
from app.auth.principal import Principal, require
from app.core.errors import AppError, NotFoundError
from app.models import Assignment, BackgroundJob, CalendarEvent, ExamSitting, Notification
from app.schemas.academics import (
    AgendaItem,
    JobOut,
    JobsHealth,
    NotificationList,
    NotificationOut,
)
from app.services import academics, ops, reminders
from app.services.audit import record_tenant

router = APIRouter(tags=["notifications and agenda"])


@router.get("/me/notifications", response_model=NotificationList)
async def my_notifications(
    unread_only: bool = False,
    limit: int = Query(30, ge=1, le=100),
    before: datetime | None = None,
    principal: Principal = Depends(require()),
) -> NotificationList:
    async with tenant(principal) as db:
        mine = Notification.membership_id == academics.member_id(principal)
        unread = (
            await db.execute(
                select(func.count())
                .select_from(Notification)
                .where(mine, Notification.read_at.is_(None))
            )
        ).scalar_one()
        stmt = select(Notification).where(mine)
        if unread_only:
            stmt = stmt.where(Notification.read_at.is_(None))
        if before:  # older ones, page by page
            stmt = stmt.where(Notification.created_at < before)
        rows = await db.execute(
            stmt.order_by(Notification.created_at.desc(), Notification.id).limit(limit)
        )
        return NotificationList(
            unread=unread,
            items=[
                NotificationOut(
                    id=n.id,
                    kind=n.kind,
                    title=n.title,
                    body=n.body,
                    link=n.link,
                    read=n.read_at is not None,
                    created_at=n.created_at,
                )
                for n in rows.scalars()
            ],
        )


async def _mark_read(principal: Principal, notice_id: uuid.UUID | None) -> NotificationList:
    async with tenant(principal) as db:
        stmt = update(Notification).where(
            Notification.membership_id == academics.member_id(principal),
            Notification.read_at.is_(None),
        )
        if notice_id:
            found = await db.get(Notification, notice_id)
            if found is None or found.membership_id != academics.member_id(principal):
                raise NotFoundError("That notice doesn't exist.")
            stmt = stmt.where(Notification.id == notice_id)
        await db.execute(stmt.values(read_at=datetime.now(UTC)))
    return await my_notifications(unread_only=False, limit=30, before=None, principal=principal)


@router.post("/me/notifications/read-all", response_model=NotificationList)
async def read_all(principal: Principal = Depends(require())) -> NotificationList:
    return await _mark_read(principal, None)


@router.post("/me/notifications/{notice_id}/read", response_model=NotificationList)
async def read_one(
    notice_id: uuid.UUID, principal: Principal = Depends(require())
) -> NotificationList:
    return await _mark_read(principal, notice_id)


# ---- agenda ------------------------------------------------------------------------------------


@router.get("/me/agenda", response_model=list[AgendaItem])
async def agenda(
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    student_id: uuid.UUID | None = None,
    principal: Principal = Depends(require("calendar.read")),
) -> list[AgendaItem]:
    """Holidays and events come from the school calendar; assignments and papers from their own
    records, so nothing is entered (or can go stale) twice. Guardians name one child."""
    perms = principal.permissions
    async with tenant(principal) as db:
        now = await ops.school_now(db, principal.school_id)
        start = date_from or now.date()
        start, end = ops.date_range(start, date_to or start + timedelta(days=30), now.date())
        items = [
            AgendaItem(
                kind=e.kind,
                title=e.title,
                detail=e.notes,
                starts_on=e.starts_on,
                ends_on=e.ends_on,
                starts_at=None,
                ends_at=None,
                link=None,
            )
            for e in (
                await db.execute(
                    select(CalendarEvent).where(
                        CalendarEvent.status == "active",
                        CalendarEvent.starts_on <= end,
                        CalendarEvent.ends_on >= start,
                    )
                )
            ).scalars()
        ]
        student: uuid.UUID | None = None
        child = ""  # guardians open the list for that child, not the student's own page
        if "marks.read.self" in perms:
            student = (await ops.own_student(db, principal)).id
        elif "marks.read.linked_children" in perms and student_id:
            student = (await ops.require_linked_student(db, principal, student_id)).id
            child = f"?student={student}"

        first = datetime.combine(start, time.min, now.tzinfo)
        last = datetime.combine(end + timedelta(days=1), time.min, now.tzinfo)
        stmt = None
        if student:
            stmt = visible_assignments(student, now.date())
            slots = await exams.student_slots(db, student, start)
        elif "marks.enter" in perms:
            member = academics.member_id(principal)
            pairs = await academics.teaching_pairs(db, principal)
            if pairs:
                stmt = select(Assignment).where(
                    Assignment.status != "draft",
                    tuple_(Assignment.section_id, Assignment.subject_id).in_(pairs),
                )
            slots = await exams.teacher_slots(db, member, start)
        elif "exams.manage" in perms:
            slots = await exams.exam_slots(
                db, ExamSitting.held_on.between(start, end), "subject_teacher"
            )
        else:
            slots = []
        if stmt is not None:
            rows = list(
                (
                    await db.execute(
                        stmt.where(Assignment.due_at >= first, Assignment.due_at < last).limit(200)
                    )
                ).scalars()
            )
            subjects = await academics.subject_names(db, (a.subject_id for a in rows))
            infos = await ops.section_infos(db, {a.section_id for a in rows})
            for a in rows:
                due = a.due_at.astimezone(now.tzinfo)
                items.append(
                    AgendaItem(
                        kind="assignment",
                        title=f"{subjects[a.subject_id]}: {a.title}",
                        detail="Due" if student else f"Due, {infos[a.section_id].label}",
                        starts_on=due.date(),
                        ends_on=due.date(),
                        starts_at=due.time().replace(microsecond=0),
                        ends_at=None,
                        link=f"/app/assignments{child or f'/{a.id}'}",
                    )
                )
        for s in slots:
            if s.held_on is None or s.held_on > end:
                continue
            where = f", {s.room_name}" if s.room_name else ""
            items.append(
                AgendaItem(
                    kind="invigilation" if s.role == "invigilator" else "exam",
                    title=(
                        f"{s.subject_name} exam"
                        if student
                        else f"{s.subject_name}, {s.section_label}"
                    ),
                    detail=f"{s.exam_name}{where}",
                    starts_on=s.held_on,
                    ends_on=s.held_on,
                    starts_at=s.starts_at,
                    ends_at=s.ends_at,
                    link=f"/app/exams{child}",
                )
            )
        return sorted(items, key=lambda i: (i.starts_on, i.starts_at or time.min, i.title))


# ---- worker health -----------------------------------------------------------------------------


def job_out(j: BackgroundJob) -> JobOut:
    return JobOut.model_validate({k: getattr(j, k) for k in JobOut.model_fields})


@router.get("/school/jobs", response_model=JobsHealth)
async def jobs_health(
    principal: Principal = Depends(require("school.settings.manage")),
) -> JobsHealth:
    async with tenant(principal) as db:
        now = datetime.now(UTC)
        waiting, oldest = (
            await db.execute(
                select(func.count(), func.min(BackgroundJob.run_at)).where(
                    BackgroundJob.status.in_(("queued", "running")), BackgroundJob.run_at <= now
                )
            )
        ).one()
        counts = {
            s: n
            for s, n in (
                await db.execute(
                    select(BackgroundJob.status, func.count())
                    .where(or_(BackgroundJob.status == "failed", BackgroundJob.run_at > now))
                    .group_by(BackgroundJob.status)
                )
            ).all()
        }
        problems = await db.execute(
            select(BackgroundJob)
            .where(BackgroundJob.last_error.is_not(None))
            .order_by(BackgroundJob.updated_at.desc())
            .limit(50)
        )
        return JobsHealth(
            waiting=waiting,
            scheduled=counts.get("queued", 0),
            failed=counts.get("failed", 0),
            worker_seen_at=await reminders.worker_seen_at(),
            overdue_minutes=int((now - oldest).total_seconds() // 60) if oldest else 0,
            problems=[job_out(j) for j in problems.scalars()],
        )


@router.post("/school/jobs/{job_id}/retry", response_model=JobsHealth)
async def retry_job(
    job_id: uuid.UUID, principal: Principal = Depends(require("school.settings.manage"))
) -> JobsHealth:
    async with tenant(principal) as db:
        j = await db.get(BackgroundJob, job_id, with_for_update=True)
        if j is None:
            raise NotFoundError("That job doesn't exist.")
        if j.status != "failed":
            raise AppError("not_failed", "Only failed jobs can be retried.", 409)
        j.status, j.attempts, j.run_at, j.finished_at = "queued", 0, datetime.now(UTC), None
        record_tenant(
            db,
            school_id=principal.school_id,
            actor=principal.actor(),
            action="job.retried",
            entity_type="background_job",
            entity_id=j.id,
            metadata={"kind": j.kind},
        )
    return await jobs_health(principal=principal)
