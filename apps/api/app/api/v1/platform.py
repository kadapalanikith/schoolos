"""Platform super admin workspace. Every route requires an explicit platform permission,
which only a platform_super_admin with a verified second factor holds. School admins
can never reach these routes (their sessions carry no platform permissions)."""

import re
import secrets
import uuid
from datetime import UTC, datetime
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError

from app.auth.principal import Principal, require
from app.core.errors import AppError, NotFoundError
from app.db.session import scoped_session
from app.models import AuditEvent, Membership, PlatformAuditEvent, School, SchoolApplication, User
from app.schemas.common import Page
from app.schemas.onboarding import (
    ApplicationDetail,
    ApplicationSummary,
    ApprovalResult,
    AuditEntry,
    Decision,
    PlatformDashboard,
    RejectDecision,
    SchoolDetail,
    SchoolSummary,
    SuspendRequest,
)
from app.services import invitations
from app.services.audit import record_platform, record_tenant

router = APIRouter(prefix="/platform", tags=["platform"])

review = require("platform.schools.review")
manage = require("platform.schools.manage")
audit_read = require("platform.audit.read")


def _summary(a: SchoolApplication) -> ApplicationSummary:
    return ApplicationSummary(
        id=a.id,
        reference_code=a.reference_code,
        status=a.status,
        school_name=a.school_name,
        city=a.city,
        state=a.state,
        contact_name=a.contact_name,
        created_at=a.created_at,
        reviewed_at=a.reviewed_at,
    )


def _detail(
    a: SchoolApplication, duplicates: list[SchoolApplication] | None = None
) -> ApplicationDetail:
    return ApplicationDetail(
        **_summary(a).model_dump(),
        address_line1=a.address_line1,
        address_line2=a.address_line2,
        district=a.district,
        postal_code=a.postal_code,
        board=a.board,
        udise_code=a.udise_code,
        estimated_students=a.estimated_students,
        contact_role=a.contact_role,
        contact_email=a.contact_email,
        contact_phone=a.contact_phone,
        decision_reason=a.decision_reason,
        school_id=a.school_id,
        possible_duplicates=[_summary(d) for d in duplicates or []],
    )


def _escape_like(q: str) -> str:
    return re.sub(r"([\\%_])", r"\\\1", q)


# ---- dashboard ----------------------------------------------------------------------------------


@router.get("/dashboard", response_model=PlatformDashboard)
async def dashboard(principal: Principal = Depends(review)) -> PlatformDashboard:
    async with scoped_session(scope="platform") as db:
        pending = (
            await db.execute(
                select(func.count())
                .select_from(SchoolApplication)
                .where(SchoolApplication.status == "pending")
            )
        ).scalar_one()
        total = (await db.execute(select(func.count()).select_from(SchoolApplication))).scalar_one()
        by_status = dict(
            (await db.execute(select(School.status, func.count()).group_by(School.status))).all()
        )
        events = (
            await db.execute(
                select(PlatformAuditEvent).order_by(PlatformAuditEvent.created_at.desc()).limit(10)
            )
        ).scalars()
        return PlatformDashboard(
            applications_pending=pending,
            applications_total=total,
            schools_by_status={str(k): int(v) for k, v in by_status.items()},
            recent_events=[_platform_entry(e) for e in events],
        )


# ---- applications -------------------------------------------------------------------------------


