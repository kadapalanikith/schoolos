"""Channels, reminder rules, each person's contact choices, the delivery log, and the addresses
where messaging providers report. docs/communication/ARCHITECTURE.md."""

import json
import logging
import secrets
import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request
from fastapi.responses import PlainTextResponse
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.fees_setup import audit
from app.api.v1.school import tenant
from app.auth.principal import Principal, Unauthenticated, require
from app.core import ratelimit
from app.core.config import get_settings
from app.core.errors import AppError, NotFoundError
from app.core.redis import get_redis
from app.core.security import constant_time_equals, keyed_hash
from app.integrations import whatsapp
from app.integrations.email import deliver, ses
from app.models import ContactPreference, MessageDelivery, ReminderRule, User
from app.schemas.communication import (
    Channel,
    ChannelPreference,
    ChannelState,
    CommunicationSettingsInput,
    CommunicationSettingsOut,
    ConfirmEmail,
    DeliveryCount,
    DeliveryOut,
    DeliveryPage,
    DeliveryStatus,
    PreferenceInput,
    ReminderRuleInput,
    ReminderRuleOut,
    TemplateOut,
)
from app.services import academics, outbound
from app.services.jobs import enqueue

log = logging.getLogger("schoolos.messaging_webhooks")
router = APIRouter(tags=["communication"])
MANAGE = "communication.manage"
DEFAULT_OFFSETS = {
    "fee_upcoming": [3],
    "fee_overdue": [1, 7],
    "installment_upcoming": [7],
    "exam_upcoming": [3],
    "assignment_due": [2],
    "announcement_expiring": [1],
}
NOTES = {
    "development": "Development outbox: nothing leaves this server.",
    "disabled": "Not set up on this server.",
    "msg91": "MSG91. Only templates registered on the DLT platform are sent.",
    "ses": "Amazon SES.",
    "cloud": "WhatsApp Cloud API. Only templates approved by Meta are sent.",
}


# ---- settings ----------------------------------------------------------------------------------


async def _settings(db: AsyncSession, school_id: uuid.UUID) -> CommunicationSettingsOut:
    s = await outbound.settings_row(db, school_id)
    await db.refresh(s)
    rules = {r.kind: r for r in (await db.execute(select(ReminderRule))).scalars()}
    channels = []
    for c in outbound.CHANNELS:
        provider, configured, real = outbound.provider_state(c)
        channels.append(
            ChannelState.model_validate(
                {
                    "channel": c,
                    "provider": provider,
                    "configured": configured,
                    "sends_for_real": real,
                    "note": NOTES[provider],
                }
            )
        )
    return CommunicationSettingsOut(
        **{k: getattr(s, k) for k in CommunicationSettingsInput.model_fields},
        channels=channels,
        rules=[
            ReminderRuleOut.model_validate(
                {
                    "kind": k,
                    "enabled": k in rules and rules[k].enabled,
                    "offsets": list(rules[k].offsets) if k in rules else offsets,
                    "channels": list(rules[k].channels or []) if k in rules else [],
                }
            )
            for k, offsets in DEFAULT_OFFSETS.items()
        ],
    )


@router.get("/communication/settings", response_model=CommunicationSettingsOut)
async def get_communication_settings(
    principal: Principal = Depends(require(MANAGE)),
) -> CommunicationSettingsOut:
    async with tenant(principal) as db:
        return await _settings(db, principal.school_id)


@router.put("/communication/settings", response_model=CommunicationSettingsOut)
async def save_communication_settings(
    body: CommunicationSettingsInput, principal: Principal = Depends(require(MANAGE))
) -> CommunicationSettingsOut:
    async with tenant(principal) as db:
        s = await outbound.settings_row(db, principal.school_id)
        changed = {k: v for k, v in body.model_dump().items() if getattr(s, k) != v}
        for c in outbound.CHANNELS:
            if changed.get(f"{c}_enabled") and not outbound.provider_state(c)[1]:
                raise AppError("channel_not_set_up", f"{c} isn't set up on this server.", 409)
        for k, v in changed.items():
            setattr(s, k, v)
        s.updated_by = principal.user_id
        await db.flush()
        audit(
            principal,
            db,
            "communication.settings_changed",
            "communication_settings",
            principal.school_id,
            changed=sorted(changed),
        )
        return await _settings(db, principal.school_id)


