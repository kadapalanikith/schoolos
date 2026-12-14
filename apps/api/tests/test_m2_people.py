"""D/E. Staff directory, employee IDs, staff profiles and the guardian directory."""

import asyncio

import pytest

from tests.helpers import make_client
from tests.m2_helpers import as_parent, as_teacher, build_world, ok

pytestmark = pytest.mark.db


async def test_staff_directory_profiles_and_employee_ids(app) -> None:
    async with make_client(app) as admin, make_client(app) as t:
        w = await build_world(admin)
        await ok(
            await admin.patch(
                "/api/v1/school/settings",
                json={"employee_prefix": "EMP-", "employee_next_number": 7},
            )
        )
        page = await ok(await admin.get("/api/v1/school/staff?role=teacher"))
        teachers = {r["full_name"]: r for r in page["items"]}
        assert {w.teacher.full_name, w.teacher2.full_name, w.outsider_teacher.full_name} <= set(
            teachers
        )
        row = teachers[w.teacher.full_name]
        assert row["class_teacher_of"] and row["subject_count"] == 1
        assert (
            row["email_masked"] and "@" in row["email_masked"] and w.teacher.email not in str(row)
        )
        mid = row["membership_id"]

        # Concurrent allocations never hand out the same number.
        others = [
            teachers[w.teacher2.full_name]["membership_id"],
            teachers[w.outsider_teacher.full_name]["membership_id"],
        ]
        results = await asyncio.gather(
            *(admin.post(f"/api/v1/school/staff/{m}/employee-id") for m in [mid, *others])
        )
        ids = [r.json()["employee_id"] for r in results if r.status_code == 200]
        assert len(ids) == 3 and len(set(ids)) == 3 and all(i.startswith("EMP-") for i in ids)
        again = await admin.post(f"/api/v1/school/staff/{mid}/employee-id")
        assert again.status_code == 409 and again.json()["error"]["code"] == "employee_id_set"

        # A manual ID that collides (case-insensitively) with another member's is refused.
        taken = next(r.json()["employee_id"] for r in results[1:] if r.status_code == 200)
        clash = await admin.patch(
            f"/api/v1/school/staff/{mid}/profile", json={"employee_id": taken.lower()}
        )
        assert clash.status_code == 409

        d = await ok(
            await admin.patch(
                f"/api/v1/school/staff/{mid}/profile",
                json={"designation": "PGT Mathematics", "joined_on": "2020-06-01"},
            )
        )
        assert d["designation"] == "PGT Mathematics" and d["assignments"]
        bad = await admin.patch(
            f"/api/v1/school/staff/{mid}/profile",
            json={"joined_on": "2020-06-01", "left_on": "2019-01-01"},
        )
        assert bad.status_code == 422
        assert (
            await admin.patch(f"/api/v1/school/staff/{mid}/profile", json={"salary": 1})
        ).status_code == 422  # strict input

        await as_teacher(t, w.teacher)
        assert (await t.get("/api/v1/school/staff")).status_code == 403
        assert (
            await t.patch(f"/api/v1/school/staff/{mid}/profile", json={"designation": "Head"})
        ).status_code == 403


async def test_guardian_directory_is_admin_only_and_shows_links(app) -> None:
    async with make_client(app) as admin, make_client(app) as p, make_client(app) as t:
        w = await build_world(admin)
        page = await ok(await admin.get("/api/v1/school/guardians?link_status=verified"))
        entry = next(e for e in page["items"] if e["full_name"] == w.parent.full_name)
        assert [c["student_id"] for c in entry["children"]] == [w.students[0]]
        assert entry["phone_masked"] and w.parent.phone not in str(entry)
        await as_parent(p, w)
        assert (await p.get("/api/v1/school/guardians")).status_code == 403
        await as_teacher(t, w.teacher)
        assert (await t.get("/api/v1/school/guardians")).status_code == 403


async def test_other_school_staff_are_not_found(app) -> None:
    async with make_client(app) as a1, make_client(app) as a2:
        w1 = await build_world(a1)
        await build_world(a2)
        mid = w1.teacher.memberships["teacher"]
        assert (await a2.get(f"/api/v1/school/staff/{mid}")).status_code == 404
        assert (await a2.post(f"/api/v1/school/staff/{mid}/employee-id")).status_code == 404
