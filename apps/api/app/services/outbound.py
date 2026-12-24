"""Messages outside the app: email, SMS and WhatsApp. docs/communication/ARCHITECTURE.md.

An event and its in-app notice exist whether or not anything is delivered. This module only tries
to point people to it. Every attempt is a `message_deliveries` row with its own outcome, and no
outcome ever changes the event (or a payment) it is about.

Privacy: a message says which school has something new and where to sign in. It never contains an
amount, a mark, a name, a class or a phone number: `TEMPLATES` allows no such variable.

Not sending twice matters more than sending at all: a row is marked `sending` and committed
before the provider is called. If the process dies there, it becomes `unknown`, not a second SMS.
"""

import logging
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import exists, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core import ratelimit
from app.core.config import get_settings
from app.core.security import keyed_hash, mask_email, mask_phone
from app.db.session import scoped_session
from app.integrations import email, whatsapp
from app.integrations.sms import SmsMessage, get_sms_provider
from app.models import (
    CommunicationSettings,
    ContactPreference,
    GuardianLink,
    Membership,
    MessageDelivery,
    School,
    User,
)
from app.services import ops
from app.services.jobs import enqueue, handler

log = logging.getLogger("schoolos.outbound")
CHANNELS = ("email", "sms", "whatsapp")
CONSENT_VERSION = "2026-12"
MAX_ATTEMPTS = 5
PERSON_DAILY_LIMIT = 10  # per channel
STAFF = ("school_admin", "accountant", "teacher")


@dataclass(frozen=True)
class Template:
    """Changing a text means a new version, because SMS and WhatsApp texts are approved word for
    word (DLT, Meta). Operators map the key to the approved template id."""

    version: int
    purpose: str
    text: str
    variables: tuple[str, ...] = ("school",)


TEMPLATES: dict[str, Template] = {
    "fee_invoice": Template(
        1, "A new fee invoice", "{school}: a new fee invoice is ready. Sign in to SchoolOS."
    ),
    "fee_reminder": Template(
        1, "A fee reminder", "{school}: a fee payment needs your attention. Sign in to SchoolOS."
    ),
    "payment_update": Template(
        1,
        "A payment or refund was recorded",
        "{school}: there is an update on a fee payment. Sign in to SchoolOS.",
    ),
    "announcement": Template(
        1, "An announcement", "{school}: there is a new announcement. Sign in to SchoolOS."
    ),
    "academic_update": Template(
        1,
        "Assignments, exams and report cards",
        "{school}: there is a new academic update. Sign in to SchoolOS.",
    ),
    "school_message": Template(
        1, "A reply in a conversation", "{school}: you have a new message. Sign in to SchoolOS."
    ),
}
TEMPLATE_OF_KIND = {
    "fee_invoice": "fee_invoice",
    "fee_reminder": "fee_reminder",
    "installment_upcoming": "fee_reminder",
    "payment_received": "payment_update",
    "payment_failed": "payment_update",
    "refund_processed": "payment_update",
    "message": "school_message",
    "announcement": "announcement",
    "announcement_expiring": "announcement",
    "assignment": "academic_update",
    "assignment_due": "academic_update",
    "exam_schedule": "academic_update",
    "exam_reminder": "academic_update",
    "results": "academic_update",
    "report_card": "academic_update",
}


async def settings_row(db: AsyncSession, school_id: uuid.UUID) -> CommunicationSettings:
    await db.execute(
        insert(CommunicationSettings).values(school_id=school_id).on_conflict_do_nothing()
    )
    return (
        await db.execute(
            select(CommunicationSettings).where(CommunicationSettings.school_id == school_id)
        )
    ).scalar_one()


def provider_state(channel: str) -> tuple[str, bool, bool]:
    """(provider, configured, sends for real)"""
    s = get_settings()
    provider = {
        "email": s.email_provider,
        "sms": s.sms_provider,
        "whatsapp": s.whatsapp_provider,
    }[channel]
    return provider, provider != "disabled", provider not in ("development", "disabled")


def template_ready(channel: str, key: str) -> bool:
    """Approved and mapped. Development needs no approval, because nothing leaves the machine."""
    s = get_settings()
    if channel == "sms" and s.sms_provider == "msg91":
        return key in s.msg91_templates
    if channel == "whatsapp" and s.whatsapp_provider == "cloud":
        return key in s.whatsapp_templates
    return True


def enabled_channels(s: CommunicationSettings, wanted: Iterable[str]) -> list[str]:
    return [
        c for c in CHANNELS if c in wanted and getattr(s, f"{c}_enabled") and provider_state(c)[1]
    ]


# ---- queueing ------------------------------------------------------------------------------------


