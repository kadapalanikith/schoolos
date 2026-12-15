"""F. Timetable: periods (bell schedule) per academic year, versioned weekly timetables
(draft → published → archived) and slots.

Conflict rules (TD-036): within one version, a section, a teacher and a room can each
hold at most one slot per (weekday, period). They are checked before writing — so the
user gets an explanation — and enforced by unique constraints in PostgreSQL, so two
concurrent edits can never double-book (the loser gets the same explanation).
Published and archived versions are immutable (database trigger); edit a copy instead."""

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Response
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.academics import teacher_names
from app.api.v1.school import tenant
from app.auth.principal import Principal, require
from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.models import (
    ClassSubject,
    Membership,
    Period,
    Room,
    Section,
    Subject,
    TeachingAssignment,
    TimetableSlot,
    TimetableVersion,
)
from app.schemas.ops import (
    ConflictCheck,
    PeriodCreate,
    PeriodOut,
    PeriodUpdate,
    PublishRequest,
    SlotConflict,
    SlotCreate,
    SlotOut,
    TimetableView,
    VersionCreate,
    VersionOut,
)
from app.services import ops
from app.services.audit import record_tenant

router = APIRouter(prefix="/school/timetable", tags=["school-timetable"])
me_router = APIRouter(prefix="/me", tags=["me"])

MANAGE = "school.timetable.manage"
READERS = frozenset(
    {MANAGE, "timetable.read.own", "timetable.read.linked_children", "school.reports.read"}
)
DAY_NAMES = {
    1: "Monday",
    2: "Tuesday",
    3: "Wednesday",
    4: "Thursday",
    5: "Friday",
    6: "Saturday",
    7: "Sunday",
}


def _audit(p: Principal, db: AsyncSession, action: str, entity: str, eid: Any, **meta: Any) -> None:
    record_tenant(
        db,
        school_id=p.school_id,
        actor=p.actor(),
        action=action,
        entity_type=entity,
        entity_id=eid,
        metadata=meta or None,
    )


def period_out(p: Period) -> PeriodOut:
    return PeriodOut(
        id=p.id,
        academic_year_id=p.academic_year_id,
        sequence=p.sequence,
        name=p.name,
        starts_at=p.starts_at,
        ends_at=p.ends_at,
        kind=p.kind,
    )


async def version_out(db: AsyncSession, v: TimetableVersion) -> VersionOut:
    count = (
        await db.execute(
            select(func.count()).select_from(TimetableSlot).where(TimetableSlot.version_id == v.id)
        )
    ).scalar_one()
    return VersionOut(
        id=v.id,
        academic_year_id=v.academic_year_id,
        name=v.name,
        status=v.status,
        effective_from=v.effective_from,
        based_on_version_id=v.based_on_version_id,
        notes=v.notes,
        published_at=v.published_at,
        archived_at=v.archived_at,
        created_at=v.created_at,
        slot_count=int(count),
    )


async def slot_outs(db: AsyncSession, slots: list[TimetableSlot]) -> list[SlotOut]:
    if not slots:
        return []
    periods = {
        p.id: p
        for p in (
            await db.execute(select(Period).where(Period.id.in_({s.period_id for s in slots})))
        ).scalars()
    }
    infos = await ops.section_infos(db, {s.section_id for s in slots})
    subjects = {
        x.id: x
        for x in (
            await db.execute(select(Subject).where(Subject.id.in_({s.subject_id for s in slots})))
        ).scalars()
    }
    names = await teacher_names(db, {s.teacher_membership_id for s in slots})
    room_ids = {s.room_id for s in slots if s.room_id}
    rooms = (
        {
            r.id: r.name
            for r in (await db.execute(select(Room).where(Room.id.in_(room_ids)))).scalars()
        }
        if room_ids
        else {}
    )
    out = [
        SlotOut(
            id=s.id,
            version_id=s.version_id,
            weekday=s.weekday,
            period_id=s.period_id,
            period_name=periods[s.period_id].name,
            period_sequence=periods[s.period_id].sequence,
            starts_at=periods[s.period_id].starts_at,
            ends_at=periods[s.period_id].ends_at,
            section_id=s.section_id,
            section_label=infos[s.section_id].label,
            subject_id=s.subject_id,
            subject_code=subjects[s.subject_id].code,
            subject_name=subjects[s.subject_id].name,
            teacher_membership_id=s.teacher_membership_id,
            teacher_name=names.get(s.teacher_membership_id, "—"),
            room_id=s.room_id,
            room_name=rooms.get(s.room_id) if s.room_id else None,
        )
        for s in slots
    ]
    return sorted(out, key=lambda o: (o.weekday, o.period_sequence, o.section_label))


