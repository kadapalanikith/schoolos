"""H. Leave management for students and staff.

Who can request:  parents for verified children; teachers for themselves; admins for any
student or staff member (on behalf). Who can decide: admins (never their own leave); a
class teacher for students of their own section when the school allows it. Approving a
student's leave turns any 'absent' already recorded in that range into 'excused' (as an
audited correction) and future registers mark the student excused when closed."""

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Literal

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.v1.school import tenant
from app.auth.principal import Principal, require
from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.models import (
    AttendanceCorrection,
    AttendanceRecord,
    AttendanceSession,
    Enrollment,
    LeaveRequest,
    Membership,
    Student,
    User,
)
from app.schemas.ops import LeaveCreate, LeaveDecision, LeaveOut
from app.services import notices, ops
from app.services.audit import record_tenant

router = APIRouter(prefix="/leave", tags=["leave"])

REQUESTERS = frozenset({"leave.request.self", "leave.request.linked_children", "leave.approve"})
READERS = REQUESTERS | {"leave.approve.assigned_classes"}
PAST_LIMIT_DAYS = 30


def _can_decide(principal: Principal, lr: LeaveRequest, pupils: set[uuid.UUID]) -> bool:
    """`pupils`: students whose leave the caller may decide as their class teacher."""
    if lr.status != "pending":
        return False
    own = principal.membership is not None and lr.staff_membership_id == principal.membership.id
    if lr.requested_by_user_id == principal.user_id or own:
        return False
    if "leave.approve" in principal.permissions:
        return True
    return lr.subject_kind == "student" and lr.student_id in pupils


async def _class_teacher_students(db: AsyncSession, principal: Principal) -> set[uuid.UUID]:
    sections = await _class_teacher_sections(db, principal)
    if not sections:
        return set()
    settings = await ops.get_settings_row(db, principal.school_id)
    return await _students_in(db, sections) if settings.class_teacher_approves_leave else set()


async def _class_teacher_sections(db: AsyncSession, principal: Principal) -> set[uuid.UUID] | None:
    if (
        "leave.approve.assigned_classes" not in principal.permissions
        or principal.membership is None
    ):
        return None
    return await ops.class_teacher_section_ids(
        db, principal.membership.id, await ops.active_year_id(db)
    )


async def leave_outs(
    db: AsyncSession, principal: Principal, rows: list[LeaveRequest]
) -> list[LeaveOut]:
    if not rows:
        return []
    students = {
        s.id: s
        for s in (
            await db.execute(
                select(Student).where(Student.id.in_({r.student_id for r in rows if r.student_id}))
            )
        ).scalars()
    }
    staff = dict(
        (
            await db.execute(
                select(Membership.id, User.full_name)
                .join(User, User.id == Membership.user_id)
                .where(
                    Membership.id.in_(
                        {r.staff_membership_id for r in rows if r.staff_membership_id}
                    )
                )
            )
        ).all()
    )
    users = dict(
        (
            await db.execute(
                select(User.id, User.full_name).where(
                    User.id.in_(
                        {r.requested_by_user_id for r in rows}
                        | {r.decided_by_user_id for r in rows if r.decided_by_user_id}
                    )
                )
            )
        ).all()
    )
    year_id = await ops.active_year_id(db)
    labels: dict[uuid.UUID, str] = {}
    if students and year_id:
        section_of = dict(
            (
                await db.execute(
                    select(Enrollment.student_id, Enrollment.section_id).where(
                        Enrollment.student_id.in_(students),
                        Enrollment.academic_year_id == year_id,
                        Enrollment.status == "active",
                    )
                )
            ).all()
        )
        infos = await ops.section_infos(db, set(section_of.values()))
        labels = {sid: infos[sec].label for sid, sec in section_of.items()}
    pupils = await _class_teacher_students(db, principal)
    today = await ops.school_today(db, principal.school_id)
    out = []
    for r in rows:
        name = (
            students[r.student_id].full_name
            if r.student_id in students
            else (staff.get(r.staff_membership_id, "—") if r.staff_membership_id else "—")
        )
        is_requester = r.requested_by_user_id == principal.user_id
        out.append(
            LeaveOut(
                id=r.id,
                kind=r.subject_kind,
                student_id=r.student_id,
                staff_membership_id=r.staff_membership_id,
                subject_name=name,
                section_label=labels.get(r.student_id) if r.student_id else None,
                category=r.category,
                starts_on=r.starts_on,
                ends_on=r.ends_on,
                days=(r.ends_on - r.starts_on).days + 1,
                reason=r.reason,
                status=r.status,
                requested_by_name=users.get(r.requested_by_user_id),
                requested_at=r.created_at,
                decided_by_name=users.get(r.decided_by_user_id) if r.decided_by_user_id else None,
                decided_at=r.decided_at,
                decision_note=r.decision_note,
                can_decide=_can_decide(principal, r, pupils),
                can_cancel=(is_requester or "leave.approve" in principal.permissions)
                and (r.status == "pending" or (r.status == "approved" and r.starts_on > today)),
            )
        )
    return out


