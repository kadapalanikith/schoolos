"""M5 Institutional Intelligence & Analytics computation service.

Every metric is computed from real, tenant-isolated database tables (never invented counters).
All financial figures derive strictly from authoritative `fee_ledger_entries`, `fee_invoices`,
`fee_payments`, `fee_refunds`, and `fee_reconciliations`. All academic metrics use published
results only and respect the school's grading & ranking policy.
"""

import uuid
from collections import Counter, defaultdict
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import Literal

from sqlalchemy import false, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.fees_reports import _billed_by_month, _collected_by_month, _counts, _day_totals
from app.models import (
    AcademicSettings,
    Announcement,
    AnnouncementRecipient,
    Assignment,
    AttendanceRecord,
    AttendanceSession,
    BackgroundJob,
    Enrollment,
    Exam,
    ExamMark,
    ExamPaper,
    ExamResult,
    FeeAdjustment,
    FeeConcession,
    FeeInvoice,
    FeeInvoiceLine,
    FeeLedgerEntry,
    FeeRefund,
    GuardianLink,
    LeaveRequest,
    Membership,
    ResultPublication,
    SchoolClass,
    Section,
    Student,
    StudentStatusEvent,
    Submission,
)
from app.schemas.intelligence import (
    AcademicIntelligence,
    AdminIntelligence,
    AdminTaskSummary,
    AttendanceAcademicBand,
    CategoryBilledItem,
    ClassBalanceItem,
    ClassDistributionItem,
    ClassTrendItem,
    ExamComparisonItem,
    FinanceIntelligence,
    GradeDistributionItem,
    InsightsResponse,
    MethodCollectionItem,
    MonthlyFinanceTrend,
    OperationalInsight,
    PeriodComparison,
    ReconciliationSummary,
    SubjectPerformanceItem,
)
from app.services import grading, ledger, ops


def _pct(num: int | Decimal, den: int | Decimal) -> Decimal | None:
    if not den:
        return None
    return grading.round2((Decimal(num) * Decimal(100)) / Decimal(den))


def _mean(vals: list[Decimal]) -> Decimal | None:
    if not vals:
        return None
    return grading.round2(sum(vals, Decimal(0)) / Decimal(len(vals)))


def _period_window(
    today: date,
    period: Literal["daily", "weekly", "monthly"],
    date_from: date | None,
    date_to: date | None,
) -> tuple[date, date, date, date]:
    end = date_to or today
    if date_from is not None:
        start = min(date_from, end)
    elif period == "daily":
        start = end
    elif period == "weekly":
        start = end - timedelta(days=6)
    else:
        start = end - timedelta(days=29)
    span = (end - start).days + 1
    prev_end = start - timedelta(days=1)
    prev_start = prev_end - timedelta(days=span - 1)
    return start, end, prev_start, prev_end


async def _attendance_rate(
    db: AsyncSession,
    start: date,
    end: date,
    section_ids: set[uuid.UUID] | None = None,
) -> tuple[int, int, Decimal | None]:
    stmt = (
        select(
            func.count(AttendanceRecord.id),
            func.count(AttendanceRecord.id).filter(
                AttendanceRecord.status.in_(("present", "late"))
            ),
        )
        .join(AttendanceSession, AttendanceSession.id == AttendanceRecord.session_id)
        .where(AttendanceSession.session_date.between(start, end))
    )
    if section_ids is not None:
        if not section_ids:
            return 0, 0, None
        stmt = stmt.where(AttendanceSession.section_id.in_(section_ids))
    total, attended = (await db.execute(stmt)).one()
    return int(total), int(attended), _pct(int(attended), int(total))


async def _filter_sections(
    db: AsyncSession,
    year_id: uuid.UUID | None,
    class_id: uuid.UUID | None,
    section_id: uuid.UUID | None,
) -> set[uuid.UUID] | None:
    if not class_id and not section_id:
        return None
    stmt = select(Section.id)
    if year_id:
        stmt = stmt.where(Section.academic_year_id == year_id)
    if class_id:
        stmt = stmt.where(Section.class_id == class_id)
    if section_id:
        stmt = stmt.where(Section.id == section_id)
    return set((await db.execute(stmt)).scalars())


