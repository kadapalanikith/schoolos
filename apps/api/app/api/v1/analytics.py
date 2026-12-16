"""Academic analytics, calculated on request from real records.

Exam figures use *published* results only (the current version), so a number here never reveals
marks that aren't out yet. What a caller sees follows their role:
- admins: the whole school;
- teachers: figures of the subjects they teach; overall results and names of students who need
  support only for the class they're class teacher of;
- students and guardians: the student's own record, without averages, ranks or any other
  figure that would tell something about classmates.
"""

import uuid
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import UTC, datetime
from decimal import Decimal

from fastapi import APIRouter, Depends
from sqlalchemy import select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.assignments import _visible_stmt as visible_assignments
from app.api.v1.assignments import assignment_outs, student_assignments
from app.api.v1.marks import pending_registers
from app.api.v1.school import tenant
from app.auth.principal import Principal, require
from app.core.errors import ForbiddenError, NotFoundError
from app.models import Assignment, Exam, ExamResult, ResultPublication, Section, Student, Term
from app.schemas.academics import (
    AssignmentCompletion,
    ExamAnalytics,
    ExamHistoryItem,
    FeedbackItem,
    GradeCount,
    SectionStats,
    StudentProgress,
    SubjectStats,
    SubjectTrend,
    SupportRow,
    TeacherAnalytics,
    TrendPoint,
)
from app.services import academics, grading, ops

router = APIRouter(tags=["academic analytics"])
ADMIN = "exams.manage"
TEACH = "marks.enter"


def mean(values: Iterable[Decimal]) -> Decimal | None:
    rows = list(values)
    return grading.round2(sum(rows, Decimal(0)) / len(rows)) if rows else None


def grade_counts(grades: Iterable[str | None], bands: list[grading.Band]) -> list[GradeCount]:
    """In the order of the school's own scheme, including grades nobody got."""
    counts = Counter(g for g in grades if g)
    labels = [b.label for b in bands] + sorted(set(counts) - {b.label for b in bands})
    return [GradeCount(grade=g, students=counts[g]) for g in labels]


async def _scope(
    db: AsyncSession, p: Principal
) -> tuple[set[uuid.UUID] | None, set[academics.Pair]]:
    """(sections with full results, subjects taught). None = every section."""
    if ADMIN in p.permissions:
        return None, set()
    if TEACH in p.permissions:
        return await academics.class_teacher_of(db, p), await academics.teaching_pairs(db, p)
    raise ForbiddenError


async def _published(
    db: AsyncSession, exams: Iterable[uuid.UUID]
) -> list[tuple[ExamResult, ResultPublication, str]]:
    rows = await db.execute(
        select(ExamResult, ResultPublication, Student.full_name)
        .join(ResultPublication, ResultPublication.id == ExamResult.publication_id)
        .join(Student, Student.id == ExamResult.student_id)
        .where(ExamResult.exam_id.in_(set(exams)), ResultPublication.superseded_at.is_(None))
        .order_by(Student.full_name)
    )
    return [(r, p, n) for r, p, n in rows.all()]


