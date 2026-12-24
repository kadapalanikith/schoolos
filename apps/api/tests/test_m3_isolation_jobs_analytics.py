"""Cross-school isolation of every M3 table and endpoint, background jobs and notices, and
analytics that never say more than the viewer may know."""

import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import select, text

from app.db.session import scoped_session
from app.models import BackgroundJob, GuardianLink, Notification
from app.services import jobs, notices
from tests.m2_helpers import ok, school_today
from tests.m3_helpers import (
    V1,
    code,
    entry,
    finished_exam,
    make_exam,
    open_school,
    sitting_of,
    soon,
)

TABLES = (
    "academic_settings", "grading_schemes", "assignments", "submissions", "submission_events",
    "academic_files", "exam_types", "exams", "exam_papers", "exam_sittings",
    "exam_schedule_changes", "exam_marks", "marks_history", "result_publications", "exam_results",
    "report_card_runs", "report_card_exams", "report_cards", "notifications", "background_jobs",
)  # fmt: skip


@pytest.fixture
async def s(app):  # type: ignore[no-untyped-def]
    school = await open_school(app)
    yield school
    await school.close()


async def full_school(s) -> dict[str, str]:  # type: ignore[no-untyped-def]
    """Every M3 table has at least one row for this school."""
    w = s.w
    a = await ok(
        await s.teacher.post(
            f"{V1}/assignments",
            json={
                "section_id": w.section_a,
                "subject_id": w.subjects[0],
                "title": "Essay",
                "due_at": soon(days=2),
            },
        ),
        201,
    )
    pdf = {"file_name": "a.txt", "content_base64": "aGVsbG8="}
    f = await ok(await s.teacher.post(f"{V1}/assignments/{a['id']}/files", json=pdf), 201)
    await ok(await s.teacher.post(f"{V1}/assignments/{a['id']}/publish"))
    await ok(await s.student.put(f"{V1}/me/assignments/{a['id']}/submission", json={"body": "Hi"}))
    await ok(await s.student.post(f"{V1}/me/assignments/{a['id']}/submit"))
    rows = await ok(await s.teacher.get(f"{V1}/assignments/{a['id']}/submissions"))
    sub = next(r["submission_id"] for r in rows if r["submission_id"])
    future = await make_exam(s, "Future", start_hour=18)
    move = {
        "changes": [
            {
                "sitting_id": sitting_of(future, w.subjects[0], w.section_a),
                "held_on": str(school_today() + timedelta(days=2)),
                "starts_at": "09:00",
                "ends_at": "10:00",
            }
        ],
        "reason": "Moved",
    }
    await ok(await s.admin.put(f"{V1}/exams/{future['exam']['id']}/schedule", json=move))
    d = await finished_exam(s)
    eid = d["exam"]["id"]
    body = {"section_id": w.section_a, "title": "Term", "exams": [{"exam_id": eid}]}
    run = await ok(await s.admin.post(f"{V1}/report-cards/runs", json=body), 201)
    rid = run["run"]["id"]
    await ok(await s.admin.post(f"{V1}/report-cards/runs/{rid}/send"))
    await ok(await s.admin.post(f"{V1}/report-cards/runs/{rid}/publish"))
    await jobs.run_due_jobs(w.school)
    inbox = await ok(await s.student.get(f"{V1}/me/notifications"))
    schemes = await ok(await s.admin.get(f"{V1}/school/grading-schemes"))
    return {
        "assignment": a["id"],
        "file": f["id"],
        "submission": sub,
        "exam": eid,
        "paper": d["papers"][0]["id"],
        "sitting": sitting_of(d, w.subjects[0], w.section_a),
        "run": rid,
        "card": next(c["id"] for c in run["cards"] if c["student_id"] == w.students[0]),
        "notice": inbox["items"][0]["id"],
        "scheme": schemes[0]["id"],
        "type": d["exam"]["exam_type_id"],
    }


