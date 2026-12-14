"""D/E. Staff directory and HR profiles, and the guardian directory.

There is one identity system: a staff member is a P1 membership (school_admin/teacher)
of a global user. `staff_profiles` only adds HR details (employee ID, designation, …).
Access (active/suspended) stays on the membership and is managed by the P1 endpoints;
`employment_status` is the HR view and does not grant or remove access by itself."""

import uuid
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import func, or_, select, text
from sqlalchemy.exc import DBAPIError, IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.academics import assignment_outs
from app.api.v1.school import _like, tenant
from app.auth.principal import Principal, require
from app.core.errors import AppError, NotFoundError
from app.core.security import mask_email, mask_phone
from app.models import (
    GuardianLink,
    Membership,
    StaffProfile,
    Student,
    TeachingAssignment,
    TimetableSlot,
    TimetableVersion,
    User,
)
from app.schemas.common import Page
from app.schemas.ops import (
    GuardianChild,
    GuardianDirectoryEntry,
    StaffDetail,
    StaffProfileUpdate,
    StaffRow,
)
from app.services import ops
from app.services.audit import record_tenant

router = APIRouter(prefix="/school", tags=["school-people"])

STAFF = "school.staff.manage"
CONFLICTS = {
    "uq_staff_profiles_employee_id": (
        "employee_id_taken",
        "Another staff member already has this employee ID.",
    ),
}


async def _rows(db: AsyncSession, members: list[tuple[Membership, User]]) -> list[StaffRow]:
    if not members:
        return []
    ids = {m.id for m, _ in members}
    profiles = {
        p.membership_id: p
        for p in (
            await db.execute(select(StaffProfile).where(StaffProfile.membership_id.in_(ids)))
        ).scalars()
    }
    year_id = await ops.active_year_id(db)
    class_teacher: dict[uuid.UUID, list[str]] = {}
    subject_counts: dict[uuid.UUID, int] = {}
    if year_id:
        infos = await ops.section_infos(db, year_id=year_id)
        for info in ops.sorted_sections(infos):
            if info.class_teacher_membership_id in ids:
                class_teacher.setdefault(info.class_teacher_membership_id, []).append(info.label)
        subject_counts = dict(
            (
                await db.execute(
                    select(TeachingAssignment.teacher_membership_id, func.count())
                    .where(
                        TeachingAssignment.academic_year_id == year_id,
                        TeachingAssignment.status == "active",
                        TeachingAssignment.teacher_membership_id.in_(ids),
                    )
                    .group_by(TeachingAssignment.teacher_membership_id)
                )
            ).all()
        )
    out = []
    for m, u in members:
        p = profiles.get(m.id)
        out.append(
            StaffRow(
                membership_id=m.id,
                user_id=u.id,
                full_name=u.full_name,
                role=m.role,
                access_status=m.status,
                email_masked=mask_email(u.email) if u.email else None,
                employee_id=p.employee_id if p else None,
                designation=p.designation if p else None,
                department=p.department if p else None,
                employment_status=p.employment_status if p else "active",
                class_teacher_of=class_teacher.get(m.id, []),
                subject_count=int(subject_counts.get(m.id, 0)),
            )
        )
    return out


