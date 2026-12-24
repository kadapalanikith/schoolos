"""The student fee ledger: the only code that creates or changes invoices, payments, credits,
refunds and the allocations between them. docs/finance/PAYMENT_AND_LEDGER_RULES.md.

- Each function locks the student's fee account first, then the document counter. Two changes to
  one student therefore run one after the other, and nothing can be allocated twice.
- A document and its ledger entry are written in the same transaction. The database refuses to
  commit one without the other, and refuses to change either afterwards (migration 0007).
- Money received that isn't applied to an invoice is credit. `settle` applies credit to the
  oldest dues after every change, so a family never owes while the school holds its money.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import UTC, date, datetime
from typing import Any, Literal

from sqlalchemy import ColumnElement, Subquery, and_, case, func, select, text
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.errors import AppError, NotFoundError
from app.models import (
    AcademicYear,
    DocumentCounter,
    Enrollment,
    FeeAccount,
    FeeAdjustment,
    FeeAllocation,
    FeeInvoice,
    FeeLedgerEntry,
    FeePayment,
    FeeReceipt,
    FeeRefund,
    FinanceSettings,
    School,
    Student,
)
from app.services import ops
from app.services.jobs import enqueue

Source = Literal["staff", "gateway", "system"]
METHOD_LABELS = {
    "cash": "Cash",
    "upi": "UPI",
    "bank_transfer": "Bank transfer",
    "cheque": "Cheque",
    "card": "Card at the office",
    "gateway": "Online payment",
    "none": "No money moved",
}


@dataclass(frozen=True)
class By:
    """Who makes a change. A user id for staff; none for the provider and for jobs."""

    user_id: uuid.UUID | None = None
    role: str | None = None
    source: Source = "system"


# ---- settings, locks, numbers ----------------


async def settings_row(db: AsyncSession, school_id: uuid.UUID) -> FinanceSettings:
    await db.execute(
        text("INSERT INTO finance_settings (school_id) VALUES (:s) ON CONFLICT DO NOTHING"),
        {"s": str(school_id)},
    )
    return (
        await db.execute(select(FinanceSettings).where(FinanceSettings.school_id == school_id))
    ).scalar_one()


async def lock_accounts(
    db: AsyncSession, school_id: uuid.UUID, students: Iterable[uuid.UUID]
) -> None:
    """Always in the same order, so two bulk runs can't block each other."""
    ids = sorted(set(students))
    if not ids:
        return
    await db.execute(
        insert(FeeAccount)
        .values([{"school_id": school_id, "student_id": i} for i in ids])
        .on_conflict_do_nothing()
    )
    await db.execute(
        select(FeeAccount.student_id)
        .where(FeeAccount.student_id.in_(ids))
        .order_by(FeeAccount.student_id)
        .with_for_update()
    )


def financial_year(s: FinanceSettings, on: date) -> tuple[str, date]:
    """("2026-27", first day) for a year that starts in April; ("2026", ...) for January."""
    start = on.year if on.month >= s.year_start_month else on.year - 1
    label = str(start) if s.year_start_month == 1 else f"{start}-{(start + 1) % 100:02}"
    return label, date(start, s.year_start_month, 1)


async def next_number(db: AsyncSession, s: FinanceSettings, kind: str, on: date) -> str:
    """The next number of a series. The counter row stays locked until commit, so numbers have no
    gaps and no duplicates: if the transaction fails, the number is free again."""
    period, _ = financial_year(s, on)
    stmt = insert(DocumentCounter).values(
        school_id=s.school_id, kind=kind, period=period, last_number=1
    )
    n = (
        await db.execute(
            stmt.on_conflict_do_update(
                index_elements=["school_id", "kind", "period"],
                set_={"last_number": DocumentCounter.last_number + 1},
            ).returning(DocumentCounter.last_number)
        )
    ).scalar_one()
    return f"{getattr(s, f'{kind}_prefix')}{period}/{n:0{s.number_padding}}"


# ---- reading balances ----------------


def applied() -> Subquery:
    """Per invoice: what payments and what credits cover."""
    paid = case((FeeAllocation.payment_id.is_not(None), FeeAllocation.amount_minor), else_=0)
    credited = case((FeeAllocation.payment_id.is_(None), FeeAllocation.amount_minor), else_=0)
    return (
        select(
            FeeAllocation.invoice_id,
            func.sum(paid).label("paid"),
            func.sum(credited).label("credited"),
        )
        .group_by(FeeAllocation.invoice_id)
        .subquery()
    )


