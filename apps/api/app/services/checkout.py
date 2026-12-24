"""Online payments: opening a checkout, and turning what the provider says into ledger entries.
docs/finance/GATEWAY_INTEGRATION.md and WEBHOOK_SECURITY.md.

There is one way to a confirmed payment: `apply_state`, called with a verified webhook or with the
provider's own answer to `fetch_order`. It is safe to call any number of times, in any order and
at the same moment from several places. The browser that comes back from the provider only ever
asks "what is the status?".
"""

import hashlib
import json
import logging
import uuid
from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any, Literal

from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.errors import AppError
from app.core.security import decrypt_secret, encrypt_secret
from app.db.session import scoped_session
from app.integrations.payments import factory
from app.integrations.payments.base import (
    Credentials,
    OrderRequest,
    OrderState,
    PaymentProvider,
    PaymentProviderError,
    RefundState,
)
from app.models import (
    FeePayment,
    FeeRefund,
    PaymentEvent,
    PaymentGatewayAccount,
    PaymentOrder,
)
from app.schemas.finance import AllocationInput, GatewayCheck
from app.services import ledger, ops
from app.services.audit import Actor, record_tenant
from app.services.jobs import enqueue, handler
from app.services.ledger import By

log = logging.getLogger("schoolos.payments")
Outcome = Literal["applied", "already", "ignored", "review"]
GATEWAY = By(source="gateway")
CHECKOUT_MINUTES = 20  # Razorpay needs at least 15
LIVE = ("created", "open")


# ---- accounts --------------------------------------------------------------------------------


def seal(account_id: uuid.UUID, name: str, value: str) -> str:
    """Bound to its account and purpose, so a stored value can't be moved to another row."""
    return encrypt_secret(value, f"gateway:{account_id}:{name}")


def provider_for(a: PaymentGatewayAccount) -> PaymentProvider:
    if not factory.allowed(a.provider, a.mode):
        raise AppError("gateway_not_allowed", "This payment account can't be used here.", 409)

    def opened(value: str | None, name: str) -> str:
        return decrypt_secret(value, f"gateway:{a.id}:{name}") if value else ""

    return factory.build(
        a.provider,
        Credentials(
            a.key_id,
            opened(a.key_secret_encrypted, "key"),
            (
                opened(a.webhook_secret_encrypted, "webhook"),
                opened(a.previous_webhook_secret_encrypted, "webhook"),
            ),
        ),
    )


def webhook_path(a: PaymentGatewayAccount) -> str:
    return f"/api/v1/webhooks/payments/{a.school_id}/{a.id}"


async def active_account(db: AsyncSession) -> PaymentGatewayAccount | None:
    a = (
        await db.execute(
            select(PaymentGatewayAccount).where(PaymentGatewayAccount.status == "active")
        )
    ).scalar_one_or_none()
    return a if a and factory.allowed(a.provider, a.mode) else None


# ---- opening a checkout ------------------------------------------------------------------------


async def open_order(db: AsyncSession, student_id: uuid.UUID) -> PaymentOrder | None:
    return (
        await db.execute(
            select(PaymentOrder)
            .where(
                PaymentOrder.student_id == student_id,
                PaymentOrder.status.in_(LIVE),
                PaymentOrder.expires_at > datetime.now(UTC),
            )
            .order_by(PaymentOrder.created_at.desc())
            .limit(1)
        )
    ).scalar_one_or_none()