@router.post("", response_model=LeaveOut, status_code=201)
async def request_leave(body: LeaveCreate, principal: Principal = Depends(require())) -> LeaveOut:
    perms = principal.permissions
    if not perms & REQUESTERS:
        raise ForbiddenError
    async with tenant(principal) as db:
        today = await ops.school_today(db, principal.school_id)
        if body.starts_on < today - timedelta(days=PAST_LIMIT_DAYS):
            raise AppError(
                "too_old", f"Leave can be recorded up to {PAST_LIMIT_DAYS} days back.", 422
            )
        student_id = staff_id = None
        if body.kind == "student":
            assert body.student_id is not None
            if "leave.approve" in perms:
                s = await db.get(Student, body.student_id)
                if s is None:
                    raise NotFoundError("That student doesn't exist.")
            elif "leave.request.linked_children" in perms:
                s = await ops.require_linked_student(db, principal, body.student_id)
            else:
                raise ForbiddenError("You can't request leave for students.")
            if s.status != "active":
                raise AppError("student_not_active", "This student isn't active.", 409)
            student_id = s.id
        else:
            assert principal.membership is not None
            target = body.staff_membership_id or principal.membership.id
            if target != principal.membership.id and "leave.approve" not in perms:
                raise ForbiddenError("You can only request leave for yourself.")
            if target == principal.membership.id and not perms & {
                "leave.request.self",
                "leave.approve",
            }:
                raise ForbiddenError
            m = await db.get(Membership, target)
            if m is None or m.role not in ("school_admin", "teacher"):
                raise NotFoundError("That staff member doesn't exist.")
            staff_id = m.id
        # Serialise requests for the same person, so two at once can't both pass this check.
        person = select(Student.id).where(Student.id == student_id)
        if staff_id:
            person = select(Membership.id).where(Membership.id == staff_id)
        await db.execute(person.with_for_update(key_share=True))
        overlap = (
            await db.execute(
                select(LeaveRequest.id).where(
                    LeaveRequest.status.in_(("pending", "approved")),
                    LeaveRequest.student_id == student_id
                    if student_id
                    else LeaveRequest.staff_membership_id == staff_id,
                    LeaveRequest.starts_on <= body.ends_on,
                    LeaveRequest.ends_on >= body.starts_on,
                )
            )
        ).first()
        if overlap:
            raise AppError(
                "leave_overlap", "There's already a pending or approved leave for these dates.", 409
            )
        lr = LeaveRequest(
            school_id=principal.school_id,
            subject_kind=body.kind,
            student_id=student_id,
            staff_membership_id=staff_id,
            category=body.category,
            starts_on=body.starts_on,
            ends_on=body.ends_on,
            reason=body.reason,
            status="pending",
            requested_by_user_id=principal.user_id,
            requested_by_membership_id=principal.membership.id if principal.membership else None,
        )
        db.add(lr)
        await db.flush()
        record_tenant(
            db,
            school_id=principal.school_id,
            actor=principal.actor(),
            action="leave.requested",
            entity_type="leave_request",
            entity_id=lr.id,
            metadata={"kind": body.kind, "days": (body.ends_on - body.starts_on).days + 1},
        )
        return (await leave_outs(db, principal, [lr]))[0]


@router.get("", response_model=list[LeaveOut])
async def list_leave(
    status: Literal["pending", "approved", "rejected", "cancelled"] | None = None,
    kind: Literal["student", "staff"] | None = None,
    student_id: uuid.UUID | None = None,
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    mine: bool = False,
    principal: Principal = Depends(require()),
) -> list[LeaveOut]:
    perms = principal.permissions
    if not perms & READERS:
        raise ForbiddenError
    async with tenant(principal) as db:
        stmt = select(LeaveRequest)
        if "leave.approve" not in perms or mine:
            assert principal.membership is not None
            conditions = [LeaveRequest.staff_membership_id == principal.membership.id]
            # Having asked for a child's leave once isn't a lasting right to see the child:
            # for guardians only the currently verified links below count.
            if "leave.approve" in perms:
                conditions.append(LeaveRequest.requested_by_user_id == principal.user_id)
            if "leave.request.linked_children" in perms:
                children = await ops.linked_student_ids(db, principal)
                if children:
                    conditions.append(LeaveRequest.student_id.in_(children))
            sections = await _class_teacher_sections(db, principal)
            if sections and not mine:
                enrolled = await _students_in(db, sections)
                if enrolled:
                    conditions.append(LeaveRequest.student_id.in_(enrolled))
            stmt = stmt.where(or_(*conditions))
        if status:
            stmt = stmt.where(LeaveRequest.status == status)
        if kind:
            stmt = stmt.where(LeaveRequest.subject_kind == kind)
        if student_id:
            stmt = stmt.where(LeaveRequest.student_id == student_id)
        if date_from:
            stmt = stmt.where(LeaveRequest.ends_on >= date_from)
        if date_to:
            stmt = stmt.where(LeaveRequest.starts_on <= date_to)
        rows = list(
            (await db.execute(stmt.order_by(LeaveRequest.created_at.desc()).limit(300))).scalars()
        )
        return await leave_outs(db, principal, rows)