# ---- periods -----------------------------------------------------------------------------


def _check_reader(principal: Principal) -> None:
    if not principal.permissions & READERS:
        raise ForbiddenError


@router.get("/periods", response_model=list[PeriodOut])
async def list_periods(
    academic_year_id: uuid.UUID | None = None, principal: Principal = Depends(require())
) -> list[PeriodOut]:
    _check_reader(principal)
    async with tenant(principal) as db:
        y = await ops.resolve_year(db, academic_year_id, required=False)
        if y is None:
            return []
        rows = (
            await db.execute(
                select(Period).where(Period.academic_year_id == y.id).order_by(Period.sequence)
            )
        ).scalars()
        return [period_out(p) for p in rows]


async def _overlapping_period(
    db: AsyncSession, year_id: uuid.UUID, starts: Any, ends: Any, exclude: uuid.UUID | None
) -> Period | None:
    stmt = select(Period).where(
        Period.academic_year_id == year_id, Period.starts_at < ends, Period.ends_at > starts
    )
    if exclude:
        stmt = stmt.where(Period.id != exclude)
    return (await db.execute(stmt.limit(1))).scalar_one_or_none()


@router.post("/periods", response_model=PeriodOut, status_code=201)
async def create_period(
    body: PeriodCreate, principal: Principal = Depends(require(MANAGE))
) -> PeriodOut:
    try:
        async with tenant(principal) as db:
            y = await ops.resolve_year(db, body.academic_year_id)
            assert y is not None
            if y.status == "closed":
                raise AppError("year_closed", "A closed academic year can't be changed.", 409)
            clash = await _overlapping_period(db, y.id, body.starts_at, body.ends_at, None)
            if clash:
                raise AppError("period_overlap", f"This overlaps {clash.name}.", 409)
            p = Period(
                school_id=principal.school_id,
                academic_year_id=y.id,
                sequence=body.sequence,
                name=body.name,
                starts_at=body.starts_at,
                ends_at=body.ends_at,
                kind=body.kind,
            )
            db.add(p)
            await db.flush()
            _audit(principal, db, "period.created", "period", p.id, name=p.name)
            return period_out(p)
    except (IntegrityError, DBAPIError) as exc:
        raise ops.conflict(
            exc,
            {"uq_periods_sequence": ("period_sequence_taken", "Another period has this number.")},
        ) from exc


