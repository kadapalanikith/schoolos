"""M5 Institutional Intelligence & Analytics API endpoints.

All endpoints derive tenant context exclusively from the verified server-side Principal
(never from user-supplied school IDs) and enforce permission-checked access.
"""

import asyncio
import uuid
from datetime import UTC, date, datetime
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response

from app.api.v1.school import tenant
from app.auth.principal import Principal, require
from app.core.errors import AppError, ForbiddenError
from app.schemas.intelligence import (
    AcademicIntelligence,
    AdminIntelligence,
    FinanceIntelligence,
    InsightsResponse,
)
from app.schemas.ops import Report
from app.services import csvio, finance_pdf, intelligence, ops
from app.services.audit import record_tenant
from app.services.money import plain

router = APIRouter(prefix="/intelligence", tags=["institutional intelligence"])

IntelReportKind = Literal[
    "admin_overview",
    "academic_summary",
    "finance_summary",
    "insights_export",
    "attendance_vs_academics",
]


@router.get("/admin", response_model=AdminIntelligence)
async def admin_intelligence(
    academic_year_id: uuid.UUID | None = None,
    class_id: uuid.UUID | None = None,
    section_id: uuid.UUID | None = None,
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    period: Literal["daily", "weekly", "monthly"] = "monthly",
    principal: Principal = Depends(require("school.reports.read")),
) -> AdminIntelligence:
    async with tenant(principal) as db:
        return await intelligence.build_admin_intelligence(
            db,
            principal.school_id,
            academic_year_id=academic_year_id,
            class_id=class_id,
            section_id=section_id,
            date_from=date_from,
            date_to=date_to,
            period=period,
        )


@router.get("/academic", response_model=AcademicIntelligence)
async def academic_intelligence(
    academic_year_id: uuid.UUID | None = None,
    class_id: uuid.UUID | None = None,
    section_id: uuid.UUID | None = None,
    principal: Principal = Depends(require()),
) -> AcademicIntelligence:
    if not ({"exams.manage", "school.reports.read"} & principal.permissions):
        raise ForbiddenError
    async with tenant(principal) as db:
        return await intelligence.build_academic_intelligence(
            db,
            principal.school_id,
            academic_year_id=academic_year_id,
            class_id=class_id,
            section_id=section_id,
        )


@router.get("/finance", response_model=FinanceIntelligence)
async def finance_intelligence(
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    class_id: uuid.UUID | None = None,
    section_id: uuid.UUID | None = None,
    principal: Principal = Depends(require("fees.reports.read")),
) -> FinanceIntelligence:
    async with tenant(principal) as db:
        return await intelligence.build_finance_intelligence(
            db,
            principal.school_id,
            date_from=date_from,
            date_to=date_to,
            class_id=class_id,
            section_id=section_id,
        )


@router.get("/insights", response_model=InsightsResponse)
async def operational_insights(
    principal: Principal = Depends(require()),
) -> InsightsResponse:
    can_ops = "school.reports.read" in principal.permissions
    can_fin = "fees.reports.read" in principal.permissions
    if not (can_ops or can_fin):
        raise ForbiddenError
    async with tenant(principal) as db:
        return await intelligence.build_operational_insights(
            db,
            principal.school_id,
            include_school_ops=can_ops,
            include_finance=can_fin,
        )