@router.put("/communication/rules", response_model=CommunicationSettingsOut)
async def save_rule(
    body: ReminderRuleInput, principal: Principal = Depends(require(MANAGE))
) -> CommunicationSettingsOut:
    async with tenant(principal) as db:
        values = {**body.model_dump(exclude={"kind"}), "updated_by": principal.user_id}
        await db.execute(
            insert(ReminderRule)
            .values(id=uuid.uuid4(), school_id=principal.school_id, kind=body.kind, **values)
            .on_conflict_do_update(constraint="uq_reminder_rules_kind", set_=values)
        )
        audit(
            principal,
            db,
            "reminder_rule.saved",
            "reminder_rule",
            body.kind,
            enabled=body.enabled,
            offsets=body.offsets,
            channels=body.channels,
        )
        db.expire_all()
        return await _settings(db, principal.school_id)


@router.get("/communication/templates", response_model=list[TemplateOut])
async def templates(_: Principal = Depends(require(MANAGE))) -> list[TemplateOut]:
    """The fixed texts sent outside the app."""
    return [
        TemplateOut(
            key=k,
            version=t.version,
            purpose=t.purpose,
            text=t.text,
            variables=list(t.variables),
            sms_mapped=outbound.template_ready("sms", k),
            whatsapp_mapped=outbound.template_ready("whatsapp", k),
        )
        for k, t in outbound.TEMPLATES.items()
    ]


# ---- what was sent -------------------------------------------------------------------------------


@router.get("/communication/deliveries", response_model=DeliveryPage)
async def deliveries(
    channel: Channel | None = None,
    status: DeliveryStatus | None = None,
    page: int = Query(1, ge=1, le=1000),
    page_size: int = Query(50, ge=1, le=100),
    principal: Principal = Depends(require(MANAGE)),
) -> DeliveryPage:
    async with tenant(principal) as db:
        d = MessageDelivery
        where = []
        if channel:
            where.append(d.channel == channel)
        if status:
            where.append(d.status == status)
        total = (await db.execute(select(func.count()).select_from(d).where(*where))).scalar_one()
        rows = list(
            (
                await db.execute(
                    select(d)
                    .where(*where)
                    .order_by(d.created_at.desc(), d.id)
                    .limit(page_size)
                    .offset((page - 1) * page_size)
                )
            ).scalars()
        )
        names = await academics.member_names(db, (r.membership_id for r in rows))
        counts = await db.execute(
            select(d.channel, d.status, func.count())
            .group_by(d.channel, d.status)
            .order_by(d.channel, d.status)
        )
        return DeliveryPage(
            items=[
                DeliveryOut.model_validate(
                    {
                        **{
                            k: getattr(r, k)
                            for k in DeliveryOut.model_fields
                            if k not in ("recipient_name", "template")
                        },
                        "recipient_name": names.get(r.membership_id, "Unknown"),
                        "template": f"{r.template_key} v{r.template_version}",
                    }
                )
                for r in rows
            ],
            total=total,
            page=page,
            page_size=page_size,
            counts=[
                DeliveryCount.model_validate({"channel": c, "status": s, "count": n})
                for c, s, n in counts.all()
            ],
        )


@router.post("/communication/deliveries/{delivery_id}/retry", status_code=204)
async def retry_delivery(
    delivery_id: uuid.UUID, principal: Principal = Depends(require(MANAGE))
) -> None:
    """Only what certainly wasn't sent. `unknown` may have arrived, so it isn't repeated."""
    async with tenant(principal) as db:
        d = await db.get(MessageDelivery, delivery_id, with_for_update=True)
        if d is None:
            raise NotFoundError("That message doesn't exist.")
        if d.status not in ("failed", "skipped"):
            raise AppError("not_failed", "Only a message that wasn't sent can be retried.", 409)
        before, d.status, d.reason = d.status, "queued", None
        d.attempts = 0
        await enqueue(
            db,
            d.school_id,
            "message.deliver",
            {"delivery_id": str(d.id)},
            key=f"deliver:{d.id}:{uuid.uuid4().hex[:12]}",
        )
        audit(principal, db, "message.retried", "message_delivery", d.id, before=before)


# ---- each person's choices -----------------------------------------------------------------------

CONSENT = {
    "email": "The school may email me that there is something new in SchoolOS.",
    "sms": "The school may text me that there is something new in SchoolOS.",
    "whatsapp": "I agree that {school} sends me WhatsApp messages saying that there is something "
    "new in SchoolOS. I can stop them here at any time.",
}