@router.patch("/periods/{period_id}", response_model=PeriodOut)
async def update_period(
    period_id: uuid.UUID, body: PeriodUpdate, principal: Principal = Depends(require(MANAGE))
) -> PeriodOut:
    try:
        async with tenant(principal) as db:
            p = await db.get(Period, period_id, with_for_update=True)
            if p is None:
                raise NotFoundError("That period doesn't exist.")
            y = await ops.resolve_year(db, p.academic_year_id)
            assert y is not None
            if y.status == "closed":
                raise AppError("year_closed", "A closed academic year can't be changed.", 409)
            changes = body.model_dump(exclude_unset=True, exclude_none=True)
            starts, ends = changes.get("starts_at", p.starts_at), changes.get("ends_at", p.ends_at)
            if ends <= starts:
                raise AppError("invalid_range", "A period must end after it starts.", 422)
            clash = await _overlapping_period(db, p.academic_year_id, starts, ends, p.id)
            if clash:
                raise AppError("period_overlap", f"This overlaps {clash.name}.", 409)
            if changes.get("kind", p.kind) != "lesson":
                used = (
                    await db.execute(
                        select(TimetableSlot.id).where(TimetableSlot.period_id == p.id).limit(1)
                    )
                ).first()
                if used:
                    raise AppError(
                        "period_in_use",
                        "Lessons are scheduled in this period; it must stay a lesson.",
                        409,
                    )
            for k, v in changes.items():
                setattr(p, k, v)
            await db.flush()
            _audit(principal, db, "period.updated", "period", p.id, fields=sorted(changes))
            return period_out(p)
    except (IntegrityError, DBAPIError) as exc:
        raise ops.conflict(
            exc,
            {"uq_periods_sequence": ("period_sequence_taken", "Another period has this number.")},
        ) from exc


# ---- versions ----------------------------------------------------------------------------


@router.get("/versions", response_model=list[VersionOut])
async def list_versions(
    academic_year_id: uuid.UUID | None = None, principal: Principal = Depends(require(MANAGE))
) -> list[VersionOut]:
    async with tenant(principal) as db:
        y = await ops.resolve_year(db, academic_year_id, required=False)
        if y is None:
            return []
        rows = (
            await db.execute(
                select(TimetableVersion)
                .where(TimetableVersion.academic_year_id == y.id)
                .order_by(TimetableVersion.created_at.desc())
            )
        ).scalars()
        return [await version_out(db, v) for v in rows]


@router.post("/versions", response_model=VersionOut, status_code=201)
async def create_version(
    body: VersionCreate, principal: Principal = Depends(require(MANAGE))
) -> VersionOut:
    """A new draft, empty or copied from an existing version (the usual way to change a
    published timetable: copy, edit, publish)."""
    async with tenant(principal) as db:
        source = None
        if body.copy_from_version_id:
            source = await db.get(TimetableVersion, body.copy_from_version_id)
            if source is None:
                raise NotFoundError("The version to copy doesn't exist.")
        y = await ops.resolve_year(db, source.academic_year_id if source else body.academic_year_id)
        assert y is not None
        if y.status == "closed":
            raise AppError("year_closed", "A closed academic year can't be changed.", 409)
        v = TimetableVersion(
            school_id=principal.school_id,
            academic_year_id=y.id,
            name=body.name,
            status="draft",
            based_on_version_id=source.id if source else None,
            notes=body.notes,
            created_by=principal.user_id,
        )
        db.add(v)
        await db.flush()
        copied = 0
        if source:
            for s in (
                await db.execute(select(TimetableSlot).where(TimetableSlot.version_id == source.id))
            ).scalars():
                db.add(
                    TimetableSlot(
                        school_id=principal.school_id,
                        academic_year_id=y.id,
                        version_id=v.id,
                        weekday=s.weekday,
                        period_id=s.period_id,
                        section_id=s.section_id,
                        subject_id=s.subject_id,
                        teacher_membership_id=s.teacher_membership_id,
                        teacher_role="teacher",
                        room_id=s.room_id,
                        created_by=principal.user_id,
                    )
                )
                copied += 1
            await db.flush()
        _audit(principal, db, "timetable.version_created", "timetable_version", v.id, copied=copied)
        return await version_out(db, v)


async def _version(db: AsyncSession, version_id: uuid.UUID, lock: bool = False) -> TimetableVersion:
    v = await db.get(TimetableVersion, version_id, with_for_update=lock)
    if v is None:
        raise NotFoundError("That timetable version doesn't exist.")
    return v


