"""Assignments: creation -> submission -> review -> feedback, deadlines, files and access."""

import io
import uuid
import zipfile
from datetime import datetime, time, timedelta
from zoneinfo import ZoneInfo

import pytest
from sqlalchemy import text

from app.db.session import scoped_session
from tests.m2_helpers import ok
from tests.m3_helpers import PDF, V1, b64, code, open_school, soon

URL = f"{V1}/assignments"
MINE = f"{V1}/me/assignments"


@pytest.fixture
async def s(app):  # type: ignore[no-untyped-def]
    school = await open_school(app)
    yield school
    await school.close()


async def create(s, *, publish: bool = True, **extra) -> dict:  # type: ignore[no-untyped-def]
    body = {
        "section_id": s.w.section_a,
        "subject_id": s.w.subjects[0],
        "title": "Fractions worksheet",
        "instructions": "Solve questions 1 to 10.",
        "due_at": soon(days=3),
        "max_marks": 20,
        **extra,
    }
    a = await ok(await s.teacher.post(URL, json=body), 201)
    return await ok(await s.teacher.post(f"{URL}/{a['id']}/publish")) if publish else a


async def hand_in(s, aid: str, answer: str = "My answer") -> dict:  # type: ignore[no-untyped-def]
    await ok(await s.student.put(f"{MINE}/{aid}/submission", json={"body": answer}))
    return await ok(await s.student.post(f"{MINE}/{aid}/submit"))


async def submission_id(s, aid: str) -> str:  # type: ignore[no-untyped-def]
    rows = await ok(await s.teacher.get(f"{URL}/{aid}/submissions"))
    return next(r["submission_id"] for r in rows if r["student_id"] == s.w.students[0])


async def time_passes(s, aid: str, sql: str) -> None:  # type: ignore[no-untyped-def]
    async with scoped_session(school_id=s.w.school) as db:
        await db.execute(text(f"UPDATE assignments SET {sql} WHERE id = :a"), {"a": uuid.UUID(aid)})


