"""Fee configuration: settings, fee heads, plans, who has which plan, concessions, and the online
payment account. Preparing is `fees.manage` (accountant and admin). Whatever reduces what a family
pays, or puts a plan into use, needs `fees.approve` (admin)."""

import secrets
import uuid
from collections.abc import Sequence
from datetime import UTC, date, datetime
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import delete, func, or_, select
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.school import tenant
from app.auth.principal import Principal, require
from app.core.config import get_settings
from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.integrations.payments import factory
from app.models import (
    AcademicYear,
    FeeAccount,
    FeeAssignment,
    FeeConcession,
    FeeHead,
    FeeInvoice,
    FeePlan,
    FeePlanInstallment,
    FeePlanItem,
    FeeReceipt,
    FinanceSettings,
    PaymentGatewayAccount,
    SchoolClass,
    Section,
    Student,
)
from app.schemas.finance import (
    AccountCategories,
    AssignPlanInput,
    AssignResult,
    ChangePlanInput,
    ConcessionInput,
    ConcessionOut,
    ConcessionStatus,
    Decision,
    FeeAssignmentOut,
    FeeClass,
    FeeHeadInput,
    FeeHeadOut,
    FeeHeadStatus,
    FeePlanInput,
    FeePlanOut,
    FeeReason,
    FeeSection,
    FinanceSettingsInput,
    FinanceSettingsOut,
    GatewayInput,
    GatewayList,
    GatewayOut,
    GatewayRotate,
    GatewayStatusInput,
    InstallmentOut,
    PlanItemOut,
    PlanStatus,
)
from app.services import billing, checkout, fee_views, ledger, ops
from app.services.audit import record_tenant

router = APIRouter(prefix="/fees", tags=["fee configuration"])
MANAGE = "fees.manage"
APPROVE = "fees.approve"
GATEWAY = "fees.gateway.manage"


def audit(p: Principal, db: AsyncSession, action: str, kind: str, eid: Any, **meta: Any) -> None:
    record_tenant(
        db,
        school_id=p.school_id,
        actor=p.actor(),
        action=action,
        entity_type=kind,
        entity_id=eid,
        metadata=meta,
    )


def second_person(s: FinanceSettings, p: Principal, requested_by: uuid.UUID) -> None:
    if s.second_approver and requested_by == p.user_id:
        raise ForbiddenError("Your school needs a second person to approve this.")


# ---- settings ------------------------------------------------------------------------------------


async def _settings_out(db: AsyncSession, s: FinanceSettings) -> FinanceSettingsOut:
    used = (await db.execute(select(FeeInvoice.id).limit(1))).scalar_one_or_none()
    return FinanceSettingsOut.model_validate(
        {k: getattr(s, k) for k in FinanceSettingsOut.model_fields if k != "currency_locked"}
        | {"currency_locked": used is not None}
    )


@router.get("/settings", response_model=FinanceSettingsOut)
async def get_finance_settings(
    principal: Principal = Depends(require(MANAGE)),
) -> FinanceSettingsOut:
    async with tenant(principal) as db:
        return await _settings_out(db, await ledger.settings_row(db, principal.school_id))


@router.put("/settings", response_model=FinanceSettingsOut)
async def save_finance_settings(
    body: FinanceSettingsInput, principal: Principal = Depends(require(APPROVE))
) -> FinanceSettingsOut:
    async with tenant(principal) as db:
        s = await ledger.settings_row(db, principal.school_id)
        await db.refresh(s, with_for_update=True)
        out = await _settings_out(db, s)
        if body.currency != s.currency and out.currency_locked:
            raise AppError("currency_locked", "The currency can't change once invoices exist.", 409)
        # Receipts and refunds share one list of numbers: a prefix must not move between them.
        for new, old_kind in ((body.receipt_prefix, "refund"), (body.refund_prefix, "payment")):
            clash = await db.execute(
                select(FeeReceipt.id)
                .where(
                    FeeReceipt.kind == old_kind,
                    func.starts_with(func.lower(FeeReceipt.number), new.lower()),
                )
                .limit(1)
            )
            if clash.first():
                raise AppError(
                    "prefix_used", "That prefix was already used for other documents.", 409
                )
        changed = {k: v for k, v in body.model_dump().items() if getattr(s, k) != v}
        for k, v in changed.items():
            setattr(s, k, v)
        s.updated_by = principal.user_id
        audit(
            principal,
            db,
            "finance_settings.updated",
            "finance_settings",
            principal.school_id,
            changed=sorted(changed),
        )
        await db.flush()
        return await _settings_out(db, s)


