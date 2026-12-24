"""From plans to invoices: which installments a student owes, what they cost after approved
concessions, and the daily run. docs/finance/FEE_CALCULATION.md.

An invoice stores its lines, concessions, tax and names when it is created. Plans in use can't be
edited (a change is a new version), so nothing that happens later alters an invoice.
"""

import uuid
from collections import defaultdict
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    AcademicYear,
    Enrollment,
    FeeAccount,
    FeeAssignment,
    FeeConcession,
    FeeHead,
    FeeInvoice,
    FeeInvoiceLine,
    FeePlan,
    FeePlanInstallment,
    FeePlanItem,
    FinanceSettings,
    Section,
    Student,
)
from app.services import ledger, money, ops
from app.services.ledger import By

BATCH_STUDENTS = 100  # per call or job step: one transaction stays short


@dataclass
class PlanParts:
    plan: FeePlan
    items: list[tuple[FeePlanItem, FeeHead]]
    installments: list[FeePlanInstallment]

    def charges(self, position: int, first: int) -> list[money.Charge]:
        """`first`: the student's first installment. "Once" fees are charged there, so a student
        who joins late still pays the admission fee."""
        return [
            money.Charge(h.id, h.name, h.category, i.amount_minor, h.tax_rate_bp)
            for i, h in self.items
            if i.charged == "every" or position == first
        ]

    def owed(self, a: FeeAssignment) -> list[FeePlanInstallment]:
        """A student owes the installments due on or after the day the plan was given to them."""
        return [
            i
            for i in self.installments
            if i.due_on >= a.starts_on and (a.ended_on is None or i.issue_on < a.ended_on)
        ]


async def plan_parts(db: AsyncSession, ids: Iterable[uuid.UUID]) -> dict[uuid.UUID, PlanParts]:
    wanted = set(ids)
    if not wanted:
        return {}
    plans = (await db.execute(select(FeePlan).where(FeePlan.id.in_(wanted)))).scalars()
    out = {p.id: PlanParts(p, [], []) for p in plans}
    for item, head in (
        await db.execute(
            select(FeePlanItem, FeeHead)
            .join(FeeHead, FeeHead.id == FeePlanItem.head_id)
            .where(FeePlanItem.plan_id.in_(wanted))
            .order_by(FeePlanItem.position)
        )
    ).all():
        out[item.plan_id].items.append((item, head))
    for i in (
        await db.execute(
            select(FeePlanInstallment)
            .where(FeePlanInstallment.plan_id.in_(wanted))
            .order_by(FeePlanInstallment.position)
        )
    ).scalars():
        out[i.plan_id].installments.append(i)
    return out


async def reliefs(
    db: AsyncSession, students: Iterable[uuid.UUID], on: date
) -> dict[uuid.UUID, list[money.Relief]]:
    """Concessions approved now and valid on a date, in the order they were approved."""
    out: dict[uuid.UUID, list[money.Relief]] = defaultdict(list)
    rows = await db.execute(
        select(FeeConcession)
        .where(
            FeeConcession.student_id.in_(set(students)),
            FeeConcession.status == "approved",
            FeeConcession.starts_on <= on,
            FeeConcession.ends_on >= on,
        )
        .order_by(FeeConcession.decided_at, FeeConcession.id)
    )
    for c in rows.scalars():
        out[c.student_id].append(
            money.Relief(c.id, c.kind, c.head_id, c.percent_bp, c.amount_minor)
        )
    return out


async def create_invoice(
    db: AsyncSession,
    s: FinanceSettings,
    *,
    student_id: uuid.UUID,
    year_id: uuid.UUID,
    kind: str,
    title: str,
    issue_on: date,
    due_on: date,
    lines: Sequence[money.Line],
    by: By,
    note: str | None = None,
    plan: FeePlan | None = None,
    **source: Any,
) -> FeeInvoice:
    """A draft with everything it will ever say."""
    labels = await ledger.section_labels(db, [student_id])
    year = await db.get(AcademicYear, year_id)
    assert year is not None
    inv = FeeInvoice(
        school_id=s.school_id,
        student_id=student_id,
        academic_year_id=year_id,
        kind=kind,
        title=title[:160],
        section_id=labels[student_id][0] if student_id in labels else None,
        issue_on=issue_on,
        due_on=max(due_on, issue_on),
        currency=s.currency,
        gross_minor=sum(x.charge.gross for x in lines),
        concession_minor=sum(x.concession for x in lines),
        tax_minor=sum(x.tax for x in lines),
        total_minor=sum(x.total for x in lines),
        snapshot={
            **await ledger.letterhead(db, s, student_id),
            "academic_year": year.name,
            "plan": f"{plan.name} (version {plan.version})" if plan else None,
        },
        note=note,
        created_by=by.user_id,
        **source,
    )
    db.add(inv)
    await db.flush()
    for n, x in enumerate(lines, 1):
        db.add(
            FeeInvoiceLine(
                school_id=s.school_id,
                invoice_id=inv.id,
                position=n,
                head_id=x.charge.head_id,
                description=x.charge.description,
                category=x.charge.category,
                gross_minor=x.charge.gross,
                concession_minor=x.concession,
                tax_rate_bp=x.charge.tax_bp,
                tax_minor=x.tax,
                total_minor=x.total,
                concessions=x.applied,
            )
        )
    await db.flush()
    return inv


