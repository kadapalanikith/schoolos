"""The M3 paths the mobile app uses, over its bearer-token sessions instead of web cookies."""

import pytest

from tests.m2_helpers import ok
from tests.m3_helpers import (
    PDF,
    V1,
    b64,
    code,
    entry,
    finished_exam,
    make_exam,
    open_school,
    sitting_of,
    soon,
)


@pytest.fixture
async def phones(app):  # type: ignore[no-untyped-def]
    s = await open_school(app, kind="mobile")
    assert all("authorization" in c.headers for c in (s.teacher, s.student, s.parent))
    yield s, s.teacher, s.student, s.parent
    await s.close()


async def test_assignment_from_phone_to_phone(phones) -> None:  # type: ignore[no-untyped-def]
    s, teacher, student, parent = phones
    body = {
        "section_id": s.w.section_a,
        "subject_id": s.w.subjects[0],
        "title": "Fractions worksheet",
        "instructions": "Solve questions 1 to 10.",
        "due_at": soon(days=3),
        "max_marks": 20,
    }
    a = (await ok(await teacher.post(f"{V1}/assignments", json=body), 201))["id"]
    mine, kids = f"{V1}/me/assignments", f"{V1}/me/children/{s.w.students[0]}/assignments"
    assert await ok(await student.get(mine)) == []
    await ok(await teacher.post(f"{V1}/assignments/{a}/publish"))
    assert [x["id"] for x in await ok(await student.get(mine))] == [a]
    assert len(await ok(await parent.get(kids))) == 1

    await ok(await student.put(f"{mine}/{a}/submission", json={"body": "My answer"}))
    upload = {"file_name": "work.pdf", "content_base64": b64(PDF)}
    out = await ok(await student.post(f"{mine}/{a}/files", json=upload), 201)
    f = out["work"]["files"][0]
    await ok(await student.post(f"{mine}/{a}/submit"))
    assert (await student.get(f"{V1}/academic-files/{f['id']}")).content == PDF
    assert (await teacher.get(f"{V1}/academic-files/{f['id']}")).content == PDF
    assert (await parent.get(f"{V1}/academic-files/{f['id']}")).status_code == 404
    # A role can't use another role's screens by calling its endpoints.
    assert (await parent.post(f"{mine}/{a}/submit")).status_code == 403
    assert (await student.post(f"{V1}/assignments", json=body)).status_code == 403


async def test_results_and_cards_on_the_phone(phones) -> None:  # type: ignore[no-untyped-def]
    s, teacher, student, parent = phones
    child = f"{V1}/me/children/{s.w.students[0]}"
    d = await make_exam(s, "Draft marks")
    register = f"{V1}/marks/registers/{sitting_of(d, s.w.subjects[0], s.w.section_a)}"
    await ok(await teacher.put(register, json={"entries": [entry(s.w.students[0], 45)]}))
    stale = await teacher.put(register, json={"entries": [entry(s.w.students[0], 40)]})
    assert code(stale) == "409 marks_changed"
    assert await ok(await student.get(f"{V1}/me/results")) == []
    assert await ok(await parent.get(f"{child}/results")) == []
    assert (await student.get(register)).status_code in (403, 404)

    done = await finished_exam(s, "Unit test 1", start_hour=10)
    assert [r["percent"] for r in await ok(await student.get(f"{V1}/me/results"))] == [75]
    assert [r["percent"] for r in await ok(await parent.get(f"{child}/results"))] == [75]
    runs = f"{V1}/report-cards/runs"
    body = {
        "section_id": s.w.section_a,
        "title": "Term 1",
        "exams": [{"exam_id": done["exam"]["id"], "weight": 100}],
    }
    run = await ok(await s.admin.post(runs, json=body), 201)
    card = next(c["id"] for c in run["cards"] if c["student_id"] == s.w.students[0])
    pdf = f"{V1}/report-cards/{card}/pdf"
    assert (await student.get(pdf)).status_code == 404
    assert (await parent.get(pdf)).status_code == 404
    for step in ("send", "publish"):
        await ok(await s.admin.post(f"{runs}/{run['run']['id']}/{step}"))
    for c in (student, parent):
        assert (await c.get(pdf)).content.startswith(b"%PDF-")
    other = next(c["id"] for c in run["cards"] if c["student_id"] != s.w.students[0])
    assert (await parent.get(f"{V1}/report-cards/{other}/pdf")).status_code == 404

    # Signing out on the phone ends access with the token it still holds.
    await student.post(f"{V1}/auth/logout")
    assert (await student.get(f"{V1}/me/results")).status_code == 401
