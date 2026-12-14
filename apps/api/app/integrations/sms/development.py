"""Development SMS provider: sends nothing. Messages go to a short-lived Redis outbox,
readable only through dev-only tooling (never registered outside development/test).
The message body is never logged."""

import json
import logging
import time

from app.core.redis import get_redis
from app.core.security import keyed_hash, mask_phone
from app.integrations.sms.base import SmsMessage, SmsSendResult

log = logging.getLogger("schoolos.sms.dev")
OUTBOX_TTL_SECONDS = 600


def outbox_key(e164: str) -> str:
    return f"dev:sms:outbox:{keyed_hash('dev-outbox', e164)[:40]}"


class DevelopmentSmsProvider:
    name = "development"

    async def send(self, message: SmsMessage) -> SmsSendResult:
        key = outbox_key(message.to_e164)
        entry = json.dumps(
            {
                "template_key": message.template_key,
                "variables": message.variables,
                "sent_at": time.time(),
            }
        )
        pipe = get_redis().pipeline()
        pipe.lpush(key, entry)
        pipe.ltrim(key, 0, 9)
        pipe.expire(key, OUTBOX_TTL_SECONDS)
        await pipe.execute()
        log.info(
            "sms_dev_outbox",
            extra={
                "ctx": {
                    "to_masked": mask_phone(message.to_e164),
                    "template_key": message.template_key,
                }
            },
        )
        return SmsSendResult(
            accepted=True, provider=self.name, provider_message_id=message.correlation_id
        )


async def read_outbox(e164: str) -> list[dict[str, object]]:
    raw = await get_redis().lrange(outbox_key(e164), 0, 9)
    return [json.loads(r) for r in raw]
