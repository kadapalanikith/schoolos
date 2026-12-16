"""Shared M3 rules: academic settings, who may act on which subject, exam rosters, and the one
place where published results are calculated.

Authorization on top of each endpoint's permission:
- a teacher acts on the (section, subject) pairs of their *active* teaching assignments. Being
  class teacher gives access to the section's published results and report cards, not to the
  marks registers of colleagues;
- school admins see everything in their school and approve, but don't enter marks;
- students and guardians only ever reach published results of the student concerned.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import func, or_, select, text
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.principal import Principal
from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.models import (
    AcademicSettings,
    AcademicYear,
    Enrollment,
    Exam,
    ExamMark,
    ExamPaper,
    ExamResult,
    ExamSitting,
    ExamType,
    GradingScheme,
    Membership,
    ResultPublication,
    Section,
    Student,
    Subject,
    TeachingAssignment,
    Term,
    User,
)
from app.schemas.academics import ResultOut, SectionResultStatus, SubjectResult
from app.services import grading, ops

Pair = tuple[uuid.UUID, uuid.UUID]  # (section, subject)


async def settings_row(db: AsyncSession, school_id: uuid.UUID) -> AcademicSettings:
    await db.execute(
        text("INSERT INTO academic_settings (school_id) VALUES (:s) ON CONFLICT DO NOTHING"),
        {"s": str(school_id)},
    )
    return (
        await db.execute(select(AcademicSettings).where(AcademicSettings.school_id == school_id))
    ).scalar_one()


async def load_rules(db: AsyncSession, school_id: uuid.UUID, year_id: uuid.UUID) -> grading.Rules:
    """The rules in force now. Callers store them with whatever they calculate."""
    s = await settings_row(db, school_id)
    schemes = (
        await db.execute(
            select(GradingScheme).where(
                GradingScheme.academic_year_id == year_id, GradingScheme.status == "active"
            )
        )
    ).scalars()
    whole_year: list[grading.Band] = []
    by_subject: dict[str, list[grading.Band]] = {}
    for g in schemes:
        bands = grading.bands_from_json(g.bands)
        if g.subject_id is None:
            whole_year = bands
        else:
            by_subject[str(g.subject_id)] = bands
    return grading.Rules(
        result_rule=s.result_rule,
        overall_pass_percent=s.overall_pass_percent,
        absent_counts_as_zero=s.absent_counts_as_zero,
        show_rank=s.show_rank,
        bands=whole_year,
        subject_bands=by_subject,
    )


# ---- labels ------------------------------------------------------------------------------------


async def user_names(db: AsyncSession, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    clean = {i for i in ids if i}
    if not clean:
        return {}
    rows = await db.execute(select(User.id, User.full_name).where(User.id.in_(clean)))
    return {i: n for i, n in rows.all()}


async def member_names(db: AsyncSession, ids: Iterable[uuid.UUID | None]) -> dict[uuid.UUID, str]:
    clean = {i for i in ids if i}
    if not clean:
        return {}
    rows = await db.execute(
        select(Membership.id, User.full_name)
        .join(User, User.id == Membership.user_id)
        .where(Membership.id.in_(clean))
    )
    return {i: n for i, n in rows.all()}


async def subject_names(db: AsyncSession, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, str]:
    clean = set(ids)
    if not clean:
        return {}
    rows = await db.execute(select(Subject.id, Subject.name).where(Subject.id.in_(clean)))
    return {i: n for i, n in rows.all()}


async def subject_teachers(
    db: AsyncSession, sections: Iterable[uuid.UUID]
) -> dict[Pair, tuple[uuid.UUID, str]]:
    """The active teacher (membership id, name) of each section and subject."""
    clean = set(sections)
    if not clean:
        return {}
    rows = await db.execute(
        select(
            TeachingAssignment.section_id,
            TeachingAssignment.subject_id,
            Membership.id,
            User.full_name,
        )
        .join(Membership, Membership.id == TeachingAssignment.teacher_membership_id)
        .join(User, User.id == Membership.user_id)
        .where(TeachingAssignment.section_id.in_(clean), TeachingAssignment.status == "active")
    )
    return {(s, sub): (m, n) for s, sub, m, n in rows.all()}


# ---- who may do what ---------------------------------------------------------------------------


def is_admin(principal: Principal) -> bool:
    return "exams.manage" in principal.permissions


def member_id(principal: Principal) -> uuid.UUID:
    if principal.membership is None:
        raise ForbiddenError
    return principal.membership.id


async def teaching_pairs(db: AsyncSession, principal: Principal) -> set[Pair]:
    rows = await db.execute(
        select(TeachingAssignment.section_id, TeachingAssignment.subject_id).where(
            TeachingAssignment.teacher_membership_id == member_id(principal),
            TeachingAssignment.status == "active",
        )
    )
    return {(s, sub) for s, sub in rows.all()}


async def class_teacher_of(db: AsyncSession, principal: Principal) -> set[uuid.UUID]:
    """Sections the caller is class teacher of, in any year (history stays reachable)."""
    return set(
        (
            await db.execute(
                select(Section.id).where(
                    Section.class_teacher_membership_id == member_id(principal)
                )
            )
        ).scalars()
    )


async def open_year(db: AsyncSession, year_id: uuid.UUID) -> AcademicYear:
    y = await db.get(AcademicYear, year_id)
    if y is None:
        raise NotFoundError("That academic year doesn't exist.")
    if y.status == "closed":
        raise AppError("year_closed", "A closed academic year can't be changed.", 409)
    return y


# ---- exam rosters ------------------------------------------------------------------------------


@dataclass(frozen=True)
class Seat:
    student: Student
    roll_number: int | None


async def roster(db: AsyncSession, section_id: uuid.UUID, on: date) -> list[Seat]:
    """Students on the section's register on a date (same rule as attendance)."""
    rows = (
        await db.execute(
            select(Student, Enrollment.roll_number)
            .join(Enrollment, Enrollment.student_id == Student.id)
            .where(
                Enrollment.section_id == section_id,
                Enrollment.enrolled_on <= on,
                or_(Enrollment.ended_on.is_(None), Enrollment.ended_on > on),
            )
            .order_by(Enrollment.roll_number.asc().nulls_last(), func.lower(Student.full_name))
        )
    ).all()
    seen: dict[uuid.UUID, Seat] = {}
    for s, roll in rows:
        seen.setdefault(s.id, Seat(s, roll))
    return list(seen.values())


