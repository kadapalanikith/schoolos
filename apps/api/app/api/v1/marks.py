"""Marks registers and published results.

    draft -> submitted -> under review -> approved -> published
      ^          |             |             |            |
      +------------ reopened (always with a reason) <-----+

Only the subject's current teacher enters marks, and only while a register is draft or
reopened. Admins review, approve and publish but can't enter marks, so no one approves their
own entries. Every mark change and step is kept in marks_history. Saving is all-or-nothing and
carries the revision each mark had when the form was opened, so two people can't silently
overwrite each other. The database enforces the same limits (migration 0006).

Publishing calculates a section's results once and stores them, with the rules used, as an
immutable version. Students and guardians only ever read the current version.
"""

import uuid
from collections import Counter
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends
from sqlalchemy import Select, func, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.school import tenant
from app.auth.principal import Principal, require
from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.models import (
    Enrollment,
    Exam,
    ExamMark,
    ExamPaper,
    ExamResult,
    ExamSitting,
    MarksHistory,
    ResultPublication,
    Student,
    Subject,
)
from app.schemas.academics import (
    ExamDetail,
    MarkHistoryOut,
    MarkRow,
    MarksSave,
    MarksStatus,
    PublicationOut,
    RegisterDetail,
    RegisterOut,
    RegisterReview,
    RegisterSummary,
    ResultOut,
    ResultsPublish,
    ResultsWithdraw,
    SectionResults,
)
from app.services import academics, grading, notices, ops
from app.services.audit import record_tenant

router = APIRouter(tags=["marks and results"])
ENTER = "marks.enter"
REVIEW = "marks.publish"
OPEN = ("draft", "reopened")

Row = tuple[ExamSitting, ExamPaper, Exam, str]
Registers = Select[ExamSitting, ExamPaper, Exam, str]


def audit(p: Principal, db: AsyncSession, action: str, kind: str, eid: Any, **meta: Any) -> None:
    record_tenant(
        db,
        school_id=p.school_id,
        actor=p.actor(),
        action=action,
        entity_type=kind,
        entity_id=eid,
        metadata=meta,
    )


# ---- registers: reading ------------------------------------------------------------------------


def _register_stmt() -> Registers:
    return (
        select(ExamSitting, ExamPaper, Exam, Subject.name)
        .join(ExamPaper, ExamPaper.id == ExamSitting.paper_id)
        .join(Exam, Exam.id == ExamSitting.exam_id)
        .join(Subject, Subject.id == ExamPaper.subject_id)
        .where(Exam.status == "published", ExamSitting.status == "active")
    )


async def register_outs(
    db: AsyncSession, p: Principal, rows: list[Row], pairs: set[academics.Pair]
) -> list[RegisterOut]:
    if not rows:
        return []
    today = await ops.school_today(db, p.school_id)
    ids = [s.id for s, *_ in rows]
    infos = await ops.section_infos(db, {s.section_id for s, *_ in rows})
    teachers = await academics.subject_teachers(db, infos)
    on = func.coalesce(ExamSitting.held_on, today)
    expected = {
        i: n
        for i, n in (
            await db.execute(
                select(ExamSitting.id, func.count(Enrollment.student_id.distinct()))
                .join(Enrollment, Enrollment.section_id == ExamSitting.section_id)
                .where(
                    ExamSitting.id.in_(ids),
                    Enrollment.enrolled_on <= on,
                    or_(Enrollment.ended_on.is_(None), Enrollment.ended_on > on),
                )
                .group_by(ExamSitting.id)
            )
        ).all()
    }
    entered = {
        i: n
        for i, n in (
            await db.execute(
                select(ExamMark.sitting_id, func.count())
                .where(ExamMark.sitting_id.in_(ids))
                .group_by(ExamMark.sitting_id)
            )
        ).all()
    }
    out = []
    for s, paper, exam, subject in rows:
        pair = (s.section_id, paper.subject_id)
        teacher = teachers.get(pair)
        out.append(
            RegisterOut(
                sitting_id=s.id,
                exam_id=exam.id,
                exam_name=exam.name,
                section_id=s.section_id,
                section_label=infos[s.section_id].label,
                subject_id=paper.subject_id,
                subject_name=subject,
                teacher_name=teacher[1] if teacher else None,
                held_on=s.held_on,
                max_marks=paper.max_marks,
                pass_marks=paper.pass_marks,
                marks_status=s.marks_status,
                students=max(expected.get(s.id, 0), entered.get(s.id, 0)),
                entered=entered.get(s.id, 0),
                submitted_at=s.submitted_at,
                can_enter=(
                    ENTER in p.permissions
                    and pair in pairs
                    and s.marks_status in OPEN
                    and (s.held_on is None or s.held_on <= today)
                ),
                can_review=REVIEW in p.permissions and s.marks_status not in OPEN,
            )
        )
    return out


