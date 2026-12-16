"""Report cards: generated for a class from published results, completed with remarks by the
class teacher, reviewed and published by the school, then viewed or downloaded by the family.

    draft (remarks) -> in review -> published -> superseded by a corrected version

The figures are fixed when the cards are generated; after publication nothing on a card can
change (database trigger). A correction makes a new version and keeps the old one for staff.
"""

import asyncio
import uuid
from collections import Counter
from datetime import UTC, date, datetime
from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.school import tenant
from app.auth.principal import Principal, require
from app.core import ratelimit
from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.models import (
    AcademicYear,
    Exam,
    ReportCard,
    ReportCardExam,
    ReportCardRun,
    ResultPublication,
    Section,
    Student,
    Term,
)
from app.schemas.academics import (
    CardData,
    CardLayout,
    ReasonInput,
    RemarksInput,
    ReportCardListItem,
    ReportCardOut,
    ReportCardRow,
    RunCreate,
    RunDetail,
    RunOut,
    RunStatus,
)
from app.services import academics, notices, ops, report_cards, report_pdf
from app.services.audit import record_tenant

router = APIRouter(tags=["report cards"])
MANAGE = "exams.manage"
PUBLISH = "marks.publish"
TEACH = "marks.enter"
OPEN = ("draft", "in_review")


def audit(p: Principal, db: AsyncSession, action: str, eid: Any, **meta: Any) -> None:
    record_tenant(
        db,
        school_id=p.school_id,
        actor=p.actor(),
        action=action,
        entity_type="report_card_run",
        entity_id=eid,
        metadata=meta,
    )


# ---- access ------------------------------------------------------------------------------------


async def _sections(db: AsyncSession, p: Principal) -> set[uuid.UUID] | None:
    """None = every class (admins); otherwise the classes the caller is class teacher of."""
    if MANAGE in p.permissions:
        return None
    if TEACH in p.permissions:
        return await academics.class_teacher_of(db, p)
    raise ForbiddenError


async def _run(
    db: AsyncSession, p: Principal, run_id: uuid.UUID, *, lock: bool = False
) -> ReportCardRun:
    sections = await _sections(db, p)
    run = await db.get(ReportCardRun, run_id, with_for_update=lock)
    if run is None or (sections is not None and run.section_id not in sections):
        raise NotFoundError("Those report cards don't exist.")
    return run


async def run_outs(db: AsyncSession, p: Principal, runs: list[ReportCardRun]) -> list[RunOut]:
    if not runs:
        return []
    ids = [r.id for r in runs]
    infos = await ops.section_infos(db, {r.section_id for r in runs})
    exams: dict[uuid.UUID, list[str]] = {i: [] for i in ids}
    for run_id, name in (
        await db.execute(
            select(ReportCardExam.run_id, Exam.name)
            .join(Exam, Exam.id == ReportCardExam.exam_id)
            .where(ReportCardExam.run_id.in_(ids))
            .order_by(ReportCardExam.position)
        )
    ).all():
        exams[run_id].append(name)
    cards: Counter[uuid.UUID] = Counter()
    remarked: Counter[uuid.UUID] = Counter()
    for run_id, n, done in (
        await db.execute(
            select(ReportCard.run_id, func.count(), func.count(ReportCard.teacher_remark))
            .where(ReportCard.run_id.in_(ids))
            .group_by(ReportCard.run_id)
        )
    ).all():
        cards[run_id], remarked[run_id] = n, done
    return [
        RunOut(
            id=r.id,
            section_id=r.section_id,
            section_label=infos[r.section_id].label,
            academic_year_name=r.layout["academic_year"],
            term_name=r.layout["term"],
            title=r.title,
            version=r.version,
            status=r.status,
            exams=exams[r.id],
            students=cards[r.id],
            remarks_done=remarked[r.id],
            reason=r.reason,
            created_at=r.created_at,
            published_at=r.published_at,
            can_remark=r.status == "draft" or (r.status == "in_review" and MANAGE in p.permissions),
            can_publish=r.status == "in_review" and PUBLISH in p.permissions,
        )
        for r in runs
    ]


