"""Integration-test helpers: seed data through the same scoped database contexts the
application uses (so RLS applies), and drive the real HTTP API."""

import os
import secrets
import uuid
from dataclasses import dataclass, field

import pyotp
from httpx import ASGITransport, AsyncClient, Request
from sqlalchemy import text

from app.core.security import encrypt_secret, hash_password
from app.db.session import scoped_session
from app.integrations.sms.development import read_outbox
from app.models import (
    GuardianLink,
    Membership,
    PlatformRoleAssignment,
    School,
    Student,
    User,
    UserCredential,
)

# Accounts in the pytest database. The E2E seed sets its own random password for each run.
PASSWORD = os.environ.get("SCHOOLOS_E2E_PASSWORD") or "correct horse battery staple"


def rand_ip() -> str:
    return f"10.{secrets.randbelow(250)}.{secrets.randbelow(250)}.{secrets.randbelow(250) + 1}"


def rand_phone() -> str:
    return "+919" + "".join(str(secrets.randbelow(10)) for _ in range(9))


def rand_email(prefix: str = "user") -> str:
    return f"{prefix}.{secrets.token_hex(5)}@example.com"


def make_client(app, *, ip: str | None = None) -> AsyncClient:  # type: ignore[no-untyped-def]
    """HTTPS test client with its own cookie jar and client IP. Cookie-authenticated
    unsafe requests automatically carry the CSRF header, like the real web app."""
    client_ip = ip or rand_ip()
    holder: dict[str, AsyncClient] = {}

    async def add_csrf(request: Request) -> None:
        c = holder["c"]
        token = c.cookies.get("schoolos_csrf")
        if (
            token
            and request.method not in ("GET", "HEAD", "OPTIONS")
            and "x-csrf-token" not in request.headers
        ):
            request.headers["x-csrf-token"] = token

    c = AsyncClient(
        transport=ASGITransport(app=app),
        base_url="https://test",
        headers={"x-forwarded-for": client_ip},
        event_hooks={"request": [add_csrf]},
    )
    holder["c"] = c
    return c


@dataclass
class Person:
    user_id: uuid.UUID
    full_name: str
    email: str | None = None
    phone: str | None = None
    password: str | None = None
    totp_secret: str | None = None
    memberships: dict[str, uuid.UUID] = field(default_factory=dict)  # role -> membership id


async def seed_school(status: str = "active", name: str | None = None) -> uuid.UUID:
    async with scoped_session(scope="platform") as db:
        s = School(
            slug=f"t-{secrets.token_hex(6)}",
            name=name or f"Test School {secrets.token_hex(3)}",
            status=status,
            onboarding_completed_at=None,
        )
        if status == "active":
            from datetime import UTC, datetime

            s.onboarding_completed_at = datetime.now(UTC)
        db.add(s)
        await db.flush()
        return s.id


async def seed_user(
    *,
    email: str | None = None,
    phone: str | None = None,
    password: str | None = PASSWORD,
    totp: bool = False,
    status: str = "active",
    name: str | None = None,
) -> Person:
    secret = pyotp.random_base32() if totp else None
    async with scoped_session(scope="platform") as db:
        u = User(
            full_name=name or f"Person {secrets.token_hex(3)}",
            email=email,
            phone=phone,
            status=status,
        )
        db.add(u)
        await db.flush()
        if password or secret:
            from datetime import UTC, datetime

            db.add(
                UserCredential(
                    user_id=u.id,
                    password_hash=hash_password(password) if password else None,
                    totp_secret_enc=encrypt_secret(secret, f"totp:{u.id}") if secret else None,
                    totp_enabled_at=datetime.now(UTC) if secret else None,
                )
            )
        return Person(u.id, u.full_name, email, phone, password, secret)


async def seed_platform_admin() -> Person:
    p = await seed_user(email=rand_email("ops"), totp=True)
    async with scoped_session(scope="platform") as db:
        db.add(PlatformRoleAssignment(user_id=p.user_id, role="platform_super_admin"))
    return p


async def add_membership(
    person: Person, school_id: uuid.UUID, role: str, status: str = "active"
) -> uuid.UUID:
    """Seeds an already-accepted membership (platform scope, the only scope allowed to record
    acceptance on someone's behalf). status='invited' seeds a not-yet-accepted one."""
    from datetime import UTC, datetime

    accepted = None if status == "invited" or role == "parent" else datetime.now(UTC)
    async with scoped_session(scope="platform") as db:
        m = Membership(
            school_id=school_id,
            user_id=person.user_id,
            role=role,
            status=status,
            accepted_at=accepted,
        )
        db.add(m)
        await db.flush()
        person.memberships[role] = m.id
        return m.id