@router.get("/analytics/exams/{exam_id}", response_model=ExamAnalytics)
async def exam_analytics(
    exam_id: uuid.UUID, principal: Principal = Depends(require())
) -> ExamAnalytics:
    async with tenant(principal) as db:
        full, pairs = await _scope(db, principal)
        exam = await db.get(Exam, exam_id)
        if exam is None or (full is not None and exam.status != "published"):
            raise NotFoundError("That exam doesn't exist.")
        rows = await _published(db, [exam.id])
        settings = await academics.settings_row(db, principal.school_id)
        infos = await ops.section_infos(db, {r.section_id for r, _, _ in rows})
        by_section: dict[uuid.UUID, list[tuple[ExamResult, ResultPublication, str]]] = defaultdict(
            list
        )
        for row in rows:
            by_section[row[0].section_id].append(row)

        sections: list[SectionStats] = []
        subjects: list[SubjectStats] = []
        support: list[SupportRow] = []
        for info in ops.sorted_sections(infos):
            members = by_section[info.id]
            rules = grading.rules_from_json(members[0][1].rules)
            sees_all = full is None or info.id in full
            if sees_all:
                results = [r for r, _, _ in members]
                sections.append(
                    SectionStats(
                        section_id=info.id,
                        section_label=info.label,
                        students=len(results),
                        average_percent=mean(r.percent for r in results if r.percent is not None),
                        passed=sum(r.result == "pass" for r in results),
                        failed=sum(r.result == "fail" for r in results),
                        undecided=sum(r.result is None for r in results),
                        grades=grade_counts((r.grade for r in results), rules.bands),
                    )
                )
                for r, _, name in members:
                    failed = [s["subject_name"] for s in r.subjects if s["passed"] is False]
                    low = (
                        settings.support_below_percent is not None
                        and r.percent is not None
                        and r.percent < settings.support_below_percent
                    )
                    if failed or low:
                        support.append(
                            SupportRow(
                                student_id=r.student_id,
                                student_name=name,
                                section_label=info.label,
                                percent=r.percent,
                                failed_subjects=failed,
                            )
                        )
            lines = defaultdict(list)
            for r, _, _ in members:
                for s in r.subjects:
                    lines[(s["subject_name"], s["subject_id"])].append(s)
            for (name, subject_id), items in sorted(lines.items()):
                if not sees_all and (info.id, uuid.UUID(subject_id)) not in pairs:
                    continue
                percents = [Decimal(s["percent"]) for s in items if s["percent"] is not None]
                statuses = Counter(s["status"] for s in items)
                subjects.append(
                    SubjectStats(
                        section_id=info.id,
                        section_label=info.label,
                        subject_id=uuid.UUID(subject_id),
                        subject_name=name,
                        scored=statuses["scored"],
                        absent=statuses["absent"],
                        exempt=statuses["exempt"],
                        average_percent=mean(percents),
                        highest_percent=max(percents, default=None),
                        lowest_percent=min(percents, default=None),
                        passed=sum(s["passed"] is True for s in items),
                        failed=sum(s["passed"] is False for s in items),
                        grades=grade_counts(
                            (s["grade"] for s in items), rules.bands_for(subject_id)
                        ),
                    )
                )
        support.sort(key=lambda s: (s.percent is None, s.percent or 0, s.student_name))
        taught = {s for s, _ in pairs}
        return ExamAnalytics(
            exam_id=exam.id,
            exam_name=exam.name,
            sections=sections,
            subjects=subjects,
            support=support,
            support_below_percent=settings.support_below_percent,
            publication=await academics.section_status(
                db, exam.id, None if full is None else full | taught
            ),
        )


@router.get("/analytics/exams", response_model=list[TrendPoint])
async def exam_trend(
    class_id: uuid.UUID | None = None,
    academic_year_id: uuid.UUID | None = None,
    principal: Principal = Depends(require()),
) -> list[TrendPoint]:
    """Every exam of the year with published results, class by class, in date order."""
    async with tenant(principal) as db:
        full, _ = await _scope(db, principal)
        year = await ops.resolve_year(db, academic_year_id, required=False)
        if year is None:
            return []
        exams = {
            e.id: (e, t)
            for e, t in (
                await db.execute(
                    select(Exam, Term.name)
                    .outerjoin(Term, Term.id == Exam.term_id)
                    .where(Exam.academic_year_id == year.id, Exam.status == "published")
                )
            ).all()
        }
        groups: dict[tuple[uuid.UUID, uuid.UUID], list[ExamResult]] = defaultdict(list)
        for r, _, _ in await _published(db, exams):
            if full is None or r.section_id in full:
                groups[(r.exam_id, r.section_id)].append(r)
        infos = await ops.section_infos(db, {s for _, s in groups})
        order = {i.id: n for n, i in enumerate(ops.sorted_sections(infos))}
        out = []
        for (exam_id, section_id), results in groups.items():
            if class_id and infos[section_id].class_id != class_id:
                continue
            e, term = exams[exam_id]
            out.append(
                TrendPoint(
                    exam_id=e.id,
                    exam_name=e.name,
                    term_name=term,
                    starts_on=e.starts_on,
                    section_id=section_id,
                    section_label=infos[section_id].label,
                    students=len(results),
                    average_percent=mean(r.percent for r in results if r.percent is not None),
                    passed=sum(r.result == "pass" for r in results),
                    failed=sum(r.result == "fail" for r in results),
                )
            )
        return sorted(out, key=lambda t: (order[t.section_id], t.starts_on, t.exam_name))


@router.get("/analytics/teacher", response_model=TeacherAnalytics)
async def teacher_analytics(
    principal: Principal = Depends(require(TEACH)),
) -> TeacherAnalytics:
    async with tenant(principal) as db:
        pairs = await academics.teaching_pairs(db, principal)
        year = await ops.active_year_id(db)
        rows: list[Assignment] = []
        if pairs and year:
            rows = list(
                (
                    await db.execute(
                        select(Assignment)
                        .where(
                            Assignment.academic_year_id == year,
                            Assignment.status != "draft",
                            tuple_(Assignment.section_id, Assignment.subject_id).in_(pairs),
                        )
                        .order_by(Assignment.due_at.desc())
                        .limit(100)
                    )
                ).scalars()
            )
        work = await assignment_outs(db, principal, rows, can_manage=True)
        return TeacherAnalytics(
            pending_marks=await pending_registers(db, principal),
            to_review=sum(a.stats.to_review for a in work),
            assignments=[
                AssignmentCompletion(
                    assignment_id=a.id,
                    title=a.title,
                    section_label=a.section_label,
                    subject_name=a.subject_name,
                    due_at=a.due_at,
                    students=a.stats.students,
                    submitted=a.stats.submitted,
                    reviewed=a.stats.reviewed,
                )
                for a in work[:12]
            ],
        )


