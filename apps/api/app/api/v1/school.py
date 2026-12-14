"""School workspace (tenant) endpoints. school_id always comes from the authenticated
membership (`principal.school_id`) and every query runs inside a tenant transaction, so
PostgreSQL RLS confines it to that school even if application code were wrong."""

import re
import uuid
from contextlib import AbstractAsyncContextManager
from datetime import UTC, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import ColumnElement, func, or_, select, text, update
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.principal import Principal, require
from app.auth.sessions import revoke_all_for_user
from app.core import ratelimit
from app.core.config import get_settings
from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.core.rbac import PASSWORD_ROLES, Role, can_grant
from app.core.security import mask_email, mask_phone, new_token, token_hash
from app.db.session import scoped_session
from app.integrations import email as email_delivery
from app.integrations.sms import guard as sms_guard
from app.models import (
    AccountToken,
    AuditEvent,
    GuardianLink,
    Invitation,
    Membership,
    School,
    Student,
    User,
)
from app.schemas.common import Page
from app.schemas.onboarding import AuditEntry, SchoolProfile, SetupRequest
from app.schemas.school import (
    ChildOut,
    GuardianLinkCreate,
    GuardianLinkOut,
    InviteResult,
    MemberInvite,
    MemberOut,
    RecoveryResult,
    RevokeRequest,
    StudentCreate,
    StudentOut,
)
from app.services import invitations
from app.services.audit import record_tenant

router = APIRouter(prefix="/school", tags=["school"])
me_router = APIRouter(prefix="/me", tags=["me"])

ROLE_LABELS = {
    "school_admin": "school administrator",
    "teacher": "teacher",
    "student": "student",
    "parent": "parent",
}
MANAGE_PERMISSION_FOR_ROLE = {
    "school_admin": "school.staff.manage",
    "teacher": "school.staff.manage",
    "student": "school.students.manage",
    "parent": "school.guardians.manage",
}


def tenant(principal: Principal) -> AbstractAsyncContextManager[AsyncSession]:
    """`async with tenant(p) as db` — one transaction bound to the principal's school."""
    return scoped_session(school_id=principal.school_id, user_id=principal.user_id)


def _like(q: str) -> str:
    return "%" + re.sub(r"([\\%_])", r"\\\1", q.strip()) + "%"


# ---- setup / profile ----------------------------------------------------------------------------


def _profile(s: School) -> SchoolProfile:
    return SchoolProfile(
        id=s.id,
        name=s.name,
        status=s.status,
        board=s.board,
        timezone=s.timezone,
        address_line1=s.address_line1,
        address_line2=s.address_line2,
        city=s.city,
        state=s.state,
        postal_code=s.postal_code,
        contact_email=s.contact_email,
        contact_phone=s.contact_phone,
        onboarding_completed_at=s.onboarding_completed_at,
    )


@router.get("/profile", response_model=SchoolProfile)
async def get_profile(
    principal: Principal = Depends(require("school.settings.manage")),
) -> SchoolProfile:
    async with tenant(principal) as db:
        school = await db.get(School, principal.school_id)
        assert school is not None
        return _profile(school)


@router.post("/setup", response_model=SchoolProfile)
async def complete_setup(
    body: SetupRequest, principal: Principal = Depends(require("school.settings.manage"))
) -> SchoolProfile:
    """Initial setup by the school admin. Completing it moves the school from approved to active."""
    async with tenant(principal) as db:
        school = (
            await db.execute(
                select(School).where(School.id == principal.school_id).with_for_update()
            )
        ).scalar_one()
        if school.status not in ("approved", "active"):
            raise AppError("invalid_transition", "This school can't be set up right now.", 409)
        first_time = school.status == "approved"
        for field in (
            "name",
            "board",
            "timezone",
            "address_line1",
            "address_line2",
            "city",
            "state",
            "postal_code",
            "contact_phone",
        ):
            setattr(school, field, getattr(body, field))
        school.contact_email = str(body.contact_email).lower()
        if first_time:
            school.status, school.onboarding_completed_at = "active", datetime.now(UTC)
        record_tenant(
            db,
            school_id=school.id,
            actor=principal.actor(),
            action="school.setup.completed" if first_time else "school.profile.updated",
            entity_type="school",
            entity_id=school.id,
        )
        return _profile(school)