async def _preferences(db: AsyncSession, p: Principal) -> list[ChannelPreference]:
    assert p.membership is not None
    s = await outbound.settings_row(db, p.school_id)
    user = await db.get(User, p.user_id)
    assert user is not None
    me = academics.member_id(p)
    prefs = {
        x.channel: x
        for x in (
            await db.execute(select(ContactPreference).where(ContactPreference.membership_id == me))
        ).scalars()
    }
    role = p.membership.role
    guardian = await outbound.is_guardian(db, me)
    out = []
    for c in outbound.CHANNELS:
        if c != "email" and role != "parent":
            continue
        pref = prefs.get(c)
        why = outbound.permission(c, role, user, pref, guardian=guardian)
        out.append(
            ChannelPreference.model_validate(
                {
                    "channel": c,
                    "address_hint": outbound.address_hint(c, user),
                    "offered": bool(outbound.enabled_channels(s, [c]))
                    and why not in ("no_address", "not_a_verified_guardian"),
                    "allowed": pref.allowed if pref else c != "whatsapp",
                    "needs_confirmation": why == "address_not_confirmed",
                    "blocked": bool(pref and pref.blocked_reason),
                    "consent_text": CONSENT[c].format(school=p.membership.school_name),
                }
            )
        )
    return out


async def _save_preference(db: AsyncSession, p: Principal, channel: str, **values: Any) -> None:
    values |= {
        "changed_by": p.user_id,
        "changed_at": datetime.now(UTC),
        "notice_version": outbound.CONSENT_VERSION,
    }
    await db.execute(
        insert(ContactPreference)
        .values(
            id=uuid.uuid4(),
            school_id=p.school_id,
            membership_id=academics.member_id(p),
            channel=channel,
            **{"allowed": True, **values},
        )
        .on_conflict_do_update(constraint="uq_contact_preferences_once", set_=values)
    )
    db.expire_all()


@router.get("/me/contact-preferences", response_model=list[ChannelPreference])
async def my_preferences(
    principal: Principal = Depends(require()),
) -> list[ChannelPreference]:
    async with tenant(principal) as db:
        return await _preferences(db, principal)


@router.put("/me/contact-preferences", response_model=list[ChannelPreference])
async def save_preference(
    body: PreferenceInput, principal: Principal = Depends(require())
) -> list[ChannelPreference]:
    async with tenant(principal) as db:
        await _save_preference(db, principal, body.channel, allowed=body.allowed)
        audit(
            principal,
            db,
            "contact_preference.changed",
            "contact_preference",
            body.channel,
            allowed=body.allowed,
            notice_version=outbound.CONSENT_VERSION,
        )
        return await _preferences(db, principal)


def _code_key(p: Principal) -> str:
    return f"email-confirm:{academics.member_id(p)}"


@router.post("/me/contact-preferences/email/code", status_code=204)
async def send_email_code(principal: Principal = Depends(require())) -> None:
    """Families prove that the address the school has on file is theirs."""
    if not (await ratelimit.hit("email_code", str(principal.user_id), 5, 3600)).allowed:
        raise AppError("rate_limited", "Too many codes. Try again later.", 429)
    async with tenant(principal) as db:
        user = await db.get(User, principal.user_id)
        address = user.email if user else None
    if not address:
        raise AppError("no_email", "The school has no email address for you.", 409)
    code = f"{secrets.randbelow(1_000_000):06d}"
    secret = keyed_hash("email-code", f"{outbound.email_fingerprint(address)}:{code}")
    redis = get_redis()
    pipe = redis.pipeline()
    pipe.delete(_code_key(principal))
    pipe.hset(_code_key(principal), mapping={"code": secret, "tries": 0})
    pipe.expire(_code_key(principal), 600)
    await pipe.execute()
    sent = await deliver(
        address,
        "Confirm your email address for SchoolOS",
        f"Your code is {code}. It is valid for 10 minutes.\n\n"
        "If you didn't ask for it, ignore this email.",
    )
    if not sent.accepted:
        raise AppError("email_unavailable", "The email couldn't be sent. Try again later.", 503)


@router.post("/me/contact-preferences/email/confirm", response_model=list[ChannelPreference])
async def confirm_email(
    body: ConfirmEmail, principal: Principal = Depends(require())
) -> list[ChannelPreference]:
    redis, key = get_redis(), _code_key(principal)
    wrong = AppError("wrong_code", "That code isn't right or has expired.", 422)
    stored = await redis.hget(key, "code")
    if stored is None:
        raise wrong
    if await redis.hincrby(key, "tries", 1) > 5:
        await redis.delete(key)
        raise wrong
    async with tenant(principal) as db:
        user = await db.get(User, principal.user_id)
        assert user is not None
        mark = outbound.email_fingerprint(user.email or "")
        if not constant_time_equals(str(stored), keyed_hash("email-code", f"{mark}:{body.code}")):
            raise wrong
        await redis.delete(key)
        await _save_preference(
            db,
            principal,
            "email",
            allowed=True,
            verified_for=mark,
            blocked_reason=None,
            blocked_at=None,
        )
        audit(principal, db, "contact_email.confirmed", "contact_preference", "email")
        return await _preferences(db, principal)


