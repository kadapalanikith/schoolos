"""Examinations: types, exams, papers and the timetable (generated or edited by hand).

Clashes are refused twice: here, with a message naming the two papers, and by exclusion
constraints in the database, which also hold when two admins save at the same moment. After a
timetable is published every change needs a reason and is kept in exam_schedule_changes.
Students, guardians and teachers only ever see published timetables.
"""

import uuid
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import UTC, date, datetime, time, timedelta
from itertools import pairwise
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import delete, func, or_, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.config import closure_days
from app.api.v1.school import tenant
from app.auth.principal import Principal, require
from app.core.errors import AppError, NotFoundError
from app.models import (
    AcademicYear,
    ClassSubject,
    Enrollment,
    Exam,
    ExamMark,
    ExamPaper,
    ExamScheduleChange,
    ExamSitting,
    ExamType,
    Membership,
    ResultPublication,
    Room,
    SchoolClass,
    Section,
    Subject,
    TeachingAssignment,
    Term,
)
from app.schemas.academics import (
    ExamCreate,
    ExamDetail,
    ExamOut,
    ExamSlot,
    ExamTypeInput,
    ExamTypeOut,
    ExamTypeUpdate,
    ExamUpdate,
    PaperOut,
    PapersAdd,
    PaperUpdate,
    ReasonInput,
    ScheduleChangeOut,
    ScheduleGenerate,
    ScheduleUpdate,
    SittingOut,
)
from app.services import academics, notices, ops
from app.services.audit import record_tenant

router = APIRouter(tags=["examinations"])
MANAGE = "exams.manage"

CLASHES = {
    "ex_exam_sittings_section": ("section_clash", "A class would have two papers at once."),
    "ex_exam_sittings_room": ("room_clash", "A room would be used for two papers at once."),
    "ex_exam_sittings_invigilator": (
        "invigilator_clash",
        "A teacher would have to supervise two papers at once.",
    ),
    "uq_exam_papers_subject": ("paper_exists", "That subject is already part of this exam."),
    "uq_exams_year_name": ("name_taken", "An exam with this name already exists this year."),
    "uq_exam_types_name": ("name_taken", "That exam type already exists."),
    "fk_exam_papers_class_subject": ("not_studied", "This class doesn't study that subject."),
}


def audit(p: Principal, db: AsyncSession, action: str, eid: Any, **meta: Any) -> None:
    record_tenant(
        db,
        school_id=p.school_id,
        actor=p.actor(),
        action=action,
        entity_type="exam",
        entity_id=eid,
        metadata=meta,
    )


# ---- exam types --------------------------------------------------------------------------------


def type_out(t: ExamType) -> ExamTypeOut:
    return ExamTypeOut.model_validate({k: getattr(t, k) for k in ExamTypeOut.model_fields})


@router.get("/exam-types", response_model=list[ExamTypeOut])
async def list_types(principal: Principal = Depends(require(MANAGE))) -> list[ExamTypeOut]:
    async with tenant(principal) as db:
        rows = await db.execute(select(ExamType).order_by(ExamType.sort_order, ExamType.name))
        return [type_out(t) for t in rows.scalars()]


@router.post("/exam-types", response_model=ExamTypeOut, status_code=201)
async def create_type(
    body: ExamTypeInput, principal: Principal = Depends(require(MANAGE))
) -> ExamTypeOut:
    try:
        async with tenant(principal) as db:
            t = ExamType(school_id=principal.school_id, **body.model_dump())
            db.add(t)
            await db.flush()
            audit(principal, db, "exam_type.created", t.id, name=t.name)
            return type_out(t)
    except IntegrityError as exc:
        raise ops.conflict(exc, CLASHES) from exc


@router.patch("/exam-types/{type_id}", response_model=ExamTypeOut)
async def update_type(
    type_id: uuid.UUID, body: ExamTypeUpdate, principal: Principal = Depends(require(MANAGE))
) -> ExamTypeOut:
    try:
        async with tenant(principal) as db:
            t = await db.get(ExamType, type_id, with_for_update=True)
            if t is None:
                raise NotFoundError("That exam type doesn't exist.")
            changes = body.model_dump(exclude_unset=True)
            for k, v in changes.items():
                if v is not None or k == "description":
                    setattr(t, k, v)
            await db.flush()
            audit(principal, db, "exam_type.updated", t.id, fields=sorted(changes))
            return type_out(t)
    except IntegrityError as exc:
        raise ops.conflict(exc, CLASHES) from exc


# ---- reading -----------------------------------------------------------------------------------