async def _cards(db: AsyncSession, run_id: uuid.UUID) -> list[ReportCard]:
    rows = list((await db.execute(select(ReportCard).where(ReportCard.run_id == run_id))).scalars())
    return sorted(
        rows,
        key=lambda c: (
            c.data["roll_number"] is None,
            c.data["roll_number"] or 0,
            c.data["student_name"].casefold(),
        ),
    )


async def _outdated(db: AsyncSession, cards: list[ReportCard]) -> bool:
    used = {uuid.UUID(i) for c in cards for i in c.data["sources"]}
    if not used:
        return False
    current = await db.execute(
        select(func.count())
        .select_from(ResultPublication)
        .where(ResultPublication.id.in_(used), ResultPublication.superseded_at.is_(None))
    )
    return bool(current.scalar_one() != len(used))


async def run_detail(db: AsyncSession, p: Principal, run: ReportCardRun) -> RunDetail:
    cards = await _cards(db, run.id)
    return RunDetail(
        run=(await run_outs(db, p, [run]))[0],
        cards=[
            ReportCardRow.model_validate(
                {
                    "id": c.id,
                    "student_id": c.student_id,
                    "student_name": c.data["student_name"],
                    "roll_number": c.data["roll_number"],
                    "percent": c.data["percent"],
                    "grade": c.data["grade"],
                    "result": c.data["result"],
                    "teacher_remark": c.teacher_remark,
                    "achievements": c.achievements,
                    "improvements": c.improvements,
                    "revision": c.revision,
                }
            )
            for c in cards
        ],
        outdated=await _outdated(db, cards),
    )


# ---- runs --------------------------------------------------------------------------------------


@router.get("/report-cards/runs", response_model=list[RunOut])
async def list_runs(
    section_id: uuid.UUID | None = None,
    status: RunStatus | None = None,
    principal: Principal = Depends(require()),
) -> list[RunOut]:
    async with tenant(principal) as db:
        sections = await _sections(db, principal)
        stmt = select(ReportCardRun)
        if sections is not None:
            stmt = stmt.where(ReportCardRun.section_id.in_(sections))
        if section_id:
            stmt = stmt.where(ReportCardRun.section_id == section_id)
        if status:
            stmt = stmt.where(ReportCardRun.status == status)
        else:
            stmt = stmt.where(ReportCardRun.status != "discarded")
        rows = await db.execute(stmt.order_by(ReportCardRun.created_at.desc()).limit(300))
        return await run_outs(db, principal, list(rows.scalars()))


async def _generate(
    db: AsyncSession,
    p: Principal,
    *,
    section_id: uuid.UUID,
    title: str,
    term_id: uuid.UUID | None,
    exams: list[tuple[uuid.UUID, Any]],
    attendance: tuple[date, date] | None,
    previous: ReportCardRun | None = None,
    reason: str | None = None,
) -> ReportCardRun:
    section = await db.get(Section, section_id)
    if section is None:
        raise NotFoundError("That class section doesn't exist.")
    year = await academics.open_year(db, section.academic_year_id)
    if term_id:
        term = await db.get(Term, term_id)
        if term is None or term.academic_year_id != year.id:
            raise AppError("invalid_term", "That term isn't part of this academic year.", 422)
    if attendance:
        _check_dates(attendance, year)
    sources = await report_cards.sources_for(db, section, exams)
    layout = await report_cards.layout_for(db, p.school_id, section, term_id)
    run = ReportCardRun(
        school_id=p.school_id,
        academic_year_id=year.id,
        term_id=term_id,
        section_id=section.id,
        title=title,
        version=previous.version + 1 if previous else 1,
        previous_run_id=previous.id if previous else None,
        status="draft",
        attendance_from=attendance[0] if attendance else None,
        attendance_to=attendance[1] if attendance else None,
        layout=layout,
        reason=reason,
        created_by=p.user_id,
    )
    db.add(run)
    await db.flush()
    db.add_all(
        ReportCardExam(
            school_id=p.school_id,
            run_id=run.id,
            exam_id=s.exam.id,
            publication_id=s.publication.id,
            weight=s.weight,
            position=n,
        )
        for n, s in enumerate(sources)
    )
    cards = await report_cards.build_cards(db, p.school_id, section, sources, layout, attendance)
    if not cards:
        raise AppError("no_results", "No student of this class has a published result.", 409)
    old = {c.student_id: c for c in await _cards(db, previous.id)} if previous else {}
    for student_id, data in cards:
        o = old.get(student_id)
        db.add(
            ReportCard(
                school_id=p.school_id,
                run_id=run.id,
                student_id=student_id,
                data=data,
                teacher_remark=o.teacher_remark if o else None,
                achievements=o.achievements if o else None,
                improvements=o.improvements if o else None,
                remarks_by=o.remarks_by if o else None,
            )
        )
    await db.flush()
    audit(
        p,
        db,
        "report_cards.generated",
        run.id,
        title=title,
        version=run.version,
        students=len(cards),
        reason=reason,
    )
    return run


