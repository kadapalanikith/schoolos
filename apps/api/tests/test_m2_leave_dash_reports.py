"""H/I/J. Leave workflow and its attendance integration, real-data dashboards, reports."""

from datetime import timedelta

import pytest

from tests.helpers import make_client
from tests.m2_helpers import as_parent, as_student, as_teacher, build_world, ok, school_today

pytestmark = pytest.mark.db


async def test_parent_requests_class_teacher_approves_and_attendance_is_excused(app) -> None:
    async with (
        make_client(app) as admin,
        make_client(app) as pa,
        make_client(app) as t,
        make_client(app) as t2,
    ):
        w = await build_world(admin)
        today = school_today()
        s = await ok(
            await admin.post("/api/v1/attendance/sessions", json={"section_id": w.section_a})
        )
        await ok(
            await admin.put(
                f"/api/v1/attendance/sessions/{s['id']}/records",
                json={"records": [{"student_id": w.students[0], "status": "absent"}]},
            )
        )
        await as_parent(pa, w)
        r = await pa.post(
            "/api/v1/leave",
            json={
                "kind": "student",
                "student_id": w.students[1],
                "category": "sick",
                "starts_on": str(today),
                "ends_on": str(today),
                "reason": "Fever",
            },
        )
        assert r.status_code == 404  # not their child
        lr = await ok(
            await pa.post(
                "/api/v1/leave",
                json={
                    "kind": "student",
                    "student_id": w.students[0],
                    "category": "sick",
                    "starts_on": str(today),
                    "ends_on": str(today + timedelta(days=1)),
                    "reason": "Fever since last night",
                },
            ),
            201,
        )
        assert lr["status"] == "pending" and lr["days"] == 2 and lr["can_decide"] is False
        r = await pa.post(
            "/api/v1/leave",
            json={
                "kind": "student",
                "student_id": w.students[0],
                "category": "family",
                "starts_on": str(today),
                "ends_on": str(today),
                "reason": "Wedding",
            },
        )
        assert r.status_code == 409 and r.json()["error"]["code"] == "leave_overlap"
        await as_teacher(t2, w.teacher2)  # not the class teacher of A
        assert (
            await t2.post(f"/api/v1/leave/{lr['id']}/decide", json={"decision": "approve"})
        ).status_code == 403
        await as_teacher(t, w.teacher)
        pending = await ok(await t.get("/api/v1/leave", params={"status": "pending"}))
        assert [x["id"] for x in pending] == [lr["id"]] and pending[0]["can_decide"] is True
        r = await t.post(f"/api/v1/leave/{lr['id']}/decide", json={"decision": "reject"})
        assert r.status_code == 422  # rejection needs a reason
        done = await ok(
            await t.post(
                f"/api/v1/leave/{lr['id']}/decide",
                json={"decision": "approve", "note": "Get well soon"},
            )
        )
        assert done["status"] == "approved" and done["decided_by_name"]
        detail = await ok(await admin.get(f"/api/v1/attendance/sessions/{s['id']}"))
        anu = next(e for e in detail["roster"] if e["student_id"] == w.students[0])
        assert anu["record"]["status"] == "excused" and anu["on_leave"] == "sick"
        assert detail["corrections"][0]["reason"] == "Approved sick leave"
        # Approved leave + closing the register → excused, never auto-absent.
        tomorrow_leave = await ok(await pa.get("/api/v1/leave"))
        assert tomorrow_leave[0]["status"] == "approved"


async def test_staff_leave_and_self_approval_guard(app) -> None:
    async with make_client(app) as admin, make_client(app) as t:
        w = await build_world(admin)
        today = school_today()
        await as_teacher(t, w.teacher)
        lr = await ok(
            await t.post(
                "/api/v1/leave",
                json={
                    "kind": "staff",
                    "category": "casual",
                    "starts_on": str(today + timedelta(days=3)),
                    "ends_on": str(today + timedelta(days=3)),
                    "reason": "Bank work",
                },
            ),
            201,
        )
        r = await t.post(
            "/api/v1/leave",
            json={
                "kind": "staff",
                "staff_membership_id": str(w.teacher2.memberships["teacher"]),
                "category": "casual",
                "starts_on": str(today),
                "ends_on": str(today),
                "reason": "x x x",
            },
        )
        assert r.status_code == 403
        assert (
            await t.post(f"/api/v1/leave/{lr['id']}/decide", json={"decision": "approve"})
        ).status_code == 403
        mine = await ok(
            await admin.post(
                "/api/v1/leave",
                json={
                    "kind": "staff",
                    "category": "official",
                    "starts_on": str(today),
                    "ends_on": str(today),
                    "reason": "Board meeting",
                },
            ),
            201,
        )
        r = await admin.post(f"/api/v1/leave/{mine['id']}/decide", json={"decision": "approve"})
        assert r.status_code == 403  # nobody approves their own leave
        await ok(await admin.post(f"/api/v1/leave/{lr['id']}/decide", json={"decision": "approve"}))
        cancelled = await ok(await t.post(f"/api/v1/leave/{lr['id']}/cancel"))
        assert cancelled["status"] == "cancelled"


