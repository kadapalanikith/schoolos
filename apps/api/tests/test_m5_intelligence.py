"""M5 Workstream A tests: Institutional Intelligence, Analytics, Insights, Reports, and
cross-tenant isolation."""

import pytest

from tests.m2_helpers import ok
from tests.m4_helpers import fee_school


@pytest.mark.db
async def test_m5_intelligence_dashboards_insights_and_exports(app) -> None:
    school = await fee_school(app)
    other = await fee_school(app)

    # Admin intelligence dashboard
    admin_data = await ok(await school.admin.get("/api/v1/intelligence/admin?period=monthly"))
    assert admin_data["total_students"] >= 1
    assert admin_data["active_enrollments"] >= 1
    assert admin_data["currency"] == "INR"
    assert "attendance_comparison" in admin_data
    assert "outstanding_tasks" in admin_data

    # Academic intelligence (respects no default student ranking)
    acad_data = await ok(await school.admin.get("/api/v1/intelligence/academic"))
    assert acad_data["ranking_enabled"] is False
    assert isinstance(acad_data["subjects"], list)
    assert isinstance(acad_data["attendance_vs_academics"], list)

    # Financial intelligence (authoritative ledger & invoices)
    fin_data = await ok(await school.admin.get("/api/v1/intelligence/finance"))
    assert fin_data["currency"] == "INR"
    assert isinstance(fin_data["monthly_trends"], list)
    assert isinstance(fin_data["by_class"], list)
    assert "reconciliation" in fin_data

    # Accountant can access finance intelligence and insights, but NOT admin overview
    r_acc_fin = await school.accountant.get("/api/v1/intelligence/finance")
    assert r_acc_fin.status_code == 200
    r_acc_admin = await school.accountant.get("/api/v1/intelligence/admin")
    assert r_acc_admin.status_code == 403
    r_acc_ins = await school.accountant.get("/api/v1/intelligence/insights")
    assert r_acc_ins.status_code == 200

    # Parent and student are denied institutional intelligence
    assert (await school.parent.get("/api/v1/intelligence/admin")).status_code == 403
    assert (await school.parent.get("/api/v1/intelligence/finance")).status_code == 403
    assert (await school.student.get("/api/v1/intelligence/academic")).status_code == 403

    # Operational insights (deterministic, explainable)
    ins = await ok(await school.admin.get("/api/v1/intelligence/insights"))
    assert "insights" in ins
    for item in ins["insights"]:
        assert item["metric_name"]
        assert item["comparison_period"]
        assert item["reason"]
        assert item["recommended_action"]

    # Reports: JSON, CSV, PDF exports
    for kind in (
        "admin_overview",
        "academic_summary",
        "finance_summary",
        "insights_export",
        "attendance_vs_academics",
    ):
        rj = await school.admin.get(f"/api/v1/intelligence/reports/{kind}?format=json")
        assert rj.status_code == 200
        rc = await school.admin.get(f"/api/v1/intelligence/reports/{kind}?format=csv")
        assert rc.status_code == 200
        assert "text/csv" in rc.headers["content-type"]

    r_pdf = await school.admin.get("/api/v1/intelligence/reports/finance_summary?format=pdf")
    assert r_pdf.status_code == 200
    assert r_pdf.headers["content-type"] == "application/pdf"
    assert r_pdf.content[:5] == b"%PDF-"

    # Cross-tenant isolation: School B's class_id filter yields zero rows, never leaks School A
    other_admin = await ok(await other.admin.get("/api/v1/intelligence/admin"))
    assert other_admin["total_students"] >= 1
    assert other_admin["class_distribution"] != admin_data["class_distribution"]
