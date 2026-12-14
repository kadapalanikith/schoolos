"""A. Password/MFA login, web cookie sessions + CSRF, mobile token rotation, expiry,
logout and revocation."""

from datetime import UTC, datetime, timedelta

import pytest

from app.core.security import token_hash
from tests.helpers import (
    PASSWORD,
    add_membership,
    login,
    make_client,
    owner_sql,
    rand_email,
    seed_member,
    seed_platform_admin,
    seed_school,
    seed_user,
    totp_codes,
)

pytestmark = pytest.mark.db


async def test_web_login_sets_httponly_cookie_and_csrf(app) -> None:
    school = await seed_school()
    teacher = await seed_member(school, "teacher")
    async with make_client(app) as c:
        r = await c.post(
            "/api/v1/auth/login", json={"identifier": teacher.email, "password": PASSWORD}
        )
        assert r.status_code == 200
        body = r.json()
        assert body["tokens"] is None  # web never receives bearer tokens
        set_cookie = r.headers.get_list("set-cookie")
        session_cookie = next(h for h in set_cookie if h.startswith("__Host-schoolos_session="))
        assert (
            "HttpOnly" in session_cookie
            and "Secure" in session_cookie
            and "SameSite=lax" in session_cookie
        )
        assert "Path=/" in session_cookie and "Domain" not in session_cookie
        assert any(h.startswith("schoolos_csrf=") for h in set_cookie)
        assert body["session"]["context"]["role"] == "teacher"


async def test_csrf_required_for_cookie_authenticated_writes(app) -> None:
    school = await seed_school()
    teacher = await seed_member(school, "teacher")
    async with make_client(app) as c:
        await login(c, teacher)
        r = await c.post("/api/v1/auth/logout-all", headers={"x-csrf-token": "forged"})
        assert r.status_code == 403
        assert r.json()["error"]["code"] == "csrf_failed"
        r = await c.post(
            "/api/v1/auth/logout-all",
            headers={"x-csrf-token": c.cookies["schoolos_csrf"], "origin": "https://evil.example"},
        )
        assert r.status_code == 403
        assert (await c.get("/api/v1/auth/session")).status_code == 200  # still signed in
        assert (
            await c.post("/api/v1/auth/logout-all")
        ).status_code == 200  # hook adds the real token


async def test_wrong_password_and_unknown_user_look_identical(app) -> None:
    school = await seed_school()
    teacher = await seed_member(school, "teacher")
    async with make_client(app) as c:
        a = await c.post(
            "/api/v1/auth/login", json={"identifier": teacher.email, "password": "wrong password!"}
        )
        b = await c.post(
            "/api/v1/auth/login", json={"identifier": rand_email(), "password": "wrong password!"}
        )
    assert a.status_code == b.status_code == 401
    assert a.json()["error"]["code"] == b.json()["error"]["code"] == "invalid_credentials"
    assert a.json()["error"]["message"] == b.json()["error"]["message"]


async def test_login_rate_limited_per_identifier(app) -> None:
    school = await seed_school()
    teacher = await seed_member(school, "teacher")
    codes = []
    for _ in range(11):
        async with make_client(app) as c:  # new IP each time: the identifier limit still applies
            r = await c.post(
                "/api/v1/auth/login",
                json={"identifier": teacher.email, "password": "nope nope nope"},
            )
            codes.append(r.status_code)
    assert codes[:10] == [401] * 10
    assert codes[10] == 429


async def test_login_rate_limited_per_ip(app) -> None:
    async with make_client(app) as c:
        codes = [
            (
                await c.post(
                    "/api/v1/auth/login", json={"identifier": rand_email(), "password": "x"}
                )
            ).status_code
            for _ in range(31)
        ]
    assert codes[-1] == 429 and set(codes[:30]) == {401}


async def test_parent_only_account_cannot_use_password_login(app) -> None:
    school = await seed_school()
    p = await seed_user(email=rand_email("parent"))
    await add_membership(p, school, "parent")
    async with make_client(app) as c:
        r = await c.post("/api/v1/auth/login", json={"identifier": p.email, "password": PASSWORD})
    assert r.status_code == 401