def _check_dates(attendance: tuple[date, date], year: AcademicYear) -> None:
    start, end = attendance
    if start > end or start < year.starts_on or end > year.ends_on:
        raise AppError(
            "invalid_range", "The attendance dates must be within the academic year.", 422
        )


_CONFLICTS = {
    "uq_report_card_runs_live": (
        "run_exists",
        "Report cards with this title already exist for this class. Open them instead.",
    )
}


@router.post("/report-cards/runs", response_model=RunDetail, status_code=201)
async def generate_run(
    body: RunCreate, principal: Principal = Depends(require(MANAGE))
) -> RunDetail:
    try:
        async with tenant(principal) as db:
            dates = (
                (body.attendance_from, body.attendance_to)
                if body.attendance_from and body.attendance_to
                else None
            )
            run = await _generate(
                db,
                principal,
                section_id=body.section_id,
                title=body.title,
                term_id=body.term_id,
                exams=[(e.exam_id, e.weight) for e in body.exams],
                attendance=dates,
            )
            return await run_detail(db, principal, run)
    except IntegrityError as exc:
        raise ops.conflict(exc, _CONFLICTS) from exc


@router.get("/report-cards/runs/{run_id}", response_model=RunDetail)
async def get_run(run_id: uuid.UUID, principal: Principal = Depends(require())) -> RunDetail:
    async with tenant(principal) as db:
        return await run_detail(db, principal, await _run(db, principal, run_id))


@router.post("/report-cards/runs/{run_id}/send", response_model=RunDetail)
async def send_for_review(
    run_id: uuid.UUID, principal: Principal = Depends(require())
) -> RunDetail:
    """The class teacher (or the office) has finished the remarks."""
    return await _move(principal, run_id, "draft", "in_review", "report_cards.sent_for_review")


@router.post("/report-cards/runs/{run_id}/return", response_model=RunDetail)
async def return_run(
    run_id: uuid.UUID, body: ReasonInput, principal: Principal = Depends(require(PUBLISH))
) -> RunDetail:
    return await _move(
        principal, run_id, "in_review", "draft", "report_cards.returned", reason=body.reason
    )


async def _move(
    p: Principal, run_id: uuid.UUID, frm: str, to: str, action: str, reason: str | None = None
) -> RunDetail:
    async with tenant(p) as db:
        run = await _run(db, p, run_id, lock=True)
        if run.status != frm:
            raise AppError("wrong_step", f"These are {run.status.replace('_', ' ')}.", 409)
        run.status, run.reason = to, reason or run.reason
        await db.flush()
        audit(p, db, action, run.id, reason=reason)
        return await run_detail(db, p, run)


@router.post("/report-cards/runs/{run_id}/publish", response_model=RunDetail)
async def publish_run(
    run_id: uuid.UUID, principal: Principal = Depends(require(PUBLISH))
) -> RunDetail:
    async with tenant(principal) as db:
        run = await _run(db, principal, run_id, lock=True)
        if run.status != "in_review":
            raise AppError("wrong_step", "Send the report cards for review first.", 409)
        if await _outdated(db, await _cards(db, run.id)):
            raise AppError(
                "results_changed",
                "Results changed after these cards were generated. Discard them and generate "
                "new ones.",
                409,
            )
        if run.previous_run_id:
            previous = await db.get(ReportCardRun, run.previous_run_id, with_for_update=True)
            if previous is not None and previous.status == "published":
                previous.status = "superseded"
        run.status = "published"
        run.published_by, run.published_at = principal.user_id, datetime.now(UTC)
        await db.flush()
        await notices.report_cards_published(db, run)
        audit(principal, db, "report_cards.published", run.id, version=run.version)
        return await run_detail(db, principal, run)