async def test_creation_to_feedback(s) -> None:
    w = s.w
    draft = await create(s, publish=False)
    aid = draft["id"]
    f = await ok(
        await s.teacher.post(
            f"{URL}/{aid}/files",
            json={"file_name": "../work sheet.exe", "content_base64": b64(PDF)},
        ),
        201,
    )
    assert f["file_name"] == "work sheet.pdf"  # named after what it really is
    assert await ok(await s.student.get(MINE)) == []  # drafts are private
    assert (await s.student.get(f"{V1}/academic-files/{f['id']}")).status_code == 404
    await ok(await s.teacher.patch(f"{URL}/{aid}", json={"title": "Fractions, part 1"}))
    await ok(await s.teacher.post(f"{URL}/{aid}/publish"))

    [seen] = await ok(await s.student.get(MINE))
    assert seen["title"] == "Fractions, part 1" and seen["work"]["status"] == "not_started"
    r = await s.student.get(f"{V1}/academic-files/{f['id']}")
    assert r.content == PDF and r.headers["content-disposition"].startswith("attachment")
    assert r.headers["x-content-type-options"] == "nosniff"
    assert (await s.parent.get(f"{V1}/academic-files/{f['id']}")).status_code == 200

    assert code(await s.student.post(f"{MINE}/{aid}/submit")) == "422 nothing_to_submit"
    await ok(await s.student.put(f"{MINE}/{aid}/submission", json={"body": "First try"}))
    rows = await ok(await s.teacher.get(f"{URL}/{aid}/submissions"))
    assert len(rows) == 3 and rows[0]["status"] == "draft" and rows[0]["submission_id"] is None
    out = await ok(
        await s.student.post(
            f"{MINE}/{aid}/files", json={"file_name": "page.pdf", "content_base64": b64(PDF)}
        ),
        201,
    )
    own_file = out["work"]["files"][0]["id"]
    assert (
        await s.teacher.get(f"{V1}/academic-files/{own_file}")
    ).status_code == 404  # not handed in
    out = await ok(await s.student.post(f"{MINE}/{aid}/submit"))
    assert out["work"]["status"] == "submitted" and not out["work"]["is_late"]
    assert (
        code(await s.student.put(f"{MINE}/{aid}/submission", json={"body": "x"}))
        == "409 already_submitted"
    )

    # Taken back before the deadline, changed, handed in again.
    await ok(await s.student.post(f"{MINE}/{aid}/withdraw"))
    out = await hand_in(s, aid, "Second try")
    assert out["work"]["attempt"] == 2

    sid = await submission_id(s, aid)
    review = f"{V1}/submissions/{sid}/review"
    stale = {"action": "review", "attempt": 1, "marks": 15}
    assert code(await s.teacher.post(review, json=stale)) == "409 submission_changed"
    over = {"action": "review", "attempt": 2, "marks": 21}
    assert code(await s.teacher.post(review, json=over)) == "422 marks_above_maximum"
    assert (
        code(await s.teacher.post(review, json={"action": "return", "attempt": 2}))
        == "422 feedback_needed"
    )
    back = {"action": "return", "attempt": 2, "feedback": "Show your working."}
    await ok(await s.teacher.post(review, json=back))
    got = await ok(await s.student.get(f"{MINE}/{aid}"))
    assert got["work"]["status"] == "returned" and got["work"]["feedback"] == "Show your working."
    await hand_in(s, aid, "With working")
    good = {"action": "review", "attempt": 3, "marks": 18.5, "feedback": "Much clearer."}
    detail = await ok(await s.teacher.post(review, json=good))
    assert [h["event"] for h in reversed(detail["history"])] == [
        "submitted", "submitted", "returned", "submitted", "reviewed",
    ]  # fmt: skip
    assert [h["body"] for h in reversed(detail["history"]) if h["body"]] == [
        "First try", "Second try", "With working",
    ]  # fmt: skip
    got = await ok(await s.student.get(f"{MINE}/{aid}"))
    assert (got["work"]["status"], got["work"]["marks"]) == ("reviewed", 18.5)

    # The guardian follows along without the child's own answer or files.
    [child] = await ok(await s.parent.get(f"{V1}/me/children/{w.students[0]}/assignments"))
    assert child["work"]["feedback"] == "Much clearer." and child["work"]["marks"] == 18.5
    assert child["work"]["body"] is None and child["work"]["files"] == []
    assert (await s.parent.get(f"{V1}/academic-files/{own_file}")).status_code == 404
    policy = {"parents_see_feedback": False}
    await ok(await s.admin.patch(f"{V1}/school/academic-settings", json=policy))
    [child] = await ok(await s.parent.get(f"{V1}/me/children/{w.students[0]}/assignments"))
    assert child["work"]["feedback"] is None
    stats = (await ok(await s.admin.get(f"{URL}/{aid}")))["stats"]
    assert (stats["students"], stats["submitted"], stats["reviewed"]) == (3, 1, 1)


async def test_who_can_reach_what(s) -> None:
    w = s.w
    aid = (await create(s))["id"]
    await hand_in(s, aid)
    sid = await submission_id(s, aid)
    for c in (s.teacher2, s.outsider):  # another subject, another class
        assert (await c.get(f"{URL}/{aid}")).status_code == 404
        assert (await c.get(f"{URL}/{aid}/submissions")).status_code == 404
        assert (await c.get(f"{V1}/submissions/{sid}")).status_code == 404
        r = await c.post(
            f"{V1}/submissions/{sid}/review", json={"action": "review", "attempt": 1, "marks": 1}
        )
        assert r.status_code == 404
        assert (await c.patch(f"{URL}/{aid}", json={"title": "Mine now"})).status_code == 404
    other = {
        "section_id": w.section_b,
        "subject_id": w.subjects[0],
        "title": "No",
        "due_at": soon(days=1),
    }
    assert (await s.teacher.post(URL, json=other)).status_code == 403
    for c in (s.student, s.parent):
        for path in (URL, f"{URL}/{aid}", f"{URL}/{aid}/submissions", f"{V1}/submissions/{sid}"):
            assert (await c.get(path)).status_code == 403
        assert (await c.post(URL, json=other)).status_code == 403
    assert (await s.parent.get(f"{V1}/me/children/{w.students[1]}/assignments")).status_code == 404
    assert (await s.parent.post(f"{MINE}/{aid}/submit")).status_code == 403
    # Admins read, but the subject's teacher runs the assignment.
    assert (await s.admin.get(f"{V1}/submissions/{sid}")).status_code == 200
    assert (await s.admin.patch(f"{URL}/{aid}", json={"title": "Office"})).status_code == 403
    # Work for section B isn't visible to a student of section A.
    b = await ok(
        await s.teacher2.post(
            URL,
            json={
                "section_id": w.section_b,
                "subject_id": w.subjects[1],
                "title": "For B",
                "due_at": soon(days=1),
            },
        ),
        201,
    )
    await ok(await s.teacher2.post(f"{URL}/{b['id']}/publish"))
    assert [a["id"] for a in await ok(await s.student.get(MINE))] == [aid]
    assert (await s.student.get(f"{MINE}/{b['id']}")).status_code == 404
    assert (
        await s.student.put(f"{MINE}/{b['id']}/submission", json={"body": "x"})
    ).status_code == 404


