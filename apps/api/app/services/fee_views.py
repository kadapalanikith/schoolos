"""Finance records as the API returns them. Read only; access is checked by the routers."""

import uuid
from collections.abc import Iterable, Sequence
from datetime import date
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AcademicYear,
    FeeAdjustment,
    FeeAssignment,
    FeeConcession,
    FeeHead,
    FeeInvoice,
    FeeLedgerEntry,
    FeePayment,
    FeePlan,
    FeeReceipt,
    FeeRefund,
    PaymentGatewayAccount,
    PaymentOrder,
    Student,
)
from app.schemas.finance import (
    AccountSummary,
    AdjustmentOut,
    CheckoutOut,
    ConcessionOut,
    FeeAssignmentOut,
    InvoiceOut,
    LedgerLine,
    PaymentAllocation,
    PaymentOut,
    RefundOut,
)
from app.services import academics, ledger


async def students(db: AsyncSession, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, tuple[str, str]]:
    """id -> (name, admission number)"""
    wanted = set(ids)
    if not wanted:
        return {}
    rows = await db.execute(
        select(Student.id, Student.full_name, Student.admission_number).where(
            Student.id.in_(wanted)
        )
    )
    return {i: (n, a) for i, n, a in rows.all()}


async def invoice_outs(
    db: AsyncSession, invoices: Sequence[FeeInvoice], today: date
) -> list[InvoiceOut]:
    covered = await ledger.coverage(db, (i.id for i in invoices))
    out = []
    for i in invoices:
        paid, credited = covered[i.id]
        out.append(
            InvoiceOut.model_validate(
                {
                    "id": i.id,
                    "number": i.number,
                    "kind": i.kind,
                    "title": i.title,
                    "student_id": i.student_id,
                    "student_name": i.snapshot["student_name"],
                    "admission_number": i.snapshot["admission_number"],
                    "section_label": i.snapshot["section_label"],
                    "issue_on": i.issue_on,
                    "due_on": i.due_on,
                    "currency": i.currency,
                    "total_minor": i.total_minor,
                    "paid_minor": paid,
                    "credited_minor": credited,
                    "outstanding_minor": (
                        i.total_minor - paid - credited if i.status == "issued" else 0
                    ),
                    "status": ledger.status_of(i, paid, credited, today),
                    "adjusted": credited > 0,
                    "reminders_paused": i.reminders_paused,
                }
            )
        )
    return out


async def payment_outs(db: AsyncSession, payments: Sequence[FeePayment]) -> list[PaymentOut]:
    ids = [p.id for p in payments]
    names = await students(db, (p.student_id for p in payments))
    receipts = {
        p: (i, n)
        for p, i, n in (
            await db.execute(
                select(FeeReceipt.payment_id, FeeReceipt.id, FeeReceipt.number).where(
                    FeeReceipt.payment_id.in_(ids)
                )
            )
        ).all()
    }
    returned = {
        p: int(n)
        for p, n in (
            await db.execute(
                select(FeeRefund.payment_id, func.sum(FeeRefund.amount_minor))
                .where(FeeRefund.payment_id.in_(ids), FeeRefund.status == "processed")
                .group_by(FeeRefund.payment_id)
            )
        ).all()
    }
    return [
        PaymentOut.model_validate(
            {
                **{
                    k: getattr(p, k)
                    for k in (
                        "id",
                        "student_id",
                        "amount_minor",
                        "currency",
                        "method",
                        "method_label",
                        "source",
                        "status",
                        "received_on",
                        "confirmed_on",
                        "reference",
                        "failure_reason",
                    )
                },
                "student_name": names[p.student_id][0],
                "admission_number": names[p.student_id][1],
                "refunded_minor": returned.get(p.id, 0),
                "receipt_id": receipts.get(p.id, (None, None))[0],
                "receipt_number": receipts.get(p.id, (None, None))[1],
            }
        )
        for p in payments
    ]


