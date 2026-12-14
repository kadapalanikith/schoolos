"""A. School configuration: profile, operating settings, academic years, terms and the
school calendar (holidays, vacations, exams, events). History is preserved: years are
closed (never deleted), calendar entries are cancelled, settings changes are audited with
their before/after values."""

import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from fastapi import APIRouter, Depends, Query
from sqlalchemy import or_, select, update
from sqlalchemy.exc import DBAPIError, IntegrityError

from app.api.v1.school import _profile, tenant
from app.auth.principal import Principal, require
from app.core.errors import AppError, NotFoundError
from app.models import AcademicYear, CalendarEvent, Enrollment, School, Term
from app.models.operations import CLOSURE_KINDS
from app.schemas.onboarding import SchoolProfile
from app.schemas.ops import (
    CalendarEventCreate,
    CalendarEventOut,
    CalendarEventUpdate,
    ProfileUpdate,
    SchoolContext,
    SettingsOut,
    SettingsUpdate,
    TermCreate,
    TermOut,
    TermUpdate,
    YearCreate,
    YearOut,
    YearUpdate,
)
from app.services import ops
from app.services.audit import record_tenant

router = APIRouter(prefix="/school", tags=["school-config"])

YEAR_CONFLICTS = {
    "uq_academic_years_school_id_name": ("year_name_taken", "Another academic year has this name."),
    "ex_academic_years_no_overlap": (
        "year_overlap",
        "These dates overlap another academic year.",
    ),
    "uq_academic_years_one_active": (
        "year_already_active",
        "Another academic year is active. Close it first.",
    ),
}
TERM_CONFLICTS = {
    "uq_terms_year_name": ("term_name_taken", "This year already has a term with that name."),
    "ex_terms_no_overlap": ("term_overlap", "These dates overlap another term in this year."),
}


def settings_out(s: Any) -> SettingsOut:
    return SettingsOut.model_validate(s, from_attributes=True)


def year_out(y: AcademicYear, terms: list[Term] | None = None) -> YearOut:
    return YearOut(
        id=y.id,
        name=y.name,
        starts_on=y.starts_on,
        ends_on=y.ends_on,
        status=y.status,
        closed_at=y.closed_at,
        terms=[term_out(t) for t in sorted(terms or [], key=lambda t: t.starts_on)],
    )


def term_out(t: Term) -> TermOut:
    return TermOut(
        id=t.id,
        academic_year_id=t.academic_year_id,
        name=t.name,
        starts_on=t.starts_on,
        ends_on=t.ends_on,
    )


def event_out(e: CalendarEvent) -> CalendarEventOut:
    return CalendarEventOut(
        id=e.id,
        academic_year_id=e.academic_year_id,
        title=e.title,
        kind=e.kind,
        starts_on=e.starts_on,
        ends_on=e.ends_on,
        notes=e.notes,
        status=e.status,
        closes_school=e.kind in CLOSURE_KINDS,
    )


# ---- profile & settings ---------------------------------------------------------------------


@router.patch("/profile", response_model=SchoolProfile)
async def update_profile(
    body: ProfileUpdate, principal: Principal = Depends(require("school.settings.manage"))
) -> SchoolProfile:
    changes = body.model_dump(exclude_unset=True)
    async with tenant(principal) as db:
        school = (
            await db.execute(
                select(School).where(School.id == principal.school_id).with_for_update()
            )
        ).scalar_one()
        before: dict[str, Any] = {}
        for field, value in changes.items():
            if field == "contact_email" and value is not None:
                value = str(value).lower()
            if field in ("name", "address_line1", "city", "state", "postal_code") and not value:
                raise AppError(
                    "field_required", f"{field.replace('_', ' ').title()} is required.", 422
                )
            old = getattr(school, field)
            if old != value:
                before[field] = old
                setattr(school, field, value)
        if before:
            record_tenant(
                db,
                school_id=principal.school_id,
                actor=principal.actor(),
                action="school.profile_updated",
                entity_type="school",
                entity_id=school.id,
                metadata={"fields": sorted(before)},
            )
        return _profile(school)