async def prepare(
    db: AsyncSession,
    *,
    school_id: uuid.UUID,
    member_id: uuid.UUID,
    student_id: uuid.UUID,
    wanted: list[AllocationInput],
    client: str,
    key: str,
) -> tuple[PaymentOrder, bool]:
    """The order for this request, and whether it is new. Amounts are checked here against the
    ledger: the client only says which dues to pay and how much of each."""
    s = await ledger.settings_row(db, school_id)
    account = await active_account(db)
    if account is None:
        raise AppError("online_payments_off", "This school doesn't take online payments yet.", 409)
    await ledger.lock_accounts(db, school_id, [student_id])
    plan = [{"invoice_id": str(a.invoice_id), "amount_minor": a.amount_minor} for a in wanted]
    same = (
        await db.execute(
            select(PaymentOrder).where(
                PaymentOrder.created_by_membership_id == member_id,
                PaymentOrder.idempotency_key == key,
            )
        )
    ).scalar_one_or_none()
    if same is not None:
        if same.student_id != student_id or same.allocations != plan:
            raise AppError("key_reused", "This request was already used for something else.", 409)
        return same, False
    running = await open_order(db, student_id)
    if running is not None:
        if running.allocations == plan and running.created_by_membership_id == member_id:
            return running, False
        raise AppError(
            "checkout_open",
            "Another online payment for this student is still open. Finish it, or wait until it "
            "runs out, so that nothing is paid twice.",
            409,
        )
    dues = {i.id: n for i, n in await ledger.open_invoices(db, student_id)}
    for a in wanted:
        left = dues.get(a.invoice_id)
        if left is None:
            raise AppError("nothing_due", "One of these invoices has nothing left to pay.", 409)
        if a.amount_minor > left:
            raise AppError("amount_too_high", "This is more than what is due.", 409)
        if a.amount_minor < left and not s.allow_partial_online:
            raise AppError("partial_not_allowed", "This school takes full payments online.", 409)
    total = sum(a.amount_minor for a in wanted)
    if total < s.min_online_minor:
        raise AppError("amount_too_low", "This is below the smallest online payment.", 409)
    order = PaymentOrder(
        school_id=school_id,
        student_id=student_id,
        account_id=account.id,
        amount_minor=total,
        currency=s.currency,
        allocations=plan,
        client=client,
        idempotency_key=key,
        expires_at=datetime.now(UTC) + timedelta(minutes=CHECKOUT_MINUTES),
        created_by_membership_id=member_id,
    )
    db.add(order)
    await db.flush()
    # If every webhook is lost, this still finds out what happened.
    await check_later(db, order, order.expires_at + timedelta(minutes=2), "expiry")
    return order, True


async def check_later(db: AsyncSession, o: PaymentOrder, when: datetime, why: str) -> None:
    await enqueue(
        db,
        o.school_id,
        "payment.check",
        {"order_id": str(o.id)},
        key=f"payment.check:{o.id}:{why}",
        run_at=when,
    )


async def send(school_id: uuid.UUID, order_id: uuid.UUID) -> None:
    """Creates the order at the provider. Runs between two transactions, so no lock is held while
    waiting. If the answer is lost nobody ever sees a link, so nothing can be paid on it."""
    async with scoped_session(school_id=school_id) as db:
        o = await db.get(PaymentOrder, order_id)
        assert o is not None
        account = await db.get(PaymentGatewayAccount, o.account_id)
        assert account is not None
        provider = provider_for(account)
        base = get_settings().web_app_url
        request = OrderRequest(
            reference=o.id.hex,
            amount_minor=o.amount_minor,
            currency=o.currency,
            description="School fees",
            expires_at=o.expires_at,
            return_url=f"{base}/pay/return?order={o.id}&client={o.client}",
            webhook_path=webhook_path(account),
        )
    created, failure = None, None
    try:
        created = await provider.create_order(request)
    except PaymentProviderError as exc:
        failure = exc.code
    async with scoped_session(school_id=school_id) as db:
        o = await db.get(PaymentOrder, order_id, with_for_update=True)
        assert o is not None
        if o.status != "created":
            return
        if created:
            o.status, o.provider_order_id = "open", created.provider_order_id
            o.checkout_url = created.checkout_url
        else:
            o.status, o.failure_code = "failed", failure


# ---- what the provider says --------------------------------------------------------------------