@router.get("/staff", response_model=Page[StaffRow])
async def list_staff(
    q: str | None = Query(None, max_length=100),
    role: Literal["school_admin", "teacher"] | None = None,
    access_status: Literal["invited", "active", "suspended", "revoked"] | None = None,
    page: int = Query(1, ge=1, le=10_000),
    page_size: int = Query(50, ge=1, le=200),
    principal: Principal = Depends(require(STAFF)),
) -> Page[StaffRow]:
    async with tenant(principal) as db:
        stmt = (
            select(Membership, User)
            .join(User, User.id == Membership.user_id)
            .outerjoin(StaffProfile, StaffProfile.membership_id == Membership.id)
            .where(Membership.role.in_(("school_admin", "teacher")))
        )
        if role:
            stmt = stmt.where(Membership.role == role)
        if access_status:
            stmt = stmt.where(Membership.status == access_status)
        if q:
            stmt = stmt.where(
                or_(
                    User.full_name.ilike(_like(q)),
                    StaffProfile.employee_id.ilike(_like(q)),
                    StaffProfile.designation.ilike(_like(q)),
                )
            )
        total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
        rows = (
            await db.execute(
                stmt.order_by(func.lower(User.full_name), Membership.id)
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
        return Page(
            items=await _rows(db, [(m, u) for m, u in rows]),
            total=total,
            page=page,
            page_size=page_size,
        )


async def _load_staff(db: AsyncSession, membership_id: uuid.UUID) -> tuple[Membership, User]:
    row = (
        await db.execute(
            select(Membership, User)
            .join(User, User.id == Membership.user_id)
            .where(
                Membership.id == membership_id,
                Membership.role.in_(("school_admin", "teacher")),
            )
        )
    ).first()
    if row is None:
        raise NotFoundError("That staff member doesn't exist.")
    return row[0], row[1]


async def _detail(db: AsyncSession, m: Membership, u: User) -> StaffDetail:
    row = (await _rows(db, [(m, u)]))[0]
    p = (
        await db.execute(select(StaffProfile).where(StaffProfile.membership_id == m.id))
    ).scalar_one_or_none()
    assignments = list(
        (
            await db.execute(
                select(TeachingAssignment)
                .where(TeachingAssignment.teacher_membership_id == m.id)
                .order_by(TeachingAssignment.status, TeachingAssignment.starts_on.desc())
            )
        ).scalars()
    )
    year_id = await ops.active_year_id(db)
    weekly = 0
    if year_id:
        weekly = (
            await db.execute(
                select(func.count())
                .select_from(TimetableSlot)
                .join(TimetableVersion, TimetableVersion.id == TimetableSlot.version_id)
                .where(
                    TimetableSlot.teacher_membership_id == m.id,
                    TimetableVersion.status == "published",
                    TimetableVersion.academic_year_id == year_id,
                )
            )
        ).scalar_one()
    return StaffDetail(
        **row.model_dump(),
        work_phone=p.work_phone if p else None,
        joined_on=p.joined_on if p else None,
        left_on=p.left_on if p else None,
        qualifications=p.qualifications if p else None,
        notes=p.notes if p else None,
        assignments=await assignment_outs(db, assignments),
        weekly_periods=int(weekly),
    )


@router.get("/staff/{membership_id}", response_model=StaffDetail)
async def get_staff(
    membership_id: uuid.UUID, principal: Principal = Depends(require(STAFF))
) -> StaffDetail:
    async with tenant(principal) as db:
        m, u = await _load_staff(db, membership_id)
        return await _detail(db, m, u)


async def _profile_for_update(
    db: AsyncSession, principal: Principal, m: Membership
) -> StaffProfile:
    await db.execute(
        text(
            "INSERT INTO staff_profiles (school_id, membership_id, membership_role) "
            "VALUES (:s, :m, :r) ON CONFLICT (school_id, membership_id) DO NOTHING"
        ),
        {"s": str(principal.school_id), "m": str(m.id), "r": m.role},
    )
    return (
        await db.execute(
            select(StaffProfile).where(StaffProfile.membership_id == m.id).with_for_update()
        )
    ).scalar_one()


@router.patch("/staff/{membership_id}/profile", response_model=StaffDetail)
async def update_staff_profile(
    membership_id: uuid.UUID,
    body: StaffProfileUpdate,
    principal: Principal = Depends(require(STAFF)),
) -> StaffDetail:
    try:
        async with tenant(principal) as db:
            m, u = await _load_staff(db, membership_id)
            p = await _profile_for_update(db, principal, m)
            changes = body.model_dump(exclude_unset=True)
            if "employment_status" in changes and changes["employment_status"] is None:
                changes.pop("employment_status")
            joined = changes.get("joined_on", p.joined_on)
            left = changes.get("left_on", p.left_on)
            if joined and left and left < joined:
                raise AppError("invalid_dates", "The leaving date can't be before joining.", 422)
            before = {k: getattr(p, k) for k in changes}
            for k, v in changes.items():
                setattr(p, k, v)
            p.updated_by = principal.user_id
            await db.flush()
            changed = sorted(k for k in changes if before[k] != changes[k])
            if changed:
                meta: dict[str, object] = {"fields": changed}
                if "employment_status" in changed:
                    meta["employment_status"] = {
                        "from": before["employment_status"],
                        "to": p.employment_status,
                    }
                record_tenant(
                    db,
                    school_id=principal.school_id,
                    actor=principal.actor(),
                    action="staff.profile_updated",
                    entity_type="membership",
                    entity_id=m.id,
                    metadata=meta,
                )
            return await _detail(db, m, u)
    except (IntegrityError, DBAPIError) as exc:
        raise ops.conflict(exc, CONFLICTS) from exc


@router.post("/staff/{membership_id}/employee-id", response_model=StaffDetail)
async def assign_employee_id(
    membership_id: uuid.UUID, principal: Principal = Depends(require(STAFF))
) -> StaffDetail:
    """Allocate the next employee ID from the school's sequence (prefix + number)."""
    try:
        async with tenant(principal) as db:
            m, u = await _load_staff(db, membership_id)
            p = await _profile_for_update(db, principal, m)
            if p.employee_id:
                raise AppError(
                    "employee_id_set", "This staff member already has an employee ID.", 409
                )
            await ops.get_settings_row(db, principal.school_id)
            for _ in range(100):
                n, prefix = (
                    await db.execute(
                        text(
                            "UPDATE school_settings "
                            "SET employee_next_number = employee_next_number + 1 "
                            "WHERE school_id = :s "
                            "RETURNING employee_next_number - 1, employee_prefix"
                        ),
                        {"s": str(principal.school_id)},
                    )
                ).one()
                candidate = f"{prefix}{str(n).zfill(3)}"
                taken = (
                    await db.execute(
                        select(StaffProfile.id).where(
                            func.lower(StaffProfile.employee_id) == candidate.lower()
                        )
                    )
                ).first()
                if not taken:
                    break
            else:
                raise AppError("sequence_exhausted", "Couldn't allocate an employee ID.", 409)
            p.employee_id, p.updated_by = candidate, principal.user_id
            await db.flush()
            record_tenant(
                db,
                school_id=principal.school_id,
                actor=principal.actor(),
                action="staff.employee_id_assigned",
                entity_type="membership",
                entity_id=m.id,
                metadata={"employee_id": candidate},
            )
            return await _detail(db, m, u)
    except (IntegrityError, DBAPIError) as exc:
        raise ops.conflict(exc, CONFLICTS) from exc


# ---- guardians directory ----------------------------------------------------------------------


@router.get("/guardians", response_model=Page[GuardianDirectoryEntry])
async def guardian_directory(
    q: str | None = Query(None, max_length=100),
    link_status: Literal["pending", "verified", "revoked", "none"] | None = None,
    page: int = Query(1, ge=1, le=10_000),
    page_size: int = Query(30, ge=1, le=100),
    principal: Principal = Depends(require("school.guardians.manage")),
) -> Page[GuardianDirectoryEntry]:
    """Parents of this school with every child relationship (pending, verified, revoked)."""
    async with tenant(principal) as db:
        stmt = (
            select(Membership, User)
            .join(User, User.id == Membership.user_id)
            .where(Membership.role == "parent", Membership.status != "revoked")
        )
        if q:
            stmt = stmt.where(User.full_name.ilike(_like(q)))
        if link_status == "none":
            stmt = stmt.where(
                ~select(GuardianLink.id)
                .where(GuardianLink.parent_membership_id == Membership.id)
                .exists()
            )
        elif link_status:
            stmt = stmt.where(
                select(GuardianLink.id)
                .where(
                    GuardianLink.parent_membership_id == Membership.id,
                    GuardianLink.status == link_status,
                )
                .exists()
            )
        total = (await db.execute(select(func.count()).select_from(stmt.subquery()))).scalar_one()
        parents = (
            await db.execute(
                stmt.order_by(func.lower(User.full_name), Membership.id)
                .offset((page - 1) * page_size)
                .limit(page_size)
            )
        ).all()
        ids = {m.id for m, _ in parents}
        links = (
            (
                await db.execute(
                    select(GuardianLink, Student)
                    .join(Student, Student.id == GuardianLink.student_id)
                    .where(GuardianLink.parent_membership_id.in_(ids))
                    .order_by(Student.full_name)
                )
            ).all()
            if ids
            else []
        )
        return Page(
            items=[
                GuardianDirectoryEntry(
                    membership_id=m.id,
                    full_name=u.full_name,
                    phone_masked=mask_phone(u.phone) if u.phone else None,
                    status=m.status,
                    children=[
                        GuardianChild(
                            link_id=g.id,
                            student_id=s.id,
                            student_name=s.full_name,
                            admission_number=s.admission_number,
                            relationship=g.relationship,
                            status=g.status,
                        )
                        for g, s in links
                        if g.parent_membership_id == m.id
                    ],
                )
                for m, u in parents
            ],
            total=total,
            page=page,
            page_size=page_size,
        )
