"""MSG91 adapter (v5 Flow / template send).

Contract verified against MSG91's official "Send SMS" API reference
(docs.msg91.com/sms/send-sms, page data retrieved 2026-12-14):

    POST https://control.msg91.com/api/v5/flow
    headers: authkey: <key>, accept: application/json, content-type: application/json
    body:    {"template_id": "...", "short_url": "0",
              "recipients": [{"mobiles": "91XXXXXXXXXX", "<var>": "<value>"}],
              "CRQID": "<our correlation id>"}
    success: HTTP 200 {"type": "success", "message": "<request id>"}

Template variable names are case-sensitive and must match ##var## in the MSG91 template.
Retry policy: OTP messages are retried ONLY when the request provably never reached MSG91
(connection could not be established). Read timeouts and 5xx are NOT retried, because the
message may already have been accepted — a duplicate OTP SMS is worse than asking the
user to tap "Resend" after the cooldown.
"""

import logging

import httpx

from app.core.config import Settings
from app.core.security import mask_phone
from app.integrations.sms.base import SmsErrorCode, SmsMessage, SmsSendResult

log = logging.getLogger("schoolos.sms.msg91")


class Msg91SmsProvider:
    name = "msg91"

    def __init__(
        self, settings: Settings, transport: httpx.AsyncBaseTransport | None = None
    ) -> None:
        if settings.msg91_auth_key is None:
            raise ValueError("MSG91 auth key missing")
        self._auth_key = settings.msg91_auth_key
        self._templates = settings.msg91_templates
        self._url = settings.msg91_base_url.rstrip("/") + "/api/v5/flow"
        self._timeout = httpx.Timeout(settings.msg91_timeout_seconds, connect=3.0)
        self._transport = transport

    async def send(self, message: SmsMessage) -> SmsSendResult:
        template_id = self._templates.get(message.template_key)
        if not template_id:
            log.error(
                "msg91_template_unmapped", extra={"ctx": {"template_key": message.template_key}}
            )
            return SmsSendResult(accepted=False, provider=self.name, error_code="template_rejected")

        payload = {
            "template_id": template_id,
            "short_url": "0",
            "CRQID": message.correlation_id,
            "recipients": [{"mobiles": message.to_e164.lstrip("+"), **message.variables}],
        }
        headers = {
            "authkey": self._auth_key.get_secret_value(),
            "accept": "application/json",
            "content-type": "application/json",
        }
        ctx = {
            "to_masked": mask_phone(message.to_e164),
            "template_key": message.template_key,
            "correlation_id": message.correlation_id,
        }

        attempts = 0
        while True:
            attempts += 1
            try:
                async with httpx.AsyncClient(
                    timeout=self._timeout, transport=self._transport
                ) as client:
                    response = await client.post(self._url, json=payload, headers=headers)
            except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
                # Never reached MSG91: one retry is safe.
                if attempts < 2:
                    continue
                log.warning(
                    "msg91_unreachable", extra={"ctx": {**ctx, "error": type(exc).__name__}}
                )
                return SmsSendResult(
                    accepted=False,
                    provider=self.name,
                    error_code="provider_unavailable",
                    safe_to_retry=True,
                )
            except httpx.HTTPError as exc:
                # Request may have been delivered (e.g. read timeout): do not retry.
                log.warning("msg91_uncertain", extra={"ctx": {**ctx, "error": type(exc).__name__}})
                return SmsSendResult(
                    accepted=False, provider=self.name, error_code="provider_unavailable"
                )
            break

        body: dict[str, object] = {}
        try:
            parsed = response.json()
            if isinstance(parsed, dict):
                body = parsed
        except ValueError:
            pass

        if response.status_code == 200 and body.get("type") == "success":
            message_id = str(body.get("message")) if body.get("message") is not None else None
            log.info("msg91_accepted", extra={"ctx": {**ctx, "provider_message_id": message_id}})
            return SmsSendResult(accepted=True, provider=self.name, provider_message_id=message_id)

        code = _classify(response.status_code, str(body.get("message", "")))
        # Provider message text may echo the number; log only status and our classification.
        log.warning(
            "msg91_rejected",
            extra={"ctx": {**ctx, "status": response.status_code, "error_code": code}},
        )
        return SmsSendResult(accepted=False, provider=self.name, error_code=code)


def _classify(status: int, message: str) -> SmsErrorCode:
    text = message.lower()
    if status in (401, 403) or "auth" in text:
        return "auth_failed"
    if status == 429:
        return "rate_limited"
    if status >= 500:
        return "provider_unavailable"
    if "template" in text or "dlt" in text:
        return "template_rejected"
    if "mobile" in text or "number" in text:
        return "invalid_number"
    return "unknown"