async def apply_state(
    db: AsyncSession, order_id: uuid.UUID, state: OrderState, *, accept_amount: bool = False
) -> Outcome:
    """`accept_amount`: an approver looked at a payment that differs from its order."""
    found = await db.get(PaymentOrder, order_id)
    assert found is not None
    await ledger.lock_accounts(db, found.school_id, [found.student_id])
    o = await db.get(PaymentOrder, order_id, with_for_update=True, populate_existing=True)
    assert o is not None
    account = await db.get(PaymentGatewayAccount, o.account_id)
    assert account is not None
    if state.reference and state.reference != o.id.hex:
        return await _review(db, o, "reference_mismatch")
    s = await ledger.settings_row(db, o.school_id)
    outcome: Outcome = "ignored"
    for pay in state.payments:
        known = await db.execute(
            select(FeePayment.id).where(
                FeePayment.provider == account.provider,
                FeePayment.provider_payment_id == pay.payment_id,
            )
        )
        if known.scalar_one_or_none():
            outcome = "already" if outcome == "ignored" else outcome
            continue
        if pay.currency != o.currency or pay.amount_minor <= 0:
            return await _review(db, o, "currency_mismatch")
        if pay.amount_minor != o.amount_minor and not accept_amount:
            return await _review(db, o, "amount_mismatch")
        p = FeePayment(
            school_id=o.school_id,
            student_id=o.student_id,
            amount_minor=pay.amount_minor,
            currency=o.currency,
            method="gateway",
            method_label=ledger.METHOD_LABELS["gateway"],
            source="gateway",
            received_on=await ops.school_today(db, o.school_id),
            reference=pay.payment_id[:80],
            planned=o.allocations,
            idempotency_key=f"{account.provider}:{pay.payment_id}"[:80],
            request_hash="",
            order_id=o.id,
            provider=account.provider,
            provider_payment_id=pay.payment_id[:80],
        )
        ledger.confirm(p, p.received_on, GATEWAY)
        db.add(p)
        await ledger.complete_payment(db, s, p, GATEWAY, test_mode=account.mode == "test")
        # Money that arrives after our clock ran out is still money.
        o.status, o.failure_code, outcome = "paid", None, "applied"
        _audit(db, o, "payment.confirmed_by_provider", {"amount_minor": p.amount_minor})
    if state.status == "paid" and not state.payments and o.status != "paid":
        # The event names no payment: ask the provider instead of guessing.
        await check_later(db, o, datetime.now(UTC), "details")
    if state.status in ("failed", "expired") and o.status in LIVE:
        o.status, o.failure_code, outcome = state.status, f"provider_{state.status}", "applied"
        if state.status == "failed":
            await enqueue(
                db,
                o.school_id,
                "fee.notice",
                {"event": "checkout_failed", "id": str(o.id)},
                key=f"fee.checkout_failed:{o.id}",
            )
    return outcome


async def _review(db: AsyncSession, o: PaymentOrder, why: str) -> Outcome:
    if o.status != "paid":
        o.status, o.failure_code = "review", why
    _audit(db, o, "payment.needs_review", {"reason": why}, "failure")
    log.error("payment_needs_review", extra={"ctx": {"order_id": str(o.id), "reason": why}})
    return "review"


def _audit(
    db: AsyncSession,
    o: PaymentOrder,
    action: str,
    metadata: dict[str, Any],
    outcome: Literal["success", "failure"] = "success",
) -> None:
    record_tenant(
        db,
        school_id=o.school_id,
        actor=Actor(user_id=None, role="payment_provider"),
        action=action,
        entity_type="payment_order",
        entity_id=o.id,
        outcome=outcome,
        metadata=metadata,
    )


async def refresh(
    school_id: uuid.UUID, order_id: uuid.UUID, *, force: bool = False, accept_amount: bool = False
) -> Outcome:
    """Asks the provider about an order and applies the answer. Raises PaymentProviderError."""
    now = datetime.now(UTC)
    async with scoped_session(school_id=school_id) as db:
        o = await db.get(PaymentOrder, order_id, with_for_update=True)
        if o is None:
            return "ignored"
        if o.provider_order_id is None:
            if o.status == "created" and o.expires_at < now:
                o.status, o.failure_code = "failed", "not_opened"
            return "ignored"
        if not force and (
            o.status not in LIVE
            or (o.last_checked_at and now - o.last_checked_at < timedelta(seconds=4))
        ):
            return "ignored"
        o.last_checked_at = now
        account = await db.get(PaymentGatewayAccount, o.account_id)
        assert account is not None
        provider, remote_id = provider_for(account), o.provider_order_id
    state = await provider.fetch_order(remote_id)
    async with scoped_session(school_id=school_id) as db:
        return await apply_state(db, order_id, state, accept_amount=accept_amount)