# ---- members ------------------------------------------------------------------------------------


def _member(m: Membership, u: User, inv_exp: datetime | None = None) -> MemberOut:
    return MemberOut(
        membership_id=m.id,
        user_id=u.id,
        full_name=u.full_name,
        role=m.role,
        status=m.status,
        email_masked=mask_email(u.email) if u.email else None,
        phone_masked=mask_phone(u.phone) if u.phone else None,
        login_id=u.login_id,
        created_at=m.created_at,
        invitation_expires_at=inv_exp,
    )


def _any_member_permission(principal: Principal) -> Principal:
    if not principal.permissions & {
        "school.staff.manage",
        "school.students.manage",
        "school.guardians.manage",
    }:
        raise ForbiddenError
    return principal


async def member_manager(principal: Principal = Depends(require())) -> Principal:
    return _any_member_permission(principal)


@router.get("/members", response_model=Page[MemberOut])
async def list_members(
    role: Literal["school_admin", "teacher", "student", "parent"] | None = None,
    status: Literal["invited", "active", "suspended", "revoked"] | None = None,
    q: str | None = Query(None, max_length=100),
    page: int = Query(1, ge=1, le=10_000),
    page_size: int = Query(20, ge=1, le=100),
    principal: Principal = Depends(member_manager),
) -> Page[MemberOut]:
    visible_roles = [
        r for r, perm in MANAGE_PERMISSION_FOR_ROLE.items() if perm in principal.permissions
    ]
    stmt = (
        select(Membership, User)
        .join(User, User.id == Membership.user_id)
        .where(Membership.role.in_(visible_roles))
    )
    if role:
        stmt = stmt.where(Membership.role == role)
    if status:
        stmt = stmt.where(Membership.status == status)
    if q:
        stmt = stmt.where(or_(User.full_name.ilike(_like(q)), User.login_id.ilike(_like(q))))
    async with tenant(principal) as db:
        total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
        rows = (
            await db.execute(
                stmt.order_by(User.full_name).offset((page - 1) * page_size).limit(page_size)
            )
        ).all()
        return Page(
            items=[_member(m, u) for m, u in rows], total=total, page=page, page_size=page_size
        )


async def _find_user_global(
    *, email: str | None = None, phone: str | None = None, login_id: str | None = None
) -> uuid.UUID | None:
    """Identity lookup across schools (one person, many schools). The result is never
    disclosed to the caller beyond creating the membership."""
    cond = (
        User.email == email
        if email
        else (User.phone == phone if phone else User.login_id == login_id)
    )
    async with scoped_session(scope="identity") as db:
        return (await db.execute(select(User.id).where(cond))).scalar_one_or_none()


@router.post("/members", response_model=InviteResult, status_code=201)
async def invite_member(
    body: MemberInvite, principal: Principal = Depends(member_manager)
) -> InviteResult:
    role = Role(body.role)
    if not can_grant(principal.permissions, role):
        raise ForbiddenError("You can't add members with this role.")
    limited = await ratelimit.hit(
        "invite_by_membership",
        str(principal.membership.id if principal.membership else ""),
        200,
        86400,
    )
    if not limited.allowed:
        raise AppError("too_many_attempts", "Too many invitations today. Try again tomorrow.", 429)
    if role == Role.PARENT and body.phone and not sms_guard.destination_allowed(body.phone):
        raise AppError(
            "phone_not_supported",
            "Sign-in codes can only be sent to mobile numbers in supported countries (India).",
            422,
        )
    email = str(body.email).lower() if body.email else None
    existing = (
        await _find_user_global(email=email) if email else await _find_user_global(phone=body.phone)
    )
    try:
        async with tenant(principal) as db:
            if existing is None:
                user = User(
                    full_name=body.full_name,
                    email=email,
                    phone=body.phone if role == Role.PARENT else None,
                    status="invited",
                )
                db.add(user)
                await db.flush()
                user_id = user.id
            else:
                user_id = existing
            membership = Membership(
                school_id=principal.school_id,
                user_id=user_id,
                role=role.value,
                status="active" if role == Role.PARENT else "invited",
                created_by=principal.user_id,
            )
            db.add(membership)
            await db.flush()
            issued = None
            if role in PASSWORD_ROLES:
                issued = await invitations.issue(
                    db,
                    school_id=principal.school_id,
                    membership_id=membership.id,
                    user_id=user_id,
                    role=role.value,
                    created_by=principal.user_id,
                )
            record_tenant(
                db,
                school_id=principal.school_id,
                actor=principal.actor(),
                action="member.added",
                entity_type="membership",
                entity_id=membership.id,
                metadata={"role": role.value, "invited": issued is not None},
            )
            user_row = await db.get(User, user_id)
            assert user_row is not None
            out = _member(membership, user_row, issued.expires_at if issued else None)
            school = await db.get(School, principal.school_id)
            assert school is not None
            school_name, to_email, name = school.name, user_row.email, user_row.full_name
    except IntegrityError as exc:
        raise AppError(
            "member_exists", "This person already has that role in your school.", 409
        ) from exc
    except DBAPIError as exc:
        # memberships_guard: e.g. a platform staff account cannot be added by a school.
        if getattr(exc.orig, "sqlstate", None) == "42501":
            raise AppError(
                "member_not_allowed", "This person can't be added to your school.", 409
            ) from exc
        raise
    delivered = False
    if issued is not None:
        delivered = await invitations.deliver(
            issued,
            email=to_email,
            full_name=name,
            school_name=school_name,
            role_label=ROLE_LABELS[role.value],
        )
    return InviteResult(
        member=out,
        invitation_delivered=delivered or issued is None,
        activation_url=issued.url if issued is not None and not delivered else None,
    )


