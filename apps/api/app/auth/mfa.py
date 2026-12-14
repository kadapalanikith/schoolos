"""Short-lived pending-authentication state between password and TOTP steps (Redis).
The pending token is random; only its hash is used as the key."""

import json
import uuid
from dataclasses import dataclass
from typing import Literal

from app.core.redis import get_redis
from app.core.security import new_token, token_hash

PENDING_TTL_SECONDS = 600
MAX_MFA_ATTEMPTS = 5


@dataclass(frozen=True)
class PendingMfa:
    user_id: uuid.UUID
    client: Literal["web", "mobile"]
    purpose: Literal["verify", "enroll"]
    enroll_secret_enc: str | None = None


def _key(token: str) -> str:
    return f"mfa:pending:{token_hash(token)[:48]}"


async def create_pending(
    user_id: uuid.UUID, client: Literal["web", "mobile"], purpose: Literal["verify", "enroll"]
) -> str:
    token = new_token()
    data = {"user_id": str(user_id), "client": client, "purpose": purpose, "attempts": 0}
    await get_redis().set(_key(token), json.dumps(data), ex=PENDING_TTL_SECONDS)
    return token


async def load_pending(token: str) -> PendingMfa | None:
    raw = await get_redis().get(_key(token))
    if raw is None:
        return None
    data = json.loads(raw)
    return PendingMfa(
        uuid.UUID(data["user_id"]), data["client"], data["purpose"], data.get("enroll_secret_enc")
    )


async def set_enroll_secret(token: str, secret_enc: str) -> None:
    key = _key(token)
    raw = await get_redis().get(key)
    if raw is None:
        return
    data = json.loads(raw)
    data["enroll_secret_enc"] = secret_enc
    await get_redis().set(key, json.dumps(data), keepttl=True)


async def count_failure(token: str) -> bool:
    """Returns False when the pending login must be abandoned."""
    key = _key(token)
    n = await get_redis().incr(key + ":fails")
    await get_redis().expire(key + ":fails", PENDING_TTL_SECONDS)
    if n >= MAX_MFA_ATTEMPTS:
        await get_redis().delete(key, key + ":fails")
        return False
    return True


async def consume(token: str) -> bool:
    """Atomically remove the pending state; only one caller wins."""
    return bool(await get_redis().delete(_key(token)))
