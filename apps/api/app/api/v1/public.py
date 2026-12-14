"""Public (unauthenticated) endpoints: school registration."""

import secrets
import string

from fastapi import APIRouter, Request, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core import ratelimit
from app.core.errors import AppError
from app.core.net import client_ip
from app.core.security import constant_time_equals
from app.db.session import scoped_session
from app.models import SchoolApplication
from app.schemas.onboarding import (
    ApplicationCreate,
    ApplicationPublicStatus,
    ApplicationReceipt,
    ApplicationStatusQuery,
    normalize_school_name,
)
from app.services.audit import Actor, record_platform, record_platform_now

router = APIRouter(prefix="/public", tags=["public"])

_ALPHABET = "".join(c for c in string.ascii_uppercase + string.digits if c not in "0O1IL")


def _reference() -> str:
    return "SOS-" + "".join(secrets.choice(_ALPHABET) for _ in range(8))


@router.post(
    "/school-applications", status_code=status.HTTP_201_CREATED, response_model=ApplicationReceipt
)
async def submit_application(body: ApplicationCreate, request: Request) -> ApplicationReceipt:
    """Creates a *pending* application only. No school, account or access exists until a
    platform super admin approves it."""
    ip = client_ip(request)
    for name, ident, limit, window in (
        ("apply_ip_hour", ip, 5, 3600),
        ("apply_ip_day", ip, 20, 86400),
    ):
        r = await ratelimit.hit(name, ident, limit, window)
        if not r.allowed:
            raise AppError(
                "too_many_attempts",
                "Too many submissions. Please try again later.",
                429,
                {"retry_after": r.retry_after},
            )
    reference = _reference()
    try:
        async with scoped_session(scope="registration") as db:
            app_row = SchoolApplication(
                reference_code=reference,
                status="pending",
                school_name=body.school_name,
                normalized_name=normalize_school_name(body.school_name),
                address_line1=body.address_line1,
                address_line2=body.address_line2,
                city=body.city,
                district=body.district,
                state=body.state,
                postal_code=body.postal_code,
                board=body.board,
                udise_code=body.udise_code,
                estimated_students=body.estimated_students,
                contact_name=body.contact_name,
                contact_role=body.contact_role,
                contact_email=str(body.contact_email).lower(),
                contact_phone=body.contact_phone,
                submitted_ip=ip,
            )
            db.add(app_row)
            await db.flush()
            record_platform(
                db,
                actor=Actor(user_id=None, ip=ip),
                action="school_application.submitted",
                entity_type="school_application",
                entity_id=app_row.id,
                metadata={"reference_code": reference},
            )
    except IntegrityError as exc:
        await record_platform_now(
            actor=Actor(user_id=None, ip=ip),
            action="school_application.submitted",
            entity_type="school_application",
            outcome="denied",
            metadata={"reason": "duplicate"},
        )
        raise AppError(
            "duplicate_application",
            "An application for this school (or from this contact email) is already under "
            "review or approved. "
            "If you think this is a mistake, contact SchoolOS support.",
            409,
        ) from exc
    return ApplicationReceipt(
        reference_code=reference,
        status="pending",
        message=(
            "Thanks — your application is pending review. "
            "Keep your reference code to check its status."
        ),
    )


@router.post("/school-applications/status", response_model=ApplicationPublicStatus)
async def application_status(
    body: ApplicationStatusQuery, request: Request
) -> ApplicationPublicStatus:
    """Requires both the reference code and the contact email, so codes cannot be enumerated."""
    r = await ratelimit.hit("apply_status_ip", client_ip(request), 30, 3600)
    if not r.allowed:
        raise AppError(
            "too_many_attempts",
            "Too many requests. Please try again later.",
            429,
            {"retry_after": r.retry_after},
        )
    not_found = AppError(
        "application_not_found", "We couldn't find an application with those details.", 404
    )
    async with scoped_session(scope="platform") as db:
        row = (
            await db.execute(
                select(SchoolApplication).where(
                    SchoolApplication.reference_code == body.reference_code.strip().upper()
                )
            )
        ).scalar_one_or_none()
        if row is None or not constant_time_equals(
            row.contact_email, str(body.contact_email).lower()
        ):
            raise not_found
        return ApplicationPublicStatus(
            reference_code=row.reference_code,
            status=row.status,
            submitted_at=row.created_at,
            decided_at=row.reviewed_at,
        )