# ---- provider reports ---------------------------------------------------------------------------
# Public addresses. Each checks the provider's proof before reading anything from the body.

webhooks = APIRouter(prefix="/webhooks/messaging", tags=["webhooks"])


async def _body(request: Request, name: str) -> bytes:
    if not (await ratelimit.hit(f"webhook_{name}", "all", 6000, 60)).allowed:
        raise AppError("rate_limited", "Too many requests.", 429)
    raw = await request.body()
    if len(raw) > 1_048_576:
        raise AppError("too_large", "Too large.", 413)
    return raw


def _json(raw: bytes) -> Any:
    try:
        return json.loads(raw)
    except ValueError as exc:
        raise AppError("bad_request", "Not JSON.", 400) from exc


_MSG91 = {"0": "sent", "1": "delivered", "2": "failed", "9": "failed", "16": "failed"}
_MSG91 |= {"17": "failed", "20": "failed", "25": "failed"}


@webhooks.post("/msg91")
async def msg91_report(request: Request) -> dict[str, str]:
    """MSG91 doesn't sign its reports. It sends a header we choose, so the secret is in there."""
    secret = get_settings().msg91_webhook_secret
    given = request.headers.get("x-schoolos-webhook", "")
    if secret is None or not constant_time_equals(given, secret.get_secret_value()):
        raise Unauthenticated
    data = _json(await _body(request, "msg91"))
    for item in data if isinstance(data, list) else [data]:
        if not isinstance(item, dict):
            continue
        status = _MSG91.get(str(item.get("status")))
        if status:
            await outbound.report(
                str(item.get("CRQID") or ""), status, f"provider_{item.get('status')}"
            )
    return {"status": "ok"}


@webhooks.get("/whatsapp", response_class=PlainTextResponse)
async def whatsapp_verify(request: Request) -> str:
    q, token = request.query_params, get_settings().whatsapp_verify_token
    if (
        token is None
        or q.get("hub.mode") != "subscribe"
        or not constant_time_equals(q.get("hub.verify_token", ""), token.get_secret_value())
    ):
        raise Unauthenticated
    return q.get("hub.challenge", "")[:200]


@webhooks.post("/whatsapp")
async def whatsapp_report(request: Request) -> dict[str, str]:
    raw, secret = await _body(request, "whatsapp"), get_settings().whatsapp_app_secret
    if secret is None or not whatsapp.verify_signature(
        raw, request.headers.get("x-hub-signature-256", ""), secret.get_secret_value()
    ):
        raise Unauthenticated
    data = _json(raw)
    for entry in data.get("entry", []):
        for change in entry.get("changes", []):
            for s in change.get("value", {}).get("statuses", []):
                errors = s.get("errors") or [{}]
                code = errors[0].get("code")
                if s.get("status") in ("sent", "delivered", "read", "failed"):
                    await outbound.report(
                        str(s.get("biz_opaque_callback_data") or ""),
                        s["status"],
                        f"provider_{code}" if code else None,
                    )
    return {"status": "ok"}


@webhooks.post("/ses")
async def ses_report(request: Request) -> dict[str, str]:
    """SES events, delivered and signed by Amazon SNS."""
    message = _json(await _body(request, "ses"))
    if not isinstance(message, dict) or not await ses.verify_sns(
        message, get_settings().ses_sns_topic_arn
    ):
        raise Unauthenticated
    if message.get("Type") == "SubscriptionConfirmation":
        # Confirmed by an operator who sees this line, not automatically.
        log.warning("sns_subscription_waiting", extra={"ctx": {"topic": message["TopicArn"]}})
        return {"status": "confirm_manually"}
    event = _json(str(message.get("Message", "")).encode())
    tags = event.get("mail", {}).get("tags", {})
    correlation = f"{(tags.get('school') or [''])[0]}.{(tags.get('delivery') or [''])[0]}"
    kind = event.get("eventType")
    if kind == "Delivery":
        await outbound.report(correlation, "delivered")
    elif kind == "Bounce":
        permanent = event.get("bounce", {}).get("bounceType") == "Permanent"
        await outbound.report(
            correlation,
            "bounced",
            "permanent" if permanent else "temporary",
            block="bounced" if permanent else None,
        )
    elif kind == "Complaint":
        await outbound.report(correlation, "delivered", block="complaint")
    return {"status": "ok"}