def outstanding_expr(a: Subquery) -> ColumnElement[int]:
    return case(
        (
            FeeInvoice.status == "issued",
            FeeInvoice.total_minor - func.coalesce(a.c.paid, 0) - func.coalesce(a.c.credited, 0),
        ),
        else_=0,
    )


def status_expr(a: Subquery, today: date) -> ColumnElement[str]:
    """The same rules as `status_of`, for filters."""
    left = outstanding_expr(a)
    paid, credited = func.coalesce(a.c.paid, 0), func.coalesce(a.c.credited, 0)
    return case(
        (FeeInvoice.status != "issued", FeeInvoice.status),
        (and_(left == 0, paid == 0, credited > 0), "adjusted"),
        (left == 0, "paid"),
        (FeeInvoice.due_on < today, "overdue"),
        (paid + credited > 0, "partially_paid"),
        else_="issued",
    )


def status_of(inv: FeeInvoice, paid: int, credited: int, today: date) -> str:
    if inv.status != "issued":
        return inv.status
    if inv.total_minor - paid - credited == 0:
        return "adjusted" if credited and not paid else "paid"
    if inv.due_on < today:
        return "overdue"
    return "partially_paid" if paid + credited else "issued"


async def coverage(
    db: AsyncSession, invoices: Iterable[uuid.UUID]
) -> dict[uuid.UUID, tuple[int, int]]:
    ids = set(invoices)
    a = applied()
    rows = await db.execute(select(a).where(a.c.invoice_id.in_(ids))) if ids else None
    found = {i: (int(p), int(c)) for i, p, c in rows.all()} if rows else {}
    return {i: found.get(i, (0, 0)) for i in ids}


async def balance(db: AsyncSession, student_id: uuid.UUID) -> int:
    total = await db.execute(
        select(func.coalesce(func.sum(FeeLedgerEntry.amount_minor), 0)).where(
            FeeLedgerEntry.student_id == student_id
        )
    )
    return int(total.scalar_one())


@dataclass
class Fund:
    """A payment or credit and what is left of it."""

    payment: FeePayment | None
    adjustment: FeeAdjustment | None
    allocated: int
    reserved: int = 0  # refunds already paid out or still open

    @property
    def free(self) -> int:
        doc = self.payment or self.adjustment
        assert doc is not None
        return max(doc.amount_minor - self.allocated - self.reserved, 0)


async def funds(db: AsyncSession, student_id: uuid.UUID) -> list[Fund]:
    used: dict[uuid.UUID, int] = defaultdict(int)
    for p, a, n in (
        await db.execute(
            select(
                FeeAllocation.payment_id,
                FeeAllocation.adjustment_id,
                func.sum(FeeAllocation.amount_minor),
            )
            .where(FeeAllocation.student_id == student_id)
            .group_by(FeeAllocation.payment_id, FeeAllocation.adjustment_id)
        )
    ).all():
        used[p or a or uuid.UUID(int=0)] += int(n)
    reserved = {
        p: int(n)
        for p, n in (
            await db.execute(
                select(FeeRefund.payment_id, func.sum(FeeRefund.amount_minor))
                .where(
                    FeeRefund.student_id == student_id,
                    FeeRefund.status.not_in(("rejected", "failed")),
                )
                .group_by(FeeRefund.payment_id)
            )
        ).all()
    }
    credits = (
        await db.execute(
            select(FeeAdjustment)
            .where(FeeAdjustment.student_id == student_id, FeeAdjustment.status == "approved")
            .order_by(FeeAdjustment.decided_at, FeeAdjustment.id)
        )
    ).scalars()
    payments = (
        await db.execute(
            select(FeePayment)
            .where(FeePayment.student_id == student_id, FeePayment.status == "confirmed")
            .order_by(FeePayment.confirmed_at, FeePayment.id)
        )
    ).scalars()
    return [Fund(None, c, used[c.id]) for c in credits] + [
        Fund(p, None, used[p.id], reserved.get(p.id, 0)) for p in payments
    ]


# ---- posting and allocating ----------------