@router.post("/versions/{version_id}/publish", response_model=VersionOut)
async def publish_version(
    version_id: uuid.UUID, body: PublishRequest, principal: Principal = Depends(require(MANAGE))
) -> VersionOut:
    async with tenant(principal) as db:
        v = await _version(db, version_id, lock=True)
        if v.status != "draft":
            raise AppError("not_draft", f"This version is already {v.status}.", 409)
        count = (
            await db.execute(
                select(func.count())
                .select_from(TimetableSlot)
                .where(TimetableSlot.version_id == v.id)
            )
        ).scalar_one()
        if count == 0:
            raise AppError("empty_timetable", "Add at least one lesson before publishing.", 409)
        now = datetime.now(UTC)
        previous = (
            await db.execute(
                select(TimetableVersion)
                .where(
                    TimetableVersion.academic_year_id == v.academic_year_id,
                    TimetableVersion.status == "published",
                )
                .with_for_update()
            )
        ).scalar_one_or_none()
        if previous is not None:
            previous.status, previous.archived_at = "archived", now
            await db.flush()
        v.status, v.published_at, v.published_by = "published", now, principal.user_id
        v.effective_from = body.effective_from or await ops.school_today(db, principal.school_id)
        await db.flush()
        _audit(
            principal,
            db,
            "timetable.published",
            "timetable_version",
            v.id,
            replaced=str(previous.id) if previous else None,
            slots=int(count),
        )
        return await version_out(db, v)


# ---- slots and conflicts ---------------------------------------------------------------------


async def find_conflicts(
    db: AsyncSession, v: TimetableVersion, body: SlotCreate, exclude: uuid.UUID | None = None
) -> ConflictCheck:
    conflicts: list[SlotConflict] = []
    warnings: list[SlotConflict] = []
    day = DAY_NAMES[body.weekday]
    period = await db.get(Period, body.period_id)
    section = await db.get(Section, body.section_id)
    subject = await db.get(Subject, body.subject_id)
    teacher = await db.get(Membership, body.teacher_membership_id)
    room = await db.get(Room, body.room_id) if body.room_id else None
    if period is None or period.academic_year_id != v.academic_year_id:
        raise AppError("invalid_reference", "That period isn't part of this academic year.", 422)
    if section is None or section.academic_year_id != v.academic_year_id:
        raise AppError("invalid_reference", "That section isn't part of this academic year.", 422)
    if subject is None:
        raise AppError("invalid_reference", "That subject doesn't exist.", 422)
    if teacher is None or teacher.role != "teacher":
        raise AppError("not_a_teacher", "Choose a teacher of this school.", 422)
    if body.room_id and room is None:
        raise AppError("invalid_reference", "That room doesn't exist.", 422)
    if period.kind != "lesson":
        conflicts.append(
            SlotConflict(
                kind="inactive", message=f"{period.name} is a {period.kind}, not a lesson period."
            )
        )
    if section.status != "active":
        conflicts.append(SlotConflict(kind="inactive", message="This section is inactive."))
    if subject.status != "active":
        conflicts.append(SlotConflict(kind="inactive", message=f"{subject.name} is inactive."))
    if teacher.status != "active":
        conflicts.append(
            SlotConflict(kind="inactive", message="This teacher's access isn't active.")
        )
    if room is not None and room.status != "active":
        conflicts.append(SlotConflict(kind="inactive", message=f"{room.name} is inactive."))

    base = select(TimetableSlot).where(
        TimetableSlot.version_id == v.id,
        TimetableSlot.weekday == body.weekday,
        TimetableSlot.period_id == body.period_id,
    )
    if exclude:
        base = base.where(TimetableSlot.id != exclude)
    busy = list((await db.execute(base)).scalars())
    described = {s.id: s for s in await slot_outs(db, busy)}
    for s in busy:
        d = described[s.id]
        when = f"{day}, {period.name}"
        if s.section_id == body.section_id:
            conflicts.append(
                SlotConflict(
                    kind="section",
                    message=f"{d.section_label} already has {d.subject_name} "
                    f"with {d.teacher_name} on {when}.",
                    slot_id=s.id,
                )
            )
        if s.teacher_membership_id == body.teacher_membership_id:
            conflicts.append(
                SlotConflict(
                    kind="teacher",
                    message=f"{d.teacher_name} is already teaching {d.section_label} "
                    f"({d.subject_name}) on {when}.",
                    slot_id=s.id,
                )
            )
        if body.room_id and s.room_id == body.room_id:
            conflicts.append(
                SlotConflict(
                    kind="room",
                    message=f"{d.room_name} is already used by {d.section_label} on {when}.",
                    slot_id=s.id,
                )
            )
    settings = await ops.get_settings_row(db, v.school_id)
    if body.weekday not in settings.working_days:
        warnings.append(
            SlotConflict(kind="inactive", message=f"{day} isn't a working day in school settings.")
        )
    assigned = (
        await db.execute(
            select(TeachingAssignment.id).where(
                TeachingAssignment.section_id == body.section_id,
                TeachingAssignment.subject_id == body.subject_id,
                TeachingAssignment.teacher_membership_id == body.teacher_membership_id,
                TeachingAssignment.status == "active",
            )
        )
    ).first()
    if not assigned:
        warnings.append(
            SlotConflict(
                kind="assignment",
                message="This teacher isn't assigned this subject for this section.",
            )
        )
    linked = (
        await db.execute(
            select(ClassSubject.id).where(
                ClassSubject.academic_year_id == v.academic_year_id,
                ClassSubject.class_id == section.class_id,
                ClassSubject.subject_id == body.subject_id,
                ClassSubject.status == "active",
            )
        )
    ).first()
    if not linked:
        warnings.append(
            SlotConflict(kind="assignment", message=f"{subject.name} isn't linked to this class.")
        )
    return ConflictCheck(ok=not conflicts, conflicts=conflicts, warnings=warnings)


