"""Spend protection in front of every SMS provider (P1 security review).

OTP SMS is sent only to phones of eligible parents, but parents are added by school
administrators, so a compromised or malicious admin account could add many numbers and
trigger SMS to them (SMS pumping / toll fraud). Per-phone and per-IP limits (app/auth/otp.py)
do not bound that. This guard adds, for every message on every provider:

- a destination allow-list of country calling codes (default India only, "91");
- a global hourly and daily message budget (a circuit breaker on total spend).

A refused message is never sent; the result says why, and callers audit it. Responses to the
person requesting a code stay identical, so the guard does not enable enumeration.
"""

from app.core import ratelimit
from app.core.config import get_settings
from app.integrations.sms.base import SmsMessage, SmsProvider, SmsSendResult

BUDGET_IDENTITY = "global"


def destination_allowed(to_e164: str) -> bool:
    return any(to_e164.startswith("+" + cc) for cc in get_settings().sms_allowed_country_codes)


async def budget_available() -> bool:
    s = get_settings()
    for name, limit, window in (
        ("sms_budget_hour", s.sms_hourly_budget, 3600),
        ("sms_budget_day", s.sms_daily_budget, 86400),
    ):
        if not (await ratelimit.hit(name, BUDGET_IDENTITY, limit, window)).allowed:
            return False
    return True


class GuardedSmsProvider:
    def __init__(self, inner: SmsProvider) -> None:
        self.inner = inner
        self.name = inner.name

    async def send(self, message: SmsMessage) -> SmsSendResult:
        if not destination_allowed(message.to_e164):
            return SmsSendResult(
                accepted=False, provider=self.name, error_code="destination_not_allowed"
            )
        if not await budget_available():
            return SmsSendResult(accepted=False, provider=self.name, error_code="budget_exhausted")
        return await self.inner.send(message)
