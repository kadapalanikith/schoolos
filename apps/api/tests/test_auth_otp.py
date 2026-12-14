"""A. Parent phone OTP — against real Redis and PostgreSQL."""

import asyncio
import logging

import pytest

from app.auth import otp
from app.core.redis import get_redis
from tests.helpers import login_parent, make_client, otp_code, rand_phone, seed_member, seed_school

pytestmark = pytest.mark.db


@pytest.fixture
async def parent():  # type: ignore[no-untyped-def]
    school = await seed_school()
    return await seed_member(school, "parent")


async def _request(c, phone):  # type: ignore[no-untyped-def]
    return await c.post("/api/v1/auth/otp/request", json={"phone": phone})


async def _verify(c, phone, code):  # type: ignore[no-untyped-def]
    return await c.post("/api/v1/auth/otp/verify", json={"phone": phone, "code": code})


async def test_valid_code_signs_parent_in(app, parent) -> None:
    async with make_client(app) as c:
        body = await login_parent(c, parent.phone)
        assert body["session"]["auth_method"] == "otp"
        assert body["session"]["context"]["role"] == "parent"
        r = await c.get("/api/v1/auth/session")
        assert r.status_code == 200


async def test_code_is_six_digits_and_stored_only_as_hmac(app, parent) -> None:
    async with make_client(app) as c:
        assert (await _request(c, parent.phone)).status_code == 202
        code = await otp_code(parent.phone)
        assert code is not None and len(code) == 6 and code.isdigit()
        stored = await get_redis().hgetall(otp._challenge_key(parent.phone))
        assert set(stored) == {"cid", "mac", "attempts"}
        assert code not in "".join(stored.values())
        ttl = await get_redis().ttl(otp._challenge_key(parent.phone))
        assert 0 < ttl <= 300


async def test_invalid_code_rejected(app, parent) -> None:
    async with make_client(app) as c:
        await _request(c, parent.phone)
        code = await otp_code(parent.phone)
        wrong = "000000" if code != "000000" else "111111"
        r = await _verify(c, parent.phone, wrong)
        assert r.status_code == 400
        assert r.json()["error"]["code"] == "invalid_or_expired_code"


async def test_expired_code_rejected(app, parent) -> None:
    async with make_client(app) as c:
        await _request(c, parent.phone)
        code = await otp_code(parent.phone)
        await get_redis().pexpire(otp._challenge_key(parent.phone), 1)
        await asyncio.sleep(0.05)
        r = await _verify(c, parent.phone, code)
        assert r.status_code == 400
        assert r.json()["error"]["code"] == "invalid_or_expired_code"


async def test_reused_code_rejected(app, parent) -> None:
    async with make_client(app) as c:
        await _request(c, parent.phone)
        code = await otp_code(parent.phone)
        assert (await _verify(c, parent.phone, code)).status_code == 200
        r = await _verify(c, parent.phone, code)
        assert r.status_code == 400


async def test_new_code_invalidates_previous(app, parent) -> None:
    async with make_client(app) as c:
        await _request(c, parent.phone)
        first = await otp_code(parent.phone)
        await get_redis().delete(
            otp.ratelimit.rl_key("otp_cooldown", parent.phone)
        )  # skip the 60 s wait
        assert (await _request(c, parent.phone)).status_code == 202
        second = await otp_code(parent.phone)
        if first == second:
            pytest.skip("random codes collided (1 in a million)")
        assert (await _verify(c, parent.phone, first)).status_code == 400
        assert (await _verify(c, parent.phone, second)).status_code == 200


async def test_resend_cooldown(app, parent) -> None:
    async with make_client(app) as c:
        r1 = await _request(c, parent.phone)
        assert r1.json() == {"status": "sent_if_eligible", "retry_after": 60}
        r2 = await _request(c, parent.phone)
        assert r2.status_code == 429
        assert r2.json()["error"]["code"] == "otp_cooldown"
        assert 0 < r2.json()["error"]["details"]["retry_after"] <= 60


async def test_five_wrong_attempts_burn_the_code(app, parent) -> None:
    async with make_client(app) as c:
        await _request(c, parent.phone)
        code = await otp_code(parent.phone)
        wrong = "000000" if code != "000000" else "111111"
        for _ in range(otp.MAX_ATTEMPTS_PER_CODE):
            assert (await _verify(c, parent.phone, wrong)).status_code == 400
        # The correct code no longer works: the challenge was destroyed.
        assert (await _verify(c, parent.phone, code)).status_code == 400