SLOT_CONSTRAINTS = {
    "uq_timetable_slots_section_busy": (
        "section",
        "This section was just booked for that period by someone else.",
    ),
    "uq_timetable_slots_teacher_busy": (
        "teacher",
        "This teacher was just booked for that period by someone else.",
    ),
    "uq_timetable_slots_room_busy": (
        "room",
        "This room was just booked for that period by someone else.",
    ),
}


def _slot_error(exc: IntegrityError | DBAPIError) -> AppError:
    name = ops.constraint_name(exc)
    for key, (kind, message) in SLOT_CONSTRAINTS.items():
        if key in name:
            return AppError(
                "timetable_conflict",
                message,
                409,
                {
                    "conflicts": [{"kind": kind, "message": message, "slot_id": None}],
                    "warnings": [],
                },
            )
    if ops.sqlstate(exc) == "42501":
        return AppError("not_draft", "Only a draft timetable can be changed.", 409)
    return ops.conflict(exc, {})


def _raise_if_conflicts(check: ConflictCheck) -> None:
    if not check.ok:
        raise AppError(
            "timetable_conflict",
            check.conflicts[0].message,
            409,
            check.model_dump(mode="json"),
        )


@router.post("/versions/{version_id}/check", response_model=ConflictCheck)
async def check_slot(
    version_id: uuid.UUID, body: SlotCreate, principal: Principal = Depends(require(MANAGE))
) -> ConflictCheck:
    async with tenant(principal) as db:
        return await find_conflicts(db, await _version(db, version_id), body)


