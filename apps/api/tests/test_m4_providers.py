"""The email and WhatsApp adapters against stand-ins that follow the providers' documentation.
Nothing is sent: no provider account was available."""

import base64
import json
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.x509.oid import NameOID
from pydantic import SecretStr, ValidationError

from app.core.config import Settings
from app.integrations import whatsapp
from app.integrations.email import ses

TOPIC = "arn:aws:sns:ap-south-1:123456789012:schoolos"


def settings(**kw: Any) -> Settings:
    return Settings(_env_file=None, **kw)  # type: ignore[call-arg]


SES = {
    "email_provider": "ses",
    "ses_region": "ap-south-1",
    "ses_access_key_id": "AKIDEXAMPLE",
    "ses_secret_access_key": SecretStr("ses-secret"),
    "ses_from_address": "school@example.org",
}
CLOUD = {
    "whatsapp_provider": "cloud",
    "whatsapp_phone_number_id": "105512345",
    "whatsapp_access_token": SecretStr("wa-token"),
    "whatsapp_app_secret": SecretStr("wa-secret"),
    "whatsapp_verify_token": SecretStr("wa-verify"),
    "whatsapp_templates": {"fee_reminder": {"name": "school_fee_reminder", "language": "en"}},
}


# ---- SES ---------------------------------------------------------------------------------------


async def test_ses_request() -> None:
    seen: list[httpx.Request] = []

    def answer(r: httpx.Request) -> httpx.Response:
        seen.append(r)
        return httpx.Response(200, json={"MessageId": "m-1"})

    p = ses.SesProvider(settings(**SES), httpx.MockTransport(answer))
    result = await p.send("a@example.com", "Hello", "Text", {"delivery": "d1"})
    assert result.accepted and result.message_id == "m-1"
    r = seen[0]
    assert str(r.url) == "https://email.ap-south-1.amazonaws.com/v2/email/outbound-emails"
    auth = r.headers["authorization"]
    assert auth.startswith("AWS4-HMAC-SHA256 Credential=AKIDEXAMPLE/")
    assert "/ap-south-1/ses/aws4_request" in auth and "ses-secret" not in str(r.headers)
    body = json.loads(r.content)
    assert body["EmailTags"] == [{"Name": "delivery", "Value": "d1"}]


def test_signature_v4_is_deterministic_and_covers_the_body() -> None:
    args = {
        "host": "email.us-east-1.amazonaws.com",
        "path": ses.PATH,
        "region": "us-east-1",
        "key_id": "AK",
        "secret": "s",
        "now": datetime(2026, 1, 2, 3, 4, 5, tzinfo=UTC),
    }
    one = ses.sign_v4(body=b"{}", **args)  # type: ignore[arg-type]
    assert one == ses.sign_v4(body=b"{}", **args)  # type: ignore[arg-type]
    assert one != ses.sign_v4(body=b"{ }", **args)  # type: ignore[arg-type]
    assert one["x-amz-date"] == "20260102T030405Z"


@pytest.mark.parametrize(
    ("answer", "error", "retry"),
    [
        (httpx.Response(429), "rate_limited", True),
        (httpx.Response(400), "rejected", False),
        (httpx.Response(403), "auth_failed", False),
        (httpx.Response(500), "uncertain", False),
        (httpx.ConnectError("x"), "provider_unavailable", True),
        (httpx.ReadTimeout("x"), "uncertain", False),
    ],
)
async def test_failures(answer: Any, error: str, retry: bool) -> None:
    """Retried only when the message certainly wasn't taken."""

    def handle(r: httpx.Request) -> httpx.Response:
        if isinstance(answer, Exception):
            raise answer
        return answer

    t = httpx.MockTransport(handle)
    a = await ses.SesProvider(settings(**SES), t).send("a@example.com", "x", "y", {})
    message = whatsapp.WhatsAppMessage("+919812345678", "fee_reminder", {"school": "S"}, "c")
    b = await whatsapp.CloudApi(settings(**CLOUD), t).send(message)
    for r in (a, b):
        assert (r.accepted, r.error, r.safe_to_retry) == (False, error, retry)


# ---- SNS ---------------------------------------------------------------------------------------


@pytest.fixture(scope="module")
def signer() -> tuple[rsa.RSAPrivateKey, bytes]:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "sns.amazonaws.com")])
    now = datetime.now(UTC)
    cert = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(1)
        .not_valid_before(now - timedelta(days=1))
        .not_valid_after(now + timedelta(days=1))
        .sign(key, hashes.SHA256())
    )
    return key, cert.public_bytes(serialization.Encoding.PEM)


