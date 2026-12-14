"""Parent phone OTP (docs/SECURITY_REQUIREMENTS.md §3.1).

- 6 digits from a CSPRNG; stored only as HMAC-SHA256(key, challenge_id | phone | code)
  in Redis with a 5-minute TTL. Issuing a new code replaces (invalidates) the previous one.
- Same response, same rate limits and same work for registered and unregistered numbers:
  ineligible numbers get a decoy challenge whose code is never sent; SMS is dispatched
  after the response is returned, so timing does not reveal eligibility.
- Verify-and-consume is atomic (Lua): a code works once, even under concurrent requests;
  each challenge allows at most 5 wrong attempts.
"""

import hmac
import logging
import secrets
import uuid
from dataclasses import dataclass
from typing import Literal

from app.core import ratelimit
from app.core.redis import get_redis
from app.core.security import keyed_hash, mask_phone

log = logging.getLogger("schoolos.auth.otp")

OTP_TTL_SECONDS = 300
RESEND_COOLDOWN_SECONDS = 60
MAX_ATTEMPTS_PER_CODE = 5
PHONE_HOURLY_LIMIT = 5
PHONE_DAILY_LIMIT = 10
IP_HOURLY_LIMIT = 20
VERIFY_FAILURES_PER_PHONE_HOUR = 10
VERIFY_LOCK_SECONDS = 1800
VERIFY_IP_HOURLY_LIMIT = 60

# Wrong-code path: count the attempt; delete the challenge once attempts are exhausted.
_FAIL = """
if redis.call('HGET', KEYS[1], 'cid') ~= ARGV[1] then return -1 end
local n = redis.call('HINCRBY', KEYS[1], 'attempts', 1)
if n >= tonumber(ARGV[2]) then redis.call('DEL', KEYS[1]) end
return n
"""
# Correct-code path: consume exactly once, only if attempts remain.
_CONSUME = """
if redis.call('HGET', KEYS[1], 'cid') ~= ARGV[1] then return 0 end
local n = tonumber(redis.call('HGET', KEYS[1], 'attempts') or '0')
if n >= tonumber(ARGV[2]) then redis.call('DEL', KEYS[1]) return 0 end
return redis.call('DEL', KEYS[1])
"""


def _challenge_key(phone: str) -> str:
    return f"otp:ch:{keyed_hash('otp-key', phone)[:40]}"


def _mac(challenge_id: str, phone: str, code: str) -> str:
    return keyed_hash("otp", challenge_id, phone, code)


def generate_code() -> str:
    return f"{secrets.randbelow(1_000_000):06d}"


@dataclass(frozen=True)
class IssueDecision:
    allowed: bool
    retry_after: int
    reason: Literal["ok", "cooldown", "rate_limited"] = "ok"


async def check_issue_limits(phone: str, ip: str) -> IssueDecision:
    """Applied identically to every number. Cooldown first (cheap), then windows."""
    if not await ratelimit.lock("otp_cooldown", phone, RESEND_COOLDOWN_SECONDS):
        return IssueDecision(
            False, await ratelimit.lock_ttl("otp_cooldown", phone) or 1, "cooldown"
        )
    for name, identity, limit, window in (
        ("otp_ip_hour", ip, IP_HOURLY_LIMIT, 3600),
        ("otp_phone_hour", phone, PHONE_HOURLY_LIMIT, 3600),
        ("otp_phone_day", phone, PHONE_DAILY_LIMIT, 86400),
    ):
        result = await ratelimit.hit(name, identity, limit, window)
        if not result.allowed:
            return IssueDecision(False, result.retry_after, "rate_limited")
    return IssueDecision(True, RESEND_COOLDOWN_SECONDS)


async def issue_challenge(phone: str, *, deliverable: bool) -> tuple[str, str | None]:
    """Create (replace) the challenge. Returns (challenge_id, code-to-send or None).
    For ineligible numbers a decoy is stored and no code is returned."""
    challenge_id = uuid.uuid4().hex
    code = generate_code()
    key = _challenge_key(phone)
    pipe = get_redis().pipeline(transaction=True)
    pipe.delete(key)
    pipe.hset(
        key, mapping={"cid": challenge_id, "mac": _mac(challenge_id, phone, code), "attempts": 0}
    )
    pipe.expire(key, OTP_TTL_SECONDS)
    await pipe.execute()
    return challenge_id, (code if deliverable else None)


VerifyOutcome = Literal["ok", "invalid", "locked", "ip_limited"]


async def verify_and_consume(phone: str, code: str, ip: str) -> tuple[VerifyOutcome, int]:
    """Returns (outcome, retry_after)."""
    ip_check = await ratelimit.hit("otp_verify_ip", ip, VERIFY_IP_HOURLY_LIMIT, 3600)
    if not ip_check.allowed:
        return "ip_limited", ip_check.retry_after
    locked_for = await ratelimit.lock_ttl("otp_verify_lock", phone)
    if locked_for > 0:
        return "locked", locked_for

    redis = get_redis()
    key = _challenge_key(phone)
    stored = await redis.hmget(key, ["cid", "mac"])
    cid, mac = (str(v) if v is not None else None for v in (stored[0], stored[1]))
    well_formed = len(code) == 6 and code.isdigit()
    if cid is None or mac is None:
        await _record_failure(phone)
        return "invalid", 0
    expected = _mac(cid, phone, code if well_formed else "------")
    if well_formed and hmac.compare_digest(expected, mac):
        consumed = await redis.eval(_CONSUME, 1, key, cid, MAX_ATTEMPTS_PER_CODE)
        if int(consumed) == 1:
            await ratelimit.clear("otp_verify_fail", phone)
            return "ok", 0
        await _record_failure(phone)
        return "invalid", 0
    await redis.eval(_FAIL, 1, key, cid, MAX_ATTEMPTS_PER_CODE)
    await _record_failure(phone)
    return "invalid", 0


async def _record_failure(phone: str) -> None:
    result = await ratelimit.hit("otp_verify_fail", phone, VERIFY_FAILURES_PER_PHONE_HOUR, 3600)
    if result.count >= VERIFY_FAILURES_PER_PHONE_HOUR:  # the 10th failure locks the number
        await ratelimit.lock("otp_verify_lock", phone, VERIFY_LOCK_SECONDS)
        await get_redis().delete(_challenge_key(phone))
        log.warning("otp_phone_locked", extra={"ctx": {"to_masked": mask_phone(phone)}})