async def build_admin_intelligence(
    db: AsyncSession,
    school_id: uuid.UUID,
    *,
    academic_year_id: uuid.UUID | None = None,
    class_id: uuid.UUID | None = None,
    section_id: uuid.UUID | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    period: Literal["daily", "weekly", "monthly"] = "monthly",
) -> AdminIntelligence:
    today = await ops.school_today(db, school_id)
    start, end, prev_start, prev_end = _period_window(today, period, date_from, date_to)
    year = await ops.resolve_year(db, academic_year_id, required=False)
    year_id = year.id if year else None
    scoped_sections = await _filter_sections(db, year_id, class_id, section_id)

    total_students = int((await db.execute(select(func.count(Student.id)))).scalar_one())
    enr_stmt = (
        select(func.count(Enrollment.student_id.distinct()))
        .join(Student, Student.id == Enrollment.student_id)
        .where(Enrollment.status == "active", Student.status == "active")
    )
    if year_id:
        enr_stmt = enr_stmt.where(Enrollment.academic_year_id == year_id)
    if scoped_sections is not None:
        enr_stmt = (
            enr_stmt.where(Enrollment.section_id.in_(scoped_sections))
            if scoped_sections
            else enr_stmt.where(false())
        )
    active_enrollments = int((await db.execute(enr_stmt)).scalar_one())

    new_admissions = int(
        (
            await db.execute(
                select(func.count(Student.id)).where(
                    func.date(Student.created_at).between(start, end)
                )
            )
        ).scalar_one()
    )
    withdrawals = int(
        (
            await db.execute(
                select(func.count(StudentStatusEvent.id)).where(
                    StudentStatusEvent.to_status.in_(("withdrawn", "transferred")),
                    StudentStatusEvent.effective_on.between(start, end),
                )
            )
        ).scalar_one()
    )

    # Class distribution
    dist_stmt = (
        select(
            SchoolClass.id,
            SchoolClass.name,
            func.count(Section.id.distinct()),
            func.count(Enrollment.student_id.distinct()),
        )
        .outerjoin(
            Section,
            (Section.class_id == SchoolClass.id)
            & (Section.status == "active")
            & (Section.academic_year_id == year_id if year_id else True),
        )
        .outerjoin(
            Enrollment,
            (Enrollment.section_id == Section.id) & (Enrollment.status == "active"),
        )
        .where(SchoolClass.status == "active")
        .group_by(SchoolClass.id, SchoolClass.name, SchoolClass.sort_order)
        .order_by(SchoolClass.sort_order, SchoolClass.name)
    )
    if class_id:
        dist_stmt = dist_stmt.where(SchoolClass.id == class_id)
    class_distribution = [
        ClassDistributionItem(
            class_id=cid,
            class_name=cname,
            section_count=int(sc),
            student_count=int(stc),
        )
        for cid, cname, sc, stc in (await db.execute(dist_stmt)).all()
    ]

    # Attendance + comparison
    _, _, att_rate = await _attendance_rate(db, start, end, scoped_sections)
    _, _, prev_att_rate = await _attendance_rate(db, prev_start, prev_end, scoped_sections)
    att_delta = (
        grading.round2(att_rate - prev_att_rate)
        if att_rate is not None and prev_att_rate is not None
        else None
    )

    # Staff metrics
    staff_active = int(
        (
            await db.execute(
                select(func.count(Membership.id)).where(
                    Membership.role.in_(("school_admin", "accountant", "teacher")),
                    Membership.status == "active",
                )
            )
        ).scalar_one()
    )
    staff_on_leave_today = int(
        (
            await db.execute(
                select(func.count(LeaveRequest.id)).where(
                    LeaveRequest.subject_kind == "staff",
                    LeaveRequest.status == "approved",
                    LeaveRequest.starts_on <= today,
                    LeaveRequest.ends_on >= today,
                )
            )
        ).scalar_one()
    )
    staff_leave_in_period = int(
        (
            await db.execute(
                select(func.count(LeaveRequest.id)).where(
                    LeaveRequest.subject_kind == "staff",
                    LeaveRequest.starts_on <= end,
                    LeaveRequest.ends_on >= start,
                )
            )
        ).scalar_one()
    )

    # Authoritative finance metrics
    fin_settings = await ledger.settings_row(db, school_id)
    invoiced_minor = int(
        (
            await db.execute(
                select(func.coalesce(func.sum(FeeLedgerEntry.amount_minor), 0)).where(
                    FeeLedgerEntry.entry_type.in_(("invoice", "cancellation", "credit")),
                    FeeLedgerEntry.occurred_on.between(start, end),
                )
            )
        ).scalar_one()
    )
    collected_minor = int(
        (
            await db.execute(
                select(func.coalesce(func.sum(-FeeLedgerEntry.amount_minor), 0)).where(
                    FeeLedgerEntry.entry_type.in_(("payment", "refund", "reversal")),
                    FeeLedgerEntry.occurred_on.between(start, end),
                )
            )
        ).scalar_one()
    )
    a = ledger.applied()
    left = ledger.outstanding_expr(a)
    owed_stmt = (
        select(
            func.coalesce(func.sum(left), 0),
            func.coalesce(func.sum(left).filter(FeeInvoice.due_on < today), 0),
        )
        .outerjoin(a, a.c.invoice_id == FeeInvoice.id)
        .where(FeeInvoice.status == "issued", left > 0)
    )
    if scoped_sections is not None:
        owed_stmt = (
            owed_stmt.where(FeeInvoice.section_id.in_(scoped_sections))
            if scoped_sections
            else owed_stmt.where(false())
        )
    outstanding_minor, overdue_minor = (await db.execute(owed_stmt)).one()

    labels = {**ledger.METHOD_LABELS, "other": fin_settings.other_method_label or "Other"}
    method_totals: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    for (_, method), (cnt, rec, back) in (await _day_totals(db, start, end)).items():
        method_totals[method][0] += cnt
        method_totals[method][1] += rec
        method_totals[method][2] += back
    collection_by_method = [
        MethodCollectionItem(
            method=m,
            label=labels.get(m, m.title()),
            payment_count=vals[0],
            received_minor=vals[1],
            refunded_minor=vals[2],
            net_minor=vals[1] - vals[2],
        )
        for m, vals in sorted(method_totals.items(), key=lambda x: -x[1][1])
    ]

    pending_concessions = int(
        (
            await db.execute(
                select(func.count(FeeConcession.id)).where(FeeConcession.status == "pending")
            )
        ).scalar_one()
    )
    pending_adjustments = int(
        (
            await db.execute(
                select(func.count(FeeAdjustment.id)).where(FeeAdjustment.status == "pending")
            )
        ).scalar_one()
    )
    pending_refunds = int(
        (
            await db.execute(
                select(func.count(FeeRefund.id)).where(
                    FeeRefund.status.in_(("requested", "processing"))
                )
            )
        ).scalar_one()
    )

    # Academics snapshot
    upcoming_exams = int(
        (
            await db.execute(
                select(func.count(Exam.id)).where(
                    Exam.status == "published", Exam.starts_on >= today
                )
            )
        ).scalar_one()
    )
    active_assignments = int(
        (
            await db.execute(
                select(func.count(Assignment.id)).where(
                    Assignment.status == "published",
                    Assignment.due_at >= datetime.now(UTC),
                )
            )
        ).scalar_one()
    )

    res_stmt = (
        select(ExamResult.percent, ExamResult.result)
        .join(ResultPublication, ResultPublication.id == ExamResult.publication_id)
        .join(Exam, Exam.id == ExamResult.exam_id)
        .where(ResultPublication.superseded_at.is_(None), Exam.status == "published")
    )
    if year_id:
        res_stmt = res_stmt.where(Exam.academic_year_id == year_id)
    if scoped_sections is not None:
        res_stmt = (
            res_stmt.where(ExamResult.section_id.in_(scoped_sections))
            if scoped_sections
            else res_stmt.where(false())
        )
    res_rows = (await db.execute(res_stmt)).all()
    pub_avg = _mean([r[0] for r in res_rows if r[0] is not None])
    decided = [r[1] for r in res_rows if r[1] in ("pass", "fail")]
    pub_pass_rate = _pct(sum(1 for r in decided if r == "pass"), len(decided))

    # Announcements & acknowledgements
    ann_pub = int(
        (
            await db.execute(
                select(func.count(Announcement.id)).where(
                    Announcement.status == "published",
                    func.date(Announcement.published_at).between(start, end),
                )
            )
        ).scalar_one()
    )
    ack_total, ack_done = (
        await db.execute(
            select(
                func.count(AnnouncementRecipient.id),
                func.count(AnnouncementRecipient.id).filter(
                    AnnouncementRecipient.acknowledged_at.is_not(None)
                ),
            )
            .join(Announcement, Announcement.id == AnnouncementRecipient.announcement_id)
            .where(
                Announcement.status == "published",
                Announcement.requires_ack.is_(True),
            )
        )
    ).one()
    ack_rate = _pct(int(ack_done), int(ack_total))

    # Outstanding tasks
    pending_student_leave = int(
        (
            await db.execute(
                select(func.count(LeaveRequest.id)).where(
                    LeaveRequest.status == "pending", LeaveRequest.subject_kind == "student"
                )
            )
        ).scalar_one()
    )
    pending_staff_leave = int(
        (
            await db.execute(
                select(func.count(LeaveRequest.id)).where(
                    LeaveRequest.status == "pending", LeaveRequest.subject_kind == "staff"
                )
            )
        ).scalar_one()
    )
    pending_guardian_links = int(
        (
            await db.execute(
                select(func.count(GuardianLink.id)).where(GuardianLink.status == "pending")
            )
        ).scalar_one()
    )
    active_sections_cnt = (
        int(
            (
                await db.execute(
                    select(func.count(Section.id)).where(
                        Section.academic_year_id == year_id, Section.status == "active"
                    )
                )
            ).scalar_one()
        )
        if year_id
        else 0
    )
    marked_today_cnt = int(
        (
            await db.execute(
                select(func.count(AttendanceSession.section_id.distinct())).where(
                    AttendanceSession.session_date == today
                )
            )
        ).scalar_one()
    )
    recent_totals = await _day_totals(db, today - timedelta(days=30), today)
    recent_counts = await _counts(db, today - timedelta(days=30), today)
    open_rec_days = len(
        {
            on
            for (on, m), (_, rec, back) in recent_totals.items()
            if (on, m) not in recent_counts or recent_counts[(on, m)].expected_minor != rec - back
        }
    )
    failed_jobs = int(
        (
            await db.execute(
                select(func.count(BackgroundJob.id)).where(BackgroundJob.status == "failed")
            )
        ).scalar_one()
    )

    return AdminIntelligence(
        as_of=today,
        date_from=start,
        date_to=end,
        period=period,
        academic_year_id=year_id,
        academic_year_name=year.name if year else None,
        total_students=total_students,
        active_enrollments=active_enrollments,
        new_admissions=new_admissions,
        withdrawals=withdrawals,
        class_distribution=class_distribution,
        attendance_rate=att_rate,
        attendance_comparison=PeriodComparison(
            current_label=f"{start} to {end}",
            previous_label=f"{prev_start} to {prev_end}",
            current_value=att_rate,
            previous_value=prev_att_rate,
            delta=att_delta,
        ),
        staff_active=staff_active,
        staff_on_leave_today=staff_on_leave_today,
        staff_leave_requests_in_period=staff_leave_in_period,
        currency=fin_settings.currency,
        invoiced_minor=invoiced_minor,
        collected_minor=collected_minor,
        outstanding_minor=int(outstanding_minor),
        overdue_minor=int(overdue_minor),
        collection_by_method=collection_by_method,
        pending_fee_approvals=pending_concessions + pending_adjustments + pending_refunds,
        upcoming_exams=upcoming_exams,
        active_assignments=active_assignments,
        published_exam_pass_rate=pub_pass_rate,
        published_exam_average=pub_avg,
        announcements_published=ann_pub,
        announcement_ack_rate=ack_rate,
        outstanding_tasks=AdminTaskSummary(
            pending_student_leave=pending_student_leave,
            pending_staff_leave=pending_staff_leave,
            pending_guardian_links=pending_guardian_links,
            pending_concessions=pending_concessions,
            pending_adjustments=pending_adjustments,
            pending_refunds=pending_refunds,
            unmarked_registers_today=max(0, active_sections_cnt - marked_today_cnt),
            open_reconciliation_days=open_rec_days,
            failed_background_jobs=failed_jobs,
        ),
    )


