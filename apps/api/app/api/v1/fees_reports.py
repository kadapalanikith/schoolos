"""Finance overview, reports, the daily close, and every printable document.

All figures are calculated from issued invoices and confirmed payments when asked for. Nothing is
estimated: a collection counts on the day the money was confirmed.
"""

import asyncio
import uuid
from collections import defaultdict
from collections.abc import Callable
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.fees_billing import RECORD, invoice_detail
from app.api.v1.fees_family import linked_invoice
from app.api.v1.fees_setup import MANAGE, audit
from app.api.v1.school import tenant
from app.auth.principal import Principal, require
from app.core import ratelimit
from app.core.errors import AppError, NotFoundError
from app.models import (
    FeeAdjustment,
    FeeConcession,
    FeeInvoice,
    FeeInvoiceLine,
    FeeLedgerEntry,
    FeePayment,
    FeeReceipt,
    FeeReconciliation,
    FeeRefund,
    PaymentOrder,
    Section,
    Student,
)
from app.schemas.finance import (
    CountInput,
    DayClose,
    DayMethod,
    FinanceDashboard,
    MonthPoint,
)
from app.schemas.ops import Report
from app.services import academics, csvio, fee_views, finance_pdf, ledger, ops
from app.services.money import plain

router = APIRouter(tags=["fee reports"])
READ = "fees.reports.read"
ReportKind = Literal[
    "outstanding",
    "overdue",
    "billed",
    "collections",
    "daily",
    "monthly",
    "classes",
    "categories",
    "methods",
    "concessions",
    "refunds",
    "reconciliation",
]


# ---- dashboard ---------------------------------------------------------------------------------


async def _count(db: AsyncSession, column: Any, *where: Any) -> int:
    n = await db.execute(select(func.count(column)).where(*where))
    return int(n.scalar_one())


async def _sum(db: AsyncSession, column: Any, *where: Any) -> int:
    n = await db.execute(select(func.coalesce(func.sum(column), 0)).where(*where))
    return int(n.scalar_one())


@router.get("/fees/dashboard", response_model=FinanceDashboard)
async def finance_dashboard(principal: Principal = Depends(require(READ))) -> FinanceDashboard:
    """Amounts of the current financial year, and what needs attention now."""
    async with tenant(principal) as db:
        s = await ledger.settings_row(db, principal.school_id)
        today = await ops.school_today(db, principal.school_id)
        _, start = ledger.financial_year(s, today)
        a = ledger.applied()
        left = ledger.outstanding_expr(a)
        owed = (
            select(FeeInvoice.student_id, FeeInvoice.due_on, left.label("left"))
            .outerjoin(a, a.c.invoice_id == FeeInvoice.id)
            .where(FeeInvoice.status == "issued", left > 0)
            .subquery()
        )
        outstanding = await _sum(db, owed.c.left)
        overdue = await _sum(db, owed.c.left, owed.c.due_on < today)
        late_students = await _count(db, owed.c.student_id.distinct(), owed.c.due_on < today)
        billed = await _billed_by_month(db, start, today)
        collected = await _collected_by_month(db, start, today)
        months = []
        m = start
        while m <= today:
            key = m.strftime("%Y-%m")
            months.append(
                MonthPoint(
                    month=key,
                    billed_minor=billed.get(key, 0),
                    collected_minor=collected.get(key, 0),
                )
            )
            m = (m.replace(day=28) + timedelta(days=4)).replace(day=1)
        # Credit is the balance of the ledger plus what is still owed on open invoices.
        balance = await _sum(db, FeeLedgerEntry.amount_minor)
        return FinanceDashboard(
            currency=s.currency,
            billed_minor=sum(billed.values()),
            collected_minor=sum(collected.values()),
            outstanding_minor=outstanding,
            overdue_minor=overdue,
            overdue_students=late_students,
            collected_today_minor=await _sum(
                db,
                FeePayment.amount_minor,
                FeePayment.status == "confirmed",
                FeePayment.confirmed_on == today,
            ),
            credits_held_minor=max(outstanding - balance, 0),
            pending_concessions=await _count(
                db, FeeConcession.id, FeeConcession.status == "pending"
            ),
            pending_adjustments=await _count(
                db, FeeAdjustment.id, FeeAdjustment.status == "pending"
            ),
            pending_refunds=await _count(
                db, FeeRefund.id, FeeRefund.status.in_(("requested", "processing"))
            ),
            pending_payments=await _count(db, FeePayment.id, FeePayment.status == "pending"),
            orders_in_review=await _count(db, PaymentOrder.id, PaymentOrder.status == "review"),
            drafts=await _count(db, FeeInvoice.id, FeeInvoice.status == "draft"),
            uncounted_days=len(await _open_days(db, today - timedelta(days=30), today)),
            months=months,
        )


