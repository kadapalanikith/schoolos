"""The main academic flow: exam -> marks -> approval -> results -> report cards -> families."""

import uuid

import pytest
from sqlalchemy import text

from app.db.session import scoped_session
from tests.m2_helpers import ok
from tests.m3_helpers import (
    BANDS,
    V1,
    approve_all,
    code,
    entry,
    fill,
    finished_exam,
    make_exam,
    open_school,
    publish_results,
    sitting_of,
)


@pytest.fixture
async def s(app):  # type: ignore[no-untyped-def]
    school = await open_school(app)
    yield school
    await school.close()


async def test_from_marks_to_published_results(s) -> None:
    w = s.w
    d = await make_exam(s)
    eid, maths = d["exam"]["id"], sitting_of(d, w.subjects[0], w.section_a)
    url = f"{V1}/marks/registers/{maths}"

    async def put(*rows: dict):  # type: ignore[no-untyped-def]
        return await s.teacher.put(url, json={"entries": list(rows)})

    mine = await ok(await s.teacher.get(f"{V1}/marks/registers"))
    assert [(r["sitting_id"], r["can_enter"], r["students"]) for r in mine] == [(maths, True, 3)]
    assert await ok(await s.outsider.get(f"{V1}/marks/registers")) == []
    # Invalid marks are refused as a whole.
    r = await put(entry(w.students[0], 45), entry(w.students[1], 51))
    assert code(r) == "422 invalid_marks"
    assert r.json()["error"]["details"][0]["student_id"] == w.students[1]
    assert (await put(entry(w.students[0], -1))).status_code == 422
    assert (await put(entry(w.students[0], 10.555))).status_code == 422
    assert (
        await put({"student_id": w.students[0], "status": "absent", "marks": 0})
    ).status_code == 422
    assert code(await put(entry(w.students[3], 10))) == "422 invalid_marks"  # another section
    assert (await ok(await s.teacher.get(url)))["info"]["entered"] == 0
    # Unfinished registers can't be submitted.
    await ok(await put(entry(w.students[0], 45)))
    assert code(await s.teacher.post(f"{url}/submit")) == "409 marks_missing"
    await ok(await put(entry(w.students[1], 20), entry(w.students[2], 10)))
    await ok(await s.teacher.post(f"{url}/submit"))
    assert code(await put(entry(w.students[0], 50, 1))) == "409 register_locked"

    # Not approved, so not publishable, and families see nothing.
    publish = f"{V1}/exams/{eid}/results/publish"
    body = {"section_ids": [w.section_a]}
    assert code(await s.admin.post(publish, json=body)) == "409 marks_not_approved"
    await fill(s, d, {w.subjects[1]: [30, "absent", 25]})
    await approve_all(s, eid)
    for c in (s.teacher, s.student, s.parent):
        assert (await c.post(publish, json=body)).status_code == 403
    assert await ok(await s.student.get(f"{V1}/me/results")) == []
    assert await ok(await s.parent.get(f"{V1}/me/children/{w.students[0]}/results")) == []
    assert (await ok(await s.student.get(f"{V1}/me/progress")))["exams"] == []

    out = await publish_results(s, eid)
    assert out["results"][0]["published_version"] == 1 and not out["results"][0]["ready"]
    [own] = await ok(await s.student.get(f"{V1}/me/results"))
    assert (own["obtained"], own["maximum"], own["percent"]) == (75, 100, 75)
    assert (own["grade"], own["result"], own["rank"]) == ("A", "pass", None)
    assert [(x["subject_name"], x["marks"], x["grade"]) for x in own["subjects"]] == [
        ("Mathematics", 45, "A"),
        ("Science", 30, "B"),
    ]
    assert await ok(await s.parent.get(f"{V1}/me/children/{w.students[0]}/results")) == [own]
    assert (await s.parent.get(f"{V1}/me/children/{w.students[1]}/results")).status_code == 404

    all_ = await ok(await s.admin.get(f"{V1}/exams/{eid}/results/{w.section_a}"))
    bala = next(r for r in all_["results"] if r["student_name"] == "Bala Naik")
    assert bala["percent"] == 20 and bala["result"] == "fail"
    assert bala["subjects"][1]["status"] == "absent"
    # The class teacher sees the whole class; another teacher of the class doesn't.
    assert (await s.teacher.get(f"{V1}/exams/{eid}/results/{w.section_a}")).status_code == 200
    for c in (s.teacher2, s.outsider, s.student, s.parent):
        assert (await c.get(f"{V1}/exams/{eid}/results/{w.section_a}")).status_code == 404