async def build_academic_intelligence(
    db: AsyncSession,
    school_id: uuid.UUID,
    *,
    academic_year_id: uuid.UUID | None = None,
    class_id: uuid.UUID | None = None,
    section_id: uuid.UUID | None = None,
) -> AcademicIntelligence:
    year = await ops.resolve_year(db, academic_year_id, required=False)
    year_id = year.id if year else None
    scoped_sections = await _filter_sections(db, year_id, class_id, section_id)

    acad_settings = await db.get(AcademicSettings, school_id)
    ranking_enabled = bool(getattr(acad_settings, "show_rank", False))

    exams_stmt = select(Exam).where(Exam.status == "published").order_by(Exam.starts_on, Exam.name)
    if year_id:
        exams_stmt = exams_stmt.where(Exam.academic_year_id == year_id)
    exams = list((await db.execute(exams_stmt)).scalars())
    exam_map = {e.id: e for e in exams}

    results: list[ExamResult] = []
    if exam_map:
        r_stmt = (
            select(ExamResult)
            .join(ResultPublication, ResultPublication.id == ExamResult.publication_id)
            .where(
                ExamResult.exam_id.in_(exam_map),
                ResultPublication.superseded_at.is_(None),
            )
        )
        if scoped_sections is not None:
            r_stmt = (
                r_stmt.where(ExamResult.section_id.in_(scoped_sections))
                if scoped_sections
                else r_stmt.where(false())
            )
        results = list((await db.execute(r_stmt)).scalars())

    # Exam comparisons
    by_exam: dict[uuid.UUID, list[ExamResult]] = defaultdict(list)
    for r in results:
        by_exam[r.exam_id].append(r)

    exam_comparisons: list[ExamComparisonItem] = []
    prev_avg: Decimal | None = None
    for e in exams:
        rows = by_exam.get(e.id, [])
        if not rows:
            continue
        avg = _mean([r.percent for r in rows if r.percent is not None])
        decided = [r.result for r in rows if r.result in ("pass", "fail")]
        pr = _pct(sum(1 for x in decided if x == "pass"), len(decided))
        delta = grading.round2(avg - prev_avg) if avg is not None and prev_avg is not None else None
        exam_comparisons.append(
            ExamComparisonItem(
                exam_id=e.id,
                exam_name=e.name,
                starts_on=e.starts_on,
                students=len(rows),
                average_percent=avg,
                pass_rate=pr,
                delta_average=delta,
            )
        )
        prev_avg = avg

    # Subject performance (latest vs previous exam delta)
    subj_latest: dict[tuple[uuid.UUID, str], list[dict[str, object]]] = defaultdict(list)
    subj_prev: dict[tuple[uuid.UUID, str], list[Decimal]] = defaultdict(list)
    latest_exam_id = exams[-1].id if exams else None
    prev_exam_id = exams[-2].id if len(exams) >= 2 else None
    for r in results:
        for s in r.subjects:
            key = (uuid.UUID(str(s["subject_id"])), str(s["subject_name"]))
            if r.exam_id == latest_exam_id or latest_exam_id is None:
                subj_latest[key].append(s)
            elif r.exam_id == prev_exam_id and s.get("percent") is not None:
                subj_prev[key].append(Decimal(str(s["percent"])))
    if not subj_latest and results:
        for r in results:
            for s in r.subjects:
                subj_latest[(uuid.UUID(str(s["subject_id"])), str(s["subject_name"]))].append(s)

    subjects: list[SubjectPerformanceItem] = []
    for (sid, sname), items in sorted(subj_latest.items(), key=lambda x: x[0][1]):
        percents = [Decimal(str(x["percent"])) for x in items if x.get("percent") is not None]
        avg = _mean(percents)
        p_avg = _mean(subj_prev.get((sid, sname), []))
        decided_subj = [bool(x.get("passed")) for x in items if x.get("passed") is not None]
        subjects.append(
            SubjectPerformanceItem(
                subject_id=sid,
                subject_name=sname,
                students_scored=len(percents),
                average_percent=avg,
                pass_rate=_pct(sum(1 for x in decided_subj if x), len(decided_subj)),
                previous_average_percent=p_avg,
                delta_percent=(
                    grading.round2(avg - p_avg) if avg is not None and p_avg is not None else None
                ),
            )
        )

    # Class trends
    sec_infos = await ops.section_infos(db, {r.section_id for r in results})
    by_sec_exam: dict[tuple[uuid.UUID, uuid.UUID], list[ExamResult]] = defaultdict(list)
    for r in results:
        by_sec_exam[(r.section_id, r.exam_id)].append(r)
    class_trends: list[ClassTrendItem] = []
    for (sec_id, eid), rows in by_sec_exam.items():
        e = exam_map[eid]
        decided = [r.result for r in rows if r.result in ("pass", "fail")]
        class_trends.append(
            ClassTrendItem(
                section_id=sec_id,
                section_label=sec_infos[sec_id].label if sec_id in sec_infos else str(sec_id),
                exam_id=eid,
                exam_name=e.name,
                starts_on=e.starts_on,
                students=len(rows),
                average_percent=_mean([r.percent for r in rows if r.percent is not None]),
                pass_rate=_pct(sum(1 for x in decided if x == "pass"), len(decided)),
            )
        )
    class_trends.sort(key=lambda t: (t.section_label, t.starts_on, t.exam_name))

    # Grade distribution
    g_counts = Counter(r.grade for r in results if r.grade)
    g_total = sum(g_counts.values())
    grade_distribution = [
        GradeDistributionItem(grade=g, count=c, share_percent=_pct(c, g_total) or Decimal(0))
        for g, c in sorted(g_counts.items())
    ]

    # Assessment completion rate (entered marks / total exam paper slots)
    papers_cnt = (
        int(
            (
                await db.execute(
                    select(func.count(ExamPaper.id)).where(ExamPaper.exam_id.in_(exam_map))
                )
            ).scalar_one()
        )
        if exam_map
        else 0
    )
    marks_entered = (
        int(
            (
                await db.execute(
                    select(func.count(ExamMark.id))
                    .join(ExamPaper, ExamPaper.id == ExamMark.paper_id)
                    .where(ExamPaper.exam_id.in_(exam_map))
                )
            ).scalar_one()
        )
        if exam_map
        else 0
    )
    assessment_completion = (
        _pct(
            min(marks_entered, len(results) * max(1, papers_cnt)), len(results) * max(1, papers_cnt)
        )
        if results and papers_cnt
        else None
    )

    # Assignment submission stats
    a_stmt = select(Assignment.id).where(Assignment.status != "draft")
    if year_id:
        a_stmt = a_stmt.where(Assignment.academic_year_id == year_id)
    if scoped_sections is not None:
        a_stmt = (
            a_stmt.where(Assignment.section_id.in_(scoped_sections))
            if scoped_sections
            else a_stmt.where(false())
        )
    assignment_ids = list((await db.execute(a_stmt)).scalars())
    sub_rate: Decimal | None = None
    if assignment_ids:
        tot_subs, submitted_subs = (
            await db.execute(
                select(
                    func.count(Submission.id),
                    func.count(Submission.id).filter(
                        Submission.status.in_(("submitted", "reviewed"))
                    ),
                ).where(Submission.assignment_id.in_(assignment_ids))
            )
        ).one()
        sub_rate = _pct(int(submitted_subs), int(tot_subs))

    # Aggregate attendance vs academic performance bands (no individual profiling)
    att_bands: list[AttendanceAcademicBand] = []
    if results:
        student_ids = {r.student_id for r in results}
        att_rows = (
            await db.execute(
                select(
                    AttendanceRecord.student_id,
                    func.count(AttendanceRecord.id),
                    func.count(AttendanceRecord.id).filter(
                        AttendanceRecord.status.in_(("present", "late"))
                    ),
                )
                .where(AttendanceRecord.student_id.in_(student_ids))
                .group_by(AttendanceRecord.student_id)
            )
        ).all()
        att_pct_by_student = {sid: _pct(int(p), int(t)) for sid, t, p in att_rows if int(t) > 0}
        buckets: dict[str, list[ExamResult]] = {
            "90%+ attendance": [],
            "75%-89% attendance": [],
            "Below 75% attendance": [],
        }
        for r in results:
            ap = att_pct_by_student.get(r.student_id)
            if ap is None:
                continue
            if ap >= Decimal(90):
                buckets["90%+ attendance"].append(r)
            elif ap >= Decimal(75):
                buckets["75%-89% attendance"].append(r)
            else:
                buckets["Below 75% attendance"].append(r)
        for label, b_rows in buckets.items():
            decided = [r.result for r in b_rows if r.result in ("pass", "fail")]
            att_bands.append(
                AttendanceAcademicBand(
                    band=label,
                    student_count=len({r.student_id for r in b_rows}),
                    average_percent=_mean([r.percent for r in b_rows if r.percent is not None]),
                    pass_rate=_pct(sum(1 for x in decided if x == "pass"), len(decided)),
                )
            )

    return AcademicIntelligence(
        academic_year_id=year_id,
        academic_year_name=year.name if year else None,
        ranking_enabled=ranking_enabled,
        published_exams_count=len(exams),
        assessment_completion_rate=assessment_completion,
        assignments_total=len(assignment_ids),
        assignment_submission_rate=sub_rate,
        subjects=subjects,
        class_trends=class_trends,
        exam_comparisons=exam_comparisons,
        attendance_vs_academics=att_bands,
        grade_distribution=grade_distribution,
    )