async def _billed_by_month(db: AsyncSession, start: date, end: date) -> dict[str, int]:
    """Invoices issued, less cancellations and credits, in the month each was posted."""
    month = func.to_char(FeeLedgerEntry.occurred_on, "YYYY-MM").label("in_month")
    rows = await db.execute(
        select(month, func.sum(FeeLedgerEntry.amount_minor))
        .where(
            FeeLedgerEntry.entry_type.in_(("invoice", "cancellation", "credit")),
            FeeLedgerEntry.occurred_on.between(start, end),
        )
        .group_by("in_month")
    )
    return {m: int(n) for m, n in rows.all()}


async def _collected_by_month(db: AsyncSession, start: date, end: date) -> dict[str, int]:
    """Payments confirmed, less refunds and reversals."""
    month = func.to_char(FeeLedgerEntry.occurred_on, "YYYY-MM").label("in_month")
    rows = await db.execute(
        select(month, func.sum(-FeeLedgerEntry.amount_minor))
        .where(
            FeeLedgerEntry.entry_type.in_(("payment", "refund", "reversal")),
            FeeLedgerEntry.occurred_on.between(start, end),
        )
        .group_by("in_month")
    )
    return {m: int(n) for m, n in rows.all()}


# ---- the daily close ----------------------------------------------------------------------------


async def _day_totals(
    db: AsyncSession, start: date, end: date
) -> dict[tuple[date, str], tuple[int, int, int]]:
    """(day, method) -> payments, received, given back. A reversal takes the money out of the
    method it was recorded under, on the day it is reversed."""
    out: dict[tuple[date, str], list[int]] = defaultdict(lambda: [0, 0, 0])
    paid = await db.execute(
        select(
            FeePayment.confirmed_on,
            FeePayment.method,
            func.count(),
            func.sum(FeePayment.amount_minor),
        )
        .where(FeePayment.status == "confirmed", FeePayment.confirmed_on.between(start, end))
        .group_by(FeePayment.confirmed_on, FeePayment.method)
    )
    for on, method, n, total in paid.all():
        assert on is not None
        out[(on, method)][0] += n
        out[(on, method)][1] += int(total)
    back = await db.execute(
        select(
            FeeRefund.processed_on,
            func.coalesce(func.nullif(FeeRefund.method, "none"), FeePayment.method).label(
                "left_by"
            ),
            func.sum(FeeRefund.amount_minor),
        )
        .join(FeePayment, FeePayment.id == FeeRefund.payment_id)
        .where(FeeRefund.status == "processed", FeeRefund.processed_on.between(start, end))
        .group_by(FeeRefund.processed_on, "left_by")
    )
    for on, method, total in back.all():
        out[(on, method)][2] += int(total)
    return {k: (v[0], v[1], v[2]) for k, v in out.items()}


async def _counts(
    db: AsyncSession, start: date, end: date
) -> dict[tuple[date, str], FeeReconciliation]:
    """The latest count of each day and method."""
    rows = await db.execute(
        select(FeeReconciliation)
        .where(FeeReconciliation.day.between(start, end))
        .order_by(FeeReconciliation.seq)
    )
    return {(r.day, r.method): r for r in rows.scalars()}


def _close_status(expected: int, r: FeeReconciliation | None) -> str:
    if r is None:
        return "open"
    if r.expected_minor != expected:
        return "changed"
    return "matched" if r.counted_minor == expected else "difference"