async def sitting_roster(db: AsyncSession, sitting: ExamSitting, today: date) -> list[Seat]:
    """Who the register is for: the section on the day of the paper (today if it has no date),
    plus anyone a mark is already recorded for."""
    seats = await roster(db, sitting.section_id, sitting.held_on or today)
    known = {s.student.id for s in seats}
    extra = (
        await db.execute(
            select(Student)
            .join(ExamMark, ExamMark.student_id == Student.id)
            .where(ExamMark.sitting_id == sitting.id, Student.id.not_in(known))
            .order_by(func.lower(Student.full_name))
        )
    ).scalars()
    return seats + [Seat(s, None) for s in extra]


# ---- results -----------------------------------------------------------------------------------


@dataclass(frozen=True)
class Calculated:
    student_id: uuid.UUID
    subjects: list[dict[str, Any]]
    outcome: grading.Outcome
    rank: int | None


def _text(v: Decimal | None) -> str | None:
    return None if v is None else str(v)


async def calculate_results(
    db: AsyncSession,
    sittings: list[tuple[ExamSitting, ExamPaper]],
    rules: grading.Rules,
    today: date,
) -> list[Calculated]:
    """Results of one section from its registers. Subjects are in alphabetical order."""
    subjects = await subject_names(db, (p.subject_id for _, p in sittings))
    ordered = sorted(sittings, key=lambda sp: subjects[sp[1].subject_id])
    students: dict[uuid.UUID, None] = {}
    marks: dict[tuple[uuid.UUID, uuid.UUID], ExamMark] = {}
    m: ExamMark | None
    for sitting, _ in ordered:
        for seat in await sitting_roster(db, sitting, today):
            students.setdefault(seat.student.id)
    for found in (
        await db.execute(
            select(ExamMark).where(ExamMark.sitting_id.in_([s.id for s, _ in ordered]))
        )
    ).scalars():
        marks[(found.sitting_id, found.student_id)] = found

    drafts: list[tuple[uuid.UUID, list[dict[str, Any]], grading.Outcome]] = []
    for student_id in students:
        inputs = []
        for sitting, paper in ordered:
            m = marks.get((sitting.id, student_id))
            inputs.append(
                grading.SubjectInput(
                    str(paper.subject_id),
                    paper.max_marks,
                    paper.pass_marks,
                    m.status if m else "missing",
                    m.marks if m else None,
                )
            )
        outcome = grading.student_outcome(inputs, rules)
        rows = []
        for (sitting, paper), o in zip(ordered, outcome.subjects, strict=True):
            m = marks.get((sitting.id, student_id))
            rows.append(
                {
                    "subject_id": str(paper.subject_id),
                    "subject_name": subjects[paper.subject_id],
                    "max_marks": str(paper.max_marks),
                    "pass_marks": _text(paper.pass_marks),
                    "status": o.status,
                    "marks": _text(m.marks) if m else None,
                    "percent": _text(o.percent),
                    "grade": o.grade,
                    "grade_description": o.grade_description,
                    "passed": o.passed,
                    "counted": o.counted,
                    "remark": m.remark if m else None,
                }
            )
        drafts.append((student_id, rows, outcome))
    ranks: dict[str, int] = {}
    if rules.show_rank:
        # Only students with a complete result are ranked, so nobody is compared unfairly.
        ranks = grading.ranks(
            {str(i): o.percent for i, _, o in drafts if o.complete and o.percent is not None}
        )
    return [Calculated(i, rows, o, ranks.get(str(i))) for i, rows, o in drafts]