# ---- heads ---------------------------------------------------------------------------------------


def _head(h: FeeHead) -> FeeHeadOut:
    return FeeHeadOut.model_validate({k: getattr(h, k) for k in FeeHeadOut.model_fields})


@router.get("/classes", response_model=list[FeeClass])
async def list_fee_classes(principal: Principal = Depends(require(MANAGE))) -> list[FeeClass]:
    """Names only: an accountant has no other access to the school's structure."""
    async with tenant(principal) as db:
        year = await ops.active_year_id(db)
        classes = await db.execute(
            select(SchoolClass)
            .where(SchoolClass.status == "active")
            .order_by(SchoolClass.sort_order, SchoolClass.name)
        )
        sections = await db.execute(
            select(Section)
            .where(Section.academic_year_id == year, Section.status == "active")
            .order_by(Section.name)
        )
        mine: dict[uuid.UUID, list[Section]] = {}
        for s in sections.scalars():
            mine.setdefault(s.class_id, []).append(s)
        return [
            FeeClass(
                id=c.id,
                name=c.name,
                sections=[
                    FeeSection(id=s.id, label=f"{c.name} · {s.name}") for s in mine.get(c.id, [])
                ],
            )
            for c in classes.scalars()
        ]


@router.get("/heads", response_model=list[FeeHeadOut])
async def list_heads(principal: Principal = Depends(require(MANAGE))) -> list[FeeHeadOut]:
    async with tenant(principal) as db:
        rows = await db.execute(select(FeeHead).order_by(FeeHead.status, func.lower(FeeHead.name)))
        return [_head(h) for h in rows.scalars()]


@router.post("/heads", response_model=FeeHeadOut, status_code=201)
async def create_head(
    body: FeeHeadInput, principal: Principal = Depends(require(MANAGE))
) -> FeeHeadOut:
    try:
        async with tenant(principal) as db:
            h = FeeHead(school_id=principal.school_id, **body.model_dump())
            db.add(h)
            await db.flush()
            audit(principal, db, "fee_head.created", "fee_head", h.id, name=h.name)
            await db.refresh(h)
            return _head(h)
    except IntegrityError as exc:
        raise ops.conflict(
            exc, {"uq_fee_heads_name": ("duplicate_name", "That fee already exists.")}
        ) from exc


@router.put("/heads/{head_id}", response_model=FeeHeadOut)
async def update_head(
    head_id: uuid.UUID, body: FeeHeadInput, principal: Principal = Depends(require(MANAGE))
) -> FeeHeadOut:
    """Changes what new invoices say. Issued invoices keep their own copy."""
    try:
        async with tenant(principal) as db:
            h = await db.get(FeeHead, head_id, with_for_update=True)
            if h is None:
                raise NotFoundError("That fee doesn't exist.")
            if h.tax_rate_bp != body.tax_rate_bp and APPROVE not in principal.permissions:
                raise ForbiddenError("Only an administrator can change a tax rate.")
            before = {"name": h.name, "tax_rate_bp": h.tax_rate_bp}
            h.name, h.category, h.tax_rate_bp = body.name, body.category, body.tax_rate_bp
            audit(principal, db, "fee_head.updated", "fee_head", h.id, before=before)
            await db.flush()
            return _head(h)
    except IntegrityError as exc:
        raise ops.conflict(
            exc, {"uq_fee_heads_name": ("duplicate_name", "That fee already exists.")}
        ) from exc


@router.post("/heads/{head_id}/status", response_model=FeeHeadOut)
async def set_head_status(
    head_id: uuid.UUID, body: FeeHeadStatus, principal: Principal = Depends(require(MANAGE))
) -> FeeHeadOut:
    async with tenant(principal) as db:
        h = await db.get(FeeHead, head_id, with_for_update=True)
        if h is None:
            raise NotFoundError("That fee doesn't exist.")
        h.status = body.status
        audit(principal, db, "fee_head.status_changed", "fee_head", h.id, status=h.status)
        return _head(h)


