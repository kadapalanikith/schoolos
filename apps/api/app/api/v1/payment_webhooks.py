"""Where payment providers report. Public, because a provider has no session: what counts is the
signature over the exact bytes (docs/finance/WEBHOOK_SECURITY.md). The school and account in the
address only say which secret to check with."""

import uuid

from fastapi import APIRouter, Request
from pydantic import BaseModel

from app.core import ratelimit
from app.core.errors import AppError
from app.services import checkout

router = APIRouter(prefix="/webhooks/payments", tags=["webhooks"])
MAX_BODY = 262_144


class WebhookAnswer(BaseModel):
    status: str


@router.post("/{school_id}/{account_id}", response_model=WebhookAnswer)
async def payment_webhook(
    school_id: uuid.UUID, account_id: uuid.UUID, request: Request
) -> WebhookAnswer:
    if not (await ratelimit.hit("payment_webhook", str(account_id), 1200, 60)).allowed:
        raise AppError("rate_limited", "Too many requests.", 429)
    body = await request.body()
    if len(body) > MAX_BODY:
        raise AppError("too_large", "Too large.", 413)
    return WebhookAnswer(
        status=await checkout.receive_webhook(school_id, account_id, body, request.headers)
    )
