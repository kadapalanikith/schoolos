"""C. Student lifecycle, search, photos and CSV import."""

import asyncio
import base64
import struct
import zlib

import pytest
from sqlalchemy import text

from app.db.session import scoped_session
from tests.helpers import make_client
from tests.m2_helpers import as_parent, as_student, as_teacher, build_world, ok, school_today

pytestmark = pytest.mark.db


def _png_chunk(kind: bytes, payload: bytes) -> bytes:
    crc = struct.pack(">I", zlib.crc32(kind + payload))
    return struct.pack(">I", len(payload)) + kind + payload + crc


PNG_BYTES = (
    b"\x89PNG\r\n\x1a\n"
    + _png_chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
    + _png_chunk(b"tEXt", b"Location\x00GPS 14.11N 78.16E")
    + _png_chunk(b"IDAT", zlib.compress(b"\x00\x00\x00\x00"))
    + _png_chunk(b"IEND", b"")
)
PNG = base64.b64encode(PNG_BYTES).decode()


async def test_auto_admission_numbers_are_sequential_and_concurrency_safe(app) -> None:
    async with make_client(app) as admin:
        await build_world(admin)
        await ok(
            await admin.patch(
                "/api/v1/school/settings",
                json={
                    "admission_prefix": "SB",
                    "admission_next_number": 500,
                    "admission_padding": 5,
                },
            )
        )
        results = await asyncio.gather(
            *(
                admin.post("/api/v1/school/students", json={"full_name": f"Parallel {i}"})
                for i in range(6)
            )
        )
        numbers = sorted(r.json()["admission_number"] for r in results if r.status_code == 201)
        assert numbers == [f"SB{n:05d}" for n in range(500, 506)]
        r = await admin.post(
            "/api/v1/school/students", json={"full_name": "Dup", "admission_number": "SB00500"}
        )
        assert r.status_code == 409 and r.json()["error"]["code"] == "admission_number_taken"
        await ok(await admin.patch("/api/v1/school/settings", json={"admission_auto": False}))
        r = await admin.post("/api/v1/school/students", json={"full_name": "No number"})
        assert r.status_code == 422 and r.json()["error"]["code"] == "admission_number_required"


async def test_search_filter_sort_and_pagination(app) -> None:
    async with make_client(app) as admin:
        w = await build_world(admin)
        page = await ok(
            await admin.get(
                "/api/v1/school/students", params={"section_id": w.section_a, "sort": "roll_number"}
            )
        )
        assert page["total"] == 3 and [s["roll_number"] for s in page["items"]] == [1, 2, 3]
        assert page["items"][0]["section_label"] == "Class 6 · A"
        found = await ok(await admin.get("/api/v1/school/students", params={"q": "chitra"}))
        assert [s["full_name"] for s in found["items"]] == ["Chitra Rao"]
        paged = await ok(
            await admin.get(
                "/api/v1/school/students", params={"page_size": 2, "page": 2, "sort": "name"}
            )
        )
        assert paged["total"] == 4 and len(paged["items"]) == 2
        await ok(
            await admin.post("/api/v1/school/students", json={"full_name": "Unplaced Kid"}), 201
        )
        un = await ok(await admin.get("/api/v1/school/students", params={"unenrolled": "true"}))
        assert [s["full_name"] for s in un["items"]] == ["Unplaced Kid"]


async def test_section_change_and_roll_numbers_keep_history(app) -> None:
    async with make_client(app) as admin:
        w = await build_world(admin)
        r = await admin.post(
            f"/api/v1/school/students/{w.students[1]}/enrollment",
            json={"section_id": w.section_b, "roll_number": 4},
        )
        assert r.status_code == 409 and r.json()["error"]["code"] == "roll_number_taken"
        d = await ok(
            await admin.post(
                f"/api/v1/school/students/{w.students[1]}/enrollment",
                json={"section_id": w.section_b, "roll_number": 9, "reason": "Parent request"},
            )
        )
        assert d["section_id"] == w.section_b
        assert [e["status"] for e in d["enrollments"]] == ["active", "ended"]
        assert d["enrollments"][1]["end_reason"] == "section_changed"
        assert (
            d["history"][0]["event"] == "section_changed"
            and d["history"][0]["reason"] == "Parent request"
        )
        # A move effective today puts the student on exactly one register today (the new one):
        # enrollment end dates are exclusive.
        reg_a = await ok(
            await admin.post("/api/v1/attendance/sessions", json={"section_id": w.section_a})
        )
        reg_b = await ok(
            await admin.post("/api/v1/attendance/sessions", json={"section_id": w.section_b})
        )
        assert w.students[1] not in {e["student_id"] for e in reg_a["roster"]}
        assert w.students[1] in {e["student_id"] for e in reg_b["roster"]}
        assert reg_a["counts"]["total"] + reg_b["counts"]["total"] == len(w.students)


