"""Announcements. An administrator (`notices.manage`) addresses anyone in the school and sees all of
them; a teacher (`notices.publish`) addresses students and guardians of the sections they teach and
sees their own. Readers get only what was addressed to them, until it expires or is archived."""

import uuid
from collections.abc import Sequence
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, undefer

from app.api.v1.fees_setup import audit
from app.api.v1.school import tenant
from app.auth.principal import Principal, require
from app.core import ratelimit
from app.core.errors import AppError, NotFoundError
from app.models import (
    Announcement,
    AnnouncementEvent,
    AnnouncementRecipient,
    CommunicationFile,
    Conversation,
    GuardianLink,
    Membership,
    Message,
    MessageDelivery,
    SchoolClass,
    User,
)
from app.schemas.communication import (
    AnnouncementDetail,
    AnnouncementEventOut,
    AnnouncementInput,
    AnnouncementRow,
    AnnouncementStatus,
    AttachmentInput,
    AttachmentOut,
    Audience,
    AudiencePreview,
    DeliveryCount,
    ExplanationInput,
    MyAnnouncement,
    PublishInput,
    RecipientRow,
)
from app.services import academics, files, ops
from app.services import announcements as service

router = APIRouter(tags=["announcements"])
PUBLISH = "notices.publish"
MANAGE = "notices.manage"
READ = "notices.read"
MAX_FILES = 5
MAX_BYTES = 5 * 1024 * 1024
R = AnnouncementRecipient
WORDS = {
    "teacher": "teachers",
    "student": "students",
    "parent": "guardians",
    "accountant": "accountants",
    "school_admin": "administrators",
}


async def attachments(
    db: AsyncSession, column: Any, ids: Sequence[uuid.UUID]
) -> dict[uuid.UUID, list[AttachmentOut]]:
    out: dict[uuid.UUID, list[AttachmentOut]] = {i: [] for i in ids}
    rows = await db.execute(
        select(CommunicationFile).where(column.in_(ids)).order_by(CommunicationFile.created_at)
    )
    for f in rows.scalars():
        owner = f.announcement_id or f.message_id
        assert owner is not None
        out[owner].append(AttachmentOut.model_validate(f, from_attributes=True))
    return out


def new_file(p: Principal, body: AttachmentInput, **owner: uuid.UUID) -> CommunicationFile:
    f = files.check_upload(
        body.file_name, body.data, max_bytes=MAX_BYTES, allowed=["pdf", "image", "document", "text"]
    )
    return CommunicationFile(
        school_id=p.school_id,
        file_name=f.name,
        content_type=f.content_type,
        byte_size=len(f.data),
        sha256=f.sha256,
        data=f.data,
        uploaded_by=p.user_id,
        **owner,
    )


# ---- writing -----------------------------------------------------------------------------------


async def _load(
    db: AsyncSession, p: Principal, announcement_id: uuid.UUID, *, lock: bool = False
) -> Announcement:
    a = await db.get(Announcement, announcement_id, with_for_update=lock or None)
    if a is None or (
        MANAGE not in p.permissions and a.created_by_membership_id != academics.member_id(p)
    ):
        raise NotFoundError("That announcement doesn't exist.")
    return a


async def _check_audience(db: AsyncSession, p: Principal, audience: Audience) -> dict[str, Any]:
    data = audience.model_dump(mode="json")
    await service.check_ids(db, data)
    if MANAGE not in p.permissions and not await service.teacher_may(
        db, academics.member_id(p), data
    ):
        raise AppError(
            "audience_not_allowed",
            "You can write to students and guardians of the classes you teach.",
            403,
        )
    return data


def _unpublished(a: Announcement) -> None:
    if a.status not in ("draft", "scheduled"):
        raise AppError(
            "announcement_final", "A published announcement can't be changed. Archive it.", 409
        )