@router.get("/applications", response_model=Page[ApplicationSummary])
async def list_applications(
    status: Literal["pending", "approved", "rejected"] | None = None,
    q: str | None = Query(None, max_length=100),
    page: int = Query(1, ge=1, le=10_000),
    page_size: int = Query(20, ge=1, le=100),
    principal: Principal = Depends(review),
) -> Page[ApplicationSummary]:
    stmt = select(SchoolApplication)
    if status:
        stmt = stmt.where(SchoolApplication.status == status)
    if q:
        like = f"%{_escape_like(q.strip())}%"
        stmt = stmt.where(
            or_(
                SchoolApplication.school_name.ilike(like),
                SchoolApplication.reference_code.ilike(like),
                SchoolApplication.city.ilike(like),
                SchoolApplication.contact_email.ilike(like),
            )
        )
    async with scoped_session(scope="platform") as db:
        total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
        rows = (
            await db.execute(
                stmt.order_by(SchoolApplication.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).scalars()
        return Page(items=[_summary(r) for r in rows], total=total, page=page, page_size=page_size)


@router.get("/applications/{application_id}", response_model=ApplicationDetail)
async def get_application(
    application_id: uuid.UUID, principal: Principal = Depends(review)
) -> ApplicationDetail:
    async with scoped_session(scope="platform") as db:
        a = await db.get(SchoolApplication, application_id)
        if a is None:
            raise NotFoundError
        conds = [
            SchoolApplication.normalized_name == a.normalized_name,
            SchoolApplication.contact_email == a.contact_email,
        ]
        if a.udise_code:
            conds.append(SchoolApplication.udise_code == a.udise_code)
        dups = list(
            (
                await db.execute(
                    select(SchoolApplication)
                    .where(SchoolApplication.id != a.id, or_(*conds))
                    .limit(10)
                )
            ).scalars()
        )
        return _detail(a, dups)


def _slugify(name: str) -> str:
    base = re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")[:40] or "school"
    return f"{base}-{secrets.token_hex(3)}"


@router.post("/applications/{application_id}/approve", response_model=ApprovalResult)
async def approve_application(
    application_id: uuid.UUID, body: Decision, principal: Principal = Depends(review)
) -> ApprovalResult:
    """Atomic: school (status approved), first school-admin membership (invited) and a
    single-use invitation are created together with the decision and its audit records."""
    now = datetime.now(UTC)
    actor = principal.actor()
    try:
        async with scoped_session(scope="platform") as db:
            a = (
                await db.execute(
                    select(SchoolApplication)
                    .where(SchoolApplication.id == application_id)
                    .with_for_update()
                )
            ).scalar_one_or_none()
            if a is None:
                raise NotFoundError
            if a.status != "pending":
                raise AppError(
                    "application_already_decided", f"This application was already {a.status}.", 409
                )
            school = School(
                slug=_slugify(a.school_name),
                name=a.school_name,
                status="approved",
                address_line1=a.address_line1,
                address_line2=a.address_line2,
                city=a.city,
                district=a.district,
                state=a.state,
                postal_code=a.postal_code,
                contact_email=a.contact_email,
                contact_phone=a.contact_phone,
                board=a.board,
                udise_code=a.udise_code,
                application_id=a.id,
            )
            db.add(school)
            await db.flush()
            user = (
                await db.execute(select(User).where(User.email == a.contact_email))
            ).scalar_one_or_none()
            if user is None:
                user = User(full_name=a.contact_name, email=a.contact_email, status="invited")
                db.add(user)
                await db.flush()
            if user.status == "suspended":
                raise AppError(
                    "contact_account_suspended",
                    "The contact's SchoolOS account is suspended. Resolve this before approving.",
                    409,
                )
            membership = Membership(
                school_id=school.id,
                user_id=user.id,
                role="school_admin",
                status="invited",
                created_by=principal.user_id,
            )
            db.add(membership)
            await db.flush()
            issued = await invitations.issue(
                db,
                school_id=school.id,
                membership_id=membership.id,
                user_id=user.id,
                role="school_admin",
                created_by=principal.user_id,
            )
            a.status, a.reviewed_by, a.reviewed_at, a.decision_reason, a.school_id = (
                "approved",
                principal.user_id,
                now,
                body.reason,
                school.id,
            )
            record_platform(
                db,
                actor=actor,
                action="school_application.approved",
                entity_type="school_application",
                entity_id=a.id,
                school_id=school.id,
                metadata={"reference_code": a.reference_code},
            )
            record_tenant(
                db,
                school_id=school.id,
                actor=actor,
                action="school.created",
                entity_type="school",
                entity_id=school.id,
                metadata={"application": a.reference_code},
            )
            record_tenant(
                db,
                school_id=school.id,
                actor=actor,
                action="invitation.issued",
                entity_type="membership",
                entity_id=membership.id,
                metadata={"role": "school_admin"},
            )
            detail = _detail(a)
            email, full_name, school_name, school_id = (
                user.email,
                user.full_name,
                school.name,
                school.id,
            )
    except IntegrityError as exc:
        raise AppError(
            "school_conflict",
            "A school with these details already exists. Check for duplicates.",
            409,
        ) from exc
    delivered = await invitations.deliver(
        issued,
        email=email,
        full_name=full_name,
        school_name=school_name,
        role_label="school administrator",
    )
    return ApprovalResult(
        application=detail,
        school_id=school_id,
        invitation_delivered=delivered,
        activation_url=None if delivered else issued.url,
    )


@router.post("/applications/{application_id}/reject", response_model=ApplicationDetail)
async def reject_application(
    application_id: uuid.UUID, body: RejectDecision, principal: Principal = Depends(review)
) -> ApplicationDetail:
    async with scoped_session(scope="platform") as db:
        a = (
            await db.execute(
                select(SchoolApplication)
                .where(SchoolApplication.id == application_id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        if a is None:
            raise NotFoundError
        if a.status != "pending":
            raise AppError(
                "application_already_decided", f"This application was already {a.status}.", 409
            )
        a.status, a.reviewed_by, a.reviewed_at, a.decision_reason = (
            "rejected",
            principal.user_id,
            datetime.now(UTC),
            body.reason,
        )
        record_platform(
            db,
            actor=principal.actor(),
            action="school_application.rejected",
            entity_type="school_application",
            entity_id=a.id,
            metadata={"reference_code": a.reference_code},
        )
        return _detail(a)


# ---- schools ------------------------------------------------------------------------------------


def _school_summary(s: School) -> SchoolSummary:
    return SchoolSummary(
        id=s.id,
        name=s.name,
        slug=s.slug,
        status=s.status,
        city=s.city,
        state=s.state,
        created_at=s.created_at,
        onboarding_completed_at=s.onboarding_completed_at,
    )


@router.get("/schools", response_model=Page[SchoolSummary])
async def list_schools(
    status: Literal["approved", "active", "suspended", "archived"] | None = None,
    q: str | None = Query(None, max_length=100),
    page: int = Query(1, ge=1, le=10_000),
    page_size: int = Query(20, ge=1, le=100),
    principal: Principal = Depends(manage),
) -> Page[SchoolSummary]:
    stmt = select(School)
    if status:
        stmt = stmt.where(School.status == status)
    if q:
        like = f"%{_escape_like(q.strip())}%"
        stmt = stmt.where(
            or_(School.name.ilike(like), School.city.ilike(like), School.slug.ilike(like))
        )
    async with scoped_session(scope="platform") as db:
        total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
        rows = (
            await db.execute(
                stmt.order_by(School.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).scalars()
        return Page(
            items=[_school_summary(r) for r in rows], total=total, page=page, page_size=page_size
        )


async def _school_detail(db, school: School) -> SchoolDetail:  # type: ignore[no-untyped-def]
    counts = dict(
        (
            await db.execute(
                select(Membership.role, func.count())
                .where(Membership.school_id == school.id, Membership.status == "active")
                .group_by(Membership.role)
            )
        ).all()
    )
    return SchoolDetail(
        **_school_summary(school).model_dump(),
        address_line1=school.address_line1,
        address_line2=school.address_line2,
        district=school.district,
        postal_code=school.postal_code,
        contact_email=school.contact_email,
        contact_phone=school.contact_phone,
        board=school.board,
        udise_code=school.udise_code,
        timezone=school.timezone,
        locale=school.locale,
        suspended_at=school.suspended_at,
        suspension_reason=school.suspension_reason,
        member_counts={str(k): int(v) for k, v in counts.items()},
    )


@router.get("/schools/{school_id}", response_model=SchoolDetail)
async def get_school(school_id: uuid.UUID, principal: Principal = Depends(manage)) -> SchoolDetail:
    async with scoped_session(scope="platform") as db:
        school = await db.get(School, school_id)
        if school is None:
            raise NotFoundError
        return await _school_detail(db, school)


@router.post("/schools/{school_id}/suspend", response_model=SchoolDetail)
async def suspend_school(
    school_id: uuid.UUID, body: SuspendRequest, principal: Principal = Depends(manage)
) -> SchoolDetail:
    """Suspension takes effect on every member's next request (status is checked per request)."""
    async with scoped_session(scope="platform") as db:
        school = (
            await db.execute(select(School).where(School.id == school_id).with_for_update())
        ).scalar_one_or_none()
        if school is None:
            raise NotFoundError
        if school.status not in ("approved", "active"):
            raise AppError(
                "invalid_transition", f"A {school.status} school cannot be suspended.", 409
            )
        previous = school.status
        school.status, school.suspended_at, school.suspension_reason = (
            "suspended",
            datetime.now(UTC),
            body.reason,
        )
        record_platform(
            db,
            actor=principal.actor(),
            action="school.suspended",
            entity_type="school",
            entity_id=school.id,
            school_id=school.id,
            metadata={"previous_status": previous},
        )
        record_tenant(
            db,
            school_id=school.id,
            actor=principal.actor(),
            action="school.suspended",
            entity_type="school",
            entity_id=school.id,
        )
        return await _school_detail(db, school)


@router.post("/schools/{school_id}/reactivate", response_model=SchoolDetail)
async def reactivate_school(
    school_id: uuid.UUID, body: Decision, principal: Principal = Depends(manage)
) -> SchoolDetail:
    async with scoped_session(scope="platform") as db:
        school = (
            await db.execute(select(School).where(School.id == school_id).with_for_update())
        ).scalar_one_or_none()
        if school is None:
            raise NotFoundError
        if school.status != "suspended":
            raise AppError(
                "invalid_transition", f"A {school.status} school cannot be reactivated.", 409
            )
        school.status = "active" if school.onboarding_completed_at else "approved"
        school.suspended_at, school.suspension_reason = None, None
        record_platform(
            db,
            actor=principal.actor(),
            action="school.reactivated",
            entity_type="school",
            entity_id=school.id,
            school_id=school.id,
            metadata={"new_status": school.status},
        )
        record_tenant(
            db,
            school_id=school.id,
            actor=principal.actor(),
            action="school.reactivated",
            entity_type="school",
            entity_id=school.id,
        )
        return await _school_detail(db, school)


# ---- audit --------------------------------------------------------------------------------------


def _platform_entry(e: PlatformAuditEvent) -> AuditEntry:
    return AuditEntry(
        id=e.id,
        created_at=e.created_at,
        action=e.action,
        outcome=e.outcome,
        entity_type=e.entity_type,
        entity_id=e.entity_id,
        actor_user_id=e.actor_user_id,
        school_id=e.school_id,
        summary=e.summary,
        metadata=e.metadata_,
    )


def _tenant_entry(e: AuditEvent) -> AuditEntry:
    return AuditEntry(
        id=e.id,
        created_at=e.created_at,
        action=e.action,
        outcome=e.outcome,
        entity_type=e.entity_type,
        entity_id=e.entity_id,
        actor_user_id=e.actor_user_id,
        actor_role=e.actor_role,
        school_id=e.school_id,
        summary=e.summary,
        metadata=e.metadata_,
    )


@router.get("/audit", response_model=Page[AuditEntry])
async def platform_audit(
    source: Literal["platform", "school"] = "platform",
    school_id: uuid.UUID | None = None,
    action: str | None = Query(None, max_length=100),
    outcome: Literal["success", "denied", "failure"] | None = None,
    page: int = Query(1, ge=1, le=10_000),
    page_size: int = Query(50, ge=1, le=100),
    principal: Principal = Depends(audit_read),
) -> Page[AuditEntry]:
    model = PlatformAuditEvent if source == "platform" else AuditEvent
    stmt = select(model)
    if school_id:
        stmt = stmt.where(model.school_id == school_id)
    if action:
        stmt = stmt.where(model.action.like(f"{_escape_like(action)}%"))
    if outcome:
        stmt = stmt.where(model.outcome == outcome)
    async with scoped_session(scope="platform") as db:
        total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
        rows = (
            await db.execute(
                stmt.order_by(model.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).scalars()
        conv = _platform_entry if source == "platform" else _tenant_entry
        return Page(items=[conv(r) for r in rows], total=total, page=page, page_size=page_size)  # type: ignore[arg-type]
