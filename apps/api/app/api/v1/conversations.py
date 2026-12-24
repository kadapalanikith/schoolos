"""Conversations between a guardian and the school about one child.

Who can talk to whom is decided again for every message: the guardian's link must be verified, and
a teacher must teach the child's section now. Students have no part in this (the database refuses
a message from them, too). Administrators can read every conversation; opening one between a
teacher and a guardian is logged and shown in it."""

import uuid
from collections import defaultdict
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.announcements import attachments, new_file
from app.api.v1.fees_setup import audit
from app.api.v1.school import tenant
from app.auth.principal import Principal, require
from app.core import ratelimit
from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.models import (
    CommunicationFile,
    Conversation,
    ConversationRead,
    Enrollment,
    GuardianLink,
    Membership,
    Message,
    Section,
    Student,
    User,
)
from app.schemas.communication import (
    ContactOption,
    ConversationDetail,
    ConversationInput,
    ConversationRow,
    ConversationStatus,
    ExplanationInput,
    MessageInput,
    MessageOut,
    WritableStudent,
)
from app.services import academics, ledger, notices, ops, outbound

router = APIRouter(prefix="/conversations", tags=["conversations"])
PARENT = "messages.linked_children"
TEACHER = "messages.assigned_classes"
OVERSEE = "messages.oversee"


def _role(p: Principal) -> str:
    for permission, role in ((OVERSEE, "school_admin"), (TEACHER, "teacher"), (PARENT, "parent")):
        if permission in p.permissions:
            return role
    raise ForbiddenError


async def _verified(db: AsyncSession, guardian: uuid.UUID, student: uuid.UUID) -> bool:
    found = await db.execute(
        select(GuardianLink.id)
        .join(Membership, Membership.id == GuardianLink.parent_membership_id)
        .where(
            GuardianLink.parent_membership_id == guardian,
            GuardianLink.student_id == student,
            GuardianLink.status == "verified",
            Membership.status == "active",
        )
    )
    return found.first() is not None


async def _teaches(db: AsyncSession, teacher: uuid.UUID, student: uuid.UUID) -> bool:
    m = await db.get(Membership, teacher)
    if m is None or m.role != "teacher" or m.status != "active" or m.accepted_at is None:
        return False
    sections = await ops.teacher_section_ids(db, teacher, await ops.active_year_id(db))
    return bool(sections) and await ops.student_in_sections(db, student, sections)


async def load_conversation(
    db: AsyncSession, p: Principal, conversation_id: uuid.UUID, *, lock: bool = False
) -> Conversation:
    """A guardian loses a conversation with the link, a teacher when they stop teaching the child.
    Anything else answers as if it didn't exist."""
    role, me = _role(p), academics.member_id(p)
    c = await db.get(Conversation, conversation_id, with_for_update=lock or None)
    ok = c is not None and (
        role == "school_admin"
        or (
            role == "parent"
            and c.parent_membership_id == me
            and await _verified(db, me, c.student_id)
        )
        or (
            role == "teacher"
            and c.teacher_membership_id == me
            and await _teaches(db, me, c.student_id)
        )
    )
    if c is None or not ok:
        raise NotFoundError("That conversation doesn't exist.")
    return c


async def _blocked(db: AsyncSession, p: Principal, c: Conversation) -> str | None:
    """Why the caller can't write in it now; None if they can."""
    role = _role(p)
    if c.status == "closed":
        return "This conversation is closed."
    s = await outbound.settings_row(db, c.school_id)
    if role == "parent" and not s.parent_messages:
        return "The school doesn't accept messages here at the moment."
    if role == "teacher" and not s.teacher_messages:
        return "The school has switched messages from teachers off."
    if role == "school_admin" and c.teacher_membership_id and not c.escalated_at:
        return "This conversation is between a teacher and a guardian. Escalate it to take part."
    if role != "parent" and not await _verified(db, c.parent_membership_id, c.student_id):
        return "This guardian's link to the student isn't verified any more."
    if (
        role == "parent"
        and c.teacher_membership_id
        and not c.escalated_at
        and not await _teaches(db, c.teacher_membership_id, c.student_id)
    ):
        return "This teacher doesn't teach your child any more. Write to the school office."
    return None