@router.get("/settings", response_model=SettingsOut)
async def get_school_settings(
    principal: Principal = Depends(require("school.settings.manage")),
) -> SettingsOut:
    async with tenant(principal) as db:
        return settings_out(await ops.get_settings_row(db, principal.school_id))


@router.patch("/settings", response_model=SettingsOut)
async def update_school_settings(
    body: SettingsUpdate, principal: Principal = Depends(require("school.settings.manage"))
) -> SettingsOut:
    changes = body.model_dump(exclude_unset=True, exclude_none=True)
    async with tenant(principal) as db:
        row = await ops.get_settings_row(db, principal.school_id)
        starts = changes.get("day_starts_at", row.day_starts_at)
        ends = changes.get("day_ends_at", row.day_ends_at)
        if ends <= starts:
            raise AppError("invalid_hours", "The school day must end after it starts.", 422)
        diff: dict[str, Any] = {}
        for field, value in changes.items():
            old = getattr(row, field)
            if old != value:
                diff[field] = {"from": _plain(old), "to": _plain(value)}
                setattr(row, field, value)
        if diff:
            row.updated_by = principal.user_id
            row.updated_at = datetime.now(UTC)
            record_tenant(
                db,
                school_id=principal.school_id,
                actor=principal.actor(),
                action="school.settings_updated",
                entity_type="school_settings",
                entity_id=principal.school_id,
                metadata={"changes": diff},
            )
        await db.flush()
        return settings_out(row)


def _plain(v: Any) -> Any:
    return v.isoformat() if hasattr(v, "isoformat") else v


@router.get("/context", response_model=SchoolContext)
async def school_context(principal: Principal = Depends(require("calendar.read"))) -> SchoolContext:
    """Today in the school's time zone: working day? holiday? the active year."""
    async with tenant(principal) as db:
        school = await db.get(School, principal.school_id)
        assert school is not None
        today = await ops.school_today(db, principal.school_id)
        settings = await ops.get_settings_row(db, principal.school_id)
        year = await ops.resolve_year(db, None, required=False)
        closure = await closure_on(db, today)
        upcoming = await upcoming_events(db, today)
        terms = (
            list((await db.execute(select(Term).where(Term.academic_year_id == year.id))).scalars())
            if year
            else []
        )
        return SchoolContext(
            school_name=school.name,
            timezone=school.timezone,
            today=today,
            weekday=today.isoweekday(),
            is_working_day=today.isoweekday() in settings.working_days and closure is None,
            closure=closure,
            active_year=year_out(year, terms) if year else None,
            attendance_mode=settings.attendance_mode,
            working_days=list(settings.working_days),
            day_starts_at=settings.day_starts_at,
            day_ends_at=settings.day_ends_at,
            upcoming_events=upcoming,
        )


async def closure_on(db: Any, day: date) -> str | None:
    """Title of an active holiday/vacation covering `day`, if any."""
    title: str | None = (
        await db.execute(
            select(CalendarEvent.title)
            .where(
                CalendarEvent.status == "active",
                CalendarEvent.kind.in_(CLOSURE_KINDS),
                CalendarEvent.starts_on <= day,
                CalendarEvent.ends_on >= day,
            )
            .limit(1)
        )
    ).scalar_one_or_none()
    return title


async def closure_days(db: Any, start: date, end: date) -> set[date]:
    rows = (
        await db.execute(
            select(CalendarEvent.starts_on, CalendarEvent.ends_on).where(
                CalendarEvent.status == "active",
                CalendarEvent.kind.in_(CLOSURE_KINDS),
                CalendarEvent.starts_on <= end,
                CalendarEvent.ends_on >= start,
            )
        )
    ).all()
    out: set[date] = set()
    for s, e in rows:
        d = max(s, start)
        while d <= min(e, end):
            out.add(d)
            d += timedelta(days=1)
    return out


async def upcoming_events(db: Any, today: date, days: int = 30) -> list[CalendarEventOut]:
    rows = (
        await db.execute(
            select(CalendarEvent)
            .where(
                CalendarEvent.status == "active",
                CalendarEvent.ends_on >= today,
                CalendarEvent.starts_on <= today + timedelta(days=days),
            )
            .order_by(CalendarEvent.starts_on)
            .limit(10)
        )
    ).scalars()
    return [event_out(e) for e in rows]