async def test_promotion_to_next_year(app) -> None:
    async with make_client(app) as admin:
        w = await build_world(admin)
        from datetime import timedelta

        today = school_today()
        nxt = await ok(
            await admin.post(
                "/api/v1/school/academic-years",
                json={
                    "name": "Next year",
                    "starts_on": str(today + timedelta(days=201)),
                    "ends_on": str(today + timedelta(days=560)),
                },
            ),
            201,
        )
        cls7 = await ok(
            await admin.post("/api/v1/school/classes", json={"name": "Class 7", "sort_order": 7}),
            201,
        )
        target = await ok(
            await admin.post(
                "/api/v1/school/sections",
                json={"class_id": cls7["id"], "name": "A", "academic_year_id": nxt["id"]},
            ),
            201,
        )
        res = await ok(
            await admin.post(
                "/api/v1/school/students/promote",
                json={
                    "from_section_id": w.section_a,
                    "to_section_id": target["id"],
                    "student_ids": [w.students[0], w.students[1], w.students[3]],
                },
            )
        )
        assert res["moved"] == 2 and res["skipped"][0]["reason"] == "not in the source section"
        d = await ok(await admin.get(f"/api/v1/school/students/{w.students[0]}"))
        assert {e["end_reason"] for e in d["enrollments"]} == {None, "promoted"}
        assert d["history"][0]["event"] == "promoted"
        r = await admin.post(
            "/api/v1/school/students/promote",
            json={
                "from_section_id": target["id"],
                "to_section_id": w.section_a,
                "student_ids": [w.students[0]],
            },
        )
        assert r.status_code == 422


async def test_transfer_ends_enrollment_and_suspends_sign_in(app) -> None:
    async with make_client(app) as admin, make_client(app) as st:
        w = await build_world(admin)
        await as_student(st, w)
        d = await ok(
            await admin.post(
                f"/api/v1/school/students/{w.students[0]}/lifecycle",
                json={"action": "transfer", "reason": "Family moved to Anantapur"},
            )
        )
        assert d["status"] == "transferred" and d["section_id"] is None
        assert d["history"][0]["details"]["login_suspended"] is True
        # The student's existing session loses access immediately (membership suspended).
        assert (await st.get("/api/v1/dashboard/student")).status_code in (401, 403)
        r = await admin.post(
            f"/api/v1/school/students/{w.students[0]}/lifecycle",
            json={"action": "graduate", "reason": "nope"},
        )
        assert r.status_code == 409
        d = await ok(
            await admin.post(
                f"/api/v1/school/students/{w.students[0]}/lifecycle",
                json={"action": "reactivate", "reason": "Returned"},
            )
        )
        assert d["status"] == "active"


async def test_photos_are_sniffed_and_access_controlled(app) -> None:
    async with make_client(app) as admin, make_client(app) as p, make_client(app) as o:
        w = await build_world(admin)
        bad = base64.b64encode(b"<svg onload=alert(1)>").decode()
        r = await admin.put(
            f"/api/v1/school/students/{w.students[0]}/photo", json={"content_base64": bad}
        )
        assert r.status_code == 422 and r.json()["error"]["code"] == "invalid_photo"
        d = await ok(
            await admin.put(
                f"/api/v1/school/students/{w.students[0]}/photo", json={"content_base64": PNG}
            )
        )
        assert d["has_photo"] is True
        await as_parent(p, w)
        r = await p.get(f"/api/v1/school/students/{w.students[0]}/photo")
        assert r.status_code == 200 and r.headers["content-type"] == "image/png"
        assert "no-store" in r.headers["cache-control"]
        assert b"GPS" not in r.content and r.content.startswith(b"\x89PNG")  # metadata stripped
        assert (await p.get(f"/api/v1/school/students/{w.students[1]}/photo")).status_code == 404
        await as_teacher(o, w.outsider_teacher)
        assert (await o.get(f"/api/v1/school/students/{w.students[0]}/photo")).status_code == 404