async def test_published_marks_are_corrected_openly_and_history_stays(s) -> None:
    w = s.w
    d = await finished_exam(s)
    eid, maths = d["exam"]["id"], sitting_of(d, w.subjects[0], w.section_a)
    url = f"{V1}/marks/registers/{maths}"
    fix = {"entries": [entry(w.students[0], 50, 1)]}
    assert code(await s.teacher.put(url, json=fix)) == "409 register_locked"
    assert (
        code(await s.admin.post(f"{url}/review", json={"action": "reopen"})) == "422 reason_needed"
    )
    reopen = {"action": "reopen", "reason": "Page 4 was not added"}
    await ok(await s.admin.post(f"{url}/review", json=reopen))
    # While it's being corrected the published result stays as it was.
    [before] = await ok(await s.student.get(f"{V1}/me/results"))
    assert before["percent"] == 75
    assert code(await s.teacher.put(url, json=fix)) == "422 reason_needed"
    await ok(await s.teacher.put(url, json={**fix, "reason": "Added page 4"}))
    await ok(await s.teacher.post(f"{url}/submit"))
    await approve_all(s, eid)
    # Grading rules change in between: version 1 must not.
    new = {"name": "New", "bands": [{"label": "Z", "min_percent": 0}]}
    await ok(await s.admin.put(f"{V1}/school/grading-schemes", json=new))
    r = await s.admin.post(f"{V1}/exams/{eid}/results/publish", json={"section_ids": [w.section_a]})
    assert code(r) == "422 reason_needed"
    await publish_results(s, eid, reason="Mathematics total corrected")
    [after] = await ok(await s.student.get(f"{V1}/me/results"))
    assert (after["version"], after["percent"], after["grade"]) == (2, 80, "Z")
    old = await ok(
        await s.admin.get(f"{V1}/exams/{eid}/results/{w.section_a}", params={"version": 1})
    )
    first = next(r for r in old["results"] if r["student_id"] == w.students[0])
    assert (first["percent"], first["grade"], first["superseded"]) == (75, "A", True)
    assert [p["version"] for p in old["publications"]] == [2, 1]
    detail = await ok(await s.admin.get(url))
    changed = next(h for h in detail["history"] if h["event"] == "mark" and h["from_marks"] == 45)
    assert (changed["to_marks"], changed["reason"]) == (50, "Added page 4")
    assert changed["actor_role"] == "teacher" and changed["actor_name"] == w.teacher.full_name
    steps = [h["to_status"] for h in reversed(detail["history"]) if h["event"] == "workflow"]
    once = ["submitted", "approved", "published"]
    assert steps == [*once, "reopened", *once]


async def test_withdrawn_results_disappear_at_once(s) -> None:
    d = await finished_exam(s)
    url = f"{V1}/exams/{d['exam']['id']}/results/withdraw"
    body = {"section_id": s.w.section_a, "reason": "Wrong paper marked"}
    assert (await s.teacher.post(url, json=body)).status_code == 403
    await ok(await s.admin.post(url, json=body))
    assert await ok(await s.student.get(f"{V1}/me/results")) == []
    child = await ok(await s.parent.get(f"{V1}/me/children/{s.w.students[0]}/progress"))
    assert child["exams"] == [] and child["subjects"] == []
    await publish_results(s, d["exam"]["id"], reason="Checked, they were right")
    assert len(await ok(await s.student.get(f"{V1}/me/results"))) == 1


async def test_two_people_cannot_overwrite_each_other(s) -> None:
    w = s.w
    d = await make_exam(s)
    url = f"{V1}/marks/registers/{sitting_of(d, w.subjects[0], w.section_a)}"
    await ok(await s.teacher.put(url, json={"entries": [entry(w.students[0], 30)]}))
    # A second window that was opened before the first save:
    stale = {"entries": [entry(w.students[0], 31), entry(w.students[1], 5)]}
    assert code(await s.teacher.put(url, json=stale)) == "409 marks_changed"
    assert (await ok(await s.teacher.get(url)))["info"]["entered"] == 1
    await ok(await s.teacher.put(url, json={"entries": [entry(w.students[0], 31, 1)]}))


async def test_simultaneous_saves_keep_one_winner(s) -> None:
    import asyncio

    w = s.w
    d = await make_exam(s)
    url = f"{V1}/marks/registers/{sitting_of(d, w.subjects[0], w.section_a)}"
    answers = await asyncio.gather(
        *(s.teacher.put(url, json={"entries": [entry(w.students[0], 10 + n)]}) for n in range(5))
    )
    assert sorted(r.status_code for r in answers) == [200, 409, 409, 409, 409]
    detail = await ok(await s.teacher.get(url))
    assert len([h for h in detail["history"] if h["event"] == "mark"]) == 1


