"""Email delivery. P1 ships a development outbox and a 'disabled' mode; a production
adapter (e.g. Amazon SES) is a later phase. When disabled, invitation and recovery
links are shown once to the authorised administrator instead of being emailed."""

import json
import logging
import time

from app.core.config import get_settings
from app.core.redis import get_redis
from app.core.security import keyed_hash, mask_email

log = logging.getLogger("schoolos.email")


def outbox_key(email: str) -> str:
    return f"dev:email:outbox:{keyed_hash('dev-outbox', email.lower())[:40]}"


async def send_email(to: str, subject: str, body: str) -> bool:
    """Returns True if the message was handed to a delivery channel."""
    if get_settings().email_provider != "development":
        return False
    key = outbox_key(to)
    pipe = get_redis().pipeline()
    pipe.lpush(key, json.dumps({"subject": subject, "body": body, "sent_at": time.time()}))
    pipe.ltrim(key, 0, 9)
    pipe.expire(key, 3600)
    await pipe.execute()
    log.info("email_dev_outbox", extra={"ctx": {"to_masked": mask_email(to), "subject": subject}})
    return True


async def read_outbox(email: str) -> list[dict[str, object]]:
    return [json.loads(r) for r in await get_redis().lrange(outbox_key(email), 0, 9)]
