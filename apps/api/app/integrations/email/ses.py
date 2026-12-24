"""Amazon SES (API v2) without an SDK: one signed HTTPS request.

Contract checked against the AWS documentation on 2026-12-16 (docs/integrations/EMAIL_SES.md):
POST https://email.{region}.amazonaws.com/v2/email/outbound-emails -> {"MessageId": "..."}.
Delivery, bounce and complaint events arrive through Amazon SNS; `verify_sns` checks them.
Not exercised against AWS: no account was available.
"""

import base64
import hashlib
import hmac
import json
import logging
import re
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

import httpx
from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

from app.core.config import Settings
from app.core.security import mask_email
from app.integrations.email import EmailResult

log = logging.getLogger("schoolos.email.ses")
PATH = "/v2/email/outbound-emails"


def _hmac(key: bytes, text: str) -> bytes:
    return hmac.new(key, text.encode(), hashlib.sha256).digest()


def sign_v4(
    *, host: str, path: str, body: bytes, region: str, key_id: str, secret: str, now: datetime
) -> dict[str, str]:
    """AWS Signature Version 4 for a JSON POST to SES."""
    stamp, day = now.strftime("%Y%m%dT%H%M%SZ"), now.strftime("%Y%m%d")
    headers = {"content-type": "application/json", "host": host, "x-amz-date": stamp}
    names = ";".join(sorted(headers))
    canonical = "\n".join(
        [
            "POST",
            path,
            "",
            *(f"{k}:{headers[k]}" for k in sorted(headers)),
            "",
            names,
            hashlib.sha256(body).hexdigest(),
        ]
    )
    scope = f"{day}/{region}/ses/aws4_request"
    to_sign = "\n".join(
        ["AWS4-HMAC-SHA256", stamp, scope, hashlib.sha256(canonical.encode()).hexdigest()]
    )
    k = _hmac(_hmac(_hmac(_hmac(f"AWS4{secret}".encode(), day), region), "ses"), "aws4_request")
    signature = hmac.new(k, to_sign.encode(), hashlib.sha256).hexdigest()
    return {
        "content-type": "application/json",
        "x-amz-date": stamp,
        "authorization": (
            f"AWS4-HMAC-SHA256 Credential={key_id}/{scope}, "
            f"SignedHeaders={names}, Signature={signature}"
        ),
    }


class SesProvider:
    name = "ses"

    def __init__(
        self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        assert settings.ses_access_key_id and settings.ses_secret_access_key
        assert settings.ses_from_address
        self._s = settings
        self._transport = transport

    async def send(self, to: str, subject: str, body: str, tags: dict[str, str]) -> EmailResult:
        s = self._s
        assert s.ses_access_key_id and s.ses_secret_access_key
        payload: dict[str, Any] = {
            "FromEmailAddress": s.ses_from_address,
            "Destination": {"ToAddresses": [to]},
            "Content": {
                "Simple": {
                    "Subject": {"Data": subject, "Charset": "UTF-8"},
                    "Body": {"Text": {"Data": body, "Charset": "UTF-8"}},
                }
            },
            "EmailTags": [{"Name": k, "Value": v} for k, v in tags.items()],
        }
        if s.ses_configuration_set:
            payload["ConfigurationSetName"] = s.ses_configuration_set
        raw = json.dumps(payload).encode()
        host = f"email.{s.ses_region}.amazonaws.com"
        headers = sign_v4(
            host=host,
            path=PATH,
            body=raw,
            region=s.ses_region,
            key_id=s.ses_access_key_id,
            secret=s.ses_secret_access_key.get_secret_value(),
            now=datetime.now(UTC),
        )
        ctx = {"to_masked": mask_email(to)}
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(10.0, connect=3.0), transport=self._transport
            ) as client:
                r = await client.post(f"https://{host}{PATH}", content=raw, headers=headers)
        except (httpx.ConnectError, httpx.ConnectTimeout):
            return EmailResult(False, self.name, error="provider_unavailable", safe_to_retry=True)
        except httpx.HTTPError as exc:
            log.warning("ses_uncertain", extra={"ctx": {**ctx, "error": type(exc).__name__}})
            return EmailResult(False, self.name, error="uncertain")
        if r.status_code == 200:
            return EmailResult(True, self.name, message_id=str(r.json().get("MessageId")))
        log.warning("ses_refused", extra={"ctx": {**ctx, "status": r.status_code}})
        if r.status_code == 429:
            return EmailResult(False, self.name, error="rate_limited", safe_to_retry=True)
        code = "auth_failed" if r.status_code in (401, 403) else "rejected"
        return EmailResult(False, self.name, error="uncertain" if r.status_code >= 500 else code)


# ---- events through SNS --------------------------------------------------------------------------

