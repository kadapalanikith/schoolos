"""What happens every day without anyone asking: billing under the school's own settings, and the
reminders the school switched on.

The worker calls `schedule()` on each round. It adds at most one job per school, day and rule; the
unique job key makes running it a thousand times (or on several workers) the same as once. A job
that didn't run on its day does nothing later: "due in 3 days" would no longer be true."""

import asyncio
import logging
import time as clock
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.redis import get_redis
from app.db.session import scoped_session
from app.models import (
    Announcement,
    AnnouncementRecipient,
    Assignment,
    Enrollment,
    Exam,
    ExamSitting,
    FeeInvoice,
    Membership,
    ReminderRule,
    School,
    Subject,
    Submission,
)
from app.services import billing, fee_notices, jobs, ledger, notices, ops
from app.services.jobs import enqueue, handler
from app.services.report_pdf import day as day_text

log = logging.getLogger("schoolos.reminders")
START_HOUR = 8  # school time
HEARTBEAT = "worker:seen"
Channels = tuple[str, ...]


async def schedule(school_id: uuid.UUID | None = None, now: datetime | None = None) -> int:
    """Adds today's jobs for schools where the day has started. Relies on unique job dedupe keys
    (ON CONFLICT DO NOTHING) rather than an in-memory cache, so rules enabled mid-day still run
    the same day and repeated rounds never create duplicate reminders. Returns the number of
    schools checked."""
    at = now or datetime.now(UTC)
    async with scoped_session(scope="platform") as db:
        stmt = select(School.id, School.timezone).where(School.status == "active")
        if school_id:
            stmt = stmt.where(School.id == school_id)
        schools = [
            (i, at.astimezone(ops.school_zone(tz))) for i, tz in (await db.execute(stmt)).all()
        ]
    count = 0
    for school, local in schools:
        today = local.date()
        if local.hour < START_HOUR:
            continue
        async with scoped_session(school_id=school) as db:
            await enqueue(
                db,
                school,
                "billing.daily",
                {"day": str(today), "run": 0},
                key=f"billing:{today}:0",
            )
            rules = await db.execute(select(ReminderRule.kind).where(ReminderRule.enabled))
            for kind in rules.scalars():
                await enqueue(
                    db,
                    school,
                    "reminder.run",
                    {"kind": kind, "day": str(today)},
                    key=f"reminder:{kind}:{today}",
                )
        count += 1
    return count


async def run_worker(poll_seconds: float = 5.0) -> None:
    log.info("worker_started")
    while True:
        try:
            await get_redis().set(HEARTBEAT, str(clock.time()), ex=86400)
            await schedule()
            await jobs.run_due_jobs()
        except Exception as exc:  # the database was away: keep trying, say so
            log.error("worker_poll_failed", extra={"ctx": {"error": type(exc).__name__}})
        await asyncio.sleep(poll_seconds)


async def worker_seen_at() -> datetime | None:
    raw = await get_redis().get(HEARTBEAT)
    return datetime.fromtimestamp(float(raw), UTC) if raw else None


# ---- billing -----------------------------------------------------------------------------------


@handler("billing.daily")
async def _billing(db: AsyncSession, school_id: uuid.UUID, payload: dict[str, Any]) -> None:
    """Issues what the plans say is due today, then late fees. In batches, each its own
    transaction, so one large school never holds its accounts for long."""
    today = await ops.school_today(db, school_id)
    if payload["day"] != str(today):
        return
    s = await ledger.settings_row(db, school_id)
    waiting = 0
    if s.auto_invoice:
        _, waiting = await billing.daily_invoices(db, s, today)
    if waiting:
        run = int(payload["run"]) + 1
        await enqueue(
            db,
            school_id,
            "billing.daily",
            {"day": str(today), "run": run},
            key=f"billing:{today}:{run}",
        )
        return
    await billing.late_fees(db, s, today)


# ---- reminder rules ----------------------------------------------------------------------------


@handler("reminder.run")
async def _run_rule(db: AsyncSession, school_id: uuid.UUID, payload: dict[str, Any]) -> None:
    now = await ops.school_now(db, school_id)
    if payload["day"] != str(now.date()):
        return
    rule = (
        await db.execute(
            select(ReminderRule).where(ReminderRule.kind == payload["kind"], ReminderRule.enabled)
        )
    ).scalar_one_or_none()
    if rule is None:  # switched off this morning
        return
    channels = tuple(rule.channels or ())
    sign = -1 if rule.kind == "fee_overdue" else 1
    days = [now.date() + timedelta(days=sign * n) for n in rule.offsets]
    run = {
        "fee_upcoming": _fees,
        "fee_overdue": _fees,
        "installment_upcoming": _installments,
        "exam_upcoming": _exams,
        "assignment_due": _assignments,
        "announcement_expiring": _announcements,
    }[rule.kind]
    await run(db, school_id, now, days, channels)