async def test_deadlines_are_the_servers(s) -> None:
    aid = (await create(s))["id"]
    await time_passes(s, aid, "issued_on = issued_on - 9, due_at = now() - interval '1 minute'")
    assert (
        code(await s.student.put(f"{MINE}/{aid}/submission", json={"body": "x"}))
        == "409 submissions_closed"
    )
    assert code(await s.student.post(f"{MINE}/{aid}/submit")) == "409 submissions_closed"
    [a] = await ok(await s.student.get(MINE, params={"due": "past"}))
    assert a["overdue"] and not a["work"]["can_edit"]
    # The teacher allows late work for a while.
    late = {"allow_late": True, "late_until": soon(hours=1)}
    await ok(await s.teacher.patch(f"{URL}/{aid}", json=late))
    assert (await hand_in(s, aid))["work"]["is_late"] is True
    assert code(await s.student.post(f"{MINE}/{aid}/withdraw")) == "409 cannot_withdraw"
    await time_passes(s, aid, "late_until = now() - interval '1 second'")
    # Returned work can be handed in again after the deadline, until the assignment is closed.
    sid = await submission_id(s, aid)
    back = {"action": "return", "attempt": 1, "feedback": "Finish question 3."}
    await ok(await s.teacher.post(f"{V1}/submissions/{sid}/review", json=back))
    await ok(await s.teacher.post(f"{URL}/{aid}/close"))
    assert code(await s.student.post(f"{MINE}/{aid}/submit")) == "409 submissions_closed"
    await ok(await s.teacher.post(f"{URL}/{aid}/reopen"))
    assert (await hand_in(s, aid))["work"]["attempt"] == 2
    past = {"due_at": soon(days=-1)}
    assert (await s.teacher.patch(f"{URL}/{aid}", json=past)).status_code == 422


async def test_marks_released_together(s) -> None:
    aid = (await create(s, release_mode="together"))["id"]
    await hand_in(s, aid)
    sid = await submission_id(s, aid)
    review = {"action": "review", "attempt": 1, "marks": 11, "feedback": "Fine"}
    await ok(await s.teacher.post(f"{V1}/submissions/{sid}/review", json=review))
    for c, path in (
        (s.student, f"{MINE}"),
        (s.parent, f"{V1}/me/children/{s.w.students[0]}/assignments"),
    ):
        [a] = await ok(await c.get(path))
        assert (a["work"]["status"], a["work"]["marks"], a["work"]["feedback"]) == (
            "submitted",
            None,
            None,
        )
    assert (await ok(await s.student.get(f"{V1}/me/progress")))["feedback"] == []
    await ok(await s.teacher.post(f"{URL}/{aid}/release"))
    [a] = await ok(await s.student.get(MINE))
    assert (a["work"]["status"], a["work"]["marks"]) == ("reviewed", 11)
    assert (await ok(await s.student.get(f"{V1}/me/progress")))["feedback"][0]["marks"] == 11