async def test_school_admin_requires_mfa(app) -> None:
    school = await seed_school()
    admin = await seed_member(school, "school_admin")
    async with make_client(app) as c:
        r = await c.post(
            "/api/v1/auth/login", json={"identifier": admin.email, "password": PASSWORD}
        )
        body = r.json()
        assert (
            body["status"] == "mfa_required" and body["session"] is None and body["tokens"] is None
        )
        assert not c.cookies.get("__Host-schoolos_session")
        r = await c.post(
            "/api/v1/auth/mfa/verify", json={"mfa_token": body["mfa_token"], "code": "000000"}
        )
        assert r.status_code == 400
        assert (await c.get("/api/v1/auth/session")).status_code == 401
        code = totp_codes(admin.totp_secret)[0]
        r = await c.post(
            "/api/v1/auth/mfa/verify", json={"mfa_token": body["mfa_token"], "code": code}
        )
        assert r.status_code == 200
        assert r.json()["session"]["context"]["role"] == "school_admin"
        # The same TOTP code cannot be replayed for a second login.
        r = await c.post(
            "/api/v1/auth/login", json={"identifier": admin.email, "password": PASSWORD}
        )
        r = await c.post(
            "/api/v1/auth/mfa/verify", json={"mfa_token": r.json()["mfa_token"], "code": code}
        )
        assert r.status_code == 400


async def test_mfa_token_dies_after_five_wrong_codes(app) -> None:
    school = await seed_school()
    admin = await seed_member(school, "school_admin")
    async with make_client(app) as c:
        token = (
            await c.post(
                "/api/v1/auth/login", json={"identifier": admin.email, "password": PASSWORD}
            )
        ).json()["mfa_token"]
        for _ in range(5):
            await c.post("/api/v1/auth/mfa/verify", json={"mfa_token": token, "code": "000000"})
        r = await c.post(
            "/api/v1/auth/mfa/verify",
            json={"mfa_token": token, "code": totp_codes(admin.totp_secret)[0]},
        )
        assert r.status_code == 401
        assert r.json()["error"]["code"] == "mfa_expired"


async def test_mfa_enrollment_flow(app) -> None:
    import pyotp

    school = await seed_school()
    admin = await seed_user(email=rand_email("admin"))  # no TOTP yet
    await add_membership(admin, school, "school_admin")
    async with make_client(app) as c:
        body = (
            await c.post(
                "/api/v1/auth/login", json={"identifier": admin.email, "password": PASSWORD}
            )
        ).json()
        assert body["status"] == "mfa_enrollment_required"
        enrol = (
            await c.post("/api/v1/auth/mfa/enroll/start", json={"mfa_token": body["mfa_token"]})
        ).json()
        assert enrol["otpauth_uri"].startswith("otpauth://totp/SchoolOS")
        r = await c.post(
            "/api/v1/auth/mfa/enroll/confirm",
            json={"mfa_token": body["mfa_token"], "code": pyotp.TOTP(enrol["secret"]).now()},
        )
        assert r.status_code == 200, r.text
        assert r.json()["session"]["user"]["mfa_enabled"] is True
    rows = await owner_sql(
        "SELECT totp_secret_enc FROM user_credentials WHERE user_id = :u",
        {"u": admin.user_id},
        scope="platform",
    )
    assert rows[0][0] and enrol["secret"] not in rows[0][0]  # stored encrypted


async def test_session_idle_expiry(app) -> None:
    school = await seed_school()
    teacher = await seed_member(school, "teacher")
    async with make_client(app) as c:
        await login(c, teacher)
        token = c.cookies["__Host-schoolos_session"]
        await owner_sql(
            "UPDATE sessions SET idle_expires_at = :t WHERE token_hash = :h",
            {"t": datetime.now(UTC) - timedelta(seconds=1), "h": token_hash(token)},
            scope="identity",
        )
        r = await c.get("/api/v1/auth/session")
        assert r.status_code == 401
        assert r.json()["error"]["code"] == "unauthenticated"