async def _labels(db: AsyncSession, rows: Sequence[Announcement]) -> dict[uuid.UUID, str]:
    sections = {i for a in rows if a.audience["scope"] == "sections" for i in a.audience["ids"]}
    classes = {i for a in rows if a.audience["scope"] == "classes" for i in a.audience["ids"]}
    infos = await ops.section_infos(db, {uuid.UUID(i) for i in sections}) if sections else {}
    names = {str(i): s.label for i, s in infos.items()}
    if classes:
        found = await db.execute(
            select(SchoolClass.id, SchoolClass.name).where(
                SchoolClass.id.in_([uuid.UUID(i) for i in classes])
            )
        )
        names |= {str(i): n for i, n in found.all()}
    out = {}
    for a in rows:
        who = ", ".join(WORDS[r] for r in a.audience["roles"]).capitalize()
        ids = a.audience["ids"]
        if a.audience["scope"] == "school":
            where = "whole school"
        elif a.audience["scope"] == "students":
            where = f"{len(ids)} selected student{'s' if len(ids) > 1 else ''}"
        else:
            where = ", ".join(sorted(names.get(i, "?") for i in ids)[:4])
            where += f" and {len(ids) - 4} more" if len(ids) > 4 else ""
        out[a.id] = f"{who}: {where}"
    return out


async def _rows(db: AsyncSession, found: Sequence[Announcement]) -> list[AnnouncementRow]:
    ids = [a.id for a in found]
    counts = {
        i: (n, read, ack)
        for i, n, read, ack in (
            await db.execute(
                select(
                    R.announcement_id,
                    func.count(),
                    func.count(R.read_at),
                    func.count(R.acknowledged_at),
                )
                .where(R.announcement_id.in_(ids))
                .group_by(R.announcement_id)
            )
        ).all()
    }
    labels = await _labels(db, found)
    names = await academics.member_names(db, (a.created_by_membership_id for a in found))
    now = datetime.now(UTC)
    out = []
    for a in found:
        n, read, ack = counts.get(a.id, (0, 0, 0))
        out.append(
            AnnouncementRow.model_validate(
                {
                    **{
                        k: getattr(a, k) for k in AnnouncementRow.model_fields if k in _column_names
                    },
                    "audience_label": labels[a.id],
                    "author_name": names.get(a.created_by_membership_id),
                    "expired": a.expires_at is not None and a.expires_at <= now,
                    "recipients": n,
                    "read": read,
                    "acknowledged": ack,
                }
            )
        )
    return out


_column_names = set(Announcement.__table__.columns.keys())


async def _detail(db: AsyncSession, a: Announcement) -> AnnouncementDetail:
    await db.refresh(a)
    events = list(
        (
            await db.execute(
                select(AnnouncementEvent)
                .where(AnnouncementEvent.announcement_id == a.id)
                .order_by(AnnouncementEvent.seq)
            )
        ).scalars()
    )
    names = await academics.user_names(db, (e.actor_user_id for e in events))
    deliveries = await db.execute(
        select(MessageDelivery.channel, MessageDelivery.status, func.count())
        .where(MessageDelivery.dedupe_key == f"announcement:{a.id}")
        .group_by(MessageDelivery.channel, MessageDelivery.status)
        .order_by(MessageDelivery.channel, MessageDelivery.status)
    )
    return AnnouncementDetail(
        summary=(await _rows(db, [a]))[0],
        body=a.body,
        audience=Audience.model_validate(a.audience),
        channels=list(a.channels or []),
        can_manage=a.status in ("draft", "scheduled", "published"),
        files=(await attachments(db, CommunicationFile.announcement_id, [a.id]))[a.id],
        history=[
            AnnouncementEventOut.model_validate(
                {
                    "event": e.event,
                    "version": e.version,
                    "title": e.content["title"],
                    "reason": e.reason,
                    "actor_name": names.get(e.actor_user_id) if e.actor_user_id else None,
                    "created_at": e.created_at,
                }
            )
            for e in events
        ],
        deliveries=[
            DeliveryCount.model_validate({"channel": c, "status": s, "count": n})
            for c, s, n in deliveries.all()
        ],
    )