async def _load_member(
    db: AsyncSession, principal: Principal, membership_id: uuid.UUID
) -> tuple[Membership, User]:
    row = (
        await db.execute(
            select(Membership, User)
            .join(User, User.id == Membership.user_id)
            .where(Membership.id == membership_id)
            .with_for_update(of=Membership)
        )
    ).first()
    if row is None:  # RLS: another school's membership is simply not visible
        raise NotFoundError
    m, u = row
    if MANAGE_PERMISSION_FOR_ROLE[m.role] not in principal.permissions:
        raise ForbiddenError
    return m, u


async def _ensure_not_last_admin(db: AsyncSession, m: Membership) -> None:
    if m.role != "school_admin" or m.status != "active":
        return
    count = (
        await db.execute(
            select(func.count())
            .select_from(Membership)
            .where(Membership.role == "school_admin", Membership.status == "active")
        )
    ).scalar_one()
    if count <= 1:
        raise AppError("last_admin", "A school needs at least one active administrator.", 409)


@router.post("/members/{membership_id}/suspend", response_model=MemberOut)
async def suspend_member(
    membership_id: uuid.UUID, principal: Principal = Depends(member_manager)
) -> MemberOut:
    async with tenant(principal) as db:
        m, u = await _load_member(db, principal, membership_id)
        if principal.membership and m.id == principal.membership.id:
            raise AppError("cannot_suspend_self", "You can't suspend your own access.", 409)
        if m.status not in ("active", "invited"):
            raise AppError("invalid_transition", f"A {m.status} member can't be suspended.", 409)
        await _ensure_not_last_admin(db, m)
        m.status, m.suspended_at = "suspended", datetime.now(UTC)
        record_tenant(
            db,
            school_id=principal.school_id,
            actor=principal.actor(),
            action="member.suspended",
            entity_type="membership",
            entity_id=m.id,
            metadata={"role": m.role},
        )
        return _member(m, u)


@router.post("/members/{membership_id}/reactivate", response_model=MemberOut)
async def reactivate_member(
    membership_id: uuid.UUID, principal: Principal = Depends(member_manager)
) -> MemberOut:
    async with tenant(principal) as db:
        m, u = await _load_member(db, principal, membership_id)
        if m.status != "suspended":
            raise AppError("invalid_transition", f"A {m.status} member can't be reactivated.", 409)
        # Per-school acceptance, not the person's global account state: someone who has a
        # password from another school but never accepted *this* school's invitation goes
        # back to 'invited' (the memberships_guard trigger enforces the same rule).
        accepted = m.role == "parent" or m.accepted_at is not None
        m.status, m.suspended_at = ("active" if accepted else "invited"), None
        record_tenant(
            db,
            school_id=principal.school_id,
            actor=principal.actor(),
            action="member.reactivated",
            entity_type="membership",
            entity_id=m.id,
            metadata={"role": m.role},
        )
        return _member(m, u)