def post(
    db: AsyncSession,
    doc: FeeInvoice | FeePayment | FeeAdjustment | FeeRefund,
    entry_type: str,
    amount: int,
    description: str,
    on: date,
    by: By,
    year_id: uuid.UUID | None = None,
) -> None:
    ref = {
        FeeInvoice: "invoice_id",
        FeePayment: "payment_id",
        FeeAdjustment: "adjustment_id",
        FeeRefund: "refund_id",
    }[type(doc)]
    db.add(
        FeeLedgerEntry(
            school_id=doc.school_id,
            student_id=doc.student_id,
            academic_year_id=year_id,
            entry_type=entry_type,
            amount_minor=amount,
            currency=doc.currency,
            occurred_on=on,
            description=description[:200],
            actor_user_id=by.user_id,
            source=by.source,
            **{ref: doc.id},
        )
    )


def _allocate(
    db: AsyncSession,
    inv: FeeInvoice,
    amount: int,
    cause: str,
    *,
    payment_id: uuid.UUID | None = None,
    adjustment_id: uuid.UUID | None = None,
    refund_id: uuid.UUID | None = None,
) -> None:
    db.add(
        FeeAllocation(
            school_id=inv.school_id,
            student_id=inv.student_id,
            invoice_id=inv.id,
            payment_id=payment_id,
            adjustment_id=adjustment_id,
            amount_minor=amount,
            cause=cause,
            refund_id=refund_id,
        )
    )


async def open_invoices(db: AsyncSession, student_id: uuid.UUID) -> list[tuple[FeeInvoice, int]]:
    """Issued invoices with something left to pay, oldest due date first."""
    a = applied()
    left = outstanding_expr(a)
    rows = await db.execute(
        select(FeeInvoice, left)
        .outerjoin(a, a.c.invoice_id == FeeInvoice.id)
        .where(FeeInvoice.student_id == student_id, FeeInvoice.status == "issued", left > 0)
        .order_by(FeeInvoice.due_on, FeeInvoice.issued_at, FeeInvoice.id)
    )
    return [(i, int(n)) for i, n in rows.all()]


async def settle(
    db: AsyncSession, student_id: uuid.UUID, wanted: Sequence[tuple[uuid.UUID, uuid.UUID, int]] = ()
) -> None:
    """Applies free money: first as asked (`wanted`: payment, invoice, amount), then to the oldest
    dues. An amount that no longer fits (the invoice was paid meanwhile) is simply not applied
    there and goes to the next due, or stays as credit."""
    await db.flush()
    dues = await open_invoices(db, student_id)
    left = {i.id: n for i, n in dues}
    invoices = {i.id: i for i, _ in dues}
    available = await funds(db, student_id)
    for payment_id, invoice_id, amount in wanted:
        fund = next((f for f in available if f.payment and f.payment.id == payment_id), None)
        n = min(amount, left.get(invoice_id, 0), fund.free if fund else 0)
        if fund and n > 0:
            _allocate(db, invoices[invoice_id], n, "applied", payment_id=payment_id)
            left[invoice_id] -= n
            fund.allocated += n
    for fund in available:
        for inv, _ in dues:
            n = min(fund.free, left[inv.id])
            if n > 0:
                _allocate(
                    db,
                    inv,
                    n,
                    "applied",
                    payment_id=fund.payment.id if fund.payment else None,
                    adjustment_id=fund.adjustment.id if fund.adjustment else None,
                )
                left[inv.id] -= n
                fund.allocated += n
    await db.flush()


async def _net_allocations(db: AsyncSession, where: ColumnElement[bool]) -> list[Any]:
    """(invoice, payment, adjustment, amount still applied), newest first."""
    total = func.sum(FeeAllocation.amount_minor)
    rows = await db.execute(
        select(
            FeeAllocation.invoice_id, FeeAllocation.payment_id, FeeAllocation.adjustment_id, total
        )
        .where(where)
        .group_by(FeeAllocation.invoice_id, FeeAllocation.payment_id, FeeAllocation.adjustment_id)
        .having(total > 0)
        .order_by(func.max(FeeAllocation.created_at).desc(), FeeAllocation.invoice_id)
    )
    return [(i, p, a, int(n)) for i, p, a, n in rows.all()]


# ---- invoices ----------------


async def get_invoice(db: AsyncSession, invoice_id: uuid.UUID) -> FeeInvoice:
    inv = await db.get(FeeInvoice, invoice_id, populate_existing=True)
    if inv is None:
        raise NotFoundError("That invoice doesn't exist.")
    return inv