@router.get("/announcements", response_model=list[AnnouncementRow])
async def list_announcements(
    status: AnnouncementStatus | None = None,
    q: str = Query("", max_length=80),
    limit: int = Query(50, ge=1, le=100),
    offset: int = Query(0, ge=0, le=10_000),
    principal: Principal = Depends(require(PUBLISH)),
) -> list[AnnouncementRow]:
    async with tenant(principal) as db:
        stmt = select(Announcement)
        if MANAGE not in principal.permissions:
            stmt = stmt.where(
                Announcement.created_by_membership_id == academics.member_id(principal)
            )
        if status:
            stmt = stmt.where(Announcement.status == status)
        if q.strip():
            stmt = stmt.where(Announcement.title.icontains(q.strip(), autoescape=True))
        rows = await db.execute(
            stmt.order_by(Announcement.updated_at.desc(), Announcement.id)
            .limit(limit)
            .offset(offset)
        )
        return await _rows(db, list(rows.scalars()))


@router.post("/announcements", response_model=AnnouncementDetail, status_code=201)
async def create_announcement(
    body: AnnouncementInput, principal: Principal = Depends(require(PUBLISH))
) -> AnnouncementDetail:
    async with tenant(principal) as db:
        audience = await _check_audience(db, principal, body.audience)
        a = Announcement(
            school_id=principal.school_id,
            **body.model_dump(exclude={"audience"}),
            audience=audience,
            created_by_user_id=principal.user_id,
            created_by_membership_id=academics.member_id(principal),
        )
        db.add(a)
        await db.flush()
        await service.record(db, a, "created", principal.user_id)
        audit(principal, db, "announcement.created", "announcement", a.id)
        return await _detail(db, a)


@router.post("/announcements/audience", response_model=AudiencePreview)
async def preview_audience(
    body: Audience, principal: Principal = Depends(require(PUBLISH))
) -> AudiencePreview:
    """How many people it would reach if it were published now."""
    async with tenant(principal) as db:
        people = await service.resolve(db, await _check_audience(db, principal, body))
        by_role: dict[str, int] = {}
        for role, _ in people.values():
            by_role[role] = by_role.get(role, 0) + 1
        return AudiencePreview(recipients=len(people), by_role=by_role)


@router.get("/announcements/{announcement_id}", response_model=AnnouncementDetail)
async def get_announcement(
    announcement_id: uuid.UUID, principal: Principal = Depends(require(PUBLISH))
) -> AnnouncementDetail:
    async with tenant(principal) as db:
        return await _detail(db, await _load(db, principal, announcement_id))


@router.put("/announcements/{announcement_id}", response_model=AnnouncementDetail)
async def edit_announcement(
    announcement_id: uuid.UUID,
    body: AnnouncementInput,
    principal: Principal = Depends(require(PUBLISH)),
) -> AnnouncementDetail:
    """Before publication only. A scheduled one keeps its time."""
    async with tenant(principal) as db:
        a = await _load(db, principal, announcement_id, lock=True)
        _unpublished(a)
        audience = await _check_audience(db, principal, body.audience)
        for k, v in body.model_dump(exclude={"audience"}).items():
            setattr(a, k, v)
        a.audience, a.version = audience, a.version + 1
        _check_times(a, a.publish_at)
        await db.flush()
        await service.record(db, a, "edited", principal.user_id)
        if a.status == "scheduled":
            await service.schedule(db, a)
        audit(principal, db, "announcement.edited", "announcement", a.id, version=a.version)
        return await _detail(db, a)


def _check_times(a: Announcement, at: datetime | None) -> None:
    if a.expires_at and a.expires_at <= (at or datetime.now(UTC)):
        raise AppError("expires_too_early", "It would expire before it is published.", 422)


