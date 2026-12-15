"""Distributed fixed-window rate limiting in Redis (atomic via Lua).

Keys hold no personal data: identifiers are passed through keyed_hash first.
"""

from dataclasses import dataclass

from app.core.redis import get_redis
from app.core.security import keyed_hash

_HIT = """
local c = redis.call('INCR', KEYS[1])
if c == 1 then redis.call('EXPIRE', KEYS[1], ARGV[1]) end
local ttl = redis.call('TTL', KEYS[1])
return {c, ttl}
"""


@dataclass(frozen=True)
class RateResult:
    allowed: bool
    count: int
    retry_after: int


def rl_key(name: str, identity: str) -> str:
    return f"rl:{name}:{keyed_hash('ratelimit', name, identity)[:40]}"


async def hit(name: str, identity: str, limit: int, window_seconds: int) -> RateResult:
    count, ttl = await get_redis().eval(_HIT, 1, rl_key(name, identity), window_seconds)
    return RateResult(allowed=int(count) <= limit, count=int(count), retry_after=max(int(ttl), 1))


_REFUND = """
local c = tonumber(redis.call('GET', KEYS[1]) or '0')
if c > 0 then return redis.call('DECR', KEYS[1]) end
return 0
"""


async def refund(name: str, identity: str) -> None:
    """Give back one hit after a *successful* attempt. Limits keyed by IP address must count
    abuse, not people: a whole school, or a mobile carrier's customers, share one address."""
    await get_redis().eval(_REFUND, 1, rl_key(name, identity))


async def peek(name: str, identity: str) -> int:
    value = await get_redis().get(rl_key(name, identity))
    return int(value or 0)


async def clear(name: str, identity: str) -> None:
    await get_redis().delete(rl_key(name, identity))


async def lock(name: str, identity: str, seconds: int) -> bool:
    """Set a lock if absent. Returns True if this call set it."""
    return bool(await get_redis().set(rl_key(name, identity), "1", nx=True, ex=seconds))


async def lock_ttl(name: str, identity: str) -> int:
    ttl = await get_redis().ttl(rl_key(name, identity))
    return max(int(ttl), 0)