async def test_sns_signature(signer: tuple[rsa.RSAPrivateKey, bytes]) -> None:
    key, pem = signer
    asked: list[str] = []

    def certificate(r: httpx.Request) -> httpx.Response:
        asked.append(r.url.host)
        return httpx.Response(200, content=pem)

    def message(**changes: Any) -> dict[str, Any]:
        m = {
            "Type": "Notification",
            "MessageId": "1",
            "TopicArn": TOPIC,
            "Message": '{"eventType":"Bounce"}',
            "Timestamp": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "SignatureVersion": "2",
            "SigningCertURL": "https://sns.ap-south-1.amazonaws.com/cert.pem",
            **changes,
        }
        sig = key.sign(ses.signed_text(m), padding.PKCS1v15(), hashes.SHA256())
        return {**m, "Signature": base64.b64encode(sig).decode()}

    async def check(m: dict[str, Any], topic: str | None = TOPIC) -> bool:
        return await ses.verify_sns(m, topic, httpx.MockTransport(certificate))

    assert await check(message())
    assert not await check({**message(), "Message": "{}"})  # altered
    assert not await check(message(), None)  # not configured
    assert not await check(message(TopicArn=TOPIC + "x"))
    assert not await check(message(Timestamp="2020-01-01T00:00:00.000Z"))  # replayed
    asked.clear()
    # An attacker's own certificate, however the address is dressed up.
    for url in (
        "https://evil.example/cert.pem",
        "https://sns.ap-south-1.amazonaws.com.evil.example/cert.pem",
        "http://sns.ap-south-1.amazonaws.com/cert.pem",
        "https://user@evil.example/sns.ap-south-1.amazonaws.com/cert.pem",
        "https://sns.ap-south-1.amazonaws.com:8443/cert.pem",
    ):
        assert not await check(message(SigningCertURL=url)), url
    assert asked == []


# ---- WhatsApp ----------------------------------------------------------------------------------


async def test_whatsapp_request() -> None:
    seen: list[httpx.Request] = []

    def answer(r: httpx.Request) -> httpx.Response:
        seen.append(r)
        return httpx.Response(200, json={"messages": [{"id": "wamid.X"}]})

    api = whatsapp.CloudApi(settings(**CLOUD), httpx.MockTransport(answer))
    m = whatsapp.WhatsAppMessage("+919812345678", "fee_reminder", {"school": "Any School"}, "s.d")
    r = await api.send(m)
    assert r.accepted and r.message_id == "wamid.X"
    assert "9812345678" not in repr(m)
    body = json.loads(seen[0].content)
    assert body["type"] == "template" and body["template"]["name"] == "school_fee_reminder"
    assert body["biz_opaque_callback_data"] == "s.d" and "text" not in body
    # A text without an approved template is never sent.
    unknown = whatsapp.WhatsAppMessage("+919812345678", "announcement", {}, "s.d")
    assert (await api.send(unknown)).error == "template_missing" and len(seen) == 1


async def test_whatsapp_country_and_budget_limits() -> None:
    s = settings(whatsapp_provider="development")
    abroad = whatsapp.WhatsAppMessage("+14155550100", "fee_reminder", {}, "s.d")
    assert (await whatsapp.send(abroad, s)).error == "destination_not_allowed"
    off = settings(whatsapp_provider="disabled")
    home = whatsapp.WhatsAppMessage("+919812345678", "fee_reminder", {}, "s.d")
    assert (await whatsapp.send(home, off)).error == "disabled"


# ---- configuration -----------------------------------------------------------------------------


@pytest.mark.parametrize(
    "missing",
    [
        {**SES, "ses_secret_access_key": None},
        {**SES, "ses_from_address": None},
        {**CLOUD, "whatsapp_access_token": None},
        {**CLOUD, "whatsapp_app_secret": None},
        {"payments_live_enabled": True},  # only in production
    ],
)
def test_half_configured_providers_stop_the_start(missing: dict[str, Any]) -> None:
    with pytest.raises(ValidationError):
        settings(**missing)