# ---- plans ---------------------------------------------------------------------------------------


async def plan_outs(db: AsyncSession, plans: Sequence[FeePlan]) -> list[FeePlanOut]:
    parts = await billing.plan_parts(db, (p.id for p in plans))
    years = {
        i: n
        for i, n in (
            await db.execute(
                select(AcademicYear.id, AcademicYear.name).where(
                    AcademicYear.id.in_({p.academic_year_id for p in plans})
                )
            )
        ).all()
    }
    infos = await ops.section_infos(db, {p.section_id for p in plans if p.section_id})
    classes = {
        i: n
        for i, n in (
            await db.execute(
                select(SchoolClass.id, SchoolClass.name).where(
                    SchoolClass.id.in_({p.class_id for p in plans if p.class_id})
                )
            )
        ).all()
    }
    counts = {
        i: n
        for i, n in (
            await db.execute(
                select(FeeAssignment.plan_id, func.count())
                .where(
                    FeeAssignment.plan_id.in_([p.id for p in plans]),
                    FeeAssignment.status == "active",
                )
                .group_by(FeeAssignment.plan_id)
            )
        ).all()
    }
    out = []
    for p in plans:
        x = parts[p.id]
        first = x.installments[0].position if x.installments else 1
        amounts = {
            i.position: sum(c.gross for c in x.charges(i.position, first)) for i in x.installments
        }
        where = (
            infos[p.section_id].label
            if p.section_id
            else classes[p.class_id]
            if p.class_id
            else "Whole school"
        )
        extra = [c for c in (p.student_category, p.admission_category) if c]
        keys = set(FeePlanOut.model_fields) - {
            "academic_year",
            "applies_to",
            "assigned_students",
            "total_minor",
            "items",
            "installments",
        }
        out.append(
            FeePlanOut.model_validate(
                {
                    **{k: getattr(p, k) for k in keys},
                    "academic_year": years[p.academic_year_id],
                    "applies_to": ", ".join([where, *extra]),
                    "assigned_students": counts.get(p.id, 0),
                    "total_minor": sum(amounts.values()),
                    "items": [
                        PlanItemOut.model_validate(
                            {
                                "head_id": h.id,
                                "head_name": h.name,
                                "category": h.category,
                                "tax_rate_bp": h.tax_rate_bp,
                                "amount_minor": i.amount_minor,
                                "charged": i.charged,
                            }
                        )
                        for i, h in x.items
                    ],
                    "installments": [
                        InstallmentOut(
                            position=i.position,
                            label=i.label,
                            issue_on=i.issue_on,
                            due_on=i.due_on,
                            amount_minor=amounts[i.position],
                        )
                        for i in x.installments
                    ],
                }
            )
        )
    return out


async def _plan(db: AsyncSession, plan_id: uuid.UUID, *, lock: bool = False) -> FeePlan:
    p = await db.get(FeePlan, plan_id, with_for_update=True if lock else None)
    if p is None:
        raise NotFoundError("That fee plan doesn't exist.")
    return p


async def _write_plan(
    db: AsyncSession, principal: Principal, body: FeePlanInput, plan: FeePlan | None
) -> FeePlan:
    s = await ledger.settings_row(db, principal.school_id)
    year = await ops.resolve_year(db, body.academic_year_id)
    assert year is not None
    for value, known in (
        (body.student_category, s.student_categories),
        (body.admission_category, s.admission_categories),
    ):
        if value and value not in known:
            raise AppError("unknown_category", f"Add the category {value} in settings first.", 422)
    heads = (
        await db.execute(
            select(FeeHead.id).where(
                FeeHead.id.in_([i.head_id for i in body.items]), FeeHead.status == "active"
            )
        )
    ).scalars()
    if set(heads) != {i.head_id for i in body.items}:
        raise AppError("unknown_head", "One of these fees doesn't exist or is archived.", 422)
    values = body.model_dump(exclude={"items", "installments", "academic_year_id"})
    if plan is None:
        plan = FeePlan(
            school_id=principal.school_id,
            academic_year_id=year.id,
            created_by=principal.user_id,
            **values,
        )
        db.add(plan)
        await db.flush()
    else:
        plan.academic_year_id = year.id
        for k, v in values.items():
            setattr(plan, k, v)
        await db.flush()
        await db.execute(delete(FeePlanItem).where(FeePlanItem.plan_id == plan.id))
        await db.execute(delete(FeePlanInstallment).where(FeePlanInstallment.plan_id == plan.id))
    for n, i in enumerate(body.items, 1):
        db.add(FeePlanItem(school_id=plan.school_id, plan_id=plan.id, position=n, **i.model_dump()))
    for n, x in enumerate(body.installments, 1):
        db.add(
            FeePlanInstallment(
                school_id=plan.school_id, plan_id=plan.id, position=n, **x.model_dump()
            )
        )
    await db.flush()
    return plan


