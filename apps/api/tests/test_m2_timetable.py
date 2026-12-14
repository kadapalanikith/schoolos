"""F. Timetable: conflict detection with explanations, database-enforced double-booking
rules under concurrency, immutable published versions, and role-scoped views."""

import asyncio

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError

from app.db.session import scoped_session
from tests.helpers import make_client
from tests.m2_helpers import World, as_parent, as_student, as_teacher, build_world, ok, school_today

pytestmark = pytest.mark.db


async def setup_timetable(admin, w: World) -> dict:  # type: ignore[no-untyped-def]
    p1 = await ok(
        await admin.post(
            "/api/v1/school/timetable/periods",
            json={"sequence": 1, "name": "Period 1", "starts_at": "09:00", "ends_at": "09:45"},
        ),
        201,
    )
    p2 = await ok(
        await admin.post(
            "/api/v1/school/timetable/periods",
            json={"sequence": 2, "name": "Period 2", "starts_at": "09:45", "ends_at": "10:30"},
        ),
        201,
    )
    brk = await ok(
        await admin.post(
            "/api/v1/school/timetable/periods",
            json={
                "sequence": 3,
                "name": "Break",
                "starts_at": "10:30",
                "ends_at": "10:45",
                "kind": "break",
            },
        ),
        201,
    )
    room = await ok(
        await admin.post("/api/v1/school/rooms", json={"name": "Room 101", "capacity": 40}), 201
    )
    v = await ok(
        await admin.post("/api/v1/school/timetable/versions", json={"name": "Term 1"}), 201
    )
    return {"p1": p1["id"], "p2": p2["id"], "break": brk["id"], "room": room["id"], "v": v["id"]}


def slot(w: World, t: dict, **kw) -> dict:  # type: ignore[no-untyped-def]
    base = {
        "weekday": school_today().isoweekday(),
        "period_id": t["p1"],
        "section_id": w.section_a,
        "subject_id": w.subjects[0],
        "teacher_membership_id": str(w.teacher.memberships["teacher"]),
    }
    base.update(kw)
    return base


async def test_conflicts_are_explained_before_saving(app) -> None:
    async with make_client(app) as admin:
        w = await build_world(admin)
        t = await setup_timetable(admin, w)
        await ok(
            await admin.post(
                f"/api/v1/school/timetable/versions/{t['v']}/slots",
                json=slot(w, t, room_id=t["room"]),
            ),
            201,
        )
        # Same teacher, other section, same period → teacher conflict.
        r = await admin.post(
            f"/api/v1/school/timetable/versions/{t['v']}/slots",
            json=slot(w, t, section_id=w.section_b, subject_id=w.subjects[1]),
        )
        body = r.json()["error"]
        assert r.status_code == 409 and body["code"] == "timetable_conflict"
        kinds = {c["kind"] for c in body["details"]["conflicts"]}
        assert kinds == {"teacher"} and "already teaching Class 6 · A" in body["message"]
        # Section already busy, and the room too.
        check = await ok(
            await admin.post(
                f"/api/v1/school/timetable/versions/{t['v']}/check",
                json=slot(
                    w,
                    t,
                    teacher_membership_id=str(w.teacher2.memberships["teacher"]),
                    subject_id=w.subjects[1],
                    room_id=t["room"],
                ),
            )
        )
        assert check["ok"] is False and {c["kind"] for c in check["conflicts"]} == {
            "section",
            "room",
        }
        assert any(c["kind"] == "assignment" for c in check["warnings"])
        # Breaks can't hold lessons.
        r = await admin.post(
            f"/api/v1/school/timetable/versions/{t['v']}/slots",
            json=slot(w, t, period_id=t["break"]),
        )
        assert (
            r.status_code == 409
            and r.json()["error"]["details"]["conflicts"][0]["kind"] == "inactive"
        )


async def test_concurrent_double_booking_is_impossible(app) -> None:
    """Two admins book the same teacher at the same time: the database lets exactly one win."""
    async with make_client(app) as admin:
        w = await build_world(admin)
        t = await setup_timetable(admin, w)
        a = slot(w, t)
        b = slot(w, t, section_id=w.section_b, subject_id=w.subjects[1])
        results = await asyncio.gather(
            *(
                admin.post(f"/api/v1/school/timetable/versions/{t['v']}/slots", json=body)
                for body in (a, b, a, b)
            )
        )
        codes = sorted(r.status_code for r in results)
        assert codes == [201, 409, 409, 409], [r.text for r in results]
        assert all(
            r.json()["error"]["code"] == "timetable_conflict"
            for r in results
            if r.status_code == 409
        )


