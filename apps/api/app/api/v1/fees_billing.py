"""Daily finance work: student accounts, invoices, credit notes, payments and refunds.

The accountant prepares and records (`fees.manage`, `fees.record_payments`); credits, waivers and
refunds wait for `fees.approve`. Nothing here edits or deletes a financial record: every
correction is a new, linked one (services/ledger.py).
"""

import hashlib
import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.fees_setup import APPROVE, MANAGE, audit, second_person, student_search
from app.api.v1.school import tenant
from app.auth.principal import Principal, require
from app.core.errors import AppError, NotFoundError
from app.integrations.payments.base import PaymentProviderError
from app.models import (
    Enrollment,
    FeeAccount,
    FeeAdjustment,
    FeeAllocation,
    FeeAssignment,
    FeeConcession,
    FeeHead,
    FeeInvoice,
    FeeInvoiceLine,
    FeeLedgerEntry,
    FeePayment,
    FeeReceipt,
    FeeRefund,
    PaymentEvent,
    PaymentOrder,
    Section,
    Student,
)
from app.schemas.common import Page
from app.schemas.finance import (
    AccountRow,
    AdjustmentInput,
    AdjustmentOut,
    AdjustmentStatus,
    BulkResult,
    Decision,
    FeeReason,
    GatewayActivity,
    GatewayCheck,
    GenerateInput,
    GenerateResult,
    InvoiceDetail,
    InvoiceEntry,
    InvoiceIds,
    InvoiceInput,
    InvoiceLineOut,
    InvoiceList,
    InvoiceOut,
    InvoiceStatus,
    OpeningBalanceInput,
    OrderRow,
    PauseInput,
    PaymentDecision,
    PaymentDetail,
    PaymentEventOut,
    PaymentInput,
    PaymentMethod,
    PaymentOut,
    PaymentStatus,
    RefundDecision,
    RefundInput,
    RefundOut,
    RefundStatus,
    RemindInput,
    RemindResult,
    StudentAccount,
)
from app.services import academics, billing, checkout, fee_views, ledger, money, ops
from app.services.jobs import enqueue
from app.services.ledger import By

router = APIRouter(prefix="/fees", tags=["fee accounts"])
RECORD = "fees.record_payments"


def by(p: Principal) -> By:
    assert p.membership is not None
    return By(p.user_id, p.membership.role.value, "staff")


async def _student(db: AsyncSession, student_id: uuid.UUID) -> Student:
    s = await db.get(Student, student_id)
    if s is None:
        raise NotFoundError("That student doesn't exist.")
    return s


def _money_conflict(exc: DBAPIError) -> AppError:
    """The database's own rules, when two people act at once."""
    return ops.conflict(
        exc,
        {
            "uq_fee_invoices_installment": (
                "already_invoiced",
                "One of these installments was just invoiced. Refresh the page.",
            ),
            "guard_fee_": ("changed_meanwhile", "This account just changed. Refresh the page."),
        },
    )


# ---- accounts ------------------------------------------------------------------------------------


