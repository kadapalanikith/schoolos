"""SMS provider abstraction and the MSG91 adapter (HTTP mocked: no real SMS is sent)."""

import json
import logging

import httpx
import pytest
from fastapi import FastAPI
from pydantic import SecretStr, ValidationError

from app.core.config import Settings
from app.integrations.sms.base import SmsMessage
from app.integrations.sms.msg91 import Msg91SmsProvider

AUTH_KEY = "test-auth-key-not-real"


def settings(**kw) -> Settings:  # type: ignore[no-untyped-def]
    base = {
        "_env_file": None,
        "sms_provider": "msg91",
        "msg91_auth_key": SecretStr(AUTH_KEY),
        "msg91_templates": {"parent_login_otp": "tmpl-123"},
    }
    base.update(kw)
    return Settings(**base)  # type: ignore[arg-type]


def message() -> SmsMessage:
    return SmsMessage(
        to_e164="+919812345678",
        template_key="parent_login_otp",
        variables={"otp": "482913"},
        correlation_id="cid-1",
    )


async def test_request_matches_msg91_flow_contract() -> None:
    seen: list[httpx.Request] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        return httpx.Response(200, json={"type": "success", "message": "5e1e93cad6fc054d8e759a5b"})

    result = await Msg91SmsProvider(settings(), transport=httpx.MockTransport(handler)).send(
        message()
    )
    assert result.accepted and result.provider_message_id == "5e1e93cad6fc054d8e759a5b"
    req = seen[0]
    assert req.method == "POST" and str(req.url) == "https://control.msg91.com/api/v5/flow"
    assert req.headers["authkey"] == AUTH_KEY
    assert (
        req.headers["content-type"] == "application/json"
        and req.headers["accept"] == "application/json"
    )
    body = json.loads(req.content)
    assert body == {
        "template_id": "tmpl-123",
        "short_url": "0",
        "CRQID": "cid-1",
        "recipients": [{"mobiles": "919812345678", "otp": "482913"}],
    }


@pytest.mark.parametrize(
    ("status", "payload", "expected"),
    [
        (401, {"type": "error", "message": "Authentication failure"}, "auth_failed"),
        (429, {"type": "error", "message": "Too many requests"}, "rate_limited"),
        (500, {"type": "error", "message": "oops"}, "provider_unavailable"),
        (
            400,
            {"type": "error", "message": "Template ID missing or DLT mismatch"},
            "template_rejected",
        ),
        (400, {"type": "error", "message": "Invalid mobile number"}, "invalid_number"),
        (200, {"type": "error", "message": "something else"}, "unknown"),
    ],
)
async def test_error_classification(status, payload, expected) -> None:  # type: ignore[no-untyped-def]
    transport = httpx.MockTransport(lambda r: httpx.Response(status, json=payload))
    result = await Msg91SmsProvider(settings(), transport=transport).send(message())
    assert not result.accepted and result.error_code == expected and result.safe_to_retry is False


async def test_read_timeout_is_not_retried_to_avoid_duplicate_otp() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ReadTimeout("slow", request=request)

    result = await Msg91SmsProvider(settings(), transport=httpx.MockTransport(handler)).send(
        message()
    )
    assert calls == 1 and not result.accepted and result.safe_to_retry is False


async def test_connect_error_retried_once_then_reported() -> None:
    calls = 0

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal calls
        calls += 1
        raise httpx.ConnectError("refused", request=request)

    result = await Msg91SmsProvider(settings(), transport=httpx.MockTransport(handler)).send(
        message()
    )
    assert calls == 2 and not result.accepted and result.safe_to_retry is True


async def test_unmapped_template_is_never_sent() -> None:
    called = False

    def handler(request: httpx.Request) -> httpx.Response:
        nonlocal called
        called = True
        return httpx.Response(200)

    provider = Msg91SmsProvider(settings(), transport=httpx.MockTransport(handler))
    msg = message().model_copy(update={"template_key": "unknown_template"})
    assert (await provider.send(msg)).error_code == "template_rejected" and not called


async def test_secrets_and_codes_not_logged(caplog) -> None:  # type: ignore[no-untyped-def]
    caplog.set_level(logging.DEBUG)
    transport = httpx.MockTransport(
        lambda r: httpx.Response(
            400, json={"type": "error", "message": "Invalid mobile 919812345678"}
        )
    )
    await Msg91SmsProvider(settings(), transport=transport).send(message())
    text = "\n".join(f"{r.getMessage()} {getattr(r, 'ctx', '')}" for r in caplog.records)
    assert AUTH_KEY not in text and "482913" not in text and "919812345678" not in text
    assert "5678" in text  # masked number