async def issue(db: AsyncSession, s: FinanceSettings, inv: FeeInvoice, by: By) -> None:
    """Numbers a draft and posts it. The caller holds the account lock and calls `settle`."""
    today = await ops.school_today(db, inv.school_id)
    inv.number = await next_number(db, s, "invoice", today)
    inv.status, inv.issued_at, inv.issued_by = "issued", datetime.now(UTC), by.user_id
    post(
        db,
        inv,
        "opening_balance" if inv.kind == "opening" else "invoice",
        inv.total_minor,
        f"{inv.title} ({inv.number})",
        today,
        by,
        inv.academic_year_id,
    )
    await db.flush()
    if inv.kind != "opening" and inv.total_minor > 0:
        await _notice(db, inv.school_id, "invoice_issued", inv.id)


async def cancel_invoice(db: AsyncSession, inv: FeeInvoice, reason: str, by: By) -> None:
    """The invoice and its number stay. Money applied to it becomes credit, then pays other dues."""
    await lock_accounts(db, inv.school_id, [inv.student_id])
    await db.refresh(inv)
    if inv.status == "cancelled":
        raise AppError("invoice_cancelled", "This invoice is already cancelled.", 409)
    if inv.status == "issued":
        own = 0
        for _, payment_id, adjustment_id, n in await _net_allocations(
            db, FeeAllocation.invoice_id == inv.id
        ):
            adjustment = await db.get(FeeAdjustment, adjustment_id) if adjustment_id else None
            if adjustment and adjustment.invoice_id == inv.id:
                own += n  # a credit note for this invoice goes with it
            else:
                _allocate(
                    db, inv, -n, "released", payment_id=payment_id, adjustment_id=adjustment_id
                )
        post(
            db,
            inv,
            "cancellation",
            own - inv.total_minor,
            f"Cancelled: {inv.title} ({inv.number})",
            await ops.school_today(db, inv.school_id),
            by,
            inv.academic_year_id,
        )
        await db.flush()
    inv.status, inv.cancelled_at = "cancelled", datetime.now(UTC)
    inv.cancelled_by, inv.cancel_reason = by.user_id, reason
    await settle(db, inv.student_id)


# ---- credit notes, waivers, opening credit ----------------


async def creditable(db: AsyncSession, inv: FeeInvoice, *, besides: uuid.UUID | None = None) -> int:
    """What can still be credited: the total minus credits approved or waiting for this invoice."""
    stmt = select(func.coalesce(func.sum(FeeAdjustment.amount_minor), 0)).where(
        FeeAdjustment.invoice_id == inv.id, FeeAdjustment.status != "rejected"
    )
    if besides:
        stmt = stmt.where(FeeAdjustment.id != besides)
    return inv.total_minor - int((await db.execute(stmt)).scalar_one())


async def approve_adjustment(
    db: AsyncSession, s: FinanceSettings, adj: FeeAdjustment, by: By, note: str | None
) -> None:
    """The caller has locked the account and checked that it is pending."""
    inv = await get_invoice(db, adj.invoice_id) if adj.invoice_id else None
    if inv is not None:
        if inv.status != "issued":
            raise AppError("invoice_not_open", "This invoice has been cancelled.", 409)
        if adj.amount_minor > await creditable(db, inv, besides=adj.id):
            raise AppError("credit_too_high", "This is more than the invoice.", 409)
    today = await ops.school_today(db, adj.school_id)
    adj.number = await next_number(db, s, "credit", today)
    adj.status, adj.decided_by, adj.decided_at = "approved", by.user_id, datetime.now(UTC)
    adj.decided_on, adj.decision_note = today, note
    label = {"credit_note": "Credit note", "waiver": "Waiver", "opening_credit": "Opening credit"}
    what = f"{label[adj.kind]} {adj.number}" + (f" for {inv.number}" if inv else "")
    kind = "credit" if inv else "opening_balance"
    post(db, adj, kind, -adj.amount_minor, what, today, by, inv.academic_year_id if inv else None)
    await db.flush()
    if inv is not None:
        # The credit always belongs to its invoice. If that was paid already, the payment makes
        # room and the same amount becomes credit of the family, which can be refunded.
        paid, credited = (await coverage(db, [inv.id]))[inv.id]
        over = adj.amount_minor - (inv.total_minor - paid - credited)
        for _, payment_id, adjustment_id, n in await _net_allocations(
            db, FeeAllocation.invoice_id == inv.id
        ):
            other = await db.get(FeeAdjustment, adjustment_id) if adjustment_id else None
            if over <= 0 or (other and other.invoice_id == inv.id):
                continue
            back = min(over, n)
            _allocate(
                db, inv, -back, "released", payment_id=payment_id, adjustment_id=adjustment_id
            )
            over -= back
        await db.flush()
        _allocate(db, inv, adj.amount_minor, "applied", adjustment_id=adj.id)
    await settle(db, adj.student_id)