@router.post("/members/{membership_id}/invitation", response_model=InviteResult)
async def resend_invitation(
    membership_id: uuid.UUID, principal: Principal = Depends(member_manager)
) -> InviteResult:
    """Issues a fresh single-use link; any previous link for this member stops working."""
    limited = await ratelimit.hit("invite_resend", str(membership_id), 5, 86400)
    if not limited.allowed:
        raise AppError("too_many_attempts", "This invitation was resent too many times today.", 429)
    async with tenant(principal) as db:
        m, u = await _load_member(db, principal, membership_id)
        if m.status != "invited" or Role(m.role) not in PASSWORD_ROLES:
            raise AppError("invalid_transition", "Only pending invitations can be resent.", 409)
        prev = (
            await db.execute(
                select(func.coalesce(func.max(Invitation.sent_count), 0)).where(
                    Invitation.membership_id == m.id
                )
            )
        ).scalar_one()
        issued = await invitations.issue(
            db,
            school_id=principal.school_id,
            membership_id=m.id,
            user_id=u.id,
            role=m.role,
            created_by=principal.user_id,
            sent_count=int(prev) + 1,
        )
        record_tenant(
            db,
            school_id=principal.school_id,
            actor=principal.actor(),
            action="invitation.resent",
            entity_type="membership",
            entity_id=m.id,
            metadata={"role": m.role},
        )
        school = await db.get(School, principal.school_id)
        assert school is not None
        out, to_email, name, school_name = (
            _member(m, u, issued.expires_at),
            u.email,
            u.full_name,
            school.name,
        )
    delivered = await invitations.deliver(
        issued,
        email=to_email,
        full_name=name,
        school_name=school_name,
        role_label=ROLE_LABELS[m.role],
    )
    return InviteResult(
        member=out, invitation_delivered=delivered, activation_url=None if delivered else issued.url
    )


@router.post("/members/{membership_id}/revoke", response_model=MemberOut)
async def revoke_member(
    membership_id: uuid.UUID, principal: Principal = Depends(member_manager)
) -> MemberOut:
    now = datetime.now(UTC)
    async with tenant(principal) as db:
        m, u = await _load_member(db, principal, membership_id)
        if principal.membership and m.id == principal.membership.id:
            raise AppError("cannot_suspend_self", "You can't remove your own access.", 409)
        await _ensure_not_last_admin(db, m)
        m.status = "revoked"
        await db.execute(
            update(Invitation)
            .where(
                Invitation.membership_id == m.id,
                Invitation.accepted_at.is_(None),
                Invitation.revoked_at.is_(None),
            )
            .values(revoked_at=now)
        )
        if m.role == "parent":
            await db.execute(
                update(GuardianLink)
                .where(GuardianLink.parent_membership_id == m.id, GuardianLink.status != "revoked")
                .values(
                    status="revoked",
                    revoked_by=principal.user_id,
                    revoked_at=now,
                    revocation_reason="membership revoked",
                )
            )
        record_tenant(
            db,
            school_id=principal.school_id,
            actor=principal.actor(),
            action="member.revoked",
            entity_type="membership",
            entity_id=m.id,
            metadata={"role": m.role},
        )
        return _member(m, u)