async def build_progress(
    db: AsyncSession, p: Principal, student: Student, *, guardian: bool
) -> StudentProgress:
    results = await academics.result_outs(
        db, await academics.current_results(db, student_id=student.id)
    )
    starts = {
        i: d
        for i, d in (
            await db.execute(
                select(Exam.id, Exam.starts_on).where(Exam.id.in_({r.exam_id for r in results}))
            )
        ).all()
    }
    results.sort(key=lambda r: (starts[r.exam_id], r.exam_name))
    trends: dict[uuid.UUID, SubjectTrend] = {}
    for r in results:
        for s in r.subjects:
            trend = trends.setdefault(
                s.subject_id,
                SubjectTrend(subject_id=s.subject_id, subject_name=s.subject_name, points=[]),
            )
            trend.points.append(
                ExamHistoryItem(
                    exam_id=r.exam_id,
                    exam_name=r.exam_name,
                    term_name=r.term_name,
                    academic_year_name=r.academic_year_name,
                    starts_on=starts[r.exam_id],
                    percent=s.percent,
                    grade=s.grade,
                    result=None if s.passed is None else ("pass" if s.passed else "fail"),
                )
            )
    year = await ops.active_year_id(db)
    today = await ops.school_today(db, p.school_id)
    stmt = visible_assignments(student.id, today).where(Assignment.academic_year_id == year)
    rows = list((await db.execute(stmt.limit(300))).scalars())
    work = await student_assignments(db, p, student.id, rows, guardian=guardian)
    now = datetime.now(UTC)
    enrollment = await ops.active_enrollment(db, student.id, year)
    infos = await ops.section_infos(db, {enrollment.section_id}) if enrollment else {}
    return StudentProgress(
        student_id=student.id,
        student_name=student.full_name,
        section_label=next((i.label for i in infos.values()), None),
        exams=[
            ExamHistoryItem(
                exam_id=r.exam_id,
                exam_name=r.exam_name,
                term_name=r.term_name,
                academic_year_name=r.academic_year_name,
                starts_on=starts[r.exam_id],
                percent=r.percent,
                grade=r.grade,
                result=r.result,
            )
            for r in results
        ],
        subjects=sorted(trends.values(), key=lambda t: t.subject_name),
        assignments_set=len(work),
        assignments_submitted=sum(a.work.status in ("submitted", "reviewed") for a in work),
        assignments_overdue=sum(a.overdue and a.due_at < now for a in work),
        feedback=[
            FeedbackItem(
                assignment_id=a.id,
                title=a.title,
                subject_name=a.subject_name,
                marks=a.work.marks,
                max_marks=a.max_marks,
                feedback=a.work.feedback,
                reviewed_at=a.work.reviewed_at,
            )
            for a in work
            if a.work.reviewed_at and (a.work.feedback or a.work.marks is not None)
        ][:20],
    )


@router.get("/me/progress", response_model=StudentProgress)
async def my_progress(
    principal: Principal = Depends(require("marks.read.self")),
) -> StudentProgress:
    async with tenant(principal) as db:
        me = await ops.own_student(db, principal)
        return await build_progress(db, principal, me, guardian=False)


@router.get("/me/children/{student_id}/progress", response_model=StudentProgress)
async def child_progress(
    student_id: uuid.UUID, principal: Principal = Depends(require("marks.read.linked_children"))
) -> StudentProgress:
    async with tenant(principal) as db:
        child = await ops.require_linked_student(db, principal, student_id)
        return await build_progress(db, principal, child, guardian=True)


@router.get("/analytics/students/{student_id}", response_model=StudentProgress)
async def student_progress(
    student_id: uuid.UUID, principal: Principal = Depends(require())
) -> StudentProgress:
    """For admins, and the class teacher of the student's current class."""
    async with tenant(principal) as db:
        full, _ = await _scope(db, principal)
        student = await db.get(Student, student_id)
        if student is None:
            raise NotFoundError("That student doesn't exist.")
        if full is not None:
            own = set(
                (
                    await db.execute(
                        select(Section.id).where(
                            Section.id.in_(full),
                            Section.academic_year_id == await ops.active_year_id(db),
                        )
                    )
                ).scalars()
            )
            if not await ops.student_in_sections(db, student.id, own):
                raise NotFoundError("That student doesn't exist.")
        return await build_progress(db, principal, student, guardian=False)