async def build_finance_intelligence(
    db: AsyncSession,
    school_id: uuid.UUID,
    *,
    date_from: date | None = None,
    date_to: date | None = None,
    class_id: uuid.UUID | None = None,
    section_id: uuid.UUID | None = None,
) -> FinanceIntelligence:
    s = await ledger.settings_row(db, school_id)
    today = await ops.school_today(db, school_id)
    _, fy_start = ledger.financial_year(s, today)
    start = date_from or fy_start
    end = date_to or today
    year = await ops.resolve_year(db, None, required=False)
    scoped_sections = await _filter_sections(db, year.id if year else None, class_id, section_id)

    billed_m = await _billed_by_month(db, start, end)
    collected_m = await _collected_by_month(db, start, end)
    refund_month = func.to_char(FeeRefund.processed_on, "YYYY-MM").label("m")
    refund_rows = (
        await db.execute(
            select(refund_month, func.coalesce(func.sum(FeeRefund.amount_minor), 0))
            .where(FeeRefund.status == "processed", FeeRefund.processed_on.between(start, end))
            .group_by("m")
        )
    ).all()
    refunds_m = {m: int(v) for m, v in refund_rows}

    all_months = sorted({*billed_m, *collected_m, *refunds_m})
    monthly_trends = [
        MonthlyFinanceTrend(
            month=m,
            invoiced_minor=billed_m.get(m, 0),
            collected_minor=collected_m.get(m, 0),
            refunded_minor=refunds_m.get(m, 0),
        )
        for m in all_months
    ]
    total_invoiced = sum(billed_m.values())
    total_collected = sum(collected_m.values())
    refunds_total = sum(refunds_m.values())

    a = ledger.applied()
    left = ledger.outstanding_expr(a)
    inv_base = (
        select(
            FeeInvoice.id,
            FeeInvoice.section_id,
            FeeInvoice.student_id,
            FeeInvoice.due_on,
            FeeInvoice.total_minor,
            func.coalesce(a.c.paid, 0).label("paid"),
            left.label("left"),
        )
        .outerjoin(a, a.c.invoice_id == FeeInvoice.id)
        .where(FeeInvoice.status == "issued")
    )
    if scoped_sections is not None:
        inv_base = (
            inv_base.where(FeeInvoice.section_id.in_(scoped_sections))
            if scoped_sections
            else inv_base.where(false())
        )
    sub = inv_base.subquery()

    out_rec, overdue_cnt, overdue_amt, up7, up30 = (
        await db.execute(
            select(
                func.coalesce(func.sum(sub.c.left).filter(sub.c.left > 0), 0),
                func.count(sub.c.id).filter((sub.c.left > 0) & (sub.c.due_on < today)),
                func.coalesce(
                    func.sum(sub.c.left).filter((sub.c.left > 0) & (sub.c.due_on < today)), 0
                ),
                func.coalesce(
                    func.sum(sub.c.left).filter(
                        (sub.c.left > 0)
                        & (sub.c.due_on >= today)
                        & (sub.c.due_on <= today + timedelta(days=7))
                    ),
                    0,
                ),
                func.coalesce(
                    func.sum(sub.c.left).filter(
                        (sub.c.left > 0)
                        & (sub.c.due_on >= today)
                        & (sub.c.due_on <= today + timedelta(days=30))
                    ),
                    0,
                ),
            )
        )
    ).one()

    # By class
    cls_rows = (
        await db.execute(
            select(
                sub.c.section_id,
                func.count(sub.c.student_id.distinct()),
                func.coalesce(func.sum(sub.c.total_minor), 0),
                func.coalesce(func.sum(sub.c.paid), 0),
                func.coalesce(func.sum(sub.c.left).filter(sub.c.left > 0), 0),
                func.coalesce(
                    func.sum(sub.c.left).filter((sub.c.left > 0) & (sub.c.due_on < today)), 0
                ),
            ).group_by(sub.c.section_id)
        )
    ).all()
    infos = await ops.section_infos(db, {r[0] for r in cls_rows if r[0]})
    by_class = [
        ClassBalanceItem(
            section_id=sid,
            section_label=infos[sid].label if sid and sid in infos else "Unassigned",
            students=int(st),
            invoiced_minor=int(inv),
            collected_minor=int(col),
            outstanding_minor=int(out_v),
            overdue_minor=int(ov),
        )
        for sid, st, inv, col, out_v, ov in cls_rows
    ]
    by_class.sort(key=lambda c: c.section_label)

    # By category + concessions
    cat_rows = (
        await db.execute(
            select(
                FeeInvoiceLine.category,
                func.coalesce(func.sum(FeeInvoiceLine.gross_minor), 0),
                func.coalesce(func.sum(FeeInvoiceLine.concession_minor), 0),
                func.coalesce(func.sum(FeeInvoiceLine.tax_minor), 0),
                func.coalesce(func.sum(FeeInvoiceLine.total_minor), 0),
            )
            .join(FeeInvoice, FeeInvoice.id == FeeInvoiceLine.invoice_id)
            .where(FeeInvoice.status == "issued", FeeInvoice.issue_on.between(start, end))
            .group_by(FeeInvoiceLine.category)
            .order_by(FeeInvoiceLine.category)
        )
    ).all()
    by_category = [
        CategoryBilledItem(
            category=str(c),
            gross_minor=int(g),
            concession_minor=int(con),
            tax_minor=int(tx),
            total_minor=int(tot),
        )
        for c, g, con, tx, tot in cat_rows
    ]
    concessions_total = sum(c.concession_minor for c in by_category)

    # Payment methods
    labels = {**ledger.METHOD_LABELS, "other": s.other_method_label or "Other"}
    m_totals: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    for (_, method), (cnt, rec, back) in (await _day_totals(db, start, end)).items():
        m_totals[method][0] += cnt
        m_totals[method][1] += rec
        m_totals[method][2] += back
    payment_methods = [
        MethodCollectionItem(
            method=m,
            label=labels.get(m, m.title()),
            payment_count=vals[0],
            received_minor=vals[1],
            refunded_minor=vals[2],
            net_minor=vals[1] - vals[2],
        )
        for m, vals in sorted(m_totals.items(), key=lambda x: -x[1][1])
    ]

    # Reconciliation status
    day_tot = await _day_totals(db, start, end)
    day_cnt = await _counts(db, start, end)
    rec_counts: Counter[str] = Counter()
    for key in {*day_tot, *day_cnt}:
        _, rec, back = day_tot.get(key, (0, 0, 0))
        expected = rec - back
        r = day_cnt.get(key)
        if r is None:
            rec_counts["open"] += 1
        elif r.expected_minor != expected:
            rec_counts["changed"] += 1
        elif r.counted_minor == expected:
            rec_counts["matched"] += 1
        else:
            rec_counts["difference"] += 1

    return FinanceIntelligence(
        date_from=start,
        date_to=end,
        currency=s.currency,
        total_invoiced_minor=total_invoiced,
        total_collected_minor=total_collected,
        outstanding_receivables_minor=int(out_rec),
        overdue_installments_count=int(overdue_cnt),
        overdue_amount_minor=int(overdue_amt),
        collection_rate_percent=_pct(total_collected, total_invoiced),
        concessions_total_minor=concessions_total,
        refunds_total_minor=refunds_total,
        upcoming_7d_minor=int(up7),
        upcoming_30d_minor=int(up30),
        monthly_trends=monthly_trends,
        payment_methods=payment_methods,
        by_class=by_class,
        by_category=by_category,
        reconciliation=ReconciliationSummary(
            matched_days=rec_counts["matched"],
            open_days=rec_counts["open"],
            difference_days=rec_counts["difference"],
            changed_days=rec_counts["changed"],
        ),
    )


