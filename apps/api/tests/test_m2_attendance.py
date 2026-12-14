"""G. Manual attendance: assignment-scoped access, bulk marking, closing, corrections with
reasons, summaries and visibility for students and parents."""

import asyncio
from datetime import timedelta

import pytest

from tests.helpers import make_client, owner_sql
from tests.m2_helpers import as_parent, as_student, as_teacher, build_world, ok, school_today

pytestmark = pytest.mark.db


async def test_teachers_take_attendance_only_for_assigned_sections(app) -> None:
    async with (
        make_client(app) as admin,
        make_client(app) as t,
        make_client(app) as o,
        make_client(app) as st,
    ):
        w = await build_world(admin)
        await as_teacher(t, w.teacher)
        s = await ok(await t.post("/api/v1/attendance/sessions", json={"section_id": w.section_a}))
        assert s["counts"]["total"] == 3 and len(s["roster"]) == 3 and s["can_edit"] is True
        again = await ok(
            await t.post("/api/v1/attendance/sessions", json={"section_id": w.section_a})
        )
        assert again["id"] == s["id"]  # idempotent
        assert (
            await t.post("/api/v1/attendance/sessions", json={"section_id": w.section_b})
        ).status_code == 403
        assert (
            await t.get(f"/api/v1/attendance/sections/{w.section_b}/summary")
        ).status_code == 403
        await as_teacher(o, w.outsider_teacher)
        assert (await o.get(f"/api/v1/attendance/sessions/{s['id']}")).status_code == 403
        assert (
            await o.put(
                f"/api/v1/attendance/sessions/{s['id']}/records",
                json={"records": [{"student_id": w.students[0], "status": "present"}]},
            )
        ).status_code == 403
        await as_student(st, w)
        assert (
            await st.post("/api/v1/attendance/sessions", json={"section_id": w.section_a})
        ).status_code == 403


async def test_concurrent_open_creates_one_register(app) -> None:
    async with make_client(app) as admin:
        w = await build_world(admin)
        results = await asyncio.gather(
            *(
                admin.post("/api/v1/attendance/sessions", json={"section_id": w.section_a})
                for _ in range(5)
            )
        )
        ids = {r.json()["id"] for r in results if r.status_code == 200}
        assert len(ids) == 1 and all(r.status_code in (200, 409) for r in results)


async def test_date_rules(app) -> None:
    async with make_client(app) as admin, make_client(app) as t:
        w = await build_world(admin)
        today = school_today()
        await as_teacher(t, w.teacher)
        r = await t.post(
            "/api/v1/attendance/sessions",
            json={"section_id": w.section_a, "session_date": str(today + timedelta(days=1))},
        )
        assert r.status_code == 422 and r.json()["error"]["code"] == "future_date"
        r = await t.post(
            "/api/v1/attendance/sessions",
            json={"section_id": w.section_a, "session_date": str(today - timedelta(days=20))},
        )
        assert r.status_code == 403 and r.json()["error"]["code"] == "too_old"
        await ok(
            await admin.post(
                "/api/v1/attendance/sessions",
                json={"section_id": w.section_a, "session_date": str(today - timedelta(days=20))},
            )
        )
        r = await t.post(
            "/api/v1/attendance/sessions",
            json={"section_id": w.section_a, "period_id": w.subjects[0]},
        )
        assert r.status_code == 422 and r.json()["error"]["code"] == "daily_mode"


