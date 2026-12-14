"""Provider-neutral SMS interface. Business code depends only on this module."""

from typing import Literal, Protocol

from pydantic import BaseModel, Field

SmsErrorCode = Literal[
    "invalid_number",
    "template_rejected",
    "auth_failed",
    "rate_limited",
    "provider_unavailable",
    "destination_not_allowed",  # guard: country code not in the allow-list
    "budget_exhausted",  # guard: global hourly/daily SMS budget reached
    "unknown",
]


class SmsMessage(BaseModel):
    to_e164: str
    template_key: str  # our key, e.g. "parent_login_otp" — never a provider ID
    variables: dict[str, str] = Field(
        default_factory=dict, repr=False
    )  # may hold an OTP: never logged
    # Correlation ID echoed in provider reports/webhooks (not an idempotency key).
    correlation_id: str


class SmsSendResult(BaseModel):
    accepted: bool
    provider: str
    provider_message_id: str | None = None
    error_code: SmsErrorCode | None = None
    # True only when the request provably never reached the provider (safe to retry).
    safe_to_retry: bool = False


class SmsProvider(Protocol):
    name: str

    async def send(self, message: SmsMessage) -> SmsSendResult: ...