async def section_status(
    db: AsyncSession, exam_id: uuid.UUID, only: set[uuid.UUID] | None = None
) -> list[SectionResultStatus]:
    rows = (
        await db.execute(
            select(ExamSitting.section_id, ExamSitting.marks_status, func.count())
            .where(ExamSitting.exam_id == exam_id, ExamSitting.status == "active")
            .group_by(ExamSitting.section_id, ExamSitting.marks_status)
        )
    ).all()
    counts: dict[uuid.UUID, dict[str, int]] = defaultdict(dict)
    for section_id, status, n in rows:
        if only is None or section_id in only:
            counts[section_id][status] = n
    current = {
        p.section_id: p
        for p in (
            await db.execute(
                select(ResultPublication).where(
                    ResultPublication.exam_id == exam_id, ResultPublication.superseded_at.is_(None)
                )
            )
        ).scalars()
    }
    infos = await ops.section_infos(db, set(counts))
    out = []
    for info in ops.sorted_sections(infos):
        c = counts[info.id]
        total = sum(c.values())
        settled = c.get("approved", 0) + c.get("published", 0)
        pub = current.get(info.id)
        out.append(
            SectionResultStatus(
                section_id=info.id,
                section_label=info.label,
                registers=total,
                approved=settled,
                published_version=pub.version if pub else None,
                published_at=pub.published_at if pub else None,
                ready=settled == total and (pub is None or c.get("approved", 0) > 0),
            )
        )
    return out


async def result_outs(
    db: AsyncSession, rows: list[tuple[ExamResult, ResultPublication]]
) -> list[ResultOut]:
    if not rows:
        return []
    exams = {
        e.id: (e, t, term, y)
        for e, t, term, y in (
            await db.execute(
                select(Exam, ExamType, Term, AcademicYear)
                .join(ExamType, ExamType.id == Exam.exam_type_id)
                .join(AcademicYear, AcademicYear.id == Exam.academic_year_id)
                .outerjoin(Term, Term.id == Exam.term_id)
                .where(Exam.id.in_({r.exam_id for r, _ in rows}))
            )
        ).all()
    }
    infos = await ops.section_infos(db, {r.section_id for r, _ in rows})
    names = dict(
        (
            await db.execute(
                select(Student.id, Student.full_name).where(
                    Student.id.in_({r.student_id for r, _ in rows})
                )
            )
        ).all()
    )
    out = []
    for r, p in rows:
        e, t, term, y = exams[r.exam_id]
        out.append(
            ResultOut(
                id=r.id,
                exam_id=e.id,
                exam_name=e.name,
                exam_type_name=t.name,
                academic_year_name=y.name,
                term_name=term.name if term else None,
                section_label=infos[r.section_id].label,
                student_id=r.student_id,
                student_name=names[r.student_id],
                version=p.version,
                published_at=p.published_at,
                superseded=p.superseded_at is not None,
                subjects=[SubjectResult.model_validate(s) for s in r.subjects],
                obtained=r.obtained,
                maximum=r.maximum,
                percent=r.percent,
                grade=r.grade,
                result=r.result,
                rank=r.rank,
            )
        )
    return out


async def current_results(
    db: AsyncSession, *, student_id: uuid.UUID
) -> list[tuple[ExamResult, ResultPublication]]:
    """A student's published results, newest exam first. The only query behind every student
    and guardian view: a superseded, withdrawn or never published result can't be in it."""
    rows = await db.execute(
        select(ExamResult, ResultPublication)
        .join(ResultPublication, ResultPublication.id == ExamResult.publication_id)
        .join(Exam, Exam.id == ExamResult.exam_id)
        .where(
            ExamResult.student_id == student_id,
            ResultPublication.superseded_at.is_(None),
            Exam.status == "published",
        )
        .order_by(Exam.starts_on.desc(), Exam.name)
    )
    return [(r, p) for r, p in rows.all()]