@handler("payment.check")
async def _check(db: AsyncSession, school_id: uuid.UUID, payload: dict[str, Any]) -> None:
    order_id = uuid.UUID(payload["order_id"])
    await refresh(school_id, order_id, force=True)
    # Still open at the provider after it should have run out: close it here. A payment that
    # turns up later is accepted anyway (see apply_state).
    o = await db.get(PaymentOrder, order_id, with_for_update=True)
    if o and o.status in LIVE and o.expires_at < datetime.now(UTC):
        o.status, o.failure_code = "expired", "not_paid_in_time"


# ---- webhooks ----------------------------------------------------------------------------------


class WebhookRefused(AppError):
    """Says nothing about which part was wrong."""

    def __init__(self) -> None:
        super().__init__("webhook_refused", "Not accepted.", 401)


async def receive_webhook(
    school_id: uuid.UUID, account_id: uuid.UUID, body: bytes, headers: Mapping[str, str]
) -> str:
    """The signature is checked before anything is read from the body. The event and its effects
    are one transaction: if anything fails, nothing is kept and the provider tries again."""
    async with scoped_session(school_id=school_id) as db:
        account = await db.get(PaymentGatewayAccount, account_id)
        if account is None or not factory.allowed(account.provider, account.mode):
            raise WebhookRefused
        provider = provider_for(account)
        if not provider.verify(body, headers):
            log.warning("webhook_refused", extra={"ctx": {"account_id": str(account_id)}})
            raise WebhookRefused
        try:
            event = provider.parse(body, headers)
        except (ValueError, KeyError, TypeError, AttributeError, PaymentProviderError) as exc:
            raise AppError("webhook_unreadable", "Not understood.", 400) from exc
        account.last_webhook_at = datetime.now(UTC)
        row = (
            await db.execute(
                insert(PaymentEvent)
                .values(
                    id=uuid.uuid4(),
                    school_id=school_id,
                    account_id=account.id,
                    provider_event_id=event.event_id,
                    event_type=event.event_type,
                    body_sha256=hashlib.sha256(body).hexdigest(),
                    facts=json.loads(json.dumps(event.facts())),
                    outcome="received",
                    deliveries=1,
                )
                .on_conflict_do_update(
                    constraint="uq_payment_events_once",
                    set_={"deliveries": PaymentEvent.deliveries + 1, "updated_at": func.now()},
                )
                .returning(PaymentEvent.id, PaymentEvent.deliveries)
            )
        ).one()
        if row.deliveries > 1:
            return "duplicate"
        outcome: Outcome = "ignored"
        if event.order and event.provider_order_id:
            order_id = (
                await db.execute(
                    select(PaymentOrder.id).where(
                        PaymentOrder.account_id == account.id,
                        PaymentOrder.provider_order_id == event.provider_order_id,
                    )
                )
            ).scalar_one_or_none()
            if order_id:
                outcome = await apply_state(db, order_id, event.order)
        elif event.refund:
            outcome = await apply_refund(db, event.refund, account)
        stored = await db.get(PaymentEvent, row.id)
        assert stored is not None
        stored.outcome, stored.processed_at = outcome, datetime.now(UTC)
        return outcome


# ---- refunds through the provider ----------------------------------------------------------------