@router.post("/members/{membership_id}/recovery", response_model=RecoveryResult)
async def start_recovery(
    membership_id: uuid.UUID, principal: Principal = Depends(member_manager)
) -> RecoveryResult:
    """Admin-assisted account recovery (lost password) for teachers and students who
    belong only to this school. Signs the person out everywhere."""
    async with tenant(principal) as db:
        m, u = await _load_member(db, principal, membership_id)
        if m.role not in ("teacher", "student") or m.status != "active" or m.accepted_at is None:
            raise AppError(
                "recovery_not_available",
                "Account recovery is available for active teachers and students.",
                409,
            )
        exclusive = (
            await db.execute(
                text("SELECT app.user_is_exclusive_to_school(:u, :s)"),
                {"u": u.id, "s": principal.school_id},
            )
        ).scalar_one()
        if not exclusive:
            raise AppError(
                "recovery_not_available",
                "This person uses SchoolOS elsewhere. Ask them to use “Forgot password”.",
                409,
            )
        record_tenant(
            db,
            school_id=principal.school_id,
            actor=principal.actor(),
            action="member.recovery_started",
            entity_type="membership",
            entity_id=m.id,
        )
        user_id, to_email, name = u.id, u.email, u.full_name
    token = new_token()
    async with scoped_session(scope="identity") as db:
        db.add(
            AccountToken(
                user_id=user_id,
                purpose="password_reset",
                token_hash=token_hash(token),
                expires_at=datetime.now(UTC) + timedelta(hours=24),
                created_by=principal.user_id,
            )
        )
        await revoke_all_for_user(db, user_id, "admin_recovery")
    url = f"{get_settings().web_app_url}/reset-password#token={token}"
    delivered = bool(to_email) and await email_delivery.send_email(
        to_email or "",
        "Reset your SchoolOS password",
        f"Hello {name},\n\nYour school started a password reset: {url}\n"
        "This link works once and expires in 24 hours.",
    )
    return RecoveryResult(delivered=delivered, reset_url=None if delivered else url)


# ---- students -----------------------------------------------------------------------------------


def _student(s: Student) -> StudentOut:
    return StudentOut(
        id=s.id,
        admission_number=s.admission_number,
        full_name=s.full_name,
        status=s.status,
        has_login=s.user_id is not None,
        created_at=s.created_at,
    )


@router.get("/students", response_model=Page[StudentOut])
async def list_students(
    q: str | None = Query(None, max_length=100),
    page: int = Query(1, ge=1, le=10_000),
    page_size: int = Query(20, ge=1, le=100),
    principal: Principal = Depends(require("school.students.manage")),
) -> Page[StudentOut]:
    stmt = select(Student)
    if q:
        stmt = stmt.where(
            or_(Student.full_name.ilike(_like(q)), Student.admission_number.ilike(_like(q)))
        )
    async with tenant(principal) as db:
        total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
        rows = (
            await db.execute(
                stmt.order_by(Student.full_name).offset((page - 1) * page_size).limit(page_size)
            )
        ).scalars()
        return Page(items=[_student(s) for s in rows], total=total, page=page, page_size=page_size)


@router.post("/students", response_model=StudentOut, status_code=201)
async def create_student(
    body: StudentCreate, principal: Principal = Depends(require("school.students.manage"))
) -> StudentOut:
    try:
        async with tenant(principal) as db:
            s = Student(
                school_id=principal.school_id,
                admission_number=body.admission_number,
                full_name=body.full_name,
                created_by=principal.user_id,
            )
            db.add(s)
            await db.flush()
            record_tenant(
                db,
                school_id=principal.school_id,
                actor=principal.actor(),
                action="student.created",
                entity_type="student",
                entity_id=s.id,
            )
            return _student(s)
    except IntegrityError as exc:
        raise AppError(
            "admission_number_taken", "Another student already has this admission number.", 409
        ) from exc


@router.post("/students/{student_id}/login", response_model=InviteResult, status_code=201)
async def invite_student(
    student_id: uuid.UUID, principal: Principal = Depends(require("school.students.manage"))
) -> InviteResult:
    """Creates the student's sign-in (school-issued login ID) and a one-time activation link."""
    try:
        async with tenant(principal) as db:
            s = (
                await db.execute(select(Student).where(Student.id == student_id).with_for_update())
            ).scalar_one_or_none()
            if s is None:
                raise NotFoundError
            if s.user_id is not None:
                raise AppError("student_has_login", "This student already has a sign-in.", 409)
            school = await db.get(School, principal.school_id)
            assert school is not None
            login_id = f"{s.admission_number}@{school.slug}".lower()
            user = User(full_name=s.full_name, login_id=login_id, status="invited")
            db.add(user)
            await db.flush()
            s.user_id = user.id
            m = Membership(
                school_id=principal.school_id,
                user_id=user.id,
                role="student",
                status="invited",
                created_by=principal.user_id,
            )
            db.add(m)
            await db.flush()
            issued = await invitations.issue(
                db,
                school_id=principal.school_id,
                membership_id=m.id,
                user_id=user.id,
                role="student",
                created_by=principal.user_id,
            )
            record_tenant(
                db,
                school_id=principal.school_id,
                actor=principal.actor(),
                action="member.added",
                entity_type="membership",
                entity_id=m.id,
                metadata={"role": "student", "invited": True},
            )
            out = _member(m, user, issued.expires_at)
    except IntegrityError as exc:
        raise AppError(
            "member_exists", "A sign-in with this login ID already exists.", 409
        ) from exc
    return InviteResult(member=out, invitation_delivered=False, activation_url=issued.url)