# ---- payments ----------------


def confirm(p: FeePayment, on: date, by: By) -> None:
    p.status, p.confirmed_at, p.confirmed_on = "confirmed", datetime.now(UTC), on
    p.confirmed_by = by.user_id


async def complete_payment(
    db: AsyncSession, s: FinanceSettings, p: FeePayment, by: By, *, test_mode: bool = False
) -> FeeReceipt:
    """Posts a payment that has just been confirmed, applies it, and issues its receipt."""
    assert p.status == "confirmed" and p.confirmed_on is not None
    await db.flush()
    today = await ops.school_today(db, p.school_id)
    number = await next_number(db, s, "receipt", today)
    what = f"{p.method_label} payment, receipt {number}"
    post(db, p, "payment", -p.amount_minor, what, p.confirmed_on, by)
    await settle(
        db, p.student_id, [(p.id, uuid.UUID(a["invoice_id"]), a["amount_minor"]) for a in p.planned]
    )
    lines = await allocation_lines(db, p.id)
    receipt = FeeReceipt(
        school_id=p.school_id,
        student_id=p.student_id,
        number=number,
        kind="payment",
        payment_id=p.id,
        amount_minor=p.amount_minor,
        issued_on=today,
        document={
            **await letterhead(db, s, p.student_id),
            "method": p.method_label,
            "reference": p.reference,
            "bank_name": p.bank_name,
            "received_on": p.received_on.isoformat(),
            "lines": lines,
            "credit_minor": p.amount_minor - sum(x["amount_minor"] for x in lines),
            "balance_minor": await balance(db, p.student_id),
            "test_mode": test_mode,
        },
    )
    db.add(receipt)
    await db.flush()
    await _notice(db, p.school_id, "payment_received", p.id)
    return receipt


async def close_payment(
    db: AsyncSession, p: FeePayment, status: Literal["failed", "cancelled"], reason: str, by: By
) -> None:
    """A pending payment that never arrived. Nothing was posted, so nothing is undone."""
    p.status, p.failure_reason = status, reason
    p.closed_by, p.closed_at = by.user_id, datetime.now(UTC)
    await db.flush()
    if status == "failed":
        await _notice(db, p.school_id, "payment_failed", p.id)


async def allocation_lines(db: AsyncSession, payment_id: uuid.UUID) -> list[dict[str, Any]]:
    rows = await _net_allocations(db, FeeAllocation.payment_id == payment_id)
    out = []
    for invoice_id, _, _, n in rows:
        inv = await db.get(FeeInvoice, invoice_id)
        assert inv is not None
        out.append(
            {
                "invoice_id": str(inv.id),
                "invoice_number": inv.number,
                "title": inv.title,
                "amount_minor": n,
                "due_on": inv.due_on.isoformat(),
            }
        )
    return sorted(out, key=lambda x: (str(x["due_on"]), str(x["invoice_number"])))


# ---- refunds and reversals ----------------


async def refundable(db: AsyncSession, p: FeePayment) -> int:
    if p.status != "confirmed":
        return 0
    held = await db.execute(
        select(func.coalesce(func.sum(FeeRefund.amount_minor), 0)).where(
            FeeRefund.payment_id == p.id, FeeRefund.status.not_in(("rejected", "failed"))
        )
    )
    return p.amount_minor - int(held.scalar_one())