@router.post("/announcements/{announcement_id}/publish", response_model=AnnouncementDetail)
async def publish_announcement(
    announcement_id: uuid.UUID,
    body: PublishInput,
    principal: Principal = Depends(require(PUBLISH)),
) -> AnnouncementDetail:
    async with tenant(principal) as db:
        a = await _load(db, principal, announcement_id, lock=True)
        _unpublished(a)
        await _check_audience(db, principal, Audience.model_validate(a.audience))
        now = datetime.now(UTC)
        _check_times(a, body.at)
        if body.at is not None:
            if not now < body.at <= now + timedelta(days=366):
                raise AppError("bad_time", "Choose a time in the coming year.", 422)
            a.status, a.publish_at, a.version = "scheduled", body.at, a.version + 1
            await db.flush()
            await service.record(db, a, "scheduled", principal.user_id)
            await service.schedule(db, a)
            audit(principal, db, "announcement.scheduled", "announcement", a.id)
            return await _detail(db, a)
        reached = await service.publish(db, a, principal.user_id)
        if not reached:
            raise AppError("no_recipients", "Nobody would receive this announcement.", 422)
        audit(principal, db, "announcement.published", "announcement", a.id, recipients=reached)
        return await _detail(db, a)


@router.post("/announcements/{announcement_id}/unschedule", response_model=AnnouncementDetail)
async def unschedule(
    announcement_id: uuid.UUID, principal: Principal = Depends(require(PUBLISH))
) -> AnnouncementDetail:
    """Back to a draft."""
    async with tenant(principal) as db:
        a = await _load(db, principal, announcement_id, lock=True)
        if a.status != "scheduled":
            raise AppError("not_scheduled", "This announcement isn't scheduled.", 409)
        a.status, a.publish_at, a.version = "draft", None, a.version + 1
        await db.flush()
        await service.record(db, a, "unscheduled", principal.user_id)
        audit(principal, db, "announcement.unscheduled", "announcement", a.id)
        return await _detail(db, a)


@router.post("/announcements/{announcement_id}/cancel", response_model=AnnouncementDetail)
async def cancel(
    announcement_id: uuid.UUID,
    body: ExplanationInput,
    principal: Principal = Depends(require(PUBLISH)),
) -> AnnouncementDetail:
    async with tenant(principal) as db:
        a = await _load(db, principal, announcement_id, lock=True)
        _unpublished(a)
        a.status = "cancelled"
        await db.flush()
        await service.record(db, a, "cancelled", principal.user_id, body.reason)
        audit(principal, db, "announcement.cancelled", "announcement", a.id)
        return await _detail(db, a)


@router.post("/announcements/{announcement_id}/archive", response_model=AnnouncementDetail)
async def archive(
    announcement_id: uuid.UUID,
    body: ExplanationInput,
    principal: Principal = Depends(require(PUBLISH)),
) -> AnnouncementDetail:
    """Takes a published announcement away from its readers. The record stays."""
    async with tenant(principal) as db:
        a = await _load(db, principal, announcement_id, lock=True)
        if a.status != "published":
            raise AppError("not_published", "Only a published announcement can be archived.", 409)
        a.status = "archived"
        await db.flush()
        await service.record(db, a, "archived", principal.user_id, body.reason)
        audit(principal, db, "announcement.archived", "announcement", a.id)
        return await _detail(db, a)


@router.get("/announcements/{announcement_id}/recipients", response_model=list[RecipientRow])
async def recipients(
    announcement_id: uuid.UUID,
    missing: bool = False,
    principal: Principal = Depends(require(PUBLISH)),
) -> list[RecipientRow]:
    """`missing`: only those who haven't read it (or acknowledged it, where asked)."""
    async with tenant(principal) as db:
        a = await _load(db, principal, announcement_id)
        stmt = (
            select(User.full_name, Membership.role, R.read_at, R.acknowledged_at)
            .join(Membership, Membership.id == R.membership_id)
            .join(User, User.id == Membership.user_id)
            .where(R.announcement_id == a.id)
            .order_by(func.lower(User.full_name))
            .limit(5000)
        )
        if missing:
            stmt = stmt.where((R.acknowledged_at if a.requires_ack else R.read_at).is_(None))
        return [
            RecipientRow.model_validate(
                {"name": n, "role": r, "read_at": read, "acknowledged_at": ack}
            )
            for n, r, read, ack in (await db.execute(stmt)).all()
        ]


