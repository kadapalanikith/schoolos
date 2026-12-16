"""Exam setup and timetables: clashes, generation, publication, revision history."""

import asyncio
import uuid
from datetime import timedelta

import pytest
from sqlalchemy import text

from app.db.session import scoped_session
from tests.m2_helpers import ok, school_today
from tests.m3_helpers import V1, code, finished_exam, make_exam, open_school, sitting_of


@pytest.fixture
async def s(app):  # type: ignore[no-untyped-def]
    school = await open_school(app)
    yield school
    await school.close()


def slot(sitting: str, hour: int = 10, day: int = 0, **extra) -> dict:  # type: ignore[no-untyped-def]
    return {
        "sitting_id": sitting,
        "held_on": str(school_today() + timedelta(days=day)),
        "starts_at": f"{hour:02}:00",
        "ends_at": f"{hour + 1:02}:00",
        **extra,
    }


async def room(s, name: str) -> str:  # type: ignore[no-untyped-def]
    return (await ok(await s.admin.post(f"{V1}/school/rooms", json={"name": name}), 201))["id"]


async def test_clashes_are_refused_by_the_api_and_the_database(s) -> None:
    w = s.w
    both = [w.section_a, w.section_b]
    d = await make_exam(s, sections=both, publish=False)
    url = f"{V1}/exams/{d['exam']['id']}/schedule"
    a0, a1 = (sitting_of(d, sub, w.section_a) for sub in w.subjects)
    b0 = sitting_of(d, w.subjects[0], w.section_b)
    hall = await room(s, "Hall")
    boss = str(w.teacher.memberships["teacher"])

    async def put(*changes: dict):  # type: ignore[no-untyped-def]
        return await s.admin.put(url, json={"changes": list(changes)})

    r = await put(slot(a0, 10), slot(a1, 10))
    assert code(r) == "409 section_clash" and "Mathematics" in r.json()["error"]["message"]
    assert (
        code(await put(slot(a0, 10, room_id=hall), slot(b0, 10, room_id=hall))) == "409 room_clash"
    )
    dup = {"invigilator_membership_id": boss}
    assert code(await put(slot(a0, 10, **dup), slot(b0, 10, **dup))) == "409 invigilator_clash"
    await ok(await put(slot(a0, 10, room_id=hall), slot(a1, 12), slot(b0, 11, room_id=hall)))
    # Two papers swap places in one save.
    await ok(await put(slot(a0, 12), slot(a1, 10)))
    # Another exam can't take the same class at the same time either.
    other = await make_exam(s, "Other", publish=False, start_hour=20)
    r = await s.admin.put(
        f"{V1}/exams/{other['exam']['id']}/schedule",
        json={"changes": [slot(sitting_of(other, w.subjects[0], w.section_a), 10)]},
    )
    assert code(r) == "409 section_clash"
    assert code(await put(slot(a0, 10, day=11))) == "422 outside_exam"
    student = {"invigilator_membership_id": str(w.student_person.memberships["student"])}
    assert code(await put(slot(a0, 12, **student))) == "422 invalid_reference"
    assert code(await put(slot(a0, 12, room_id=str(uuid.uuid4())))) == "422 invalid_reference"
    with pytest.raises(Exception, match="ex_exam_sittings_section"):
        async with scoped_session(school_id=w.school) as db:
            await db.execute(
                text(
                    "UPDATE exam_sittings SET starts_at = '10:30', ends_at = '11:30' WHERE id = :s"
                ),
                {"s": uuid.UUID(a0)},
            )


async def test_two_admins_saving_at_once_cannot_create_a_clash(s) -> None:
    w = s.w
    hall = await room(s, "Hall")
    one = await make_exam(s, "One", publish=False, start_hour=6)
    two = await make_exam(s, "Two", sections=[w.section_b], publish=False, start_hour=6)

    def save(d: dict, section: str):  # type: ignore[no-untyped-def]
        change = slot(sitting_of(d, w.subjects[0], section), 15, room_id=hall)
        return s.admin.put(f"{V1}/exams/{d['exam']['id']}/schedule", json={"changes": [change]})

    answers = await asyncio.gather(save(one, w.section_a), save(two, w.section_b))
    assert sorted(r.status_code for r in answers) == [200, 409]


