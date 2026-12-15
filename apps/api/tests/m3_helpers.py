"""M3 fixtures: take a class through a real exam over the API, as the roles that would do it."""

import base64
from datetime import UTC, datetime, timedelta
from typing import Any

from httpx import AsyncClient

from tests.helpers import make_client
from tests.m2_helpers import World, as_parent, as_student, as_teacher, build_world, ok, school_today

V1 = "/api/v1"
BANDS = [
    {"label": "A", "min_percent": 75, "description": "Very good", "is_pass": True},
    {"label": "B", "min_percent": 50, "description": "Good", "is_pass": True},
    {"label": "C", "min_percent": 35, "description": "Fair", "is_pass": True},
    {"label": "D", "min_percent": 0, "description": "Needs support", "is_pass": False},
]
PDF = b"%PDF-1.4\n1 0 obj<<>>endobj\ntrailer<<>>\n%%EOF"


def b64(data: bytes) -> str:
    return base64.b64encode(data).decode()


def soon(**kw: float) -> str:
    return (datetime.now(UTC) + timedelta(**kw)).isoformat()


def code(r: Any) -> str:
    return f"{r.status_code} {r.json()['error']['code']}"


class School:
    """A world with a signed-in client per role."""

    def __init__(self, app: Any, admin: AsyncClient, w: World) -> None:
        self.app, self.admin, self.w = app, admin, w
        self.teacher = make_client(app)
        self.teacher2 = make_client(app)
        self.outsider = make_client(app)
        self.student = make_client(app)
        self.parent = make_client(app)

    async def close(self) -> None:
        for c in (
            self.admin,
            self.teacher,
            self.teacher2,
            self.outsider,
            self.student,
            self.parent,
        ):
            await c.aclose()


async def open_school(app: Any, kind: str = "web") -> School:
    """`kind` is how the teacher, the student and the parent sign in: "web" or "mobile"."""
    admin = make_client(app)
    w = await build_world(admin)
    # The second teacher also teaches science in section A, so a result has two subjects.
    await ok(
        await admin.post(
            f"{V1}/school/teaching-assignments",
            json={
                "section_id": w.section_a,
                "subject_id": w.subjects[1],
                "teacher_membership_id": str(w.teacher2.memberships["teacher"]),
            },
        ),
        201,
    )
    s = School(app, admin, w)
    await as_teacher(s.teacher, w.teacher, kind)
    await as_teacher(s.teacher2, w.teacher2)
    await as_teacher(s.outsider, w.outsider_teacher)
    await as_student(s.student, w, kind)
    await as_parent(s.parent, w, kind)
    await ok(
        await admin.put(f"{V1}/school/grading-schemes", json={"name": "Standard", "bands": BANDS})
    )
    return s


async def make_exam(
    s: School,
    name: str = "Unit test 1",
    *,
    sections: list[str] | None = None,
    subjects: list[str] | None = None,
    publish: bool = True,
    max_marks: float = 50,
    pass_marks: float | None = 17.5,
    start_hour: int = 6,
) -> dict:
    """An exam held today (so marks can be entered), one hour per subject."""
    w, c = s.w, s.admin
    types = await ok(await c.get(f"{V1}/exam-types"))
    if not types:
        types = [await ok(await c.post(f"{V1}/exam-types", json={"name": "Unit test"}), 201)]
    today = str(school_today())
    d = await ok(
        await c.post(
            f"{V1}/exams",
            json={
                "name": name,
                "exam_type_id": types[0]["id"],
                "starts_on": today,
                "ends_on": str(school_today() + timedelta(days=10)),
            },
        ),
        201,
    )
    eid = d["exam"]["id"]
    d = await ok(
        await c.post(
            f"{V1}/exams/{eid}/papers",
            json={
                "class_id": w.class_id,
                "subject_ids": subjects or w.subjects,
                "section_ids": sections or [w.section_a],
                "max_marks": max_marks,
                "pass_marks": pass_marks,
            },
        ),
        201,
    )
    changes = [
        {
            "sitting_id": sitting["id"],
            "held_on": today,
            "starts_at": f"{start_hour + n:02}:00",
            "ends_at": f"{start_hour + n:02}:50",
        }
        for n, p in enumerate(d["papers"])
        for sitting in p["sittings"]
    ]
    d = await ok(await c.put(f"{V1}/exams/{eid}/schedule", json={"changes": changes}))
    if publish:
        d = await ok(await c.post(f"{V1}/exams/{eid}/publish"))
    return d


def sitting_of(d: dict, subject_id: str, section_id: str) -> str:
    return next(
        s["id"]
        for p in d["papers"]
        if p["subject_id"] == subject_id
        for s in p["sittings"]
        if s["section_id"] == section_id
    )


def entry(student: str, value: float | str, revision: int = 0, **extra: Any) -> dict:
    if isinstance(value, str):
        return {"student_id": student, "status": value, "revision": revision, **extra}
    return {
        "student_id": student,
        "status": "scored",
        "marks": value,
        "revision": revision,
        **extra,
    }


async def fill(s: School, d: dict, marks: dict[str, list]) -> None:
    """Enter and submit marks for section A. marks: subject id -> values of students 0-2."""
    for client, subject in ((s.teacher, s.w.subjects[0]), (s.teacher2, s.w.subjects[1])):
        if subject not in marks:
            continue
        sid = sitting_of(d, subject, s.w.section_a)
        rows = [entry(st, v) for st, v in zip(s.w.students, marks[subject], strict=False)]
        await ok(await client.put(f"{V1}/marks/registers/{sid}", json={"entries": rows}))
        await ok(await client.post(f"{V1}/marks/registers/{sid}/submit"))


async def approve_all(s: School, exam_id: str) -> None:
    for r in await ok(await s.admin.get(f"{V1}/marks/registers", params={"exam_id": exam_id})):
        if r["marks_status"] in ("submitted", "under_review"):
            await ok(
                await s.admin.post(
                    f"{V1}/marks/registers/{r['sitting_id']}/review", json={"action": "approve"}
                )
            )


async def publish_results(s: School, exam_id: str, **extra: Any) -> dict:
    return await ok(
        await s.admin.post(
            f"{V1}/exams/{exam_id}/results/publish",
            json={"section_ids": [s.w.section_a], **extra},
        )
    )


async def finished_exam(
    s: School, name: str = "Unit test 1", marks: dict[str, list] | None = None, **kw: Any
) -> dict:
    d = await make_exam(s, name, **kw)
    w = s.w
    await fill(s, d, marks or {w.subjects[0]: [45, 20, 10], w.subjects[1]: [30, "absent", 25]})
    await approve_all(s, d["exam"]["id"])
    return await publish_results(s, d["exam"]["id"])
