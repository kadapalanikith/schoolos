"""M5 Privacy & DPDP Readiness endpoints (Workstream J).

Implements verifiable parental consent tracking (DPDP Act 2023 / DPDP Rules 2025 Rule 10),
data-principal access exports, correction/erasure/grievance request workflows, and
admin resolution with step-up re-authentication.
"""

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select

from app.api.v1.school import tenant
from app.auth.principal import Principal, require, require_recent_auth
from app.core.errors import ForbiddenError, NotFoundError
from app.models import (
    GuardianConsent,
    PrivacyRequest,
    Student,
    User,
)
from app.services import ops
from app.services.audit import record_tenant

router = APIRouter(tags=["privacy and dpdp"])

ConsentPurpose = Literal[
    "core_education",
    "health_emergency",
    "communication_sms",
    "communication_whatsapp",
    "communication_email",
    "academic_analytics",
    "photo_directory",
]
RequestType = Literal["access_export", "correction", "erasure", "grievance"]
RequestStatus = Literal["submitted", "in_review", "completed", "rejected"]


class ConsentIn(BaseModel):
    student_id: uuid.UUID
    purpose: ConsentPurpose
    status: Literal["granted", "withdrawn"] = "granted"
    policy_version: str = Field(default="2026-12-v1", min_length=2, max_length=32)


class ConsentOut(BaseModel):
    id: uuid.UUID
    student_id: uuid.UUID
    purpose: str
    policy_version: str
    status: str
    verification_method: str
    granted_at: datetime
    withdrawn_at: datetime | None


class PrivacyRequestIn(BaseModel):
    student_id: uuid.UUID | None = None
    request_type: RequestType
    description: str = Field(min_length=5, max_length=2000)


class PrivacyRequestUpdate(BaseModel):
    status: RequestStatus
    resolution_note: str | None = Field(default=None, max_length=2000)


class PrivacyRequestOut(BaseModel):
    id: uuid.UUID
    requester_user_id: uuid.UUID
    student_id: uuid.UUID | None
    request_type: str
    status: str
    description: str
    resolution_note: str | None
    due_on: date | None
    resolved_at: datetime | None
    created_at: datetime


def _consent_out(c: GuardianConsent) -> ConsentOut:
    return ConsentOut(
        id=c.id,
        student_id=c.student_id,
        purpose=c.purpose,
        policy_version=c.policy_version,
        status=c.status,
        verification_method=c.verification_method,
        granted_at=c.granted_at,
        withdrawn_at=c.withdrawn_at,
    )


def _req_out(r: PrivacyRequest) -> PrivacyRequestOut:
    return PrivacyRequestOut(
        id=r.id,
        requester_user_id=r.requester_user_id,
        student_id=r.student_id,
        request_type=r.request_type,
        status=r.status,
        description=r.description,
        resolution_note=r.resolution_note,
        due_on=r.due_on,
        resolved_at=r.resolved_at,
        created_at=r.created_at,
    )


@router.get("/me/consents", response_model=list[ConsentOut])
async def list_my_consents(
    principal: Principal = Depends(require("students.read.linked_children")),
) -> list[ConsentOut]:
    async with tenant(principal) as db:
        child_ids = await ops.linked_student_ids(db, principal)
        if not child_ids:
            return []
        rows = (
            await db.execute(
                select(GuardianConsent)
                .where(
                    GuardianConsent.guardian_user_id == principal.user_id,
                    GuardianConsent.student_id.in_(child_ids),
                )
                .order_by(GuardianConsent.created_at.desc())
            )
        ).scalars()
        return [_consent_out(c) for c in rows]


@router.post("/me/consents", response_model=ConsentOut, status_code=201)
async def record_consent(
    body: ConsentIn,
    principal: Principal = Depends(require("students.read.linked_children")),
) -> ConsentOut:
    async with tenant(principal) as db:
        child = await ops.require_linked_student(db, principal, body.student_id)
        now = datetime.now(UTC)
        c = GuardianConsent(
            school_id=principal.school_id,
            guardian_user_id=principal.user_id,
            student_id=child.id,
            purpose=body.purpose,
            policy_version=body.policy_version,
            status=body.status,
            verification_method="otp_confirmed"
            if principal.auth_method == "otp"
            else "verified_guardian_link",
            granted_at=now,
            withdrawn_at=now if body.status == "withdrawn" else None,
            ip=principal.ip,
        )
        db.add(c)
        await db.flush()
        record_tenant(
            db,
            school_id=principal.school_id,
            actor=principal.actor(),
            action=f"privacy.consent.{body.status}",
            entity_type="guardian_consent",
            entity_id=c.id,
            metadata={"student_id": str(child.id), "purpose": body.purpose},
        )
        return _consent_out(c)


