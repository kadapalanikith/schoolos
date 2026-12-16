"""E2E seed for the M3 flow: two schools with synthetic people only.

M2's own flow already proves that years, classes, students and guardians can be created through
the product, so this reuses the API-driven test world for them. Everything M3 adds (exam types,
grades, exams, marks, results, assignments, report cards) is created by the flow itself.

Run from apps/api (it uses the app's own security functions and the runtime database role):
    uv run --no-sync python ../../tests/e2e/m3_seed.py
The runner passes the password in SCHOOLOS_E2E_PASSWORD; seed_guard.py decides whether seeding is
allowed. Prints one JSON line with the identities the flow needs, never the password.
"""

import asyncio
import json
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from seed_guard import SeedRefusedError, require_seed_password
from sqlalchemy import update

from app.db.session import scoped_session
from app.models import AcademicYear, School, User
from tests.helpers import PASSWORD, Person, make_client
from tests.m2_helpers import World, build_world, ok

V1 = "/api/v1"


def who(p: Person, **extra: str) -> dict[str, str]:
    return {"email": p.email or "", "phone": p.phone or "", "totp": p.totp_secret or "", **extra}


async def rename(w: World, school: str, people: dict[str, str]) -> None:
    async with scoped_session(scope="platform") as db:
        await db.execute(update(School).where(School.id == w.school).values(name=school))
        for attr, name in people.items():
            person: Person = getattr(w, attr)
            await db.execute(update(User).where(User.id == person.user_id).values(full_name=name))
    async with scoped_session(school_id=w.school) as db:
        year = uuid.UUID(w.year["id"])
        await db.execute(
            update(AcademicYear).where(AcademicYear.id == year).values(name="This year")
        )


async def main() -> None:
    if require_seed_password() != PASSWORD:
        raise SeedRefusedError("the test helpers didn't pick up the run's password.")
    from app.main import create_app  # builds the app on import, so only after the checks

    app = create_app()
    out: dict[str, object] = {}
    for key, school, people in (
        (
            "a",
            "Example Public School",
            {
                "admin": "Meena Iyer",
                "teacher": "Suresh Babu",
                "teacher2": "Farida Begum",
                "outsider_teacher": "Kiran Das",
                "parent": "Lakshmi Reddy",
                "student_person": "Anu Reddy",
            },
        ),
        ("b", "Sample High School", {"admin": "Ravi Menon", "teacher": "Asha Pillai"}),
    ):
        admin = make_client(app)
        w = await build_world(admin)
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
        await rename(w, school, people)
        await admin.aclose()
        out[key] = {
            "school_name": school,
            "admin": who(w.admin),
            "teacher": who(w.teacher),
            "teacher2": who(w.teacher2),
            "outsider": who(w.outsider_teacher),
            "parent": who(w.parent),
            "student": {"login_id": w.student_login_id},
            "student_id": w.students[0],
            "section_a": w.section_a,
        }
    print(json.dumps(out))


asyncio.run(main())