async def test_sns_rejects_expired_certificate() -> None:
    ses._certificates.clear()
    key = rsa.generate_private_key(65537, 2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "sns.amazonaws.com")])
    expired_pem = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(datetime.now(UTC) - timedelta(days=10))
        .not_valid_after(datetime.now(UTC) - timedelta(days=1))
        .sign(key, hashes.SHA256())
        .public_bytes(serialization.Encoding.PEM)
    )
    m = {
        "Type": "Notification",
        "MessageId": "expired-1",
        "TopicArn": TOPIC,
        "Message": '{"eventType":"Bounce"}',
        "Timestamp": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
        "SignatureVersion": "2",
        "SigningCertURL": "https://sns.ap-south-1.amazonaws.com/expired-cert.pem",
    }
    sig = key.sign(ses.signed_text(m), padding.PKCS1v15(), hashes.SHA256())
    signed = {**m, "Signature": base64.b64encode(sig).decode()}
    transport = httpx.MockTransport(lambda _: httpx.Response(200, content=expired_pem))
    assert not await ses.verify_sns(signed, TOPIC, transport)
    assert "https://sns.ap-south-1.amazonaws.com/expired-cert.pem" not in ses._certificates


async def test_sns_blocks_ssrf_mismatched_region_redirects_and_oversized_body() -> None:
    ses._certificates.clear()
    key = rsa.generate_private_key(65537, 2048)
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, "sns.amazonaws.com")])
    valid_pem = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(datetime.now(UTC) - timedelta(days=1))
        .not_valid_after(datetime.now(UTC) + timedelta(days=10))
        .sign(key, hashes.SHA256())
        .public_bytes(serialization.Encoding.PEM)
    )

    def sign_msg(cert_url: str) -> dict[str, Any]:
        m = {
            "Type": "Notification",
            "MessageId": "ssrf-1",
            "TopicArn": TOPIC,
            "Message": '{"eventType":"Delivery"}',
            "Timestamp": datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.000Z"),
            "SignatureVersion": "2",
            "SigningCertURL": cert_url,
        }
        sig = key.sign(ses.signed_text(m), padding.PKCS1v15(), hashes.SHA256())
        return {**m, "Signature": base64.b64encode(sig).decode()}

    asked: list[str] = []

    def handler(r: httpx.Request) -> httpx.Response:
        asked.append(str(r.url))
        if r.url.path == "/redirect.pem":
            return httpx.Response(
                302, headers={"location": "https://evil.example/cert.pem"}, content=b""
            )
        if r.url.path == "/huge.pem":
            return httpx.Response(200, content=b"A" * (ses._MAX_CERT_BYTES + 1024))
        return httpx.Response(200, content=valid_pem)

    transport = httpx.MockTransport(handler)

    # Every malicious or non-canonical URL is rejected BEFORE any HTTP request is made.
    for bad_url in (
        "https://sns.us-east-1.amazonaws.com/cert.pem",  # mismatched region vs ap-south-1 TOPIC
        "https://sns.ap-south-1.amazonaws.com:443/cert.pem",  # explicit port (non-canonical)
        "https://sns.ap-south-1.amazonaws.com:8443/cert.pem",
        "https://user:pass@sns.ap-south-1.amazonaws.com/cert.pem",  # credentials
        "https://sns.ap-south-1.amazonaws.com/cert.pem?x=1",  # query string
        "https://sns.ap-south-1.amazonaws.com/cert.pem#frag",  # fragment
        "https://sns.ap-south-1.amazonaws.com/sub/cert.pem",  # subdirectory
        "https://sns.ap-south-1.amazonaws.com/..cert.pem",  # traversal dots
        "https://sns.ap-south-1.amazonaws.com/cert.txt",  # non-pem
        "http://sns.ap-south-1.amazonaws.com/cert.pem",  # plain HTTP
        "https://sns.ap-south-1.amazonaws.com.evil.example/cert.pem",  # alternate host
    ):
        assert not await ses.verify_sns(sign_msg(bad_url), TOPIC, transport), bad_url
    assert asked == []

    # Redirects are never followed and oversized responses are rejected.
    assert not await ses.verify_sns(
        sign_msg("https://sns.ap-south-1.amazonaws.com/redirect.pem"), TOPIC, transport
    )
    assert not await ses.verify_sns(
        sign_msg("https://sns.ap-south-1.amazonaws.com/huge.pem"), TOPIC, transport
    )
    assert asked == [
        "https://sns.ap-south-1.amazonaws.com/redirect.pem",
        "https://sns.ap-south-1.amazonaws.com/huge.pem",
    ]

    # Canonical URL matching the trusted Topic ARN region succeeds.
    assert await ses.verify_sns(
        sign_msg(
            "https://sns.ap-south-1.amazonaws.com/SimpleNotificationService-0123456789abcdef.pem"
        ),
        TOPIC,
        transport,
    )