_TOPIC_ARN = re.compile(
    r"^arn:aws(?:-cn|-us-gov)?:sns:([a-z0-9-]{3,30}):\d{12}:[A-Za-z0-9._-]{1,256}$"
)
_CERT_PATH = re.compile(r"^/([A-Za-z0-9][A-Za-z0-9._-]{0,127}\.pem)$")
_MAX_CERT_BYTES = 32_768
_CERT_CACHE_MAX = 32
_CERT_CACHE_TTL = timedelta(hours=24)
_certificates: dict[str, tuple[rsa.RSAPublicKey, datetime]] = {}


def sns_region(topic_arn: str) -> str | None:
    """Derive the AWS region from the trusted, configured SNS Topic ARN."""
    m = _TOPIC_ARN.match(topic_arn)
    return m.group(1) if m else None


def canonical_sns_cert_url(url: str, topic_arn: str) -> tuple[str, str] | None:
    """Validate SigningCertURL against the canonical AWS SNS certificate URL for the trusted
    Topic ARN's region. Returns `(trusted_host, validated_filename)` or None."""
    region = sns_region(topic_arn)
    if region is None:
        return None
    u = urlsplit(url)
    if (
        u.scheme != "https"
        or u.username is not None
        or u.password is not None
        or u.port is not None
        or u.query != ""
        or u.fragment != ""
    ):
        return None
    host = f"sns.{region}.amazonaws.com"
    if u.hostname != host:
        return None
    m = _CERT_PATH.match(u.path)
    if m is None:
        return None
    filename = m.group(1)
    if ".." in filename:
        return None
    if url != f"https://{host}/{filename}":
        return None
    return host, filename


def signed_text(m: dict[str, Any]) -> bytes:
    names = (
        ("Message", "MessageId", "Subject", "Timestamp", "TopicArn", "Type")
        if m.get("Type") == "Notification"
        else ("Message", "MessageId", "SubscribeURL", "Timestamp", "Token", "TopicArn", "Type")
    )
    return "".join(f"{n}\n{m[n]}\n" for n in names if m.get(n) is not None).encode()


async def _key(
    url: str, topic_arn: str, transport: httpx.AsyncBaseTransport | None
) -> rsa.RSAPublicKey | None:
    parsed = canonical_sns_cert_url(url, topic_arn)
    if parsed is None:
        return None
    host, filename = parsed
    cache_key = f"https://{host}/{filename}"
    now = datetime.now(UTC)
    cached = _certificates.get(cache_key)
    if cached is not None:
        if cached[1] > now:
            return cached[0]
        _certificates.pop(cache_key, None)
    # Build the request exclusively from the trusted Topic ARN region and validated filename.
    # Redirects are disabled and response size is bounded to prevent abuse.
    data = bytearray()
    async with (
        httpx.AsyncClient(
            base_url=f"https://{host}",
            timeout=httpx.Timeout(5.0, connect=3.0),
            follow_redirects=False,
            transport=transport,
        ) as client,
        client.stream("GET", f"/{filename}") as r,
    ):
        if r.status_code != 200:
            return None
        async for chunk in r.aiter_bytes():
            data.extend(chunk)
            if len(data) > _MAX_CERT_BYTES:
                return None
    cert = x509.load_pem_x509_certificate(bytes(data))
    if cert.not_valid_before_utc > now or cert.not_valid_after_utc <= now:
        return None
    key = cert.public_key()
    if not isinstance(key, rsa.RSAPublicKey):
        return None
    # Evict expired entries first, then oldest entry if bounded capacity is reached.
    for old_url, (_, exp) in list(_certificates.items()):
        if exp <= now:
            _certificates.pop(old_url, None)
    while len(_certificates) >= _CERT_CACHE_MAX:
        _certificates.pop(next(iter(_certificates)))
    _certificates[cache_key] = (key, min(cert.not_valid_after_utc, now + _CERT_CACHE_TTL))
    return key


async def verify_sns(
    m: dict[str, Any], topic_arn: str | None, transport: httpx.AsyncBaseTransport | None = None
) -> bool:
    """Our topic, a fresh message, and a valid signature with Amazon's certificate."""
    if not topic_arn or m.get("TopicArn") != topic_arn:
        return False
    try:
        sent = datetime.fromisoformat(str(m["Timestamp"]).replace("Z", "+00:00"))
        if abs(datetime.now(UTC) - sent) > timedelta(hours=2):
            return False
        key = await _key(str(m["SigningCertURL"]), topic_arn, transport)
        if key is None:
            return False
        algorithm = {"1": hashes.SHA1, "2": hashes.SHA256}[str(m["SignatureVersion"])]()
        key.verify(base64.b64decode(m["Signature"]), signed_text(m), padding.PKCS1v15(), algorithm)
    except (InvalidSignature, KeyError, ValueError, TypeError, httpx.HTTPError):
        return False
    return True