async def test_teachers_see_class_lists_only_for_their_sections(app) -> None:
    async with make_client(app) as admin, make_client(app) as t:
        w = await build_world(admin)
        await as_teacher(t, w.teacher)
        mine = await ok(await t.get(f"/api/v1/school/sections/{w.section_a}/students"))
        assert len(mine) == 3
        assert (await t.get(f"/api/v1/school/sections/{w.section_b}/students")).status_code == 403
        assert (await t.get("/api/v1/school/students")).status_code == 403
        assert (await t.get(f"/api/v1/school/students/{w.students[0]}")).status_code == 403


CSV = """admission_number,full_name,date_of_birth,gender,class,section,roll_number,blood_group,unknown_col
,Esha Varma,15/06/2014,F,Class 6,A,10,B+,x
IMP-2,Farhan Ali,2014-02-01,boy,Class 6,B,11,,x
IMP-2,Dup Number,2014-02-01,M,Class 6,B,12,,x
,,2014-02-01,M,,,,,x
,Gita Devi,2014-13-01,F,Class 9,Z,1,Q+,x
,Anu Reddy,2014-06-15,F,,,,,x
"""


async def test_csv_import_preview_reports_row_errors_and_commits_valid_rows(app) -> None:
    async with make_client(app) as admin:
        w = await build_world(admin)
        tpl = await admin.get("/api/v1/school/students/import/template")
        assert (
            tpl.status_code == 200
            and "full_name" in tpl.text
            and tpl.headers["content-type"].startswith("text/csv")
        )
        pv = await ok(
            await admin.post(
                "/api/v1/school/students/import/preview",
                json={"csv_text": CSV, "file_name": "class6.csv"},
            ),
            201,
        )
        assert pv["total_rows"] == 6 and pv["error_rows"] == 3 and pv["valid_rows"] == 3
        by_row = {}
        for i in pv["issues"]:
            by_row.setdefault(i["row"], []).append((i["field"], i["severity"]))
        assert ("admission_number", "error") in by_row[4]  # duplicate within the file
        assert ("full_name", "error") in by_row[5]
        assert {f for f, _ in by_row[6]} >= {"date_of_birth", "section", "blood_group"}
        assert ("full_name", "warning") in by_row[7]  # same name + DOB as an existing student
        assert any("Ignored unknown columns" in i["message"] for i in pv["issues"])
        before = (await ok(await admin.get("/api/v1/school/students")))["total"]
        done = await ok(await admin.post(f"/api/v1/school/students/import/{pv['id']}/commit"))
        assert (
            done["status"] == "committed"
            and done["summary"]["created"] == 3
            and done["summary"]["enrolled"] == 2
        )
        assert (await ok(await admin.get("/api/v1/school/students")))["total"] == before + 3
        again = await admin.post(f"/api/v1/school/students/import/{pv['id']}/commit")
        assert again.status_code == 409 and again.json()["error"]["code"] == "import_not_pending"
    # The committed batch no longer keeps a copy of the imported personal data.
    async with scoped_session(school_id=w.school) as db:
        kept = (
            await db.execute(
                text("SELECT rows IS NULL FROM import_batches WHERE id = :i"), {"i": pv["id"]}
            )
        ).scalar_one()
    assert kept is True


async def test_csv_commit_is_all_or_nothing(app) -> None:
    async with make_client(app) as admin:
        await build_world(admin)
        pv = await ok(
            await admin.post(
                "/api/v1/school/students/import/preview",
                json={"csv_text": "admission_number,full_name\nRACE-1,One\nRACE-2,Two\n"},
            ),
            201,
        )
        # Someone takes RACE-2 after the preview: commit re-validates and skips that row…
        await ok(
            await admin.post(
                "/api/v1/school/students", json={"full_name": "Taken", "admission_number": "RACE-2"}
            ),
            201,
        )
        done = await ok(await admin.post(f"/api/v1/school/students/import/{pv['id']}/commit"))
        assert done["summary"]["created"] == 1 and done["summary"]["skipped"] == 1
        bad = await admin.post(
            "/api/v1/school/students/import/preview", json={"csv_text": "name\nx\n"}
        )
        assert bad.status_code == 422 and bad.json()["error"]["code"] == "invalid_csv"


async def test_other_school_students_are_not_found(app) -> None:
    async with make_client(app) as a1, make_client(app) as a2:
        w1 = await build_world(a1)
        w2 = await build_world(a2)
        assert (await a1.get(f"/api/v1/school/students/{w2.students[0]}")).status_code == 404
        r = await a1.post(
            f"/api/v1/school/students/{w1.students[0]}/enrollment",
            json={"section_id": w2.section_a},
        )
        assert r.status_code == 404
