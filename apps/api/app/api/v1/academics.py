"""B. Academic structure: classes (grade levels), sections per academic year, subjects,
rooms, class↔subject links and teacher↔section↔subject assignments (with history).

Records are deactivated, never deleted. Teachers are P1 memberships with role 'teacher'
(the composite FK to memberships(school_id, id, role) makes any other role impossible)."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.config import year_out
from app.api.v1.school import tenant
from app.auth.principal import Principal, require
from app.core.errors import AppError, NotFoundError
from app.models import (
    AcademicYear,
    ClassSubject,
    Enrollment,
    Membership,
    Room,
    SchoolClass,
    Section,
    Subject,
    TeachingAssignment,
    Term,
    User,
)
from app.schemas.ops import (
    AssignmentCreate,
    AssignmentOut,
    ClassCreate,
    ClassOut,
    ClassSubjectOut,
    ClassSubjectSet,
    ClassUpdate,
    MyTeaching,
    PersonRef,
    RoomCreate,
    RoomOut,
    RoomUpdate,
    SectionCreate,
    SectionOut,
    SectionUpdate,
    StructureOut,
    SubjectCreate,
    SubjectOut,
    SubjectUpdate,
    TeachingSection,
)
from app.services import ops
from app.services.audit import record_tenant

router = APIRouter(prefix="/school", tags=["school-academics"])
me_router = APIRouter(prefix="/me", tags=["me"])

MANAGE = "school.academic_structure.manage"

CONFLICTS = {
    "uq_classes_school_id_name": ("class_name_taken", "A class with this name already exists."),
    "uq_subjects_school_id_code": (
        "subject_code_taken",
        "A subject with this code already exists.",
    ),
    "uq_rooms_school_id_name": ("room_name_taken", "A room with this name already exists."),
    "uq_sections_year_class_name": (
        "section_name_taken",
        "This class already has a section with that name this year.",
    ),
    "uq_class_subjects_link": ("already_linked", "This subject is already linked to the class."),
    "uq_teaching_assignments_active": (
        "subject_already_assigned",
        "Another teacher already teaches this subject to this section. End that assignment first.",
    ),
    "fk_sections_class_teacher": (
        "not_a_teacher",
        "The class teacher must be a teacher of this school.",
    ),
    "fk_teaching_assignments_teacher": (
        "not_a_teacher",
        "Only teachers of this school can be assigned to teach.",
    ),
}


def _err(exc: IntegrityError | DBAPIError) -> AppError:
    return ops.conflict(exc, CONFLICTS)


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


async def teacher_names(db: AsyncSession, ids: set[uuid.UUID]) -> dict[uuid.UUID, str]:
    if not ids:
        return {}
    rows = (
        await db.execute(
            select(Membership.id, User.full_name)
            .join(User, User.id == Membership.user_id)
            .where(Membership.id.in_(ids))
        )
    ).all()
    return {mid: name for mid, name in rows}


async def require_teacher(db: AsyncSession, membership_id: uuid.UUID) -> Membership:
    m = await db.get(Membership, membership_id)
    if m is None or m.role != "teacher":
        raise AppError("not_a_teacher", "Choose a teacher of this school.", 422)
    if m.status != "active":
        raise AppError("teacher_inactive", "This teacher's access is not active.", 409)
    return m


# ---- classes ---------------------------------------------------------------------------------


async def _class_outs(db: AsyncSession, classes: list[SchoolClass]) -> list[ClassOut]:
    counts: dict[uuid.UUID, int] = dict(
        (
            await db.execute(
                select(Section.class_id, func.count())
                .where(Section.academic_year_id == await ops.active_year_id(db))
                .group_by(Section.class_id)
            )
        ).all()
    )
    return [
        ClassOut(
            id=c.id,
            name=c.name,
            sort_order=c.sort_order,
            status=c.status,
            section_count=counts.get(c.id, 0),
        )
        for c in classes
    ]


async def _class_out(db: AsyncSession, c: SchoolClass) -> ClassOut:
    return (await _class_outs(db, [c]))[0]


@router.get("/classes", response_model=list[ClassOut])
async def list_classes(principal: Principal = Depends(require(MANAGE))) -> list[ClassOut]:
    async with tenant(principal) as db:
        rows = (
            await db.execute(select(SchoolClass).order_by(SchoolClass.sort_order, SchoolClass.name))
        ).scalars()
        return await _class_outs(db, list(rows))


@router.post("/classes", response_model=ClassOut, status_code=201)
async def create_class(
    body: ClassCreate, principal: Principal = Depends(require(MANAGE))
) -> ClassOut:
    try:
        async with tenant(principal) as db:
            c = SchoolClass(
                school_id=principal.school_id, name=body.name, sort_order=body.sort_order
            )
            db.add(c)
            await db.flush()
            _audit(principal, db, "class.created", "class", c.id, name=c.name)
            return await _class_out(db, c)
    except (IntegrityError, DBAPIError) as exc:
        raise _err(exc) from exc


@router.patch("/classes/{class_id}", response_model=ClassOut)
async def update_class(
    class_id: uuid.UUID, body: ClassUpdate, principal: Principal = Depends(require(MANAGE))
) -> ClassOut:
    try:
        async with tenant(principal) as db:
            c = await db.get(SchoolClass, class_id)
            if c is None:
                raise NotFoundError("That class doesn't exist.")
            changes = body.model_dump(exclude_unset=True, exclude_none=True)
            for k, v in changes.items():
                setattr(c, k, v)
            await db.flush()
            _audit(principal, db, "class.updated", "class", c.id, fields=sorted(changes))
            return await _class_out(db, c)
    except (IntegrityError, DBAPIError) as exc:
        raise _err(exc) from exc


# ---- subjects / rooms --------------------------------------------------------------------------


def _subject(s: Subject) -> SubjectOut:
    return SubjectOut(id=s.id, code=s.code, name=s.name, status=s.status)


def _room(r: Room) -> RoomOut:
    return RoomOut(id=r.id, name=r.name, capacity=r.capacity, status=r.status)


@router.get("/subjects", response_model=list[SubjectOut])
async def list_subjects(principal: Principal = Depends(require(MANAGE))) -> list[SubjectOut]:
    async with tenant(principal) as db:
        return [
            _subject(s)
            for s in (await db.execute(select(Subject).order_by(Subject.name))).scalars()
        ]


@router.post("/subjects", response_model=SubjectOut, status_code=201)
async def create_subject(
    body: SubjectCreate, principal: Principal = Depends(require(MANAGE))
) -> SubjectOut:
    try:
        async with tenant(principal) as db:
            s = Subject(school_id=principal.school_id, code=body.code.upper(), name=body.name)
            db.add(s)
            await db.flush()
            _audit(principal, db, "subject.created", "subject", s.id, code=s.code)
            return _subject(s)
    except (IntegrityError, DBAPIError) as exc:
        raise _err(exc) from exc


@router.patch("/subjects/{subject_id}", response_model=SubjectOut)
async def update_subject(
    subject_id: uuid.UUID, body: SubjectUpdate, principal: Principal = Depends(require(MANAGE))
) -> SubjectOut:
    try:
        async with tenant(principal) as db:
            s = await db.get(Subject, subject_id)
            if s is None:
                raise NotFoundError("That subject doesn't exist.")
            changes = body.model_dump(exclude_unset=True, exclude_none=True)
            if "code" in changes:
                changes["code"] = changes["code"].upper()
            for k, v in changes.items():
                setattr(s, k, v)
            await db.flush()
            _audit(principal, db, "subject.updated", "subject", s.id, fields=sorted(changes))
            return _subject(s)
    except (IntegrityError, DBAPIError) as exc:
        raise _err(exc) from exc


@router.get("/rooms", response_model=list[RoomOut])
async def list_rooms(principal: Principal = Depends(require(MANAGE))) -> list[RoomOut]:
    async with tenant(principal) as db:
        return [_room(r) for r in (await db.execute(select(Room).order_by(Room.name))).scalars()]


@router.post("/rooms", response_model=RoomOut, status_code=201)
async def create_room(body: RoomCreate, principal: Principal = Depends(require(MANAGE))) -> RoomOut:
    try:
        async with tenant(principal) as db:
            r = Room(school_id=principal.school_id, name=body.name, capacity=body.capacity)
            db.add(r)
            await db.flush()
            _audit(principal, db, "room.created", "room", r.id, name=r.name)
            return _room(r)
    except (IntegrityError, DBAPIError) as exc:
        raise _err(exc) from exc


@router.patch("/rooms/{room_id}", response_model=RoomOut)
async def update_room(
    room_id: uuid.UUID, body: RoomUpdate, principal: Principal = Depends(require(MANAGE))
) -> RoomOut:
    try:
        async with tenant(principal) as db:
            r = await db.get(Room, room_id)
            if r is None:
                raise NotFoundError("That room doesn't exist.")
            changes = body.model_dump(exclude_unset=True, exclude_none=True)
            for k, v in changes.items():
                setattr(r, k, v)
            await db.flush()
            _audit(principal, db, "room.updated", "room", r.id, fields=sorted(changes))
            return _room(r)
    except (IntegrityError, DBAPIError) as exc:
        raise _err(exc) from exc


# ---- sections --------------------------------------------------------------------------------


async def section_outs(db: AsyncSession, sections: list[Section]) -> list[SectionOut]:
    if not sections:
        return []
    ids = {s.id for s in sections}
    classes = {
        c.id: c
        for c in (
            await db.execute(
                select(SchoolClass).where(SchoolClass.id.in_({s.class_id for s in sections}))
            )
        ).scalars()
    }
    room_ids = {s.room_id for s in sections if s.room_id}
    rooms = (
        {
            r.id: r.name
            for r in (await db.execute(select(Room).where(Room.id.in_(room_ids)))).scalars()
        }
        if room_ids
        else {}
    )
    names = await teacher_names(
        db, {s.class_teacher_membership_id for s in sections if s.class_teacher_membership_id}
    )
    counts = dict(
        (
            await db.execute(
                select(Enrollment.section_id, func.count())
                .where(Enrollment.section_id.in_(ids), Enrollment.status == "active")
                .group_by(Enrollment.section_id)
            )
        ).all()
    )
    out = []
    for s in sections:
        c = classes[s.class_id]
        out.append(
            SectionOut(
                id=s.id,
                academic_year_id=s.academic_year_id,
                class_id=s.class_id,
                class_name=c.name,
                name=s.name,
                label=f"{c.name} · {s.name}",
                room_id=s.room_id,
                room_name=rooms.get(s.room_id) if s.room_id else None,
                capacity=s.capacity,
                class_teacher_membership_id=s.class_teacher_membership_id,
                class_teacher_name=names.get(s.class_teacher_membership_id)
                if s.class_teacher_membership_id
                else None,
                status=s.status,
                student_count=int(counts.get(s.id, 0)),
            )
        )
    order = {c.id: (c.sort_order, c.name) for c in classes.values()}
    return sorted(out, key=lambda o: (order[o.class_id], o.name))


@router.get("/sections", response_model=list[SectionOut])
async def list_sections(
    academic_year_id: uuid.UUID | None = None,
    principal: Principal = Depends(require(MANAGE)),
) -> list[SectionOut]:
    async with tenant(principal) as db:
        y = await ops.resolve_year(db, academic_year_id, required=False)
        if y is None:
            return []
        rows = list(
            (await db.execute(select(Section).where(Section.academic_year_id == y.id))).scalars()
        )
        return await section_outs(db, rows)


@router.post("/sections", response_model=SectionOut, status_code=201)
async def create_section(
    body: SectionCreate, principal: Principal = Depends(require(MANAGE))
) -> SectionOut:
    try:
        async with tenant(principal) as db:
            y = await ops.resolve_year(db, body.academic_year_id)
            assert y is not None
            if y.status == "closed":
                raise AppError("year_closed", "Sections can't be added to a closed year.", 409)
            c = await db.get(SchoolClass, body.class_id)
            if c is None:
                raise NotFoundError("That class doesn't exist.")
            if c.status != "active":
                raise AppError("class_inactive", "This class is inactive.", 409)
            if body.class_teacher_membership_id:
                await require_teacher(db, body.class_teacher_membership_id)
            s = Section(
                school_id=principal.school_id,
                academic_year_id=y.id,
                class_id=c.id,
                name=body.name,
                room_id=body.room_id,
                capacity=body.capacity,
                class_teacher_membership_id=body.class_teacher_membership_id,
                class_teacher_role="teacher",
            )
            db.add(s)
            await db.flush()
            _audit(principal, db, "section.created", "section", s.id, label=f"{c.name} · {s.name}")
            return (await section_outs(db, [s]))[0]
    except (IntegrityError, DBAPIError) as exc:
        raise _err(exc) from exc


@router.patch("/sections/{section_id}", response_model=SectionOut)
async def update_section(
    section_id: uuid.UUID, body: SectionUpdate, principal: Principal = Depends(require(MANAGE))
) -> SectionOut:
    try:
        async with tenant(principal) as db:
            s = await db.get(Section, section_id, with_for_update=True)
            if s is None:
                raise NotFoundError("That section doesn't exist.")
            changes = body.model_dump(exclude_unset=True)
            for nullable in ("name", "capacity", "status"):
                if nullable in changes and changes[nullable] is None and nullable != "capacity":
                    changes.pop(nullable)
            if changes.get("class_teacher_membership_id"):
                await require_teacher(db, changes["class_teacher_membership_id"])
            before = s.class_teacher_membership_id
            for k, v in changes.items():
                setattr(s, k, v)
            await db.flush()
            meta: dict[str, Any] = {"fields": sorted(changes)}
            if "class_teacher_membership_id" in changes and before != s.class_teacher_membership_id:
                meta["class_teacher"] = {
                    "from": str(before) if before else None,
                    "to": str(s.class_teacher_membership_id)
                    if s.class_teacher_membership_id
                    else None,
                }
            _audit(principal, db, "section.updated", "section", s.id, **meta)
            return (await section_outs(db, [s]))[0]
    except (IntegrityError, DBAPIError) as exc:
        raise _err(exc) from exc


# ---- class subjects -----------------------------------------------------------------------------


async def _class_subject_outs(db: AsyncSession, rows: list[ClassSubject]) -> list[ClassSubjectOut]:
    subjects = (
        {
            s.id: s
            for s in (
                await db.execute(
                    select(Subject).where(Subject.id.in_({r.subject_id for r in rows}))
                )
            ).scalars()
        }
        if rows
        else {}
    )
    return [
        ClassSubjectOut(
            id=r.id,
            academic_year_id=r.academic_year_id,
            class_id=r.class_id,
            subject_id=r.subject_id,
            subject_code=subjects[r.subject_id].code,
            subject_name=subjects[r.subject_id].name,
            periods_per_week=r.periods_per_week,
            status=r.status,
        )
        for r in sorted(rows, key=lambda r: subjects[r.subject_id].name)
    ]


@router.get("/class-subjects", response_model=list[ClassSubjectOut])
async def list_class_subjects(
    academic_year_id: uuid.UUID | None = None,
    class_id: uuid.UUID | None = None,
    principal: Principal = Depends(require(MANAGE)),
) -> list[ClassSubjectOut]:
    async with tenant(principal) as db:
        y = await ops.resolve_year(db, academic_year_id, required=False)
        if y is None:
            return []
        stmt = select(ClassSubject).where(ClassSubject.academic_year_id == y.id)
        if class_id:
            stmt = stmt.where(ClassSubject.class_id == class_id)
        return await _class_subject_outs(db, list((await db.execute(stmt)).scalars()))


@router.put("/class-subjects", response_model=ClassSubjectOut)
async def set_class_subject(
    body: ClassSubjectSet, principal: Principal = Depends(require(MANAGE))
) -> ClassSubjectOut:
    """Create or update the link (idempotent); status 'inactive' removes it from use."""
    try:
        async with tenant(principal) as db:
            y = await ops.resolve_year(db, body.academic_year_id)
            assert y is not None
            if y.status == "closed":
                raise AppError("year_closed", "A closed academic year can't be changed.", 409)
            row = (
                await db.execute(
                    select(ClassSubject).where(
                        ClassSubject.academic_year_id == y.id,
                        ClassSubject.class_id == body.class_id,
                        ClassSubject.subject_id == body.subject_id,
                    )
                )
            ).scalar_one_or_none()
            if row is None:
                row = ClassSubject(
                    school_id=principal.school_id,
                    academic_year_id=y.id,
                    class_id=body.class_id,
                    subject_id=body.subject_id,
                )
                db.add(row)
            row.periods_per_week, row.status = body.periods_per_week, body.status
            await db.flush()
            _audit(principal, db, "class_subject.set", "class_subject", row.id, status=row.status)
            return (await _class_subject_outs(db, [row]))[0]
    except (IntegrityError, DBAPIError) as exc:
        raise _err(exc) from exc


# ---- teaching assignments ------------------------------------------------------------------------


async def assignment_outs(db: AsyncSession, rows: list[TeachingAssignment]) -> list[AssignmentOut]:
    if not rows:
        return []
    infos = await ops.section_infos(db, {r.section_id for r in rows})
    subjects = {
        s.id: s.name
        for s in (
            await db.execute(select(Subject).where(Subject.id.in_({r.subject_id for r in rows})))
        ).scalars()
    }
    names = await teacher_names(db, {r.teacher_membership_id for r in rows})
    return [
        AssignmentOut(
            id=r.id,
            academic_year_id=r.academic_year_id,
            section_id=r.section_id,
            section_label=infos[r.section_id].label,
            subject_id=r.subject_id,
            subject_name=subjects[r.subject_id],
            teacher_membership_id=r.teacher_membership_id,
            teacher_name=names.get(r.teacher_membership_id, "—"),
            status=r.status,
            starts_on=r.starts_on,
            ended_on=r.ended_on,
        )
        for r in rows
    ]


@router.get("/teaching-assignments", response_model=list[AssignmentOut])
async def list_assignments(
    academic_year_id: uuid.UUID | None = None,
    section_id: uuid.UUID | None = None,
    teacher_membership_id: uuid.UUID | None = None,
    include_ended: bool = False,
    principal: Principal = Depends(require(MANAGE)),
) -> list[AssignmentOut]:
    async with tenant(principal) as db:
        y = await ops.resolve_year(db, academic_year_id, required=False)
        if y is None:
            return []
        stmt = select(TeachingAssignment).where(TeachingAssignment.academic_year_id == y.id)
        if section_id:
            stmt = stmt.where(TeachingAssignment.section_id == section_id)
        if teacher_membership_id:
            stmt = stmt.where(TeachingAssignment.teacher_membership_id == teacher_membership_id)
        if not include_ended:
            stmt = stmt.where(TeachingAssignment.status == "active")
        rows = list((await db.execute(stmt.order_by(TeachingAssignment.created_at))).scalars())
        out = await assignment_outs(db, rows)
        return sorted(out, key=lambda a: (a.section_label, a.subject_name, a.status))


@router.post("/teaching-assignments", response_model=AssignmentOut, status_code=201)
async def create_assignment(
    body: AssignmentCreate, principal: Principal = Depends(require(MANAGE))
) -> AssignmentOut:
    try:
        async with tenant(principal) as db:
            section = await db.get(Section, body.section_id)
            if section is None:
                raise NotFoundError("That section doesn't exist.")
            year = await db.get(AcademicYear, section.academic_year_id)
            assert year is not None
            if year.status == "closed":
                raise AppError("year_closed", "A closed academic year can't be changed.", 409)
            subject = await db.get(Subject, body.subject_id)
            if subject is None or subject.status != "active":
                raise AppError("subject_inactive", "Choose an active subject.", 422)
            await require_teacher(db, body.teacher_membership_id)
            a = TeachingAssignment(
                school_id=principal.school_id,
                academic_year_id=section.academic_year_id,
                section_id=section.id,
                subject_id=subject.id,
                teacher_membership_id=body.teacher_membership_id,
                teacher_role="teacher",
                starts_on=await ops.school_today(db, principal.school_id),
                created_by=principal.user_id,
            )
            db.add(a)
            await db.flush()
            _audit(
                principal,
                db,
                "teaching_assignment.created",
                "teaching_assignment",
                a.id,
                teacher=str(a.teacher_membership_id),
                section=str(a.section_id),
                subject=str(a.subject_id),
            )
            return (await assignment_outs(db, [a]))[0]
    except (IntegrityError, DBAPIError) as exc:
        raise _err(exc) from exc


@router.post("/teaching-assignments/{assignment_id}/end", response_model=AssignmentOut)
async def end_assignment(
    assignment_id: uuid.UUID, principal: Principal = Depends(require(MANAGE))
) -> AssignmentOut:
    async with tenant(principal) as db:
        a = await db.get(TeachingAssignment, assignment_id, with_for_update=True)
        if a is None:
            raise NotFoundError("That assignment doesn't exist.")
        if a.status == "active":
            today = await ops.school_today(db, principal.school_id)
            a.status, a.ended_on = "ended", max(a.starts_on, today)
            a.ended_by = principal.user_id
            _audit(principal, db, "teaching_assignment.ended", "teaching_assignment", a.id)
        await db.flush()
        return (await assignment_outs(db, [a]))[0]


# ---- structure summary & my teaching ------------------------------------------------------------


@router.get("/structure", response_model=StructureOut)
async def structure(
    academic_year_id: uuid.UUID | None = None,
    principal: Principal = Depends(require()),
) -> StructureOut:
    """Picker data for admin forms (structure, timetable, students, reports)."""
    allowed = {MANAGE, "school.timetable.manage", "school.students.manage", "school.reports.read"}
    if not principal.permissions & allowed:
        from app.core.errors import ForbiddenError

        raise ForbiddenError
    async with tenant(principal) as db:
        y = await ops.resolve_year(db, academic_year_id, required=False)
        years = list(
            (
                await db.execute(select(AcademicYear).order_by(AcademicYear.starts_on.desc()))
            ).scalars()
        )
        terms = list((await db.execute(select(Term))).scalars())
        classes = list(
            (
                await db.execute(
                    select(SchoolClass).order_by(SchoolClass.sort_order, SchoolClass.name)
                )
            ).scalars()
        )
        sections = (
            list(
                (
                    await db.execute(select(Section).where(Section.academic_year_id == y.id))
                ).scalars()
            )
            if y
            else []
        )
        teachers = (
            await db.execute(
                select(Membership.id, User.full_name, Membership.status)
                .join(User, User.id == Membership.user_id)
                .where(Membership.role == "teacher", Membership.status.in_(("active", "invited")))
                .order_by(User.full_name)
            )
        ).all()
        class_subjects = (
            list(
                (
                    await db.execute(
                        select(ClassSubject).where(ClassSubject.academic_year_id == y.id)
                    )
                ).scalars()
            )
            if y
            else []
        )
        section_counts: dict[uuid.UUID, int] = {}
        for s in sections:
            section_counts[s.class_id] = section_counts.get(s.class_id, 0) + 1
        return StructureOut(
            year=year_out(y, [t for t in terms if t.academic_year_id == y.id]) if y else None,
            years=[year_out(x, [t for t in terms if t.academic_year_id == x.id]) for x in years],
            classes=[
                ClassOut(
                    id=c.id,
                    name=c.name,
                    sort_order=c.sort_order,
                    status=c.status,
                    section_count=section_counts.get(c.id, 0),
                )
                for c in classes
            ],
            sections=await section_outs(db, sections),
            subjects=[
                _subject(s)
                for s in (await db.execute(select(Subject).order_by(Subject.name))).scalars()
            ],
            rooms=[
                _room(r) for r in (await db.execute(select(Room).order_by(Room.name))).scalars()
            ],
            teachers=[PersonRef(membership_id=i, full_name=n, status=st) for i, n, st in teachers],
            class_subjects=await _class_subject_outs(db, class_subjects),
        )


@me_router.get("/teaching", response_model=MyTeaching)
async def my_teaching(
    principal: Principal = Depends(require("attendance.read.assigned_classes")),
) -> MyTeaching:
    """The sections a teacher works with this year, with their subjects."""
    assert principal.membership is not None
    async with tenant(principal) as db:
        y = await ops.resolve_year(db, None, required=False)
        if y is None:
            return MyTeaching(year=None, sections=[])
        ids = await ops.teacher_section_ids(db, principal.membership.id, y.id)
        infos = await ops.section_infos(db, ids)
        assignments = list(
            (
                await db.execute(
                    select(TeachingAssignment, Subject)
                    .join(Subject, Subject.id == TeachingAssignment.subject_id)
                    .where(
                        TeachingAssignment.teacher_membership_id == principal.membership.id,
                        TeachingAssignment.status == "active",
                        TeachingAssignment.academic_year_id == y.id,
                    )
                )
            ).all()
        )
        counts = (
            dict(
                (
                    await db.execute(
                        select(Enrollment.section_id, func.count())
                        .where(Enrollment.section_id.in_(ids), Enrollment.status == "active")
                        .group_by(Enrollment.section_id)
                    )
                ).all()
            )
            if ids
            else {}
        )
        out = []
        for info in ops.sorted_sections(infos):
            out.append(
                TeachingSection(
                    section_id=info.id,
                    label=info.label,
                    is_class_teacher=info.class_teacher_membership_id == principal.membership.id,
                    subjects=[_subject(s) for a, s in assignments if a.section_id == info.id],
                    student_count=int(counts.get(info.id, 0)),
                )
            )
        return MyTeaching(year=year_out(y), sections=out)