async def _rows(db: AsyncSession, p: Principal, found: list[Conversation]) -> list[ConversationRow]:
    ids = [c.id for c in found]
    me = academics.member_id(p)
    people = await academics.member_names(
        db, [m for c in found for m in (c.parent_membership_id, c.teacher_membership_id)]
    )
    students = {c.student_id for c in found}
    names = {
        i: n
        for i, n in (
            await db.execute(select(Student.id, Student.full_name).where(Student.id.in_(students)))
        ).all()
    }
    labels = await ledger.section_labels(db, students)
    read = ConversationRead
    unread = set(
        (
            await db.execute(
                select(Message.conversation_id)
                .outerjoin(
                    read,
                    (read.conversation_id == Message.conversation_id) & (read.membership_id == me),
                )
                .where(
                    Message.conversation_id.in_(ids),
                    Message.sender_membership_id != me,
                    Message.kind == "message",
                    Message.seq > func.coalesce(read.last_seq, 0),
                )
                .distinct()
            )
        ).scalars()
    )
    return [
        ConversationRow.model_validate(
            {
                "id": c.id,
                "student_id": c.student_id,
                "student_name": names[c.student_id],
                "section_label": labels[c.student_id][1] if c.student_id in labels else None,
                "guardian_name": people.get(c.parent_membership_id, "Guardian"),
                "teacher_name": people.get(c.teacher_membership_id)
                if c.teacher_membership_id
                else None,
                "topic": c.topic,
                "subject": c.subject,
                "status": c.status,
                "escalated": c.escalated_at is not None,
                "unread": c.id in unread,
                "last_message_at": c.last_message_at,
            }
        )
        for c in found
    ]


# ---- whom may I write to ------------------------------------------------------------------------


async def _teachers_of(
    db: AsyncSession, sections: set[uuid.UUID]
) -> dict[uuid.UUID, dict[uuid.UUID, tuple[str, list[str]]]]:
    """section -> teacher -> name and what they do there."""
    out: dict[uuid.UUID, dict[uuid.UUID, tuple[str, list[str]]]] = defaultdict(dict)
    heads = await db.execute(
        select(Section.id, Membership.id, User.full_name)
        .join(Membership, Membership.id == Section.class_teacher_membership_id)
        .join(User, User.id == Membership.user_id)
        .where(Section.id.in_(sections), Membership.status == "active")
    )
    for section, m, name in heads.all():
        out[section][m] = (name, ["Class teacher"])
    pairs = await academics.subject_teachers(db, sections)
    subjects = await academics.subject_names(db, (sub for _, sub in pairs))
    for (section, sub), (m, name) in pairs.items():
        out[section].setdefault(m, (name, []))[1].append(subjects[sub])
    active = set(
        (
            await db.execute(
                select(Membership.id).where(
                    Membership.id.in_([m for t in out.values() for m in t]),
                    Membership.status == "active",
                    Membership.accepted_at.is_not(None),
                )
            )
        ).scalars()
    )
    return {s: {m: v for m, v in t.items() if m in active} for s, t in out.items()}