async def test_school_b_cannot_reach_anything_of_school_a(s, app) -> None:
    ids = await full_school(s)
    a = s.w
    b = await open_school(app)
    try:
        requests = [
            (b.admin, "GET", f"/assignments/{ids['assignment']}", None),
            (b.teacher, "GET", f"/assignments/{ids['assignment']}", None),
            (b.teacher, "POST", f"/assignments/{ids['assignment']}/close", None),
            (b.teacher, "GET", f"/submissions/{ids['submission']}", None),
            (b.student, "GET", f"/me/assignments/{ids['assignment']}", None),
            (b.student, "POST", f"/me/assignments/{ids['assignment']}/submit", None),
            (b.admin, "GET", f"/exams/{ids['exam']}", None),
            (b.admin, "POST", f"/exams/{ids['exam']}/cancel", {"reason": "Mine now"}),
            (b.admin, "PATCH", f"/exams/{ids['exam']}/papers/{ids['paper']}", {"max_marks": 1}),
            (b.admin, "PATCH", f"/exam-types/{ids['type']}", {"name": "Hacked"}),
            (b.admin, "GET", f"/marks/registers/{ids['sitting']}", None),
            (
                b.teacher,
                "PUT",
                f"/marks/registers/{ids['sitting']}",
                {"entries": [entry(a.students[0], 1)]},
            ),
            (
                b.admin,
                "POST",
                f"/marks/registers/{ids['sitting']}/review",
                {"action": "reopen", "reason": "Mine"},
            ),
            (b.admin, "GET", f"/exams/{ids['exam']}/results/{a.section_a}", None),
            (
                b.admin,
                "POST",
                f"/exams/{ids['exam']}/results/withdraw",
                {"section_id": a.section_a, "reason": "Mine"},
            ),
            (b.admin, "GET", f"/report-cards/runs/{ids['run']}", None),
            (b.admin, "GET", f"/report-cards/runs/{ids['run']}/pdf", None),
            (b.admin, "POST", f"/report-cards/runs/{ids['run']}/revise", {"reason": "Mine"}),
            (b.admin, "GET", f"/analytics/exams/{ids['exam']}", None),
            (b.admin, "GET", f"/analytics/students/{a.students[0]}", None),
            (b.admin, "POST", f"/school/grading-schemes/{ids['scheme']}/archive", None),
            (b.parent, "GET", f"/me/children/{a.students[0]}/results", None),
            (b.parent, "GET", f"/me/children/{a.students[0]}/report-cards", None),
            (b.parent, "GET", f"/me/children/{a.students[0]}/progress", None),
        ]
        for c in (b.admin, b.teacher, b.student, b.parent):
            requests += [
                (c, "GET", f"/report-cards/{ids['card']}", None),
                (c, "GET", f"/report-cards/{ids['card']}/pdf", None),
                (c, "GET", f"/academic-files/{ids['file']}", None),
                (c, "POST", f"/me/notifications/{ids['notice']}/read", None),
            ]
        for c, method, path, body in requests:
            r = await c.request(method, V1 + path, json=body)
            assert r.status_code == 404, f"{method} {path}: {r.status_code} {r.text}"
        # Nor can school B point its own records at school A's.
        r = await b.teacher.post(
            f"{V1}/assignments",
            json={
                "section_id": a.section_a,
                "subject_id": a.subjects[0],
                "title": "Theft",
                "due_at": soon(days=1),
            },
        )
        assert r.status_code == 403
        own = await make_exam(b, publish=False)
        r = await b.admin.post(
            f"{V1}/exams/{own['exam']['id']}/papers",
            json={"class_id": a.class_id, "subject_ids": a.subjects, "max_marks": 10},
        )
        assert r.status_code == 409
        run = {"section_id": a.section_a, "title": "Theft", "exams": [{"exam_id": ids["exam"]}]}
        assert (await b.admin.post(f"{V1}/report-cards/runs", json=run)).status_code == 404
    finally:
        await b.close()


async def test_row_level_security_covers_every_m3_table(s) -> None:
    await full_school(s)
    for table in TABLES:
        async with scoped_session(school_id=s.w.school) as db:
            mine = (await db.execute(text(f"SELECT count(*) FROM {table}"))).scalar_one()
            foreign = (
                await db.execute(
                    text(f"SELECT count(*) FROM {table} WHERE school_id <> :s"), {"s": s.w.school}
                )
            ).scalar_one()
        assert mine > 0 and foreign == 0, table
        async with scoped_session(school_id=uuid.uuid4()) as db:
            assert (await db.execute(text(f"SELECT count(*) FROM {table}"))).scalar_one() == 0, (
                table
            )
        async with scoped_session() as db:  # no school at all
            assert (await db.execute(text(f"SELECT count(*) FROM {table}"))).scalar_one() == 0, (
                table
            )
    # The worker's platform scope reads jobs and nothing else of M3.
    async with scoped_session(scope="platform") as db:
        for table in TABLES:
            n = (await db.execute(text(f"SELECT count(*) FROM {table}"))).scalar_one()
            assert (n > 0) == (table == "background_jobs"), table
    with pytest.raises(Exception, match="row-level security"):
        async with scoped_session(school_id=uuid.uuid4()) as db:
            await db.execute(
                text("INSERT INTO exam_types (school_id, name) VALUES (:s, 'Smuggled')"),
                {"s": s.w.school},
            )


