"""Who is told what. Each function is a background job (services/jobs.py); recipients are
worked out when the job runs, so a guardian whose link was revoked meanwhile isn't told.

Privacy: a notice names the assignment or exam, never a mark, grade, remark or student. The
details are behind the sign-in, where the normal access rules apply. An email copy is off
unless the operator sets SCHOOLOS_ACADEMIC_EMAILS, and contains the same text. SMS is not used:
every template would first need DLT registration.
"""

import uuid
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.integrations.email import send_email
from app.models import (
    Assignment,
    ContactPreference,
    Enrollment,
    Exam,
    ExamSitting,
    GuardianLink,
    LeaveRequest,
    Membership,
    Notification,
    ReportCard,
    ReportCardRun,
    Student,
    Subject,
    Submission,
    User,
)
from app.services import academics, ops, outbound
from app.services.jobs import enqueue, handler

# The kinds whose full text SCHOOLOS_ACADEMIC_EMAILS may send by email.
ACADEMIC_KINDS = frozenset(
    {
        "assignment",
        "assignment_due",
        "assignment_returned",
        "assignment_reviewed",
        "exam_schedule",
        "results",
        "report_card",
    }
)


async def guardian_members(
    db: AsyncSession, students: Iterable[uuid.UUID]
) -> dict[uuid.UUID, set[uuid.UUID]]:
    """student -> their verified guardians, without the student."""
    out: dict[uuid.UUID, set[uuid.UUID]] = {i: set() for i in students}
    rows = await db.execute(
        select(GuardianLink.student_id, Membership.id)
        .join(Membership, Membership.id == GuardianLink.parent_membership_id)
        .where(
            GuardianLink.student_id.in_(list(out)),
            GuardianLink.status == "verified",
            Membership.status == "active",
        )
    )
    for s, m in rows.all():
        out[s].add(m)
    return out


async def family_memberships(
    db: AsyncSession, students: Iterable[uuid.UUID], *, guardians: bool = True
) -> dict[uuid.UUID, set[uuid.UUID]]:
    """student -> memberships of the student's own sign-in and their verified guardians."""
    ids = set(students)
    out: dict[uuid.UUID, set[uuid.UUID]] = {i: set() for i in ids}
    if not ids:
        return out
    own = await db.execute(
        select(Student.id, Membership.id)
        .join(Membership, Membership.user_id == Student.user_id)
        .where(Student.id.in_(ids), Membership.role == "student", Membership.status == "active")
    )
    for s, m in own.all():
        out[s].add(m)
    if guardians:
        linked = await db.execute(
            select(GuardianLink.student_id, Membership.id)
            .join(Membership, Membership.id == GuardianLink.parent_membership_id)
            .where(
                GuardianLink.student_id.in_(ids),
                GuardianLink.status == "verified",
                Membership.status == "active",
            )
        )
        for s, m in linked.all():
            out[s].add(m)
    return out


async def notify(
    db: AsyncSession,
    school_id: uuid.UUID,
    members: Iterable[uuid.UUID],
    *,
    kind: str,
    title: str,
    body: str,
    link: str,
    key: str,
    channels: Iterable[str] = ("email",),
) -> int:
    """Creates each notice once, however often the job runs. `channels`: where else to say that
    there is something new, if the school and the person allow it (services/outbound.py)."""
    rows = [
        {
            "id": uuid.uuid4(),
            "school_id": school_id,
            "membership_id": m,
            "kind": kind,
            "title": title[:160],
            "body": body[:400],
            "link": link,
            "dedupe_key": key,
        }
        for m in sorted(set(members))
    ]
    if not rows:
        return 0
    created = list(
        (
            await db.execute(
                insert(Notification)
                .values(rows)
                .on_conflict_do_nothing()
                .returning(Notification.id, Notification.membership_id)
            )
        ).all()
    )
    if get_settings().academic_emails and kind in ACADEMIC_KINDS:
        for n, _ in created:
            await enqueue(
                db, school_id, "notice.email", {"notification_id": str(n)}, key=f"email:{n}"
            )
    else:
        await outbound.queue(
            db,
            school_id,
            (m for _, m in created),
            kind=kind,
            channels=channels,
            key=key,
            link=link,
        )
    return len(created)


@handler("notice.email")
async def _email(db: AsyncSession, school_id: uuid.UUID, payload: dict[str, Any]) -> None:
    row = (
        await db.execute(
            select(Notification, Membership.role, User, ContactPreference)
            .join(Membership, Membership.id == Notification.membership_id)
            .join(User, User.id == Membership.user_id)
            .outerjoin(
                ContactPreference,
                (ContactPreference.membership_id == Membership.id)
                & (ContactPreference.channel == "email"),
            )
            .where(Notification.id == uuid.UUID(payload["notification_id"]))
        )
    ).first()
    if row is None:
        return
    n, role, user, pref = row
    # Only to an address its owner confirmed, and not against their wish.
    if outbound.permission("email", role, user, pref, guardian=False) or not user.email:
        return
    link = f"{get_settings().web_app_url}{n.link or '/app'}"
    if not await send_email(user.email, n.title, f"{n.body}\n\n{link}"):
        raise RuntimeError("email provider unavailable")