@router.get("/accounts", response_model=Page[AccountRow])
async def list_accounts(
    q: str | None = Query(None, max_length=80),
    class_id: uuid.UUID | None = None,
    section_id: uuid.UUID | None = None,
    show: Literal["all", "due", "overdue", "credit", "no_plan"] = "all",
    page: int = Query(1, ge=1, le=10_000),
    page_size: int = Query(25, ge=1, le=100),
    principal: Principal = Depends(require(MANAGE)),
) -> Page[AccountRow]:
    async with tenant(principal) as db:
        today = await ops.school_today(db, principal.school_id)
        balances = (
            select(
                FeeLedgerEntry.student_id, func.sum(FeeLedgerEntry.amount_minor).label("balance")
            )
            .group_by(FeeLedgerEntry.student_id)
            .subquery()
        )
        a = ledger.applied()
        left = ledger.outstanding_expr(a)
        late = (
            select(FeeInvoice.student_id, func.sum(left).label("overdue"))
            .outerjoin(a, a.c.invoice_id == FeeInvoice.id)
            .where(FeeInvoice.status == "issued", FeeInvoice.due_on < today, left > 0)
            .group_by(FeeInvoice.student_id)
            .subquery()
        )
        plans = (
            select(FeeAssignment.student_id, func.count().label("plans"))
            .where(FeeAssignment.status == "active")
            .group_by(FeeAssignment.student_id)
            .subquery()
        )
        balance = func.coalesce(balances.c.balance, 0)
        overdue = func.coalesce(late.c.overdue, 0)
        n_plans = func.coalesce(plans.c.plans, 0)
        stmt = (
            select(Student, balance, overdue, n_plans)
            .outerjoin(balances, balances.c.student_id == Student.id)
            .outerjoin(late, late.c.student_id == Student.id)
            .outerjoin(plans, plans.c.student_id == Student.id)
        )
        if show == "no_plan":
            stmt = stmt.where(Student.status == "active", n_plans == 0)
        elif show == "all":
            # Someone who left stays listed while money is open either way.
            stmt = stmt.where(or_(Student.status == "active", balance != 0))
        else:
            stmt = stmt.where({"due": balance > 0, "overdue": overdue > 0}.get(show, balance < 0))
        if q and q.strip():
            stmt = stmt.where(student_search(q))
        if section_id or class_id:
            placed = select(Enrollment.student_id).where(Enrollment.status == "active")
            if section_id:
                placed = placed.where(Enrollment.section_id == section_id)
            else:
                placed = placed.join(Section, Section.id == Enrollment.section_id).where(
                    Section.class_id == class_id
                )
            stmt = stmt.where(Student.id.in_(placed))
        total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
        rows = (
            await db.execute(
                stmt.order_by(func.lower(Student.full_name), Student.id)
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
        labels = await ledger.section_labels(db, (r[0].id for r in rows))
        return Page(
            items=[
                AccountRow(
                    student_id=s.id,
                    student_name=s.full_name,
                    admission_number=s.admission_number,
                    section_label=labels[s.id][1] if s.id in labels else None,
                    plans=n,
                    balance_minor=int(b),
                    overdue_minor=int(o),
                )
                for s, b, o, n in rows
            ],
            total=total,
            page=page,
            page_size=page_size,
        )


@router.get("/accounts/{student_id}", response_model=StudentAccount)
async def get_account(
    student_id: uuid.UUID, principal: Principal = Depends(require(MANAGE))
) -> StudentAccount:
    async with tenant(principal) as db:
        student = await _student(db, student_id)
        s = await ledger.settings_row(db, principal.school_id)
        today = await ops.school_today(db, principal.school_id)
        invoices = await fee_views.invoice_outs(
            db, await fee_views.student_invoices(db, student_id), today
        )
        payments = await db.execute(
            select(FeePayment)
            .where(FeePayment.student_id == student_id)
            .order_by(FeePayment.received_on.desc(), FeePayment.created_at.desc())
        )
        concessions = await db.execute(
            select(FeeConcession)
            .where(FeeConcession.student_id == student_id)
            .order_by(FeeConcession.created_at.desc())
        )
        account = await db.get(FeeAccount, (principal.school_id, student_id))
        labels = await ledger.section_labels(db, [student_id])
        return StudentAccount(
            student_id=student.id,
            student_name=student.full_name,
            admission_number=student.admission_number,
            section_label=labels[student_id][1] if student_id in labels else None,
            student_category=account.student_category if account else None,
            admission_category=account.admission_category if account else None,
            summary=await fee_views.summary(db, student_id, invoices, s.currency, today),
            assignments=await fee_views.assignment_outs(db, student_id),
            concessions=await fee_views.concession_outs(db, list(concessions.scalars())),
            invoices=invoices,
            payments=await fee_views.payment_outs(db, list(payments.scalars())),
            ledger=await fee_views.ledger_lines(db, student_id),
        )


# ---- invoices ------------------------------------------------------------------------------------


@router.get("/invoices", response_model=InvoiceList)
async def list_invoices(
    q: str | None = Query(None, max_length=80),
    status: InvoiceStatus | Literal["unpaid"] | None = None,
    class_id: uuid.UUID | None = None,
    section_id: uuid.UUID | None = None,
    plan_id: uuid.UUID | None = None,
    due_from: date | None = None,
    due_to: date | None = None,
    page: int = Query(1, ge=1, le=10_000),
    page_size: int = Query(25, ge=1, le=100),
    principal: Principal = Depends(require(MANAGE)),
) -> InvoiceList:
    async with tenant(principal) as db:
        today = await ops.school_today(db, principal.school_id)
        a = ledger.applied()
        left = ledger.outstanding_expr(a)
        stmt = (
            select(FeeInvoice, left.label("left"))
            .join(Student, Student.id == FeeInvoice.student_id)
            .outerjoin(a, a.c.invoice_id == FeeInvoice.id)
        )
        if status == "unpaid":
            stmt = stmt.where(left > 0)
        elif status:
            stmt = stmt.where(ledger.status_expr(a, today) == status)
        if q and q.strip():
            stmt = stmt.where(or_(student_search(q), FeeInvoice.number.ilike(f"%{q.strip()}%")))
        if section_id:
            stmt = stmt.where(FeeInvoice.section_id == section_id)
        elif class_id:
            stmt = stmt.where(
                FeeInvoice.section_id.in_(select(Section.id).where(Section.class_id == class_id))
            )
        if plan_id:
            stmt = stmt.where(
                FeeInvoice.assignment_id.in_(
                    select(FeeAssignment.id).where(FeeAssignment.plan_id == plan_id)
                )
            )
        if due_from:
            stmt = stmt.where(FeeInvoice.due_on >= due_from)
        if due_to:
            stmt = stmt.where(FeeInvoice.due_on <= due_to)
        sub = stmt.subquery()
        count, total, owed = (
            await db.execute(
                select(
                    func.count(),
                    func.coalesce(func.sum(sub.c.total_minor), 0),
                    func.coalesce(func.sum(sub.c.left), 0),
                )
            )
        ).one()
        rows = await db.execute(
            stmt.order_by(FeeInvoice.due_on.desc(), FeeInvoice.number.desc(), FeeInvoice.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return InvoiceList(
            items=await fee_views.invoice_outs(db, [r[0] for r in rows.all()], today),
            total=count,
            page=page,
            page_size=page_size,
            total_minor=int(total),
            outstanding_minor=int(owed),
        )


async def invoice_detail(db: AsyncSession, inv: FeeInvoice) -> InvoiceDetail:
    today = await ops.school_today(db, inv.school_id)
    lines = (
        await db.execute(
            select(FeeInvoiceLine)
            .where(FeeInvoiceLine.invoice_id == inv.id)
            .order_by(FeeInvoiceLine.position)
        )
    ).scalars()
    entries = (
        await db.execute(
            select(FeeAllocation, FeeReceipt.number, FeeAdjustment)
            .outerjoin(FeeReceipt, FeeReceipt.payment_id == FeeAllocation.payment_id)
            .outerjoin(FeeAdjustment, FeeAdjustment.id == FeeAllocation.adjustment_id)
            .where(FeeAllocation.invoice_id == inv.id)
            .order_by(FeeAllocation.created_at, FeeAllocation.id)
        )
    ).all()

    def label(a: FeeAllocation, receipt: str | None, adj: FeeAdjustment | None) -> str:
        names = {"credit_note": "Credit note", "waiver": "Waiver", "opening_credit": "Credit"}
        what = f"Receipt {receipt}" if receipt else "Credit"
        if adj:
            what = f"{names[adj.kind]} {adj.number}"
        return {"refund": f"Refunded: {what}", "released": f"Moved away: {what}"}.get(a.cause, what)

    return InvoiceDetail(
        invoice=(await fee_views.invoice_outs(db, [inv], today))[0],
        academic_year=inv.snapshot["academic_year"],
        plan=inv.snapshot["plan"],
        gross_minor=inv.gross_minor,
        concession_minor=inv.concession_minor,
        tax_minor=inv.tax_minor,
        tax_label=inv.snapshot["tax_label"],
        note=inv.note,
        lines=[
            InvoiceLineOut.model_validate({k: getattr(x, k) for k in InvoiceLineOut.model_fields})
            for x in lines
        ],
        entries=[
            InvoiceEntry(at=a.created_at, label=label(a, n, adj), amount_minor=a.amount_minor)
            for a, n, adj in entries
        ],
        issued_at=inv.issued_at,
        cancelled_at=inv.cancelled_at,
        cancel_reason=inv.cancel_reason,
    )


@router.get("/invoices/{invoice_id}", response_model=InvoiceDetail)
async def get_invoice(
    invoice_id: uuid.UUID, principal: Principal = Depends(require(MANAGE))
) -> InvoiceDetail:
    async with tenant(principal) as db:
        return await invoice_detail(db, await ledger.get_invoice(db, invoice_id))


@router.post("/invoices", response_model=InvoiceDetail, status_code=201)
async def create_invoice(
    body: InvoiceInput, principal: Principal = Depends(require(MANAGE))
) -> InvoiceDetail:
    async with tenant(principal) as db:
        await _student(db, body.student_id)
        s = await ledger.settings_row(db, principal.school_id)
        year = await ops.resolve_year(db, None)
        assert year is not None
        today = await ops.school_today(db, principal.school_id)
        if body.due_on < today:
            raise AppError("due_in_past", "The due date can't be in the past.", 422)
        await ledger.lock_accounts(db, principal.school_id, [body.student_id])
        heads = {
            h.id: h
            for h in (
                await db.execute(
                    select(FeeHead).where(
                        FeeHead.id.in_([x.head_id for x in body.lines]), FeeHead.status == "active"
                    )
                )
            ).scalars()
        }
        if any(x.head_id not in heads for x in body.lines):
            raise AppError("unknown_head", "One of these fees doesn't exist or is archived.", 422)
        charges = [
            money.Charge(h.id, x.description or h.name, h.category, x.amount_minor, h.tax_rate_bp)
            for x in body.lines
            for h in [heads[x.head_id]]
        ]
        given = (
            (await billing.reliefs(db, [body.student_id], today)).get(body.student_id, [])
            if body.apply_concessions
            else []
        )
        inv = await billing.create_invoice(
            db,
            s,
            student_id=body.student_id,
            year_id=year.id,
            kind="individual",
            title=body.title,
            issue_on=today,
            due_on=body.due_on,
            lines=money.calculate(charges, given),
            by=by(principal),
            note=body.note,
        )
        if body.issue:
            await ledger.issue(db, s, inv, by(principal))
            await ledger.settle(db, inv.student_id)
        audit(
            principal,
            db,
            "invoice.issued" if body.issue else "invoice.drafted",
            "fee_invoice",
            inv.id,
            total_minor=inv.total_minor,
            number=inv.number,
        )
        return await invoice_detail(db, inv)


@router.post("/opening-balances", response_model=InvoiceDetail, status_code=201)
async def opening_balance(
    body: OpeningBalanceInput, principal: Principal = Depends(require(APPROVE))
) -> InvoiceDetail:
    """Dues from before SchoolOS, as one issued document. (A credit brought forward is an
    `opening_credit` adjustment.)"""
    async with tenant(principal) as db:
        await _student(db, body.student_id)
        s = await ledger.settings_row(db, principal.school_id)
        year = await ops.resolve_year(db, None)
        assert year is not None
        await ledger.lock_accounts(db, principal.school_id, [body.student_id])
        exists = await db.execute(
            select(FeeInvoice.id).where(
                FeeInvoice.student_id == body.student_id,
                FeeInvoice.kind == "opening",
                FeeInvoice.status != "cancelled",
            )
        )
        if exists.first():
            raise AppError(
                "opening_exists",
                "This student already has an opening balance. Cancel it first.",
                409,
            )
        today = await ops.school_today(db, principal.school_id)
        line = money.Line(money.Charge(None, "Balance brought forward", "other", body.amount_minor))
        inv = await billing.create_invoice(
            db,
            s,
            student_id=body.student_id,
            year_id=year.id,
            kind="opening",
            title="Balance brought forward",
            issue_on=min(today, body.due_on),
            due_on=body.due_on,
            lines=[line],
            by=by(principal),
            note=body.note,
        )
        await ledger.issue(db, s, inv, by(principal))
        await ledger.settle(db, inv.student_id)
        audit(
            principal,
            db,
            "invoice.opening_balance",
            "fee_invoice",
            inv.id,
            amount_minor=body.amount_minor,
        )
        return await invoice_detail(db, inv)


@router.post("/invoices/generate", response_model=GenerateResult)
async def generate_invoices(
    body: GenerateInput, principal: Principal = Depends(require(MANAGE))
) -> GenerateResult:
    try:
        async with tenant(principal) as db:
            s = await ledger.settings_row(db, principal.school_id)
            today = await ops.school_today(db, principal.school_id)
            sections = {body.section_id} if body.section_id else None
            if sections is None and body.class_id:
                sections = set(
                    (
                        await db.execute(
                            select(Section.id).where(Section.class_id == body.class_id)
                        )
                    ).scalars()
                )
            up_to = body.up_to or today

            async def find(
                students: Sequence[uuid.UUID] | None,
            ) -> dict[uuid.UUID, list[billing.Due]]:
                return await billing.unbilled(
                    db,
                    up_to,
                    plan_id=body.plan_id,
                    section_ids=sections,
                    students=students,
                    rebill_cancelled=body.rebill_cancelled,
                )

            due = await find(body.student_ids)
            if body.preview:
                given = await billing.reliefs(db, due, today)
                return GenerateResult(
                    preview=True,
                    students=len(due),
                    invoices=sum(len(v) for v in due.values()),
                    total_minor=billing.estimate(due, given),
                    remaining=0,
                )
            batch = list(due)[: billing.BATCH_STUDENTS]
            if not batch:
                return GenerateResult(
                    preview=False, students=0, invoices=0, total_minor=0, remaining=0
                )
            await ledger.lock_accounts(db, principal.school_id, batch)
            again = await find(batch)  # someone may have billed them while we waited
            count, total = await billing.generate(db, s, again, issue=body.issue, by=by(principal))
            audit(
                principal,
                db,
                "invoices.generated",
                "fee_invoice",
                None,
                invoices=count,
                total_minor=total,
                issued=body.issue,
                up_to=up_to.isoformat(),
            )
            return GenerateResult(
                preview=False,
                students=len(again),
                invoices=count,
                total_minor=total,
                remaining=len(due) - len(batch),
            )
    except IntegrityError as exc:
        raise _money_conflict(exc) from exc


@router.post("/invoices/issue", response_model=BulkResult)
async def issue_invoices(
    body: InvoiceIds, principal: Principal = Depends(require(MANAGE))
) -> BulkResult:
    """Issues drafts: they get their number and count from now on. Anything else is skipped."""
    async with tenant(principal) as db:
        s = await ledger.settings_row(db, principal.school_id)
        owners = (
            await db.execute(
                select(FeeInvoice.student_id).where(FeeInvoice.id.in_(body.invoice_ids))
            )
        ).scalars()
        students = set(owners)
        await ledger.lock_accounts(db, principal.school_id, students)
        drafts = list(
            (
                await db.execute(
                    select(FeeInvoice)
                    .where(FeeInvoice.id.in_(body.invoice_ids), FeeInvoice.status == "draft")
                    .order_by(FeeInvoice.due_on, FeeInvoice.created_at, FeeInvoice.id)
                )
            ).scalars()
        )
        for inv in drafts:
            await ledger.issue(db, s, inv, by(principal))
            audit(principal, db, "invoice.issued", "fee_invoice", inv.id, number=inv.number)
        for student in students:
            await ledger.settle(db, student)
        return BulkResult(done=len(drafts), skipped=len(set(body.invoice_ids)) - len(drafts))


@router.post("/invoices/{invoice_id}/cancel", response_model=InvoiceDetail)
async def cancel_invoice(
    invoice_id: uuid.UUID, body: FeeReason, principal: Principal = Depends(require(MANAGE))
) -> InvoiceDetail:
    """A draft can be dropped by anyone who prepares invoices; an issued one needs approval
    rights. It stays on record with its number, and what was paid becomes credit."""
    async with tenant(principal) as db:
        inv = await ledger.get_invoice(db, invoice_id)
        if inv.status == "issued" and APPROVE not in principal.permissions:
            raise AppError(
                "approval_needed", "Only an administrator can cancel an issued invoice.", 403
            )
        pending = await db.execute(
            select(FeeAdjustment.id).where(
                FeeAdjustment.invoice_id == inv.id, FeeAdjustment.status == "pending"
            )
        )
        if pending.first():
            raise AppError("credit_pending", "Decide the open credit request first.", 409)
        await ledger.cancel_invoice(db, inv, body.reason, by(principal))
        audit(
            principal,
            db,
            "invoice.cancelled",
            "fee_invoice",
            inv.id,
            number=inv.number,
            reason=body.reason,
        )
        return await invoice_detail(db, inv)


@router.post("/invoices/{invoice_id}/reminders", response_model=InvoiceOut)
async def pause_reminders(
    invoice_id: uuid.UUID, body: PauseInput, principal: Principal = Depends(require(MANAGE))
) -> InvoiceOut:
    async with tenant(principal) as db:
        inv = await ledger.get_invoice(db, invoice_id)
        inv.reminders_paused = body.paused
        audit(principal, db, "invoice.reminders_changed", "fee_invoice", inv.id, paused=body.paused)
        await db.flush()
        today = await ops.school_today(db, principal.school_id)
        return (await fee_views.invoice_outs(db, [inv], today))[0]


@router.post("/reminders", response_model=RemindResult)
async def remind(
    body: RemindInput, principal: Principal = Depends(require(MANAGE))
) -> RemindResult:
    """Queues one reminder per invoice, at most once a day each."""
    async with tenant(principal) as db:
        today = await ops.school_today(db, principal.school_id)
        a = ledger.applied()
        stmt = (
            select(FeeInvoice.id)
            .outerjoin(a, a.c.invoice_id == FeeInvoice.id)
            .where(ledger.outstanding_expr(a) > 0, FeeInvoice.reminders_paused.is_(False))
        )
        if body.invoice_ids:
            stmt = stmt.where(FeeInvoice.id.in_(body.invoice_ids))
        else:
            stmt = stmt.where(FeeInvoice.due_on < today)
        ids = list((await db.execute(stmt.limit(2000))).scalars())
        for i in ids:
            await enqueue(
                db,
                principal.school_id,
                "fee.reminder",
                {"invoice_id": str(i), "day": today.isoformat()},
                key=f"fee.reminder:{i}:{today}",
            )
        audit(principal, db, "fee_reminders.queued", "fee_invoice", None, invoices=len(ids))
        return RemindResult(queued=len(ids))


# ---- credit notes and waivers --------------------------------------------------------------------


@router.get("/adjustments", response_model=list[AdjustmentOut])
async def list_adjustments(
    status: AdjustmentStatus | None = None,
    student_id: uuid.UUID | None = None,
    limit: int = Query(100, ge=1, le=300),
    principal: Principal = Depends(require(MANAGE)),
) -> list[AdjustmentOut]:
    async with tenant(principal) as db:
        stmt = select(FeeAdjustment)
        if status:
            stmt = stmt.where(FeeAdjustment.status == status)
        if student_id:
            stmt = stmt.where(FeeAdjustment.student_id == student_id)
        rows = await db.execute(stmt.order_by(FeeAdjustment.created_at.desc()).limit(limit))
        return await fee_views.adjustment_outs(db, list(rows.scalars()))


@router.post("/adjustments", response_model=AdjustmentOut, status_code=201)
async def request_adjustment(
    body: AdjustmentInput, principal: Principal = Depends(require(MANAGE))
) -> AdjustmentOut:
    async with tenant(principal) as db:
        await _student(db, body.student_id)
        await ledger.lock_accounts(db, principal.school_id, [body.student_id])
        s = await ledger.settings_row(db, principal.school_id)
        if body.invoice_id:
            inv = await ledger.get_invoice(db, body.invoice_id)
            if inv.student_id != body.student_id:
                raise NotFoundError("That invoice doesn't exist.")
            if inv.status != "issued":
                raise AppError("invoice_not_open", "Only an issued invoice can be credited.", 409)
            if body.amount_minor > await ledger.creditable(db, inv):
                raise AppError("credit_too_high", "This is more than the invoice.", 409)
        adj = FeeAdjustment(
            school_id=principal.school_id,
            currency=s.currency,
            requested_by=principal.user_id,
            **body.model_dump(),
        )
        db.add(adj)
        await db.flush()
        await db.refresh(adj)
        audit(
            principal,
            db,
            "adjustment.requested",
            "fee_adjustment",
            adj.id,
            adjustment=adj.kind,
            amount_minor=adj.amount_minor,
        )
        return (await fee_views.adjustment_outs(db, [adj]))[0]


@router.post("/adjustments/{adjustment_id}/decide", response_model=AdjustmentOut)
async def decide_adjustment(
    adjustment_id: uuid.UUID, body: Decision, principal: Principal = Depends(require(APPROVE))
) -> AdjustmentOut:
    async with tenant(principal) as db:
        adj = await db.get(FeeAdjustment, adjustment_id)
        if adj is None:
            raise NotFoundError("That request doesn't exist.")
        await ledger.lock_accounts(db, principal.school_id, [adj.student_id])
        await db.refresh(adj, with_for_update=True)
        if adj.status != "pending":
            raise AppError("already_decided", "This request has already been decided.", 409)
        s = await ledger.settings_row(db, principal.school_id)
        second_person(s, principal, adj.requested_by)
        if body.approve:
            await ledger.approve_adjustment(db, s, adj, by(principal), body.note)
        else:
            adj.status, adj.decided_by = "rejected", principal.user_id
            adj.decided_at, adj.decision_note = datetime.now(UTC), body.note
            await db.flush()
        audit(
            principal,
            db,
            f"adjustment.{adj.status}",
            "fee_adjustment",
            adj.id,
            number=adj.number,
            amount_minor=adj.amount_minor,
        )
        return (await fee_views.adjustment_outs(db, [adj]))[0]


# ---- payments ------------------------------------------------------------------------------------


@router.get("/payments", response_model=Page[PaymentOut])
async def list_payments(
    q: str | None = Query(None, max_length=80),
    status: PaymentStatus | None = None,
    method: PaymentMethod | None = None,
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    page: int = Query(1, ge=1, le=10_000),
    page_size: int = Query(25, ge=1, le=100),
    principal: Principal = Depends(require(RECORD)),
) -> Page[PaymentOut]:
    async with tenant(principal) as db:
        stmt = select(FeePayment).join(Student, Student.id == FeePayment.student_id)
        if status:
            stmt = stmt.where(FeePayment.status == status)
        if method:
            stmt = stmt.where(FeePayment.method == method)
        if date_from:
            stmt = stmt.where(FeePayment.received_on >= date_from)
        if date_to:
            stmt = stmt.where(FeePayment.received_on <= date_to)
        if q and q.strip():
            receipts = select(FeeReceipt.payment_id).where(
                FeeReceipt.number.ilike(f"%{q.strip()}%"), FeeReceipt.payment_id.is_not(None)
            )
            stmt = stmt.where(
                or_(
                    student_search(q),
                    FeePayment.reference.ilike(f"%{q.strip()}%"),
                    FeePayment.id.in_(receipts),
                )
            )
        total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
        rows = await db.execute(
            stmt.order_by(FeePayment.received_on.desc(), FeePayment.created_at.desc())
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
        return Page(
            items=await fee_views.payment_outs(db, list(rows.scalars())),
            total=total,
            page=page,
            page_size=page_size,
        )


async def _payment(db: AsyncSession, payment_id: uuid.UUID, *, lock: bool = False) -> FeePayment:
    p = await db.get(FeePayment, payment_id)
    if p is None:
        raise NotFoundError("That payment doesn't exist.")
    if lock:
        await ledger.lock_accounts(db, p.school_id, [p.student_id])
        await db.refresh(p, with_for_update=True)
    return p


async def payment_detail(db: AsyncSession, p: FeePayment) -> PaymentDetail:
    people = await academics.user_names(db, [p.recorded_by, p.confirmed_by])
    refunds = await db.execute(
        select(FeeRefund).where(FeeRefund.payment_id == p.id).order_by(FeeRefund.created_at.desc())
    )
    fund = next(
        (f for f in await ledger.funds(db, p.student_id) if f.payment and f.payment.id == p.id),
        None,
    )
    return PaymentDetail(
        payment=(await fee_views.payment_outs(db, [p]))[0],
        allocations=fee_views.allocation_outs(await ledger.allocation_lines(db, p.id)),
        credit_minor=fund.free if fund else 0,
        refundable_minor=await ledger.refundable(db, p),
        note=p.note,
        bank_name=p.bank_name,
        instrument_date=p.instrument_date,
        recorded_by_name=people.get(p.recorded_by) if p.recorded_by else None,
        recorded_role=p.recorded_role,
        recorded_at=p.created_at,
        confirmed_by_name=people.get(p.confirmed_by) if p.confirmed_by else None,
        confirmed_at=p.confirmed_at,
        provider=p.provider,
        provider_payment_id=p.provider_payment_id,
        refunds=await fee_views.refund_outs(db, list(refunds.scalars())),
    )


@router.get("/payments/{payment_id}", response_model=PaymentDetail)
async def get_payment(
    payment_id: uuid.UUID, principal: Principal = Depends(require(RECORD))
) -> PaymentDetail:
    async with tenant(principal) as db:
        return await payment_detail(db, await _payment(db, payment_id))


@router.post("/payments", response_model=PaymentDetail, status_code=201)
async def record_payment(
    body: PaymentInput, principal: Principal = Depends(require(RECORD))
) -> PaymentDetail:
    """Safe to send twice: the same `idempotency_key` returns the payment already recorded."""
    fingerprint = hashlib.sha256(body.model_dump_json().encode()).hexdigest()
    key = f"staff:{body.idempotency_key}"
    async with tenant(principal) as db:
        await _student(db, body.student_id)
        await ledger.lock_accounts(db, principal.school_id, [body.student_id])
        known = (
            await db.execute(select(FeePayment).where(FeePayment.idempotency_key == key))
        ).scalar_one_or_none()
        if known is not None:
            if known.request_hash != fingerprint:
                raise AppError("key_reused", "This form was already used. Open a new one.", 409)
            return await payment_detail(db, known)
        s = await ledger.settings_row(db, principal.school_id)
        if body.method not in s.payment_methods:
            raise AppError("method_not_allowed", "Your school doesn't use this method.", 422)
        today = await ops.school_today(db, principal.school_id)
        received = body.received_on or today
        if not today - timedelta(days=366) <= received <= today:
            raise AppError(
                "invalid_date", "Enter the day the money was received, up to a year ago.", 422
            )
        if body.allocations:
            # Someone else may have recorded it a moment ago: say so instead of keeping the money
            # as credit without a word.
            dues = {i.id: n for i, n in await ledger.open_invoices(db, body.student_id)}
            if any(a.invoice_id not in dues for a in body.allocations):
                raise AppError("invoice_not_open", "One of these invoices isn't open.", 409)
            if any(a.amount_minor > dues[a.invoice_id] for a in body.allocations):
                raise AppError("amount_too_high", "This is more than what is due on it.", 409)
        label = (
            s.other_method_label if body.method == "other" else ledger.METHOD_LABELS[body.method]
        )
        p = FeePayment(
            school_id=principal.school_id,
            student_id=body.student_id,
            amount_minor=body.amount_minor,
            currency=s.currency,
            method=body.method,
            method_label=label or "Other",
            source="manual",
            status="pending",
            received_on=received,
            reference=body.reference,
            bank_name=body.bank_name,
            instrument_date=body.instrument_date,
            note=body.note,
            planned=[
                {"invoice_id": str(a.invoice_id), "amount_minor": a.amount_minor}
                for a in body.allocations
            ],
            idempotency_key=key,
            request_hash=fingerprint,
            recorded_by=principal.user_id,
            recorded_role=by(principal).role,
        )
        waits = body.method == "cheque" or body.awaiting_confirmation
        if not waits:
            ledger.confirm(p, received, by(principal))
        db.add(p)
        await db.flush()
        if not waits:
            await ledger.complete_payment(db, s, p, by(principal))
        audit(
            principal,
            db,
            "payment.recorded",
            "fee_payment",
            p.id,
            amount_minor=p.amount_minor,
            method=p.method,
            status=p.status,
        )
        await db.refresh(p)
        return await payment_detail(db, p)


@router.post("/payments/{payment_id}/outcome", response_model=PaymentDetail)
async def settle_pending(
    payment_id: uuid.UUID, body: PaymentDecision, principal: Principal = Depends(require(RECORD))
) -> PaymentDetail:
    """For a cheque or transfer that was waiting. A confirmed payment can't be changed here."""
    async with tenant(principal) as db:
        p = await _payment(db, payment_id, lock=True)
        if p.status != "pending":
            raise AppError("not_pending", "This payment is no longer waiting.", 409)
        s = await ledger.settings_row(db, principal.school_id)
        today = await ops.school_today(db, principal.school_id)
        if body.outcome == "confirmed":
            on = body.on or today
            if not p.received_on <= on <= today:
                raise AppError("invalid_date", "Enter the day the bank credited the money.", 422)
            ledger.confirm(p, on, by(principal))
            await ledger.complete_payment(db, s, p, by(principal))
        else:
            await ledger.close_payment(db, p, body.outcome, body.reason or "", by(principal))
        audit(
            principal,
            db,
            f"payment.{body.outcome}",
            "fee_payment",
            p.id,
            amount_minor=p.amount_minor,
            reason=body.reason,
        )
        return await payment_detail(db, p)


# ---- refunds and reversals -----------------------------------------------------------------------


@router.get("/refunds", response_model=list[RefundOut])
async def list_refunds(
    status: RefundStatus | None = None,
    limit: int = Query(100, ge=1, le=300),
    principal: Principal = Depends(require(RECORD)),
) -> list[RefundOut]:
    async with tenant(principal) as db:
        stmt = select(FeeRefund)
        if status:
            stmt = stmt.where(FeeRefund.status == status)
        rows = await db.execute(stmt.order_by(FeeRefund.created_at.desc()).limit(limit))
        return await fee_views.refund_outs(db, list(rows.scalars()))


@router.post("/payments/{payment_id}/refunds", response_model=RefundOut, status_code=201)
async def request_refund(
    payment_id: uuid.UUID, body: RefundInput, principal: Principal = Depends(require(RECORD))
) -> RefundOut:
    """`refund`: money goes back to the family. `reversal`: the payment was recorded by mistake or
    the bank took it back, so no money moves. Both wait for approval."""
    async with tenant(principal) as db:
        p = await _payment(db, payment_id, lock=True)
        if p.status != "confirmed":
            raise AppError("not_confirmed", "Only a confirmed payment can be returned.", 409)
        left = await ledger.refundable(db, p)
        amount = body.amount_minor or left
        if left <= 0 or amount > left:
            raise AppError("refund_too_high", "This is more than is left of the payment.", 409)
        s = await ledger.settings_row(db, principal.school_id)
        if body.kind == "reversal":
            if p.source == "gateway":
                raise AppError(
                    "use_refund", "An online payment was received. Refund it instead.", 409
                )
            if amount != left:
                raise AppError("reverse_all", "A payment is reversed completely.", 422)
            method = "none"
        elif p.source == "gateway":
            if body.method:
                raise AppError(
                    "back_to_source", "An online payment is refunded to where it came from.", 422
                )
            method = "gateway"
        else:
            if body.method is None or body.method not in s.payment_methods:
                raise AppError("method_required", "Choose how the money is given back.", 422)
            method = body.method
        r = FeeRefund(
            school_id=principal.school_id,
            student_id=p.student_id,
            payment_id=p.id,
            kind=body.kind,
            method=method,
            amount_minor=amount,
            currency=p.currency,
            reason=body.reason,
            requested_by=principal.user_id,
        )
        db.add(r)
        await db.flush()
        await db.refresh(r)
        audit(
            principal,
            db,
            "refund.requested",
            "fee_refund",
            r.id,
            refund=r.kind,
            amount_minor=r.amount_minor,
        )
        return (await fee_views.refund_outs(db, [r]))[0]


async def _refund(db: AsyncSession, refund_id: uuid.UUID) -> FeeRefund:
    r = await db.get(FeeRefund, refund_id)
    if r is None:
        raise NotFoundError("That refund doesn't exist.")
    await ledger.lock_accounts(db, r.school_id, [r.student_id])
    await db.refresh(r, with_for_update=True)
    return r


@router.post("/refunds/{refund_id}/decide", response_model=RefundOut)
async def decide_refund(
    refund_id: uuid.UUID, body: RefundDecision, principal: Principal = Depends(require(APPROVE))
) -> RefundOut:
    async with tenant(principal) as db:
        r = await _refund(db, refund_id)
        if r.status != "requested":
            raise AppError("already_decided", "This request has already been decided.", 409)
        s = await ledger.settings_row(db, principal.school_id)
        second_person(s, principal, r.requested_by)
        if body.approve and r.method != "gateway":
            r.reference = body.reference
            await ledger.complete_refund(db, s, r, by(principal), note=body.note)
        else:
            r.status = "processing" if body.approve else "rejected"
            r.decided_by, r.decided_at = principal.user_id, datetime.now(UTC)
            r.decision_note = body.note
            await db.flush()
            if body.approve:
                await checkout.send_refund_later(db, r)
        audit(
            principal,
            db,
            "refund.rejected" if not body.approve else "refund.approved",
            "fee_refund",
            r.id,
            amount_minor=r.amount_minor,
            number=r.number,
        )
        return (await fee_views.refund_outs(db, [r]))[0]


@router.post("/refunds/{refund_id}/resolve", response_model=RefundOut)
async def resolve_refund(
    refund_id: uuid.UUID, body: RefundDecision, principal: Principal = Depends(require(APPROVE))
) -> RefundOut:
    """For an online refund that got no final answer, after looking it up at the provider.
    `approve`: the provider paid it out. Otherwise it failed there."""
    async with tenant(principal) as db:
        r = await _refund(db, refund_id)
        if r.status != "processing":
            raise AppError("not_processing", "This refund isn't waiting for the provider.", 409)
        if body.approve and not body.reference:
            raise AppError("reference_required", "Enter the provider's refund id.", 422)
        if body.approve:
            s = await ledger.settings_row(db, principal.school_id)
            r.provider_refund_id = r.provider_refund_id or body.reference
            r.reference = body.reference
            await ledger.complete_refund(db, s, r, by(principal))
        else:
            r.status, r.failure_code = "failed", "closed_by_staff"
            await db.flush()
        audit(
            principal,
            db,
            "refund.resolved_by_staff",
            "fee_refund",
            r.id,
            paid=body.approve,
            note=body.note,
        )
        return (await fee_views.refund_outs(db, [r]))[0]


# ---- online orders -------------------------------------------------------------------------------


@router.get("/orders", response_model=GatewayActivity)
async def gateway_activity(
    principal: Principal = Depends(require("fees.reports.read")),
) -> GatewayActivity:
    async with tenant(principal) as db:
        orders = list(
            (
                await db.execute(
                    select(PaymentOrder)
                    .order_by(PaymentOrder.status != "review", PaymentOrder.created_at.desc())
                    .limit(60)
                )
            ).scalars()
        )
        events = await db.execute(
            select(PaymentEvent).order_by(PaymentEvent.created_at.desc()).limit(60)
        )
        names = await fee_views.students(db, (o.student_id for o in orders))
        return GatewayActivity(
            orders=[
                OrderRow.model_validate(
                    {k: getattr(o, k) for k in OrderRow.model_fields if k != "student_name"}
                    | {"student_name": names[o.student_id][0]}
                )
                for o in orders
            ],
            events=[
                PaymentEventOut.model_validate(
                    {k: getattr(e, k) for k in PaymentEventOut.model_fields}
                )
                for e in events.scalars()
            ],
        )


@router.post("/orders/compare", response_model=GatewayCheck)
async def compare_orders(
    principal: Principal = Depends(require(RECORD)),
) -> GatewayCheck:
    out = await checkout.compare(principal.school_id)
    async with tenant(principal) as db:
        audit(
            principal,
            db,
            "payment_gateway.compared",
            "payment_gateway",
            None,
            checked=out.checked,
            confirmed_now=out.confirmed_now,
            problems=len(out.problems),
        )
    return out


@router.post("/orders/{order_id}/accept", response_model=GatewayActivity)
async def accept_order(
    order_id: uuid.UUID, principal: Principal = Depends(require(APPROVE))
) -> GatewayActivity:
    """Records what the provider really received for an order in review, whatever was asked for."""
    async with tenant(principal) as db:
        o = await db.get(PaymentOrder, order_id)
        if o is None:
            raise NotFoundError("That order doesn't exist.")
        if o.status != "review":
            raise AppError("not_in_review", "This order doesn't need a decision.", 409)
        audit(principal, db, "payment_order.accepted", "payment_order", o.id, reason=o.failure_code)
    try:
        await checkout.refresh(principal.school_id, order_id, force=True, accept_amount=True)
    except PaymentProviderError as exc:
        raise AppError("provider_unavailable", "The provider can't be reached now.", 503) from exc
    return await gateway_activity(principal)