async def test_session_absolute_expiry(app) -> None:
    school = await seed_school()
    teacher = await seed_member(school, "teacher")
    async with make_client(app) as c:
        await login(c, teacher)
        token = c.cookies["__Host-schoolos_session"]
        await owner_sql(
            "UPDATE sessions SET absolute_expires_at = :t WHERE token_hash = :h",
            {"t": datetime.now(UTC) - timedelta(seconds=1), "h": token_hash(token)},
            scope="identity",
        )
        assert (await c.get("/api/v1/auth/session")).status_code == 401


async def test_logout_revokes_server_side(app) -> None:
    school = await seed_school()
    teacher = await seed_member(school, "teacher")
    async with make_client(app) as c:
        await login(c, teacher)
        stolen = c.cookies["__Host-schoolos_session"]
        assert (await c.post("/api/v1/auth/logout")).status_code == 200
    async with make_client(app) as attacker:
        attacker.cookies.set("__Host-schoolos_session", stolen)
        assert (await attacker.get("/api/v1/auth/session")).status_code == 401


async def test_logout_all_and_single_session_revocation(app) -> None:
    school = await seed_school()
    teacher = await seed_member(school, "teacher")
    async with make_client(app) as a, make_client(app) as b, make_client(app) as m:
        await login(a, teacher)
        await login(b, teacher)
        await login(m, teacher, kind="mobile")
        sessions = (await a.get("/api/v1/auth/sessions")).json()
        assert len(sessions) == 3
        other = next(s for s in sessions if not s["current"] and s["client"] == "web")
        assert (await a.delete(f"/api/v1/auth/sessions/{other['id']}")).status_code == 200
        assert (await b.get("/api/v1/auth/session")).status_code == 401
        assert (await m.get("/api/v1/auth/session")).status_code == 200
        assert (await a.post("/api/v1/auth/logout-all")).status_code == 200
        assert (await m.get("/api/v1/auth/session")).status_code == 401
        assert (await a.get("/api/v1/auth/session")).status_code == 401


async def test_user_cannot_revoke_someone_elses_session(app) -> None:
    school = await seed_school()
    t1, t2 = await seed_member(school, "teacher"), await seed_member(school, "teacher")
    async with make_client(app) as a, make_client(app) as b:
        await login(a, t1)
        await login(b, t2)
        victim = (await b.get("/api/v1/auth/sessions")).json()[0]["id"]
        assert (await a.delete(f"/api/v1/auth/sessions/{victim}")).status_code == 404
        assert (await b.get("/api/v1/auth/session")).status_code == 200


async def test_mobile_refresh_rotation_and_reuse_detection(app) -> None:
    school = await seed_school()
    teacher = await seed_member(school, "teacher")
    async with make_client(app) as m:
        body = await login(m, teacher, kind="mobile")
        first_refresh = body["tokens"]["refresh_token"]
        r = await m.post("/api/v1/auth/refresh", json={"refresh_token": first_refresh})
        assert r.status_code == 200
        new = r.json()["tokens"]
        assert (
            new["refresh_token"] != first_refresh
            and new["access_token"] != body["tokens"]["access_token"]
        )
        # The old access token no longer works.
        assert (await m.get("/api/v1/auth/session")).status_code == 401
        m.headers["authorization"] = f"Bearer {new['access_token']}"
        assert (await m.get("/api/v1/auth/session")).status_code == 200
        # Replaying the rotated refresh token revokes the whole session.
        r = await m.post("/api/v1/auth/refresh", json={"refresh_token": first_refresh})
        assert r.status_code == 401
        assert (await m.get("/api/v1/auth/session")).status_code == 401
        assert (
            await m.post("/api/v1/auth/refresh", json={"refresh_token": new["refresh_token"]})
        ).status_code == 401