async def queue(
    db: AsyncSession,
    school_id: uuid.UUID,
    members: Iterable[uuid.UUID],
    *,
    kind: str,
    channels: Iterable[str],
    key: str,
    link: str,
) -> int:
    """In the caller's transaction: one delivery per person and channel, once per `key`."""
    template = TEMPLATE_OF_KIND.get(kind)
    people = sorted(set(members))
    if template is None or not people:
        return 0
    s = await settings_row(db, school_id)
    use = enabled_channels(s, channels)
    if not use:
        return 0
    quiet_end = await _after_quiet_hours(db, s)
    count = 0
    for channel in use:
        rows = (
            await db.execute(
                insert(MessageDelivery)
                .values(
                    [
                        {
                            "id": uuid.uuid4(),
                            "school_id": school_id,
                            "membership_id": m,
                            "kind": kind,
                            "channel": channel,
                            "template_key": template,
                            "template_version": TEMPLATES[template].version,
                            "dedupe_key": key[:160],
                            "link": link,
                        }
                        for m in people
                    ]
                )
                .on_conflict_do_nothing()
                .returning(MessageDelivery.id)
            )
        ).scalars()
        for delivery in rows:
            await enqueue(
                db,
                school_id,
                "message.deliver",
                {"delivery_id": str(delivery)},
                key=f"deliver:{delivery}",
                run_at=None if channel == "email" else quiet_end,
            )
            count += 1
    return count


async def _after_quiet_hours(db: AsyncSession, s: CommunicationSettings) -> datetime | None:
    """When a phone may ring again. None: now."""
    now = await ops.school_now(db, s.school_id)
    start, end, t = s.quiet_from, s.quiet_until, now.time()
    if start == end:
        return None
    quiet = start <= t < end if start < end else (t >= start or t < end)
    if not quiet:
        return None
    day = now.date() + timedelta(days=1 if t >= end else 0)
    return datetime.combine(day, end, now.tzinfo).astimezone(UTC)


# ---- may this person be written to? ------------------------------------------------------------


def email_fingerprint(address: str) -> str:
    return keyed_hash("confirmed-email", address.strip().lower())


def permission(
    channel: str, role: str, user: User, pref: ContactPreference | None, *, guardian: bool
) -> str | None:
    """None if allowed, otherwise the reason. Decided when the message goes out, not when it was
    queued, so a withdrawn consent or a revoked link counts at once."""
    if pref and not pref.allowed:
        return "opted_out"
    if pref and pref.blocked_reason:
        return "address_blocked"
    if channel == "email":
        if not user.email:
            return "no_address"
        # Staff opened their account from a link sent to this address. Families sign in by phone
        # or login id, so their address counts only after they confirmed it with a code.
        confirmed = pref is not None and pref.verified_for == email_fingerprint(user.email)
        return None if role in STAFF or confirmed else "address_not_confirmed"
    # Phones of verified guardians only, and only after a sign-in with a code sent to the phone.
    if role != "parent" or not guardian:
        return "not_a_verified_guardian"
    if not user.phone:
        return "no_address"
    if user.last_login_at is None:
        return "phone_not_confirmed"
    if channel == "whatsapp" and pref is None:
        return "no_consent"  # WhatsApp needs an explicit opt-in
    return None


async def is_guardian(db: AsyncSession, membership_id: uuid.UUID) -> bool:
    linked = await db.execute(
        select(
            exists().where(
                GuardianLink.parent_membership_id == membership_id,
                GuardianLink.status == "verified",
            )
        )
    )
    return bool(linked.scalar())


async def _recipient(db: AsyncSession, d: MessageDelivery) -> tuple[str | None, str | None]:
    """(address, reason not to send)"""
    row = (
        await db.execute(
            select(Membership, User, School.status)
            .join(User, User.id == Membership.user_id)
            .join(School, School.id == Membership.school_id)
            .where(Membership.id == d.membership_id)
        )
    ).one()
    member, user, school_status = row
    if member.status != "active" or user.status != "active" or school_status != "active":
        return None, "inactive"
    if not enabled_channels(await settings_row(db, d.school_id), [d.channel]):
        return None, "channel_off"
    if not template_ready(d.channel, d.template_key):
        return None, "template_missing"
    pref = (
        await db.execute(
            select(ContactPreference).where(
                ContactPreference.membership_id == member.id,
                ContactPreference.channel == d.channel,
            )
        )
    ).scalar_one_or_none()
    guardian = await is_guardian(db, member.id)
    if member.role == "parent" and not guardian:
        return None, "not_a_verified_guardian"
    reason = permission(d.channel, member.role, user, pref, guardian=guardian)
    return (None, reason) if reason else (user.email if d.channel == "email" else user.phone, None)


# ---- sending -------------------------------------------------------------------------------------


class NotDelivered(Exception):
    """Makes the job try again later."""


@dataclass(frozen=True)
class Attempt:
    accepted: bool
    provider: str
    message_id: str | None
    error: str | None
    retry: bool