def test_message_repr_hides_variables() -> None:
    assert "482913" not in repr(message())


def test_msg91_requires_credentials_and_template() -> None:
    with pytest.raises(ValidationError, match="AUTH_KEY"):
        Settings(_env_file=None, sms_provider="msg91")  # type: ignore[call-arg]
    with pytest.raises(ValidationError, match="parent_login_otp"):
        Settings(_env_file=None, sms_provider="msg91", msg91_auth_key=SecretStr("k"))  # type: ignore[call-arg]


def test_production_refuses_development_sms_and_weak_secrets() -> None:
    prod = {
        "_env_file": None,
        "environment": "production",
        "database_url": "postgresql+asyncpg://app:strong@db:5432/schoolos?ssl=require",
        "migration_database_url": "postgresql+asyncpg://owner:strong@db:5432/schoolos?ssl=require",
        "secret_key": SecretStr("x" * 48),
        "email_provider": "disabled",
        "whatsapp_provider": "disabled",
        "public_api_url": "https://api.example.org",
        "redis_url": "rediss://:pw@cache:6379/0",
        "web_app_url": "https://app.example.org",
    }
    with pytest.raises(ValidationError, match="development SMS provider"):
        Settings(**prod)  # type: ignore[arg-type]
    with pytest.raises(ValidationError, match="SECRET_KEY"):
        Settings(
            **{
                **prod,
                "secret_key": SecretStr("short"),
                "sms_provider": "msg91",
                "msg91_auth_key": SecretStr("k"),
                "msg91_templates": {"parent_login_otp": "t"},
            }
        )  # type: ignore[arg-type]
    with pytest.raises(ValidationError, match="SENDER_ID"):
        Settings(
            **{
                **prod,
                "sms_provider": "msg91",
                "msg91_auth_key": SecretStr("k"),
                "msg91_templates": {"parent_login_otp": "t"},
            }
        )  # type: ignore[arg-type]
    ok = Settings(
        **{
            **prod,
            "sms_provider": "msg91",
            "msg91_auth_key": SecretStr("k"),
            "msg91_sender_id": "SCHLOS",
            "msg91_templates": {"parent_login_otp": "t"},
        }
    )  # type: ignore[arg-type]
    assert ok.is_production and not ok.dev_tools_enabled


def test_dev_outbox_routes_absent_in_production(monkeypatch) -> None:  # type: ignore[no-untyped-def]
    import importlib

    from app.api.v1 import router as router_module
    from app.core import config

    monkeypatch.setenv("SCHOOLOS_ENVIRONMENT", "production")
    monkeypatch.setenv(
        "SCHOOLOS_DATABASE_URL", "postgresql+asyncpg://app:strong@db:5432/schoolos?ssl=require"
    )
    monkeypatch.setenv(
        "SCHOOLOS_MIGRATION_DATABASE_URL",
        "postgresql+asyncpg://owner:strong@db:5432/schoolos?ssl=require",
    )
    monkeypatch.setenv("SCHOOLOS_SECRET_KEY", "y" * 48)
    monkeypatch.setenv("SCHOOLOS_SMS_PROVIDER", "msg91")
    monkeypatch.setenv("SCHOOLOS_MSG91_AUTH_KEY", "k")
    monkeypatch.setenv("SCHOOLOS_MSG91_SENDER_ID", "SCHLOS")
    monkeypatch.setenv("SCHOOLOS_MSG91_TEMPLATES", '{"parent_login_otp": "t"}')
    monkeypatch.setenv("SCHOOLOS_EMAIL_PROVIDER", "disabled")
    monkeypatch.setenv("SCHOOLOS_WHATSAPP_PROVIDER", "disabled")
    monkeypatch.setenv("SCHOOLOS_PUBLIC_API_URL", "https://api.example.org")
    monkeypatch.setenv("SCHOOLOS_CORS_ORIGINS", "[]")
    monkeypatch.setenv("SCHOOLOS_REDIS_URL", "rediss://:pw@cache:6379/0")
    monkeypatch.setenv("SCHOOLOS_WEB_APP_URL", "https://app.example.org")
    config.get_settings.cache_clear()
    try:
        reloaded = importlib.reload(router_module)
        production = FastAPI()
        production.include_router(reloaded.api_router)
        paths = production.openapi()["paths"]
        assert "/api/v1/auth/login" in paths  # guards against checking an empty table
        assert not any("/dev/" in p for p in paths)
    finally:
        monkeypatch.undo()
        config.get_settings.cache_clear()
        importlib.reload(router_module)