# ---- plan invoices ---------------------------------------------------------------------------


@dataclass
class Due:
    assignment: FeeAssignment
    parts: PlanParts
    installment: FeePlanInstallment
    first: int


async def unbilled(
    db: AsyncSession,
    up_to: date,
    *,
    plan_id: uuid.UUID | None = None,
    section_ids: set[uuid.UUID] | None = None,
    students: Iterable[uuid.UUID] | None = None,
    rebill_cancelled: bool = False,
) -> dict[uuid.UUID, list[Due]]:
    """student -> installments to be issued by `up_to` that have no invoice yet. An installment
    whose invoice was cancelled isn't billed again unless someone asks for it."""
    stmt = (
        select(FeeAssignment)
        .join(Student, Student.id == FeeAssignment.student_id)
        .where(FeeAssignment.status == "active", Student.status == "active")
        .order_by(FeeAssignment.student_id, FeeAssignment.created_at)
    )
    if plan_id:
        stmt = stmt.where(FeeAssignment.plan_id == plan_id)
    if students is not None:
        stmt = stmt.where(FeeAssignment.student_id.in_(set(students)))
    if section_ids is not None:
        stmt = stmt.where(
            FeeAssignment.student_id.in_(
                select(Enrollment.student_id).where(
                    Enrollment.section_id.in_(section_ids), Enrollment.status == "active"
                )
            )
        )
    assignments = list((await db.execute(stmt)).scalars())
    parts = await plan_parts(db, {a.plan_id for a in assignments})
    billed = select(FeeInvoice.assignment_id, FeeInvoice.installment).where(
        FeeInvoice.kind == "plan"
    )
    if rebill_cancelled:
        billed = billed.where(FeeInvoice.status != "cancelled")
    if plan_id or students is not None or section_ids is not None:
        billed = billed.where(FeeInvoice.assignment_id.in_([a.id for a in assignments]))
    done = {(a, n) for a, n in (await db.execute(billed)).all()}
    out: dict[uuid.UUID, list[Due]] = defaultdict(list)
    for a in assignments:
        owed = parts[a.plan_id].owed(a)
        for i in owed:
            if i.issue_on <= up_to and (a.id, i.position) not in done:
                out[a.student_id].append(Due(a, parts[a.plan_id], i, owed[0].position))
    return out


async def generate(
    db: AsyncSession,
    s: FinanceSettings,
    due: dict[uuid.UUID, list[Due]],
    *,
    issue: bool,
    by: By,
) -> tuple[int, int]:
    """Creates the invoices of one batch of students. Returns (invoices, total). The caller holds
    the account locks; the unique index is the last word on "never twice"."""
    today = await ops.school_today(db, s.school_id)
    given = await reliefs(db, due, today)
    count = total = 0
    for student_id, items in due.items():
        for d in items:
            lines = money.calculate(
                d.parts.charges(d.installment.position, d.first), given.get(student_id, [])
            )
            if not lines:
                continue
            inv = await create_invoice(
                db,
                s,
                student_id=student_id,
                year_id=d.assignment.academic_year_id,
                kind="plan",
                title=f"{d.parts.plan.name}: {d.installment.label}",
                issue_on=max(d.installment.issue_on, today) if issue else d.installment.issue_on,
                due_on=d.installment.due_on,
                lines=lines,
                by=by,
                plan=d.parts.plan,
                assignment_id=d.assignment.id,
                installment=d.installment.position,
            )
            if issue:
                await ledger.issue(db, s, inv, by)
            count, total = count + 1, total + inv.total_minor
        if issue:
            await ledger.settle(db, student_id)
    return count, total


def estimate(due: dict[uuid.UUID, list[Due]], given: dict[uuid.UUID, list[money.Relief]]) -> int:
    return sum(
        x.total
        for student, items in due.items()
        for d in items
        for x in money.calculate(
            d.parts.charges(d.installment.position, d.first), given.get(student, [])
        )
    )