# ---- jobs and notices -----------------------------------------------------------------------------


async def inbox(c) -> list[str]:  # type: ignore[no-untyped-def]
    return [n["title"] for n in (await ok(await c.get(f"{V1}/me/notifications")))["items"]]


async def test_notices_reach_the_right_people_once(s) -> None:
    d = await finished_exam(s)
    assert await inbox(s.student) == []  # nothing is sent inside the request
    assert await jobs.run_due_jobs(s.w.school) == 2
    assert sorted(await inbox(s.student)) == ["Exam results published", "Exam timetable published"]
    assert sorted(await inbox(s.parent)) == ["Exam results published", "Exam timetable published"]
    assert await inbox(s.teacher) == ["Exam timetable published"]
    assert await inbox(s.outsider) == [] and await inbox(s.admin) == []
    # Doing the same work again (a crash after the work, say) doesn't repeat the notice.
    async with scoped_session(school_id=s.w.school) as db:
        await db.execute(text("UPDATE background_jobs SET status = 'queued'"))
    assert await jobs.run_due_jobs(s.w.school) == 2
    assert len(await inbox(s.student)) == 2
    # No marks, grades or names of students in any notice or job.
    async with scoped_session(school_id=s.w.school) as db:
        for n in (await db.execute(select(Notification))).scalars():
            assert "Anu" not in n.title + n.body and "75" not in n.title + n.body
        for j in (await db.execute(select(BackgroundJob))).scalars():
            assert "Anu" not in str(j.payload) and d["exam"]["name"] not in str(j.payload)
    box = await ok(await s.student.get(f"{V1}/me/notifications"))
    assert box["unread"] == 2
    first = box["items"][0]["id"]
    assert (await s.parent.post(f"{V1}/me/notifications/{first}/read")).status_code == 404
    assert (await ok(await s.student.post(f"{V1}/me/notifications/{first}/read")))["unread"] == 1
    assert (await ok(await s.student.post(f"{V1}/me/notifications/read-all")))["unread"] == 0


async def test_a_revoked_guardian_is_not_told(s) -> None:
    await finished_exam(s)
    async with scoped_session(school_id=s.w.school) as db:
        link = (await db.execute(select(GuardianLink))).scalars().one()
        link.status, link.revoked_at, link.revoked_by = (
            "revoked",
            datetime.now(UTC),
            s.w.admin.user_id,
        )
    await jobs.run_due_jobs(s.w.school)
    assert await inbox(s.parent) == []


async def test_reminders_follow_the_due_date(s) -> None:
    w = s.w
    body = {
        "section_id": w.section_a,
        "subject_id": w.subjects[0],
        "title": "Map",
        "due_at": soon(days=3),
    }
    a = await ok(await s.teacher.post(f"{V1}/assignments", json=body), 201)
    url = f"{V1}/assignments/{a['id']}"
    await ok(await s.teacher.post(f"{url}/publish"))
    await ok(await s.teacher.patch(url, json={"due_at": soon(days=5)}))
    async with scoped_session(school_id=w.school) as db:  # both reminders come due
        await db.execute(
            text("UPDATE background_jobs SET run_at = now() WHERE kind = 'assignment.due'")
        )
    assert await jobs.run_due_jobs(w.school) == 3
    assert sorted(await inbox(s.student)) == [
        "Mathematics assignment due soon",
        "New Mathematics assignment",
    ]
    # Work that isn't visible yet isn't announced yet.
    later = {
        **body,
        "title": "Later",
        "issued_on": str(school_today() + timedelta(days=1)),
        "due_at": soon(days=4),
    }
    b = await ok(await s.teacher.post(f"{V1}/assignments", json=later), 201)
    await ok(await s.teacher.post(f"{V1}/assignments/{b['id']}/publish"))
    await jobs.run_due_jobs(w.school)
    assert len(await inbox(s.student)) == 2
    assert [x["title"] for x in await ok(await s.student.get(f"{V1}/me/assignments"))] == ["Map"]