@router.get("/contacts", response_model=list[WritableStudent])
async def contacts(
    q: str = Query("", max_length=80), principal: Principal = Depends(require())
) -> list[WritableStudent]:
    """For a guardian: their children with the office and the teachers. For a teacher: their
    students with verified guardians. For an administrator: any student (search by name)."""
    role = _role(principal)
    async with tenant(principal) as db:
        year = await ops.active_year_id(db)
        stmt = (
            select(Student.id, Student.full_name, Enrollment.section_id)
            .outerjoin(
                Enrollment,
                (Enrollment.student_id == Student.id)
                & (Enrollment.status == "active")
                & (Enrollment.academic_year_id == year),
            )
            .order_by(func.lower(Student.full_name))
            .limit(100)
        )
        if role == "parent":
            stmt = stmt.where(Student.id.in_(await ops.linked_student_ids(db, principal)))
        elif role == "teacher":
            mine = await ops.teacher_section_ids(db, academics.member_id(principal), year)
            stmt = stmt.where(Enrollment.section_id.in_(mine))
        elif len(q.strip()) < 2:
            return []
        if q.strip():
            stmt = stmt.where(Student.full_name.icontains(q.strip(), autoescape=True))
        rows = (await db.execute(stmt)).all()
        infos = await ops.section_infos(db, {s for *_, s in rows if s})
        options: dict[uuid.UUID, list[ContactOption]] = {}
        if role == "parent":
            teachers = await _teachers_of(db, {s for *_, s in rows if s})
            for i, _, section in rows:
                office = ContactOption(
                    membership_id=None, name="School office", detail="Administration"
                )
                options[i] = [office] + [
                    ContactOption(membership_id=m, name=n, detail=", ".join(what))
                    for m, (n, what) in sorted(
                        teachers.get(section, {}).items(), key=lambda t: t[1][0].lower()
                    )
                ]
        else:
            linked = await notices.guardian_members(db, (i for i, *_ in rows))
            names = await academics.member_names(db, (m for v in linked.values() for m in v))
            for i, *_ in rows:
                options[i] = [
                    ContactOption(membership_id=m, name=names[m], detail="Verified guardian")
                    for m in sorted(linked[i], key=lambda m: names[m].lower())
                ]
        return [
            WritableStudent(
                student_id=i,
                student_name=n,
                section_label=infos[s].label if s else None,
                contacts=options[i],
            )
            for i, n, s in rows
            if options[i]
        ]


# ---- conversations ------------------------------------------------------------------------------


@router.get("", response_model=list[ConversationRow])
async def list_conversations(
    status: ConversationStatus | None = None,
    escalated: bool = False,
    q: str = Query("", max_length=80),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0, le=10_000),
    principal: Principal = Depends(require()),
) -> list[ConversationRow]:
    role = _role(principal)
    async with tenant(principal) as db:
        me = academics.member_id(principal)
        stmt = select(Conversation).join(Student, Student.id == Conversation.student_id)
        if role == "parent":
            stmt = stmt.where(
                Conversation.parent_membership_id == me,
                Conversation.student_id.in_(await ops.linked_student_ids(db, principal)),
            )
        elif role == "teacher":
            mine = await ops.teacher_section_ids(db, me, await ops.active_year_id(db))
            stmt = stmt.where(
                Conversation.teacher_membership_id == me,
                Conversation.student_id.in_(
                    select(Enrollment.student_id).where(
                        Enrollment.section_id.in_(mine), Enrollment.status == "active"
                    )
                ),
            )
        if status:
            stmt = stmt.where(Conversation.status == status)
        if escalated:
            stmt = stmt.where(Conversation.escalated_at.is_not(None))
        if q.strip():
            stmt = stmt.where(
                or_(
                    Student.full_name.icontains(q.strip(), autoescape=True),
                    Conversation.subject.icontains(q.strip(), autoescape=True),
                )
            )
        found = await db.execute(
            stmt.order_by(Conversation.last_message_at.desc(), Conversation.id)
            .limit(limit)
            .offset(offset)
        )
        return await _rows(db, principal, list(found.scalars()))


async def _post(
    db: AsyncSession, p: Principal, c: Conversation, body: str, kind: str = "message"
) -> Message:
    m = Message(
        school_id=c.school_id,
        conversation_id=c.id,
        kind=kind,
        sender_membership_id=academics.member_id(p),
        sender_role=_role(p),
        body=body,
    )
    db.add(m)
    await db.flush()
    c.last_message_at = datetime.now(UTC)
    if kind == "message":
        await _tell(db, p, c, m)
    return m