async def refund_outs(db: AsyncSession, refunds: Sequence[FeeRefund]) -> list[RefundOut]:
    people = await academics.user_names(
        db, [u for r in refunds for u in (r.requested_by, r.decided_by)]
    )
    names = await students(db, (r.student_id for r in refunds))
    receipts = {
        r: i
        for r, i in (
            await db.execute(
                select(FeeReceipt.refund_id, FeeReceipt.id).where(
                    FeeReceipt.refund_id.in_([r.id for r in refunds])
                )
            )
        ).all()
    }
    keys = set(RefundOut.model_fields) - {
        "student_name",
        "requested_by_name",
        "requested_at",
        "decided_by_name",
        "receipt_id",
    }
    return [
        RefundOut.model_validate(
            {
                **{k: getattr(r, k) for k in keys},
                "student_name": names[r.student_id][0],
                "requested_by_name": people.get(r.requested_by),
                "requested_at": r.created_at,
                "decided_by_name": people.get(r.decided_by) if r.decided_by else None,
                "receipt_id": receipts.get(r.id),
            }
        )
        for r in refunds
    ]


async def concession_outs(db: AsyncSession, rows: Sequence[FeeConcession]) -> list[ConcessionOut]:
    people = await academics.user_names(
        db, [u for c in rows for u in (c.requested_by, c.decided_by)]
    )
    names = await students(db, (c.student_id for c in rows))
    heads = {
        i: n
        for i, n in (
            await db.execute(
                select(FeeHead.id, FeeHead.name).where(
                    FeeHead.id.in_({c.head_id for c in rows if c.head_id})
                )
            )
        ).all()
    }
    keys = set(ConcessionOut.model_fields) - {
        "student_name",
        "admission_number",
        "head_name",
        "requested_by_name",
        "requested_at",
        "decided_by_name",
    }
    return [
        ConcessionOut.model_validate(
            {
                **{k: getattr(c, k) for k in keys},
                "student_name": names[c.student_id][0],
                "admission_number": names[c.student_id][1],
                "head_name": heads.get(c.head_id) if c.head_id else None,
                "requested_by_name": people.get(c.requested_by),
                "requested_at": c.created_at,
                "decided_by_name": people.get(c.decided_by) if c.decided_by else None,
            }
        )
        for c in rows
    ]


async def adjustment_outs(db: AsyncSession, rows: Sequence[FeeAdjustment]) -> list[AdjustmentOut]:
    people = await academics.user_names(
        db, [u for a in rows for u in (a.requested_by, a.decided_by)]
    )
    names = await students(db, (a.student_id for a in rows))
    numbers = {
        i: n
        for i, n in (
            await db.execute(
                select(FeeInvoice.id, FeeInvoice.number).where(
                    FeeInvoice.id.in_({a.invoice_id for a in rows if a.invoice_id})
                )
            )
        ).all()
    }
    keys = set(AdjustmentOut.model_fields) - {
        "student_name",
        "invoice_number",
        "requested_by_name",
        "requested_at",
        "decided_by_name",
    }
    return [
        AdjustmentOut.model_validate(
            {
                **{k: getattr(a, k) for k in keys},
                "student_name": names[a.student_id][0],
                "invoice_number": numbers.get(a.invoice_id) if a.invoice_id else None,
                "requested_by_name": people.get(a.requested_by),
                "requested_at": a.created_at,
                "decided_by_name": people.get(a.decided_by) if a.decided_by else None,
            }
        )
        for a in rows
    ]


async def assignment_outs(db: AsyncSession, student_id: uuid.UUID) -> list[FeeAssignmentOut]:
    rows = (
        await db.execute(
            select(FeeAssignment, FeePlan, AcademicYear.name)
            .join(FeePlan, FeePlan.id == FeeAssignment.plan_id)
            .join(AcademicYear, AcademicYear.id == FeeAssignment.academic_year_id)
            .where(FeeAssignment.student_id == student_id)
            .order_by(FeeAssignment.created_at.desc())
        )
    ).all()
    people = await academics.user_names(db, [a.assigned_by for a, _, _ in rows])
    return [
        FeeAssignmentOut.model_validate(
            {
                "id": a.id,
                "plan_id": p.id,
                "plan_name": p.name,
                "plan_version": p.version,
                "academic_year": year,
                "status": a.status,
                "starts_on": a.starts_on,
                "ended_on": a.ended_on,
                "reason": a.reason,
                "end_reason": a.end_reason,
                "assigned_by_name": people.get(a.assigned_by),
            }
        )
        for a, p, year in rows
    ]


