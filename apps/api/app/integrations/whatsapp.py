"""WhatsApp through Meta's official Cloud API: approved templates only, never free text, and
never an unofficial client.

Contract checked against Meta's documentation on 2026-12-16 (docs/integrations/WHATSAPP_CLOUD.md):
POST https://graph.facebook.com/{version}/{phone number id}/messages -> {"messages": [{"id"}]}.
Reports arrive signed with the app secret (X-Hub-Signature-256).
Not exercised against Meta: no business account was available.
"""

import hashlib
import hmac
import json
import logging
import time
import uuid
from dataclasses import dataclass, field

import httpx

from app.core import ratelimit
from app.core.config import Settings, get_settings
from app.core.redis import get_redis
from app.core.security import keyed_hash, mask_phone
from app.integrations.sms.guard import destination_allowed

log = logging.getLogger("schoolos.whatsapp")


@dataclass(frozen=True)
class WhatsAppMessage:
    to_e164: str = field(repr=False)
    template_key: str
    variables: dict[str, str]
    correlation_id: str


@dataclass(frozen=True)
class WhatsAppResult:
    accepted: bool
    provider: str
    message_id: str | None = None
    error: str | None = None
    safe_to_retry: bool = False


def outbox_key(e164: str) -> str:
    return f"dev:whatsapp:outbox:{keyed_hash('dev-outbox', e164)[:40]}"


async def read_outbox(e164: str) -> list[dict[str, object]]:
    return [json.loads(r) for r in await get_redis().lrange(outbox_key(e164), 0, 9)]


async def send(message: WhatsAppMessage, settings: Settings | None = None) -> WhatsAppResult:
    """The same limits as SMS: allowed countries, and an hourly and daily budget for everyone."""
    s = settings or get_settings()
    if s.whatsapp_provider == "disabled":
        return WhatsAppResult(False, "disabled", error="disabled")
    if not destination_allowed(message.to_e164):
        return WhatsAppResult(False, s.whatsapp_provider, error="destination_not_allowed")
    for name, limit, window in (
        ("whatsapp_budget_hour", s.whatsapp_hourly_budget, 3600),
        ("whatsapp_budget_day", s.whatsapp_daily_budget, 86400),
    ):
        if not (await ratelimit.hit(name, "global", limit, window)).allowed:
            return WhatsAppResult(False, s.whatsapp_provider, error="budget_exhausted")
    if s.whatsapp_provider == "cloud":
        return await CloudApi(s).send(message)
    pipe = get_redis().pipeline()
    key = outbox_key(message.to_e164)
    entry = {"template_key": message.template_key, "variables": message.variables}
    pipe.lpush(key, json.dumps({**entry, "sent_at": time.time()}))
    pipe.ltrim(key, 0, 9)
    pipe.expire(key, 600)
    await pipe.execute()
    log.info("whatsapp_dev_outbox", extra={"ctx": {"to_masked": mask_phone(message.to_e164)}})
    return WhatsAppResult(True, "development", message_id=f"dev-{uuid.uuid4().hex}")


class CloudApi:
    name = "cloud"

    def __init__(self, s: Settings, transport: httpx.AsyncBaseTransport | None = None) -> None:
        self._s = s
        self._transport = transport

    async def send(self, m: WhatsAppMessage) -> WhatsAppResult:
        template = self._s.whatsapp_templates.get(m.template_key)
        token = self._s.whatsapp_access_token
        if not template or token is None:
            return WhatsAppResult(False, self.name, error="template_missing")
        url = (
            f"https://graph.facebook.com/{self._s.whatsapp_api_version}/"
            f"{self._s.whatsapp_phone_number_id}/messages"
        )
        body = {
            "messaging_product": "whatsapp",
            "recipient_type": "individual",
            "to": m.to_e164.lstrip("+"),
            "type": "template",
            "template": {
                "name": template["name"],
                "language": {"code": template.get("language", "en")},
                "components": [
                    {
                        "type": "body",
                        "parameters": [
                            {"type": "text", "parameter_name": k, "text": v}
                            for k, v in m.variables.items()
                        ],
                    }
                ],
            },
            "biz_opaque_callback_data": m.correlation_id,
        }
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(10.0, connect=3.0), transport=self._transport
            ) as client:
                r = await client.post(
                    url, json=body, headers={"Authorization": f"Bearer {token.get_secret_value()}"}
                )
        except (httpx.ConnectError, httpx.ConnectTimeout):
            return WhatsAppResult(
                False, self.name, error="provider_unavailable", safe_to_retry=True
            )
        except httpx.HTTPError as exc:
            log.warning("whatsapp_uncertain", extra={"ctx": {"error": type(exc).__name__}})
            return WhatsAppResult(False, self.name, error="uncertain")
        if r.status_code == 200:
            return WhatsAppResult(True, self.name, message_id=str(r.json()["messages"][0]["id"]))
        log.warning("whatsapp_refused", extra={"ctx": {"status": r.status_code}})
        if r.status_code == 429:
            return WhatsAppResult(False, self.name, error="rate_limited", safe_to_retry=True)
        if r.status_code >= 500:
            return WhatsAppResult(False, self.name, error="uncertain")
        code = "auth_failed" if r.status_code in (401, 403) else "rejected"
        return WhatsAppResult(False, self.name, error=code)


def verify_signature(body: bytes, header: str, secret: str) -> bool:
    expected = "sha256=" + hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected.encode(), header.encode("utf-8", "replace"))
