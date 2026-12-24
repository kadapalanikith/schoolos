"""Razorpay adapter: Payment Links, so the payer pays on a page hosted by Razorpay and the web
and mobile apps need no payment SDK or third-party script.

Contract checked against Razorpay's public documentation on 2026-12-16
(docs/finance/GATEWAY_INTEGRATION.md lists the pages):
- POST /v1/payment_links/ {amount, currency, accept_partial, expire_by, reference_id, description,
  notify, reminder_enable, notes, callback_url, callback_method} -> {id, short_url, status}
- GET /v1/payment_links/{id} -> {status, amount_paid, payments: [{payment_id, amount, status}]}
- POST /v1/payments/{id}/refund with X-Refund-Idempotency -> {id, payment_id, amount, status}
- webhooks: X-Razorpay-Signature is the hex HMAC-SHA256 of the raw body with the webhook secret;
  x-razorpay-event-id is the same for every delivery of one event.

Not exercised against Razorpay itself: no account was available. tests/test_m4_gateway.py checks
the requests and answers against a stand-in that follows the documentation.
"""

import hashlib
import hmac
import json
import logging
from collections.abc import Mapping
from typing import Any, Literal

import httpx

from app.integrations.payments.base import (
    CreatedOrder,
    Credentials,
    OrderRequest,
    OrderState,
    PaymentProviderError,
    ProviderEvent,
    ProviderPayment,
    RefundState,
)

log = logging.getLogger("schoolos.payments.razorpay")
_ORDER_STATUS: dict[str, Literal["open", "paid", "failed", "expired"]] = {
    "created": "open",
    "partially_paid": "open",
    "paid": "paid",
    "cancelled": "failed",
    "expired": "expired",
}
_REFUND_STATUS: dict[str, Literal["pending", "processed", "failed"]] = {
    "processed": "processed",
    "failed": "failed",
}


class RazorpayProvider:
    name = "razorpay"

    def __init__(
        self,
        credentials: Credentials,
        base_url: str,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._credentials = credentials
        self._base = base_url.rstrip("/")
        self._transport = transport

    async def _call(
        self,
        method: str,
        path: str,
        body: dict[str, Any] | None = None,
        headers: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        c = self._credentials
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(15.0, connect=4.0),
                transport=self._transport,
                auth=(c.key_id, c.key_secret),
            ) as client:
                r = await client.request(method, self._base + path, json=body, headers=headers)
        except (httpx.ConnectError, httpx.ConnectTimeout) as exc:
            log.warning("razorpay_unreachable", extra={"ctx": {"error": type(exc).__name__}})
            raise PaymentProviderError("unavailable") from exc
        except httpx.HTTPError as exc:
            log.warning("razorpay_uncertain", extra={"ctx": {"error": type(exc).__name__}})
            raise PaymentProviderError("uncertain") from exc
        if r.status_code >= 400:
            # The description can quote what we sent, so only the status is logged.
            log.warning("razorpay_refused", extra={"ctx": {"status": r.status_code}})
            if r.status_code in (401, 403):
                raise PaymentProviderError("auth_failed")
            if r.status_code == 409:
                raise PaymentProviderError("in_progress")
            if r.status_code == 429:
                raise PaymentProviderError("rate_limited")
            raise PaymentProviderError("uncertain" if r.status_code >= 500 else "rejected")
        try:
            data = r.json()
        except ValueError as exc:
            raise PaymentProviderError("uncertain") from exc
        if not isinstance(data, dict):
            raise PaymentProviderError("uncertain")
        return data

    async def create_order(self, request: OrderRequest) -> CreatedOrder:
        d = await self._call(
            "POST",
            "/v1/payment_links/",
            {
                "amount": request.amount_minor,
                "currency": request.currency,
                "accept_partial": False,
                "expire_by": int(request.expires_at.timestamp()),
                "reference_id": request.reference,
                "description": request.description,
                # Razorpay must not write to the family: SchoolOS does that.
                "notify": {"sms": False, "email": False},
                "reminder_enable": False,
                "notes": {"schoolos_order": request.reference},
                "callback_url": request.return_url,
                "callback_method": "get",
            },
        )
        order_id, url = str(d.get("id") or ""), str(d.get("short_url") or "")
        if not order_id or not url.startswith("https://"):
            raise PaymentProviderError("uncertain")
        return CreatedOrder(order_id, url)

    async def fetch_order(self, provider_order_id: str) -> OrderState:
        return _order(await self._call("GET", f"/v1/payment_links/{provider_order_id}"))

    async def refund(self, payment_id: str, amount_minor: int, *, reference: str) -> RefundState:
        """Safe to repeat: the same reference and body give the same refund."""
        return _refund(
            await self._call(
                "POST",
                f"/v1/payments/{payment_id}/refund",
                {"amount": amount_minor, "speed": "normal", "receipt": reference},
                {"X-Refund-Idempotency": reference},
            )
        )

    async def fetch_refund(self, payment_id: str, refund_id: str) -> RefundState:
        return _refund(await self._call("GET", f"/v1/payments/{payment_id}/refunds/{refund_id}"))

    def verify(self, body: bytes, headers: Mapping[str, str]) -> bool:
        given = headers.get("x-razorpay-signature", "").encode("utf-8", "replace")
        return any(
            hmac.compare_digest(
                hmac.new(s.encode(), body, hashlib.sha256).hexdigest().encode(), given
            )
            for s in self._credentials.webhook_secrets
            if s
        )

    def parse(self, body: bytes, headers: Mapping[str, str]) -> ProviderEvent:
        d = json.loads(body)
        payload = d.get("payload") or {}
        link = (payload.get("payment_link") or {}).get("entity")
        refund = (payload.get("refund") or {}).get("entity")
        payment = (payload.get("payment") or {}).get("entity")
        order = None
        if link:
            # The link in an event doesn't list its payments: the captured one comes beside it.
            captured = [payment] if payment and payment.get("status") == "captured" else []
            order = _order({**link, "payments": captured})
        return ProviderEvent(
            # The header isn't signed, so a replay could change it. That is harmless: a payment
            # is also unique by its own id (uq_fee_payments_provider).
            event_id=(headers.get("x-razorpay-event-id") or hashlib.sha256(body).hexdigest())[:120],
            event_type=str(d.get("event") or "unknown")[:60],
            provider_order_id=str(link["id"]) if link else None,
            order=order,
            refund=_refund(refund) if refund else None,
        )


def _order(d: dict[str, Any]) -> OrderState:
    return OrderState(
        status=_ORDER_STATUS.get(str(d.get("status")), "open"),
        reference=d.get("reference_id"),
        payments=tuple(
            ProviderPayment(
                payment_id=str(p.get("payment_id") or p["id"]),
                amount_minor=int(p["amount"]),
                currency=str(p.get("currency") or d.get("currency")),
            )
            for p in d.get("payments") or []
            if p.get("status") == "captured"
        ),
    )


def _refund(d: dict[str, Any]) -> RefundState:
    if not d.get("id") or d.get("amount") is None:
        raise PaymentProviderError("uncertain")
    return RefundState(
        refund_id=str(d["id"]),
        payment_id=str(d.get("payment_id")),
        amount_minor=int(d["amount"]),
        status=_REFUND_STATUS.get(str(d.get("status")), "pending"),
        reference=d.get("receipt"),
    )
