"""Development-only tools. This router is mounted only when SCHOOLOS_ENVIRONMENT is
development or test (never in staging/production): it exposes the dev SMS/email outboxes
and a payment provider that moves no money, so every flow can be exercised without sending real
messages or paying."""

import json
import secrets
import uuid
from typing import Literal

from fastapi import APIRouter, Query
from pydantic import BaseModel

from app.core.errors import AppError, NotFoundError
from app.core.security import InvalidPhoneError, normalize_phone
from app.db.session import scoped_session
from app.integrations import email as email_delivery
from app.integrations import whatsapp
from app.integrations.payments import simulator
from app.integrations.sms.development import read_outbox
from app.models import PaymentGatewayAccount
from app.schemas.common import Strict
from app.services import checkout

router = APIRouter(prefix="/dev", tags=["development only"])


@router.get("/outbox/sms")
async def sms_outbox(phone: str = Query(min_length=8, max_length=20)) -> list[dict[str, object]]:
    try:
        return await read_outbox(normalize_phone(phone))
    except InvalidPhoneError as exc:
        raise AppError("invalid_phone", str(exc), 422) from exc


@router.get("/outbox/email")
async def email_outbox(email: str = Query(min_length=3, max_length=254)) -> list[dict[str, object]]:
    return await email_delivery.read_outbox(email.strip().lower())


@router.get("/outbox/whatsapp")
async def whatsapp_outbox(
    phone: str = Query(min_length=8, max_length=20),
) -> list[dict[str, object]]:
    try:
        return await whatsapp.read_outbox(normalize_phone(phone))
    except InvalidPhoneError as exc:
        raise AppError("invalid_phone", str(exc), 422) from exc


# ---- the payment simulator's own page ----------------------------------------------------------


class SimulatedOrder(BaseModel):
    id: str
    amount_minor: int
    currency: str
    description: str
    status: str
    return_url: str


class SimulatedChoice(Strict):
    """`paid_late` pays without sending the webhook, as if it were lost: the app then has to find
    out by asking the provider."""

    outcome: Literal["paid", "paid_late", "failed", "expired"]


class SimulatedResult(BaseModel):
    status: str
    return_url: str
    webhook: str | None


async def _order(ref: str) -> dict[str, object]:
    d = await simulator.load(ref) if ref.startswith("sim_") and len(ref) < 60 else None
    if d is None:
        raise NotFoundError("That payment page doesn't exist.")
    return d


@router.get("/payments/{ref}", response_model=SimulatedOrder)
async def simulated_order(ref: str) -> SimulatedOrder:
    d = await _order(ref)
    return SimulatedOrder.model_validate({**d, "amount_minor": d["amount"]})


@router.post("/payments/{ref}", response_model=SimulatedResult)
async def simulate(ref: str, body: SimulatedChoice) -> SimulatedResult:
    """What a real provider does after the payer decides: remember it, then send a signed event
    to the webhook. It reaches the ledger through the same checks as any provider's."""
    d = await _order(ref)
    webhook = None
    if d["status"] == "open":
        paid = body.outcome in ("paid", "paid_late")
        d["status"] = "paid" if paid else body.outcome
        if paid:
            d["payment_id"] = "simpay_" + secrets.token_hex(10)
        await simulator.save(ref, d)
        if body.outcome != "paid_late":
            event = {"event_id": secrets.token_hex(12), "event": f"order.{d['status']}", "order": d}
            raw = json.dumps(event).encode()
            school, account = (uuid.UUID(x) for x in str(d["webhook_path"]).split("/")[-2:])
            async with scoped_session(school_id=school) as db:
                row = await db.get(PaymentGatewayAccount, account)
                provider = checkout.provider_for(row) if row else None
            assert isinstance(provider, simulator.SimulatorProvider)
            signature = provider.sign(raw)
            webhook = await checkout.receive_webhook(
                school, account, raw, {"x-simulator-signature": signature}
            )
    return SimulatedResult(
        status=str(d["status"]), return_url=str(d["return_url"]), webhook=webhook
    )