async def _scope(db: AsyncSession, p: Principal) -> set[academics.Pair] | None:
    """None = every register (reviewers)."""
    if REVIEW in p.permissions:
        return None
    if ENTER in p.permissions:
        return await academics.teaching_pairs(db, p)
    raise ForbiddenError


@router.get("/marks/registers", response_model=list[RegisterOut])
async def list_registers(
    exam_id: uuid.UUID | None = None,
    status: MarksStatus | None = None,
    principal: Principal = Depends(require()),
) -> list[RegisterOut]:
    async with tenant(principal) as db:
        pairs = await _scope(db, principal)
        stmt = _register_stmt()
        if exam_id:
            stmt = stmt.where(Exam.id == exam_id)
        else:
            year = await ops.resolve_year(db, None, required=False)
            if year is None:
                return []
            stmt = stmt.where(Exam.academic_year_id == year.id)
        if status:
            stmt = stmt.where(ExamSitting.marks_status == status)
        if pairs is not None:
            if not pairs:
                return []
            stmt = stmt.where(tuple_(ExamSitting.section_id, ExamPaper.subject_id).in_(pairs))
        rows = [
            (s, p, e, n)
            for s, p, e, n in (
                await db.execute(
                    stmt.order_by(Exam.starts_on.desc(), ExamSitting.held_on, Subject.name).limit(
                        500
                    )
                )
            ).all()
        ]
        return await register_outs(db, principal, rows, pairs or set())


async def _register(
    db: AsyncSession, p: Principal, sitting_id: uuid.UUID, *, lock: bool = False
) -> tuple[Row, set[academics.Pair]]:
    pairs = await _scope(db, p)
    if lock:  # serialises saving, submitting, reviewing and publishing of one register
        await db.execute(
            select(ExamSitting.id).where(ExamSitting.id == sitting_id).with_for_update()
        )
    row = (await db.execute(_register_stmt().where(ExamSitting.id == sitting_id))).first()
    if row is None or (pairs is not None and (row[0].section_id, row[1].subject_id) not in pairs):
        raise NotFoundError("That marks register doesn't exist.")
    return (row[0], row[1], row[2], row[3]), pairs or set()


async def register_detail(
    db: AsyncSession, p: Principal, row: Row, pairs: set[academics.Pair]
) -> RegisterDetail:
    s, paper, _, _ = row
    today = await ops.school_today(db, p.school_id)
    seats = await academics.sitting_roster(db, s, today)
    marks = {
        m.student_id: m
        for m in (await db.execute(select(ExamMark).where(ExamMark.sitting_id == s.id))).scalars()
    }
    history = list(
        (
            await db.execute(
                select(MarksHistory)
                .where(MarksHistory.sitting_id == s.id)
                .order_by(MarksHistory.created_at.desc(), MarksHistory.id)
                .limit(300)
            )
        ).scalars()
    )
    people = await academics.user_names(db, (h.actor_user_id for h in history))
    names = {seat.student.id: seat.student.full_name for seat in seats}
    scored = [m.marks for m in marks.values() if m.status == "scored" and m.marks is not None]
    counts = Counter(m.status for m in marks.values())
    average = (
        grading.percent_of(sum(scored, Decimal(0)), paper.max_marks * len(scored))
        if scored
        else None
    )
    return RegisterDetail(
        info=(await register_outs(db, p, [row], pairs))[0],
        rows=[
            MarkRow(
                student_id=seat.student.id,
                full_name=seat.student.full_name,
                admission_number=seat.student.admission_number,
                roll_number=seat.roll_number,
                status=m.status if (m := marks.get(seat.student.id)) else None,
                marks=m.marks if m else None,
                remark=m.remark if m else None,
                revision=m.revision if m else 0,
            )
            for seat in seats
        ],
        summary=RegisterSummary(
            scored=counts["scored"],
            absent=counts["absent"],
            exempt=counts["exempt"],
            average_percent=average,
            highest=max(scored, default=None),
            lowest=min(scored, default=None),
            below_pass=(
                sum(m < paper.pass_marks for m in scored) if paper.pass_marks is not None else None
            ),
        ),
        history=[
            MarkHistoryOut(
                event=h.event,
                student_name=names.get(h.student_id) if h.student_id else None,
                from_status=h.from_status,
                to_status=h.to_status,
                from_marks=h.from_marks,
                to_marks=h.to_marks,
                reason=h.reason,
                actor_name=people.get(h.actor_user_id),
                actor_role=h.actor_role,
                created_at=h.created_at,
            )
            for h in history
        ],
    )


