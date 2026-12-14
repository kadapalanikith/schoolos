"""SMS spend protection (app/integrations/sms/guard.py): destination allow-list and a
global hourly/daily budget in front of every provider. Uses real Redis."""

import pytest

from app.core import ratelimit
from app.core.config import get_settings
from app.integrations.sms import SmsMessage, SmsSendResult
from app.integrations.sms import guard as sms_guard
from tests.helpers import (
    login,
    login_parent,
    make_client,
    otp_code,
    owner_sql,
    seed_member,
    seed_school,
    use_school,
)


class FakeProvider:
    name = "fake"

    def __init__(self) -> None:
        self.sent: list[SmsMessage] = []

    async def send(self, message: SmsMessage) -> SmsSendResult:
        self.sent.append(message)
        return SmsSendResult(accepted=True, provider=self.name, provider_message_id="m1")


def _msg(to: str) -> SmsMessage:
    return SmsMessage(
        to_e164=to, template_key="parent_login_otp", variables={"otp": "1"}, correlation_id="c"
    )


@pytest.fixture
async def fresh_budget():  # type: ignore[no-untyped-def]
    async def reset() -> None:
        for name in ("sms_budget_hour", "sms_budget_day"):
            await ratelimit.clear(name, sms_guard.BUDGET_IDENTITY)

    await reset()
    yield
    await reset()


async def test_destination_outside_allow_list_is_never_sent(fresh_budget) -> None:
    inner = FakeProvider()
    guarded = sms_guard.GuardedSmsProvider(inner)
    for number in ("+12025550123", "+447700900123", "+8613800138000"):
        result = await guarded.send(_msg(number))
        assert not result.accepted and result.error_code == "destination_not_allowed"
    assert inner.sent == []
    assert (await guarded.send(_msg("+919876543210"))).accepted
    assert len(inner.sent) == 1


async def test_global_budget_is_a_hard_cap(fresh_budget, monkeypatch) -> None:
    settings = get_settings().model_copy(update={"sms_hourly_budget": 3, "sms_daily_budget": 100})
    monkeypatch.setattr(sms_guard, "get_settings", lambda: settings)
    inner = FakeProvider()
    guarded = sms_guard.GuardedSmsProvider(inner)
    results = [await guarded.send(_msg(f"+91987654321{i}")) for i in range(5)]
    assert [r.accepted for r in results] == [True, True, True, False, False]
    assert {r.error_code for r in results[3:]} == {"budget_exhausted"}
    assert len(inner.sent) == 3


async def test_daily_budget_applies_independently(fresh_budget, monkeypatch) -> None:
    settings = get_settings().model_copy(update={"sms_hourly_budget": 100, "sms_daily_budget": 2})
    monkeypatch.setattr(sms_guard, "get_settings", lambda: settings)
    inner = FakeProvider()
    guarded = sms_guard.GuardedSmsProvider(inner)
    accepted = [(await guarded.send(_msg("+919876543210"))).accepted for _ in range(3)]
    assert accepted == [True, True, False] and len(inner.sent) == 2


def test_factory_always_returns_a_guarded_provider() -> None:
    from app.integrations.sms import get_sms_provider

    assert isinstance(get_sms_provider(), sms_guard.GuardedSmsProvider)


@pytest.mark.db
async def test_exhausted_budget_keeps_otp_response_identical_and_is_audited(
    app, fresh_budget, monkeypatch
) -> None:
    school = await seed_school()
    parent = await seed_member(school, "parent")
    assert parent.phone
    settings = get_settings().model_copy(update={"sms_hourly_budget": 1, "sms_daily_budget": 10})
    monkeypatch.setattr(sms_guard, "get_settings", lambda: settings)
    await ratelimit.hit("sms_budget_hour", sms_guard.BUDGET_IDENTITY, 1, 3600)  # use the budget
    async with make_client(app) as c:
        r = await c.post("/api/v1/auth/otp/request", json={"phone": parent.phone})
        assert r.status_code == 202  # same response as a normal request
    assert await otp_code(parent.phone) is None  # nothing was sent
    rows = await owner_sql(
        "SELECT outcome, metadata->>'error_code' FROM platform_audit_events "
        "WHERE action = 'auth.otp.delivery' ORDER BY created_at DESC LIMIT 1",
        scope="platform",
    )
    assert tuple(rows[0]) == ("denied", "budget_exhausted")
    monkeypatch.undo()
    await ratelimit.clear("sms_budget_hour", sms_guard.BUDGET_IDENTITY)
    await ratelimit.clear("otp_cooldown", parent.phone)
    async with make_client(app) as c:  # works again once budget is available
        await login_parent(c, parent.phone)


@pytest.mark.db
async def test_admin_cannot_add_parent_with_unsupported_number(app) -> None:
    school = await seed_school()
    admin = await seed_member(school, "school_admin")
    async with make_client(app) as c:
        await login(c, admin)
        await use_school(c, admin.memberships["school_admin"])
        r = await c.post(
            "/api/v1/school/members",
            json={"role": "parent", "full_name": "Abroad", "phone": "+12025550123"},
        )
        assert r.status_code == 422 and r.json()["error"]["code"] == "phone_not_supported"