async def _open_days(db: AsyncSession, start: date, end: date) -> set[date]:
    totals, counts = await _day_totals(db, start, end), await _counts(db, start, end)
    return {
        on
        for (on, method), (_, received, back) in totals.items()
        if _close_status(received - back, counts.get((on, method))) in ("open", "changed")
    }


async def _close(db: AsyncSession, principal: Principal, day: date) -> DayClose:
    s = await ledger.settings_row(db, principal.school_id)
    totals, counts = await _day_totals(db, day, day), await _counts(db, day, day)
    people = await academics.user_names(db, (r.actor_user_id for r in counts.values()))
    labels = {**ledger.METHOD_LABELS, "other": s.other_method_label or "Other"}
    methods = []
    for method in [m for m in labels if (day, m) in totals or (day, m) in counts]:
        n, received, back = totals.get((day, method), (0, 0, 0))
        r = counts.get((day, method))
        methods.append(
            DayMethod.model_validate(
                {
                    "method": method,
                    "label": labels[method],
                    "payments": n,
                    "received_minor": received,
                    "refunded_minor": back,
                    "expected_minor": received - back,
                    "counted_minor": r.counted_minor if r else None,
                    "difference_minor": r.counted_minor - (received - back) if r else None,
                    "note": r.note if r else None,
                    "counted_by_name": people.get(r.actor_user_id)
                    if r and r.actor_user_id
                    else None,
                    "counted_at": r.created_at if r else None,
                    "status": _close_status(received - back, r),
                }
            )
        )
    return DayClose(
        day=day,
        currency=s.currency,
        methods=methods,
        expected_minor=sum(m.expected_minor for m in methods),
    )


@router.get("/fees/reconciliation", response_model=DayClose)
async def day_close(
    day: date | None = None, principal: Principal = Depends(require(READ))
) -> DayClose:
    async with tenant(principal) as db:
        return await _close(db, principal, day or await ops.school_today(db, principal.school_id))


@router.post("/fees/reconciliation", response_model=DayClose)
async def count_day(body: CountInput, principal: Principal = Depends(require(RECORD))) -> DayClose:
    """Stores what was counted next to what the records say at that moment. A second count is a
    new entry: the first one stays."""
    async with tenant(principal) as db:
        if body.day > await ops.school_today(db, principal.school_id):
            raise AppError("future_day", "This day isn't over yet.", 422)
        n, received, back = (await _day_totals(db, body.day, body.day)).get(
            (body.day, body.method), (0, 0, 0)
        )
        expected = received - back
        if body.counted_minor != expected and len(body.note or "") < 3:
            raise AppError("note_required", "Explain the difference.", 422)
        db.add(
            FeeReconciliation(
                school_id=principal.school_id,
                day=body.day,
                method=body.method,
                expected_minor=expected,
                counted_minor=body.counted_minor,
                payment_count=n,
                details={"received_minor": received, "refunded_minor": back},
                note=body.note,
                actor_user_id=principal.user_id,
            )
        )
        await db.flush()
        audit(
            principal,
            db,
            "collections.counted",
            "fee_reconciliation",
            f"{body.day}:{body.method}",
            expected_minor=expected,
            counted_minor=body.counted_minor,
        )
        return await _close(db, principal, body.day)


# ---- reports ------------------------------------------------------------------------------------

Table = tuple[str, list[str], list[list[Any]], list[str]]