async def test_failures_are_retried_then_shown(s, monkeypatch) -> None:
    w = s.w

    async def broken(db, school_id, payload) -> None:  # type: ignore[no-untyped-def]
        raise RuntimeError("Anu Reddy's phone number is +91...")

    monkeypatch.setitem(jobs.HANDLERS, "test.broken", broken)
    async with scoped_session(school_id=w.school) as db:
        await jobs.enqueue(db, w.school, "test.broken", {}, key="b")
        await jobs.enqueue(db, w.school, "test.broken", {}, key="b")  # the same job once
    assert await jobs.run_due_jobs(w.school) == 0
    async with scoped_session(school_id=w.school) as db:
        [j] = (await db.execute(select(BackgroundJob))).scalars()
        assert (j.status, j.attempts, j.last_error) == ("queued", 1, "RuntimeError")
        assert j.run_at > datetime.now(UTC)
    for _ in range(5):
        async with scoped_session(school_id=w.school) as db:
            await db.execute(text("UPDATE background_jobs SET run_at = now()"))
        await jobs.run_due_jobs(w.school)
    health = await ok(await s.admin.get(f"{V1}/school/jobs"))
    assert health["failed"] == 1 and health["problems"][0]["last_error"] == "RuntimeError"
    assert "Anu" not in str(health)
    for c in (s.teacher, s.student, s.parent):
        assert (await c.get(f"{V1}/school/jobs")).status_code == 403

    async def fine(db, school_id, payload) -> None:  # type: ignore[no-untyped-def]
        return None

    monkeypatch.setitem(jobs.HANDLERS, "test.broken", fine)
    await ok(await s.admin.post(f"{V1}/school/jobs/{j.id}/retry"))
    assert await jobs.run_due_jobs(w.school) == 1
    assert code(await s.admin.post(f"{V1}/school/jobs/{j.id}/retry")) == "409 not_failed"


async def test_a_dead_workers_job_is_taken_over_and_workers_share(s, monkeypatch) -> None:
    import asyncio

    ran: list[int] = []

    async def count(db, school_id, payload) -> None:  # type: ignore[no-untyped-def]
        ran.append(payload["n"])

    monkeypatch.setitem(jobs.HANDLERS, "test.count", count)
    async with scoped_session(school_id=s.w.school) as db:
        for n in range(30):
            await jobs.enqueue(db, s.w.school, "test.count", {"n": n}, key=f"c{n}")
    await asyncio.gather(*(jobs.run_due_jobs(s.w.school) for _ in range(3)))
    assert sorted(ran) == list(range(30))
    async with scoped_session(school_id=s.w.school) as db:
        await db.execute(
            text(
                "UPDATE background_jobs SET status = 'running', locked_until = now() - interval "
                "'1 second' WHERE dedupe_key = 'c7'"
            )
        )
    assert await jobs.run_due_jobs() >= 1  # found through the platform scope, like the worker
    assert ran.count(7) == 2


async def test_email_copies_are_off_by_default_and_carry_no_student_data(s, monkeypatch) -> None:
    from app.core.config import get_settings
    from app.integrations.email import read_outbox

    await finished_exam(s)
    await jobs.run_due_jobs(s.w.school)
    assert s.w.teacher.email and await read_outbox(s.w.teacher.email) == []
    monkeypatch.setattr(get_settings(), "academic_emails", True)
    async with scoped_session(school_id=s.w.school) as db:
        await notices.notify(
            db,
            s.w.school,
            [s.w.teacher.memberships["teacher"]],
            kind="exam_schedule",
            title="Exam timetable changed",
            body="The timetable has changed.",
            link="/app/exams",
            key="mail",
        )
    assert await jobs.run_due_jobs(s.w.school) == 1
    [mail] = await read_outbox(s.w.teacher.email)
    assert mail["subject"] == "Exam timetable changed" and str(mail["body"]).endswith("/app/exams")


# ---- analytics and agenda ----------------------------------------------------------------------------


