"""Who an announcement is for, and publishing it. docs/communication/ARCHITECTURE.md.

The recipients are worked out once, when it is published, and stored. Only they can read it.
A guardian is a recipient because of particular children, and stops being one when none of those
links is verified any more."""

import uuid
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import insert, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError
from app.models import (
    Announcement,
    AnnouncementEvent,
    AnnouncementRecipient,
    CommunicationFile,
    Enrollment,
    GuardianLink,
    Membership,
    SchoolClass,
    Section,
    Student,
)
from app.services import notices, ops
from app.services.jobs import enqueue, handler

Recipients = dict[uuid.UUID, tuple[str, set[uuid.UUID]]]  # membership -> role, children


async def check_ids(db: AsyncSession, audience: dict[str, Any]) -> None:
    """Every id must exist in this school; which one doesn't is not said."""
    ids = {uuid.UUID(str(i)) for i in audience["ids"]}
    tables: dict[str, Any] = {"classes": SchoolClass, "sections": Section, "students": Student}
    table = tables.get(audience["scope"])
    if table is None:
        return
    found = set((await db.execute(select(table.id).where(table.id.in_(ids)))).scalars())
    if found != ids:
        raise AppError("unknown_audience", "Choose classes, sections or students again.", 422)


async def resolve(db: AsyncSession, audience: dict[str, Any]) -> Recipients:
    roles, scope = set(audience["roles"]), audience["scope"]
    ids = {uuid.UUID(str(i)) for i in audience["ids"]}
    year = await ops.active_year_id(db)
    students = select(Student.id).where(Student.status == "active")
    sections: set[uuid.UUID] | None = None
    if scope == "students":
        students = students.where(Student.id.in_(ids))
        sections = set(
            (
                await db.execute(
                    select(Enrollment.section_id).where(
                        Enrollment.student_id.in_(ids),
                        Enrollment.status == "active",
                        Enrollment.academic_year_id == year,
                    )
                )
            ).scalars()
        )
    elif scope != "school":
        column = Section.class_id if scope == "classes" else Section.id
        sections = set(
            (
                await db.execute(
                    select(Section.id).where(
                        column.in_(ids),
                        Section.academic_year_id == year,
                        Section.status == "active",
                    )
                )
            ).scalars()
        )
        students = students.where(
            Student.id.in_(
                select(Enrollment.student_id).where(
                    Enrollment.section_id.in_(sections), Enrollment.status == "active"
                )
            )
        )
    out: Recipients = {}
    staff = roles & {"teacher", "accountant", "school_admin"}
    if staff:
        rows = await db.execute(
            select(Membership.id, Membership.role).where(
                Membership.role.in_(staff), Membership.status == "active"
            )
        )
        for m, role in rows.all():
            if sections is None or await ops.teacher_section_ids(db, m, year) & sections:
                out[m] = (role, set())
    if "student" in roles:
        own = await db.execute(
            select(Membership.id)
            .join(Student, Student.user_id == Membership.user_id)
            .where(
                Membership.role == "student",
                Membership.status == "active",
                Student.id.in_(students),
            )
        )
        for m in own.scalars():
            out[m] = ("student", set())
    if "parent" in roles:
        children: dict[uuid.UUID, set[uuid.UUID]] = defaultdict(set)
        linked = await db.execute(
            select(Membership.id, GuardianLink.student_id)
            .join(GuardianLink, GuardianLink.parent_membership_id == Membership.id)
            .where(
                Membership.role == "parent",
                Membership.status == "active",
                GuardianLink.status == "verified",
                GuardianLink.student_id.in_(students),
            )
        )
        for m, s in linked.all():
            children[m].add(s)
        for m, kids in children.items():
            out[m] = ("parent", kids)
    return out


async def teacher_may(db: AsyncSession, membership_id: uuid.UUID, audience: dict[str, Any]) -> bool:
    """A teacher addresses students and guardians of sections they teach now, nobody else."""
    if not set(audience["roles"]) <= {"student", "parent"}:
        return False
    mine = await ops.teacher_section_ids(db, membership_id, await ops.active_year_id(db))
    ids = {uuid.UUID(str(i)) for i in audience["ids"]}
    if audience["scope"] == "sections":
        return bool(ids) and ids <= mine
    if audience["scope"] != "students" or not mine:
        return False
    taught = await db.execute(
        select(Enrollment.student_id).where(
            Enrollment.student_id.in_(ids),
            Enrollment.section_id.in_(mine),
            Enrollment.status == "active",
        )
    )
    return bool(ids) and ids <= set(taught.scalars())