# ---- guardian links -----------------------------------------------------------------------------


async def _link_out(db: AsyncSession, *conditions: ColumnElement[bool]) -> list[GuardianLinkOut]:
    q = (
        select(GuardianLink, Student, User)
        .join(Student, Student.id == GuardianLink.student_id)
        .join(Membership, Membership.id == GuardianLink.parent_membership_id)
        .join(User, User.id == Membership.user_id)
        .where(*conditions)
        .order_by(GuardianLink.created_at.desc())
        .limit(200)
    )
    rows = (await db.execute(q)).all()
    return [
        GuardianLinkOut(
            id=g.id,
            student_id=s.id,
            student_name=s.full_name,
            admission_number=s.admission_number,
            parent_membership_id=g.parent_membership_id,
            parent_name=u.full_name,
            parent_phone_masked=mask_phone(u.phone) if u.phone else None,
            relationship=g.relationship,
            status=g.status,
            verified_by=g.verified_by,
            verified_at=g.verified_at,
            revoked_at=g.revoked_at,
            revocation_reason=g.revocation_reason,
            created_at=g.created_at,
        )
        for g, s, u in rows
    ]


guardians_perm = require("school.guardians.manage")


@router.get("/guardian-links", response_model=list[GuardianLinkOut])
async def list_guardian_links(
    student_id: uuid.UUID | None = None,
    parent_membership_id: uuid.UUID | None = None,
    status: Literal["pending", "verified", "revoked"] | None = None,
    principal: Principal = Depends(guardians_perm),
) -> list[GuardianLinkOut]:
    conditions: list[ColumnElement[bool]] = []
    if student_id:
        conditions.append(GuardianLink.student_id == student_id)
    if parent_membership_id:
        conditions.append(GuardianLink.parent_membership_id == parent_membership_id)
    if status:
        conditions.append(GuardianLink.status == status)
    async with tenant(principal) as db:
        return await _link_out(db, *conditions)


@router.post("/guardian-links", response_model=GuardianLinkOut, status_code=201)
async def create_guardian_link(
    body: GuardianLinkCreate, principal: Principal = Depends(guardians_perm)
) -> GuardianLinkOut:
    """Creates a *pending* link. It grants nothing until a school administrator verifies it."""
    try:
        async with tenant(principal) as db:
            student = await db.get(Student, body.student_id)
            parent = await db.get(Membership, body.parent_membership_id)
            if student is None or parent is None or parent.role != "parent":
                raise NotFoundError("Student or parent not found in this school.")
            if parent.status in ("revoked", "suspended"):
                raise AppError("invalid_parent", "This parent's access is not active.", 409)
            g = GuardianLink(
                school_id=principal.school_id,
                student_id=student.id,
                parent_membership_id=parent.id,
                relationship=body.relationship,
                status="pending",
                created_by=principal.user_id,
            )
            db.add(g)
            await db.flush()
            record_tenant(
                db,
                school_id=principal.school_id,
                actor=principal.actor(),
                action="guardian_link.created",
                entity_type="guardian_link",
                entity_id=g.id,
                metadata={"student_id": str(student.id), "relationship": body.relationship},
            )
            return (await _link_out(db, GuardianLink.id == g.id))[0]
    except IntegrityError as exc:
        raise AppError(
            "guardian_link_exists", "This parent is already linked to this student.", 409
        ) from exc


@router.post("/guardian-links/{link_id}/verify", response_model=GuardianLinkOut)
async def verify_guardian_link(
    link_id: uuid.UUID, principal: Principal = Depends(guardians_perm)
) -> GuardianLinkOut:
    async with tenant(principal) as db:
        g = (
            await db.execute(
                select(GuardianLink).where(GuardianLink.id == link_id).with_for_update()
            )
        ).scalar_one_or_none()
        if g is None:
            raise NotFoundError
        if g.status != "pending":
            raise AppError("invalid_transition", f"A {g.status} link can't be verified.", 409)
        g.status, g.verified_by, g.verified_at = "verified", principal.user_id, datetime.now(UTC)
        record_tenant(
            db,
            school_id=principal.school_id,
            actor=principal.actor(),
            action="guardian_link.verified",
            entity_type="guardian_link",
            entity_id=g.id,
            metadata={"student_id": str(g.student_id)},
        )
        await db.flush()
        return (await _link_out(db, GuardianLink.id == g.id))[0]