# ---- attachments -------------------------------------------------------------------------------


@router.post(
    "/announcements/{announcement_id}/files", response_model=AnnouncementDetail, status_code=201
)
async def add_file(
    announcement_id: uuid.UUID,
    body: AttachmentInput,
    principal: Principal = Depends(require(PUBLISH)),
) -> AnnouncementDetail:
    async with tenant(principal) as db:
        a = await _load(db, principal, announcement_id, lock=True)
        _unpublished(a)
        count = (
            await db.execute(
                select(func.count()).where(CommunicationFile.announcement_id == announcement_id)
            )
        ).scalar_one()
        if count >= MAX_FILES:
            raise AppError("too_many_files", f"At most {MAX_FILES} files.", 422)
        f = new_file(principal, body, announcement_id=a.id)
        db.add(f)
        await db.flush()
        audit(principal, db, "announcement.file_added", "communication_file", f.id)
        return await _detail(db, a)


@router.delete(
    "/announcements/{announcement_id}/files/{file_id}", response_model=AnnouncementDetail
)
async def remove_file(
    announcement_id: uuid.UUID,
    file_id: uuid.UUID,
    principal: Principal = Depends(require(PUBLISH)),
) -> AnnouncementDetail:
    async with tenant(principal) as db:
        a = await _load(db, principal, announcement_id, lock=True)
        _unpublished(a)
        f = await db.get(CommunicationFile, file_id)
        if f is None or f.announcement_id != a.id:
            raise NotFoundError("That file doesn't exist.")
        await db.delete(f)
        await db.flush()
        audit(principal, db, "announcement.file_removed", "communication_file", file_id)
        return await _detail(db, a)


@router.get("/communication-files/{file_id}")
async def download(file_id: uuid.UUID, principal: Principal = Depends(require())) -> Response:
    """Access follows the announcement or the conversation the file belongs to, at this moment."""
    from app.api.v1.conversations import load_conversation

    if not (await ratelimit.hit("comm_file", str(principal.user_id), 120, 3600)).allowed:
        raise AppError("rate_limited", "Too many downloads. Try again later.", 429)

    async with tenant(principal) as db:
        f = (
            await db.execute(
                select(CommunicationFile)
                .where(CommunicationFile.id == file_id)
                .options(undefer(CommunicationFile.data))
            )
        ).scalar_one_or_none()
        missing = NotFoundError("That file doesn't exist.")
        if f is None:
            raise missing
        if f.announcement_id is not None:
            readable = await db.execute(
                select(Announcement.id).where(
                    Announcement.id == f.announcement_id, _mine(principal, datetime.now(UTC))
                )
            )
            if READ not in principal.permissions or readable.first() is None:
                if PUBLISH not in principal.permissions:
                    raise missing
                await _load(db, principal, f.announcement_id)
        else:
            owner = (
                await db.execute(
                    select(Conversation.id)
                    .join(Message, Message.conversation_id == Conversation.id)
                    .where(Message.id == f.message_id)
                )
            ).scalar_one()
            await load_conversation(db, principal, owner)
        ascii_name = "".join(c if c.isascii() and c not in '"\\' else "_" for c in f.file_name)
        return Response(
            content=f.data,
            media_type=f.content_type,
            headers={
                "Content-Disposition": f'attachment; filename="{ascii_name}"; '
                f"filename*=UTF-8''{quote(f.file_name)}",
                "Cache-Control": "private, no-store",
            },
        )