async def complete_refund(
    db: AsyncSession,
    s: FinanceSettings,
    r: FeeRefund,
    by: By,
    *,
    note: str | None = None,
    test_mode: bool = False,
) -> FeeReceipt:
    """The money went back (or never existed, for a reversal). What it had paid is due again."""
    p = await db.get(FeePayment, r.payment_id)
    assert p is not None
    today = await ops.school_today(db, r.school_id)
    need = r.amount_minor - await _unused(db, p)
    for invoice_id, _, _, n in await _net_allocations(db, FeeAllocation.payment_id == p.id):
        if need <= 0:
            break
        inv = await db.get(FeeInvoice, invoice_id)
        assert inv is not None
        _allocate(db, inv, -min(need, n), "refund", payment_id=p.id, refund_id=r.id)
        need -= min(need, n)
    await db.flush()
    r.number = await next_number(db, s, "refund", today)
    r.status, r.processed_at, r.processed_on = "processed", datetime.now(UTC), today
    if r.decided_by is None:
        r.decided_by, r.decided_at = by.user_id, datetime.now(UTC)
        r.decision_note = note
    original = (
        await db.execute(select(FeeReceipt.number).where(FeeReceipt.payment_id == p.id))
    ).scalar_one()
    what = "Refund" if r.kind == "refund" else "Payment reversed"
    post(db, r, r.kind, r.amount_minor, f"{what} {r.number} of receipt {original}", today, by)
    await db.flush()
    await settle(db, r.student_id)
    receipt = FeeReceipt(
        school_id=r.school_id,
        student_id=r.student_id,
        number=r.number,
        kind="refund",
        refund_id=r.id,
        amount_minor=r.amount_minor,
        issued_on=today,
        document={
            **await letterhead(db, s, r.student_id),
            "refund_kind": r.kind,
            "method": METHOD_LABELS.get(r.method) or s.other_method_label or "Other",
            "reference": r.reference or r.provider_refund_id,
            "reason": r.reason,
            "original_receipt": original,
            "original_method": p.method_label,
            "balance_minor": await balance(db, r.student_id),
            "test_mode": test_mode,
        },
    )
    db.add(receipt)
    await db.flush()
    if r.kind == "refund":
        await _notice(db, r.school_id, "refund_processed", r.id)
    return receipt


async def _unused(db: AsyncSession, p: FeePayment) -> int:
    """The part of a payment that is neither applied nor already returned."""
    allocated = await db.execute(
        select(func.coalesce(func.sum(FeeAllocation.amount_minor), 0)).where(
            FeeAllocation.payment_id == p.id
        )
    )
    returned = await db.execute(
        select(func.coalesce(func.sum(FeeRefund.amount_minor), 0)).where(
            FeeRefund.payment_id == p.id, FeeRefund.status == "processed"
        )
    )
    return p.amount_minor - int(allocated.scalar_one()) - int(returned.scalar_one())


# ---- what documents say ----------------


async def section_labels(
    db: AsyncSession, students: Iterable[uuid.UUID]
) -> dict[uuid.UUID, tuple[uuid.UUID, str]]:
    """student -> (section, label) of the newest active enrolment."""
    ids = set(students)
    if not ids:
        return {}
    rows = (
        await db.execute(
            select(Enrollment.student_id, Enrollment.section_id)
            .join(AcademicYear, AcademicYear.id == Enrollment.academic_year_id)
            .where(Enrollment.student_id.in_(ids), Enrollment.status == "active")
            .order_by(AcademicYear.starts_on)
        )
    ).all()
    infos = await ops.section_infos(db, {sec for _, sec in rows})
    return {st: (sec, infos[sec].label) for st, sec in rows}


async def letterhead(db: AsyncSession, s: FinanceSettings, student_id: uuid.UUID) -> dict[str, Any]:
    """Names as they are today. Documents store this, so a later change doesn't alter them."""
    school = await db.get(School, s.school_id)
    student = await db.get(Student, student_id)
    assert school is not None and student is not None
    labels = await section_labels(db, [student_id])
    place = [school.address_line1, school.address_line2, school.city, school.state]
    address = " ".join(p for p in (", ".join(p for p in place if p), school.postal_code or "") if p)
    contact = " · ".join(c for c in (school.contact_phone, school.contact_email) if c)
    return {
        "school_name": school.name,
        "school_address": address or None,
        "school_contact": contact or None,
        "tax_registration": s.tax_registration,
        "tax_label": s.tax_label,
        "student_name": student.full_name,
        "admission_number": student.admission_number,
        "section_label": labels[student_id][1] if student_id in labels else None,
        "currency": s.currency,
        "footer": s.document_footer,
    }


async def _notice(db: AsyncSession, school_id: uuid.UUID, event: str, doc: uuid.UUID) -> None:
    """Told from a job: a message that can't be sent never affects the transaction it is about."""
    await enqueue(
        db, school_id, "fee.notice", {"event": event, "id": str(doc)}, key=f"fee.{event}:{doc}"
    )
