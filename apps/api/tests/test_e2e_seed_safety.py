"""The E2E seed scripts refuse anything but a local test target and never print the password."""

import json
import os
import re
import secrets
import subprocess
import sys
import uuid
from pathlib import Path

import pytest
from sqlalchemy import select

from app.core import security
from app.core.config import Settings
from app.core.security import verify_password
from app.db.session import scoped_session
from app.models import AuthSession, Membership, User, UserCredential
from tests.helpers import (
    PASSWORD,
    login,
    make_client,
    seed_member,
    seed_school,
    seed_user,
)

API_DIR = Path(__file__).parents[1]
E2E_DIR = Path(__file__).parents[3] / "tests" / "e2e"
LOCAL_DB = "postgresql+asyncpg://schoolos_app:pw@localhost:5442/schoolos"
PRODUCTION = {
    "SCHOOLOS_ENVIRONMENT": "production",
    "SCHOOLOS_DATABASE_URL": "postgresql+asyncpg://app:pw@db.example.com/schoolos?ssl=require",
    "SCHOOLOS_MIGRATION_DATABASE_URL": "postgresql+asyncpg://o:pw@db.example.com/schoolos?ssl=require",
    "SCHOOLOS_CORS_ORIGINS": "[]",
    "SCHOOLOS_REDIS_URL": "rediss://cache.example.com:6379/0",
    "SCHOOLOS_SECRET_KEY": "k" * 64,
    "SCHOOLOS_WEB_APP_URL": "https://app.example.com",
    "SCHOOLOS_EMAIL_PROVIDER": "disabled",
    "SCHOOLOS_WHATSAPP_PROVIDER": "disabled",
    "SCHOOLOS_PUBLIC_API_URL": "https://api.example.com",
    "SCHOOLOS_SMS_PROVIDER": "msg91",
    "SCHOOLOS_MSG91_AUTH_KEY": "synthetic",
    "SCHOOLOS_MSG91_SENDER_ID": "SCHLOS",
    "SCHOOLOS_MSG91_TEMPLATES": '{"parent_login_otp": "t"}',
}