# ---- academic years --------------------------------------------------------------------------


@router.get("/academic-years", response_model=list[YearOut])
async def list_years(principal: Principal = Depends(require("calendar.read"))) -> list[YearOut]:
    async with tenant(principal) as db:
        years = list(
            (
                await db.execute(select(AcademicYear).order_by(AcademicYear.starts_on.desc()))
            ).scalars()
        )
        terms = list((await db.execute(select(Term))).scalars())
        return [year_out(y, [t for t in terms if t.academic_year_id == y.id]) for y in years]


@router.post("/academic-years", response_model=YearOut, status_code=201)
async def create_year(
    body: YearCreate, principal: Principal = Depends(require("school.settings.manage"))
) -> YearOut:
    try:
        async with tenant(principal) as db:
            y = AcademicYear(
                school_id=principal.school_id,
                name=body.name,
                starts_on=body.starts_on,
                ends_on=body.ends_on,
                status="planned",
                created_by=principal.user_id,
            )
            db.add(y)
            await db.flush()
            record_tenant(
                db,
                school_id=principal.school_id,
                actor=principal.actor(),
                action="academic_year.created",
                entity_type="academic_year",
                entity_id=y.id,
                metadata={"name": y.name},
            )
            return year_out(y)
    except (IntegrityError, DBAPIError) as exc:
        raise ops.conflict(exc, YEAR_CONFLICTS) from exc


async def _year_for_update(db: Any, year_id: uuid.UUID) -> AcademicYear:
    y = (
        await db.execute(select(AcademicYear).where(AcademicYear.id == year_id).with_for_update())
    ).scalar_one_or_none()
    if y is None:
        raise NotFoundError("That academic year doesn't exist.")
    return y  # type: ignore[no-any-return]


@router.patch("/academic-years/{year_id}", response_model=YearOut)
async def update_year(
    year_id: uuid.UUID,
    body: YearUpdate,
    principal: Principal = Depends(require("school.settings.manage")),
) -> YearOut:
    try:
        async with tenant(principal) as db:
            y = await _year_for_update(db, year_id)
            if y.status == "closed":
                raise AppError("year_closed", "A closed academic year can't be changed.", 409)
            changes = body.model_dump(exclude_unset=True, exclude_none=True)
            starts = changes.get("starts_on", y.starts_on)
            ends = changes.get("ends_on", y.ends_on)
            if ends <= starts:
                raise AppError("invalid_range", "The year must end after it starts.", 422)
            outside = (
                await db.execute(
                    select(Term.id).where(
                        Term.academic_year_id == y.id,
                        or_(Term.starts_on < starts, Term.ends_on > ends),
                    )
                )
            ).first()
            if outside:
                raise AppError(
                    "terms_outside_year", "Some terms would fall outside the new dates.", 409
                )
            for k, v in changes.items():
                setattr(y, k, v)
            await db.flush()
            record_tenant(
                db,
                school_id=principal.school_id,
                actor=principal.actor(),
                action="academic_year.updated",
                entity_type="academic_year",
                entity_id=y.id,
                metadata={"fields": sorted(changes)},
            )
            terms = list(
                (await db.execute(select(Term).where(Term.academic_year_id == y.id))).scalars()
            )
            return year_out(y, terms)
    except (IntegrityError, DBAPIError) as exc:
        raise ops.conflict(exc, YEAR_CONFLICTS) from exc


@router.post("/academic-years/{year_id}/activate", response_model=YearOut)
async def activate_year(
    year_id: uuid.UUID, principal: Principal = Depends(require("school.settings.manage"))
) -> YearOut:
    try:
        async with tenant(principal) as db:
            y = await _year_for_update(db, year_id)
            if y.status == "active":
                return year_out(y)
            if y.status == "closed":
                raise AppError("year_closed", "A closed academic year can't be reopened.", 409)
            current = await ops.resolve_year(db, None, required=False)
            if current is not None:
                raise AppError(
                    "year_already_active",
                    f"{current.name} is still active. Close it before activating {y.name}.",
                    409,
                )
            y.status = "active"
            await db.flush()
            record_tenant(
                db,
                school_id=principal.school_id,
                actor=principal.actor(),
                action="academic_year.activated",
                entity_type="academic_year",
                entity_id=y.id,
            )
            return year_out(y)
    except (IntegrityError, DBAPIError) as exc:
        raise ops.conflict(exc, YEAR_CONFLICTS) from exc