async def _dues(db: AsyncSession, today: date, section_id: uuid.UUID | None, late: bool) -> Table:
    a = ledger.applied()
    left = ledger.outstanding_expr(a)
    stmt = (
        select(FeeInvoice, left)
        .outerjoin(a, a.c.invoice_id == FeeInvoice.id)
        .where(left > 0)
        .order_by(FeeInvoice.due_on, FeeInvoice.number)
    )
    if late:
        stmt = stmt.where(FeeInvoice.due_on < today)
    if section_id:
        stmt = stmt.where(FeeInvoice.section_id == section_id)
    rows = (await db.execute(stmt.limit(20_000))).all()
    out: list[list[Any]] = [
        [
            i.snapshot["student_name"],
            i.snapshot["admission_number"],
            i.snapshot["section_label"],
            i.number,
            i.due_on,
            max((today - i.due_on).days, 0),
            plain(i.total_minor),
            plain(int(n)),
        ]
        for i, n in rows
    ]
    total = sum(int(n) for _, n in rows)
    return (
        "Overdue invoices" if late else "Outstanding invoices",
        ["Student", "Admission no.", "Class", "Invoice", "Due", "Days late", "Total", "To pay"],
        out,
        [f"Total to pay: {plain(total)}", "Class as printed on the invoice."],
    )


async def _billed(db: AsyncSession, start: date, end: date) -> Table:
    zone_day = FeeLedgerEntry.occurred_on
    rows = (
        await db.execute(
            select(FeeInvoice, zone_day)
            .join(FeeLedgerEntry, FeeLedgerEntry.invoice_id == FeeInvoice.id)
            .where(FeeLedgerEntry.entry_type != "cancellation", zone_day.between(start, end))
            .order_by(zone_day, FeeInvoice.number)
        )
    ).all()
    valid = sum(i.total_minor for i, _ in rows if i.status == "issued")
    valid = sum(i.total_minor for i, _ in rows if i.status == "issued")
    return (
        "Invoices issued",
        ["Issued", "Invoice", "Student", "Class", "Gross", "Concession", "Tax", "Total", "Status"],
        [
            [
                on,
                i.number,
                i.snapshot["student_name"],
                i.snapshot["section_label"],
                plain(i.gross_minor),
                plain(i.concession_minor),
                plain(i.tax_minor),
                plain(i.total_minor),
                i.status,
            ]
            for i, on in rows
        ],
        [f"Total, without cancelled: {plain(valid)}"],
    )


async def _collections(db: AsyncSession, start: date, end: date) -> Table:
    rows = (
        await db.execute(
            select(FeePayment, FeeReceipt.number, Student.full_name, Student.admission_number)
            .join(FeeReceipt, FeeReceipt.payment_id == FeePayment.id)
            .join(Student, Student.id == FeePayment.student_id)
            .where(FeePayment.confirmed_on.between(start, end))
            .order_by(FeePayment.confirmed_on, FeeReceipt.number)
        )
    ).all()
    return (
        "Payments received",
        ["Date", "Receipt", "Student", "Admission no.", "Method", "Reference", "Amount"],
        [
            [p.confirmed_on, n, name, adm, p.method_label, p.reference, plain(p.amount_minor)]
            for p, n, name, adm in rows
        ],
        [
            f"Total received: {plain(sum(p.amount_minor for p, *_ in rows))}",
            "Before refunds and reversals, which have their own report.",
        ],
    )


async def _daily(db: AsyncSession, start: date, end: date) -> Table:
    days: dict[date, list[int]] = defaultdict(lambda: [0, 0, 0])
    for (on, _), (n, received, back) in (await _day_totals(db, start, end)).items():
        for i, v in enumerate((n, received, back)):
            days[on][i] += v
    return (
        "Daily collections",
        ["Date", "Payments", "Received", "Given back", "Net"],
        [[d, n, plain(r), plain(b), plain(r - b)] for d, (n, r, b) in sorted(days.items())],
        [f"Net total: {plain(sum(r - b for _, r, b in days.values()))}"],
    )


async def _monthly(db: AsyncSession, start: date, end: date) -> Table:
    billed = await _billed_by_month(db, start, end)
    collected = await _collected_by_month(db, start, end)
    return (
        "Billed and collected by month",
        ["Month", "Billed", "Collected", "Difference"],
        [
            [
                m,
                plain(billed.get(m, 0)),
                plain(collected.get(m, 0)),
                plain(billed.get(m, 0) - collected.get(m, 0)),
            ]
            for m in sorted({*billed, *collected})
        ],
        [
            "Billed is after credit notes and cancellations; collected is after refunds and "
            "reversals. Opening balances are not included."
        ],
    )