async def exam_outs(db: AsyncSession, exams: list[Exam]) -> list[ExamOut]:
    if not exams:
        return []
    ids = [e.id for e in exams]
    types = {
        i: n
        for i, n in (
            await db.execute(
                select(ExamType.id, ExamType.name).where(
                    ExamType.id.in_({e.exam_type_id for e in exams})
                )
            )
        ).all()
    }
    terms = {
        i: n
        for i, n in (
            await db.execute(
                select(Term.id, Term.name).where(
                    Term.id.in_({e.term_id for e in exams if e.term_id})
                )
            )
        ).all()
    }
    papers: Counter[uuid.UUID] = Counter(
        {
            i: n
            for i, n in (
                await db.execute(
                    select(ExamPaper.exam_id, func.count())
                    .where(ExamPaper.exam_id.in_(ids))
                    .group_by(ExamPaper.exam_id)
                )
            ).all()
        }
    )
    progress: dict[uuid.UUID, dict[str, int]] = defaultdict(dict)
    for i, status, n in (
        await db.execute(
            select(ExamSitting.exam_id, ExamSitting.marks_status, func.count())
            .where(ExamSitting.exam_id.in_(ids), ExamSitting.status == "active")
            .group_by(ExamSitting.exam_id, ExamSitting.marks_status)
        )
    ).all():
        progress[i][status] = n
    published: Counter[uuid.UUID] = Counter(
        {
            i: n
            for i, n in (
                await db.execute(
                    select(ResultPublication.exam_id, func.count())
                    .where(
                        ResultPublication.exam_id.in_(ids),
                        ResultPublication.superseded_at.is_(None),
                    )
                    .group_by(ResultPublication.exam_id)
                )
            ).all()
        }
    )
    return [
        ExamOut(
            id=e.id,
            academic_year_id=e.academic_year_id,
            term_id=e.term_id,
            term_name=terms.get(e.term_id) if e.term_id else None,
            exam_type_id=e.exam_type_id,
            exam_type_name=types[e.exam_type_id],
            name=e.name,
            starts_on=e.starts_on,
            ends_on=e.ends_on,
            instructions=e.instructions,
            status=e.status,
            schedule_version=e.schedule_version,
            published_at=e.published_at,
            cancelled_reason=e.cancelled_reason,
            papers=papers[e.id],
            sittings=sum(progress[e.id].values()),
            marks_progress=progress[e.id],
            published_sections=published[e.id],
        )
        for e in exams
    ]


async def _exam(db: AsyncSession, exam_id: uuid.UUID, *, lock: bool = False) -> Exam:
    e = await db.get(Exam, exam_id, with_for_update=lock)
    if e is None:
        raise NotFoundError("That exam doesn't exist.")
    return e


async def _editable(db: AsyncSession, exam_id: uuid.UUID) -> Exam:
    """Locked, so that changes to one exam's timetable happen one after another."""
    e = await _exam(db, exam_id, lock=True)
    if e.status == "cancelled":
        raise AppError("exam_cancelled", "This exam has been cancelled.", 409)
    await academics.open_year(db, e.academic_year_id)
    return e


def _slot_text(v: dict[str, Any] | None) -> str:
    if v is None:
        return "added"
    if v.get("status") == "cancelled":
        return "cancelled"
    if not v.get("held_on"):
        return "no date"
    where = f", {v['room']}" if v.get("room") else ""
    who = f", {v['invigilator']}" if v.get("invigilator") else ""
    return f"{v['held_on']} {v['starts_at'][:5]} to {v['ends_at'][:5]}{where}{who}"


async def exam_detail(db: AsyncSession, e: Exam) -> ExamDetail:
    papers = list((await db.execute(select(ExamPaper).where(ExamPaper.exam_id == e.id))).scalars())
    sittings = list(
        (await db.execute(select(ExamSitting).where(ExamSitting.exam_id == e.id))).scalars()
    )
    infos = await ops.section_infos(db, {s.section_id for s in sittings})
    classes = {
        c.id: c
        for c in (
            await db.execute(
                select(SchoolClass).where(SchoolClass.id.in_({p.class_id for p in papers}))
            )
        ).scalars()
    }
    subjects = await academics.subject_names(db, (p.subject_id for p in papers))
    teachers = await academics.subject_teachers(db, infos)
    rooms = await _rooms(db, (s.room_id for s in sittings))
    people = await academics.member_names(db, (s.invigilator_membership_id for s in sittings))
    by_paper: dict[uuid.UUID, list[SittingOut]] = defaultdict(list)
    subject_of = {p.id: p.subject_id for p in papers}
    for s in sorted(sittings, key=lambda s: infos[s.section_id].name):
        teacher = teachers.get((s.section_id, subject_of[s.paper_id]))
        by_paper[s.paper_id].append(
            SittingOut(
                id=s.id,
                paper_id=s.paper_id,
                section_id=s.section_id,
                section_label=infos[s.section_id].label,
                held_on=s.held_on,
                starts_at=s.starts_at,
                ends_at=s.ends_at,
                room_id=s.room_id,
                room_name=rooms.get(s.room_id) if s.room_id else None,
                invigilator_membership_id=s.invigilator_membership_id,
                invigilator_name=(
                    people.get(s.invigilator_membership_id) if s.invigilator_membership_id else None
                ),
                status=s.status,
                marks_status=s.marks_status,
                teacher_name=teacher[1] if teacher else None,
            )
        )
    changes = list(
        (
            await db.execute(
                select(ExamScheduleChange)
                .where(ExamScheduleChange.exam_id == e.id)
                .order_by(ExamScheduleChange.created_at.desc())
                .limit(200)
            )
        ).scalars()
    )
    actors = await academics.user_names(db, (c.actor_user_id for c in changes))
    return ExamDetail(
        exam=(await exam_outs(db, [e]))[0],
        papers=[
            PaperOut(
                id=p.id,
                class_id=p.class_id,
                class_name=classes[p.class_id].name,
                subject_id=p.subject_id,
                subject_name=subjects[p.subject_id],
                max_marks=p.max_marks,
                pass_marks=p.pass_marks,
                syllabus=p.syllabus,
                sittings=by_paper[p.id],
            )
            for p in sorted(
                papers,
                key=lambda p: (
                    classes[p.class_id].sort_order,
                    classes[p.class_id].name,
                    subjects[p.subject_id],
                ),
            )
        ],
        changes=[
            ScheduleChangeOut(
                id=c.id,
                schedule_version=c.schedule_version,
                summary=(
                    f"{(c.after or c.before or {}).get('paper', 'Exam')}: "
                    f"{_slot_text(c.before)} → {_slot_text(c.after)}"
                    if c.sitting_id
                    else "Exam"
                ),
                reason=c.reason,
                actor_name=actors.get(c.actor_user_id),
                created_at=c.created_at,
            )
            for c in changes
        ],
        results=await academics.section_status(db, e.id),
    )