async def section_students(
    db: AsyncSession, school_id: uuid.UUID, section_id: uuid.UUID
) -> set[uuid.UUID]:
    today = await ops.school_today(db, school_id)
    return {s.student.id for s in await academics.roster(db, section_id, today)}


def _members(families: dict[uuid.UUID, set[uuid.UUID]]) -> set[uuid.UUID]:
    return set().union(*families.values()) if families else set()


# ---- assignments -------------------------------------------------------------------------------


async def assignment_published(
    db: AsyncSession, a: Assignment, visible_at: datetime | None = None
) -> None:
    """`visible_at`: when students can first see it, if the issue date is in the future."""
    await enqueue(
        db,
        a.school_id,
        "assignment.published",
        {"assignment_id": str(a.id)},
        key=f"assignment.published:{a.id}",
        run_at=visible_at,
    )
    await assignment_reminder(db, a)


async def assignment_reminder(db: AsyncSession, a: Assignment) -> None:
    """A reminder the day before. Moving the due date adds a job for the new date; the job
    for the old one finds that the date no longer matches and does nothing."""
    when = a.due_at - timedelta(hours=24)
    if when > datetime.now(UTC):
        due = a.due_at.astimezone(UTC).isoformat()
        await enqueue(
            db,
            a.school_id,
            "assignment.due",
            {"assignment_id": str(a.id), "due_at": due},
            key=f"assignment.due:{a.id}:{due}",
            run_at=when,
        )


async def _assignment(
    db: AsyncSession, payload: dict[str, Any]
) -> tuple[Assignment, str, str] | None:
    row = (
        await db.execute(
            select(Assignment, Subject.name)
            .join(Subject, Subject.id == Assignment.subject_id)
            .where(Assignment.id == uuid.UUID(payload["assignment_id"]))
        )
    ).first()
    if row is None:
        return None
    a, subject = row
    now = await ops.school_now(db, a.school_id)
    return a, subject, a.due_at.astimezone(now.tzinfo).strftime("%d %b, %I:%M %p").lstrip("0")


@handler("assignment.published")
async def _assignment_published(
    db: AsyncSession, school_id: uuid.UUID, payload: dict[str, Any]
) -> None:
    found = await _assignment(db, payload)
    if found is None or found[0].status != "published":
        return
    a, subject, due = found
    families = await family_memberships(db, await section_students(db, school_id, a.section_id))
    await notify(
        db,
        school_id,
        _members(families),
        kind="assignment",
        title=f"New {subject} assignment",
        body=f"{a.title}. Due {due}.",
        link="/app/assignments",
        key=f"assignment:{a.id}",
    )


@handler("assignment.due")
async def _assignment_due(db: AsyncSession, school_id: uuid.UUID, payload: dict[str, Any]) -> None:
    found = await _assignment(db, payload)
    if found is None:
        return
    a, subject, due = found
    if a.status != "published" or a.due_at != datetime.fromisoformat(payload["due_at"]):
        return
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
    waiting = await section_students(db, school_id, a.section_id) - handed_in
    await notify(
        db,
        school_id,
        _members(await family_memberships(db, waiting)),
        kind="assignment_due",
        title=f"{subject} assignment due soon",
        body=f"{a.title} is due {due} and hasn't been handed in.",
        link="/app/assignments",
        key=f"assignment.due:{a.id}:{payload['due_at']}",
    )


async def work_reviewed(db: AsyncSession, s: Submission, event_id: uuid.UUID) -> None:
    await enqueue(
        db,
        s.school_id,
        "assignment.reviewed",
        {"submission_id": str(s.id), "event_id": str(event_id)},
        key=f"assignment.reviewed:{event_id}",
    )


@handler("assignment.reviewed")
async def _work_reviewed(db: AsyncSession, school_id: uuid.UUID, payload: dict[str, Any]) -> None:
    s = await db.get(Submission, uuid.UUID(payload["submission_id"]))
    if s is None or s.status not in ("returned", "reviewed"):
        return
    a = await db.get(Assignment, s.assignment_id)
    assert a is not None
    returned = s.status == "returned"
    policy = await academics.settings_row(db, school_id)
    families = await family_memberships(
        db, [s.student_id], guardians=returned or policy.parents_see_feedback
    )
    await notify(
        db,
        school_id,
        _members(families),
        kind="assignment_returned" if returned else "assignment_reviewed",
        title="An assignment was sent back" if returned else "An assignment was reviewed",
        body=f"{a.title}: the teacher asked for changes." if returned else f"{a.title}.",
        link="/app/assignments",
        key=f"assignment.reviewed:{payload['event_id']}",
    )


# ---- exams, results, report cards --------------------------------------------------------------


async def schedule_published(db: AsyncSession, exam: Exam) -> None:
    await enqueue(
        db,
        exam.school_id,
        "exam.schedule",
        {"exam_id": str(exam.id), "version": exam.schedule_version},
        key=f"exam.schedule:{exam.id}:{exam.schedule_version}",
    )


