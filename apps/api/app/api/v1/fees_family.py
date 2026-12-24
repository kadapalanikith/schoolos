"""Fees for families. A guardian sees and pays for children with a *verified* link only; every
other id answers 404. A student sees what is due if the school allows it, never payments,
concessions or anything else about the family's money."""

import contextlib
import uuid

from fastapi import APIRouter, Depends
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.fees_billing import invoice_detail
from app.api.v1.fees_setup import audit
from app.api.v1.school import tenant
from app.auth.principal import Principal, require
from app.core import ratelimit
from app.core.errors import AppError, NotFoundError
from app.integrations.payments.base import PaymentProviderError
from app.models import FeeConcession, FeeInvoice, FeePayment, FeeRefund, PaymentOrder
from app.schemas.finance import (
    CheckoutInput,
    CheckoutOut,
    ChildFees,
    FamilyAccount,
    FamilyPayment,
    FamilyRefund,
    InvoiceDetail,
    StudentFeeItem,
    StudentFees,
    UpcomingInstallment,
)
from app.services import academics, billing, checkout, fee_views, ledger, ops

router = APIRouter(prefix="/me/fees", tags=["family fees"])
READ = "fees.read.linked_children"
PAY = "fees.pay.linked_children"
CONCESSIONS = {
    "sibling": "Sibling concession",
    "scholarship": "Scholarship",
    "need": "Need-based concession",
    "merit": "Merit concession",
    "staff": "Staff concession",
    "custom": "Concession",
}


@router.get("/children", response_model=list[ChildFees])
async def children_fees(principal: Principal = Depends(require(READ))) -> list[ChildFees]:
    async with tenant(principal) as db:
        ids = await ops.linked_student_ids(db, principal)
        names = await fee_views.students(db, ids)
        labels = await ledger.section_labels(db, ids)
        s = await ledger.settings_row(db, principal.school_id)
        today = await ops.school_today(db, principal.school_id)
        out = []
        for i in sorted(ids, key=lambda i: names[i][0].lower()):
            dues = await ledger.open_invoices(db, i)
            out.append(
                ChildFees(
                    student_id=i,
                    student_name=names[i][0],
                    section_label=labels[i][1] if i in labels else None,
                    outstanding_minor=sum(n for _, n in dues),
                    overdue_minor=sum(n for inv, n in dues if inv.due_on < today),
                    next_due_on=min((inv.due_on for inv, _ in dues), default=None),
                    currency=s.currency,
                )
            )
        return out


@router.get("/children/{student_id}", response_model=FamilyAccount)
async def child_account(
    student_id: uuid.UUID, principal: Principal = Depends(require(READ))
) -> FamilyAccount:
    async with tenant(principal) as db:
        student = await ops.require_linked_student(db, principal, student_id)
        s = await ledger.settings_row(db, principal.school_id)
        today = await ops.school_today(db, principal.school_id)
        # Drafts are the school's working papers.
        rows = [i for i in await fee_views.student_invoices(db, student_id) if i.number]
        invoices = await fee_views.invoice_outs(db, rows, today)
        payments = await fee_views.payment_outs(
            db,
            list(
                (
                    await db.execute(
                        select(FeePayment)
                        .where(
                            FeePayment.student_id == student_id, FeePayment.status != "cancelled"
                        )
                        .order_by(FeePayment.received_on.desc(), FeePayment.created_at.desc())
                    )
                ).scalars()
            ),
        )
        # Reversals correct the books. A family sees them in the statement, not as refunds.
        refunds = await fee_views.refund_outs(
            db,
            list(
                (
                    await db.execute(
                        select(FeeRefund)
                        .where(FeeRefund.student_id == student_id, FeeRefund.kind == "refund")
                        .order_by(FeeRefund.created_at.desc())
                    )
                ).scalars()
            ),
        )
        kinds = (
            await db.execute(
                select(FeeConcession.kind)
                .where(
                    FeeConcession.student_id == student_id,
                    FeeConcession.status == "approved",
                    FeeConcession.ends_on >= today,
                )
                .distinct()
            )
        ).scalars()
        account = await checkout.active_account(db)
        running = await checkout.open_order(db, student_id)
        mine = running and running.created_by_membership_id == academics.member_id(principal)
        labels = await ledger.section_labels(db, [student_id])
        assigned = await fee_views.assignment_outs(db, student_id)
        return FamilyAccount(
            student_id=student.id,
            student_name=student.full_name,
            section_label=labels[student_id][1] if student_id in labels else None,
            summary=await fee_views.summary(db, student_id, invoices, s.currency, today),
            plans=[a.plan_name for a in assigned if a.status == "active"],
            concessions=[CONCESSIONS[k] for k in kinds],
            invoices=invoices,
            upcoming=[
                UpcomingInstallment(
                    label=i.label, plan_name=n, issue_on=i.issue_on, due_on=i.due_on, amount_minor=a
                )
                for n, i, a in await billing.upcoming(db, student_id, today)
            ],
            payments=[
                FamilyPayment.model_validate({k: getattr(p, k) for k in FamilyPayment.model_fields})
                for p in payments
            ],
            refunds=[
                FamilyRefund.model_validate({k: getattr(r, k) for k in FamilyRefund.model_fields})
                for r in refunds
            ],
            open_order=await fee_views.order_out(db, running) if running and mine else None,
            online_payments=account is not None,
            test_mode=account is not None and account.mode == "test",
            allow_partial=s.allow_partial_online,
            min_online_minor=s.min_online_minor,
        )