async def test_analytics_match_the_results_and_the_viewer(s) -> None:
    w = s.w
    await ok(
        await s.admin.patch(f"{V1}/school/academic-settings", json={"support_below_percent": 40})
    )
    d = await finished_exam(s)  # totals 75, 20 (absent once), 35 of 100
    url = f"{V1}/analytics/exams/{d['exam']['id']}"
    full = await ok(await s.admin.get(url))
    [sec] = full["sections"]
    assert (sec["students"], sec["average_percent"], sec["passed"], sec["failed"]) == (
        3,
        43.33,
        1,
        2,
    )
    assert [(g["grade"], g["students"]) for g in sec["grades"]] == [
        ("A", 1),
        ("B", 0),
        ("C", 1),
        ("D", 1),
    ]
    science = next(x for x in full["subjects"] if x["subject_name"] == "Science")
    assert (science["scored"], science["absent"], science["average_percent"]) == (2, 1, 55)
    assert [(x["student_name"], x["failed_subjects"]) for x in full["support"]] == [
        ("Bala Naik", ["Science"]),
        ("Chitra Rao", ["Mathematics"]),
    ]
    assert await ok(await s.teacher.get(url)) == full  # class teacher of the only section
    part = await ok(await s.teacher2.get(url))  # teaches science only
    assert part["sections"] == [] and part["support"] == []
    assert [x["subject_name"] for x in part["subjects"]] == ["Science"]
    nothing = await ok(await s.outsider.get(url))
    assert nothing["sections"] == nothing["subjects"] == nothing["publication"] == []
    for c in (s.student, s.parent):
        for path in (
            url,
            f"{V1}/analytics/exams",
            f"{V1}/analytics/students/{w.students[1]}",
            f"{V1}/analytics/teacher",
        ):
            assert (await c.get(path)).status_code == 403
    [point] = await ok(await s.admin.get(f"{V1}/analytics/exams"))
    assert (point["average_percent"], point["passed"], point["failed"]) == (43.33, 1, 2)
    assert await ok(await s.teacher2.get(f"{V1}/analytics/exams")) == []

    # A student's own progress says nothing about classmates.
    own = await ok(await s.student.get(f"{V1}/me/progress"))
    assert [(x["percent"], x["grade"]) for x in own["exams"]] == [(75, "A")]
    assert {"average", "rank", "highest"} & set(
        str(own).replace("'", " ").replace("_", " ").split()
    ) == set()
    assert (await s.parent.get(f"{V1}/me/children/{w.students[1]}/progress")).status_code == 404
    assert (await s.teacher.get(f"{V1}/analytics/students/{w.students[0]}")).status_code == 200
    assert (await s.teacher.get(f"{V1}/analytics/students/{w.students[3]}")).status_code == 404
    assert (await s.teacher2.get(f"{V1}/analytics/students/{w.students[0]}")).status_code == 404


async def test_unpublished_marks_are_in_no_analytics(s) -> None:
    w = s.w
    d = await make_exam(s)
    sid = sitting_of(d, w.subjects[0], w.section_a)
    await ok(
        await s.teacher.put(
            f"{V1}/marks/registers/{sid}", json={"entries": [entry(w.students[0], 9)]}
        )
    )
    for c in (s.admin, s.teacher):
        out = await ok(await c.get(f"{V1}/analytics/exams/{d['exam']['id']}"))
        assert out["sections"] == out["subjects"] == out["support"] == []
        assert await ok(await c.get(f"{V1}/analytics/exams")) == []
    mine = await ok(await s.teacher.get(f"{V1}/analytics/teacher"))
    assert [(r["sitting_id"], r["entered"]) for r in mine["pending_marks"]] == [(sid, 1)]


async def test_agenda_joins_the_calendar_with_own_dates(s) -> None:
    w = s.w
    await ok(
        await s.admin.post(
            f"{V1}/school/calendar",
            json={
                "title": "Sports day",
                "kind": "event",
                "starts_on": str(school_today()),
                "ends_on": str(school_today()),
            },
        ),
        201,
    )
    a = {
        "section_id": w.section_a,
        "subject_id": w.subjects[0],
        "title": "Map",
        "due_at": soon(days=3),
    }
    made = await ok(await s.teacher.post(f"{V1}/assignments", json=a), 201)
    await ok(await s.teacher.post(f"{V1}/assignments/{made['id']}/publish"))
    await make_exam(s)

    async def kinds(c, **params: str) -> list[str]:  # type: ignore[no-untyped-def]
        items = await ok(await c.get(f"{V1}/me/agenda", params=params))
        return sorted(i["kind"] for i in items)

    assert await kinds(s.student) == ["assignment", "event", "exam", "exam"]
    assert await kinds(s.parent) == ["event"]
    assert await kinds(s.parent, student_id=w.students[0]) == [
        "assignment",
        "event",
        "exam",
        "exam",
    ]
    assert await kinds(s.teacher) == ["assignment", "event", "exam"]
    assert await kinds(s.outsider) == ["event"]
    assert await kinds(s.admin) == ["event", "exam", "exam"]
    r = await s.parent.get(f"{V1}/me/agenda", params={"student_id": w.students[1]})
    assert r.status_code == 404