def _plan_conflict(exc: DBAPIError) -> AppError:
    return ops.conflict(
        exc,
        {
            "uq_fee_plans_name": (
                "duplicate_name",
                "A plan with this name exists in this academic year.",
            ),
            "guard_fee_plans": (
                "plan_in_use",
                "A plan in use can't be edited. Make a new version instead.",
            ),
        },
    )


@router.get("/plans", response_model=list[FeePlanOut])
async def list_plans(
    academic_year_id: uuid.UUID | None = None,
    status: PlanStatus | None = None,
    principal: Principal = Depends(require(MANAGE)),
) -> list[FeePlanOut]:
    async with tenant(principal) as db:
        year = await ops.resolve_year(db, academic_year_id, required=False)
        if year is None:
            return []
        stmt = select(FeePlan).where(FeePlan.academic_year_id == year.id)
        if status:
            stmt = stmt.where(FeePlan.status == status)
        rows = await db.execute(stmt.order_by(func.lower(FeePlan.name), FeePlan.version.desc()))
        return await plan_outs(db, list(rows.scalars()))


@router.get("/plans/{plan_id}", response_model=FeePlanOut)
async def get_plan(
    plan_id: uuid.UUID, principal: Principal = Depends(require(MANAGE))
) -> FeePlanOut:
    async with tenant(principal) as db:
        return (await plan_outs(db, [await _plan(db, plan_id)]))[0]


@router.post("/plans", response_model=FeePlanOut, status_code=201)
async def create_plan(
    body: FeePlanInput, principal: Principal = Depends(require(MANAGE))
) -> FeePlanOut:
    try:
        async with tenant(principal) as db:
            p = await _write_plan(db, principal, body, None)
            audit(principal, db, "fee_plan.created", "fee_plan", p.id, name=p.name)
            return (await plan_outs(db, [p]))[0]
    except DBAPIError as exc:
        raise _plan_conflict(exc) from exc


@router.put("/plans/{plan_id}", response_model=FeePlanOut)
async def update_plan(
    plan_id: uuid.UUID, body: FeePlanInput, principal: Principal = Depends(require(MANAGE))
) -> FeePlanOut:
    """Drafts only. A plan in use never changes: make a new version."""
    try:
        async with tenant(principal) as db:
            p = await _plan(db, plan_id, lock=True)
            if p.status != "draft":
                raise AppError(
                    "plan_in_use", "A plan in use can't be edited. Make a new version.", 409
                )
            await _write_plan(db, principal, body, p)
            audit(principal, db, "fee_plan.updated", "fee_plan", p.id, name=p.name)
            return (await plan_outs(db, [p]))[0]
    except DBAPIError as exc:
        raise _plan_conflict(exc) from exc


@router.post("/plans/{plan_id}/version", response_model=FeePlanOut, status_code=201)
async def new_version(
    plan_id: uuid.UUID, principal: Principal = Depends(require(MANAGE))
) -> FeePlanOut:
    """A draft copy to change. The plan in use goes on until students are moved."""
    try:
        async with tenant(principal) as db:
            old = await _plan(db, plan_id)
            newest = (
                await db.execute(
                    select(func.max(FeePlan.version)).where(
                        FeePlan.academic_year_id == old.academic_year_id,
                        func.lower(FeePlan.name) == old.name.lower(),
                    )
                )
            ).scalar_one()
            skip = {
                "id",
                "version",
                "previous_plan_id",
                "status",
                "created_by",
                "activated_by",
                "activated_at",
                "created_at",
                "updated_at",
            }
            p = FeePlan(
                version=newest + 1,
                previous_plan_id=old.id,
                created_by=principal.user_id,
                **{
                    c.key: getattr(old, c.key)
                    for c in FeePlan.__mapper__.column_attrs
                    if c.key not in skip
                },
            )
            db.add(p)
            await db.flush()
            parts = (await billing.plan_parts(db, [old.id]))[old.id]
            for i, _ in parts.items:
                db.add(
                    FeePlanItem(
                        school_id=p.school_id,
                        plan_id=p.id,
                        head_id=i.head_id,
                        position=i.position,
                        amount_minor=i.amount_minor,
                        charged=i.charged,
                    )
                )
            for x in parts.installments:
                db.add(
                    FeePlanInstallment(
                        school_id=p.school_id,
                        plan_id=p.id,
                        position=x.position,
                        label=x.label,
                        issue_on=x.issue_on,
                        due_on=x.due_on,
                    )
                )
            await db.flush()
            audit(principal, db, "fee_plan.versioned", "fee_plan", p.id, version=p.version)
            return (await plan_outs(db, [p]))[0]
    except DBAPIError as exc:
        raise _plan_conflict(exc) from exc