def run_script(
    name: str, *args: str, password: str | None = None, **env: str | None
) -> subprocess.CompletedProcess[str]:
    merged: dict[str, str | None] = {
        **os.environ,
        "SCHOOLOS_E2E_SEED": "1",
        "SCHOOLOS_E2E_PASSWORD": password,
        **env,
    }
    return subprocess.run(  # noqa: S603 - our own script, fixed arguments
        [sys.executable, str(E2E_DIR / name), *args],
        cwd=API_DIR,
        env={k: v for k, v in merged.items() if v is not None},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


@pytest.fixture
def check_target(monkeypatch: pytest.MonkeyPatch):  # type: ignore[no-untyped-def]
    monkeypatch.syspath_prepend(str(E2E_DIR))
    import seed_guard

    return seed_guard.check_target


def settings(**values: object) -> Settings:
    base: dict[str, object] = {
        "environment": "development",
        "database_url": LOCAL_DB,
        "redis_url": "redis://localhost:6389/0",
    }
    return Settings(_env_file=None, **{**base, **values})  # type: ignore[arg-type]


@pytest.mark.parametrize(
    ("environment", "url"),
    [
        ("development", LOCAL_DB),
        ("development", "postgresql+asyncpg://u:p@127.0.0.1:5432/schoolos_e2e"),
        ("test", "postgresql+asyncpg://u:p@localhost:5432/schoolos"),
        ("test", "postgresql+asyncpg://u:p@[::1]:5432/schoolos_test_2"),
    ],
)
def test_local_targets_are_allowed(check_target, environment, url) -> None:  # type: ignore[no-untyped-def]
    check_target(settings(environment=environment, database_url=url))


@pytest.mark.parametrize(
    "url",
    [
        "postgresql+asyncpg://u:p@db.example.com:5442/schoolos",
        "postgresql+asyncpg://u:p@localhost.example.com:5442/schoolos",
        "postgresql+asyncpg://u:p@localhost:5442/schoolos?host=db.example.com",
        "postgresql+asyncpg://u:p@localhost:5432/schoolos",  # could be a tunnel
        "postgresql+asyncpg://u:p@localhost:5442/schoolos_production",
        "postgresql+asyncpg://u:p@localhost:5442/customer_test",
        "postgresql+asyncpg://u:p@localhost:5442,db.example.com:5432/schoolos",
    ],
)
def test_other_databases_are_refused(check_target, url) -> None:  # type: ignore[no-untyped-def]
    with pytest.raises((SystemExit, ValueError)):
        check_target(settings(database_url=url))


def test_remote_redis_real_sms_and_implicit_environment_are_refused(  # type: ignore[no-untyped-def]
    check_target, monkeypatch: pytest.MonkeyPatch
) -> None:
    with pytest.raises(SystemExit, match="Redis"):
        check_target(settings(redis_url="redis://cache.example.com:6389/0"))
    with pytest.raises(SystemExit, match="SMS"):
        check_target(
            settings(
                sms_provider="msg91",
                msg91_auth_key="synthetic",
                msg91_templates={"parent_login_otp": "t"},
            )
        )
    monkeypatch.delenv("SCHOOLOS_ENVIRONMENT", raising=False)
    with pytest.raises(SystemExit, match="explicitly"):
        check_target(Settings(_env_file=None, database_url=LOCAL_DB))  # type: ignore[arg-type,call-arg]


@pytest.mark.parametrize("script", ["m2_seed.py", "m3_seed.py", "m4_seed.py"])
@pytest.mark.parametrize(
    ("env", "reason"),
    [
        ({"SCHOOLOS_E2E_SEED": None}, "SCHOOLOS_E2E_SEED=1"),
        ({"SCHOOLOS_E2E_SEED": "true"}, "SCHOOLOS_E2E_SEED=1"),
        (PRODUCTION, "must be development or test"),
        ({**PRODUCTION, "SCHOOLOS_ENVIRONMENT": "staging"}, "must be development or test"),
        ({"SCHOOLOS_ENVIRONMENT": "production"}, "not valid"),
        ({"SCHOOLOS_DATABASE_URL": PRODUCTION["SCHOOLOS_DATABASE_URL"]}, "query parameters"),
        ({"SCHOOLOS_E2E_PASSWORD": None}, "SCHOOLOS_E2E_PASSWORD"),
        ({"SCHOOLOS_E2E_PASSWORD": "Short-Pass-1"}, "SCHOOLOS_E2E_PASSWORD"),
    ],
)
def test_seed_scripts_refuse_unsafe_runs(
    script: str, env: dict[str, str | None], reason: str
) -> None:
    password = f"E2e-{secrets.token_urlsafe(24)}"
    result = run_script(script, **{"password": password, **env})  # type: ignore[arg-type]
    assert result.returncode == 1
    assert "E2E seeding refused" in result.stderr and reason in result.stderr
    assert result.stdout == ""
    for secret in (password, "Short-Pass-1", "db.example.com", "k" * 64):
        assert secret not in result.stderr


async def _password_hash(email: str) -> str | None:
    async with scoped_session(scope="platform") as db:
        return (
            await db.execute(
                select(UserCredential.password_hash)
                .join(User, User.id == UserCredential.user_id)
                .where(User.email == email)
            )
        ).scalar_one_or_none()


@pytest.mark.parametrize("script", ["m2_seed.py", "m3_seed.py"])
async def test_seed_uses_the_given_password_and_never_prints_it(script: str) -> None:
    password = f"E2e-{secrets.token_urlsafe(24)}"
    result = run_script(script, password=password)
    assert result.returncode == 0, result.stderr
    assert password not in result.stdout + result.stderr
    assert "password" not in result.stdout.lower()
    out = json.loads(result.stdout.strip().splitlines()[-1])
    admin = (out if script == "m2_seed.py" else out["a"])["admin"]
    assert admin["totp"]  # administrators still sign in with an authenticator code
    assert verify_password(await _password_hash(admin["email"]), password)
    assert run_script("retire_accounts.py", admin["email"]).returncode == 0
    assert await _password_hash(admin["email"]) is None


async def test_retiring_ends_access_for_the_whole_school_only(app) -> None:  # type: ignore[no-untyped-def]
    school, other = await seed_school(), await seed_school()
    admin, teacher = await seed_member(school, "school_admin"), await seed_member(school, "teacher")
    parent, outsider = await seed_member(school, "parent"), await seed_member(other, "teacher")
    client, outside = make_client(app), make_client(app)
    await login(client, teacher)
    await login(outside, outsider)
    assert admin.email
    result = run_script("retire_accounts.py", admin.email)
    assert result.returncode == 0, result.stderr
    assert "accounts retired: 3" in result.stdout
    assert (await client.get("/api/v1/auth/session")).status_code == 401
    assert (await outside.get("/api/v1/auth/session")).status_code == 200
    async with scoped_session(scope="platform") as db:
        users = (
            await db.execute(
                select(User.id, User.status).where(
                    User.id.in_(select(Membership.user_id).where(Membership.school_id == school))
                )
            )
        ).all()
        assert {u.id for u in users} == {admin.user_id, teacher.user_id, parent.user_id}
        assert {u.status for u in users} == {"suspended"}
        open_sessions = await db.execute(
            select(AuthSession.id).where(
                AuthSession.user_id == teacher.user_id, AuthSession.revoked_at.is_(None)
            )
        )
        assert open_sessions.all() == []
    await client.aclose()
    await outside.aclose()


async def test_retiring_refuses_accounts_that_are_not_synthetic() -> None:
    assert run_script("retire_accounts.py", "head@school.test").returncode == 1
    school = await seed_school()
    admin = await seed_member(school, "school_admin")
    real = await seed_user(email=f"head-{uuid.uuid4().hex}@school.test")
    async with scoped_session(scope="platform") as db:
        db.add(Membership(school_id=school, user_id=real.user_id, role="teacher"))
    assert admin.email
    assert run_script("retire_accounts.py", admin.email).returncode == 1
    assert await _password_hash(admin.email)  # nothing was changed


def test_e2e_files_have_no_fixed_password() -> None:
    files = [*E2E_DIR.glob("*.py"), *E2E_DIR.glob("*.mjs")]
    assert len(files) >= 7
    fixed = re.compile(r"""password\w*["']?\s*[:=]\s*["'][^"'$]{6,}["']""", re.IGNORECASE)
    for path in files:
        for line in path.read_text(encoding="utf-8").splitlines():
            assert not fixed.search(line) or line.startswith("PASSWORD_VARIABLE"), path.name


async def test_passwords_never_reach_the_fast_keyed_hash(  # type: ignore[no-untyped-def]
    app, monkeypatch: pytest.MonkeyPatch
) -> None:
    """CodeQL alert 2 (py/weak-sensitive-data-hashing): what keyed_hash receives at sign-in is
    the random MFA token, never the password. Passwords are stored as Argon2id."""
    school = await seed_school()
    admin = await seed_member(school, "school_admin")
    teacher = await seed_member(school, "teacher")
    hashed: list[bytes] = []
    real_new = security.hmac.new

    def spy(key, msg=None, digestmod=""):  # type: ignore[no-untyped-def]
        hashed.append(bytes(msg or b""))
        return real_new(key, msg, digestmod)

    monkeypatch.setattr(security.hmac, "new", spy)
    client = make_client(app)
    await login(client, admin)  # password, then the MFA step the alert points at
    changed = f"Changed-{secrets.token_urlsafe(12)}"
    r = await client.post(
        "/api/v1/auth/password/change",
        json={"current_password": PASSWORD, "new_password": changed},
    )
    assert r.status_code == 200, r.text
    wrong = f"Wrong-{secrets.token_urlsafe(12)}"
    await login(make_client(app), teacher)
    r = await client.post(
        "/api/v1/auth/login",
        json={"identifier": teacher.email, "password": wrong, "client": "web"},
    )
    assert r.status_code in (400, 401)
    await client.aclose()

    assert hashed  # the spy saw the tokens
    for password in (PASSWORD, changed, wrong):
        assert not any(password.encode() in value for value in hashed)
    stored = await _password_hash(str(admin.email))
    assert stored and stored.startswith("$argon2id$")