async def _rooms(db: AsyncSession, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    clean = {i for i in ids if i}
    if not clean:
        return {}
    rows = await db.execute(select(Room.id, Room.name).where(Room.id.in_(clean)))
    return {i: n for i, n in rows.all()}


@router.get("/exams", response_model=list[ExamOut])
async def list_exams(
    academic_year_id: uuid.UUID | None = None, principal: Principal = Depends(require(MANAGE))
) -> list[ExamOut]:
    async with tenant(principal) as db:
        year = await ops.resolve_year(db, academic_year_id, required=False)
        if year is None:
            return []
        rows = await db.execute(
            select(Exam).where(Exam.academic_year_id == year.id).order_by(Exam.starts_on.desc())
        )
        return await exam_outs(db, list(rows.scalars()))


@router.get("/exams/{exam_id}", response_model=ExamDetail)
async def get_exam(
    exam_id: uuid.UUID, principal: Principal = Depends(require(MANAGE))
) -> ExamDetail:
    async with tenant(principal) as db:
        return await exam_detail(db, await _exam(db, exam_id))


# ---- exams -------------------------------------------------------------------------------------


async def _check_exam(db: AsyncSession, e: Exam, year: AcademicYear) -> None:
    if e.ends_on < e.starts_on:
        raise AppError("invalid_range", "The last day can't be before the first day.", 422)
    if (e.ends_on - e.starts_on).days > 120:
        raise AppError("range_too_long", "An exam can last at most 120 days.", 422)
    if e.starts_on < year.starts_on or e.ends_on > year.ends_on:
        raise AppError("outside_year", "The exam must be within the academic year.", 422)
    t = await db.get(ExamType, e.exam_type_id)
    if t is None or (t.status != "active" and e.published_at is None):
        raise AppError("invalid_type", "Choose an active exam type.", 422)
    if e.term_id:
        term = await db.get(Term, e.term_id)
        if term is None or term.academic_year_id != year.id:
            raise AppError("invalid_term", "That term isn't part of this academic year.", 422)


@router.post("/exams", response_model=ExamDetail, status_code=201)
async def create_exam(
    body: ExamCreate, principal: Principal = Depends(require(MANAGE))
) -> ExamDetail:
    try:
        async with tenant(principal) as db:
            year = await ops.resolve_year(db, body.academic_year_id)
            assert year is not None
            await academics.open_year(db, year.id)
            e = Exam(
                **{**body.model_dump(), "academic_year_id": year.id},
                school_id=principal.school_id,
                status="draft",
                schedule_version=0,
                created_by=principal.user_id,
            )
            await _check_exam(db, e, year)
            db.add(e)
            await db.flush()
            audit(principal, db, "exam.created", e.id, name=e.name)
            return await exam_detail(db, e)
    except IntegrityError as exc:
        raise ops.conflict(exc, CLASHES) from exc


@router.patch("/exams/{exam_id}", response_model=ExamDetail)
async def update_exam(
    exam_id: uuid.UUID, body: ExamUpdate, principal: Principal = Depends(require(MANAGE))
) -> ExamDetail:
    try:
        async with tenant(principal) as db:
            e = await _editable(db, exam_id)
            changes = {
                k: v
                for k, v in body.model_dump(exclude_unset=True).items()
                if v is not None or k in ("term_id", "instructions")
            }
            for k, v in changes.items():
                setattr(e, k, v)
            year = await db.get(AcademicYear, e.academic_year_id)
            assert year is not None
            await _check_exam(db, e, year)
            outside = await db.execute(
                select(func.count())
                .select_from(ExamSitting)
                .where(
                    ExamSitting.exam_id == e.id,
                    ExamSitting.status == "active",
                    or_(ExamSitting.held_on < e.starts_on, ExamSitting.held_on > e.ends_on),
                )
            )
            if outside.scalar_one():
                raise AppError(
                    "papers_outside", "Some papers would fall outside the new dates.", 409
                )
            await db.flush()
            audit(principal, db, "exam.updated", e.id, fields=sorted(changes))
            return await exam_detail(db, e)
    except IntegrityError as exc:
        raise ops.conflict(exc, CLASHES) from exc


# ---- papers ------------------------------------------------------------------------------------


@router.post("/exams/{exam_id}/papers", response_model=ExamDetail, status_code=201)
async def add_papers(
    exam_id: uuid.UUID, body: PapersAdd, principal: Principal = Depends(require(MANAGE))
) -> ExamDetail:
    """Adds subjects for a class. Every active section sits the paper unless some are named."""
    try:
        async with tenant(principal) as db:
            e = await _editable(db, exam_id)
            sections = list(
                (
                    await db.execute(
                        select(Section).where(
                            Section.academic_year_id == e.academic_year_id,
                            Section.class_id == body.class_id,
                            Section.status == "active",
                        )
                    )
                ).scalars()
            )
            if body.section_ids is not None:
                wanted = set(body.section_ids)
                sections = [s for s in sections if s.id in wanted]
                if len(sections) != len(wanted):
                    raise AppError("invalid_section", "Choose active sections of this class.", 422)
            if not sections:
                raise AppError("no_sections", "This class has no active sections this year.", 409)
            studied = set(
                (
                    await db.execute(
                        select(ClassSubject.subject_id).where(
                            ClassSubject.academic_year_id == e.academic_year_id,
                            ClassSubject.class_id == body.class_id,
                            ClassSubject.status == "active",
                        )
                    )
                ).scalars()
            )
            if not set(body.subject_ids) <= studied:
                raise AppError("not_studied", "This class doesn't study that subject.", 422)
            for subject_id in dict.fromkeys(body.subject_ids):
                paper = ExamPaper(
                    school_id=principal.school_id,
                    academic_year_id=e.academic_year_id,
                    exam_id=e.id,
                    class_id=body.class_id,
                    subject_id=subject_id,
                    max_marks=body.max_marks,
                    pass_marks=body.pass_marks,
                )
                db.add(paper)
                await db.flush()
                db.add_all(
                    ExamSitting(
                        school_id=principal.school_id,
                        academic_year_id=e.academic_year_id,
                        exam_id=e.id,
                        paper_id=paper.id,
                        class_id=body.class_id,
                        section_id=s.id,
                    )
                    for s in sections
                )
            await db.flush()
            audit(
                principal,
                db,
                "exam.papers_added",
                e.id,
                subjects=len(body.subject_ids),
                sections=len(sections),
            )
            return await exam_detail(db, e)
    except IntegrityError as exc:
        raise ops.conflict(exc, CLASHES) from exc


async def _paper(db: AsyncSession, e: Exam, paper_id: uuid.UUID) -> ExamPaper:
    p = await db.get(ExamPaper, paper_id, with_for_update=True)
    if p is None or p.exam_id != e.id:
        raise NotFoundError("That paper doesn't exist.")
    return p


async def _has_marks(db: AsyncSession, paper_id: uuid.UUID) -> bool:
    n = await db.execute(
        select(func.count()).select_from(ExamMark).where(ExamMark.paper_id == paper_id)
    )
    return bool(n.scalar_one())


@router.patch("/exams/{exam_id}/papers/{paper_id}", response_model=ExamDetail)
async def update_paper(
    exam_id: uuid.UUID,
    paper_id: uuid.UUID,
    body: PaperUpdate,
    principal: Principal = Depends(require(MANAGE)),
) -> ExamDetail:
    async with tenant(principal) as db:
        e = await _editable(db, exam_id)
        p = await _paper(db, e, paper_id)
        changes = {
            k: v
            for k, v in body.model_dump(exclude_unset=True).items()
            if v is not None or k != "max_marks"
        }
        marks_rule = {k for k in ("max_marks", "pass_marks") if k in changes}
        rule_changed = any(changes[k] != getattr(p, k) for k in marks_rule)
        if rule_changed and await _has_marks(db, p.id):
            raise AppError(
                "marks_exist", "Marks have been entered, so the marks scheme is fixed.", 409
            )
        before = {k: str(getattr(p, k)) for k in marks_rule}
        for k, v in changes.items():
            setattr(p, k, v)
        if p.max_marks <= 0:
            raise AppError("invalid_marks", "The maximum marks must be more than zero.", 422)
        if p.pass_marks is not None and p.pass_marks > p.max_marks:
            raise AppError(
                "invalid_marks", "The pass marks can't be more than the maximum marks.", 422
            )
        await db.flush()
        audit(
            principal,
            db,
            "exam.paper_updated",
            e.id,
            paper_id=str(p.id),
            fields=sorted(changes),
            before=before,
        )
        return await exam_detail(db, e)


@router.delete("/exams/{exam_id}/papers/{paper_id}", response_model=ExamDetail)
async def remove_paper(
    exam_id: uuid.UUID, paper_id: uuid.UUID, principal: Principal = Depends(require(MANAGE))
) -> ExamDetail:
    async with tenant(principal) as db:
        e = await _editable(db, exam_id)
        if e.status != "draft":
            raise AppError(
                "exam_published",
                "The timetable is published. Cancel the paper in the timetable instead.",
                409,
            )
        p = await _paper(db, e, paper_id)
        if await _has_marks(db, p.id):
            raise AppError("marks_exist", "Marks have been entered for this paper.", 409)
        await db.execute(delete(ExamSitting).where(ExamSitting.paper_id == p.id))
        await db.delete(p)
        await db.flush()
        audit(principal, db, "exam.paper_removed", e.id, paper_id=str(paper_id))
        return await exam_detail(db, e)


# ---- timetable ---------------------------------------------------------------------------------


Slot = tuple[date, time, time]


def _overlap(a: Slot, b: Slot) -> bool:
    return a[0] == b[0] and a[1] < b[2] and b[1] < a[2]


def _slot(s: ExamSitting) -> Slot | None:
    if s.held_on is None or s.starts_at is None or s.ends_at is None:
        return None
    return (s.held_on, s.starts_at, s.ends_at)


async def _labels(db: AsyncSession, sittings: Iterable[ExamSitting]) -> dict[uuid.UUID, str]:
    ids = {s.id for s in sittings}
    if not ids:
        return {}
    rows = await db.execute(
        select(ExamSitting.id, SchoolClass.name, Section.name, Subject.name)
        .join(ExamPaper, ExamPaper.id == ExamSitting.paper_id)
        .join(Subject, Subject.id == ExamPaper.subject_id)
        .join(Section, Section.id == ExamSitting.section_id)
        .join(SchoolClass, SchoolClass.id == Section.class_id)
        .where(ExamSitting.id.in_(ids))
    )
    return {i: f"{c} · {s} {sub}" for i, c, s, sub in rows.all()}


async def _snapshot(
    db: AsyncSession, sittings: list[ExamSitting]
) -> dict[uuid.UUID, dict[str, Any]]:
    labels = await _labels(db, sittings)
    rooms = await _rooms(db, (s.room_id for s in sittings))
    people = await academics.member_names(db, (s.invigilator_membership_id for s in sittings))
    return {
        s.id: {
            "paper": labels[s.id],
            "held_on": str(s.held_on) if s.held_on else None,
            "starts_at": str(s.starts_at) if s.starts_at else None,
            "ends_at": str(s.ends_at) if s.ends_at else None,
            "room": rooms.get(s.room_id) if s.room_id else None,
            "room_id": str(s.room_id) if s.room_id else None,
            "invigilator": (
                people.get(s.invigilator_membership_id) if s.invigilator_membership_id else None
            ),
            "invigilator_membership_id": (
                str(s.invigilator_membership_id) if s.invigilator_membership_id else None
            ),
            "status": s.status,
        }
        for s in sittings
    }


async def _busy(db: AsyncSession, starts: date, ends: date) -> list[ExamSitting]:
    """Every dated, active sitting of any exam in the range."""
    return list(
        (
            await db.execute(
                select(ExamSitting).where(
                    ExamSitting.status == "active", ExamSitting.held_on.between(starts, ends)
                )
            )
        ).scalars()
    )


async def _refuse_clashes(db: AsyncSession, changed: list[ExamSitting]) -> None:
    dated = [s for s in changed if s.status == "active" and _slot(s)]
    if not dated:
        return
    days = [s.held_on for s in dated if s.held_on]
    others = await _busy(db, min(days), max(days))
    for s in dated:
        mine = _slot(s)
        assert mine is not None
        for o in others:
            theirs = _slot(o)
            if o.id == s.id or o.status != "active" or theirs is None or not _overlap(mine, theirs):
                continue
            what = None
            if o.section_id == s.section_id:
                what = ("section_clash", "The class has both papers at the same time")
            elif s.room_id and o.room_id == s.room_id:
                what = ("room_clash", "Both papers are in the same room at the same time")
            elif (
                s.invigilator_membership_id
                and o.invigilator_membership_id == s.invigilator_membership_id
            ):
                what = ("invigilator_clash", "The same teacher supervises both papers")
            if what:
                labels = await _labels(db, [s, o])
                raise AppError(
                    what[0],
                    f"{what[1]}: {labels[s.id]} and {labels[o.id]}, {mine[0]:%d %b}.",
                    409,
                    {"sittings": [str(s.id), str(o.id)]},
                )


async def _check_slots(db: AsyncSession, e: Exam, sittings: list[ExamSitting]) -> None:
    days = [s.held_on for s in sittings if s.held_on and s.status == "active"]
    if days:
        if min(days) < e.starts_on or max(days) > e.ends_on:
            raise AppError(
                "outside_exam",
                f"Papers must be between {e.starts_on:%d %b} and {e.ends_on:%d %b}.",
                422,
            )
        closed = await closure_days(db, e.starts_on, e.ends_on)
        if bad := sorted(set(days) & closed):
            raise AppError(
                "school_closed", f"The school calendar has a holiday on {bad[0]:%d %b}.", 409
            )
    rooms = {s.room_id for s in sittings if s.room_id}
    if rooms:
        active = await db.execute(
            select(func.count())
            .select_from(Room)
            .where(Room.id.in_(rooms), Room.status == "active")
        )
        if active.scalar_one() != len(rooms):
            raise AppError("invalid_room", "Choose an active room.", 422)
    people = {s.invigilator_membership_id for s in sittings if s.invigilator_membership_id}
    if people:
        active = await db.execute(
            select(func.count())
            .select_from(Membership)
            .where(
                Membership.id.in_(people),
                Membership.role == "teacher",
                Membership.status == "active",
            )
        )
        if active.scalar_one() != len(people):
            raise AppError("invalid_invigilator", "Choose an active teacher.", 422)


async def _exam_sittings(db: AsyncSession, e: Exam) -> dict[uuid.UUID, ExamSitting]:
    rows = await db.execute(
        select(ExamSitting).where(ExamSitting.exam_id == e.id).with_for_update()
    )
    return {s.id: s for s in rows.scalars()}


@router.put("/exams/{exam_id}/schedule", response_model=ExamDetail)
async def update_schedule(
    exam_id: uuid.UUID, body: ScheduleUpdate, principal: Principal = Depends(require(MANAGE))
) -> ExamDetail:
    try:
        async with tenant(principal) as db:
            e = await _editable(db, exam_id)
            reason = (body.reason or "").strip()
            if e.status == "published" and len(reason) < 3:
                raise AppError(
                    "reason_needed",
                    "The timetable is published. Say why it's changing.",
                    422,
                )
            mine = await _exam_sittings(db, e)
            wanted = {c.sitting_id: c for c in body.changes}
            if len(wanted) != len(body.changes) or not set(wanted) <= set(mine):
                raise AppError("invalid_sitting", "A paper isn't part of this exam.", 422)
            touched = [mine[i] for i in wanted]
            before = await _snapshot(db, touched)
            # Checked at the end, so two papers can swap places in one save.
            await db.execute(text("SET CONSTRAINTS ALL DEFERRED"))
            fields = (
                "held_on",
                "starts_at",
                "ends_at",
                "room_id",
                "invigilator_membership_id",
                "status",
            )
            changed = []
            for s in touched:
                new = wanted[s.id]
                if all(getattr(s, f) == getattr(new, f) for f in fields):
                    continue
                if s.marks_status != "draft":
                    labels = await _labels(db, [s])
                    raise AppError(
                        "marks_submitted",
                        f"Marks for {labels[s.id]} were already submitted.",
                        409,
                    )
                if e.status == "published" and new.status == "active" and new.held_on is None:
                    raise AppError(
                        "date_needed", "A paper in a published timetable needs a date.", 422
                    )
                for f in fields:
                    setattr(s, f, getattr(new, f))
                changed.append(s)
            if not changed:
                return await exam_detail(db, e)
            await _check_slots(db, e, changed)
            await db.flush()
            await _refuse_clashes(db, changed)
            await db.execute(text("SET CONSTRAINTS ALL IMMEDIATE"))
            if e.status == "published":
                e.schedule_version += 1
                after = await _snapshot(db, changed)
                db.add_all(
                    ExamScheduleChange(
                        school_id=principal.school_id,
                        exam_id=e.id,
                        sitting_id=s.id,
                        schedule_version=e.schedule_version,
                        before=before[s.id],
                        after=after[s.id],
                        reason=reason,
                        actor_user_id=principal.user_id,
                    )
                    for s in changed
                )
                await notices.schedule_published(db, e)
            audit(
                principal,
                db,
                "exam.schedule_updated",
                e.id,
                papers=len(changed),
                version=e.schedule_version,
                reason=reason or None,
            )
            await db.flush()
            return await exam_detail(db, e)
    except DBAPIError as exc:
        if ops.sqlstate(exc) in ("23P01", "23503", "23505", "23514"):
            raise ops.conflict(exc, CLASHES) from exc
        raise


@router.post("/exams/{exam_id}/schedule/generate", response_model=ExamDetail)
async def generate_schedule(
    exam_id: uuid.UUID, body: ScheduleGenerate, principal: Principal = Depends(require(MANAGE))
) -> ExamDetail:
    """A first version of the timetable for papers without a date. All sections of a class sit
    a subject together; classes run in parallel. Only working days without a holiday are used,
    and papers that already have a place stay where they are."""
    try:
        async with tenant(principal) as db:
            e = await _editable(db, exam_id)
            if e.status != "draft":
                raise AppError(
                    "exam_published", "A published timetable is changed paper by paper.", 409
                )
            sessions = sorted(body.sessions, key=lambda s: s.starts_at)
            if any(a.ends_at > b.starts_at for a, b in pairwise(sessions)):
                raise AppError("sessions_overlap", "The sessions overlap.", 422)
            settings = await ops.get_settings_row(db, principal.school_id)
            closed = await closure_days(db, e.starts_on, e.ends_on)
            days = [
                d
                for n in range((e.ends_on - e.starts_on).days + 1)
                if (d := e.starts_on + timedelta(days=n)).isoweekday() in settings.working_days
                and d not in closed
            ]
            sittings = [s for s in (await _exam_sittings(db, e)).values() if s.status == "active"]
            papers = {
                p.id: p
                for p in (
                    await db.execute(select(ExamPaper).where(ExamPaper.exam_id == e.id))
                ).scalars()
            }
            subjects = await academics.subject_names(db, (p.subject_id for p in papers.values()))
            todo: dict[uuid.UUID, list[ExamSitting]] = defaultdict(list)
            for s in sittings:
                if s.held_on is None:
                    todo[s.paper_id].append(s)
            if not todo:
                raise AppError("nothing_to_schedule", "Every paper already has a date.", 409)
            busy = await _busy(db, e.starts_on, e.ends_on)
            infos = await ops.section_infos(db, {s.section_id for s in sittings})
            homes = {
                i: r
                for i, r in (
                    await db.execute(
                        select(Section.id, Section.room_id).where(Section.id.in_(infos))
                    )
                ).all()
            }
            rooms = list(
                (
                    await db.execute(
                        select(Room.id).where(Room.status == "active").order_by(Room.name)
                    )
                ).scalars()
            )
            staff = list(
                (
                    await db.execute(
                        select(Membership.id)
                        .where(Membership.role == "teacher", Membership.status == "active")
                        .order_by(Membership.id)
                    )
                ).scalars()
            )
            own_subject = await academics.subject_teachers(db, infos)
            load: Counter[uuid.UUID] = Counter(
                s.invigilator_membership_id for s in busy if s.invigilator_membership_id
            )

            def free(attr: str, value: uuid.UUID, slot: Slot) -> bool:
                return not any(
                    getattr(b, attr) == value and (t := _slot(b)) and _overlap(slot, t)
                    for b in busy
                )

            unplaced: list[str] = []
            order = sorted(todo, key=lambda i: (subjects[papers[i].subject_id], str(i)))
            for paper_id in order:
                group = todo[paper_id]
                place = next(
                    (
                        (d, t.starts_at, t.ends_at)
                        for d in days
                        for t in sessions
                        if all(
                            free("section_id", s.section_id, (d, t.starts_at, t.ends_at))
                            and sum(b.section_id == s.section_id and b.held_on == d for b in busy)
                            < body.papers_per_day
                            for s in group
                        )
                    ),
                    None,
                )
                if place is None:
                    unplaced.append(subjects[papers[paper_id].subject_id])
                    continue
                for s in group:
                    s.held_on, s.starts_at, s.ends_at = place
                    if body.assign_rooms and s.room_id is None:
                        home = homes.get(s.section_id)
                        choices = ([home] if home in rooms else []) + rooms
                        s.room_id = next(
                            (r for r in choices if r and free("room_id", r, place)), None
                        )
                    if body.assign_invigilators and s.invigilator_membership_id is None:
                        # Someone other than the subject's own teacher, least busy first.
                        teacher = own_subject.get((s.section_id, papers[paper_id].subject_id))
                        choices_staff = sorted(
                            (m for m in staff if not teacher or m != teacher[0]),
                            key=lambda m: (load[m], str(m)),
                        )
                        s.invigilator_membership_id = next(
                            (
                                m
                                for m in choices_staff
                                if free("invigilator_membership_id", m, place)
                            ),
                            None,
                        )
                        if s.invigilator_membership_id:
                            load[s.invigilator_membership_id] += 1
                    busy.append(s)
            if unplaced:
                raise AppError(
                    "not_enough_days",
                    f"There isn't room for {len(unplaced)} more paper(s): "
                    f"{', '.join(dict.fromkeys(unplaced))}. Add days or sessions, or allow more "
                    "papers a day.",
                    409,
                )
            await db.flush()
            audit(principal, db, "exam.schedule_generated", e.id, papers=len(order))
            return await exam_detail(db, e)
    except IntegrityError as exc:
        raise ops.conflict(exc, CLASHES) from exc


@router.post("/exams/{exam_id}/publish", response_model=ExamDetail)
async def publish_schedule(
    exam_id: uuid.UUID, principal: Principal = Depends(require(MANAGE))
) -> ExamDetail:
    async with tenant(principal) as db:
        e = await _editable(db, exam_id)
        if e.status == "published":
            return await exam_detail(db, e)
        sittings = [s for s in (await _exam_sittings(db, e)).values() if s.status == "active"]
        if not sittings:
            raise AppError("no_papers", "Add at least one paper first.", 409)
        if undated := sum(s.held_on is None for s in sittings):
            raise AppError("papers_undated", f"{undated} paper(s) don't have a date yet.", 409)
        await _check_slots(db, e, sittings)  # a holiday may have been added since
        e.status, e.schedule_version = "published", 1
        e.published_at, e.published_by = datetime.now(UTC), principal.user_id
        await db.flush()
        await notices.schedule_published(db, e)
        audit(principal, db, "exam.schedule_published", e.id, papers=len(sittings))
        return await exam_detail(db, e)


@router.post("/exams/{exam_id}/cancel", response_model=ExamDetail)
async def cancel_exam(
    exam_id: uuid.UUID, body: ReasonInput, principal: Principal = Depends(require(MANAGE))
) -> ExamDetail:
    async with tenant(principal) as db:
        e = await _editable(db, exam_id)
        published = await db.execute(
            select(func.count())
            .select_from(ResultPublication)
            .where(ResultPublication.exam_id == e.id, ResultPublication.superseded_at.is_(None))
        )
        if published.scalar_one():
            raise AppError("results_published", "Results of this exam are published.", 409)
        told = e.status == "published"
        for s in (await _exam_sittings(db, e)).values():
            s.status = "cancelled"  # frees rooms and teachers
        e.status, e.cancelled_reason = "cancelled", body.reason
        e.schedule_version += 1
        await db.flush()
        if told:
            await notices.schedule_published(db, e)
        audit(principal, db, "exam.cancelled", e.id, reason=body.reason)
        return await exam_detail(db, e)


# ---- published timetables ----------------------------------------------------------------------


async def exam_slots(
    db: AsyncSession, condition: Any, role: Any, *, upcoming_from: date | None = None
) -> list[ExamSlot]:
    """The only query behind timetables shown outside the exam office: published exams and
    papers that weren't cancelled."""
    stmt = (
        select(ExamSitting, ExamPaper, Exam, ExamType.name, Subject.name, Room.name)
        .join(ExamPaper, ExamPaper.id == ExamSitting.paper_id)
        .join(Exam, Exam.id == ExamSitting.exam_id)
        .join(ExamType, ExamType.id == Exam.exam_type_id)
        .join(Subject, Subject.id == ExamPaper.subject_id)
        .outerjoin(Room, Room.id == ExamSitting.room_id)
        .where(Exam.status == "published", ExamSitting.status == "active", condition)
        .order_by(ExamSitting.held_on, ExamSitting.starts_at, Subject.name)
        .limit(500)
    )
    if upcoming_from:
        stmt = stmt.where(ExamSitting.held_on >= upcoming_from)
    rows = (await db.execute(stmt)).all()
    infos = await ops.section_infos(db, {s.section_id for s, *_ in rows})
    return [
        ExamSlot(
            sitting_id=s.id,
            exam_id=e.id,
            exam_name=e.name,
            exam_type_name=type_name,
            section_id=s.section_id,
            section_label=infos[s.section_id].label,
            subject_name=subject,
            held_on=s.held_on,
            starts_at=s.starts_at,
            ends_at=s.ends_at,
            room_name=room,
            max_marks=p.max_marks,
            syllabus=p.syllabus,
            instructions=e.instructions,
            role=role(s) if callable(role) else role,
        )
        for s, p, e, type_name, subject, room in rows
    ]


async def student_slots(
    db: AsyncSession, student_id: uuid.UUID, upcoming_from: date | None = None
) -> list[ExamSlot]:
    sections = select(Enrollment.section_id).where(
        Enrollment.student_id == student_id, Enrollment.status == "active"
    )
    return await exam_slots(
        db, ExamSitting.section_id.in_(sections), "student", upcoming_from=upcoming_from
    )


async def teacher_slots(
    db: AsyncSession, member: uuid.UUID, upcoming_from: date | None = None
) -> list[ExamSlot]:
    taught = (
        select(TeachingAssignment.id)
        .where(
            TeachingAssignment.teacher_membership_id == member,
            TeachingAssignment.status == "active",
            TeachingAssignment.section_id == ExamSitting.section_id,
            TeachingAssignment.subject_id == ExamPaper.subject_id,
        )
        .exists()
    )
    return await exam_slots(
        db,
        or_(ExamSitting.invigilator_membership_id == member, taught),
        lambda s: "invigilator" if s.invigilator_membership_id == member else "subject_teacher",
        upcoming_from=upcoming_from,
    )


@router.get("/me/exams", response_model=list[ExamSlot])
async def my_exams(principal: Principal = Depends(require())) -> list[ExamSlot]:
    """A student's papers, or a teacher's papers and supervision duties, this year."""
    async with tenant(principal) as db:
        if "marks.read.self" in principal.permissions:
            return await student_slots(db, (await ops.own_student(db, principal)).id)
        if "marks.enter" in principal.permissions:
            year = await ops.resolve_year(db, None, required=False)
            if year is None:
                return []
            return await teacher_slots(db, academics.member_id(principal), year.starts_on)
        raise NotFoundError


@router.get("/me/children/{student_id}/exams", response_model=list[ExamSlot])
async def child_exams(
    student_id: uuid.UUID, principal: Principal = Depends(require("marks.read.linked_children"))
) -> list[ExamSlot]:
    async with tenant(principal) as db:
        child = await ops.require_linked_student(db, principal, student_id)
        return await student_slots(db, child.id)
