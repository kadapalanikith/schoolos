"""M2 fixtures: build a realistic school through the real API (as its admin), so every
test exercises the same authorization, validation and RLS paths as production."""

import secrets
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime, timedelta
from zoneinfo import ZoneInfo

from httpx import AsyncClient
from sqlalchemy import update

from app.core.security import hash_password
from app.db.session import scoped_session
from app.models import Membership, Student, User, UserCredential
from tests.helpers import (
    PASSWORD,
    Person,
    login,
    login_parent,
    seed_link,
    seed_member,
    seed_school,
    use_school,
)


def school_today() -> date:
    return datetime.now(ZoneInfo("Asia/Kolkata")).date()


@dataclass
class World:
    school: uuid.UUID
    admin: Person
    teacher: Person  # class teacher of section A, teaches subject 0 in A
    teacher2: Person  # teaches subject 1 in B
    outsider_teacher: Person  # no assignment anywhere
    parent: Person  # verified guardian of students[0]
    student_person: Person  # sign-in of students[0]
    year: dict
    class_id: str
    section_a: str
    section_b: str
    subjects: list[str]
    students: list[str]  # 0-2 in section A, 3 in section B
    student_login_id: str
    extra: dict = field(default_factory=dict)


async def ok(r, status: int = 200):  # type: ignore[no-untyped-def]
    assert r.status_code == status, f"{r.status_code} {r.text}"
    return (
        r.json()
        if r.content and r.headers.get("content-type", "").startswith("application/json")
        else r
    )


async def seed_student_login(
    school_id: uuid.UUID, student_id: uuid.UUID | str
) -> tuple[Person, str]:
    login_id = f"s{secrets.token_hex(4)}@test-school"
    async with scoped_session(scope="platform") as db:
        u = User(full_name=f"Student {secrets.token_hex(2)}", login_id=login_id, status="active")
        db.add(u)
        await db.flush()
        db.add(UserCredential(user_id=u.id, password_hash=hash_password(PASSWORD)))
        m = Membership(
            school_id=school_id,
            user_id=u.id,
            role="student",
            status="active",
            accepted_at=datetime.now(UTC),
        )
        db.add(m)
        await db.flush()
        person = Person(u.id, u.full_name, password=PASSWORD, memberships={"student": m.id})
    async with scoped_session(school_id=school_id) as db:
        await db.execute(
            update(Student).where(Student.id == uuid.UUID(str(student_id))).values(user_id=u.id)
        )
    return person, login_id


async def build_world(admin_client: AsyncClient, *, attendance_mode: str = "daily") -> World:
    """School with an active year around today, every weekday a working day (tests must
    pass on any day), one class with sections A and B, two subjects, assignments,
    four enrolled students, a verified parent and a student sign-in."""
    school = await seed_school()
    admin = await seed_member(school, "school_admin")
    teacher = await seed_member(school, "teacher")
    teacher2 = await seed_member(school, "teacher")
    outsider = await seed_member(school, "teacher")
    parent = await seed_member(school, "parent")
    await login(admin_client, admin)
    await use_school(admin_client, admin.memberships["school_admin"])
    c = admin_client
    today = school_today()
    await ok(
        await c.patch(
            "/api/v1/school/settings",
            json={"working_days": [1, 2, 3, 4, 5, 6, 7], "attendance_mode": attendance_mode},
        )
    )
    year = await ok(
        await c.post(
            "/api/v1/school/academic-years",
            json={
                "name": f"Y{secrets.token_hex(2)}",
                "starts_on": str(today - timedelta(days=120)),
                "ends_on": str(today + timedelta(days=200)),
            },
        ),
        201,
    )
    year = await ok(await c.post(f"/api/v1/school/academic-years/{year['id']}/activate"))
    cls = await ok(
        await c.post("/api/v1/school/classes", json={"name": "Class 6", "sort_order": 6}), 201
    )
    a = await ok(
        await c.post(
            "/api/v1/school/sections",
            json={
                "class_id": cls["id"],
                "name": "A",
                "class_teacher_membership_id": str(teacher.memberships["teacher"]),
            },
        ),
        201,
    )
    b = await ok(
        await c.post("/api/v1/school/sections", json={"class_id": cls["id"], "name": "B"}), 201
    )
    subjects = []
    for code, name in (("MATH", "Mathematics"), ("SCI", "Science")):
        s = await ok(
            await c.post("/api/v1/school/subjects", json={"code": code, "name": name}), 201
        )
        subjects.append(s["id"])
        await ok(
            await c.put(
                "/api/v1/school/class-subjects",
                json={"class_id": cls["id"], "subject_id": s["id"], "periods_per_week": 6},
            )
        )
    await ok(
        await c.post(
            "/api/v1/school/teaching-assignments",
            json={
                "section_id": a["id"],
                "subject_id": subjects[0],
                "teacher_membership_id": str(teacher.memberships["teacher"]),
            },
        ),
        201,
    )
    await ok(
        await c.post(
            "/api/v1/school/teaching-assignments",
            json={
                "section_id": b["id"],
                "subject_id": subjects[1],
                "teacher_membership_id": str(teacher2.memberships["teacher"]),
            },
        ),
        201,
    )
    students = []
    for i, (name, section) in enumerate(
        (("Anu Reddy", a), ("Bala Naik", a), ("Chitra Rao", a), ("Dev Kumar", b))
    ):
        st = await ok(
            await c.post(
                "/api/v1/school/students",
                json={
                    "full_name": name,
                    "section_id": section["id"],
                    "roll_number": i + 1,
                    "gender": "female" if i % 2 == 0 else "male",
                    "date_of_birth": "2014-06-15",
                    "admission_date": str(today - timedelta(days=60)),
                },
            ),
            201,
        )
        students.append(st["id"])
    student_person, login_id = await seed_student_login(school, students[0])
    await seed_link(
        school,
        uuid.UUID(students[0]),
        parent.memberships["parent"],
        status="verified",
        verifier=admin.user_id,
    )
    return World(
        school=school,
        admin=admin,
        teacher=teacher,
        teacher2=teacher2,
        outsider_teacher=outsider,
        parent=parent,
        student_person=student_person,
        year=year,
        class_id=cls["id"],
        section_a=a["id"],
        section_b=b["id"],
        subjects=subjects,
        students=students,
        student_login_id=login_id,
    )


async def as_teacher(client: AsyncClient, person: Person, kind: str = "web") -> None:
    await login(client, person, kind=kind)
    await use_school(client, person.memberships["teacher"])


async def as_student(client: AsyncClient, w: World, kind: str = "web") -> None:
    await login(client, w.student_person, identifier=w.student_login_id, kind=kind)
    await use_school(client, w.student_person.memberships["student"])


async def as_parent(client: AsyncClient, w: World, kind: str = "web") -> None:
    await login_parent(client, w.parent.phone or "", kind=kind)
    await use_school(client, w.parent.memberships["parent"])