async def test_published_work_is_mostly_fixed_and_drafts_can_go(s) -> None:
    aid = (await create(s))["id"]
    assert (
        code(await s.teacher.patch(f"{URL}/{aid}", json={"max_marks": 50}))
        == "409 assignment_published"
    )
    assert code(await s.teacher.delete(f"{URL}/{aid}")) == "409 assignment_published"
    draft = (await create(s, publish=False))["id"]
    await ok(await s.teacher.delete(f"{URL}/{draft}"), 204)
    assert (await s.teacher.get(f"{URL}/{draft}")).status_code == 404
    async with scoped_session(school_id=s.w.school) as db:  # and the database agrees
        gone = await db.execute(text("DELETE FROM assignments"))
        assert gone.rowcount == 0  # type: ignore[attr-defined]
    for bad in (
        {"due_at": "2026-01-01T10:00:00"},  # no time zone
        {"max_marks": 0},
        {"accepts_text": False, "accepts_files": False},
        {"allow_late": True, "late_until": soon(days=1)},  # before the due date
        {"title": "<script>"},
        {"school_id": str(uuid.uuid4())},
    ):
        body = {
            "section_id": s.w.section_a,
            "subject_id": s.w.subjects[0],
            "title": "T1",
            "due_at": soon(days=3),
            **bad,
        }
        assert (await s.teacher.post(URL, json=body)).status_code == 422, bad


def office(*names: str) -> bytes:
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        for n in names:
            z.writestr(n, "x")
    return buf.getvalue()


async def test_files_are_checked_by_content(s) -> None:
    aid = (await create(s, max_files=2))["id"]

    async def up(name: str, data: bytes):  # type: ignore[no-untyped-def]
        return await s.student.post(
            f"{MINE}/{aid}/files", json={"file_name": name, "content_base64": b64(data)}
        )

    for name, data in (
        ("a.pdf", b"MZ\x90\x00" + b"\x00" * 60),  # a Windows program
        ("a.txt", b"<html><script>alert(1)</script></html>"),
        ("a.svg", b"<?xml version='1.0'?><svg xmlns='http://www.w3.org/2000/svg'/>"),
        ("a.zip", office("notes.txt")),
        ("a.pdf", b""),
    ):
        assert (await up(name, data)).status_code == 422, name
    macros = office("[Content_Types].xml", "word/document.xml", "word/vbaProject.bin")
    assert code(await up("a.docx", macros)) == "422 file_has_macros"
    docx = office("[Content_Types].xml", "word/document.xml")
    await ok(await up("a.docx", docx), 201)
    assert code(await up("b.docx", docx)) == "409 duplicate_file"
    big = b"%PDF-" + b"0" * (5 * 1024 * 1024)
    assert code(await up("big.pdf", big)) == "422 file_too_large"
    assert (await up("huge.pdf", b"%PDF-" + b"0" * (7 * 1024 * 1024))).status_code == 413
    await ok(await up("ok.txt", "తెలుగు సమాధానం".encode()), 201)
    assert code(await up("third.pdf", PDF)) == "409 too_many_files"
    only = {"allowed_file_types": ["pdf"], "max_file_mb": 1}
    await ok(await s.admin.patch(f"{V1}/school/academic-settings", json=only))
    assert (await ok(await s.student.get(f"{V1}/academic-files/limits"))) == {
        "max_file_mb": 1,
        "allowed_file_types": ["pdf"],
    }
    aid2 = (await create(s))["id"]
    r = await s.student.post(
        f"{MINE}/{aid2}/files", json={"file_name": "n.txt", "content_base64": b64(b"hello")}
    )
    assert code(r) == "422 file_type_not_allowed"


async def test_phone_photos_lose_their_location(s) -> None:
    from tests.test_images import SECRET, _jpeg

    aid = (await create(s))["id"]
    data = _jpeg()
    out = await ok(
        await s.student.post(
            f"{MINE}/{aid}/files", json={"file_name": "p.jpg", "content_base64": b64(data)}
        ),
        201,
    )
    r = await s.student.get(f"{V1}/academic-files/{out['work']['files'][0]['id']}")
    assert SECRET in data and r.status_code == 200 and SECRET not in r.content


async def test_issue_and_due_days_are_the_schools_days(s) -> None:
    """01:00 in India is still the day before in UTC. Work given and due that day is valid."""
    india = ZoneInfo("Asia/Kolkata")
    day = datetime.now(india).date() + timedelta(days=2)
    due = datetime.combine(day, time(1), india).isoformat()
    a = await create(s, publish=False, issued_on=str(day), due_at=due)
    await ok(await s.teacher.patch(f"{URL}/{a['id']}", json={"due_at": due, "title": "Same day"}))
    late = {"issued_on": str(day + timedelta(days=1))}
    r = await s.teacher.patch(f"{URL}/{a['id']}", json=late)
    assert r.status_code == 422
