"""Academic policy of a school: approval, pass rules, what report cards show, file limits, the
school logo, and grading schemes per year and subject. Nothing here changes results or report
cards that were already published: those carry the rules they were calculated with."""

import base64
import uuid
from decimal import Decimal
from typing import Any

from fastapi import APIRouter, Depends
from fastapi.responses import Response
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from app.api.v1.school import tenant
from app.api.v1.students import sniff_image
from app.auth.principal import Principal, require
from app.core.errors import AppError, NotFoundError
from app.models import AcademicSettings, GradingScheme, Subject
from app.schemas.academics import (
    AcademicSettingsOut,
    AcademicSettingsUpdate,
    GradeBand,
    GradingSchemeOut,
    GradingSchemeSet,
    LogoUpload,
)
from app.services import academics, images, ops
from app.services.audit import record_tenant

router = APIRouter(prefix="/school", tags=["academic settings"])
MANAGE = "exams.manage"
LOGO_MAX = 256 * 1024
_NULLABLE = {
    "overall_pass_percent",
    "support_below_percent",
    "signatory_name",
    "signatory_title",
    "report_footer",
}


def settings_out(s: AcademicSettings) -> AcademicSettingsOut:
    return AcademicSettingsOut.model_validate(
        {
            **{k: getattr(s, k) for k in AcademicSettingsOut.model_fields if k != "has_logo"},
            "has_logo": s.logo_type is not None,
        }
    )


@router.get("/academic-settings", response_model=AcademicSettingsOut)
async def get_academic_settings(
    principal: Principal = Depends(require(MANAGE)),
) -> AcademicSettingsOut:
    async with tenant(principal) as db:
        return settings_out(await academics.settings_row(db, principal.school_id))


@router.patch("/academic-settings", response_model=AcademicSettingsOut)
async def update_academic_settings(
    body: AcademicSettingsUpdate, principal: Principal = Depends(require(MANAGE))
) -> AcademicSettingsOut:
    changes = {
        k: (v or None) if k in _NULLABLE and isinstance(v, str) else v
        for k, v in body.model_dump(exclude_unset=True).items()
        if v is not None or k in _NULLABLE
    }
    async with tenant(principal) as db:
        s = await academics.settings_row(db, principal.school_id)
        await db.refresh(s, with_for_update=True)
        merged = {"result_rule": s.result_rule, "overall_pass_percent": s.overall_pass_percent}
        merged.update({k: v for k, v in changes.items() if k in merged})
        if merged["result_rule"] == "overall" and merged["overall_pass_percent"] is None:
            raise AppError(
                "overall_pass_needed", "Enter the overall percentage needed to pass.", 422
            )
        before: dict[str, Any] = {}
        for k, v in changes.items():
            if getattr(s, k) != v:
                before[k] = getattr(s, k)
                setattr(s, k, v)
        if before:
            s.updated_by = principal.user_id
            record_tenant(
                db,
                school_id=principal.school_id,
                actor=principal.actor(),
                action="academics.settings_updated",
                entity_type="academic_settings",
                metadata={
                    k: {"from": _plain(v), "to": _plain(changes[k])} for k, v in before.items()
                },
            )
            await db.flush()
            await db.refresh(s)
        return settings_out(s)


def _plain(v: Any) -> Any:
    return str(v) if isinstance(v, Decimal) else v


@router.put("/academic-settings/logo", response_model=AcademicSettingsOut)
async def upload_logo(
    body: LogoUpload, principal: Principal = Depends(require(MANAGE))
) -> AcademicSettingsOut:
    """JPEG or PNG up to 256 KB, printed on report cards."""
    try:
        data = base64.b64decode(body.content_base64.split(",")[-1], validate=True)
        kind = sniff_image(data)
        if kind not in ("image/jpeg", "image/png"):
            raise AppError("invalid_logo", "Upload a JPEG or PNG image.", 422)
        data = images.strip_metadata(data, kind)
    except ValueError as exc:
        raise AppError("invalid_logo", "The image couldn't be read.", 422) from exc
    if len(data) > LOGO_MAX:
        raise AppError("logo_too_large", "The logo must be smaller than 256 KB.", 422)
    return await _set_logo(principal, data, kind)


@router.delete("/academic-settings/logo", response_model=AcademicSettingsOut)
async def remove_logo(principal: Principal = Depends(require(MANAGE))) -> AcademicSettingsOut:
    return await _set_logo(principal, None, None)


async def _set_logo(
    principal: Principal, data: bytes | None, kind: str | None
) -> AcademicSettingsOut:
    async with tenant(principal) as db:
        s = await academics.settings_row(db, principal.school_id)
        s.logo, s.logo_type, s.updated_by = data, kind, principal.user_id
        record_tenant(
            db,
            school_id=principal.school_id,
            actor=principal.actor(),
            action="academics.logo_updated" if data else "academics.logo_removed",
            entity_type="academic_settings",
        )
        await db.flush()
        await db.refresh(s)
        return settings_out(s)