@router.get("/marks/registers/{sitting_id}", response_model=RegisterDetail)
async def get_register(
    sitting_id: uuid.UUID, principal: Principal = Depends(require())
) -> RegisterDetail:
    async with tenant(principal) as db:
        row, pairs = await _register(db, principal, sitting_id)
        return await register_detail(db, principal, row, pairs)


# ---- registers: entry --------------------------------------------------------------------------


async def _for_entry(
    db: AsyncSession, p: Principal, sitting_id: uuid.UUID
) -> tuple[Row, set[academics.Pair], date]:
    row, pairs = await _register(db, p, sitting_id, lock=True)
    s, _, exam, _ = row
    await academics.open_year(db, exam.academic_year_id)
    if s.marks_status not in OPEN:
        raise AppError(
            "register_locked",
            "These marks have been submitted. Ask the school office to reopen the register.",
            409,
        )
    today = await ops.school_today(db, p.school_id)
    if s.held_on is not None and s.held_on > today:
        raise AppError("not_held_yet", "This paper hasn't been held yet.", 409)
    return row, pairs, today


@router.put("/marks/registers/{sitting_id}", response_model=RegisterDetail)
async def save_marks(
    sitting_id: uuid.UUID, body: MarksSave, principal: Principal = Depends(require(ENTER))
) -> RegisterDetail:
    """One mark or the whole class. Nothing is saved if any line is wrong."""
    async with tenant(principal) as db:
        row, pairs, today = await _for_entry(db, principal, sitting_id)
        s, paper, _, _ = row
        reason = (body.reason or "").strip() or None
        if s.marks_status == "reopened" and (reason is None or len(reason) < 3):
            raise AppError("reason_needed", "Say why these marks are being corrected.", 422)
        seats = {
            seat.student.id: seat.student.full_name
            for seat in await academics.sitting_roster(db, s, today)
        }
        existing = {
            m.student_id: m
            for m in (
                await db.execute(
                    select(ExamMark)
                    .where(ExamMark.paper_id == paper.id)
                    .where(ExamMark.student_id.in_([e.student_id for e in body.entries]))
                )
            ).scalars()
        }
        errors = []
        stale = []
        for e in body.entries:
            m = existing.get(e.student_id)
            if e.student_id not in seats:
                errors.append((e.student_id, "This student isn't on the register."))
            elif m is not None and m.sitting_id != s.id:
                errors.append(
                    (e.student_id, "Marks for this paper are already recorded in another section.")
                )
            elif e.marks is not None and e.marks > paper.max_marks:
                errors.append((e.student_id, f"The maximum is {paper.max_marks:g} marks."))
            elif (m.revision if m else 0) != e.revision and not _same(m, e):
                stale.append(seats[e.student_id])
        if errors:
            raise AppError(
                "invalid_marks",
                f"{len(errors)} line(s) need attention. Nothing was saved.",
                422,
                [{"student_id": str(i), "message": text} for i, text in errors],
            )
        if stale:
            raise AppError(
                "marks_changed",
                "Someone else changed these marks after you opened the register: "
                f"{', '.join(stale[:5])}. Reload to see the latest.",
                409,
            )
        changed = 0
        for e in body.entries:
            m = existing.get(e.student_id)
            if _same(m, e):
                continue
            changed += 1
            remark_only = m is not None and (m.status, m.marks) == (e.status, e.marks)
            db.add(
                MarksHistory(
                    school_id=principal.school_id,
                    sitting_id=s.id,
                    student_id=e.student_id,
                    event="mark",
                    from_status=m.status if m else None,
                    to_status=e.status,
                    from_marks=m.marks if m else None,
                    to_marks=e.marks,
                    reason=reason or ("Remark changed" if remark_only else None),
                    actor_user_id=principal.user_id,
                    actor_role=principal.actor().role,
                )
            )
            if m is None:
                db.add(
                    ExamMark(
                        school_id=principal.school_id,
                        sitting_id=s.id,
                        paper_id=paper.id,
                        student_id=e.student_id,
                        status=e.status,
                        marks=e.marks,
                        remark=e.remark or None,
                        entered_by=principal.user_id,
                    )
                )
            else:
                m.status, m.marks, m.remark = e.status, e.marks, e.remark or None
                m.revision, m.entered_by = m.revision + 1, principal.user_id
        await db.flush()
        if changed:
            audit(
                principal,
                db,
                "marks.saved",
                "marks_register",
                s.id,
                count=changed,
                status=s.marks_status,
                reason=reason,
            )
        return await register_detail(db, principal, row, pairs)