async def test_only_the_subject_teacher_enters_marks(s) -> None:
    w = s.w
    d = await make_exam(s)
    url = f"{V1}/marks/registers/{sitting_of(d, w.subjects[0], w.section_a)}"
    body = {"entries": [entry(w.students[0], 30)]}
    assert (await s.teacher2.put(url, json=body)).status_code == 404  # teaches science here
    assert (await s.teacher2.get(url)).status_code == 404
    assert (await s.outsider.put(url, json=body)).status_code == 404
    for c in (s.admin, s.student, s.parent):
        assert (await c.put(url, json=body)).status_code == 403
    for c in (s.student, s.parent):
        assert (await c.get(url)).status_code == 403
        assert (await c.get(f"{V1}/marks/registers")).status_code == 403
    assert (await s.teacher.post(f"{url}/review", json={"action": "approve"})).status_code == 403


async def test_approval_can_be_switched_off(s) -> None:
    w = s.w
    off = {"approval_required": False}
    await ok(await s.admin.patch(f"{V1}/school/academic-settings", json=off))
    d = await make_exam(s, subjects=[w.subjects[0]])
    await fill(s, d, {w.subjects[0]: [1, 2, 3]})
    [r] = await ok(await s.admin.get(f"{V1}/marks/registers"))
    assert r["marks_status"] == "approved"
    await publish_results(s, d["exam"]["id"])


async def test_rank_is_off_unless_the_school_turns_it_on(s) -> None:
    w = s.w
    policy = {"show_rank": True, "absent_counts_as_zero": False}
    await ok(await s.admin.patch(f"{V1}/school/academic-settings", json=policy))
    d = await finished_exam(
        s, marks={w.subjects[0]: [45, 45, 10], w.subjects[1]: [30, 30, "absent"]}
    )
    url = f"{V1}/exams/{d['exam']['id']}/results/{w.section_a}"
    rows = (await ok(await s.admin.get(url)))["results"]
    assert {r["student_name"]: r["rank"] for r in rows} == {
        "Anu Reddy": 1,
        "Bala Naik": 1,
        "Chitra Rao": None,  # incomplete: not compared
    }


async def test_the_database_refuses_what_the_api_would(s) -> None:
    """Straight SQL as the application role, inside the right school."""
    w = s.w
    d = await finished_exam(s)
    sid = sitting_of(d, w.subjects[0], w.section_a)

    async def refused(sql: str, **params: object) -> str:
        with pytest.raises(Exception) as e:
            async with scoped_session(school_id=w.school) as db:
                await db.execute(text(sql), params)
        return str(e.value)

    one = {"s": uuid.UUID(sid)}
    assert "locked" in await refused("UPDATE exam_marks SET marks = 1 WHERE sitting_id = :s", **one)
    assert "invalid marks workflow" in await refused(
        "UPDATE exam_sittings SET marks_status = 'draft' WHERE id = :s", **one
    )
    assert "immutable" in await refused("UPDATE result_publications SET rules = '{}'::jsonb")
    for table in ("exam_results", "marks_history", "exam_schedule_changes", "submission_events"):
        assert "permission denied" in await refused(f"UPDATE {table} SET school_id = school_id")
        assert "permission denied" in await refused(f"DELETE FROM {table}")
    for table in ("exam_marks", "result_publications", "report_cards", "submissions", "exams"):
        assert "permission denied" in await refused(f"DELETE FROM {table}")
    d2 = await make_exam(s, "Second", start_hour=10)
    sid2 = uuid.UUID(sitting_of(d2, w.subjects[0], w.section_a))
    insert = (
        "INSERT INTO exam_marks (school_id, sitting_id, paper_id, student_id, status, marks, "
        "entered_by) SELECT school_id, id, paper_id, :st, 'scored', :m, gen_random_uuid() "
        "FROM exam_sittings WHERE id = :s"
    )
    st = uuid.UUID(w.students[0])
    assert "above maximum" in await refused(insert, s=sid2, st=st, m=51)
    assert "ck_exam_marks_positive" in await refused(insert, s=sid2, st=st, m=-1)


