"""A/B. School configuration and academic structure through the API."""

from datetime import timedelta

import pytest

from tests.helpers import make_client, owner_sql
from tests.m2_helpers import as_parent, as_student, as_teacher, build_world, ok, school_today

pytestmark = pytest.mark.db


async def test_settings_update_is_validated_and_audited(app) -> None:
    async with make_client(app) as admin:
        w = await build_world(admin)
        r = await admin.patch(
            "/api/v1/school/settings", json={"day_starts_at": "15:00", "day_ends_at": "09:00"}
        )
        assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_hours"
        r = await admin.patch("/api/v1/school/settings", json={"working_days": [0, 8]})
        assert r.status_code == 422
        r = await admin.patch("/api/v1/school/settings", json={"school_id": str(w.school)})
        assert r.status_code == 422  # unknown fields rejected
        s = await ok(
            await admin.patch(
                "/api/v1/school/settings",
                json={"min_attendance_percent": 80, "admission_prefix": "SB/"},
            )
        )
        assert s["min_attendance_percent"] == 80 and s["admission_prefix"] == "SB/"
    rows = await owner_sql(
        "SELECT metadata FROM audit_events WHERE school_id = :s AND action = 'school.settings_updated' "
        "ORDER BY created_at DESC LIMIT 1",
        {"s": str(w.school)},
        scope="platform",
    )
    assert rows[0][0]["changes"]["min_attendance_percent"] == {"from": 75, "to": 80}


async def test_profile_update_accepts_real_timezones_only(app) -> None:
    async with make_client(app) as admin:
        await build_world(admin)
        assert (
            await admin.patch("/api/v1/school/profile", json={"timezone": "Mars/Base"})
        ).status_code == 422
        p = await ok(
            await admin.patch(
                "/api/v1/school/profile",
                json={"principal_name": "R. Sharma", "established_year": 1968},
            )
        )
        assert p["principal_name"] == "R. Sharma" and p["established_year"] == 1968


async def test_non_admins_cannot_change_configuration(app) -> None:
    async with (
        make_client(app) as admin,
        make_client(app) as t,
        make_client(app) as st,
        make_client(app) as p,
    ):
        w = await build_world(admin)
        await as_teacher(t, w.teacher)
        await as_student(st, w)
        await as_parent(p, w)
        for c in (t, st, p):
            assert (
                await c.patch("/api/v1/school/settings", json={"late_after_minutes": 1})
            ).status_code == 403
            assert (await c.post("/api/v1/school/classes", json={"name": "X"})).status_code == 403
            ctx = await ok(await c.get("/api/v1/school/context"))  # everyone sees today's context
            assert ctx["active_year"]["id"] == w.year["id"]


async def test_years_cannot_overlap_and_only_one_is_active(app) -> None:
    async with make_client(app) as admin:
        w = await build_world(admin)
        today = school_today()
        r = await admin.post(
            "/api/v1/school/academic-years",
            json={
                "name": "Overlap",
                "starts_on": str(today),
                "ends_on": str(today + timedelta(days=30)),
            },
        )
        assert r.status_code == 409 and r.json()["error"]["code"] == "year_overlap"
        nxt = await ok(
            await admin.post(
                "/api/v1/school/academic-years",
                json={
                    "name": "Next",
                    "starts_on": str(today + timedelta(days=201)),
                    "ends_on": str(today + timedelta(days=500)),
                },
            ),
            201,
        )
        r = await admin.post(f"/api/v1/school/academic-years/{nxt['id']}/activate")
        assert r.status_code == 409 and r.json()["error"]["code"] == "year_already_active"
        # Terms must sit inside the year and must not overlap each other.
        r = await admin.post(
            f"/api/v1/school/academic-years/{w.year['id']}/terms",
            json={
                "name": "T1",
                "starts_on": str(today - timedelta(days=300)),
                "ends_on": str(today),
            },
        )
        assert r.status_code == 422 and r.json()["error"]["code"] == "outside_year"
        await ok(
            await admin.post(
                f"/api/v1/school/academic-years/{w.year['id']}/terms",
                json={
                    "name": "T1",
                    "starts_on": str(today - timedelta(days=100)),
                    "ends_on": str(today),
                },
            ),
            201,
        )
        r = await admin.post(
            f"/api/v1/school/academic-years/{w.year['id']}/terms",
            json={
                "name": "T2",
                "starts_on": str(today),
                "ends_on": str(today + timedelta(days=10)),
            },
        )
        assert r.status_code == 409 and r.json()["error"]["code"] == "term_overlap"