@router.post("/plans/{plan_id}/activate", response_model=FeePlanOut)
async def activate_plan(
    plan_id: uuid.UUID, principal: Principal = Depends(require(APPROVE))
) -> FeePlanOut:
    """Approves its amounts and its late fee rule. From here on it is immutable."""
    async with tenant(principal) as db:
        p = await _plan(db, plan_id, lock=True)
        if p.status != "draft":
            raise AppError("not_draft", "Only a draft can be activated.", 409)
        s = await ledger.settings_row(db, principal.school_id)
        second_person(s, principal, p.created_by)
        p.status, p.activated_by, p.activated_at = "active", principal.user_id, datetime.now(UTC)
        audit(principal, db, "fee_plan.activated", "fee_plan", p.id, name=p.name)
        await db.flush()
        return (await plan_outs(db, [p]))[0]


@router.post("/plans/{plan_id}/archive", response_model=FeePlanOut)
async def archive_plan(
    plan_id: uuid.UUID, principal: Principal = Depends(require(MANAGE))
) -> FeePlanOut:
    async with tenant(principal) as db:
        p = await _plan(db, plan_id, lock=True)
        out = (await plan_outs(db, [p]))[0]
        if out.assigned_students:
            raise AppError(
                "plan_assigned", "Students still have this plan. Move them to another first.", 409
            )
        if p.status == "archived":
            raise AppError("already_archived", "This plan is already archived.", 409)
        p.status = "archived"
        audit(principal, db, "fee_plan.archived", "fee_plan", p.id, name=p.name)
        await db.flush()
        return (await plan_outs(db, [p]))[0]


# ---- who has which plan --------------------------------------------------------------------------


async def _assign(
    db: AsyncSession,
    principal: Principal,
    plan: FeePlan,
    students: Sequence[uuid.UUID],
    starts_on: date | None,
    reason: str | None,
) -> AssignResult:
    if plan.status != "active":
        raise AppError("plan_not_active", "Activate the plan before giving it to students.", 409)
    await ledger.lock_accounts(db, principal.school_id, students)
    has = set(
        (
            await db.execute(
                select(FeeAssignment.student_id).where(
                    FeeAssignment.plan_id == plan.id,
                    FeeAssignment.status == "active",
                    FeeAssignment.student_id.in_(students),
                )
            )
        ).scalars()
    )
    new = [i for i in students if i not in has]
    for i in new:
        db.add(
            FeeAssignment(
                school_id=principal.school_id,
                student_id=i,
                academic_year_id=plan.academic_year_id,
                plan_id=plan.id,
                starts_on=starts_on or plan.effective_from,
                reason=reason,
                assigned_by=principal.user_id,
            )
        )
    await db.flush()
    return AssignResult(assigned=len(new), already=len(has))


@router.post("/plans/{plan_id}/assign", response_model=AssignResult)
async def assign_plan(
    plan_id: uuid.UUID, body: AssignPlanInput, principal: Principal = Depends(require(MANAGE))
) -> AssignResult:
    async with tenant(principal) as db:
        plan = await _plan(db, plan_id)
        if body.student_ids:
            found = set(
                (
                    await db.execute(
                        select(Student.id).where(
                            Student.id.in_(body.student_ids), Student.status == "active"
                        )
                    )
                ).scalars()
            )
            if found != set(body.student_ids):
                raise NotFoundError("One of these students doesn't exist or has left.")
            students = sorted(found)
        else:
            students = await billing.matching_students(db, plan)
        out = await _assign(db, principal, plan, students, body.starts_on, body.reason)
        audit(principal, db, "fee_plan.assigned", "fee_plan", plan.id, students=out.assigned)
        return out