@router.get("/reports/{kind}", response_model=Report)
async def intelligence_report(
    kind: IntelReportKind,
    academic_year_id: uuid.UUID | None = None,
    class_id: uuid.UUID | None = None,
    section_id: uuid.UUID | None = None,
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    limit: int = Query(500, ge=1, le=5000),
    offset: int = Query(0, ge=0),
    format: Literal["json", "csv", "pdf"] = "json",
    principal: Principal = Depends(require()),
) -> Report | Response:
    can_ops = "school.reports.read" in principal.permissions
    can_fin = "fees.reports.read" in principal.permissions
    if kind == "finance_summary" and not can_fin:
        raise ForbiddenError
    if kind in ("admin_overview", "academic_summary", "attendance_vs_academics") and not can_ops:
        raise ForbiddenError
    if kind == "insights_export" and not (can_ops or can_fin):
        raise ForbiddenError

    async with tenant(principal) as db:
        today = await ops.school_today(db, principal.school_id)
        columns: list[str]
        rows: list[list[Any]]
        notes: list[str]
        title: str
        subtitle: str

        if kind == "admin_overview":
            data = await intelligence.build_admin_intelligence(
                db,
                principal.school_id,
                academic_year_id=academic_year_id,
                class_id=class_id,
                section_id=section_id,
                date_from=date_from,
                date_to=date_to,
            )
            title = "Institutional Overview by Class"
            subtitle = f"{data.date_from} to {data.date_to} (as of {data.as_of})"
            columns = ["Class", "Active Sections", "Active Students"]
            rows = [
                [c.class_name, c.section_count, c.student_count] for c in data.class_distribution
            ]
            notes = [
                f"Total students: {data.total_students}; active: {data.active_enrollments}.",
                (
                    f"Attendance rate: {data.attendance_rate}% "
                    f"(previous: {data.attendance_comparison.previous_value}%)."
                ),
                (
                    f"Net collected ({data.currency}): {plain(data.collected_minor)}; "
                    f"outstanding: {plain(data.outstanding_minor)}."
                ),
            ]
        elif kind == "academic_summary":
            acad = await intelligence.build_academic_intelligence(
                db,
                principal.school_id,
                academic_year_id=academic_year_id,
                class_id=class_id,
                section_id=section_id,
            )
            title = "Academic Subject Performance Summary"
            subtitle = acad.academic_year_name or f"As of {today}"
            columns = [
                "Subject",
                "Students Scored",
                "Average %",
                "Pass Rate %",
                "Previous Avg %",
                "Delta %",
            ]
            rows = [
                [
                    s.subject_name,
                    s.students_scored,
                    str(s.average_percent) if s.average_percent is not None else "",
                    str(s.pass_rate) if s.pass_rate is not None else "",
                    str(s.previous_average_percent)
                    if s.previous_average_percent is not None
                    else "",
                    str(s.delta_percent) if s.delta_percent is not None else "",
                ]
                for s in acad.subjects
            ]
            notes = [
                f"Published exams included: {acad.published_exams_count}.",
                "Computed strictly from published exam results; student ranking is not exposed.",
            ]
        elif kind == "attendance_vs_academics":
            acad = await intelligence.build_academic_intelligence(
                db,
                principal.school_id,
                academic_year_id=academic_year_id,
                class_id=class_id,
                section_id=section_id,
            )
            title = "Attendance vs Academic Performance (Aggregate Bands)"
            subtitle = acad.academic_year_name or f"As of {today}"
            columns = ["Attendance Band", "Students", "Average %", "Pass Rate %"]
            rows = [
                [
                    b.band,
                    b.student_count,
                    str(b.average_percent) if b.average_percent is not None else "",
                    str(b.pass_rate) if b.pass_rate is not None else "",
                ]
                for b in acad.attendance_vs_academics
            ]
            notes = ["Aggregate band statistics only; never used for individual student profiling."]
        elif kind == "finance_summary":
            fin = await intelligence.build_finance_intelligence(
                db,
                principal.school_id,
                date_from=date_from,
                date_to=date_to,
                class_id=class_id,
                section_id=section_id,
            )
            title = "Financial Intelligence by Class"
            subtitle = f"{fin.date_from} to {fin.date_to} ({fin.currency})"
            columns = ["Class", "Students", "Invoiced", "Collected", "Outstanding", "Overdue"]
            rows = [
                [
                    c.section_label,
                    c.students,
                    plain(c.invoiced_minor),
                    plain(c.collected_minor),
                    plain(c.outstanding_minor),
                    plain(c.overdue_minor),
                ]
                for c in fin.by_class
            ]
            notes = [
                (
                    f"Total invoiced: {plain(fin.total_invoiced_minor)}; "
                    f"collected: {plain(fin.total_collected_minor)}; "
                    f"outstanding: {plain(fin.outstanding_receivables_minor)} ({fin.currency})."
                ),
                "Derived strictly from authoritative ledger and issued invoice records.",
            ]
        else:
            ins = await intelligence.build_operational_insights(
                db,
                principal.school_id,
                include_school_ops=can_ops,
                include_finance=can_fin,
            )
            title = "Operational Insights Export"
            subtitle = f"As of {ins.as_of}"
            columns = [
                "Category",
                "Severity",
                "Title",
                "Metric",
                "Current",
                "Comparison",
                "Reason",
                "Recommended Action",
            ]
            rows = [
                [
                    i.category,
                    i.severity,
                    i.title,
                    i.metric_name,
                    i.current_value,
                    i.comparison_value or "",
                    i.reason,
                    i.recommended_action,
                ]
                for i in ins.insights
            ]
            notes = ["Deterministic, explainable rule-based operational insights."]

        paged_rows = rows[offset : offset + limit]
        record_tenant(
            db,
            school_id=principal.school_id,
            actor=principal.actor(),
            action="intelligence.report.generated",
            entity_type="report",
            entity_id=kind,
            metadata={"format": format, "rows": len(paged_rows)},
        )
        assert principal.membership is not None
        report = Report(
            kind=f"intelligence-{kind}",
            title=title,
            subtitle=subtitle,
            school_name=principal.membership.school_name,
            generated_at=datetime.now(UTC),
            columns=columns,
            rows=paged_rows,
            notes=notes,
        )

    filename = f"intelligence-{kind}-{today:%Y%m%d}"
    if format == "csv":
        return csvio.csv_response(f"{filename}.csv", report.columns, report.rows)
    if format == "pdf":
        if len(report.rows) > 3000:
            raise AppError("too_many_rows", "Choose a smaller range or download CSV.", 422)
        data_bytes = await asyncio.to_thread(lambda: finance_pdf.table_report(report))
        return Response(
            content=data_bytes,
            media_type="application/pdf",
            headers={
                "Content-Disposition": f'attachment; filename="{filename}.pdf"',
                "Cache-Control": "private, no-store",
            },
        )
    return report