async def _classes(db: AsyncSession, start: date, end: date, today: date) -> Table:
    a = ledger.applied()
    left = ledger.outstanding_expr(a)
    rows = (
        await db.execute(
            select(
                FeeInvoice.section_id,
                func.count(FeeInvoice.student_id.distinct()),
                func.sum(FeeInvoice.total_minor),
                func.sum(func.coalesce(a.c.paid, 0)),
                func.sum(func.coalesce(a.c.credited, 0)),
                func.sum(left),
                func.sum(left).filter(FeeInvoice.due_on < today),
            )
            .outerjoin(a, a.c.invoice_id == FeeInvoice.id)
            .where(FeeInvoice.status == "issued", FeeInvoice.issue_on.between(start, end))
            .group_by(FeeInvoice.section_id)
        )
    ).all()
    infos = await ops.section_infos(db, {r[0] for r in rows if r[0]})
    order = {i.id: n for n, i in enumerate(ops.sorted_sections(infos))}
    return (
        "Fees by class",
        ["Class", "Students", "Billed", "Paid", "Credited", "To pay", "Overdue"],
        [
            [infos[r[0]].label if r[0] else "No class", r[1], *(plain(int(v or 0)) for v in r[2:])]
            for r in sorted(rows, key=lambda r: order.get(r[0], 10_000))
        ],
        ["Invoices issued in this period, in the class the student was in when billed."],
    )


async def _categories(db: AsyncSession, start: date, end: date) -> Table:
    rows = (
        await db.execute(
            select(
                FeeInvoiceLine.category,
                FeeInvoiceLine.description,
                func.count(),
                func.sum(FeeInvoiceLine.gross_minor),
                func.sum(FeeInvoiceLine.concession_minor),
                func.sum(FeeInvoiceLine.tax_minor),
                func.sum(FeeInvoiceLine.total_minor),
            )
            .join(FeeInvoice, FeeInvoice.id == FeeInvoiceLine.invoice_id)
            .join(FeeLedgerEntry, FeeLedgerEntry.invoice_id == FeeInvoice.id)
            .where(
                FeeInvoice.status == "issued",
                FeeInvoice.kind != "late_fee",
                FeeLedgerEntry.entry_type != "cancellation",
                FeeLedgerEntry.occurred_on.between(start, end),
            )
            .group_by(FeeInvoiceLine.category, FeeInvoiceLine.description)
            .order_by(FeeInvoiceLine.category, FeeInvoiceLine.description)
        )
    ).all()
    late = await _sum(
        db,
        FeeInvoice.total_minor,
        FeeInvoice.status == "issued",
        FeeInvoice.kind == "late_fee",
        FeeInvoice.issue_on.between(start, end),
    )
    out: list[list[Any]] = [
        [c.capitalize(), d, n, *(plain(int(v)) for v in rest)] for c, d, n, *rest in rows
    ]
    if late:
        out.append(["Other", "Late fees", None, plain(late), plain(0), plain(0), plain(late)])
    return (
        "Billed by fee",
        ["Category", "Fee", "Lines", "Gross", "Concession", "Tax", "Total"],
        out,
        [
            "Payments settle whole invoices, not single fees, so there is no figure for what was "
            "collected per fee."
        ],
    )


async def _methods(db: AsyncSession, start: date, end: date, labels: dict[str, str]) -> Table:
    sums: dict[str, list[int]] = defaultdict(lambda: [0, 0, 0])
    for (_, method), values in (await _day_totals(db, start, end)).items():
        for i, v in enumerate(values):
            sums[method][i] += v
    return (
        "Collections by method",
        ["Method", "Payments", "Received", "Given back", "Net"],
        [
            [labels[m], n, plain(r), plain(b), plain(r - b)]
            for m, (n, r, b) in sorted(sums.items(), key=lambda x: -x[1][1])
        ],
        [],
    )


