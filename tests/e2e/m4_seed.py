"""E2E seed for the M4 flow: two schools with synthetic people only, each with an accountant.

Like m3_seed.py it reuses the API-driven test world for years, classes, students and guardians.
Everything M4 adds (fees, invoices, payments, announcements, messages) is created by the flow.
The guardian of school A has two verified children, one in each section.

Run from apps/api (it uses the app's own security functions and the runtime database role):
    uv run --no-sync python ../../tests/e2e/m4_seed.py
The runner passes the password in SCHOOLOS_E2E_PASSWORD; seed_guard.py decides whether seeding is
allowed. Prints one JSON line with the identities the flow needs, never the password.

    m4_seed.py run-jobs <school id>    runs the background jobs that are due for one school
    m4_seed.py day-start <school id>   does what the worker does each morning, then runs them
    m4_seed.py event <school id> <ref> prints a signed provider event for a paid simulator order, so
                                       the flow can deliver it again, as providers do
"""

import asyncio
import json
import sys
import uuid
from datetime import UTC, datetime, time
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

from seed_guard import SeedRefusedError, require_seed_password
from sqlalchemy import update

from app.db.session import scoped_session
from app.models import AcademicYear, School, User
from tests.helpers import PASSWORD, Person, make_client, seed_link, seed_member
from tests.m2_helpers import World, build_world, school_today

PEOPLE = {
    "a": (
        "Example Public School",
        {
            "admin": "Meena Iyer",
            "teacher": "Suresh Babu",
            "teacher2": "Farida Begum",
            "outsider_teacher": "Kiran Das",
            "parent": "Lakshmi Reddy",
            "student_person": "Anu Reddy",
        },
        "Joseph Mathew",
    ),
    "b": ("Sample High School", {"admin": "Ravi Menon", "parent": "Sita Rao"}, "Nila Das"),
}


def who(p: Person) -> dict[str, str]:
    return {"email": p.email or "", "phone": p.phone or "", "totp": p.totp_secret or ""}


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


async def seed() -> None:
    if require_seed_password() != PASSWORD:
        raise SeedRefusedError("the test helpers didn't pick up the run's password.")
    from app.main import create_app  # builds the app on import, so only after the checks

    app = create_app()
    out: dict[str, object] = {}
    for key, (school, people, accountant_name) in PEOPLE.items():
        admin = make_client(app)
        w = await build_world(admin)
        await admin.aclose()
        accountant = await seed_member(w.school, "accountant")
        await rename(w, school, people)
        async with scoped_session(scope="platform") as db:
            await db.execute(
                update(User).where(User.id == accountant.user_id).values(full_name=accountant_name)
            )
        if key == "a":
            await seed_link(
                w.school,
                uuid.UUID(w.students[3]),
                w.parent.memberships["parent"],
                verifier=w.admin.user_id,
            )
        out[key] = {
            "school_id": str(w.school),
            "school_name": school,
            "admin": who(w.admin),
            "accountant": who(accountant),
            "teacher": who(w.teacher),
            "outsider": who(w.outsider_teacher),
            "parent": who(w.parent),
            "student": {"login_id": w.student_login_id},
            "students": w.students,
            "class_id": w.class_id,
            "section_a": w.section_a,
            "section_b": w.section_b,
        }
    print(json.dumps(out))


async def work(command: str, school: uuid.UUID) -> None:
    require_seed_password()
    from app.services import handlers, jobs, reminders

    handlers.register()
    if command == "day-start":
        await reminders.schedule(school, datetime.combine(school_today(), time(6, 0), UTC))
    print(json.dumps({"done": await jobs.run_due_jobs(school)}))


async def event(school: uuid.UUID, ref: str) -> None:
    require_seed_password()
    from app.integrations.payments import simulator
    from app.models import PaymentGatewayAccount
    from app.services import checkout

    order = await simulator.load(ref)
    if order is None:
        raise SystemExit("There is no such simulator order.")
    body = json.dumps({"event_id": uuid.uuid4().hex, "event": "order.paid", "order": order})
    async with scoped_session(school_id=school) as db:
        account = uuid.UUID(str(order["webhook_path"]).rsplit("/", 1)[1])
        row = await db.get(PaymentGatewayAccount, account)
        provider = checkout.provider_for(row) if row else None
    if not isinstance(provider, simulator.SimulatorProvider):
        raise SystemExit("That order doesn't belong to the simulator.")
    signature = provider.sign(body.encode())
    print(json.dumps({"path": order["webhook_path"], "body": body, "signature": signature}))


if len(sys.argv) == 4 and sys.argv[1] == "event":
    asyncio.run(event(uuid.UUID(sys.argv[2]), sys.argv[3]))
elif len(sys.argv) == 3 and sys.argv[1] in ("run-jobs", "day-start"):
    asyncio.run(work(sys.argv[1], uuid.UUID(sys.argv[2])))
else:
    asyncio.run(seed())