async def test_report_cards_end_to_end(s) -> None:
    w = s.w
    settings = f"{V1}/school/academic-settings"
    runs = f"{V1}/report-cards/runs"
    one = await finished_exam(s, "Unit test 1")
    two = await finished_exam(
        s,
        "Half yearly",
        marks={w.subjects[0]: [90, 60, 40], w.subjects[1]: [70, 50, "exempt"]},
        max_marks=100,
        pass_marks=35,
        start_hour=10,
    )
    signed = {"signatory_name": "A. Principal", "signatory_title": "Principal"}
    await ok(await s.admin.patch(settings, json=signed))
    body = {
        "section_id": w.section_a,
        "title": "Term 1",
        "exams": [
            {"exam_id": one["exam"]["id"], "weight": 20},
            {"exam_id": two["exam"]["id"], "weight": 80},
        ],
        "attendance_from": w.year["starts_on"],
        "attendance_to": w.year["ends_on"],
    }
    assert (await s.teacher.post(runs, json=body)).status_code == 403
    run = await ok(await s.admin.post(runs, json=body), 201)
    assert code(await s.admin.post(runs, json=body)) == "409 run_exists"
    rid = run["run"]["id"]
    card = {c["student_id"]: c["id"] for c in run["cards"]}

    async def line(student: str, subject: str) -> dict:
        full = await ok(await s.admin.get(f"{V1}/report-cards/{card[student]}"))
        return next(x for x in full["data"]["subjects"] if x["subject_name"] == subject)

    maths = await line(w.students[0], "Mathematics")
    assert (maths["percent"], maths["grade"], maths["passed"]) == (90, "A", True)  # 90*.2 + 90*.8
    assert (await line(w.students[0], "Science"))["percent"] == 68  # 60*.2 + 70*.8
    full = await ok(await s.admin.get(f"{V1}/report-cards/{card[w.students[0]]}"))
    data = full["data"]
    assert (data["percent"], data["grade"], data["result"]) == (79, "A", "pass")  # 75*.2 + 80*.8
    assert (data["obtained"], data["maximum"]) == (235, 300)
    science = await line(w.students[2], "Science")  # exempt in the second exam
    assert science["percent"] == 50 and science["exams"][1]["status"] == "exempt"

    # Nothing is visible to families before publication.
    mine = f"{V1}/report-cards/{card[w.students[0]]}"
    child = f"{V1}/me/children/{w.students[0]}/report-cards"
    for c, path in ((s.student, f"{V1}/me/report-cards"), (s.parent, child)):
        assert await ok(await c.get(path)) == []
        assert (await c.get(mine)).status_code == 404
        assert (await c.get(f"{mine}/pdf")).status_code == 404
    words = {
        "teacher_remark": "Steady and curious.",
        "achievements": "Science fair",
        "improvements": "Show the working.",
        "revision": 1,
    }
    assert (await s.teacher2.put(f"{mine}/remarks", json=words)).status_code == 404
    assert (await s.student.put(f"{mine}/remarks", json=words)).status_code == 403
    await ok(await s.teacher.put(f"{mine}/remarks", json=words))
    assert code(await s.teacher.put(f"{mine}/remarks", json=words)) == "409 remarks_changed"
    assert code(await s.admin.post(f"{runs}/{rid}/publish")) == "409 wrong_step"
    await ok(await s.teacher.post(f"{runs}/{rid}/send"))
    late = {**words, "revision": 2}
    assert code(await s.teacher.put(f"{mine}/remarks", json=late)) == "409 wrong_step"
    assert (await s.teacher.post(f"{runs}/{rid}/publish")).status_code == 403
    await ok(await s.admin.post(f"{runs}/{rid}/publish"))

    [item] = await ok(await s.student.get(f"{V1}/me/report-cards"))
    assert await ok(await s.parent.get(child)) == [item]
    for c in (s.student, s.parent, s.teacher, s.admin):
        r = await c.get(f"{mine}/pdf")
        assert r.status_code == 200 and r.content.startswith(b"%PDF")
        assert r.headers["content-type"] == "application/pdf"
        assert "no-store" in r.headers["cache-control"]
    other = f"{V1}/report-cards/{card[w.students[1]]}"
    for c in (s.student, s.parent, s.teacher2, s.outsider):
        assert (await c.get(f"{other}/pdf")).status_code == 404
        assert (await c.get(other)).status_code == 404
    for c in (s.student, s.parent):
        assert (await c.get(f"{runs}/{rid}/pdf")).status_code == 403
    assert (await s.teacher2.get(f"{runs}/{rid}/pdf")).status_code == 404
    assert (await s.admin.get(f"{runs}/{rid}/pdf")).content.startswith(b"%PDF")

    # Later changes to the school, the rules and the student's name don't touch it.
    published = await ok(await s.student.get(mine))
    assert published["teacher_remark"] == "Steady and curious."
    new = {"name": "New", "bands": [{"label": "Z", "min_percent": 0}]}
    await ok(await s.admin.put(f"{V1}/school/grading-schemes", json=new))
    await ok(
        await s.admin.patch(settings, json={"signatory_name": "Other", "accent_color": "#000000"})
    )
    renamed = {"full_name": "Renamed"}
    await ok(await s.admin.patch(f"{V1}/school/students/{w.students[0]}", json=renamed))
    assert await ok(await s.student.get(mine)) == published
    for sql in (
        "UPDATE report_cards SET teacher_remark = 'x' WHERE run_id = :r",
        "UPDATE report_card_runs SET layout = '{}'::jsonb WHERE id = :r",
        "UPDATE report_card_runs SET status = 'draft' WHERE id = :r",
    ):
        with pytest.raises(Exception, match="immutable"):
            async with scoped_session(school_id=w.school) as db:
                await db.execute(text(sql), {"r": uuid.UUID(rid)})

    # A correction is a new version; the old one is replaced only when the new one is out.
    v2 = await ok(await s.admin.post(f"{runs}/{rid}/revise", json={"reason": "Name fixed"}), 201)
    assert v2["run"]["version"] == 2 and v2["run"]["remarks_done"] == 1
    assert [i["version"] for i in await ok(await s.student.get(f"{V1}/me/report-cards"))] == [1]
    await ok(await s.admin.post(f"{runs}/{v2['run']['id']}/send"))
    await ok(await s.admin.post(f"{runs}/{v2['run']['id']}/publish"))
    [now] = await ok(await s.student.get(f"{V1}/me/report-cards"))
    assert now["version"] == 2
    assert (await s.student.get(mine)).status_code == 404
    old = await ok(await s.admin.get(mine))
    assert old["status"] == "superseded" and old["data"]["student_name"] == "Anu Reddy"