@handler("exam.schedule")
async def _exam_schedule(db: AsyncSession, school_id: uuid.UUID, payload: dict[str, Any]) -> None:
    exam = await db.get(Exam, uuid.UUID(payload["exam_id"]))
    # A later revision has its own job, so several quick changes don't send several notices.
    if exam is None or exam.schedule_version != payload["version"] or exam.status == "draft":
        return
    sittings = list(
        (await db.execute(select(ExamSitting).where(ExamSitting.exam_id == exam.id))).scalars()
    )
    members: set[uuid.UUID] = {
        s.invigilator_membership_id for s in sittings if s.invigilator_membership_id
    }
    sections = {s.section_id for s in sittings}
    members |= {m for m, _ in (await academics.subject_teachers(db, sections)).values()}
    today = await ops.school_today(db, school_id)
    enrolled = set(
        (
            await db.execute(
                select(Enrollment.student_id).where(
                    Enrollment.section_id.in_(sections),
                    Enrollment.status == "active",
                    Enrollment.enrolled_on <= max(today, exam.ends_on),
                )
            )
        ).scalars()
    )
    members |= _members(await family_memberships(db, enrolled))
    if exam.status == "cancelled":
        title, body = "Exam cancelled", f"{exam.name} has been cancelled."
    elif exam.schedule_version > 1:
        title, body = "Exam timetable changed", f"The timetable for {exam.name} has changed."
    else:
        title, body = "Exam timetable published", f"The timetable for {exam.name} is ready."
    await notify(
        db,
        school_id,
        members,
        kind="exam_schedule",
        title=title,
        body=body,
        link="/app/exams",
        key=f"exam.schedule:{exam.id}:{exam.schedule_version}",
    )


async def results_published(
    db: AsyncSession, exam: Exam, publication_id: uuid.UUID, students: list[uuid.UUID]
) -> None:
    await enqueue(
        db,
        exam.school_id,
        "results.published",
        {
            "exam_id": str(exam.id),
            "publication_id": str(publication_id),
            "students": [str(s) for s in students],
        },
        key=f"results.published:{publication_id}",
    )


@handler("results.published")
async def _results(db: AsyncSession, school_id: uuid.UUID, payload: dict[str, Any]) -> None:
    exam = await db.get(Exam, uuid.UUID(payload["exam_id"]))
    if exam is None or exam.status != "published":
        return
    families = await family_memberships(db, (uuid.UUID(s) for s in payload["students"]))
    await notify(
        db,
        school_id,
        _members(families),
        kind="results",
        title="Exam results published",
        body=f"Results for {exam.name} are ready.",
        link="/app/results",
        key=f"results:{payload['publication_id']}",
    )


async def report_cards_published(db: AsyncSession, run: ReportCardRun) -> None:
    await enqueue(
        db,
        run.school_id,
        "report_cards.published",
        {"run_id": str(run.id)},
        key=f"report_cards.published:{run.id}",
    )


@handler("report_cards.published")
async def _report_cards(db: AsyncSession, school_id: uuid.UUID, payload: dict[str, Any]) -> None:
    run = await db.get(ReportCardRun, uuid.UUID(payload["run_id"]))
    if run is None or run.status != "published":
        return
    students = (
        await db.execute(select(ReportCard.student_id).where(ReportCard.run_id == run.id))
    ).scalars()
    await notify(
        db,
        school_id,
        _members(await family_memberships(db, students)),
        kind="report_card",
        title="Report card ready",
        body=f"{run.title} can be viewed and downloaded.",
        link="/app/results",
        key=f"report_cards:{run.id}",
    )


# ---- leave -------------------------------------------------------------------------------------


async def leave_decided(db: AsyncSession, lr: LeaveRequest) -> None:
    await enqueue(
        db, lr.school_id, "leave.decided", {"leave_id": str(lr.id)}, key=f"leave.decided:{lr.id}"
    )


@handler("leave.decided")
async def _leave_decided(db: AsyncSession, school_id: uuid.UUID, payload: dict[str, Any]) -> None:
    """Only the person who asked; for a child, only while they are still a verified guardian."""
    lr = await db.get(LeaveRequest, uuid.UUID(payload["leave_id"]))
    if lr is None or lr.status not in ("approved", "rejected"):
        return
    asked = await db.execute(
        select(Membership.id, Membership.role).where(
            Membership.user_id == lr.requested_by_user_id, Membership.status == "active"
        )
    )
    members = {m for m, _ in asked.all()}
    if lr.student_id:
        members &= (await family_memberships(db, [lr.student_id]))[lr.student_id]
    await notify(
        db,
        school_id,
        members,
        kind="leave",
        title=f"Leave request {lr.status}",
        body=f"From {lr.starts_on:%d %b} to {lr.ends_on:%d %b}.",
        link="/app/leave",
        key=f"leave.decided:{lr.id}",
        channels=(),
    )
