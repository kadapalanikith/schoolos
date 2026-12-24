"""A payment provider that moves no money, for development and tests only.

It behaves like a real one where it matters: orders live outside the database (in Redis), the
payer decides on a separate page, and the result reaches SchoolOS as a signed webhook with the
same checks. The factory refuses to use it outside development and test."""

import hashlib
import hmac
import json
import secrets
from collections.abc import Mapping
from typing import Any

from app.core.config import get_settings
from app.core.redis import get_redis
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

TTL = 7 * 86400


def _key(order_id: str) -> str:
    return f"dev:payments:{order_id}"


async def load(order_id: str) -> dict[str, Any] | None:
    raw = await get_redis().get(_key(order_id))
    return json.loads(raw) if raw else None


async def save(order_id: str, state: dict[str, Any]) -> None:
    await get_redis().set(_key(order_id), json.dumps(state), ex=TTL)


def _refund_key(refund_id: str) -> str:
    return f"dev:payments:refund:{refund_id}"


async def load_refund(refund_id: str) -> dict[str, Any] | None:
    raw = await get_redis().get(_refund_key(refund_id))
    return json.loads(raw) if raw else None


async def save_refund(refund_id: str, state: dict[str, Any]) -> None:
    await get_redis().set(_refund_key(refund_id), json.dumps(state), ex=TTL)


class SimulatorProvider:
    name = "simulator"

    def __init__(self, credentials: Credentials) -> None:
        self._credentials = credentials

    async def create_order(self, request: OrderRequest) -> CreatedOrder:
        order_id = "sim_" + secrets.token_hex(12)
        await save(
            order_id,
            {
                "id": order_id,
                "reference": request.reference,
                "amount": request.amount_minor,
                "currency": request.currency,
                "description": request.description,
                "return_url": request.return_url,
                "webhook_path": request.webhook_path,
                "status": "open",
                "payment_id": None,
            },
        )
        return CreatedOrder(order_id, f"{get_settings().web_app_url}/pay/simulator/{order_id}")

    async def fetch_order(self, provider_order_id: str) -> OrderState:
        d = await load(provider_order_id)
        if d is None:
            raise PaymentProviderError("rejected")
        return _state(d)

    async def refund(self, payment_id: str, amount_minor: int, *, reference: str) -> RefundState:
        refund_id = "simrf_" + hashlib.sha256(reference.encode()).hexdigest()[:20]
        existing = await load_refund(refund_id)
        if existing is None:
            existing = {
                "refund_id": refund_id,
                "payment_id": payment_id,
                "amount_minor": amount_minor,
                "status": "processed",
                "reference": reference,
            }
            await save_refund(refund_id, existing)
        return _refund_state(existing)

    async def fetch_refund(self, payment_id: str, refund_id: str) -> RefundState:
        d = await load_refund(refund_id)
        if d is None or d.get("payment_id") != payment_id:
            raise PaymentProviderError("rejected")
        return _refund_state(d)

    def sign(self, body: bytes) -> str:
        secret = self._credentials.webhook_secrets[0]
        return hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()

    def verify(self, body: bytes, headers: Mapping[str, str]) -> bool:
        given = headers.get("x-simulator-signature", "").encode("utf-8", "replace")
        return any(
            hmac.compare_digest(
                hmac.new(s.encode(), body, hashlib.sha256).hexdigest().encode(), given
            )
            for s in self._credentials.webhook_secrets
            if s
        )

    def parse(self, body: bytes, headers: Mapping[str, str]) -> ProviderEvent:
        d = json.loads(body)
        return ProviderEvent(
            event_id=str(d["event_id"]),
            event_type=str(d["event"])[:60],
            provider_order_id=str(d["order"]["id"]),
            order=_state(d["order"]),
        )


def _state(d: dict[str, Any]) -> OrderState:
    paid = (
        (ProviderPayment(d["payment_id"], int(d["amount"]), d["currency"]),)
        if d["status"] == "paid"
        else ()
    )
    return OrderState(status=d["status"], reference=d["reference"], payments=paid)


def _refund_state(d: dict[str, Any]) -> RefundState:
    return RefundState(
        refund_id=str(d["refund_id"]),
        payment_id=str(d["payment_id"]),
        amount_minor=int(d["amount_minor"]),
        status=d["status"],
        reference=d.get("reference"),
    )