async def _concessions(db: AsyncSession, start: date, end: date) -> Table:
    rows = (
        await db.execute(
            select(FeeInvoice, FeeInvoiceLine.concessions)
            .join(FeeInvoiceLine, FeeInvoiceLine.invoice_id == FeeInvoice.id)
            .where(
                FeeInvoice.status == "issued",
                FeeInvoiceLine.concession_minor > 0,
                FeeInvoice.issue_on.between(start, end),
            )
            .order_by(FeeInvoice.number)
        )
    ).all()
    sums: dict[tuple[str, str], int] = defaultdict(int)
    invoices: dict[uuid.UUID, FeeInvoice] = {}
    for i, applied in rows:
        invoices[i.id] = i
        for c in applied:
            sums[(str(i.id), c["kind"])] += c["amount_minor"]
    out: list[list[Any]] = []
    for (invoice, kind), n in sums.items():
        inv = invoices[uuid.UUID(invoice)]
        out.append(
            [
                inv.issue_on,
                inv.number,
                inv.snapshot["student_name"],
                inv.snapshot["section_label"],
                f"{kind.capitalize()} concession",
                plain(n),
            ]
        )
    credits = (
        await db.execute(
            select(FeeAdjustment, FeeInvoice)
            .join(FeeInvoice, FeeInvoice.id == FeeAdjustment.invoice_id)
            .where(FeeAdjustment.status == "approved", FeeAdjustment.decided_on.between(start, end))
            .order_by(FeeAdjustment.number)
        )
    ).all()
    for a, inv in credits:
        label = "Waiver" if a.kind == "waiver" else "Credit note"
        out.append(
            [
                a.decided_on,
                a.number,
                inv.snapshot["student_name"],
                inv.snapshot["section_label"],
                f"{label} for {inv.number}",
                plain(a.amount_minor),
            ]
        )
    total = sum(sums.values()) + sum(a.amount_minor for a, _ in credits)
    return (
        "Concessions, waivers and credit notes",
        ["Date", "Document", "Student", "Class", "Kind", "Amount"],
        out,
        [f"Total: {plain(total)}"],
    )


async def _refunds(db: AsyncSession, start: date, end: date) -> Table:
    rows = await db.execute(
        select(FeeRefund)
        .where(FeeRefund.processed_on.between(start, end))
        .order_by(FeeRefund.processed_on, FeeRefund.number)
    )
    outs = await fee_views.refund_outs(db, list(rows.scalars()))
    return (
        "Refunds and reversals",
        ["Date", "Number", "Student", "Kind", "Method", "Reason", "Approved by", "Amount"],
        [
            [
                r.processed_on,
                r.number,
                r.student_name,
                r.kind.capitalize(),
                ledger.METHOD_LABELS.get(r.method, "Other"),
                r.reason,
                r.decided_by_name,
                plain(r.amount_minor),
            ]
            for r in outs
        ],
        [f"Total: {plain(sum(r.amount_minor for r in outs))}"],
    )


async def _reconciliation(
    db: AsyncSession, start: date, end: date, labels: dict[str, str]
) -> Table:
    totals, counts = await _day_totals(db, start, end), await _counts(db, start, end)
    words = {
        "open": "Not counted",
        "matched": "Matches",
        "difference": "Difference",
        "changed": "Records changed after the count",
    }
    out = []
    for key in sorted({*totals, *counts}):
        _, received, back = totals.get(key, (0, 0, 0))
        r = counts.get(key)
        out.append(
            [
                key[0],
                labels[key[1]],
                plain(received - back),
                plain(r.counted_minor) if r else None,
                plain(r.counted_minor - received + back) if r else None,
                words[_close_status(received - back, r)],
                r.note if r else None,
            ]
        )
    return (
        "Daily close",
        ["Date", "Method", "Records", "Counted", "Difference", "Status", "Note"],
        out,
        [],
    )