@router.get("/academic-settings/logo")
async def get_logo(principal: Principal = Depends(require(MANAGE))) -> Response:
    async with tenant(principal) as db:
        s = (
            await db.execute(
                select(AcademicSettings)
                .where(AcademicSettings.school_id == principal.school_id)
                .options(undefer(AcademicSettings.logo))
            )
        ).scalar_one_or_none()
        if s is None or s.logo is None:
            raise NotFoundError("No logo yet.")
        return Response(
            content=s.logo,
            media_type=s.logo_type,
            headers={"Cache-Control": "private, no-store"},
        )


# ---- grading schemes ---------------------------------------------------------------------------


async def scheme_outs(db: AsyncSession, schemes: list[GradingScheme]) -> list[GradingSchemeOut]:
    names = await academics.subject_names(db, [g.subject_id for g in schemes if g.subject_id])
    return [
        GradingSchemeOut(
            id=g.id,
            academic_year_id=g.academic_year_id,
            subject_id=g.subject_id,
            subject_name=names.get(g.subject_id) if g.subject_id else None,
            name=g.name,
            bands=[GradeBand.model_validate(b) for b in g.bands],
            status=g.status,
            created_at=g.created_at,
        )
        for g in schemes
    ]


@router.get("/grading-schemes", response_model=list[GradingSchemeOut])
async def list_schemes(
    academic_year_id: uuid.UUID | None = None,
    include_archived: bool = False,
    principal: Principal = Depends(require()),
) -> list[GradingSchemeOut]:
    """Staff see the schemes; students and guardians see grades and the key on report cards."""
    if not principal.permissions & {MANAGE, "marks.enter"}:
        raise NotFoundError
    async with tenant(principal) as db:
        year = await ops.resolve_year(db, academic_year_id, required=False)
        if year is None:
            return []
        stmt = select(GradingScheme).where(GradingScheme.academic_year_id == year.id)
        if not include_archived:
            stmt = stmt.where(GradingScheme.status == "active")
        rows = list((await db.execute(stmt.order_by(GradingScheme.created_at.desc()))).scalars())
        return await scheme_outs(db, rows)


@router.put("/grading-schemes", response_model=GradingSchemeOut)
async def set_scheme(
    body: GradingSchemeSet, principal: Principal = Depends(require(MANAGE))
) -> GradingSchemeOut:
    try:
        async with tenant(principal) as db:
            year = await ops.resolve_year(db, body.academic_year_id)
            assert year is not None
            await academics.open_year(db, year.id)
            if body.subject_id and await db.get(Subject, body.subject_id) is None:
                raise NotFoundError("That subject doesn't exist.")
            await _archive_current(db, year.id, body.subject_id)
            g = GradingScheme(
                school_id=principal.school_id,
                academic_year_id=year.id,
                subject_id=body.subject_id,
                name=body.name,
                bands=[{**b.model_dump(), "min_percent": str(b.min_percent)} for b in body.bands],
                created_by=principal.user_id,
            )
            db.add(g)
            await db.flush()
            record_tenant(
                db,
                school_id=principal.school_id,
                actor=principal.actor(),
                action="academics.grading_scheme_set",
                entity_type="grading_scheme",
                entity_id=g.id,
                metadata={"name": g.name, "bands": g.bands, "subject_id": _id(body.subject_id)},
            )
            return (await scheme_outs(db, [g]))[0]
    except IntegrityError as exc:
        raise ops.conflict(
            exc, {"uq_grading_schemes_active": ("scheme_changed", "Someone else just changed it.")}
        ) from exc


def _id(v: uuid.UUID | None) -> str | None:
    return str(v) if v else None


async def _archive_current(
    db: AsyncSession, year_id: uuid.UUID, subject_id: uuid.UUID | None
) -> None:
    current = (
        await db.execute(
            select(GradingScheme)
            .where(
                GradingScheme.academic_year_id == year_id,
                GradingScheme.subject_id.is_not_distinct_from(subject_id),
                GradingScheme.status == "active",
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    if current is not None:
        current.status = "archived"
        await db.flush()


@router.post("/grading-schemes/{scheme_id}/archive", response_model=GradingSchemeOut)
async def archive_scheme(
    scheme_id: uuid.UUID, principal: Principal = Depends(require(MANAGE))
) -> GradingSchemeOut:
    """Stops using a scheme (a subject then follows the year's scheme again)."""
    async with tenant(principal) as db:
        g = await db.get(GradingScheme, scheme_id, with_for_update=True)
        if g is None:
            raise NotFoundError("That grading scheme doesn't exist.")
        await academics.open_year(db, g.academic_year_id)
        if g.status == "active":
            g.status = "archived"
            record_tenant(
                db,
                school_id=principal.school_id,
                actor=principal.actor(),
                action="academics.grading_scheme_archived",
                entity_type="grading_scheme",
                entity_id=g.id,
                metadata={"name": g.name},
            )
            await db.flush()
        return (await scheme_outs(db, [g]))[0]