@router.get("/versions/{version_id}/slots", response_model=list[SlotOut])
async def list_slots(
    version_id: uuid.UUID,
    section_id: uuid.UUID | None = None,
    teacher_membership_id: uuid.UUID | None = None,
    room_id: uuid.UUID | None = None,
    principal: Principal = Depends(require(MANAGE)),
) -> list[SlotOut]:
    async with tenant(principal) as db:
        await _version(db, version_id)
        stmt = select(TimetableSlot).where(TimetableSlot.version_id == version_id)
        if section_id:
            stmt = stmt.where(TimetableSlot.section_id == section_id)
        if teacher_membership_id:
            stmt = stmt.where(TimetableSlot.teacher_membership_id == teacher_membership_id)
        if room_id:
            stmt = stmt.where(TimetableSlot.room_id == room_id)
        return await slot_outs(db, list((await db.execute(stmt)).scalars()))


@router.post("/versions/{version_id}/slots", response_model=SlotOut, status_code=201)
async def create_slot(
    version_id: uuid.UUID, body: SlotCreate, principal: Principal = Depends(require(MANAGE))
) -> SlotOut:
    try:
        async with tenant(principal) as db:
            v = await _version(db, version_id, lock=True)
            if v.status != "draft":
                raise AppError(
                    "not_draft", "Only a draft timetable can be changed. Copy it first.", 409
                )
            _raise_if_conflicts(await find_conflicts(db, v, body))
            s = TimetableSlot(
                school_id=principal.school_id,
                academic_year_id=v.academic_year_id,
                version_id=v.id,
                weekday=body.weekday,
                period_id=body.period_id,
                section_id=body.section_id,
                subject_id=body.subject_id,
                teacher_membership_id=body.teacher_membership_id,
                teacher_role="teacher",
                room_id=body.room_id,
                created_by=principal.user_id,
            )
            db.add(s)
            await db.flush()
            _audit(
                principal, db, "timetable.slot_created", "timetable_slot", s.id, version=str(v.id)
            )
            return (await slot_outs(db, [s]))[0]
    except (IntegrityError, DBAPIError) as exc:
        raise _slot_error(exc) from exc


@router.put("/slots/{slot_id}", response_model=SlotOut)
async def update_slot(
    slot_id: uuid.UUID, body: SlotCreate, principal: Principal = Depends(require(MANAGE))
) -> SlotOut:
    try:
        async with tenant(principal) as db:
            s = await db.get(TimetableSlot, slot_id, with_for_update=True)
            if s is None:
                raise NotFoundError("That lesson doesn't exist.")
            v = await _version(db, s.version_id, lock=True)
            if v.status != "draft":
                raise AppError(
                    "not_draft", "Only a draft timetable can be changed. Copy it first.", 409
                )
            _raise_if_conflicts(await find_conflicts(db, v, body, exclude=s.id))
            for k, val in body.model_dump().items():
                setattr(s, k, val)
            await db.flush()
            _audit(principal, db, "timetable.slot_updated", "timetable_slot", s.id)
            return (await slot_outs(db, [s]))[0]
    except (IntegrityError, DBAPIError) as exc:
        raise _slot_error(exc) from exc


@router.delete("/slots/{slot_id}", status_code=204)
async def delete_slot(
    slot_id: uuid.UUID, principal: Principal = Depends(require(MANAGE))
) -> Response:
    try:
        async with tenant(principal) as db:
            s = await db.get(TimetableSlot, slot_id)
            if s is None:
                raise NotFoundError("That lesson doesn't exist.")
            v = await _version(db, s.version_id, lock=True)  # waits for a running publish
            if v.status != "draft":
                raise AppError(
                    "not_draft", "Only a draft timetable can be changed. Copy it first.", 409
                )
            await db.delete(s)
            await db.flush()
            _audit(
                principal,
                db,
                "timetable.slot_deleted",
                "timetable_slot",
                slot_id,
                version=str(v.id),
            )
    except (IntegrityError, DBAPIError) as exc:
        raise _slot_error(exc) from exc
    return Response(status_code=204)


# ---- views ---------------------------------------------------------------------------------