@router.get("/fees/reports/{kind}", response_model=Report)
async def finance_report(
    kind: ReportKind,
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    section_id: uuid.UUID | None = None,
    format: Literal["json", "csv", "pdf"] = "json",
    principal: Principal = Depends(require(READ)),
) -> Report | Response:
    async with tenant(principal) as db:
        s = await ledger.settings_row(db, principal.school_id)
        today = await ops.school_today(db, principal.school_id)
        _, year_start = ledger.financial_year(s, today)
        start, end = ops.date_range(date_from or (None if date_to else year_start), date_to, today)
        if section_id and await db.get(Section, section_id) is None:
            raise NotFoundError("That class section doesn't exist.")
        labels = {**ledger.METHOD_LABELS, "other": s.other_method_label or "Other"}
        build: dict[str, Callable[[], Any]] = {
            "outstanding": lambda: _dues(db, today, section_id, False),
            "overdue": lambda: _dues(db, today, section_id, True),
            "billed": lambda: _billed(db, start, end),
            "collections": lambda: _collections(db, start, end),
            "daily": lambda: _daily(db, start, end),
            "monthly": lambda: _monthly(db, start, end),
            "classes": lambda: _classes(db, start, end, today),
            "categories": lambda: _categories(db, start, end),
            "methods": lambda: _methods(db, start, end, labels),
            "concessions": lambda: _concessions(db, start, end),
            "refunds": lambda: _refunds(db, start, end),
            "reconciliation": lambda: _reconciliation(db, start, end, labels),
        }
        title, columns, rows, notes = await build[kind]()
        now_only = kind in ("outstanding", "overdue")
        audit(principal, db, "report.generated", "report", f"fees.{kind}", format=format)
        assert principal.membership is not None
        report = Report(
            kind=f"fees-{kind}",
            title=title,
            subtitle=f"As of {today}" if now_only else f"{start} to {end}",
            school_name=principal.membership.school_name,
            generated_at=datetime.now(UTC),
            columns=columns,
            rows=[[v.isoformat() if isinstance(v, date) else v for v in r] for r in rows],
            notes=[*notes, f"Amounts in {s.currency}."],
        )
    name = f"fees-{kind}-{today:%Y%m%d}"
    if format == "csv":
        return csvio.csv_response(f"{name}.csv", report.columns, report.rows)
    if format == "pdf":
        if len(report.rows) > 3000:
            raise AppError("too_many_rows", "Choose a shorter period, or download the CSV.", 422)
        await _limit(principal)
        return await _pdf(lambda: finance_pdf.table_report(report), name)
    return report


# ---- documents ----------------------------------------------------------------------------------


async def _limit(p: Principal) -> None:
    if not (await ratelimit.hit("fee_pdf", str(p.user_id), 120, 3600)).allowed:
        raise AppError("rate_limited", "Too many downloads. Try again later.", 429)


async def _pdf(render: Callable[[], bytes], name: str) -> Response:
    data = await asyncio.to_thread(render)
    safe = "".join(c if c.isascii() and (c.isalnum() or c in "-_") else "-" for c in name)
    return Response(
        content=data,
        media_type="application/pdf",
        headers={
            "Content-Disposition": f'attachment; filename="{safe}.pdf"',
            "Cache-Control": "private, no-store",
        },
    )


def _staff(p: Principal) -> bool:
    return MANAGE in p.permissions


async def _require_family(db: AsyncSession, p: Principal, student_id: uuid.UUID) -> None:
    """Office staff see every student; a guardian only a verified child; anyone else nothing."""
    if _staff(p):
        if await db.get(Student, student_id) is None:
            raise NotFoundError
    elif "fees.read.linked_children" in p.permissions:
        await ops.require_linked_student(db, p, student_id)
    else:
        raise NotFoundError


@router.get("/fee-documents/invoices/{invoice_id}/pdf")
async def invoice_pdf(invoice_id: uuid.UUID, principal: Principal = Depends(require())) -> Response:
    await _limit(principal)
    async with tenant(principal) as db:
        if _staff(principal):
            inv = await ledger.get_invoice(db, invoice_id)
        elif "fees.read.linked_children" in principal.permissions:
            inv = await linked_invoice(db, principal, invoice_id)
        else:
            raise NotFoundError
        detail = await invoice_detail(db, inv)
        today = await ops.school_today(db, principal.school_id)
        audit(principal, db, "invoice.downloaded", "fee_invoice", inv.id)
        created, head = inv.issued_at or inv.created_at, inv.snapshot
    return await _pdf(
        lambda: finance_pdf.invoices([(detail, head)], created, today),
        f"invoice-{inv.number or 'draft'}",
    )