# ---- reading -----------------------------------------------------------------------------------


def _mine(p: Principal, now: datetime) -> Any:
    """Published, not expired, addressed to the caller; for guardians, while at least one of the
    children it concerned is still verified as theirs."""
    member = academics.member_id(p)
    mine = aliased(AnnouncementRecipient)
    where = [mine.announcement_id == Announcement.id, mine.membership_id == member]
    if p.membership and p.membership.role == "parent":
        linked = select(GuardianLink.id).where(
            GuardianLink.parent_membership_id == member,
            GuardianLink.status == "verified",
            GuardianLink.student_id == func.any(mine.student_ids),
        )
        where.append(linked.correlate(mine).exists())
    return and_(
        Announcement.status == "published",
        or_(Announcement.expires_at.is_(None), Announcement.expires_at > now),
        select(mine.id).where(*where).correlate(Announcement).exists(),
    )


@router.get("/me/announcements", response_model=list[MyAnnouncement])
async def my_announcements(
    limit: int = Query(50, ge=1, le=100),
    principal: Principal = Depends(require(READ)),
) -> list[MyAnnouncement]:
    async with tenant(principal) as db:
        member = academics.member_id(principal)
        rows = (
            await db.execute(
                select(Announcement, R.read_at, R.acknowledged_at)
                .join(R, and_(R.announcement_id == Announcement.id, R.membership_id == member))
                .where(_mine(principal, datetime.now(UTC)))
                .order_by(Announcement.published_at.desc(), Announcement.id)
                .limit(limit)
            )
        ).all()
        names = await academics.member_names(db, (a.created_by_membership_id for a, *_ in rows))
        found = await attachments(db, CommunicationFile.announcement_id, [a.id for a, *_ in rows])
        return [
            MyAnnouncement.model_validate(
                {
                    "id": a.id,
                    "title": a.title,
                    "body": a.body,
                    "priority": a.priority,
                    "requires_ack": a.requires_ack,
                    "author_name": names.get(a.created_by_membership_id),
                    "published_at": a.published_at,
                    "expires_at": a.expires_at,
                    "read": read is not None,
                    "acknowledged": ack is not None,
                    "files": found[a.id],
                }
            )
            for a, read, ack in rows
        ]


async def _mark(p: Principal, announcement_id: uuid.UUID, *, ack: bool) -> None:
    async with tenant(p) as db:
        a = (
            await db.execute(
                select(Announcement).where(
                    Announcement.id == announcement_id, _mine(p, datetime.now(UTC))
                )
            )
        ).scalar_one_or_none()
        if a is None:
            raise NotFoundError("That announcement doesn't exist.")
        if ack and not a.requires_ack:
            raise AppError("no_ack", "This announcement doesn't ask for that.", 409)
        row = and_(R.announcement_id == a.id, R.membership_id == academics.member_id(p))
        now = datetime.now(UTC)
        await db.execute(update(R).where(row, R.read_at.is_(None)).values(read_at=now))
        if ack:  # the first time counts
            first = await db.execute(
                update(R)
                .where(row, R.acknowledged_at.is_(None))
                .values(acknowledged_at=now)
                .returning(R.id)
            )
            if first.first():
                audit(p, db, "announcement.acknowledged", "announcement", a.id)


@router.post("/me/announcements/{announcement_id}/read", status_code=204)
async def mark_read(
    announcement_id: uuid.UUID, principal: Principal = Depends(require(READ))
) -> None:
    await _mark(principal, announcement_id, ack=False)


@router.post("/me/announcements/{announcement_id}/acknowledge", status_code=204)
async def acknowledge(
    announcement_id: uuid.UUID, principal: Principal = Depends(require(READ))
) -> None:
    if not (await ratelimit.hit("acknowledge", str(principal.user_id), 120, 3600)).allowed:
        raise AppError("rate_limited", "Too many requests.", 429)
    await _mark(principal, announcement_id, ack=True)