async def test_published_timetable_changes_need_a_reason_and_leave_a_trace(s) -> None:
    w = s.w
    d = await make_exam(s, publish=False, start_hour=6)
    eid, sid = d["exam"]["id"], sitting_of(d, w.subjects[0], w.section_a)
    assert await ok(await s.student.get(f"{V1}/me/exams")) == []  # not published
    assert await ok(await s.teacher.get(f"{V1}/me/exams")) == []
    await ok(await s.admin.post(f"{V1}/exams/{eid}/publish"))
    assert len(await ok(await s.student.get(f"{V1}/me/exams"))) == 2
    assert len(await ok(await s.parent.get(f"{V1}/me/children/{w.students[0]}/exams"))) == 2
    assert (await s.parent.get(f"{V1}/me/children/{w.students[1]}/exams")).status_code == 404
    assert [x["subject_name"] for x in await ok(await s.teacher.get(f"{V1}/me/exams"))] == [
        "Mathematics"
    ]

    url = f"{V1}/exams/{eid}/schedule"
    change = {
        "changes": [
            slot(sid, 14, day=1, invigilator_membership_id=str(w.teacher2.memberships["teacher"]))
        ]
    }
    assert code(await s.admin.put(url, json=change)) == "422 reason_needed"
    out = await ok(await s.admin.put(url, json={**change, "reason": "Hall is being painted"}))
    assert out["exam"]["schedule_version"] == 2
    [log] = out["changes"]
    assert log["reason"] == "Hall is being painted" and "14:00 to 15:00" in log["summary"]
    assert log["actor_name"] == w.admin.full_name
    duty = [
        x for x in await ok(await s.teacher2.get(f"{V1}/me/exams")) if x["role"] == "invigilator"
    ]
    assert [x["subject_name"] for x in duty] == ["Mathematics"]
    for c in (s.teacher, s.student, s.parent):
        assert (await c.put(url, json=change)).status_code == 403
        assert (await c.get(f"{V1}/exams/{eid}")).status_code == 403
        assert (await c.get(f"{V1}/exams")).status_code == 403
    # A future paper has no marks yet.
    r = await s.teacher.put(
        f"{V1}/marks/registers/{sid}",
        json={"entries": [{"student_id": w.students[0], "status": "scored", "marks": 1}]},
    )
    assert code(r) == "409 not_held_yet"
    await ok(await s.admin.post(f"{V1}/exams/{eid}/cancel", json={"reason": "Flood warning"}))
    assert await ok(await s.student.get(f"{V1}/me/exams")) == []
    assert await ok(await s.teacher.get(f"{V1}/marks/registers")) == []


async def test_generated_timetable_uses_working_days_rooms_and_other_teachers(s) -> None:
    w = s.w
    today = school_today()
    rooms = {await room(s, "R1"), await room(s, "R2")}
    for n in (1, 2):  # a holiday right after the first day
        await ok(
            await s.admin.post(
                f"{V1}/school/calendar",
                json={
                    "title": f"Holiday {n}",
                    "kind": "holiday",
                    "starts_on": str(today + timedelta(days=n)),
                    "ends_on": str(today + timedelta(days=n)),
                },
            ),
            201,
        )
    t = await ok(await s.admin.post(f"{V1}/exam-types", json={"name": "Annual"}), 201)
    d = await ok(
        await s.admin.post(
            f"{V1}/exams",
            json={
                "name": "Annual",
                "exam_type_id": t["id"],
                "starts_on": str(today),
                "ends_on": str(today + timedelta(days=3)),
            },
        ),
        201,
    )
    eid = d["exam"]["id"]
    assert code(await s.admin.post(f"{V1}/exams/{eid}/publish")) == "409 no_papers"
    papers = {"class_id": w.class_id, "subject_ids": w.subjects, "max_marks": 100}
    await ok(await s.admin.post(f"{V1}/exams/{eid}/papers", json=papers), 201)
    assert code(await s.admin.post(f"{V1}/exams/{eid}/papers", json=papers)) == "409 paper_exists"
    assert code(await s.admin.post(f"{V1}/exams/{eid}/publish")) == "409 papers_undated"
    url = f"{V1}/exams/{eid}/schedule/generate"
    session = {"starts_at": "10:00", "ends_at": "12:00"}
    d = await ok(await s.admin.post(url, json={"sessions": [session]}))
    by_subject = {p["subject_name"]: p["sittings"] for p in d["papers"]}
    assert {x["held_on"] for x in by_subject["Mathematics"]} == {str(today)}
    assert {x["held_on"] for x in by_subject["Science"]} == {str(today + timedelta(days=3))}
    for sittings in by_subject.values():
        assert {x["room_id"] for x in sittings} == rooms
        assert len({x["invigilator_membership_id"] for x in sittings} - {None}) == 2
        assert all(x["invigilator_name"] != x["teacher_name"] for x in sittings)
    assert code(await s.admin.post(url, json={"sessions": [session]})) == "409 nothing_to_schedule"
    extra = await ok(
        await s.admin.post(f"{V1}/school/subjects", json={"code": "ART", "name": "Art"}), 201
    )
    await ok(
        await s.admin.put(
            f"{V1}/school/class-subjects",
            json={"class_id": w.class_id, "subject_id": extra["id"], "periods_per_week": 1},
        )
    )
    more = {**papers, "subject_ids": [extra["id"]]}
    await ok(await s.admin.post(f"{V1}/exams/{eid}/papers", json=more), 201)
    assert code(await s.admin.post(url, json={"sessions": [session]})) == "409 not_enough_days"
    await ok(await s.admin.post(f"{V1}/exams/{eid}/publish"), 409)