async def record(
    db: AsyncSession,
    a: Announcement,
    event: str,
    actor: uuid.UUID | None,
    reason: str | None = None,
) -> None:
    """The full text as it was at each step. Append-only."""
    files = await db.execute(
        select(CommunicationFile.file_name, CommunicationFile.sha256)
        .where(CommunicationFile.announcement_id == a.id)
        .order_by(CommunicationFile.created_at)
    )
    db.add(
        AnnouncementEvent(
            school_id=a.school_id,
            announcement_id=a.id,
            event=event,
            version=a.version,
            content={
                "title": a.title,
                "body": a.body,
                "priority": a.priority,
                "requires_ack": a.requires_ack,
                "audience": a.audience,
                "channels": list(a.channels or []),
                "publish_at": a.publish_at.isoformat() if a.publish_at else None,
                "expires_at": a.expires_at.isoformat() if a.expires_at else None,
                "files": [{"name": n, "sha256": h} for n, h in files.all()],
            },
            reason=reason,
            actor_user_id=actor,
        )
    )
    await db.flush()


async def schedule(db: AsyncSession, a: Announcement) -> None:
    """Each edit and each new time gets its own job. An older one sees that it is outdated."""
    assert a.publish_at is not None
    await enqueue(
        db,
        a.school_id,
        "announcement.publish",
        {"announcement_id": str(a.id), "version": a.version},
        key=f"announcement.publish:{a.id}:{a.version}",
        run_at=a.publish_at,
    )


async def publish(db: AsyncSession, a: Announcement, actor: uuid.UUID | None) -> int:
    """`a` is locked by the caller and is a draft or scheduled."""
    people = await resolve(db, a.audience)
    a.status, a.published_at = "published", datetime.now(UTC)
    await db.flush()
    rows = [
        {
            "id": uuid.uuid4(),
            "school_id": a.school_id,
            "announcement_id": a.id,
            "membership_id": m,
            "student_ids": sorted(children),
        }
        for m, (_, children) in people.items()
    ]
    for start in range(0, len(rows), 1000):
        await db.execute(insert(AnnouncementRecipient), rows[start : start + 1000])
    await record(db, a, "published", actor)
    await enqueue(
        db,
        a.school_id,
        "announcement.notify",
        {"announcement_id": str(a.id)},
        key=f"announcement.notify:{a.id}",
    )
    return len(rows)


@handler("announcement.publish")
async def _publish_scheduled(
    db: AsyncSession, school_id: uuid.UUID, payload: dict[str, Any]
) -> None:
    a = await db.get(Announcement, uuid.UUID(payload["announcement_id"]), with_for_update=True)
    if a is None or a.status != "scheduled" or a.version != payload["version"]:
        return
    # What the author was allowed to do is checked again now, not only when it was scheduled.
    author = await db.get(Membership, a.created_by_membership_id)
    problem = None
    if author is None or author.status != "active":
        problem = "The author no longer has access to the school."
    elif author.role == "teacher" and not await teacher_may(db, author.id, a.audience):
        problem = "The author no longer teaches these students."
    elif a.expires_at and a.expires_at <= datetime.now(UTC):
        problem = "It had expired before it was published."
    if problem:
        a.status = "cancelled"
        await record(db, a, "cancelled", None, problem)
        return
    await publish(db, a, None)


@handler("announcement.notify")
async def _notify(db: AsyncSession, school_id: uuid.UUID, payload: dict[str, Any]) -> None:
    a = await db.get(Announcement, uuid.UUID(payload["announcement_id"]))
    if a is None or a.status != "published":
        return
    members = (
        await db.execute(
            select(AnnouncementRecipient.membership_id)
            .join(Membership, Membership.id == AnnouncementRecipient.membership_id)
            .where(AnnouncementRecipient.announcement_id == a.id, Membership.status == "active")
        )
    ).scalars()
    await notices.notify(
        db,
        school_id,
        members,
        kind="announcement",
        title=a.title,
        body="Please read and acknowledge." if a.requires_ack else "New announcement.",
        link=f"/app/announcements?id={a.id}",
        key=f"announcement:{a.id}",
        channels=tuple(a.channels or ()),
    )
