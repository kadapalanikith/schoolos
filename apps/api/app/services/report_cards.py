"""Calculation of report cards from published results.

A card stores every figure it shows, so it never changes after it was generated, whatever
happens later to marks, settings, names or the school logo. Rules
(docs/academics/GRADING_AND_REPORT_CARDS.md):
- one exam: the published result is copied as it is;
- several exams: a subject's percentage is the weighted average of its exam percentages, over
  the exams in which it counted; the overall percentage is the weighted average of the exam
  percentages. Grades and pass/fail come from the school's rules at generation.
"""

import base64
import uuid
from collections import Counter, defaultdict
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from app.api.v1.attendance import summarise
from app.core.errors import AppError
from app.models import (
    AcademicSettings,
    AcademicYear,
    AttendanceRecord,
    AttendanceSession,
    Exam,
    ExamResult,
    ResultPublication,
    School,
    Section,
    Term,
)
from app.services import academics, grading, ops


@dataclass(frozen=True)
class Source:
    """An exam on the card, with this section's current publication."""

    exam: Exam
    publication: ResultPublication
    weight: Decimal


async def sources_for(
    db: AsyncSession, section: Section, wanted: list[tuple[uuid.UUID, Decimal]]
) -> list[Source]:
    out = []
    for exam_id, weight in wanted:
        row = (
            await db.execute(
                select(Exam, ResultPublication)
                .join(ResultPublication, ResultPublication.exam_id == Exam.id)
                .where(
                    Exam.id == exam_id,
                    Exam.academic_year_id == section.academic_year_id,
                    ResultPublication.section_id == section.id,
                    ResultPublication.superseded_at.is_(None),
                )
            )
        ).first()
        if row is None:
            raise AppError(
                "results_not_published",
                "Publish this class's results for every chosen exam first.",
                409,
            )
        out.append(Source(row[0], row[1], weight))
    return out


async def layout_for(
    db: AsyncSession, school_id: uuid.UUID, section: Section, term_id: uuid.UUID | None
) -> dict[str, Any]:
    school = await db.get(School, school_id)
    year = await db.get(AcademicYear, section.academic_year_id)
    term = await db.get(Term, term_id) if term_id else None
    await academics.settings_row(db, school_id)
    s = (
        await db.execute(
            select(AcademicSettings)
            .where(AcademicSettings.school_id == school_id)
            .options(undefer(AcademicSettings.logo))
        )
    ).scalar_one()
    assert school is not None and year is not None
    rules = await academics.load_rules(db, school_id, year.id)
    info = (await ops.section_infos(db, {section.id}))[section.id]
    teacher = await academics.member_names(db, [section.class_teacher_membership_id])
    place = [school.address_line1, school.address_line2, school.city, school.state]
    address = ", ".join(p for p in place if p) + (
        f" {school.postal_code}" if school.postal_code else ""
    )
    contact = " · ".join(c for c in (school.contact_phone, school.contact_email) if c)
    return {
        "school_name": school.name,
        "address": address.strip(", ") or None,
        "contact": contact or None,
        "board": school.board,
        "affiliation_number": school.affiliation_number,
        "academic_year": year.name,
        "term": term.name if term else None,
        "section_label": info.label,
        "class_teacher": next(iter(teacher.values()), None),
        "signatory_name": s.signatory_name,
        "signatory_title": s.signatory_title,
        "footer": s.report_footer,
        "accent_color": s.accent_color,
        "logo": (
            f"data:{s.logo_type};base64,{base64.b64encode(s.logo).decode()}" if s.logo else None
        ),
        "show_remarks": s.show_remarks,
        "show_rank": s.show_rank,
        "show_attendance": s.show_attendance,
        "bands": [b.to_json() for b in rules.bands],
        "rules": rules.to_json(),
    }


def _dec(v: Any) -> Decimal | None:
    return None if v is None else Decimal(str(v))


def _txt(v: Decimal | None) -> str | None:
    return None if v is None else str(v)


def combine_subject(
    parts: list[tuple[dict[str, Any] | None, Decimal]], subject_id: str, rules: grading.Rules
) -> tuple[grading.SubjectOutcome, bool]:
    """(outcome, complete) of one subject over several exams. A part is the subject's line in
    a published result, or None if it wasn't part of that exam."""
    present = [(r, w) for r, w in parts if r is not None]
    counted = [(r, w) for r, w in present if r["counted"]]
    percents = [
        (_dec(r["percent"]) if r["status"] == "scored" else Decimal(0), w) for r, w in counted
    ]
    percent = grading.weighted_percent([(p, w) for p, w in percents if p is not None])
    band = grading.band_for(percent, rules.bands_for(subject_id))
    passed: bool | None = None
    if percent is not None:
        if all(r["pass_marks"] is not None for r, _ in counted):
            needed = grading.weighted_percent(
                [
                    (grading.HUNDRED * Decimal(r["pass_marks"]) / Decimal(r["max_marks"]), w)
                    for r, w in counted
                ]
            )
            assert needed is not None
            passed = percent >= needed
        elif band is not None:
            passed = band.is_pass
    complete = all(r["counted"] or r["status"] == "exempt" for r, _ in present)
    status = "scored" if counted else (present[0][0]["status"] if present else "missing")
    return (
        grading.SubjectOutcome(
            subject_id,
            status,
            bool(counted),
            Decimal(0),
            percent,
            band.label if band else None,
            band.description if band else None,
            passed,
        ),
        complete,
    )


