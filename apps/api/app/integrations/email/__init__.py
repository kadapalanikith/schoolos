"""Email delivery behind one function. Providers: a development outbox (nothing is sent),
`disabled` (invitation and recovery links are then shown once to the administrator instead),
and Amazon SES (integrations/email/ses.py)."""

import json
import logging
import time
import uuid
from dataclasses import dataclass

from app.core.config import get_settings
from app.core.redis import get_redis
from app.core.security import keyed_hash, mask_email

log = logging.getLogger("schoolos.email")


@dataclass(frozen=True)
class EmailResult:
    accepted: bool
    provider: str
    message_id: str | None = None
    error: str | None = None
    safe_to_retry: bool = False


def outbox_key(email: str) -> str:
    return f"dev:email:outbox:{keyed_hash('dev-outbox', email.lower())[:40]}"


async def deliver(
    to: str, subject: str, body: str, tags: dict[str, str] | None = None
) -> EmailResult:
    """`tags` come back in the provider's delivery reports. They hold ids, never addresses."""
    provider = get_settings().email_provider
    if provider == "ses":
        from app.integrations.email.ses import SesProvider

        return await SesProvider(get_settings()).send(to, subject, body, tags or {})
    if provider != "development":
        return EmailResult(False, provider, error="disabled")
    key = outbox_key(to)
    pipe = get_redis().pipeline()
    pipe.lpush(key, json.dumps({"subject": subject, "body": body, "sent_at": time.time()}))
    pipe.ltrim(key, 0, 9)
    pipe.expire(key, 3600)
    await pipe.execute()
    log.info("email_dev_outbox", extra={"ctx": {"to_masked": mask_email(to), "subject": subject}})
    return EmailResult(True, provider, message_id=f"dev-{uuid.uuid4().hex}")


async def send_email(to: str, subject: str, body: str) -> bool:
    """Returns True if the message was handed to a delivery channel."""
    return (await deliver(to, subject, body)).accepted


async def read_outbox(email: str) -> list[dict[str, object]]:
    return [json.loads(r) for r in await get_redis().lrange(outbox_key(email), 0, 9)]