async def build_operational_insights(
    db: AsyncSession,
    school_id: uuid.UUID,
    *,
    include_school_ops: bool,
    include_finance: bool,
) -> InsightsResponse:
    """Deterministic, explainable operational insights with zero opaque AI student scoring."""
    today = await ops.school_today(db, school_id)
    insights: list[OperationalInsight] = []

    if include_school_ops:
        # 1. Attendance decline vs previous 14-day period
        cur_start, cur_end = today - timedelta(days=13), today
        prev_start, prev_end = cur_start - timedelta(days=14), cur_start - timedelta(days=1)
        cur_tot, _, cur_rate = await _attendance_rate(db, cur_start, cur_end)
        prev_tot, _, prev_rate = await _attendance_rate(db, prev_start, prev_end)
        if (
            cur_tot >= 10
            and prev_tot >= 10
            and cur_rate is not None
            and prev_rate is not None
            and (prev_rate - cur_rate) >= Decimal("3.0")
        ):
            insights.append(
                OperationalInsight(
                    id="attendance-period-decline",
                    category="attendance",
                    severity="warning",
                    title="School attendance declined compared with previous 14 days",
                    metric_name="School attendance rate",
                    current_value=f"{cur_rate}%",
                    comparison_value=f"{prev_rate}%",
                    comparison_period=f"{cur_start}..{cur_end} vs {prev_start}..{prev_end}",
                    reason=(
                        f"Attendance dropped by {grading.round2(prev_rate - cur_rate)} "
                        f"percentage points across {cur_tot} recorded entries."
                    ),
                    supporting_data={
                        "current_records": cur_tot,
                        "previous_records": prev_tot,
                        "delta_pp": str(grading.round2(cur_rate - prev_rate)),
                    },
                    recommended_action=(
                        "Review section absence registers and follow up with class teachers."
                    ),
                    action_href="/app/attendance",
                )
            )

        # 2. Section with high absence rate (>15% absent in last 14 days)
        sec_rows = (
            await db.execute(
                select(
                    AttendanceSession.section_id,
                    func.count(AttendanceRecord.id),
                    func.count(AttendanceRecord.id).filter(AttendanceRecord.status == "absent"),
                )
                .join(AttendanceRecord, AttendanceRecord.session_id == AttendanceSession.id)
                .where(AttendanceSession.session_date.between(cur_start, cur_end))
                .group_by(AttendanceSession.section_id)
            )
        ).all()
        high_abs = [
            (sid, int(tot), int(ab), _pct(int(ab), int(tot)))
            for sid, tot, ab in sec_rows
            if int(tot) >= 5 and (_pct(int(ab), int(tot)) or Decimal(0)) > Decimal(15)
        ]
        if high_abs:
            infos = await ops.section_infos(db, {x[0] for x in high_abs})
            top_sid, top_tot, top_ab, top_pct = max(high_abs, key=lambda x: x[3] or Decimal(0))
            label = infos[top_sid].label if top_sid in infos else str(top_sid)
            insights.append(
                OperationalInsight(
                    id=f"section-high-absence-{top_sid}",
                    category="attendance",
                    severity="attention",
                    title=f"High absence rate in {label}",
                    metric_name="Section absence rate",
                    current_value=f"{top_pct}%",
                    comparison_value="15% threshold",
                    comparison_period=f"{cur_start} to {cur_end}",
                    reason=(
                        f"{label} recorded {top_ab} absences out of {top_tot} "
                        f"attendance entries ({top_pct}%)."
                    ),
                    supporting_data={
                        "section_id": str(top_sid),
                        "section_label": label,
                        "absent_count": top_ab,
                        "total_records": top_tot,
                    },
                    recommended_action=(
                        "Contact the class teacher to verify illness trends or approved leave."
                    ),
                    action_href="/app/attendance",
                )
            )

        # 3. Important announcements with low acknowledgement (<60% after 24h)
        cutoff = datetime.now(UTC) - timedelta(hours=24)
        low_ack_rows = (
            await db.execute(
                select(
                    Announcement.id,
                    Announcement.title,
                    func.count(AnnouncementRecipient.id),
                    func.count(AnnouncementRecipient.id).filter(
                        AnnouncementRecipient.acknowledged_at.is_not(None)
                    ),
                )
                .join(
                    AnnouncementRecipient,
                    AnnouncementRecipient.announcement_id == Announcement.id,
                )
                .where(
                    Announcement.status == "published",
                    Announcement.requires_ack.is_(True),
                    Announcement.published_at <= cutoff,
                )
                .group_by(Announcement.id, Announcement.title)
            )
        ).all()
        for aid, title, rec_cnt, ack_cnt in low_ack_rows:
            rate = _pct(int(ack_cnt), int(rec_cnt))
            if int(rec_cnt) > 0 and rate is not None and rate < Decimal(60):
                insights.append(
                    OperationalInsight(
                        id=f"announcement-low-ack-{aid}",
                        category="communication",
                        severity="info",
                        title=f"Low acknowledgement on '{title}'",
                        metric_name="Announcement acknowledgement rate",
                        current_value=f"{rate}%",
                        comparison_value="60% target",
                        comparison_period="Published > 24 hours ago",
                        reason=(
                            f"Only {ack_cnt} of {rec_cnt} targeted recipients "
                            "have acknowledged this notice."
                        ),
                        supporting_data={
                            "announcement_id": str(aid),
                            "acknowledged": int(ack_cnt),
                            "recipients": int(rec_cnt),
                        },
                        recommended_action=(
                            "Review non-acknowledging recipients and send a reminder if urgent."
                        ),
                        action_href="/app/announcements",
                    )
                )
                break

        # 4. Failed background jobs accumulating
        failed_jobs = int(
            (
                await db.execute(
                    select(func.count(BackgroundJob.id)).where(BackgroundJob.status == "failed")
                )
            ).scalar_one()
        )
        if failed_jobs > 0:
            insights.append(
                OperationalInsight(
                    id="worker-failed-jobs",
                    category="operations",
                    severity="attention",
                    title=f"{failed_jobs} failed background job(s) in queue",
                    metric_name="Failed outbox jobs",
                    current_value=str(failed_jobs),
                    comparison_value="0 expected",
                    comparison_period="Current queue state",
                    reason="One or more notification or reminder jobs exhausted retries.",
                    supporting_data={"failed_jobs": failed_jobs},
                    recommended_action=(
                        "Inspect failed deliveries in Communication settings and retry."
                    ),
                    action_href="/app/school/communication",
                )
            )

    if include_finance:
        s = await ledger.settings_row(db, school_id)
        # 5. Invoices approaching due date in next 7 days
        a = ledger.applied()
        left = ledger.outstanding_expr(a)
        due_cnt, due_amt = (
            await db.execute(
                select(
                    func.count(FeeInvoice.id),
                    func.coalesce(func.sum(left), 0),
                )
                .outerjoin(a, a.c.invoice_id == FeeInvoice.id)
                .where(
                    FeeInvoice.status == "issued",
                    left > 0,
                    FeeInvoice.due_on >= today,
                    FeeInvoice.due_on <= today + timedelta(days=7),
                )
            )
        ).one()
        if int(due_cnt) > 0:
            insights.append(
                OperationalInsight(
                    id="finance-upcoming-dues",
                    category="finance",
                    severity="info",
                    title=f"{due_cnt} invoice(s) due within 7 days",
                    metric_name="Upcoming 7-day receivables",
                    current_value=f"{s.currency} {int(due_amt) / 100:,.2f}",
                    comparison_value=f"{due_cnt} open invoices",
                    comparison_period=f"{today} to {today + timedelta(days=7)}",
                    reason="Open invoices are approaching their scheduled due dates.",
                    supporting_data={
                        "invoice_count": int(due_cnt),
                        "amount_minor": int(due_amt),
                        "currency": s.currency,
                    },
                    recommended_action=(
                        "Verify scheduled fee reminder rules are active for upcoming dues."
                    ),
                    action_href="/app/fees",
                )
            )

        # 6. Fee collection behind previous 30-day period
        cur_start, cur_end = today - timedelta(days=29), today
        prev_start, prev_end = cur_start - timedelta(days=30), cur_start - timedelta(days=1)
        cur_col = int(
            (
                await db.execute(
                    select(func.coalesce(func.sum(-FeeLedgerEntry.amount_minor), 0)).where(
                        FeeLedgerEntry.entry_type.in_(("payment", "refund", "reversal")),
                        FeeLedgerEntry.occurred_on.between(cur_start, cur_end),
                    )
                )
            ).scalar_one()
        )
        prev_col = int(
            (
                await db.execute(
                    select(func.coalesce(func.sum(-FeeLedgerEntry.amount_minor), 0)).where(
                        FeeLedgerEntry.entry_type.in_(("payment", "refund", "reversal")),
                        FeeLedgerEntry.occurred_on.between(prev_start, prev_end),
                    )
                )
            ).scalar_one()
        )
        if prev_col > 0 and cur_col < int(prev_col * 0.85):
            drop_pct = _pct(prev_col - cur_col, prev_col)
            insights.append(
                OperationalInsight(
                    id="finance-collection-lag",
                    category="finance",
                    severity="warning",
                    title="Fee collections are behind the previous 30-day period",
                    metric_name="30-day net fee collections",
                    current_value=f"{s.currency} {cur_col / 100:,.2f}",
                    comparison_value=f"{s.currency} {prev_col / 100:,.2f}",
                    comparison_period=f"{cur_start}..{cur_end} vs {prev_start}..{prev_end}",
                    reason=(f"Net collections are {drop_pct}% lower than the prior 30-day window."),
                    supporting_data={
                        "current_minor": cur_col,
                        "previous_minor": prev_col,
                        "drop_percent": str(drop_pct),
                    },
                    recommended_action=(
                        "Review overdue invoices by class and daily close reconciliations."
                    ),
                    action_href="/app/fees/reports",
                )
            )

    return InsightsResponse(generated_at=datetime.now(UTC), as_of=today, insights=insights)