async def seed_member(school_id: uuid.UUID, role: str, *, status: str = "active") -> Person:
    if role == "parent":
        p = await seed_user(phone=rand_phone(), password=None)
    else:
        p = await seed_user(email=rand_email(role), totp=role in ("school_admin", "accountant"))
    await add_membership(p, school_id, role, status)
    return p


async def seed_student(school_id: uuid.UUID, name: str | None = None) -> uuid.UUID:
    async with scoped_session(school_id=school_id) as db:
        s = Student(
            school_id=school_id,
            admission_number=f"A{secrets.token_hex(4)}",
            full_name=name or f"Student {secrets.token_hex(3)}",
        )
        db.add(s)
        await db.flush()
        return s.id


async def seed_link(
    school_id: uuid.UUID,
    student_id: uuid.UUID,
    parent_membership_id: uuid.UUID,
    status: str = "verified",
    verifier: uuid.UUID | None = None,
) -> uuid.UUID:
    from datetime import UTC, datetime

    now = datetime.now(UTC)
    async with scoped_session(school_id=school_id) as db:
        g = GuardianLink(
            school_id=school_id,
            student_id=student_id,
            parent_membership_id=parent_membership_id,
            relationship="mother",
            status=status,
        )
        if status in ("verified", "revoked"):
            g.verified_by, g.verified_at = verifier or uuid.uuid4(), now
        if status == "revoked":
            g.revoked_by, g.revoked_at = verifier or uuid.uuid4(), now
        db.add(g)
        await db.flush()
        return g.id


def totp_codes(secret: str) -> list[str]:
    """Codes for the current and next time step (the server accepts ±1 step, once each)."""
    t = pyotp.TOTP(secret)
    import time

    now = int(time.time())
    return [t.at(now), t.at(now + 30)]


async def login(
    client: AsyncClient, person: Person, *, identifier: str | None = None, kind: str = "web"
) -> dict:
    """Password (+ TOTP when required) login. Returns the AuthResult JSON."""
    r = await client.post(
        "/api/v1/auth/login",
        json={
            "identifier": identifier or person.email,
            "password": person.password,
            "client": kind,
        },
    )
    assert r.status_code == 200, r.text
    body = r.json()
    if body["status"] == "mfa_required":
        assert person.totp_secret
        for code in totp_codes(person.totp_secret):
            r = await client.post(
                "/api/v1/auth/mfa/verify", json={"mfa_token": body["mfa_token"], "code": code}
            )
            if r.status_code == 200:
                break
        assert r.status_code == 200, r.text
        body = r.json()
    assert body["status"] == "authenticated", body
    if kind == "mobile":
        client.headers["authorization"] = f"Bearer {body['tokens']['access_token']}"
    return body


async def otp_code(phone: str) -> str | None:
    box = await read_outbox(phone)
    return str(box[0]["variables"]["otp"]) if box else None  # type: ignore[index]


async def login_parent(client: AsyncClient, phone: str, kind: str = "web") -> dict:
    r = await client.post("/api/v1/auth/otp/request", json={"phone": phone})
    assert r.status_code == 202, r.text
    code = await otp_code(phone)
    assert code, "no OTP delivered"
    r = await client.post(
        "/api/v1/auth/otp/verify", json={"phone": phone, "code": code, "client": kind}
    )
    assert r.status_code == 200, r.text
    body = r.json()
    if kind == "mobile":
        client.headers["authorization"] = f"Bearer {body['tokens']['access_token']}"
    return body


async def use_school(client: AsyncClient, membership_id: uuid.UUID) -> dict:
    r = await client.post(
        "/api/v1/auth/session/context", json={"kind": "school", "membership_id": str(membership_id)}
    )
    assert r.status_code == 200, r.text
    return r.json()


async def owner_sql(sql: str, params: dict | None = None, *, scope: str | None = None) -> list:
    """Run SQL as the table owner (still subject to FORCE RLS) — for assertions only."""
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(os.environ["SCHOOLOS_MIGRATION_DATABASE_URL"])
    try:
        async with engine.begin() as c:
            if scope:
                await c.execute(text("SELECT set_config('app.scope', :s, true)"), {"s": scope})
            result = await c.execute(text(sql), params or {})
            return list(result.all()) if result.returns_rows else []
    finally:
        await engine.dispose()