def _same(m: ExamMark | None, e: Any) -> bool:
    return m is not None and (m.status, m.marks, m.remark) == (e.status, e.marks, e.remark or None)


def _step(
    db: AsyncSession, p: Principal, s: ExamSitting, to: str, reason: str | None = None
) -> None:
    db.add(
        MarksHistory(
            school_id=p.school_id,
            sitting_id=s.id,
            event="workflow",
            from_status=s.marks_status,
            to_status=to,
            reason=reason,
            actor_user_id=p.user_id,
            actor_role=p.actor().role,
        )
    )
    s.marks_status = to


@router.post("/marks/registers/{sitting_id}/submit", response_model=RegisterDetail)
async def submit_marks(
    sitting_id: uuid.UUID, principal: Principal = Depends(require(ENTER))
) -> RegisterDetail:
    """Locks the register and hands it to the reviewers. Every student needs an entry."""
    async with tenant(principal) as db:
        row, pairs, today = await _for_entry(db, principal, sitting_id)
        s = row[0]
        seats = await academics.sitting_roster(db, s, today)
        done = set(
            (
                await db.execute(select(ExamMark.student_id).where(ExamMark.sitting_id == s.id))
            ).scalars()
        )
        missing = [seat.student.full_name for seat in seats if seat.student.id not in done]
        if not seats:
            raise AppError("no_students", "There are no students on this register.", 409)
        if missing:
            more = f" and {len(missing) - 5} more" if len(missing) > 5 else ""
            raise AppError(
                "marks_missing",
                f"Enter marks, absent or exempt for: {', '.join(missing[:5])}{more}.",
                409,
            )
        _step(db, principal, s, "submitted")
        s.submitted_by, s.submitted_at = principal.user_id, datetime.now(UTC)
        s.approved_by = s.approved_at = None
        await db.flush()
        audit(principal, db, "marks.submitted", "marks_register", s.id)
        if not (await academics.settings_row(db, principal.school_id)).approval_required:
            _step(db, principal, s, "approved", "The school doesn't require a separate approval")
            s.approved_at = datetime.now(UTC)
            await db.flush()
        return await register_detail(db, principal, row, pairs)


@router.post("/marks/registers/{sitting_id}/review", response_model=RegisterDetail)
async def review_marks(
    sitting_id: uuid.UUID, body: RegisterReview, principal: Principal = Depends(require(REVIEW))
) -> RegisterDetail:
    async with tenant(principal) as db:
        row, pairs = await _register(db, principal, sitting_id, lock=True)
        s, _, exam, _ = row
        await academics.open_year(db, exam.academic_year_id)
        reason = (body.reason or "").strip() or None
        allowed = {
            "start_review": ("submitted",),
            "approve": ("submitted", "under_review"),
            "reopen": ("submitted", "under_review", "approved", "published"),
        }[body.action]
        if s.marks_status not in allowed:
            raise AppError(
                "wrong_step", f"This register is {s.marks_status.replace('_', ' ')}.", 409
            )
        if body.action == "reopen":
            if reason is None or len(reason) < 3:
                raise AppError("reason_needed", "Tell the teacher why it's being reopened.", 422)
            # Published results stay visible until the corrected version replaces them, or
            # until they're withdrawn.
            _step(db, principal, s, "reopened", reason)
            s.approved_by = s.approved_at = None
        elif body.action == "approve":
            _step(db, principal, s, "approved", reason)
            s.approved_by, s.approved_at = principal.user_id, datetime.now(UTC)
        else:
            _step(db, principal, s, "under_review", reason)
        await db.flush()
        audit(principal, db, f"marks.{s.marks_status}", "marks_register", s.id, reason=reason)
        return await register_detail(db, principal, row, pairs)


# ---- results -----------------------------------------------------------------------------------