async def apply_refund(
    db: AsyncSession, state: RefundState, account: PaymentGatewayAccount
) -> Outcome:
    """Finds our refund by the provider's id or by our reference, and only believes the event if
    the payment and the amount are the ones we asked for."""
    stmt = select(FeeRefund).where(FeeRefund.provider_refund_id == state.refund_id)
    r = (await db.execute(stmt)).scalar_one_or_none()
    if r is None and state.reference:
        try:
            r = await db.get(FeeRefund, uuid.UUID(state.reference))
        except ValueError:
            r = None
    if r is None:
        return "ignored"  # made in the provider's dashboard: shown by the reconciliation
    await ledger.lock_accounts(db, r.school_id, [r.student_id])
    await db.refresh(r, with_for_update=True)
    p = await db.get(FeePayment, r.payment_id)
    assert p is not None
    if p.provider_payment_id != state.payment_id or r.amount_minor != state.amount_minor:
        return "review"
    if r.status != "processing":
        return "already"
    r.provider_refund_id = state.refund_id
    if state.status == "processed":
        s = await ledger.settings_row(db, r.school_id)
        await ledger.complete_refund(db, s, r, GATEWAY, test_mode=account.mode == "test")
        return "applied"
    if state.status == "failed":
        r.status, r.failure_code = "failed", "provider_failed"
        return "applied"
    return "ignored"


async def check_refund_later(db: AsyncSession, r: FeeRefund, when: datetime, why: str) -> None:
    await enqueue(
        db,
        r.school_id,
        "payment.refund.check",
        {"refund_id": str(r.id)},
        key=f"payment.refund.check:{r.id}:{why}",
        run_at=when,
    )


async def send_refund_later(db: AsyncSession, r: FeeRefund) -> None:
    await enqueue(
        db,
        r.school_id,
        "payment.refund",
        {"refund_id": str(r.id)},
        key=f"payment.refund:{r.id}",
    )


@handler("payment.refund")
async def _refund(_: AsyncSession, school_id: uuid.UUID, payload: dict[str, Any]) -> None:
    """Repeating it is safe: the provider gets our refund id as its idempotency key.
    Runs the external HTTP call between two short transactions so no DB lock is held."""
    refund_id = uuid.UUID(payload["refund_id"])
    async with scoped_session(school_id=school_id) as db:
        r = await db.get(FeeRefund, refund_id)
        if r is None or r.status != "processing" or r.provider_refund_id:
            return
        p = await db.get(FeePayment, r.payment_id)
        assert p is not None and p.order_id is not None and p.provider_payment_id is not None
        o = await db.get(PaymentOrder, p.order_id)
        assert o is not None
        account = await db.get(PaymentGatewayAccount, o.account_id)
        assert account is not None
        provider = provider_for(account)
        account_id, payment_ref, amount, reference = (
            account.id,
            p.provider_payment_id,
            r.amount_minor,
            r.id.hex,
        )
    try:
        state = await provider.refund(payment_ref, amount, reference=reference)
    except PaymentProviderError as exc:
        if exc.code != "rejected":
            raise  # tried again later; after the last attempt it stays visible as a failed job
        async with scoped_session(school_id=school_id) as db:
            r = await db.get(FeeRefund, refund_id, with_for_update=True)
            if r is not None and r.status == "processing":
                r.status, r.failure_code = "failed", "provider_rejected"
        return
    async with scoped_session(school_id=school_id) as db:
        account = await db.get(PaymentGatewayAccount, account_id)
        assert account is not None
        outcome = await apply_refund(db, state, account)
        if outcome == "review":
            raise RuntimeError("the provider refunded something else")
        if state.status == "pending":
            r = await db.get(FeeRefund, refund_id)
            if r is not None and r.status == "processing":
                await check_refund_later(db, r, datetime.now(UTC) + timedelta(minutes=5), "pending")