async def student_invoices(db: AsyncSession, student_id: uuid.UUID) -> list[FeeInvoice]:
    return list(
        (
            await db.execute(
                select(FeeInvoice)
                .where(FeeInvoice.student_id == student_id)
                .order_by(FeeInvoice.due_on.desc(), FeeInvoice.created_at.desc())
            )
        ).scalars()
    )


async def summary(
    db: AsyncSession, student_id: uuid.UUID, invoices: list[InvoiceOut], currency: str, today: date
) -> AccountSummary:
    open_ones = [i for i in invoices if i.outstanding_minor > 0]
    return AccountSummary(
        currency=currency,
        balance_minor=await ledger.balance(db, student_id),
        outstanding_minor=sum(i.outstanding_minor for i in open_ones),
        overdue_minor=sum(i.outstanding_minor for i in open_ones if i.due_on < today),
        credit_minor=sum(f.free for f in await ledger.funds(db, student_id)),
        next_due_on=min((i.due_on for i in open_ones), default=None),
    )


async def ledger_lines(
    db: AsyncSession, student_id: uuid.UUID, start: date | None = None, end: date | None = None
) -> list[LedgerLine]:
    """Newest last, each with the balance after it. The balance always counts from the start."""
    rows = (
        await db.execute(
            select(FeeLedgerEntry)
            .where(FeeLedgerEntry.student_id == student_id)
            .order_by(FeeLedgerEntry.seq)
        )
    ).scalars()
    out, running = [], 0
    for e in rows:
        running += e.amount_minor
        if (start and e.occurred_on < start) or (end and e.occurred_on > end):
            continue
        out.append(
            LedgerLine.model_validate(
                {
                    "id": e.id,
                    "occurred_on": e.occurred_on,
                    "recorded_at": e.created_at,
                    "entry_type": e.entry_type,
                    "description": e.description,
                    "amount_minor": e.amount_minor,
                    "balance_minor": running,
                    "source": e.source,
                }
            )
        )
    return out


def allocation_outs(lines: Iterable[dict[str, Any]]) -> list[PaymentAllocation]:
    return [
        PaymentAllocation.model_validate({k: x[k] for k in PaymentAllocation.model_fields})
        for x in lines
    ]


async def order_out(db: AsyncSession, o: PaymentOrder) -> CheckoutOut:
    account = await db.get(PaymentGatewayAccount, o.account_id)
    assert account is not None
    wanted = {uuid.UUID(a["invoice_id"]): a["amount_minor"] for a in o.allocations}
    rows = (await db.execute(select(FeeInvoice).where(FeeInvoice.id.in_(wanted)))).scalars()
    receipt = (
        await db.execute(
            select(FeeReceipt.id, FeeReceipt.number)
            .join(FeePayment, FeePayment.id == FeeReceipt.payment_id)
            .where(FeePayment.order_id == o.id)
            .limit(1)
        )
    ).first()
    return CheckoutOut.model_validate(
        {
            "id": o.id,
            "student_id": o.student_id,
            "student_name": (await students(db, [o.student_id]))[o.student_id][0],
            "amount_minor": o.amount_minor,
            "currency": o.currency,
            "status": o.status,
            "test_mode": account.mode == "test",
            # Only an open order can be paid: never send anyone to an old link.
            "checkout_url": o.checkout_url if o.status == "open" else None,
            "expires_at": o.expires_at,
            "created_at": o.created_at,
            "allocations": [
                {
                    "invoice_id": i.id,
                    "invoice_number": i.number,
                    "title": i.title,
                    "amount_minor": wanted[i.id],
                }
                for i in rows
            ],
            "receipt_id": receipt[0] if receipt else None,
            "receipt_number": receipt[1] if receipt else None,
        }
    )