@router.post("/guardian-links/{link_id}/revoke", response_model=GuardianLinkOut)
async def revoke_guardian_link(
    link_id: uuid.UUID, body: RevokeRequest, principal: Principal = Depends(guardians_perm)
) -> GuardianLinkOut:
    async with tenant(principal) as db:
        g = (
            await db.execute(
                select(GuardianLink).where(GuardianLink.id == link_id).with_for_update()
            )
        ).scalar_one_or_none()
        if g is None:
            raise NotFoundError
        if g.status == "revoked":
            raise AppError("invalid_transition", "This link is already revoked.", 409)
        g.status, g.revoked_by, g.revoked_at, g.revocation_reason = (
            "revoked",
            principal.user_id,
            datetime.now(UTC),
            body.reason,
        )
        record_tenant(
            db,
            school_id=principal.school_id,
            actor=principal.actor(),
            action="guardian_link.revoked",
            entity_type="guardian_link",
            entity_id=g.id,
            metadata={"student_id": str(g.student_id)},
        )
        await db.flush()
        return (await _link_out(db, GuardianLink.id == g.id))[0]


# ---- school audit -------------------------------------------------------------------------------


@router.get("/audit", response_model=Page[AuditEntry])
async def school_audit(
    action: str | None = Query(None, max_length=100),
    page: int = Query(1, ge=1, le=10_000),
    page_size: int = Query(50, ge=1, le=100),
    principal: Principal = Depends(require("school.audit.read")),
) -> Page[AuditEntry]:
    stmt = select(AuditEvent)
    if action:
        stmt = stmt.where(AuditEvent.action.like(re.sub(r"([\\%_])", r"\\\1", action) + "%"))
    async with tenant(principal) as db:
        total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
        rows = (
            await db.execute(
                stmt.order_by(AuditEvent.created_at.desc())
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).scalars()
        return Page(
            items=[
                AuditEntry(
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
                for e in rows
            ],
            total=total,
            page=page,
            page_size=page_size,
        )


# ---- parent: linked children --------------------------------------------------------------------


@me_router.get("/children", response_model=list[ChildOut])
async def my_children(
    principal: Principal = Depends(require("students.read.linked_children")),
) -> list[ChildOut]:
    """Only students with a *verified* link to the caller's own parent membership."""
    assert principal.membership is not None
    async with tenant(principal) as db:
        rows = (
            await db.execute(
                select(GuardianLink, Student)
                .join(Student, Student.id == GuardianLink.student_id)
                .where(
                    GuardianLink.parent_membership_id == principal.membership.id,
                    GuardianLink.status == "verified",
                )
                .order_by(Student.full_name)
            )
        ).all()
        return [
            ChildOut(
                student_id=s.id,
                full_name=s.full_name,
                admission_number=s.admission_number,
                relationship=g.relationship,
                school_name=principal.membership.school_name,
                verified_at=g.verified_at,
            )
            for g, s in rows
        ]


@me_router.get("/children/{student_id}", response_model=ChildOut)
async def my_child(
    student_id: uuid.UUID, principal: Principal = Depends(require("students.read.linked_children"))
) -> ChildOut:
    assert principal.membership is not None
    async with tenant(principal) as db:
        row = (
            await db.execute(
                select(GuardianLink, Student)
                .join(Student, Student.id == GuardianLink.student_id)
                .where(
                    GuardianLink.parent_membership_id == principal.membership.id,
                    GuardianLink.status == "verified",
                    GuardianLink.student_id == student_id,
                )
            )
        ).first()
        if row is None:  # unrelated, pending, revoked or other-school students all look the same
            raise NotFoundError
        g, s = row
        return ChildOut(
            student_id=s.id,
            full_name=s.full_name,
            admission_number=s.admission_number,
            relationship=g.relationship,
            school_name=principal.membership.school_name,
            verified_at=g.verified_at,
        )
