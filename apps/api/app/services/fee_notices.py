"""Tells families about invoices, payments and refunds. Only verified guardians, worked out when
the job runs. Runs after the transaction it reports on and can't change it."""

import uuid
from datetime import date
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import FeeInvoice, FeePayment, FeeReceipt, FeeRefund, Membership, PaymentOrder
from app.services import ledger, notices, ops
from app.services.jobs import handler
from app.services.report_pdf import day as day_text

ALL = ("email", "sms", "whatsapp")


async def tell_guardians(
    db: AsyncSession,
    school_id: uuid.UUID,
    student_id: uuid.UUID,
    *,
    kind: str,
    title: str,
    body: str,
    key: str,
    channels: tuple[str, ...] = ("email",),
) -> None:
    people = (await notices.guardian_members(db, [student_id]))[student_id]
    await notices.notify(
        db,
        school_id,
        people,
        kind=kind,
        title=title,
        body=body,
        link=f"/app/fees?student={student_id}",
        key=key,
        channels=channels,
    )


@handler("fee.notice")
async def _fee_notice(db: AsyncSession, school_id: uuid.UUID, payload: dict[str, Any]) -> None:
    event, doc = payload["event"], uuid.UUID(payload["id"])
    key = f"fee.{event}:{doc}"
    if event == "invoice_issued":
        inv = await db.get(FeeInvoice, doc)
        if inv is None or inv.status != "issued":
            return
        await tell_guardians(
            db,
            school_id,
            inv.student_id,
            kind="fee_invoice",
            title="New fee invoice",
            body=f"{inv.title}, invoice {inv.number}. Due {day_text(inv.due_on)}.",
            key=key,
            channels=ALL,
        )
    elif event == "payment_received":
        p = await db.get(FeePayment, doc)
        if p is None or p.status != "confirmed":
            return
        number = (
            await db.execute(select(FeeReceipt.number).where(FeeReceipt.payment_id == doc))
        ).scalar_one()
        await tell_guardians(
            db,
            school_id,
            p.student_id,
            kind="payment_received",
            title="Payment received",
            body=f"Receipt {number} is ready.",
            key=key,
        )
    elif event == "payment_failed":
        p = await db.get(FeePayment, doc)
        if p is None or p.status not in ("failed", "cancelled"):
            return
        await tell_guardians(
            db,
            school_id,
            p.student_id,
            kind="payment_failed",
            title="A payment wasn't completed",
            body=f"The payment by {p.method_label.lower()} of {day_text(p.received_on)} "
            "didn't go through.",
            key=key,
        )
    elif event == "refund_processed":
        r = await db.get(FeeRefund, doc)
        if r is None or r.status != "processed":
            return
        refunded = r.kind == "refund"
        await tell_guardians(
            db,
            school_id,
            r.student_id,
            kind="refund_processed",
            title="Refund processed" if refunded else "A payment was corrected",
            body=f"{'Refund' if refunded else 'Correction'} {r.number} is in the fee account.",
            key=key,
        )
    elif event == "checkout_failed":
        # Only the person who tried to pay.
        o = await db.get(PaymentOrder, doc)
        if o is None:
            return
        member = await db.get(Membership, o.created_by_membership_id)
        if member is None or member.status != "active":
            return
        await notices.notify(
            db,
            school_id,
            [member.id],
            kind="payment_failed",
            title="Your online payment failed",
            body="Nothing was recorded as paid. You can try again.",
            link=f"/app/fees?student={o.student_id}",
            key=key,
        )


async def remind(db: AsyncSession, inv: FeeInvoice, key: str, channels: tuple[str, ...]) -> None:
    """`inv` still has something to pay; callers check that in the same transaction."""
    today = await ops.school_today(db, inv.school_id)
    late = inv.due_on < today
    when = f"was due on {day_text(inv.due_on)}" if late else f"is due on {day_text(inv.due_on)}"
    await tell_guardians(
        db,
        inv.school_id,
        inv.student_id,
        kind="fee_reminder",
        title="Fee overdue" if late else "Fee due soon",
        body=f"{inv.title}, invoice {inv.number}, {when}.",
        key=key,
        channels=channels,
    )


@handler("fee.reminder")
async def _manual_reminder(db: AsyncSession, school_id: uuid.UUID, payload: dict[str, Any]) -> None:
    """Sent by the office. Says nothing if the invoice was paid or paused in the meantime."""
    today = await ops.school_today(db, school_id)
    inv = await db.get(FeeInvoice, uuid.UUID(payload["invoice_id"]))
    if inv is None or inv.reminders_paused or date.fromisoformat(payload["day"]) != today:
        return
    a = ledger.applied()
    left = (
        await db.execute(
            select(ledger.outstanding_expr(a))
            .select_from(FeeInvoice)
            .outerjoin(a, a.c.invoice_id == FeeInvoice.id)
            .where(FeeInvoice.id == inv.id, FeeInvoice.status == "issued")
        )
    ).scalar_one_or_none()
    if left:
        await remind(db, inv, f"fee.reminder:{inv.id}:{today}", ALL)