@router.post("/students/{student_id}/plan", response_model=list[FeeAssignmentOut])
async def change_plan(
    student_id: uuid.UUID, body: ChangePlanInput, principal: Principal = Depends(require(MANAGE))
) -> list[FeeAssignmentOut]:
    async with tenant(principal) as db:
        student = await db.get(Student, student_id)
        if student is None:
            raise NotFoundError("That student doesn't exist.")
        today = await ops.school_today(db, principal.school_id)
        starts = body.starts_on or today
        if body.ends_assignment_id:
            await ledger.lock_accounts(db, principal.school_id, [student_id])
            a = await db.get(FeeAssignment, body.ends_assignment_id, with_for_update=True)
            if a is None or a.student_id != student_id:
                raise NotFoundError("That fee plan isn't assigned to this student.")
            if a.status != "active":
                raise AppError("already_ended", "This plan has already ended.", 409)
            a.status, a.ended_on, a.ended_by = "ended", starts, principal.user_id
            a.end_reason = body.reason
            await db.flush()
        if body.plan_id:
            plan = await _plan(db, body.plan_id)
            got = await _assign(db, principal, plan, [student_id], starts, body.reason)
            if got.already:
                raise AppError("already_assigned", "The student already has this plan.", 409)
        audit(
            principal,
            db,
            "fee_assignment.changed",
            "student",
            student_id,
            started=str(body.plan_id) if body.plan_id else None,
            ended=str(body.ends_assignment_id) if body.ends_assignment_id else None,
            reason=body.reason,
        )
        return await fee_views.assignment_outs(db, student_id)


@router.put("/students/{student_id}/categories", response_model=AccountCategories)
async def set_categories(
    student_id: uuid.UUID,
    body: AccountCategories,
    principal: Principal = Depends(require(MANAGE)),
) -> AccountCategories:
    async with tenant(principal) as db:
        if await db.get(Student, student_id) is None:
            raise NotFoundError("That student doesn't exist.")
        s = await ledger.settings_row(db, principal.school_id)
        if (body.student_category and body.student_category not in s.student_categories) or (
            body.admission_category and body.admission_category not in s.admission_categories
        ):
            raise AppError("unknown_category", "Choose one of the school's categories.", 422)
        await ledger.lock_accounts(db, principal.school_id, [student_id])
        a = await db.get(FeeAccount, (principal.school_id, student_id))
        assert a is not None
        before = {"student": a.student_category, "admission": a.admission_category}
        a.student_category, a.admission_category = body.student_category, body.admission_category
        audit(principal, db, "fee_account.categories_set", "student", student_id, before=before)
        return body


# ---- concessions ---------------------------------------------------------------------------------


@router.get("/concessions", response_model=list[ConcessionOut])
async def list_concessions(
    status: ConcessionStatus | None = None,
    student_id: uuid.UUID | None = None,
    limit: int = Query(100, ge=1, le=300),
    principal: Principal = Depends(require(MANAGE)),
) -> list[ConcessionOut]:
    async with tenant(principal) as db:
        stmt = select(FeeConcession)
        if status:
            stmt = stmt.where(FeeConcession.status == status)
        if student_id:
            stmt = stmt.where(FeeConcession.student_id == student_id)
        rows = await db.execute(stmt.order_by(FeeConcession.created_at.desc()).limit(limit))
        return await fee_views.concession_outs(db, list(rows.scalars()))