async def published_version(db: AsyncSession, year_id: uuid.UUID | None) -> TimetableVersion | None:
    if year_id is None:
        return None
    return (
        await db.execute(
            select(TimetableVersion).where(
                TimetableVersion.academic_year_id == year_id, TimetableVersion.status == "published"
            )
        )
    ).scalar_one_or_none()


async def build_view(
    db: AsyncSession,
    school_id: uuid.UUID,
    version: TimetableVersion | None,
    year_id: uuid.UUID | None,
    *,
    section_id: uuid.UUID | None = None,
    teacher_membership_id: uuid.UUID | None = None,
    room_id: uuid.UUID | None = None,
) -> TimetableView:
    settings = await ops.get_settings_row(db, school_id)
    periods = (
        list(
            (
                await db.execute(
                    select(Period)
                    .where(Period.academic_year_id == year_id)
                    .order_by(Period.sequence)
                )
            ).scalars()
        )
        if year_id
        else []
    )
    slots: list[TimetableSlot] = []
    if version is not None:
        stmt = select(TimetableSlot).where(TimetableSlot.version_id == version.id)
        if section_id:
            stmt = stmt.where(TimetableSlot.section_id == section_id)
        if teacher_membership_id:
            stmt = stmt.where(TimetableSlot.teacher_membership_id == teacher_membership_id)
        if room_id:
            stmt = stmt.where(TimetableSlot.room_id == room_id)
        slots = list((await db.execute(stmt)).scalars())
    return TimetableView(
        version=await version_out(db, version) if version else None,
        periods=[period_out(p) for p in periods],
        working_days=list(settings.working_days),
        slots=await slot_outs(db, slots),
    )


@router.get("/view", response_model=TimetableView)
async def admin_view(
    version_id: uuid.UUID | None = None,
    section_id: uuid.UUID | None = None,
    teacher_membership_id: uuid.UUID | None = None,
    room_id: uuid.UUID | None = None,
    principal: Principal = Depends(require()),
) -> TimetableView:
    """Class, teacher or room view of a version (default: the published one)."""
    if not principal.permissions & {MANAGE, "school.reports.read"}:
        raise ForbiddenError
    async with tenant(principal) as db:
        if version_id:
            version: TimetableVersion | None = await _version(db, version_id)
            year_id = version.academic_year_id if version else None
        else:
            year_id = await ops.active_year_id(db)
            version = await published_version(db, year_id)
        return await build_view(
            db,
            principal.school_id,
            version,
            year_id,
            section_id=section_id,
            teacher_membership_id=teacher_membership_id,
            room_id=room_id,
        )


@me_router.get("/timetable", response_model=TimetableView)
async def my_timetable(
    student_id: uuid.UUID | None = None, principal: Principal = Depends(require())
) -> TimetableView:
    """Teacher: own lessons. Student: own section. Parent: a verified child's section.
    Always the published version of the active academic year."""
    perms = principal.permissions
    async with tenant(principal) as db:
        year_id = await ops.active_year_id(db)
        version = await published_version(db, year_id)
        if "timetable.read.linked_children" in perms:
            if student_id is None:
                raise AppError("student_required", "Choose a child.", 422)
            await ops.require_linked_student(db, principal, student_id)
            e = await ops.active_enrollment(db, student_id, year_id)
            if e is None:
                return await build_view(db, principal.school_id, None, year_id)
            return await build_view(
                db, principal.school_id, version, year_id, section_id=e.section_id
            )
        if "timetable.read.own" not in perms or principal.membership is None:
            raise ForbiddenError
        if principal.membership.role == "student":
            s = await ops.own_student(db, principal)
            e = await ops.active_enrollment(db, s.id, year_id)
            if e is None:
                return await build_view(db, principal.school_id, None, year_id)
            return await build_view(
                db, principal.school_id, version, year_id, section_id=e.section_id
            )
        return await build_view(
            db, principal.school_id, version, year_id, teacher_membership_id=principal.membership.id
        )