@router.post("/report-cards/runs/{run_id}/discard", response_model=RunDetail)
async def discard_run(
    run_id: uuid.UUID, principal: Principal = Depends(require(MANAGE))
) -> RunDetail:
    async with tenant(principal) as db:
        run = await _run(db, principal, run_id, lock=True)
        if run.status not in OPEN:
            raise AppError("wrong_step", "Published report cards can't be discarded.", 409)
        run.status = "discarded"
        await db.flush()
        audit(principal, db, "report_cards.discarded", run.id)
        return await run_detail(db, principal, run)


@router.post("/report-cards/runs/{run_id}/revise", response_model=RunDetail, status_code=201)
async def revise_run(
    run_id: uuid.UUID, body: ReasonInput, principal: Principal = Depends(require(MANAGE))
) -> RunDetail:
    """A corrected version from the results published now. Remarks are carried over. The
    published version stays in place until the new one is published."""
    try:
        async with tenant(principal) as db:
            run = await _run(db, principal, run_id, lock=True)
            if run.status != "published":
                raise AppError("wrong_step", "Only published report cards can be corrected.", 409)
            exams = [
                (e, w)
                for e, w in (
                    await db.execute(
                        select(ReportCardExam.exam_id, ReportCardExam.weight)
                        .where(ReportCardExam.run_id == run.id)
                        .order_by(ReportCardExam.position)
                    )
                ).all()
            ]
            dates = (
                (run.attendance_from, run.attendance_to)
                if run.attendance_from and run.attendance_to
                else None
            )
            new = await _generate(
                db,
                principal,
                section_id=run.section_id,
                title=run.title,
                term_id=run.term_id,
                exams=exams,
                attendance=dates,
                previous=run,
                reason=body.reason,
            )
            return await run_detail(db, principal, new)
    except IntegrityError as exc:
        raise ops.conflict(exc, _CONFLICTS) from exc


@router.put("/report-cards/{card_id}/remarks", response_model=ReportCardRow)
async def save_remarks(
    card_id: uuid.UUID, body: RemarksInput, principal: Principal = Depends(require())
) -> ReportCardRow:
    async with tenant(principal) as db:
        found = await db.get(ReportCard, card_id)
        if found is None:
            raise NotFoundError("That report card doesn't exist.")
        run = await _run(db, principal, found.run_id, lock=True)
        if run.status != "draft" and not (
            run.status == "in_review" and MANAGE in principal.permissions
        ):
            raise AppError("wrong_step", "These remarks can't be changed any more.", 409)
        await db.refresh(found, with_for_update=True)
        if found.revision != body.revision:
            raise AppError(
                "remarks_changed", "Someone else changed these remarks. Reload the page.", 409
            )
        found.teacher_remark = body.teacher_remark or None
        found.achievements = body.achievements or None
        found.improvements = body.improvements or None
        found.revision += 1
        found.remarks_by = principal.user_id
        await db.flush()
        audit(principal, db, "report_card.remarks_saved", run.id, card_id=str(found.id))
        detail = await run_detail(db, principal, run)
        return next(c for c in detail.cards if c.id == found.id)


# ---- cards -------------------------------------------------------------------------------------


async def card_outs(
    db: AsyncSession, run: ReportCardRun, cards: list[ReportCard]
) -> list[ReportCardOut]:
    approver = await academics.user_names(db, [run.published_by])
    layout = CardLayout.model_validate(run.layout)
    return [
        ReportCardOut(
            id=c.id,
            run_id=run.id,
            title=run.title,
            version=run.version,
            status=run.status,
            published_at=run.published_at,
            approved_by_name=approver.get(run.published_by) if run.published_by else None,
            layout=layout,
            data=CardData.model_validate(c.data),
            teacher_remark=c.teacher_remark if layout.show_remarks else None,
            achievements=c.achievements if layout.show_remarks else None,
            improvements=c.improvements if layout.show_remarks else None,
        )
        for c in cards
    ]