@router.post("/concessions", response_model=ConcessionOut, status_code=201)
async def request_concession(
    body: ConcessionInput, principal: Principal = Depends(require(MANAGE))
) -> ConcessionOut:
    """A request. It changes nothing until someone with approval rights accepts it."""
    async with tenant(principal) as db:
        if await db.get(Student, body.student_id) is None:
            raise NotFoundError("That student doesn't exist.")
        if body.head_id and await db.get(FeeHead, body.head_id) is None:
            raise NotFoundError("That fee doesn't exist.")
        year = await ops.resolve_year(db, None)
        assert year is not None
        starts, ends = body.starts_on or year.starts_on, body.ends_on or year.ends_on
        if ends < starts:
            raise AppError("invalid_range", "The concession can't end before it starts.", 422)
        c = FeeConcession(
            school_id=principal.school_id,
            academic_year_id=year.id,
            requested_by=principal.user_id,
            **body.model_dump(exclude={"starts_on", "ends_on"}),
            starts_on=starts,
            ends_on=ends,
        )
        db.add(c)
        await db.flush()
        audit(
            principal,
            db,
            "concession.requested",
            "fee_concession",
            c.id,
            concession=c.kind,
            percent_bp=c.percent_bp,
            amount_minor=c.amount_minor,
        )
        await db.refresh(c)
        return (await fee_views.concession_outs(db, [c]))[0]


async def _concession(db: AsyncSession, concession_id: uuid.UUID) -> FeeConcession:
    c = await db.get(FeeConcession, concession_id)
    if c is None:
        raise NotFoundError("That concession doesn't exist.")
    await ledger.lock_accounts(db, c.school_id, [c.student_id])
    await db.refresh(c, with_for_update=True)
    return c


@router.post("/concessions/{concession_id}/decide", response_model=ConcessionOut)
async def decide_concession(
    concession_id: uuid.UUID, body: Decision, principal: Principal = Depends(require(APPROVE))
) -> ConcessionOut:
    """Applies to invoices created from now on. For an issued invoice use a credit note."""
    async with tenant(principal) as db:
        c = await _concession(db, concession_id)
        if c.status != "pending":
            raise AppError("already_decided", "This request has already been decided.", 409)
        s = await ledger.settings_row(db, principal.school_id)
        second_person(s, principal, c.requested_by)
        c.status = "approved" if body.approve else "rejected"
        c.decided_by, c.decided_at = principal.user_id, datetime.now(UTC)
        c.decision_note = body.note
        audit(principal, db, f"concession.{c.status}", "fee_concession", c.id, note=body.note)
        await db.flush()
        return (await fee_views.concession_outs(db, [c]))[0]


@router.post("/concessions/{concession_id}/revoke", response_model=ConcessionOut)
async def revoke_concession(
    concession_id: uuid.UUID, body: FeeReason, principal: Principal = Depends(require(APPROVE))
) -> ConcessionOut:
    async with tenant(principal) as db:
        c = await _concession(db, concession_id)
        if c.status != "approved":
            raise AppError("not_approved", "Only an approved concession can be revoked.", 409)
        c.status, c.revoked_by, c.revoked_at = "revoked", principal.user_id, datetime.now(UTC)
        c.revoke_reason = body.reason
        audit(principal, db, "concession.revoked", "fee_concession", c.id, reason=body.reason)
        await db.flush()
        return (await fee_views.concession_outs(db, [c]))[0]


# ---- the online payment account ------------------------------------------------------------------


def _gateway_out(a: PaymentGatewayAccount) -> GatewayOut:
    return GatewayOut.model_validate(
        {
            "id": a.id,
            "provider": a.provider,
            "mode": a.mode,
            "label": a.label,
            "key_hint": f"…{a.key_id[-4:]}",
            "active": a.status == "active",
            "webhook_url": get_settings().public_api_url.rstrip("/") + checkout.webhook_path(a),
            "last_webhook_at": a.last_webhook_at,
        }
    )


async def _gateways(db: AsyncSession) -> GatewayList:
    rows = await db.execute(
        select(PaymentGatewayAccount).order_by(PaymentGatewayAccount.created_at.desc())
    )
    s = get_settings()
    return GatewayList(
        accounts=[_gateway_out(a) for a in rows.scalars()],
        simulator_available=factory.allowed("simulator", "test"),
        live_allowed=factory.allowed("razorpay", "live", s),
    )


def _check_key(provider: str, key_id: str) -> str:
    mode = factory.mode_of(provider, key_id)
    if mode is None:
        raise AppError("invalid_key", "This isn't a Razorpay key id.", 422)
    if not factory.allowed(provider, mode):
        message = (
            "Live payments are switched off on this installation."
            if mode == "live"
            else "Test payments can't be used here: they would clear real dues."
        )
        raise AppError("gateway_not_allowed", message, 409)
    return mode