async def _exam_for_results(db: AsyncSession, exam_id: uuid.UUID) -> Exam:
    e = await db.get(Exam, exam_id, with_for_update=True)
    if e is None or e.status != "published":
        raise NotFoundError("That exam doesn't exist or isn't published.")
    await academics.open_year(db, e.academic_year_id)
    return e


async def _current(
    db: AsyncSession, exam_id: uuid.UUID, section_id: uuid.UUID
) -> ResultPublication | None:
    return (
        await db.execute(
            select(ResultPublication).where(
                ResultPublication.exam_id == exam_id,
                ResultPublication.section_id == section_id,
                ResultPublication.superseded_at.is_(None),
            )
        )
    ).scalar_one_or_none()


@router.post("/exams/{exam_id}/results/publish", response_model=ExamDetail)
async def publish_results(
    exam_id: uuid.UUID, body: ResultsPublish, principal: Principal = Depends(require(REVIEW))
) -> ExamDetail:
    from app.api.v1.exams import exam_detail

    async with tenant(principal) as db:
        e = await _exam_for_results(db, exam_id)
        rules = await academics.load_rules(db, principal.school_id, e.academic_year_id)
        today = await ops.school_today(db, principal.school_id)
        reason = (body.reason or "").strip() or None
        infos = await ops.section_infos(db, set(body.section_ids))
        for section_id in dict.fromkeys(body.section_ids):
            sittings = [
                (s, p)
                for s, p in (
                    await db.execute(
                        select(ExamSitting, ExamPaper)
                        .join(ExamPaper, ExamPaper.id == ExamSitting.paper_id)
                        .where(
                            ExamSitting.exam_id == e.id,
                            ExamSitting.section_id == section_id,
                            ExamSitting.status == "active",
                        )
                        .order_by(ExamSitting.id)
                        .with_for_update(of=ExamSitting)
                    )
                ).all()
            ]
            if not sittings:
                raise AppError("invalid_section", "A class isn't part of this exam.", 422)
            label = infos[section_id].label
            waiting = sum(s.marks_status not in ("approved", "published") for s, _ in sittings)
            if waiting:
                raise AppError(
                    "marks_not_approved",
                    f"{label}: {waiting} of {len(sittings)} subjects aren't approved yet.",
                    409,
                )
            current = await _current(db, e.id, section_id)
            if current and all(s.marks_status == "published" for s, _ in sittings):
                raise AppError("already_published", f"{label}: results are published.", 409)
            last = (
                await db.execute(
                    select(func.max(ResultPublication.version)).where(
                        ResultPublication.exam_id == e.id,
                        ResultPublication.section_id == section_id,
                    )
                )
            ).scalar_one()
            if last and (reason is None or len(reason) < 3):
                raise AppError(
                    "reason_needed", "Say why corrected results are being published.", 422
                )
            if current:
                current.superseded_at = datetime.now(UTC)
                await db.flush()
            pub = ResultPublication(
                school_id=principal.school_id,
                exam_id=e.id,
                section_id=section_id,
                version=(last or 0) + 1,
                rules=rules.to_json(),
                reason=reason if last else None,
                published_by=principal.user_id,
            )
            db.add(pub)
            await db.flush()
            results = await academics.calculate_results(db, sittings, rules, today)
            db.add_all(
                ExamResult(
                    school_id=principal.school_id,
                    publication_id=pub.id,
                    exam_id=e.id,
                    section_id=section_id,
                    student_id=r.student_id,
                    subjects=r.subjects,
                    obtained=r.outcome.obtained,
                    maximum=r.outcome.maximum,
                    percent=r.outcome.percent,
                    grade=r.outcome.grade,
                    result=r.outcome.result,
                    rank=r.rank,
                )
                for r in results
            )
            for s, _ in sittings:
                if s.marks_status == "approved":
                    _step(db, principal, s, "published", reason if last else None)
            await db.flush()
            await notices.results_published(db, e, pub.id, [r.student_id for r in results])
            audit(
                principal,
                db,
                "results.published",
                "result_publication",
                pub.id,
                exam_id=str(e.id),
                section=label,
                version=pub.version,
                students=len(results),
                reason=pub.reason,
            )
        await db.flush()
        return await exam_detail(db, e)