async def test_phone_locked_after_repeated_failures(app, parent) -> None:
    async with make_client(app) as c:
        for _ in range(otp.VERIFY_FAILURES_PER_PHONE_HOUR):
            await _verify(c, parent.phone, "123456")
        r = await _verify(c, parent.phone, "123456")
        assert r.status_code == 429
        assert r.json()["error"]["code"] == "too_many_attempts"


async def test_hourly_phone_limit(app, parent) -> None:
    async with make_client(app) as c:
        for i in range(otp.PHONE_HOURLY_LIMIT):
            await get_redis().delete(otp.ratelimit.rl_key("otp_cooldown", parent.phone))
            assert (await _request(c, parent.phone)).status_code == 202, i
        await get_redis().delete(otp.ratelimit.rl_key("otp_cooldown", parent.phone))
        r = await _request(c, parent.phone)
        assert r.status_code == 429
        assert r.json()["error"]["code"] == "too_many_attempts"


async def test_daily_phone_limit(app, parent) -> None:
    # Pre-load the daily counter just below the limit (avoids 10 real hours of requests).
    await get_redis().set(
        otp.ratelimit.rl_key("otp_phone_day", parent.phone), otp.PHONE_DAILY_LIMIT, ex=86400
    )
    async with make_client(app) as c:
        r = await _request(c, parent.phone)
        assert r.status_code == 429


async def test_ip_limit_across_numbers(app) -> None:
    async with make_client(app) as c:
        for _ in range(otp.IP_HOURLY_LIMIT):
            assert (await _request(c, rand_phone())).status_code == 202
        r = await _request(c, rand_phone())
        assert r.status_code == 429


async def test_enumeration_resistance(app, parent) -> None:
    unknown = rand_phone()
    async with make_client(app) as c1, make_client(app) as c2:
        r_known = await _request(c1, parent.phone)
        r_unknown = await _request(c2, unknown)
    assert r_known.status_code == r_unknown.status_code == 202
    assert r_known.json() == r_unknown.json()
    assert set(r_known.headers) - {"x-request-id"} == set(r_unknown.headers) - {"x-request-id"}
    # Only the registered parent receives an SMS.
    assert await otp_code(parent.phone) is not None
    assert await otp_code(unknown) is None
    # Wrong codes fail identically for both.
    async with make_client(app) as c:
        a = await _verify(c, parent.phone, "000001")
        b = await _verify(c, unknown, "000001")
    assert a.status_code == b.status_code == 400
    assert a.json()["error"]["code"] == b.json()["error"]["code"]


async def test_non_parent_phone_gets_no_sms(app) -> None:
    school = await seed_school()
    teacher = await seed_member(school, "teacher")
    from tests.helpers import seed_user

    staff_with_phone = await seed_user(phone=rand_phone())
    from tests.helpers import add_membership

    await add_membership(staff_with_phone, school, "teacher")
    async with make_client(app) as c:
        assert (await _request(c, staff_with_phone.phone)).status_code == 202
    assert await otp_code(staff_with_phone.phone) is None
    assert teacher.email


async def test_parent_of_suspended_school_gets_no_sms(app) -> None:
    school = await seed_school(status="suspended")
    p = await seed_member(school, "parent")
    async with make_client(app) as c:
        assert (await _request(c, p.phone)).status_code == 202
    assert await otp_code(p.phone) is None


async def test_concurrent_verification_consumes_once(app, parent) -> None:
    async with make_client(app) as c:
        await _request(c, parent.phone)
        code = await otp_code(parent.phone)
    clients = [make_client(app) for _ in range(5)]
    try:
        results = await asyncio.gather(*[_verify(c, parent.phone, code) for c in clients])
    finally:
        for c in clients:
            await c.aclose()
    assert sorted(r.status_code for r in results) == [200, 400, 400, 400, 400]


async def test_otp_never_logged(app, parent, caplog) -> None:
    caplog.set_level(logging.DEBUG)
    async with make_client(app) as c:
        await _request(c, parent.phone)
        code = await otp_code(parent.phone)
        await _verify(c, parent.phone, code)
    text = "\n".join(f"{r.getMessage()} {getattr(r, 'ctx', '')}" for r in caplog.records)
    assert code not in text
    assert parent.phone not in text
    assert parent.phone[-4:] in text  # masked form is used


async def test_invalid_phone_format_rejected(app) -> None:
    async with make_client(app) as c:
        r = await _request(c, "12345")
    assert r.status_code == 422