@router.post("/academic-years/{year_id}/close", response_model=YearOut)
async def close_year(
    year_id: uuid.UUID, principal: Principal = Depends(require("school.settings.manage"))
) -> YearOut:
    """Closing ends every still-active enrollment of the year (reason `year_closed`);
    records stay readable for reports. Promote students before closing."""
    async with tenant(principal) as db:
        y = await _year_for_update(db, year_id)
        if y.status == "closed":
            return year_out(y)
        today = await ops.school_today(db, principal.school_id)
        ended = await db.execute(
            update(Enrollment)
            .where(Enrollment.academic_year_id == y.id, Enrollment.status == "active")
            .values(
                status="ended",
                end_reason="year_closed",
                ended_on=min(today, y.ends_on) + timedelta(days=1),  # exclusive end
                ended_by=principal.user_id,
            )
        )
        y.status, y.closed_at = "closed", datetime.now(UTC)
        record_tenant(
            db,
            school_id=principal.school_id,
            actor=principal.actor(),
            action="academic_year.closed",
            entity_type="academic_year",
            entity_id=y.id,
            metadata={"enrollments_ended": ended.rowcount},  # type: ignore[attr-defined]
        )
        return year_out(y)


# ---- terms -----------------------------------------------------------------------------------


@router.post("/academic-years/{year_id}/terms", response_model=TermOut, status_code=201)
async def create_term(
    year_id: uuid.UUID,
    body: TermCreate,
    principal: Principal = Depends(require("school.settings.manage")),
) -> TermOut:
    try:
        async with tenant(principal) as db:
            y = await _year_for_update(db, year_id)
            _within(y, body.starts_on, body.ends_on, "term")
            t = Term(
                school_id=principal.school_id,
                academic_year_id=y.id,
                name=body.name,
                starts_on=body.starts_on,
                ends_on=body.ends_on,
            )
            db.add(t)
            await db.flush()
            record_tenant(
                db,
                school_id=principal.school_id,
                actor=principal.actor(),
                action="term.created",
                entity_type="term",
                entity_id=t.id,
            )
            return term_out(t)
    except (IntegrityError, DBAPIError) as exc:
        raise ops.conflict(exc, TERM_CONFLICTS) from exc


@router.patch("/terms/{term_id}", response_model=TermOut)
async def update_term(
    term_id: uuid.UUID,
    body: TermUpdate,
    principal: Principal = Depends(require("school.settings.manage")),
) -> TermOut:
    try:
        async with tenant(principal) as db:
            t = await db.get(Term, term_id)
            if t is None:
                raise NotFoundError("That term doesn't exist.")
            y = await _year_for_update(db, t.academic_year_id)
            if y.status == "closed":
                raise AppError("year_closed", "Terms of a closed year can't be changed.", 409)
            changes = body.model_dump(exclude_unset=True, exclude_none=True)
            _within(
                y, changes.get("starts_on", t.starts_on), changes.get("ends_on", t.ends_on), "term"
            )
            for k, v in changes.items():
                setattr(t, k, v)
            await db.flush()
            record_tenant(
                db,
                school_id=principal.school_id,
                actor=principal.actor(),
                action="term.updated",
                entity_type="term",
                entity_id=t.id,
            )
            return term_out(t)
    except (IntegrityError, DBAPIError) as exc:
        raise ops.conflict(exc, TERM_CONFLICTS) from exc


def _within(y: AcademicYear, starts: date, ends: date, what: str) -> None:
    if ends < starts:
        raise AppError("invalid_range", "The end date can't be before the start date.", 422)
    if starts < y.starts_on or ends > y.ends_on:
        raise AppError(
            "outside_year",
            f"The {what} must fall within {y.name} "
            f"({y.starts_on:%d %b %Y} to {y.ends_on:%d %b %Y}).",
            422,
        )