async def test_cards_from_outdated_results_cannot_be_published(s) -> None:
    w = s.w
    d = await finished_exam(s)
    eid, runs = d["exam"]["id"], f"{V1}/report-cards/runs"
    body = {"section_id": w.section_a, "title": "Term", "exams": [{"exam_id": eid}]}
    run = await ok(await s.admin.post(runs, json=body), 201)
    rid = run["run"]["id"]
    await ok(await s.admin.post(f"{runs}/{rid}/send"))
    gone = {"section_id": w.section_a, "reason": "Check"}
    await ok(await s.admin.post(f"{V1}/exams/{eid}/results/withdraw", json=gone))
    assert (await ok(await s.admin.get(f"{runs}/{rid}")))["outdated"] is True
    assert code(await s.admin.post(f"{runs}/{rid}/publish")) == "409 results_changed"
    await ok(await s.admin.post(f"{runs}/{rid}/discard"))
    assert code(await s.admin.post(runs, json=body)) == "409 results_not_published"


async def test_grading_schemes_are_validated(s) -> None:
    url = f"{V1}/school/grading-schemes"
    for bands in (
        [{"label": "A", "min_percent": 50}],  # nothing below 50
        [{"label": "A", "min_percent": 0}, {"label": "B", "min_percent": 0}],
        [{"label": "A", "min_percent": 0}, {"label": "a", "min_percent": 50}],
        [{"label": "A", "min_percent": 101}, {"label": "B", "min_percent": 0}],
        [],
    ):
        r = await s.admin.put(url, json={"name": "Bad", "bands": bands})
        assert r.status_code == 422
    for c in (s.teacher, s.student, s.parent):
        assert (await c.put(url, json={"name": "Mine", "bands": BANDS})).status_code == 403
    own = {
        "name": "Maths",
        "subject_id": s.w.subjects[0],
        "bands": [{"label": "P", "min_percent": 0}],
    }
    await ok(await s.admin.put(url, json=own))
    d = await finished_exam(s)
    res = f"{V1}/exams/{d['exam']['id']}/results/{s.w.section_a}"
    rows = (await ok(await s.admin.get(res)))["results"]
    assert [x["grade"] for x in rows[0]["subjects"]] == ["P", "B"]
    active = await ok(await s.admin.get(url))
    assert len(active) == 2
    maths = next(g for g in active if g["subject_id"])
    await ok(await s.admin.post(f"{url}/{maths['id']}/archive"))
    assert len(await ok(await s.admin.get(url))) == 1
    r = await s.admin.patch(f"{V1}/school/academic-settings", json={"result_rule": "overall"})
    assert code(r) == "422 overall_pass_needed"