async def _fees(
    db: AsyncSession, school_id: uuid.UUID, now: datetime, days: list[date], channels: Channels
) -> None:
    a = ledger.applied()
    rows = await db.execute(
        select(FeeInvoice)
        .outerjoin(a, a.c.invoice_id == FeeInvoice.id)
        .where(
            FeeInvoice.status == "issued",
            FeeInvoice.due_on.in_(days),
            FeeInvoice.reminders_paused.is_(False),
            ledger.outstanding_expr(a) > 0,
        )
    )
    for inv in rows.scalars():
        # The same key as a reminder sent by the office: one per invoice and day.
        await fee_notices.remind(db, inv, f"fee.reminder:{inv.id}:{now.date()}", channels)


async def _installments(
    db: AsyncSession, school_id: uuid.UUID, now: datetime, days: list[date], channels: Channels
) -> None:
    """Installments of the plan that aren't billed yet."""
    for student, dues in (await billing.unbilled(db, date(2100, 12, 31))).items():
        for d in dues:
            i = d.installment
            if i.due_on not in days:
                continue
            await fee_notices.tell_guardians(
                db,
                school_id,
                student,
                kind="installment_upcoming",
                title="Next installment",
                body=f"{d.parts.plan.name}: {i.label} is due on {day_text(i.due_on)}.",
                key=f"installment:{i.id}:{student}:{now.date()}",
                channels=channels,
            )


def _people(families: dict[uuid.UUID, set[uuid.UUID]]) -> set[uuid.UUID]:
    return {m for members in families.values() for m in members}


async def _exams(
    db: AsyncSession, school_id: uuid.UUID, now: datetime, days: list[date], channels: Channels
) -> None:
    exams = await db.execute(
        select(Exam).where(
            Exam.schedule_version > 0,
            Exam.status.not_in(("draft", "cancelled")),
            Exam.starts_on.in_(days),
        )
    )
    for e in exams.scalars():
        sections = select(ExamSitting.section_id).where(
            ExamSitting.exam_id == e.id, ExamSitting.status != "cancelled"
        )
        students = await db.execute(
            select(Enrollment.student_id).where(
                Enrollment.status == "active", Enrollment.section_id.in_(sections)
            )
        )
        await notices.notify(
            db,
            school_id,
            _people(await notices.family_memberships(db, students.scalars())),
            kind="exam_reminder",
            title="Exams start soon",
            body=f"{e.name} starts on {day_text(e.starts_on)}.",
            link="/app/exams",
            key=f"exam.reminder:{e.id}:{now.date()}",
            channels=channels,
        )


async def _assignments(
    db: AsyncSession, school_id: uuid.UUID, now: datetime, days: list[date], channels: Channels
) -> None:
    rows = await db.execute(
        select(Assignment, Subject.name)
        .join(Subject, Subject.id == Assignment.subject_id)
        .where(
            Assignment.status == "published",
            Assignment.due_at.between(now, now + timedelta(days=92)),
        )
    )
    for a, subject in rows.all():
        due = a.due_at.astimezone(now.tzinfo).date()
        if due not in days or a.issued_on > now.date():
            continue
        handed_in = set(
            (
                await db.execute(
                    select(Submission.student_id).where(
                        Submission.assignment_id == a.id,
                        Submission.status.in_(("submitted", "reviewed")),
                    )
                )
            ).scalars()
        )
        waiting = await notices.section_students(db, school_id, a.section_id) - handed_in
        await notices.notify(
            db,
            school_id,
            _people(await notices.family_memberships(db, waiting)),
            kind="assignment_due",
            title=f"{subject} assignment due soon",
            body=f"{a.title} is due on {day_text(due)}.",
            link="/app/assignments",
            key=f"assignment.reminder:{a.id}:{now.date()}",
            channels=channels,
        )


async def _announcements(
    db: AsyncSession, school_id: uuid.UUID, now: datetime, days: list[date], channels: Channels
) -> None:
    """To people who haven't read it, or haven't acknowledged it where that is asked."""
    rows = await db.execute(
        select(Announcement).where(
            Announcement.status == "published", Announcement.expires_at > now
        )
    )
    r = AnnouncementRecipient
    for a in rows.scalars():
        assert a.expires_at is not None
        ends = a.expires_at.astimezone(now.tzinfo).date()
        if ends not in days:
            continue
        members = await db.execute(
            select(r.membership_id)
            .join(Membership, Membership.id == r.membership_id)
            .where(
                r.announcement_id == a.id,
                Membership.status == "active",
                (r.acknowledged_at if a.requires_ack else r.read_at).is_(None),
            )
        )
        await notices.notify(
            db,
            school_id,
            members.scalars(),
            kind="announcement_expiring",
            title=a.title,
            body=f"Please {'acknowledge' if a.requires_ack else 'read'} it by {day_text(ends)}.",
            link=f"/app/announcements?id={a.id}",
            key=f"announcement.expiring:{a.id}:{now.date()}",
            channels=channels,
        )