@router.post("/exams/{exam_id}/results/withdraw", response_model=ExamDetail)
async def withdraw_results(
    exam_id: uuid.UUID, body: ResultsWithdraw, principal: Principal = Depends(require(REVIEW))
) -> ExamDetail:
    """Hides a section's results from students and guardians at once. The version is kept."""
    from app.api.v1.exams import exam_detail

    async with tenant(principal) as db:
        e = await _exam_for_results(db, exam_id)
        current = await _current(db, e.id, body.section_id)
        if current is None:
            raise NotFoundError("No results are published for that class.")
        current.superseded_at = datetime.now(UTC)
        await db.flush()
        audit(
            principal,
            db,
            "results.withdrawn",
            "result_publication",
            current.id,
            exam_id=str(e.id),
            version=current.version,
            reason=body.reason,
        )
        return await exam_detail(db, e)


@router.get("/exams/{exam_id}/results/{section_id}", response_model=SectionResults)
async def section_results(
    exam_id: uuid.UUID,
    section_id: uuid.UUID,
    version: int | None = None,
    principal: Principal = Depends(require()),
) -> SectionResults:
    """Published results of a class, any version: for admins and its class teacher."""
    async with tenant(principal) as db:
        if REVIEW not in principal.permissions and (
            ENTER not in principal.permissions
            or section_id not in await academics.class_teacher_of(db, principal)
        ):
            raise NotFoundError("Those results don't exist.")
        e = await db.get(Exam, exam_id)
        infos = await ops.section_infos(db, {section_id})
        if e is None or section_id not in infos:
            raise NotFoundError("Those results don't exist.")
        pubs = list(
            (
                await db.execute(
                    select(ResultPublication)
                    .where(
                        ResultPublication.exam_id == exam_id,
                        ResultPublication.section_id == section_id,
                    )
                    .order_by(ResultPublication.version.desc())
                )
            ).scalars()
        )
        people = await academics.user_names(db, (p.published_by for p in pubs))
        counts = {
            i: n
            for i, n in (
                await db.execute(
                    select(ExamResult.publication_id, func.count())
                    .where(ExamResult.publication_id.in_([p.id for p in pubs]))
                    .group_by(ExamResult.publication_id)
                )
            ).all()
        }
        shown = next(
            (p for p in pubs if (p.version == version if version else p.superseded_at is None)),
            None,
        )
        rows: list[ExamResult] = []
        if shown:
            rows = list(
                (
                    await db.execute(
                        select(ExamResult)
                        .join(Student, Student.id == ExamResult.student_id)
                        .where(ExamResult.publication_id == shown.id)
                        .order_by(func.lower(Student.full_name))
                    )
                ).scalars()
            )
        return SectionResults(
            exam_id=e.id,
            exam_name=e.name,
            section_id=section_id,
            section_label=infos[section_id].label,
            publications=[
                PublicationOut(
                    id=p.id,
                    version=p.version,
                    reason=p.reason,
                    published_at=p.published_at,
                    published_by_name=people.get(p.published_by),
                    superseded_at=p.superseded_at,
                    students=counts.get(p.id, 0),
                )
                for p in pubs
            ],
            results=await academics.result_outs(db, [(r, shown) for r in rows] if shown else []),
        )


@router.get("/me/results", response_model=list[ResultOut])
async def my_results(
    principal: Principal = Depends(require("marks.read.self")),
) -> list[ResultOut]:
    async with tenant(principal) as db:
        me = await ops.own_student(db, principal)
        rows = await academics.current_results(db, student_id=me.id)
        return await academics.result_outs(db, rows)


@router.get("/me/children/{student_id}/results", response_model=list[ResultOut])
async def child_results(
    student_id: uuid.UUID, principal: Principal = Depends(require("marks.read.linked_children"))
) -> list[ResultOut]:
    async with tenant(principal) as db:
        child = await ops.require_linked_student(db, principal, student_id)
        rows = await academics.current_results(db, student_id=child.id)
        return await academics.result_outs(db, rows)


async def pending_registers(db: AsyncSession, p: Principal) -> list[RegisterOut]:
    """A teacher's registers that are waiting for marks."""
    pairs = await academics.teaching_pairs(db, p)
    year = await ops.active_year_id(db)
    if not pairs or year is None:
        return []
    today = await ops.school_today(db, p.school_id)
    rows = (
        await db.execute(
            _register_stmt()
            .where(
                Exam.academic_year_id == year,
                ExamSitting.marks_status.in_(OPEN),
                or_(ExamSitting.held_on.is_(None), ExamSitting.held_on <= today),
                tuple_(ExamSitting.section_id, ExamPaper.subject_id).in_(pairs),
            )
            .order_by(ExamSitting.held_on)
            .limit(50)
        )
    ).all()
    return await register_outs(db, p, [(s, pp, e, n) for s, pp, e, n in rows], pairs)
