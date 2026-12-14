"""Development-only tools. This router is mounted only when SCHOOLOS_ENVIRONMENT is
development or test (never in staging/production): it exposes the dev SMS/email outboxes
so the OTP and invitation flows can be exercised without sending real messages."""

from fastapi import APIRouter, Query

from app.core.errors import AppError
from app.core.security import InvalidPhoneError, normalize_phone
from app.integrations import email as email_delivery
from app.integrations.sms.development import read_outbox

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