async def _students_in(db: AsyncSession, sections: set[uuid.UUID]) -> set[uuid.UUID]:
    return set(
        (
            await db.execute(
                select(Enrollment.student_id).where(
                    Enrollment.section_id.in_(sections), Enrollment.status == "active"
                )
            )
        ).scalars()
    )


async def _load(db: AsyncSession, leave_id: uuid.UUID) -> LeaveRequest:
    lr = (
        await db.execute(select(LeaveRequest).where(LeaveRequest.id == leave_id).with_for_update())
    ).scalar_one_or_none()
    if lr is None:
        raise NotFoundError("That leave request doesn't exist.")
    return lr


@router.post("/{leave_id}/decide", response_model=LeaveOut)
async def decide_leave(
    leave_id: uuid.UUID, body: LeaveDecision, principal: Principal = Depends(require())
) -> LeaveOut:
    if not principal.permissions & {"leave.approve", "leave.approve.assigned_classes"}:
        raise ForbiddenError
    async with tenant(principal) as db:
        lr = await _load(db, leave_id)
        if lr.status != "pending":
            raise AppError("leave_not_pending", f"This request is already {lr.status}.", 409)
        if not _can_decide(principal, lr, await _class_teacher_students(db, principal)):
            raise ForbiddenError("You can't decide this leave request.")
        now = datetime.now(UTC)
        lr.status = "approved" if body.decision == "approve" else "rejected"
        lr.decided_by_user_id, lr.decided_at, lr.decision_note = principal.user_id, now, body.note
        excused = 0
        if lr.status == "approved" and lr.student_id:
            # Lock the registers first: one being closed right now may be about to mark the
            # student absent, and must be either finished or see this approval.
            await db.execute(
                select(AttendanceSession.id)
                .where(
                    AttendanceSession.session_date.between(lr.starts_on, lr.ends_on),
                    AttendanceSession.section_id.in_(
                        select(Enrollment.section_id).where(Enrollment.student_id == lr.student_id)
                    ),
                )
                .order_by(AttendanceSession.id)
                .with_for_update()
            )
            await db.flush()
            records = (
                await db.execute(
                    select(AttendanceRecord, AttendanceSession)
                    .join(AttendanceSession, AttendanceSession.id == AttendanceRecord.session_id)
                    .where(
                        AttendanceRecord.student_id == lr.student_id,
                        AttendanceRecord.status == "absent",
                        AttendanceSession.session_date.between(lr.starts_on, lr.ends_on),
                    )
                    .with_for_update(of=AttendanceRecord)
                )
            ).all()
            for rec, sess in records:
                db.add(
                    AttendanceCorrection(
                        school_id=principal.school_id,
                        record_id=rec.id,
                        session_id=sess.id,
                        student_id=rec.student_id,
                        from_status="absent",
                        to_status="excused",
                        reason=f"Approved {lr.category} leave",
                        corrected_by_user_id=principal.user_id,
                    )
                )
                rec.status, rec.source, rec.revision = "excused", "leave", rec.revision + 1
                rec.marked_by_user_id, rec.marked_at = principal.user_id, now
                excused += 1
        await db.flush()
        record_tenant(
            db,
            school_id=principal.school_id,
            actor=principal.actor(),
            action=f"leave.{lr.status}",
            entity_type="leave_request",
            entity_id=lr.id,
            metadata={"kind": lr.subject_kind, "records_excused": excused},
        )
        await notices.leave_decided(db, lr)
        return (await leave_outs(db, principal, [lr]))[0]


@router.post("/{leave_id}/cancel", response_model=LeaveOut)
async def cancel_leave(leave_id: uuid.UUID, principal: Principal = Depends(require())) -> LeaveOut:
    if not principal.permissions & REQUESTERS:
        raise ForbiddenError
    async with tenant(principal) as db:
        lr = await _load(db, leave_id)
        if "leave.approve" not in principal.permissions and (
            lr.requested_by_user_id != principal.user_id
            or (lr.student_id and lr.student_id not in await ops.linked_student_ids(db, principal))
        ):
            raise NotFoundError("That leave request doesn't exist.")
        today = await ops.school_today(db, principal.school_id)
        if not (lr.status == "pending" or (lr.status == "approved" and lr.starts_on > today)):
            raise AppError(
                "cannot_cancel", "Only pending or not-yet-started leave can be cancelled.", 409
            )
        lr.status, lr.cancelled_at = "cancelled", datetime.now(UTC)
        await db.flush()
        record_tenant(
            db,
            school_id=principal.school_id,
            actor=principal.actor(),
            action="leave.cancelled",
            entity_type="leave_request",
            entity_id=lr.id,
        )
        return (await leave_outs(db, principal, [lr]))[0]