async def test_bulk_mark_close_and_corrections(app) -> None:
    async with make_client(app) as admin, make_client(app) as t:
        w = await build_world(admin)
        await as_teacher(t, w.teacher)
        s = await ok(await t.post("/api/v1/attendance/sessions", json={"section_id": w.section_a}))
        r = await t.put(
            f"/api/v1/attendance/sessions/{s['id']}/records",
            json={"records": [{"student_id": w.students[3], "status": "present"}]},
        )
        assert r.status_code == 422 and r.json()["error"]["code"] == "not_on_register"
        s = await ok(
            await t.put(
                f"/api/v1/attendance/sessions/{s['id']}/records",
                json={
                    "records": [
                        {"student_id": w.students[0], "status": "present"},
                        {"student_id": w.students[1], "status": "late", "note": "Bus delay"},
                    ]
                },
            )
        )
        assert s["counts"] == {
            "total": 3,
            "marked": 2,
            "present": 1,
            "absent": 0,
            "late": 1,
            "excused": 0,
        }
        s = await ok(await t.post(f"/api/v1/attendance/sessions/{s['id']}/close", json={}))
        auto = next(e for e in s["roster"] if e["student_id"] == w.students[2])
        assert (
            s["status"] == "closed"
            and auto["record"]["status"] == "absent"
            and auto["record"]["source"] == "auto_absent"
        )
        r = await t.put(
            f"/api/v1/attendance/sessions/{s['id']}/records",
            json={"records": [{"student_id": w.students[2], "status": "present"}]},
        )
        assert r.status_code == 422 and r.json()["error"]["code"] == "reason_required"
        s = await ok(
            await t.put(
                f"/api/v1/attendance/sessions/{s['id']}/records",
                json={
                    "records": [{"student_id": w.students[2], "status": "present"}],
                    "reason": "Arrived after roll call, verified at office",
                },
            )
        )
        assert (
            s["corrections"][0]["from_status"] == "absent"
            and s["corrections"][0]["to_status"] == "present"
        )
        rec = next(e for e in s["roster"] if e["student_id"] == w.students[0])["record"]
        s = await ok(
            await admin.post(
                f"/api/v1/attendance/records/{rec['id']}/correct",
                json={"status": "absent", "reason": "Left at 9:05 — parent pick-up"},
            )
        )
        assert len(s["corrections"]) == 2
    rows = await owner_sql(
        "SELECT action FROM audit_events WHERE school_id = :s AND action LIKE 'attendance.%'",
        {"s": str(w.school)},
        scope="platform",
    )
    actions = [r[0] for r in rows]
    assert {
        "attendance.session_opened",
        "attendance.marked",
        "attendance.session_closed",
        "attendance.corrected",
    } <= set(actions)


async def test_summaries_and_visibility(app) -> None:
    async with make_client(app) as admin, make_client(app) as st, make_client(app) as pa:
        w = await build_world(admin)
        today = school_today()
        for days_ago, status in ((3, "present"), (2, "absent"), (1, "late"), (0, "present")):
            s = await ok(
                await admin.post(
                    "/api/v1/attendance/sessions",
                    json={
                        "section_id": w.section_a,
                        "session_date": str(today - timedelta(days=days_ago)),
                    },
                )
            )
            await ok(
                await admin.put(
                    f"/api/v1/attendance/sessions/{s['id']}/records",
                    json={"records": [{"student_id": w.students[0], "status": status}]},
                )
            )
        summary = await ok(await admin.get(f"/api/v1/attendance/sections/{w.section_a}/summary"))
        anu = next(r for r in summary["rows"] if r["student_id"] == w.students[0])
        assert anu["summary"]["percent"] == 75.0 and anu["below_threshold"] is False
        await as_student(st, w)
        mine = await ok(await st.get("/api/v1/me/attendance"))
        assert mine["summary"]["total"] == 4 and mine["summary"]["absent"] == 1
        assert (await st.get(f"/api/v1/attendance/students/{w.students[1]}")).status_code == 404
        await as_parent(pa, w)
        child = await ok(await pa.get(f"/api/v1/attendance/students/{w.students[0]}"))
        assert child["summary"]["percent"] == 75.0
        assert (await pa.get(f"/api/v1/attendance/students/{w.students[1]}")).status_code == 404
        assert (
            await pa.get(f"/api/v1/attendance/sections/{w.section_a}/summary")
        ).status_code == 403
        overview = await ok(await admin.get("/api/v1/attendance/overview"))
        a = next(r for r in overview["rows"] if r["section_id"] == w.section_a)
        assert a["session_status"] == "open" and a["counts"]["present"] == 1


async def test_period_mode_needs_a_lesson_period(app) -> None:
    async with make_client(app) as admin:
        w = await build_world(admin, attendance_mode="period")
        r = await admin.post("/api/v1/attendance/sessions", json={"section_id": w.section_a})
        assert r.status_code == 422 and r.json()["error"]["code"] == "period_required"
        p1 = await ok(
            await admin.post(
                "/api/v1/school/timetable/periods",
                json={"sequence": 1, "name": "P1", "starts_at": "09:00", "ends_at": "09:40"},
            ),
            201,
        )
        s1 = await ok(
            await admin.post(
                "/api/v1/attendance/sessions",
                json={"section_id": w.section_a, "period_id": p1["id"]},
            )
        )
        assert s1["period_name"] == "P1"