@router.get("/gateway", response_model=GatewayList)
async def list_gateways(principal: Principal = Depends(require(GATEWAY))) -> GatewayList:
    async with tenant(principal) as db:
        return await _gateways(db)


@router.post("/gateway", response_model=GatewayList, status_code=201)
async def add_gateway(
    body: GatewayInput, principal: Principal = Depends(require(GATEWAY))
) -> GatewayList:
    if body.provider == "simulator":
        key_id, key, hook = "simulator", secrets.token_urlsafe(24), secrets.token_urlsafe(32)
    elif body.key_id and body.key_secret and body.webhook_secret:
        key_id, key, hook = body.key_id, body.key_secret, body.webhook_secret
    else:
        raise AppError("keys_required", "Enter the key id, key secret and webhook secret.", 422)
    mode = _check_key(body.provider, key_id)
    async with tenant(principal) as db:
        new_id = uuid.uuid4()
        db.add(
            PaymentGatewayAccount(
                id=new_id,
                school_id=principal.school_id,
                provider=body.provider,
                mode=mode,
                label=body.label,
                key_id=key_id,
                key_secret_encrypted=checkout.seal(new_id, "key", key),
                webhook_secret_encrypted=checkout.seal(new_id, "webhook", hook),
                updated_by=principal.user_id,
            )
        )
        await db.flush()
        audit(
            principal,
            db,
            "payment_gateway.added",
            "payment_gateway",
            new_id,
            provider=body.provider,
            mode=mode,
        )
        return await _gateways(db)


async def _gateway(db: AsyncSession, account_id: uuid.UUID) -> PaymentGatewayAccount:
    a = await db.get(PaymentGatewayAccount, account_id, with_for_update=True)
    if a is None:
        raise NotFoundError("That payment account doesn't exist.")
    return a


@router.post("/gateway/{account_id}/secrets", response_model=GatewayList)
async def rotate_gateway(
    account_id: uuid.UUID, body: GatewayRotate, principal: Principal = Depends(require(GATEWAY))
) -> GatewayList:
    async with tenant(principal) as db:
        a = await _gateway(db, account_id)
        if a.provider == "simulator":
            raise AppError("no_secrets", "The simulator has no keys to change.", 409)
        if body.key_id:
            if _check_key(a.provider, body.key_id) != a.mode:
                raise AppError("mode_mismatch", "Add a separate account for live keys.", 409)
            a.key_id = body.key_id
        if body.key_secret:
            a.key_secret_encrypted = checkout.seal(a.id, "key", body.key_secret)
        if body.webhook_secret:
            a.previous_webhook_secret_encrypted = a.webhook_secret_encrypted
            a.webhook_secret_encrypted = checkout.seal(a.id, "webhook", body.webhook_secret)
        a.updated_by = principal.user_id
        audit(principal, db, "payment_gateway.keys_changed", "payment_gateway", a.id)
        await db.flush()
        return await _gateways(db)


@router.post("/gateway/{account_id}/status", response_model=GatewayList)
async def set_gateway_status(
    account_id: uuid.UUID,
    body: GatewayStatusInput,
    principal: Principal = Depends(require(GATEWAY)),
) -> GatewayList:
    """One account at a time. An account that is switched off still receives its webhooks, so
    payments already under way are not lost."""
    async with tenant(principal) as db:
        a = await _gateway(db, account_id)
        if body.active:
            if not factory.allowed(a.provider, a.mode):
                raise AppError("gateway_not_allowed", "This account can't be used here.", 409)
            others = await db.execute(
                select(PaymentGatewayAccount).where(
                    PaymentGatewayAccount.status == "active", PaymentGatewayAccount.id != a.id
                )
            )
            for o in others.scalars():
                o.status = "inactive"
            await db.flush()
        a.status = "active" if body.active else "inactive"
        a.updated_by = principal.user_id
        audit(
            principal,
            db,
            "payment_gateway.status_changed",
            "payment_gateway",
            a.id,
            status=a.status,
        )
        await db.flush()
        return await _gateways(db)


def student_search(q: str) -> Any:
    like = "%" + q.strip().replace("\\", r"\\").replace("%", r"\%").replace("_", r"\_") + "%"
    return or_(Student.full_name.ilike(like), Student.admission_number.ilike(like))