async def test_marks_scheme_is_fixed_once_marks_exist(s) -> None:
    w = s.w
    d = await finished_exam(s)
    eid = d["exam"]["id"]
    paper = next(p for p in d["papers"] if p["subject_id"] == w.subjects[0])
    url = f"{V1}/exams/{eid}/papers/{paper['id']}"
    assert code(await s.admin.patch(url, json={"max_marks": 25})) == "409 marks_exist"
    await ok(await s.admin.patch(url, json={"syllabus": "Chapters 1 to 4"}))
    assert (
        code(await s.admin.post(f"{V1}/exams/{eid}/cancel", json={"reason": "Oops"}))
        == "409 results_published"
    )
    with pytest.raises(Exception, match="marks exist"):
        async with scoped_session(school_id=w.school) as db:
            await db.execute(text("UPDATE exam_papers SET max_marks = 25"))
    moved = {"changes": [slot(sitting_of(d, w.subjects[0], w.section_a), 20)], "reason": "Late"}
    assert (
        code(await s.admin.put(f"{V1}/exams/{eid}/schedule", json=moved)) == "409 marks_submitted"
    )


async def test_exam_types_and_terms_are_the_schools_own(s) -> None:
    w = s.w
    url = f"{V1}/exam-types"
    t = await ok(await s.admin.post(url, json={"name": "Quarterly"}), 201)
    assert code(await s.admin.post(url, json={"name": "quarterly"})) == "409 name_taken"
    await ok(await s.admin.patch(f"{url}/{t['id']}", json={"status": "inactive"}))
    body = {
        "name": "Q1",
        "exam_type_id": t["id"],
        "starts_on": str(school_today()),
        "ends_on": str(school_today()),
    }
    assert code(await s.admin.post(f"{V1}/exams", json=body)) == "422 invalid_type"
    await ok(await s.admin.patch(f"{url}/{t['id']}", json={"status": "active"}))
    far = {**body, "starts_on": "2031-01-01", "ends_on": "2031-01-02"}
    assert code(await s.admin.post(f"{V1}/exams", json=far)) == "422 outside_year"
    assert (
        code(await s.admin.post(f"{V1}/exams", json={**body, "term_id": str(uuid.uuid4())}))
        == "422 invalid_term"
    )
    term = await ok(
        await s.admin.post(
            f"{V1}/school/academic-years/{w.year['id']}/terms",
            json={"name": "Term 1", "starts_on": w.year["starts_on"], "ends_on": w.year["ends_on"]},
        ),
        201,
    )
    d = await ok(await s.admin.post(f"{V1}/exams", json={**body, "term_id": term["id"]}), 201)
    assert d["exam"]["term_name"] == "Term 1"
    assert code(await s.admin.post(f"{V1}/exams", json=body)) == "409 name_taken"
    for c in (s.teacher, s.student, s.parent):
        assert (await c.post(url, json={"name": "Mine"})).status_code == 403
        assert (await c.post(f"{V1}/exams", json=body)).status_code == 403