async def _tell(db: AsyncSession, p: Principal, c: Conversation, m: Message) -> None:
    """The others in the conversation. The notice doesn't quote the message."""
    to = {c.parent_membership_id}
    if c.teacher_membership_id:
        to.add(c.teacher_membership_id)
    if c.teacher_membership_id is None or c.escalated_at:
        admins = await db.execute(
            select(Membership.id).where(
                Membership.role == "school_admin", Membership.status == "active"
            )
        )
        to |= set(admins.scalars())
    to.discard(academics.member_id(p))
    await notices.notify(
        db,
        c.school_id,
        to,
        kind="message",
        title="New message",
        body=c.subject,
        link=f"/app/messages?id={c.id}",
        key=f"message:{m.id}",
        channels=("email",),
    )


async def _limit(p: Principal, what: str, limit: int, seconds: int) -> None:
    if not (await ratelimit.hit(what, str(p.user_id), limit, seconds)).allowed:
        raise AppError("rate_limited", "You have sent many messages. Try again later.", 429)


async def _detail(db: AsyncSession, p: Principal, c: Conversation) -> ConversationDetail:
    await db.flush()
    row = (await _rows(db, p, [c]))[0]
    me, role = academics.member_id(p), _role(p)
    messages = list(
        (
            await db.execute(
                select(Message)
                .where(Message.conversation_id == c.id)
                .order_by(Message.seq.desc())
                .limit(200)
            )
        ).scalars()
    )[::-1]
    names = await academics.member_names(db, (m.sender_membership_id for m in messages))
    found = await attachments(db, CommunicationFile.message_id, [m.id for m in messages])
    if messages:
        await db.execute(
            insert(ConversationRead)
            .values(
                school_id=c.school_id,
                conversation_id=c.id,
                membership_id=me,
                last_seq=messages[-1].seq,
            )
            .on_conflict_do_update(
                index_elements=["school_id", "conversation_id", "membership_id"],
                set_={"last_seq": messages[-1].seq},
            )
        )
    blocked = await _blocked(db, p, c)
    return ConversationDetail(
        conversation=row,
        messages=[
            MessageOut.model_validate(
                {
                    "id": m.id,
                    "kind": m.kind,
                    "sender_name": names.get(m.sender_membership_id, "School"),
                    "sender_role": m.sender_role,
                    "mine": m.sender_membership_id == me,
                    "body": m.body,
                    "files": found[m.id],
                    "created_at": m.created_at,
                }
            )
            for m in messages
        ],
        can_write=blocked is None,
        can_escalate=c.status == "open"
        and c.teacher_membership_id is not None
        and c.escalated_at is None,
        can_close=c.status == "open" and (role != "school_admin" or blocked is None),
        blocked_reason=blocked,
    )


@router.post("", response_model=ConversationDetail, status_code=201)
async def start(
    body: ConversationInput, principal: Principal = Depends(require())
) -> ConversationDetail:
    role = _role(principal)
    await _limit(principal, "conversation", 10, 86400)
    async with tenant(principal) as db:
        me = academics.member_id(principal)
        guardian, teacher = body.guardian_membership_id, body.teacher_membership_id
        if role == "parent":
            await ops.require_linked_student(db, principal, body.student_id)
            guardian = me
            if teacher and not await _teaches(db, teacher, body.student_id):
                raise NotFoundError("That teacher doesn't teach this student.")
        else:
            # A teacher always writes as themselves, the administration as the office.
            teacher = me if role == "teacher" else None
            if role == "teacher" and not await _teaches(db, me, body.student_id):
                raise NotFoundError("That student doesn't exist.")
            if guardian is None or not await _verified(db, guardian, body.student_id):
                raise NotFoundError("That guardian isn't linked to this student.")
        c = Conversation(
            school_id=principal.school_id,
            student_id=body.student_id,
            parent_membership_id=guardian,
            teacher_membership_id=teacher,
            topic=body.topic,
            subject=body.subject,
        )
        reason = await _blocked(db, principal, c)
        if reason:
            raise AppError("messages_off", reason, 409)
        db.add(c)
        await db.flush()
        await _post(db, principal, c, body.body)
        audit(principal, db, "conversation.started", "conversation", c.id, topic=c.topic)
        return await _detail(db, principal, c)