async def linked_invoice(
    db: AsyncSession, principal: Principal, invoice_id: uuid.UUID
) -> FeeInvoice:
    inv = await db.get(FeeInvoice, invoice_id)
    if (
        inv is None
        or inv.number is None
        or inv.student_id not in await ops.linked_student_ids(db, principal)
    ):
        raise NotFoundError("That invoice doesn't exist.")
    return inv


@router.get("/invoices/{invoice_id}", response_model=InvoiceDetail)
async def child_invoice(
    invoice_id: uuid.UUID, principal: Principal = Depends(require(READ))
) -> InvoiceDetail:
    async with tenant(principal) as db:
        detail = await invoice_detail(db, await linked_invoice(db, principal, invoice_id))
        detail.note = None  # written for the office
        return detail


# ---- paying online -----------------------------------------------------------------------------


@router.post("/checkout", response_model=CheckoutOut, status_code=201)
async def start_checkout(
    body: CheckoutInput, principal: Principal = Depends(require(PAY))
) -> CheckoutOut:
    """Opens a payment page at the provider. Sending the same request again (a double tap, a
    retry after a lost connection) returns the same order, never a second one."""
    if not (await ratelimit.hit("checkout", str(principal.user_id), 20, 3600)).allowed:
        raise AppError("rate_limited", "Too many attempts. Try again later.", 429)
    async with tenant(principal) as db:
        await ops.require_linked_student(db, principal, body.student_id)
        order, new = await checkout.prepare(
            db,
            school_id=principal.school_id,
            member_id=academics.member_id(principal),
            student_id=body.student_id,
            wanted=body.allocations,
            client=body.client,
            key=body.idempotency_key,
        )
        if new:
            audit(
                principal,
                db,
                "checkout.started",
                "payment_order",
                order.id,
                amount_minor=order.amount_minor,
            )
    if new:
        await checkout.send(principal.school_id, order.id)
    async with tenant(principal) as db:
        out = await fee_views.order_out(db, await _own_order(db, principal, order.id))
    if out.status == "failed":
        raise AppError(
            "provider_unavailable",
            "The payment page couldn't be opened. Nothing was charged. Try again.",
            503,
        )
    return out


async def _own_order(db: AsyncSession, p: Principal, order_id: uuid.UUID) -> PaymentOrder:
    o = await db.get(PaymentOrder, order_id, populate_existing=True)
    if (
        o is None
        or o.created_by_membership_id != academics.member_id(p)
        or o.student_id not in await ops.linked_student_ids(db, p)
    ):
        raise NotFoundError("That payment doesn't exist.")
    return o


@router.get("/orders/{order_id}", response_model=CheckoutOut)
async def order_status(
    order_id: uuid.UUID, principal: Principal = Depends(require(PAY))
) -> CheckoutOut:
    """What the apps show after the payer comes back. If no webhook has arrived yet, the server
    asks the provider. Nothing the browser or app says about the result is used."""
    async with tenant(principal) as db:
        o = await _own_order(db, principal, order_id)
        waiting = o.status == "open"
    if waiting:
        # Unreachable: still "open", and the app keeps saying that it is being confirmed.
        with contextlib.suppress(PaymentProviderError):
            await checkout.refresh(principal.school_id, order_id)
    async with tenant(principal) as db:
        return await fee_views.order_out(db, await _own_order(db, principal, order_id))


# ---- students ------------------------------------------------------------------------------------


@router.get("/own", response_model=StudentFees)
async def own_fees(principal: Principal = Depends(require("fees.read.self"))) -> StudentFees:
    async with tenant(principal) as db:
        s = await ledger.settings_row(db, principal.school_id)
        if not s.students_see_fees:
            return StudentFees(enabled=False, currency=s.currency, items=[])
        student = await ops.own_student(db, principal)
        today = await ops.school_today(db, principal.school_id)
        rows = [i for i in await fee_views.student_invoices(db, student.id) if i.status == "issued"]
        return StudentFees(
            enabled=True,
            currency=s.currency,
            items=[
                StudentFeeItem.model_validate(
                    {k: getattr(i, k) for k in StudentFeeItem.model_fields}
                )
                for i in await fee_views.invoice_outs(db, rows, today)
            ],
        )