async def upcoming(
    db: AsyncSession, student_id: uuid.UUID, today: date
) -> list[tuple[str, FeePlanInstallment, int]]:
    """Installments that will be billed later: (plan name, installment, amount as of today)."""
    due = (await unbilled(db, date(2100, 12, 31), students=[student_id])).get(student_id, [])
    given = await reliefs(db, [student_id], today)
    return [
        (d.parts.plan.name, d.installment, estimate({student_id: [d]}, given))
        for d in sorted(due, key=lambda d: d.installment.due_on)
    ]


# ---- assigning plans -------------------------------------------------------------------------


async def matching_students(db: AsyncSession, plan: FeePlan) -> list[uuid.UUID]:
    """Active students the plan applies to: its class or section and its categories."""
    stmt = (
        select(Student.id)
        .join(Enrollment, Enrollment.student_id == Student.id)
        .outerjoin(FeeAccount, FeeAccount.student_id == Student.id)
        .where(
            Student.status == "active",
            Enrollment.status == "active",
            Enrollment.academic_year_id == plan.academic_year_id,
        )
        .distinct()
        .order_by(Student.id)
    )
    if plan.section_id:
        stmt = stmt.where(Enrollment.section_id == plan.section_id)
    elif plan.class_id:
        stmt = stmt.where(
            Enrollment.section_id.in_(select(Section.id).where(Section.class_id == plan.class_id))
        )
    if plan.student_category:
        stmt = stmt.where(FeeAccount.student_category == plan.student_category)
    if plan.admission_category:
        stmt = stmt.where(FeeAccount.admission_category == plan.admission_category)
    return list((await db.execute(stmt)).scalars())


# ---- the daily run -----------------------------------------------------------------------------


async def late_fees(db: AsyncSession, s: FinanceSettings, today: date) -> int:
    """One late fee per overdue plan invoice, under the rule of its plan (which an approver
    activated). It is an invoice of its own, so it can be waived without touching the first."""
    a = ledger.applied()
    left = ledger.outstanding_expr(a)
    charged = (
        select(FeeInvoice.parent_invoice_id).where(FeeInvoice.kind == "late_fee").scalar_subquery()
    )
    rows = (
        await db.execute(
            select(FeeInvoice.id, FeeInvoice.student_id, FeeInvoice.due_on, FeePlan)
            .join(FeeAssignment, FeeAssignment.id == FeeInvoice.assignment_id)
            .join(FeePlan, FeePlan.id == FeeAssignment.plan_id)
            .outerjoin(a, a.c.invoice_id == FeeInvoice.id)
            .where(
                FeeInvoice.kind == "plan",
                FeeInvoice.status == "issued",
                FeeInvoice.due_on < today,
                FeePlan.late_fee_kind != "none",
                left > 0,
                FeeInvoice.id.not_in(charged),
            )
            .order_by(FeeInvoice.student_id)
        )
    ).all()
    late = [r for r in rows if r[2] + timedelta(days=r[3].late_fee_grace_days) < today]
    late = late[: BATCH_STUDENTS * 5]
    await ledger.lock_accounts(db, s.school_id, {r[1] for r in late})
    count = 0
    for invoice_id, student_id, _, plan in late:
        inv = await ledger.get_invoice(db, invoice_id)
        paid, credited = (await ledger.coverage(db, [inv.id]))[inv.id]
        owed = inv.total_minor - paid - credited
        amount = (
            plan.late_fee_minor
            if plan.late_fee_kind == "fixed"
            else money.share(owed, plan.late_fee_bp)
        )
        if inv.status != "issued" or owed <= 0 or amount <= 0:
            continue
        charge = money.Charge(None, f"Late fee for {inv.number}", "other", amount)
        fee = await create_invoice(
            db,
            s,
            student_id=student_id,
            year_id=inv.academic_year_id,
            kind="late_fee",
            title=f"Late fee for {inv.number}",
            issue_on=today,
            due_on=today,
            lines=[money.Line(charge)],
            by=By(),
            parent_invoice_id=inv.id,
        )
        await ledger.issue(db, s, fee, By())
        await ledger.settle(db, student_id)
        count += 1
    return count


async def daily_invoices(db: AsyncSession, s: FinanceSettings, today: date) -> tuple[int, int]:
    """Issues what is due to be issued. Returns (invoices, students left for another run)."""
    due = await unbilled(db, today)
    batch = dict(list(due.items())[:BATCH_STUDENTS])
    if not batch:
        return 0, 0
    await ledger.lock_accounts(db, s.school_id, batch)
    # Someone may have billed them while we waited for the locks.
    again = await unbilled(db, today, students=batch)
    count, _ = await generate(db, s, again, issue=True, by=By())
    return count, len(due) - len(batch)