@router.get("/{conversation_id}", response_model=ConversationDetail)
async def read(
    conversation_id: uuid.UUID, principal: Principal = Depends(require())
) -> ConversationDetail:
    async with tenant(principal) as db:
        c = await load_conversation(db, principal, conversation_id)
        if (
            _role(principal) == "school_admin"
            and c.teacher_membership_id is not None
            and c.escalated_at is None
        ):
            audit(principal, db, "conversation.opened_by_office", "conversation", c.id)
            seen = await db.execute(
                select(Message.id).where(
                    Message.conversation_id == c.id,
                    Message.kind == "event",
                    Message.sender_membership_id == academics.member_id(principal),
                )
            )
            if seen.first() is None:
                await _post(
                    db, principal, c, "The school office opened this conversation.", "event"
                )
        return await _detail(db, principal, c)


@router.post("/{conversation_id}/messages", response_model=ConversationDetail, status_code=201)
async def reply(
    conversation_id: uuid.UUID,
    body: MessageInput,
    principal: Principal = Depends(require()),
) -> ConversationDetail:
    await _limit(principal, "message", 30, 3600)
    async with tenant(principal) as db:
        c = await load_conversation(db, principal, conversation_id, lock=True)
        reason = await _blocked(db, principal, c)
        if reason:
            raise AppError("cannot_write", reason, 409)
        m = await _post(db, principal, c, body.body)
        for f in body.files:
            db.add(new_file(principal, f, message_id=m.id))
        return await _detail(db, principal, c)


async def _event(
    conversation_id: uuid.UUID, principal: Principal, change: Any, action: str
) -> ConversationDetail:
    async with tenant(principal) as db:
        c = await load_conversation(db, principal, conversation_id, lock=True)
        if c.status == "closed":
            raise AppError("conversation_closed", "This conversation is already closed.", 409)
        await change(db, c)
        audit(principal, db, action, "conversation", c.id)
        return await _detail(db, principal, c)


@router.post("/{conversation_id}/escalate", response_model=ConversationDetail)
async def escalate(
    conversation_id: uuid.UUID,
    body: ExplanationInput,
    principal: Principal = Depends(require()),
) -> ConversationDetail:
    """Brings the school office into a conversation between a guardian and a teacher."""

    async def change(db: AsyncSession, c: Conversation) -> None:
        if c.teacher_membership_id is None or c.escalated_at:
            raise AppError("already_office", "The school office already takes part.", 409)
        c.escalated_at, c.escalated_by = datetime.now(UTC), principal.user_id
        await db.flush()
        m = await _post(db, principal, c, f"Brought in the school office: {body.reason}", "event")
        await _tell(db, principal, c, m)

    return await _event(conversation_id, principal, change, "conversation.escalated")


@router.post("/{conversation_id}/close", response_model=ConversationDetail)
async def close(
    conversation_id: uuid.UUID, principal: Principal = Depends(require())
) -> ConversationDetail:
    async def change(db: AsyncSession, c: Conversation) -> None:
        if _role(principal) == "school_admin" and c.teacher_membership_id and not c.escalated_at:
            raise AppError("not_in_conversation", "Escalate it first.", 409)
        await _post(db, principal, c, "Closed the conversation.", "event")
        c.status, c.closed_at, c.closed_by = "closed", datetime.now(UTC), principal.user_id

    return await _event(conversation_id, principal, change, "conversation.closed")