async def _readable(
    db: AsyncSession, p: Principal, card_id: uuid.UUID
) -> tuple[ReportCard, ReportCardRun]:
    """Staff: admins and the class teacher, any status. Families: their own, once published
    and not replaced. Everyone else gets 404."""
    missing = NotFoundError("That report card doesn't exist.")
    card = await db.get(ReportCard, card_id)
    if card is None:
        raise missing
    run = await db.get(ReportCardRun, card.run_id)
    assert run is not None
    if MANAGE in p.permissions:
        return card, run
    if TEACH in p.permissions:
        if run.section_id in await academics.class_teacher_of(db, p):
            return card, run
        raise missing
    if run.status != "published":
        raise missing
    if "marks.read.self" in p.permissions:
        allowed = {(await ops.own_student(db, p)).id}
    elif "marks.read.linked_children" in p.permissions:
        allowed = await ops.linked_student_ids(db, p)
    else:
        raise missing
    if card.student_id not in allowed:
        raise missing
    return card, run


async def _pdf(p: Principal, cards: list[ReportCardOut], created: datetime, name: str) -> Response:
    data = await asyncio.to_thread(report_pdf.render, cards, created)
    safe = "".join(c if c.isascii() and (c.isalnum() or c in "-_") else "-" for c in name)
    return Response(
        content=data,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{safe}.pdf"',
            "Cache-Control": "private, no-store",
        },
    )


async def _limit_pdf(p: Principal) -> None:
    if not (await ratelimit.hit("report_pdf", str(p.user_id), 120, 3600)).allowed:
        raise AppError("rate_limited", "Too many downloads. Try again later.", 429)


@router.get("/report-cards/runs/{run_id}/pdf")
async def run_pdf(run_id: uuid.UUID, principal: Principal = Depends(require())) -> Response:
    """The whole class in one document, for printing."""
    await _limit_pdf(principal)
    async with tenant(principal) as db:
        run = await _run(db, principal, run_id)
        cards = await card_outs(db, run, await _cards(db, run.id))
        audit(principal, db, "report_cards.downloaded", run.id, students=len(cards))
        label = run.layout["section_label"]
        created = run.published_at or run.created_at
    return await _pdf(principal, cards, created, f"{run.title}-{label}")


@router.get("/report-cards/{card_id}", response_model=ReportCardOut)
async def get_card(card_id: uuid.UUID, principal: Principal = Depends(require())) -> ReportCardOut:
    async with tenant(principal) as db:
        card, run = await _readable(db, principal, card_id)
        return (await card_outs(db, run, [card]))[0]


@router.get("/report-cards/{card_id}/pdf")
async def card_pdf(card_id: uuid.UUID, principal: Principal = Depends(require())) -> Response:
    await _limit_pdf(principal)
    async with tenant(principal) as db:
        card, run = await _readable(db, principal, card_id)
        cards = await card_outs(db, run, [card])
        created = run.published_at or run.created_at
    return await _pdf(principal, cards, created, f"report-card-{card.data['admission_number']}")


async def published_cards(db: AsyncSession, student: Student) -> list[ReportCardListItem]:
    rows = (
        await db.execute(
            select(ReportCard, ReportCardRun)
            .join(ReportCardRun, ReportCardRun.id == ReportCard.run_id)
            .where(ReportCard.student_id == student.id, ReportCardRun.status == "published")
            .order_by(ReportCardRun.published_at.desc())
        )
    ).all()
    return [
        ReportCardListItem.model_validate(
            {
                "id": c.id,
                "student_id": student.id,
                "title": r.title,
                "version": r.version,
                "academic_year": r.layout["academic_year"],
                "term": r.layout["term"],
                "section_label": r.layout["section_label"],
                "percent": c.data["percent"],
                "grade": c.data["grade"],
                "result": c.data["result"],
                "published_at": r.published_at,
            }
        )
        for c, r in rows
    ]


@router.get("/me/report-cards", response_model=list[ReportCardListItem])
async def my_report_cards(
    principal: Principal = Depends(require("marks.read.self")),
) -> list[ReportCardListItem]:
    async with tenant(principal) as db:
        return await published_cards(db, await ops.own_student(db, principal))


@router.get("/me/children/{student_id}/report-cards", response_model=list[ReportCardListItem])
async def child_report_cards(
    student_id: uuid.UUID, principal: Principal = Depends(require("marks.read.linked_children"))
) -> list[ReportCardListItem]:
    async with tenant(principal) as db:
        return await published_cards(
            db, await ops.require_linked_student(db, principal, student_id)
        )