async def refresh_refund(school_id: uuid.UUID, refund_id: uuid.UUID) -> Outcome:
    """Asks the provider about a processing refund and applies the answer."""
    async with scoped_session(school_id=school_id) as db:
        r = await db.get(FeeRefund, refund_id)
        if r is None or r.status != "processing" or not r.provider_refund_id:
            return "ignored"
        p = await db.get(FeePayment, r.payment_id)
        assert p is not None and p.order_id is not None and p.provider_payment_id is not None
        o = await db.get(PaymentOrder, p.order_id)
        assert o is not None
        account = await db.get(PaymentGatewayAccount, o.account_id)
        assert account is not None
        provider = provider_for(account)
        account_id, payment_ref, remote_refund_id = (
            account.id,
            p.provider_payment_id,
            r.provider_refund_id,
        )
    state = await provider.fetch_refund(payment_ref, remote_refund_id)
    async with scoped_session(school_id=school_id) as db:
        account = await db.get(PaymentGatewayAccount, account_id)
        assert account is not None
        return await apply_refund(db, state, account)


@handler("payment.refund.check")
async def _check_refund(_: AsyncSession, school_id: uuid.UUID, payload: dict[str, Any]) -> None:
    await refresh_refund(school_id, uuid.UUID(payload["refund_id"]))


# ---- comparing with the provider -----------------------------------------------------------------


async def compare(school_id: uuid.UUID, days: int = 14, limit: int = 60) -> GatewayCheck:
    """Recent orders and processing refunds against the provider's records. Finds payments and
    refunds whose webhook never came."""
    cutoff = datetime.now(UTC) - timedelta(days=days)
    async with scoped_session(school_id=school_id) as db:
        rows = list(
            (
                await db.execute(
                    select(PaymentOrder)
                    .where(
                        PaymentOrder.provider_order_id.is_not(None),
                        PaymentOrder.created_at > cutoff,
                    )
                    # What isn't settled matters most.
                    .order_by(PaymentOrder.status == "paid", PaymentOrder.created_at.desc())
                    .limit(limit)
                )
            ).scalars()
        )
        pending_refunds = list(
            (
                await db.execute(
                    select(FeeRefund)
                    .where(
                        FeeRefund.status == "processing",
                        FeeRefund.provider_refund_id.is_not(None),
                        FeeRefund.created_at > cutoff,
                    )
                    .order_by(FeeRefund.created_at.desc())
                    .limit(limit)
                )
            ).scalars()
        )
    out = GatewayCheck(checked=0, confirmed_now=0, closed_now=0, unreachable=0, problems=[])
    for o in rows:
        before = o.status
        try:
            outcome = await refresh(school_id, o.id, force=True)
        except PaymentProviderError as exc:
            out.unreachable += 1
            if exc.code in ("auth_failed", "rejected"):
                out.problems.append(f"{o.provider_order_id}: the provider refused ({exc.code}).")
            continue
        except AppError as exc:
            out.unreachable += 1
            out.problems.append(f"{o.provider_order_id}: {exc.message}")
            continue
        out.checked += 1
        async with scoped_session(school_id=school_id) as db:
            after = await db.get(PaymentOrder, o.id)
            assert after is not None
            if outcome == "review" or after.status == "review":
                out.problems.append(f"{o.provider_order_id}: differs from our record.")
            elif before == "paid" and outcome == "ignored":
                out.problems.append(f"{o.provider_order_id}: the provider shows no payment.")
            elif after.status == "paid" and before != "paid":
                out.confirmed_now += 1
            elif after.status != before:
                out.closed_now += 1
    for r in pending_refunds:
        try:
            outcome = await refresh_refund(school_id, r.id)
        except PaymentProviderError as exc:
            out.unreachable += 1
            if exc.code in ("auth_failed", "rejected"):
                out.problems.append(f"{r.provider_refund_id}: the provider refused ({exc.code}).")
            continue
        except AppError as exc:
            out.unreachable += 1
            out.problems.append(f"{r.provider_refund_id}: {exc.message}")
            continue
        out.checked += 1
        async with scoped_session(school_id=school_id) as db:
            after_r = await db.get(FeeRefund, r.id)
            assert after_r is not None
            if outcome == "review":
                out.problems.append(f"{r.provider_refund_id}: refund differs from our record.")
            elif after_r.status != "processing":
                out.closed_now += 1
    return out