async def test_closing_a_year_ends_enrollments_but_keeps_history(app) -> None:
    async with make_client(app) as admin:
        w = await build_world(admin)
        await ok(await admin.post(f"/api/v1/school/academic-years/{w.year['id']}/close"))
        detail = await ok(await admin.get(f"/api/v1/school/students/{w.students[0]}"))
        assert detail["enrollments"][0]["status"] == "ended"
        assert detail["enrollments"][0]["end_reason"] == "year_closed"
        r = await admin.post(
            "/api/v1/school/sections",
            json={"class_id": w.class_id, "name": "Z", "academic_year_id": w.year["id"]},
        )
        assert r.status_code == 409 and r.json()["error"]["code"] == "year_closed"


async def test_holidays_close_the_school(app) -> None:
    async with make_client(app) as admin, make_client(app) as t:
        w = await build_world(admin)
        today = school_today()
        ev = await ok(
            await admin.post(
                "/api/v1/school/calendar",
                json={
                    "title": "Local festival",
                    "kind": "holiday",
                    "starts_on": str(today),
                    "ends_on": str(today),
                },
            ),
            201,
        )
        ctx = await ok(await admin.get("/api/v1/school/context"))
        assert ctx["is_working_day"] is False and ctx["closure"] == "Local festival"
        await as_teacher(t, w.teacher)
        r = await t.post("/api/v1/attendance/sessions", json={"section_id": w.section_a})
        assert r.status_code == 409 and r.json()["error"]["code"] == "school_closed"
        await ok(await admin.post(f"/api/v1/school/calendar/{ev['id']}/cancel"))
        assert (await ok(await admin.get("/api/v1/school/context")))["is_working_day"] is True


async def test_structure_uniqueness_and_teacher_roles(app) -> None:
    async with make_client(app) as admin:
        w = await build_world(admin)
        r = await admin.post("/api/v1/school/classes", json={"name": "Class 6"})
        assert r.status_code == 409 and r.json()["error"]["code"] == "class_name_taken"
        r = await admin.post("/api/v1/school/sections", json={"class_id": w.class_id, "name": "A"})
        assert r.status_code == 409 and r.json()["error"]["code"] == "section_name_taken"
        r = await admin.post(
            "/api/v1/school/subjects", json={"code": "math", "name": "Maths again"}
        )
        assert r.status_code == 409 and r.json()["error"]["code"] == "subject_code_taken"
        r = await admin.patch(
            f"/api/v1/school/sections/{w.section_b}",
            json={"class_teacher_membership_id": str(w.parent.memberships["parent"])},
        )
        assert r.status_code == 422 and r.json()["error"]["code"] == "not_a_teacher"
        # One active teacher per section-subject; ending keeps the history row.
        r = await admin.post(
            "/api/v1/school/teaching-assignments",
            json={
                "section_id": w.section_a,
                "subject_id": w.subjects[0],
                "teacher_membership_id": str(w.teacher2.memberships["teacher"]),
            },
        )
        assert r.status_code == 409 and r.json()["error"]["code"] == "subject_already_assigned"
        current = await ok(
            await admin.get(
                "/api/v1/school/teaching-assignments", params={"section_id": w.section_a}
            )
        )
        await ok(await admin.post(f"/api/v1/school/teaching-assignments/{current[0]['id']}/end"))
        await ok(
            await admin.post(
                "/api/v1/school/teaching-assignments",
                json={
                    "section_id": w.section_a,
                    "subject_id": w.subjects[0],
                    "teacher_membership_id": str(w.teacher2.memberships["teacher"]),
                },
            ),
            201,
        )
        history = await ok(
            await admin.get(
                "/api/v1/school/teaching-assignments",
                params={"section_id": w.section_a, "include_ended": "true"},
            )
        )
        assert sorted(a["status"] for a in history) == ["active", "ended"]
        # Deactivation instead of deletion.
        sub = await ok(
            await admin.patch(
                f"/api/v1/school/subjects/{w.subjects[1]}", json={"status": "inactive"}
            )
        )
        assert sub["status"] == "inactive"


async def test_teacher_sees_only_own_teaching(app) -> None:
    async with make_client(app) as admin, make_client(app) as t, make_client(app) as o:
        w = await build_world(admin)
        await as_teacher(t, w.teacher)
        mine = await ok(await t.get("/api/v1/me/teaching"))
        assert [s["section_id"] for s in mine["sections"]] == [w.section_a]
        assert mine["sections"][0]["is_class_teacher"] is True
        await as_teacher(o, w.outsider_teacher)
        assert (await ok(await o.get("/api/v1/me/teaching")))["sections"] == []
        assert (await t.get("/api/v1/school/structure")).status_code == 403