# ---- calendar --------------------------------------------------------------------------------


@router.get("/calendar", response_model=list[CalendarEventOut])
async def list_calendar(
    date_from: date | None = Query(None, alias="from"),
    date_to: date | None = Query(None, alias="to"),
    academic_year_id: uuid.UUID | None = None,
    include_cancelled: bool = False,
    principal: Principal = Depends(require("calendar.read")),
) -> list[CalendarEventOut]:
    async with tenant(principal) as db:
        stmt = select(CalendarEvent)
        if academic_year_id:
            stmt = stmt.where(CalendarEvent.academic_year_id == academic_year_id)
        if date_from:
            stmt = stmt.where(CalendarEvent.ends_on >= date_from)
        if date_to:
            stmt = stmt.where(CalendarEvent.starts_on <= date_to)
        if not include_cancelled:
            stmt = stmt.where(CalendarEvent.status == "active")
        rows = (await db.execute(stmt.order_by(CalendarEvent.starts_on).limit(500))).scalars()
        return [event_out(e) for e in rows]


@router.post("/calendar", response_model=CalendarEventOut, status_code=201)
async def create_event(
    body: CalendarEventCreate, principal: Principal = Depends(require("school.settings.manage"))
) -> CalendarEventOut:
    async with tenant(principal) as db:
        y = await ops.resolve_year(db, body.academic_year_id)
        assert y is not None
        if y.status == "closed":
            raise AppError("year_closed", "A closed academic year can't be changed.", 409)
        _within(y, body.starts_on, body.ends_on, "event")
        e = CalendarEvent(
            school_id=principal.school_id,
            academic_year_id=y.id,
            title=body.title,
            kind=body.kind,
            starts_on=body.starts_on,
            ends_on=body.ends_on,
            notes=body.notes,
            created_by=principal.user_id,
        )
        db.add(e)
        await db.flush()
        record_tenant(
            db,
            school_id=principal.school_id,
            actor=principal.actor(),
            action="calendar.event_created",
            entity_type="calendar_event",
            entity_id=e.id,
            metadata={"kind": e.kind, "starts_on": str(e.starts_on), "ends_on": str(e.ends_on)},
        )
        return event_out(e)


@router.patch("/calendar/{event_id}", response_model=CalendarEventOut)
async def update_event(
    event_id: uuid.UUID,
    body: CalendarEventUpdate,
    principal: Principal = Depends(require("school.settings.manage")),
) -> CalendarEventOut:
    async with tenant(principal) as db:
        e = await db.get(CalendarEvent, event_id)
        if e is None:
            raise NotFoundError("That calendar entry doesn't exist.")
        y = await db.get(AcademicYear, e.academic_year_id)
        assert y is not None
        if y.status == "closed":
            raise AppError("year_closed", "A closed academic year can't be changed.", 409)
        changes = body.model_dump(exclude_unset=True, exclude_none=True)
        _within(
            y, changes.get("starts_on", e.starts_on), changes.get("ends_on", e.ends_on), "event"
        )
        for k, v in changes.items():
            setattr(e, k, v)
        await db.flush()
        record_tenant(
            db,
            school_id=principal.school_id,
            actor=principal.actor(),
            action="calendar.event_updated",
            entity_type="calendar_event",
            entity_id=e.id,
            metadata={"fields": sorted(changes)},
        )
        return event_out(e)


@router.post("/calendar/{event_id}/cancel", response_model=CalendarEventOut)
async def cancel_event(
    event_id: uuid.UUID, principal: Principal = Depends(require("school.settings.manage"))
) -> CalendarEventOut:
    async with tenant(principal) as db:
        e = await db.get(CalendarEvent, event_id)
        if e is None:
            raise NotFoundError("That calendar entry doesn't exist.")
        if e.status != "cancelled":
            e.status = "cancelled"
            record_tenant(
                db,
                school_id=principal.school_id,
                actor=principal.actor(),
                action="calendar.event_cancelled",
                entity_type="calendar_event",
                entity_id=e.id,
            )
        await db.flush()
        return event_out(e)