async def test_published_versions_are_immutable_history(app) -> None:
    async with make_client(app) as admin:
        w = await build_world(admin)
        t = await setup_timetable(admin, w)
        r = await admin.post(f"/api/v1/school/timetable/versions/{t['v']}/publish", json={})
        assert r.status_code == 409 and r.json()["error"]["code"] == "empty_timetable"
        s = await ok(
            await admin.post(f"/api/v1/school/timetable/versions/{t['v']}/slots", json=slot(w, t)),
            201,
        )
        await ok(await admin.post(f"/api/v1/school/timetable/versions/{t['v']}/publish", json={}))
        r = await admin.post(
            f"/api/v1/school/timetable/versions/{t['v']}/slots", json=slot(w, t, period_id=t["p2"])
        )
        assert r.status_code == 409 and r.json()["error"]["code"] == "not_draft"
        assert (await admin.delete(f"/api/v1/school/timetable/slots/{s['id']}")).status_code == 409
        # The trigger also stops a direct database write.
        with pytest.raises(DBAPIError):
            async with scoped_session(school_id=w.school) as db:
                await db.execute(text("DELETE FROM timetable_slots WHERE id = :i"), {"i": s["id"]})
        # Copy → edit → publish archives the previous version.
        v2 = await ok(
            await admin.post(
                "/api/v1/school/timetable/versions",
                json={"name": "Term 1 rev", "copy_from_version_id": t["v"]},
            ),
            201,
        )
        assert v2["slot_count"] == 1 and v2["based_on_version_id"] == t["v"]
        await ok(
            await admin.post(
                f"/api/v1/school/timetable/versions/{v2['id']}/slots",
                json=slot(w, t, period_id=t["p2"]),
            ),
            201,
        )
        await ok(await admin.post(f"/api/v1/school/timetable/versions/{v2['id']}/publish", json={}))
        versions = {
            v["id"]: v["status"]
            for v in await ok(await admin.get("/api/v1/school/timetable/versions"))
        }
        assert versions == {t["v"]: "archived", v2["id"]: "published"}


async def test_role_scoped_timetable_views(app) -> None:
    async with (
        make_client(app) as admin,
        make_client(app) as tc,
        make_client(app) as st,
        make_client(app) as pa,
        make_client(app) as o,
    ):
        w = await build_world(admin)
        t = await setup_timetable(admin, w)
        await ok(
            await admin.post(f"/api/v1/school/timetable/versions/{t['v']}/slots", json=slot(w, t)),
            201,
        )
        await ok(
            await admin.post(
                f"/api/v1/school/timetable/versions/{t['v']}/slots",
                json=slot(
                    w,
                    t,
                    section_id=w.section_b,
                    subject_id=w.subjects[1],
                    teacher_membership_id=str(w.teacher2.memberships["teacher"]),
                ),
            ),
            201,
        )
        await ok(await admin.post(f"/api/v1/school/timetable/versions/{t['v']}/publish", json={}))
        await as_teacher(tc, w.teacher)
        mine = await ok(await tc.get("/api/v1/me/timetable"))
        assert [s["section_id"] for s in mine["slots"]] == [w.section_a]
        await as_student(st, w)
        assert [
            s["section_id"] for s in (await ok(await st.get("/api/v1/me/timetable")))["slots"]
        ] == [w.section_a]
        await as_parent(pa, w)
        assert (await pa.get("/api/v1/me/timetable")).status_code == 422
        child = await ok(await pa.get("/api/v1/me/timetable", params={"student_id": w.students[0]}))
        assert len(child["slots"]) == 1
        assert (
            await pa.get("/api/v1/me/timetable", params={"student_id": w.students[3]})
        ).status_code == 404
        await as_teacher(o, w.outsider_teacher)
        assert (await ok(await o.get("/api/v1/me/timetable")))["slots"] == []
        assert (
            await tc.post(f"/api/v1/school/timetable/versions/{t['v']}/slots", json=slot(w, t))
        ).status_code == 403
        # A teacher timetabled into a section (no assignment) gets access to it.
        view = await ok(
            await admin.get(
                "/api/v1/school/timetable/view",
                params={"teacher_membership_id": str(w.teacher2.memberships["teacher"])},
            )
        )
        assert [s["section_label"] for s in view["slots"]] == ["Class 6 · B"]
