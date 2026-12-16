"""E2E identity seed for the M2 flow.

Creates ONLY accounts: an active school with a school admin (password + TOTP), three teachers
and a parent (phone, OTP sign-in). Everything the M2 flow tests (years, classes, students,
timetable, attendance, leave, reports) is then created through the real web UI and API.
P1's own E2E already covers registration -> approval -> onboarding, so it isn't repeated.

Run from apps/api (it uses the app's own security functions and the runtime database role):
    uv run --no-sync python ../../tests/e2e/m2_seed.py
The runner passes the password in SCHOOLOS_E2E_PASSWORD; seed_guard.py decides whether seeding is
allowed. Prints one JSON line with the identities the flow needs, never the password.
"""

import asyncio
import json
import secrets
import sys
from datetime import UTC, datetime
from pathlib import Path

sys.path.insert(0, str(Path.cwd()))

import pyotp
from seed_guard import require_seed_password

from app.core.security import encrypt_secret, hash_password, normalize_phone
from app.db.session import scoped_session
from app.models import Membership, School, User, UserCredential


async def main() -> None:
    password = require_seed_password()
    run = secrets.token_hex(3)
    out: dict[str, object] = {}
    async with scoped_session(scope="platform") as db:
        school = School(
            slug=f"e2e-m2-{run}",
            name=f"E2E Operations School {run}",
            status="active",
            onboarding_completed_at=datetime.now(UTC),
        )
        db.add(school)
        await db.flush()
        out["school_name"] = school.name

        async def person(
            role: str, name: str, *, phone: str | None = None, totp: bool = False
        ) -> dict[str, str]:
            email = None if phone else f"e2e-{role}-{run}-{secrets.token_hex(2)}@example.com"
            u = User(full_name=name, email=email, phone=phone, status="active")
            db.add(u)
            await db.flush()
            secret = pyotp.random_base32() if totp else None
            if not phone:
                db.add(
                    UserCredential(
                        user_id=u.id,
                        password_hash=hash_password(password),
                        totp_secret_enc=encrypt_secret(secret, f"totp:{u.id}") if secret else None,
                        totp_enabled_at=datetime.now(UTC) if secret else None,
                    )
                )
            m = Membership(
                school_id=school.id,
                user_id=u.id,
                role=role,
                status="active",
                accepted_at=None if role == "parent" else datetime.now(UTC),
            )
            db.add(m)
            await db.flush()
            return {
                "email": email or "",
                "phone": phone or "",
                "name": name,
                "totp": secret or "",
                "membership_id": str(m.id),
            }

        out["admin"] = await person("school_admin", "Meena Iyer", totp=True)
        out["teacher"] = await person("teacher", "Suresh Babu")
        out["teacher2"] = await person("teacher", "Farida Begum")
        out["outsider"] = await person("teacher", "Kiran Das")
        raw_phone = f"9{secrets.randbelow(10**9):09d}"
        out["parent"] = await person("parent", "Lakshmi Reddy", phone=normalize_phone(raw_phone))
        out["parent_phone_local"] = raw_phone
    print(json.dumps(out))


asyncio.run(main())