async def attendance_summaries(
    db: AsyncSession, students: list[uuid.UUID], start: date, end: date
) -> dict[uuid.UUID, dict[str, Any]]:
    counts: dict[uuid.UUID, Counter[str]] = defaultdict(Counter)
    for student_id, status, n in (
        await db.execute(
            select(AttendanceRecord.student_id, AttendanceRecord.status, func.count())
            .join(AttendanceSession, AttendanceSession.id == AttendanceRecord.session_id)
            .where(
                AttendanceRecord.student_id.in_(students),
                AttendanceSession.session_date.between(start, end),
            )
            .group_by(AttendanceRecord.student_id, AttendanceRecord.status)
        )
    ).all():
        counts[student_id][status] = n
    out = {}
    for i in students:
        s = summarise(counts[i])
        out[i] = {
            "from_date": str(start),
            "to_date": str(end),
            "present": s.present,
            "absent": s.absent,
            "late": s.late,
            "excused": s.excused,
            "percent": s.percent,
        }
    return out


async def build_cards(
    db: AsyncSession,
    school_id: uuid.UUID,
    section: Section,
    sources: list[Source],
    layout: dict[str, Any],
    attendance: tuple[date, date] | None,
) -> list[tuple[uuid.UUID, dict[str, Any]]]:
    """One card per student on the section's register today who has a published result."""
    today = await ops.school_today(db, school_id)
    seats = await academics.roster(db, section.id, today)
    ids = [s.student.id for s in seats]
    # A student who changed section keeps the results published by the earlier section.
    found: dict[tuple[uuid.UUID, uuid.UUID], ExamResult] = {}
    for r in (
        await db.execute(
            select(ExamResult)
            .join(ResultPublication, ResultPublication.id == ExamResult.publication_id)
            .where(
                ExamResult.student_id.in_(ids),
                ExamResult.exam_id.in_([s.exam.id for s in sources]),
                ResultPublication.superseded_at.is_(None),
            )
            .order_by(ResultPublication.published_at)
        )
    ).scalars():
        found[(r.student_id, r.exam_id)] = r
    summaries = (
        await attendance_summaries(db, ids, *attendance)
        if attendance and layout["show_attendance"]
        else {}
    )
    rules = grading.rules_from_json(layout["rules"])
    cards: list[tuple[uuid.UUID, dict[str, Any], bool]] = []
    for seat in seats:
        st = seat.student
        results = [found.get((st.id, s.exam.id)) for s in sources]
        if not any(results):
            continue
        figures, complete = _figures(sources, results, rules)
        cards.append(
            (
                st.id,
                {
                    "student_name": st.full_name,
                    "admission_number": st.admission_number,
                    "roll_number": seat.roll_number,
                    "date_of_birth": str(st.date_of_birth) if st.date_of_birth else None,
                    "attendance": summaries.get(st.id),
                    "sources": [str(r.publication_id) for r in results if r],
                    **figures,
                },
                complete,
            )
        )
    if rules.show_rank and len(sources) > 1:
        ranks = grading.ranks(
            {str(i): Decimal(c["percent"]) for i, c, done in cards if done and c["percent"]}
        )
        for i, c, _ in cards:
            c["rank"] = ranks.get(str(i))
    return [(i, c) for i, c, _ in cards]


def _figures(
    sources: list[Source], results: list[ExamResult | None], rules: grading.Rules
) -> tuple[dict[str, Any], bool]:
    lines = [{s["subject_id"]: s for s in r.subjects} if r else {} for r in results]
    names = {i: s["subject_name"] for by_id in lines for i, s in by_id.items()}
    single = results[0] if len(sources) == 1 else None
    subjects = []
    outcomes = []
    complete = all(r is not None for r in results)
    for subject_id in sorted(names, key=lambda i: names[i]):
        parts = [(by_id.get(subject_id), s.weight) for by_id, s in zip(lines, sources, strict=True)]
        if single:
            line = lines[0][subject_id]
            percent, grade = _dec(line["percent"]), line["grade"]
            description, passed = line["grade_description"], line["passed"]
        else:
            o, done = combine_subject(parts, subject_id, rules)
            outcomes.append(o)
            complete = complete and done
            percent, grade, description, passed = o.percent, o.grade, o.grade_description, o.passed
        subjects.append(
            {
                "subject_id": subject_id,
                "subject_name": names[subject_id],
                "exams": [
                    {
                        "status": r["status"],
                        "marks": r["marks"],
                        "max_marks": r["max_marks"],
                        "grade": r["grade"],
                    }
                    if r
                    else {"status": "missing", "marks": None, "max_marks": "0", "grade": None}
                    for r, _ in parts
                ],
                "percent": _txt(percent),
                "grade": grade,
                "grade_description": description,
                "passed": passed,
            }
        )
    have = [r for r in results if r]
    if single:
        percent, grade, result, rank = single.percent, single.grade, single.result, single.rank
    else:
        percent = grading.weighted_percent(
            [
                (r.percent, s.weight)
                for r, s in zip(results, sources, strict=True)
                if r and r.percent is not None
            ]
        )
        band = grading.band_for(percent, rules.bands)
        grade, rank = band.label if band else None, None
        result = grading.decide(outcomes, percent, complete, rules)
    return (
        {
            "exams": [
                {
                    "name": s.exam.name,
                    "weight": str(s.weight),
                    "obtained": str(r.obtained if r else 0),
                    "maximum": str(r.maximum if r else 0),
                    "percent": _txt(r.percent) if r else None,
                }
                for r, s in zip(results, sources, strict=True)
            ],
            "subjects": subjects,
            "obtained": str(sum((r.obtained for r in have), Decimal(0))),
            "maximum": str(sum((r.maximum for r in have), Decimal(0))),
            "percent": _txt(percent),
            "grade": grade,
            "result": result,
            "rank": rank,
        },
        complete,
    )