@handler("message.deliver")
async def _deliver(_: AsyncSession, school_id: uuid.UUID, payload: dict[str, Any]) -> None:
    """Uses its own transactions: the row says `sending` before the provider hears of it."""
    delivery_id = uuid.UUID(payload["delivery_id"])
    async with scoped_session(school_id=school_id) as db:
        d = await db.get(MessageDelivery, delivery_id, with_for_update=True)
        if d is None or d.status not in ("queued", "sending"):
            return
        if d.status == "sending":
            d.status, d.reason = "unknown", "interrupted"
            return
        address, reason = await _recipient(db, d)
        if address is None:
            d.status, d.reason = "skipped", reason
            return
        limit = await ratelimit.hit(
            f"outbound_{d.channel}", str(d.membership_id), PERSON_DAILY_LIMIT, 86400
        )
        if not limit.allowed:
            d.status, d.reason = "skipped", "daily_limit"
            return
        d.status, d.attempts = "sending", d.attempts + 1
        attempts = d.attempts
        school = (await db.execute(select(School.name).where(School.id == school_id))).scalar_one()
        channel, key, link = d.channel, d.template_key, d.link
    result = await _send(channel, address, key, school, link, f"{school_id}.{delivery_id}")
    again = result.retry and attempts < MAX_ATTEMPTS
    async with scoped_session(school_id=school_id) as db:
        d = await db.get(MessageDelivery, delivery_id, with_for_update=True)
        assert d is not None
        d.provider, d.provider_message_id = result.provider, result.message_id
        if d.status == "sending":  # a very fast report may already say more
            d.status = "sent" if result.accepted else "queued" if again else "failed"
            if result.error == "uncertain":
                d.status = "unknown"
        d.reason = result.error
        if result.accepted:
            d.sent_at = datetime.now(UTC)
    if not result.accepted and result.retry:
        raise NotDelivered


async def _send(
    channel: str, to: str, key: str, school: str, link: str | None, correlation: str
) -> Attempt:
    text = TEMPLATES[key].text.format(school=school)
    if channel == "email":
        school_id, delivery_id = correlation.split(".")
        e = await email.deliver(
            to,
            f"{school}: {TEMPLATES[key].purpose.lower()}",
            f"{text}\n\n{get_settings().web_app_url}{link or '/app'}\n\n"
            "You can switch these emails off in SchoolOS under Account.",
            {"school": school_id, "delivery": delivery_id},
        )
        return Attempt(e.accepted, e.provider, e.message_id, e.error, e.safe_to_retry)
    if channel == "whatsapp":
        w = await whatsapp.send(
            whatsapp.WhatsAppMessage(to, key, {"school": school[:60]}, correlation)
        )
        return Attempt(w.accepted, w.provider, w.message_id, w.error, w.safe_to_retry)
    s = get_settings()
    for name, limit, window in (
        ("sms_notice_hour", s.sms_notice_hourly_budget, 3600),
        ("sms_notice_day", s.sms_notice_daily_budget, 86400),
    ):
        if not (await ratelimit.hit(name, "global", limit, window)).allowed:
            return Attempt(False, s.sms_provider, None, "budget_exhausted", False)
    r = await get_sms_provider().send(
        SmsMessage(
            to_e164=to,
            template_key=key,
            variables={"school": school[:30]},  # DLT allows 30 characters per variable
            correlation_id=correlation,
        )
    )
    # A provider that didn't answer may have sent it: never repeated.
    unsure = r.error_code == "provider_unavailable" and not r.safe_to_retry
    return Attempt(
        r.accepted,
        r.provider,
        r.provider_message_id,
        "uncertain" if unsure else r.error_code,
        r.safe_to_retry,
    )


# ---- what providers report ----------------------------------------------------------------------

_RANK = {"queued": 0, "sending": 0, "unknown": 0, "sent": 1, "failed": 2, "delivered": 2, "read": 3}


async def report(
    correlation: str, status: str, reason: str | None = None, *, block: str | None = None
) -> bool:
    """Reports come late, twice and out of order: a status only ever moves forward. `block`: the
    address doesn't work or its owner complained, so the channel stops for this person."""
    try:
        school_id, delivery_id = (uuid.UUID(x) for x in correlation.split("."))
    except ValueError:
        return False
    async with scoped_session(school_id=school_id) as db:
        d = await db.get(MessageDelivery, delivery_id, with_for_update=True)
        if d is None:
            return False
        if status == "bounced" or _RANK.get(status, 0) > _RANK.get(d.status, 9):
            d.status, d.reason = status, reason[:40] if reason else None
            if status in ("delivered", "read"):
                d.delivered_at = d.delivered_at or datetime.now(UTC)
        if block:
            now = datetime.now(UTC)
            await db.execute(
                insert(ContactPreference)
                .values(
                    id=uuid.uuid4(),
                    school_id=school_id,
                    membership_id=d.membership_id,
                    channel=d.channel,
                    allowed=True,
                    notice_version=CONSENT_VERSION,
                    blocked_reason=block[:30],
                    blocked_at=now,
                )
                .on_conflict_do_update(
                    constraint="uq_contact_preferences_once",
                    set_={"blocked_reason": block[:30], "blocked_at": now},
                )
            )
    return True


def address_hint(channel: str, user: User) -> str | None:
    if channel == "email":
        return mask_email(user.email) if user.email else None
    return mask_phone(user.phone) if user.phone else None