@router.get("/me/privacy-requests", response_model=list[PrivacyRequestOut])
async def list_my_privacy_requests(
    principal: Principal = Depends(require()),
) -> list[PrivacyRequestOut]:
    if principal.membership is None:
        raise ForbiddenError("Choose a school workspace.")
    async with tenant(principal) as db:
        rows = (
            await db.execute(
                select(PrivacyRequest)
                .where(PrivacyRequest.requester_user_id == principal.user_id)
                .order_by(PrivacyRequest.created_at.desc())
            )
        ).scalars()
        return [_req_out(r) for r in rows]


@router.post("/me/privacy-requests", response_model=PrivacyRequestOut, status_code=201)
async def create_privacy_request(
    body: PrivacyRequestIn,
    principal: Principal = Depends(require()),
) -> PrivacyRequestOut:
    if principal.membership is None:
        raise ForbiddenError("Choose a school workspace.")
    async with tenant(principal) as db:
        if body.student_id is not None:
            if "students.read.linked_children" in principal.permissions:
                await ops.require_linked_student(db, principal, body.student_id)
            elif "school.students.manage" not in principal.permissions:
                raise NotFoundError("Student not found.")
        today = await ops.school_today(db, principal.school_id)
        req = PrivacyRequest(
            school_id=principal.school_id,
            requester_user_id=principal.user_id,
            student_id=body.student_id,
            request_type=body.request_type,
            status="submitted",
            description=body.description.strip(),
            due_on=today + timedelta(days=30),
        )
        db.add(req)
        await db.flush()
        record_tenant(
            db,
            school_id=principal.school_id,
            actor=principal.actor(),
            action="privacy.request.submitted",
            entity_type="privacy_request",
            entity_id=req.id,
            metadata={"request_type": body.request_type},
        )
        return _req_out(req)


@router.get("/me/privacy-export")
async def export_my_personal_data(
    principal: Principal = Depends(require()),
) -> dict[str, Any]:
    """Structured Data Principal access export for the signed-in user and verified children."""
    if principal.membership is None:
        raise ForbiddenError("Choose a school workspace.")
    async with tenant(principal) as db:
        user = await db.get(User, principal.user_id)
        children_data: list[dict[str, Any]] = []
        if "students.read.linked_children" in principal.permissions:
            child_ids = await ops.linked_student_ids(db, principal)
            if child_ids:
                students = (
                    await db.execute(select(Student).where(Student.id.in_(child_ids)))
                ).scalars()
                for st in students:
                    children_data.append(
                        {
                            "id": str(st.id),
                            "admission_number": st.admission_number,
                            "full_name": st.full_name,
                            "status": st.status,
                            "date_of_birth": st.date_of_birth.isoformat()
                            if st.date_of_birth
                            else None,
                        }
                    )
        consents = (
            await db.execute(
                select(GuardianConsent).where(GuardianConsent.guardian_user_id == principal.user_id)
            )
        ).scalars()
        record_tenant(
            db,
            school_id=principal.school_id,
            actor=principal.actor(),
            action="privacy.data_export.downloaded",
            entity_type="user",
            entity_id=principal.user_id,
        )
        return {
            "exported_at": datetime.now(UTC).isoformat(),
            "school_id": str(principal.school_id),
            "school_name": principal.membership.school_name,
            "account": {
                "user_id": str(principal.user_id),
                "full_name": user.full_name if user else principal.full_name,
                "email": user.email if user else None,
                "phone": user.phone if user else None,
                "role": principal.membership.role.value,
            },
            "linked_children": children_data,
            "consents": [_consent_out(c).model_dump(mode="json") for c in consents],
        }


@router.get("/school/privacy-requests", response_model=list[PrivacyRequestOut])
async def list_school_privacy_requests(
    status_filter: RequestStatus | None = None,
    principal: Principal = Depends(require("school.settings.manage")),
) -> list[PrivacyRequestOut]:
    async with tenant(principal) as db:
        stmt = select(PrivacyRequest).order_by(PrivacyRequest.created_at.desc())
        if status_filter:
            stmt = stmt.where(PrivacyRequest.status == status_filter)
        rows = (await db.execute(stmt)).scalars()
        return [_req_out(r) for r in rows]


@router.patch("/school/privacy-requests/{request_id}", response_model=PrivacyRequestOut)
async def update_privacy_request(
    request_id: uuid.UUID,
    body: PrivacyRequestUpdate,
    principal: Principal = Depends(require_recent_auth("school.settings.manage")),
) -> PrivacyRequestOut:
    async with tenant(principal) as db:
        req = await db.get(PrivacyRequest, request_id)
        if req is None:
            raise NotFoundError("Privacy request not found.")
        req.status = body.status
        if body.resolution_note is not None:
            req.resolution_note = body.resolution_note.strip()
        req.handled_by_user_id = principal.user_id
        if body.status in ("completed", "rejected"):
            req.resolved_at = datetime.now(UTC)
        await db.flush()
        record_tenant(
            db,
            school_id=principal.school_id,
            actor=principal.actor(),
            action="privacy.request.updated",
            entity_type="privacy_request",
            entity_id=req.id,
            metadata={"status": body.status},
        )
        return _req_out(req)