async def test_dashboards_reflect_real_data_only(app) -> None:
    async with (
        make_client(app) as admin,
        make_client(app) as t,
        make_client(app) as st,
        make_client(app) as pa,
    ):
        w = await build_world(admin)
        d = await ok(await admin.get("/api/v1/dashboard/admin"))
        assert d["students_active"] == 4 and d["students_unenrolled"] == 0 and d["sections"] == 2
        assert d["sections_marked"] == 0 and {s["id"] for s in d["sections_unmarked"]} == {
            w.section_a,
            w.section_b,
        }
        assert d["attendance"]["total"] == 4 and d["attendance"]["marked"] == 0
        checklist = {c["id"]: c["done"] for c in d["setup_checklist"]}
        assert checklist["year"] and checklist["students"] and not checklist["timetable"]
        s = await ok(
            await admin.post("/api/v1/attendance/sessions", json={"section_id": w.section_a})
        )
        await ok(
            await admin.put(
                f"/api/v1/attendance/sessions/{s['id']}/records",
                json={
                    "records": [
                        {"student_id": w.students[0], "status": "absent"},
                        {"student_id": w.students[1], "status": "present"},
                    ]
                },
            )
        )
        d = await ok(await admin.get("/api/v1/dashboard/admin"))
        assert (
            d["sections_marked"] == 1
            and d["attendance"]["absent"] == 1
            and [a["label"] for a in d["absentees"]] == ["Anu Reddy"]
        )
        await as_teacher(t, w.teacher)
        td = await ok(await t.get("/api/v1/dashboard/teacher"))
        assert [s["section_id"] for s in td["sections"]] == [w.section_a] and td["sections"][0][
            "session_status"
        ] == "open"
        assert (await t.get("/api/v1/dashboard/admin")).status_code == 403
        await as_student(st, w)
        sd = await ok(await st.get("/api/v1/dashboard/student"))
        assert sd["today_status"] == "absent" and sd["attendance"]["absent"] == 1
        await as_parent(pa, w)
        pd = await ok(await pa.get("/api/v1/dashboard/parent"))
        assert [c["student_id"] for c in pd["children"]] == [w.students[0]] and pd["children"][0][
            "today_status"
        ] == "absent"


async def test_empty_school_dashboard_has_no_invented_numbers(app) -> None:
    from tests.helpers import login, seed_member, seed_school, use_school

    school = await seed_school()
    admin_p = await seed_member(school, "school_admin")
    async with make_client(app) as admin:
        await login(admin, admin_p)
        await use_school(admin, admin_p.memberships["school_admin"])
        d = await ok(await admin.get("/api/v1/dashboard/admin"))
        assert (
            d["students_active"] == 0
            and d["sections"] == 0
            and d["absentees"] == []
            and d["active_year"] is None
        )
        assert not any(c["done"] for c in d["setup_checklist"])


async def test_reports_json_csv_and_access(app) -> None:
    async with make_client(app) as admin, make_client(app) as t, make_client(app) as st:
        w = await build_world(admin)
        await ok(
            await admin.patch(
                f"/api/v1/school/students/{w.students[2]}", json={"full_name": '=HYPERLINK("x")'}
            )
        )
        rep = await ok(await admin.get("/api/v1/reports/students"))
        assert rep["columns"][0] == "Admission no." and len(rep["rows"]) == 4
        csv = await admin.get("/api/v1/reports/students", params={"format": "csv"})
        assert csv.status_code == 200 and csv.headers["content-type"].startswith("text/csv")
        assert "attachment;" in csv.headers["content-disposition"]
        assert "'=HYPERLINK" in csv.text and ",=HYPERLINK" not in csv.text
        s = await ok(
            await admin.post("/api/v1/attendance/sessions", json={"section_id": w.section_a})
        )
        await ok(
            await admin.put(
                f"/api/v1/attendance/sessions/{s['id']}/records",
                json={"records": [{"student_id": w.students[0], "status": "present"}]},
            )
        )
        month = school_today().strftime("%Y-%m")
        reg = await ok(
            await admin.get(
                "/api/v1/reports/attendance/monthly",
                params={"section_id": w.section_a, "month": month},
            )
        )
        assert reg["rows"][0][1] == "Anu Reddy" and "P" in reg["rows"][0]
        for path in (
            "/api/v1/reports/attendance/daily",
            "/api/v1/reports/attendance/class-summary",
            "/api/v1/reports/attendance/absence",
            "/api/v1/reports/leave",
            "/api/v1/reports/timetable",
            "/api/v1/reports/teacher-assignments",
        ):
            r = await admin.get(path)
            assert r.status_code == 200, (path, r.text)
        r = await admin.get(
            "/api/v1/reports/attendance/student", params={"student_id": w.students[0]}
        )
        assert r.status_code == 200 and r.json()["rows"][0][3] == "present"
        await as_teacher(t, w.teacher)
        assert (
            await t.get("/api/v1/reports/class-list", params={"section_id": w.section_a})
        ).status_code == 200
        assert (
            await t.get("/api/v1/reports/class-list", params={"section_id": w.section_b})
        ).status_code == 403
        assert (await t.get("/api/v1/reports/students")).status_code == 403
        await as_student(st, w)
        assert (
            await st.get("/api/v1/reports/class-list", params={"section_id": w.section_a})
        ).status_code == 403