async def test_mobile_access_token_expires(app) -> None:
    school = await seed_school()
    teacher = await seed_member(school, "teacher")
    async with make_client(app) as m:
        body = await login(m, teacher, kind="mobile")
        await owner_sql(
            "UPDATE sessions SET access_expires_at = now() - interval '1 second' WHERE access_token_hash = :h",
            {"h": token_hash(body["tokens"]["access_token"])},
            scope="identity",
        )
        assert (await m.get("/api/v1/auth/session")).status_code == 401
        r = await m.post(
            "/api/v1/auth/refresh", json={"refresh_token": body["tokens"]["refresh_token"]}
        )
        assert r.status_code == 200


async def test_tokens_stored_only_as_hashes(app) -> None:
    school = await seed_school()
    teacher = await seed_member(school, "teacher")
    async with make_client(app) as m:
        body = await login(m, teacher, kind="mobile")
    rows = await owner_sql(
        "SELECT token_hash, access_token_hash FROM sessions WHERE user_id = :u",
        {"u": teacher.user_id},
        scope="identity",
    )
    flat = " ".join(str(v) for row in rows for v in row)
    assert (
        body["tokens"]["refresh_token"] not in flat and body["tokens"]["access_token"] not in flat
    )
    assert token_hash(body["tokens"]["refresh_token"]) in flat


async def test_suspended_membership_loses_access_immediately(app) -> None:
    school = await seed_school()
    teacher = await seed_member(school, "teacher")
    async with make_client(app) as c:
        await login(c, teacher)
        assert "notices.read" in (await c.get("/api/v1/auth/session")).json()["permissions"]
        await owner_sql(
            "UPDATE memberships SET status = 'suspended' WHERE id = :m",
            {"m": teacher.memberships["teacher"]},
            scope="platform",
        )
        info = (await c.get("/api/v1/auth/session")).json()
        assert info["permissions"] == [] and info["context"] is None


async def test_password_change_revokes_other_sessions(app) -> None:
    school = await seed_school()
    teacher = await seed_member(school, "teacher")
    async with make_client(app) as a, make_client(app) as b:
        await login(a, teacher)
        await login(b, teacher)
        r = await a.post(
            "/api/v1/auth/password/change",
            json={"current_password": PASSWORD, "new_password": "a brand new passphrase"},
        )
        assert r.status_code == 200
        assert (await a.get("/api/v1/auth/session")).status_code == 200
        assert (await b.get("/api/v1/auth/session")).status_code == 401
        r = await a.post(
            "/api/v1/auth/password/change",
            json={"current_password": "a brand new passphrase", "new_password": "password"},
        )
        assert r.status_code == 422  # weak password rejected


async def test_forgot_password_is_uniform_and_reset_is_single_use(app) -> None:
    from app.integrations.email import read_outbox

    school = await seed_school()
    teacher = await seed_member(school, "teacher")
    async with make_client(app) as c:
        a = await c.post("/api/v1/auth/password/forgot", json={"email": teacher.email})
        b = await c.post("/api/v1/auth/password/forgot", json={"email": rand_email()})
        assert a.status_code == b.status_code == 202 and a.json() == b.json()
        mail = await read_outbox(teacher.email)
        token = str(mail[0]["body"]).split("#token=")[1].split()[0]
        r = await c.post(
            "/api/v1/auth/password/reset",
            json={"token": token, "password": "another fine passphrase"},
        )
        assert r.status_code == 200
        r = await c.post(
            "/api/v1/auth/password/reset",
            json={"token": token, "password": "yet another passphrase"},
        )
        assert r.status_code == 404
        r = await c.post(
            "/api/v1/auth/login",
            json={"identifier": teacher.email, "password": "another fine passphrase"},
        )
        assert r.status_code == 200


async def test_platform_context_requires_mfa_verified_session(app) -> None:
    admin = await seed_platform_admin()
    async with make_client(app) as c:
        body = await login(c, admin)
        assert body["session"]["context"]["kind"] == "platform"
        assert "platform.schools.review" in body["session"]["permissions"]