@router.get("/fee-documents/receipts/{receipt_id}/pdf")
async def receipt_pdf(receipt_id: uuid.UUID, principal: Principal = Depends(require())) -> Response:
    await _limit(principal)
    async with tenant(principal) as db:
        r = await db.get(FeeReceipt, receipt_id)
        if r is None:
            raise NotFoundError("That receipt doesn't exist.")
        await _require_family(db, principal, r.student_id)
        audit(principal, db, "receipt.downloaded", "fee_receipt", r.id)
    return await _pdf(
        lambda: finance_pdf.receipts(
            [(r.number, r.amount_minor, r.issued_on, r.document)], r.created_at
        ),
        f"receipt-{r.number}",
    )


@router.get("/fee-documents/receipts/pdf")
async def receipts_pdf(day: date, principal: Principal = Depends(require(RECORD))) -> Response:
    """Every receipt issued on one day, for printing."""
    await _limit(principal)
    async with tenant(principal) as db:
        rows = list(
            (
                await db.execute(
                    select(FeeReceipt)
                    .where(FeeReceipt.issued_on == day)
                    .order_by(FeeReceipt.created_at, FeeReceipt.number)
                    .limit(301)
                )
            ).scalars()
        )
        if not rows:
            raise NotFoundError("No receipts were issued on that day.")
        if len(rows) > 300:
            raise AppError("too_many", "More than 300 receipts: download them one by one.", 422)
        audit(principal, db, "receipts.downloaded", "fee_receipt", None, receipts=len(rows))
    return await _pdf(
        lambda: finance_pdf.receipts(
            [(r.number, r.amount_minor, r.issued_on, r.document) for r in rows],
            rows[-1].created_at,
        ),
        f"receipts-{day}",
    )


@router.get("/fee-documents/statements/{student_id}/pdf")
async def statement_pdf(
    student_id: uuid.UUID,
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    principal: Principal = Depends(require()),
) -> Response:
    """The account of one student. Without dates: the financial year so far."""
    await _limit(principal)
    async with tenant(principal) as db:
        await _require_family(db, principal, student_id)
        s = await ledger.settings_row(db, principal.school_id)
        today = await ops.school_today(db, principal.school_id)
        _, year_start = ledger.financial_year(s, date_to or today)
        start, end = ops.date_range(date_from or year_start, date_to, today)
        lines = await fee_views.ledger_lines(db, student_id, start, end)
        before = await _sum(
            db,
            FeeLedgerEntry.amount_minor,
            FeeLedgerEntry.student_id == student_id,
            FeeLedgerEntry.occurred_on < start,
        )
        head = await ledger.letterhead(db, s, student_id)
        # In the order of the dates printed, so the balance adds up line by line.
        running = before
        lines.sort(key=lambda x: (x.occurred_on, x.recorded_at))
        for x in lines:
            running += x.amount_minor
            x.balance_minor = running
        audit(principal, db, "statement.downloaded", "student", student_id)
    return await _pdf(
        lambda: finance_pdf.statement(head, lines, before, start, end, datetime.now(UTC)),
        f"statement-{head['admission_number']}-{start}-{end}",
    )


@router.get("/fee-documents/concessions/{concession_id}/pdf")
async def concession_pdf(
    concession_id: uuid.UUID, principal: Principal = Depends(require(MANAGE))
) -> Response:
    await _limit(principal)
    async with tenant(principal) as db:
        c = await db.get(FeeConcession, concession_id)
        if c is None:
            raise NotFoundError("That concession doesn't exist.")
        s = await ledger.settings_row(db, principal.school_id)
        out = (await fee_views.concession_outs(db, [c]))[0]
        head = await ledger.letterhead(db, s, c.student_id)
        audit(principal, db, "concession.downloaded", "fee_concession", c.id)
    return await _pdf(
        lambda: finance_pdf.concession(head, out, c.updated_at), f"concession-{c.id.hex[:8]}"
    )
