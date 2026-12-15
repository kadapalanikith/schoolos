"""Assignments: teachers set and review work, students hand it in, guardians follow along.

Access is decided here for every request, on top of the permission of each endpoint:
- teachers: the (section, subject) pairs they currently teach; admins read everything;
- students: work issued to a section they're enrolled in, and their own submission only;
- guardians: the same list for a *verified* child, without the child's answer or files.
Deadlines use the server's clock. Anything a caller may not see answers 404.
"""

import uuid
from collections import Counter, defaultdict
from collections.abc import Iterable
from datetime import UTC, datetime, time
from typing import Any, Literal
from urllib.parse import quote

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from sqlalchemy import delete, exists, func, or_, select, tuple_
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import undefer

from app.api.v1.attendance import roster_counts
from app.api.v1.school import tenant
from app.auth.principal import Principal, require
from app.core import ratelimit
from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.models import (
    AcademicFile,
    Assignment,
    ClassSubject,
    Enrollment,
    Section,
    Student,
    Submission,
    SubmissionEvent,
)
from app.schemas.academics import (
    AssignmentStatus,
    FileOut,
    FileUpload,
    HomeworkCreate,
    HomeworkOut,
    HomeworkStats,
    HomeworkUpdate,
    ReviewInput,
    StudentAssignment,
    StudentWork,
    SubmissionDetail,
    SubmissionEventOut,
    SubmissionRow,
    SubmissionSave,
    TeachingOption,
    UploadLimits,
)
from app.schemas.common import Page
from app.services import academics, files, notices, ops
from app.services.audit import record_tenant

router = APIRouter(tags=["assignments"])
TEACH = "assignments.manage.assigned"
READ_ALL = "assignments.read.school"
SUBMIT = "assignments.submit"
CHILDREN = "assignments.read.linked_children"
ATTACHMENTS_MAX = 5
HANDED_IN = ("submitted", "returned", "reviewed")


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


def file_out(f: AcademicFile) -> FileOut:
    return FileOut(
        id=f.id,
        file_name=f.file_name,
        content_type=f.content_type,
        byte_size=f.byte_size,
        created_at=f.created_at,
    )


async def _files(
    db: AsyncSession, column: Any, ids: Iterable[uuid.UUID]
) -> dict[uuid.UUID, list[AcademicFile]]:
    wanted = set(ids)
    out: dict[uuid.UUID, list[AcademicFile]] = defaultdict(list)
    if wanted:
        rows = await db.execute(
            select(AcademicFile).where(column.in_(wanted)).order_by(AcademicFile.created_at)
        )
        for f in rows.scalars():
            out[f.assignment_id or f.submission_id].append(f)  # type: ignore[index]
    return out


# ---- staff: reading ----------------------------------------------------------------------------


async def _staff_pairs(db: AsyncSession, p: Principal) -> set[academics.Pair] | None:
    """None = every section and subject (admins, read-only)."""
    if READ_ALL in p.permissions:
        return None
    if TEACH not in p.permissions:
        raise ForbiddenError
    return await academics.teaching_pairs(db, p)


async def _staff_assignment(
    db: AsyncSession, p: Principal, assignment_id: uuid.UUID, *, manage: bool = False
) -> Assignment:
    pairs = await _staff_pairs(db, p)
    if manage and pairs is None:
        raise ForbiddenError("Only the subject's teacher can do this.")
    a = await db.get(Assignment, assignment_id, with_for_update=manage)
    if a is None or (pairs is not None and (a.section_id, a.subject_id) not in pairs):
        raise NotFoundError("That assignment doesn't exist.")
    return a


async def assignment_outs(
    db: AsyncSession, p: Principal, rows: list[Assignment], *, can_manage: bool
) -> list[HomeworkOut]:
    if not rows:
        return []
    ids = [a.id for a in rows]
    today = await ops.school_today(db, p.school_id)
    infos = await ops.section_infos(db, {a.section_id for a in rows})
    subjects = await academics.subject_names(db, (a.subject_id for a in rows))
    names = await academics.user_names(db, (a.created_by_user_id for a in rows))
    counts = await roster_counts(db, {a.section_id for a in rows}, today)
    attached = await _files(db, AcademicFile.assignment_id, ids)
    work: dict[uuid.UUID, Counter[str]] = defaultdict(Counter)
    on_roster = exists().where(
        Enrollment.student_id == Submission.student_id,
        Enrollment.section_id == Assignment.section_id,
        Enrollment.enrolled_on <= today,
        or_(Enrollment.ended_on.is_(None), Enrollment.ended_on > today),
    )
    for aid, status, late, n in (
        await db.execute(
            select(Submission.assignment_id, Submission.status, Submission.is_late, func.count())
            .join(Assignment, Assignment.id == Submission.assignment_id)
            .where(Submission.assignment_id.in_(ids), on_roster)
            .group_by(Submission.assignment_id, Submission.status, Submission.is_late)
        )
    ).all():
        work[aid][status] += n
        if late and status in HANDED_IN:
            work[aid]["late"] += n
    out = []
    for a in rows:
        c = work[a.id]
        out.append(
            HomeworkOut(
                **{
                    k: getattr(a, k)
                    for k in HomeworkOut.model_fields
                    if k
                    not in (
                        "section_label",
                        "subject_name",
                        "created_by_name",
                        "files",
                        "stats",
                        "can_manage",
                    )
                },
                section_label=infos[a.section_id].label,
                subject_name=subjects[a.subject_id],
                created_by_name=names.get(a.created_by_user_id),
                files=[file_out(f) for f in attached[a.id]],
                stats=HomeworkStats(
                    students=counts[a.section_id],
                    submitted=sum(c[s] for s in HANDED_IN),
                    late=c["late"],
                    to_review=c["submitted"],
                    returned=c["returned"],
                    reviewed=c["reviewed"],
                ),
                can_manage=can_manage,
            )
        )
    return out


async def _one(db: AsyncSession, p: Principal, a: Assignment) -> HomeworkOut:
    return (await assignment_outs(db, p, [a], can_manage=TEACH in p.permissions))[0]


@router.get("/assignments/options", response_model=list[TeachingOption])
async def teaching_options(principal: Principal = Depends(require(TEACH))) -> list[TeachingOption]:
    """The sections and subjects the teacher can set work for this year."""
    async with tenant(principal) as db:
        year = await ops.active_year_id(db)
        pairs = await academics.teaching_pairs(db, principal)
        infos = await ops.section_infos(db, {s for s, _ in pairs})
        subjects = await academics.subject_names(db, (s for _, s in pairs))
        options = [
            TeachingOption(
                section_id=s,
                section_label=infos[s].label,
                subject_id=sub,
                subject_name=subjects[sub],
            )
            for s, sub in pairs
            if infos[s].academic_year_id == year
        ]
        order = {i.id: n for n, i in enumerate(ops.sorted_sections(infos))}
        return sorted(options, key=lambda o: (order[o.section_id], o.subject_name))


@router.get("/assignments", response_model=Page[HomeworkOut])
async def list_assignments(
    section_id: uuid.UUID | None = None,
    subject_id: uuid.UUID | None = None,
    status: AssignmentStatus | None = None,
    academic_year_id: uuid.UUID | None = None,
    q: str | None = Query(None, max_length=100),
    page: int = Query(1, ge=1, le=10_000),
    page_size: int = Query(20, ge=1, le=100),
    principal: Principal = Depends(require()),
) -> Page[HomeworkOut]:
    async with tenant(principal) as db:
        pairs = await _staff_pairs(db, principal)
        year = await ops.resolve_year(db, academic_year_id, required=False)
        empty: Page[HomeworkOut] = Page(items=[], total=0, page=page, page_size=page_size)
        if year is None or (pairs is not None and not pairs):
            return empty
        stmt = select(Assignment).where(Assignment.academic_year_id == year.id)
        if pairs is not None:
            stmt = stmt.where(tuple_(Assignment.section_id, Assignment.subject_id).in_(pairs))
        if section_id:
            stmt = stmt.where(Assignment.section_id == section_id)
        if subject_id:
            stmt = stmt.where(Assignment.subject_id == subject_id)
        if status:
            stmt = stmt.where(Assignment.status == status)
        if q and q.strip():
            stmt = stmt.where(Assignment.title.icontains(q.strip(), autoescape=True))
        total = (
            await db.execute(select(func.count()).select_from(stmt.order_by(None).subquery()))
        ).scalar_one()
        rows = list(
            (
                await db.execute(
                    stmt.order_by(Assignment.due_at.desc(), Assignment.id)
                    .offset((page - 1) * page_size)
                    .limit(page_size)
                )
            ).scalars()
        )
        items = await assignment_outs(
            db, principal, rows, can_manage=TEACH in principal.permissions
        )
        return Page(items=items, total=total, page=page, page_size=page_size)


@router.get("/assignments/{assignment_id}", response_model=HomeworkOut)
async def get_assignment(
    assignment_id: uuid.UUID, principal: Principal = Depends(require())
) -> HomeworkOut:
    async with tenant(principal) as db:
        return await _one(db, principal, await _staff_assignment(db, principal, assignment_id))


# ---- teacher: writing --------------------------------------------------------------------------


def _check(a: Assignment, p: Principal, *, published: bool) -> None:
    if a.due_at.tzinfo is None or (a.late_until is not None and a.late_until.tzinfo is None):
        raise AppError("invalid_date", "Dates must include a time zone.", 422)
    if not 2000 <= a.due_at.year <= 2200:
        raise AppError("invalid_date", "Enter a real due date.", 422)
    if a.max_marks is not None and a.max_marks <= 0:
        raise AppError("invalid_marks", "The maximum marks must be more than zero.", 422)
    if not (a.accepts_text or a.accepts_files):
        raise AppError("nothing_accepted", "Accept a written answer, files, or both.", 422)
    if not a.allow_late:
        a.late_until = None
    elif a.late_until is not None and a.late_until <= a.due_at:
        raise AppError("invalid_date", "Late work must be accepted until after the due date.", 422)
    if published and a.due_at <= datetime.now(UTC):
        raise AppError("due_in_past", "The due date must be in the future.", 422)


@router.post("/assignments", response_model=HomeworkOut, status_code=201)
async def create_assignment(
    body: HomeworkCreate, principal: Principal = Depends(require(TEACH))
) -> HomeworkOut:
    async with tenant(principal) as db:
        if (body.section_id, body.subject_id) not in await academics.teaching_pairs(db, principal):
            raise ForbiddenError("You don't teach this subject in this class.")
        section = await db.get(Section, body.section_id)
        assert section is not None
        year = await academics.open_year(db, section.academic_year_id)
        studied = await db.execute(
            select(
                exists().where(
                    ClassSubject.academic_year_id == year.id,
                    ClassSubject.class_id == section.class_id,
                    ClassSubject.subject_id == body.subject_id,
                    ClassSubject.status == "active",
                )
            )
        )
        if section.status != "active" or not studied.scalar():
            raise AppError("not_studied", "This class no longer studies that subject.", 409)
        values = body.model_dump()
        now = await ops.school_now(db, principal.school_id)
        zone = now.tzinfo
        issued = values.pop("issued_on") or now.date()
        a = Assignment(
            **values,
            issued_on=issued,
            school_id=principal.school_id,
            academic_year_id=year.id,
            status="draft",
            created_by_user_id=principal.user_id,
            created_by_membership_id=academics.member_id(principal),
        )
        _check(a, principal, published=False)
        if a.due_at.astimezone(zone).date() < issued:
            raise AppError("invalid_date", "The due date can't be before the issue date.", 422)
        db.add(a)
        await db.flush()
        audit(principal, db, "assignment.created", "assignment", a.id)
        return await _one(db, principal, a)


# Once students can see the work, only what doesn't change what they were asked to hand in.
_EDITABLE_PUBLISHED = {
    "instructions",
    "due_at",
    "allow_late",
    "late_until",
    "allow_resubmission",
}


@router.patch("/assignments/{assignment_id}", response_model=HomeworkOut)
async def update_assignment(
    assignment_id: uuid.UUID,
    body: HomeworkUpdate,
    principal: Principal = Depends(require(TEACH)),
) -> HomeworkOut:
    async with tenant(principal) as db:
        a = await _staff_assignment(db, principal, assignment_id, manage=True)
        if a.status == "closed":
            raise AppError("assignment_closed", "This assignment is closed.", 409)
        nullable = {"max_marks", "late_until"}
        changes = {
            k: v
            for k, v in body.model_dump(exclude_unset=True).items()
            if (v is not None or k in nullable) and getattr(a, k) != v
        }
        if a.status == "published" and (blocked := set(changes) - _EDITABLE_PUBLISHED):
            raise AppError(
                "assignment_published",
                "Students can already see this. Only the instructions, dates and late rules "
                f"can still change (not: {', '.join(sorted(blocked))}).",
                409,
            )
        due_moved = "due_at" in changes
        for k, v in changes.items():
            setattr(a, k, v)
        _check(a, principal, published=a.status == "published" and due_moved)
        zone = (await ops.school_now(db, principal.school_id)).tzinfo
        if a.due_at.astimezone(zone).date() < a.issued_on:
            raise AppError("invalid_date", "The due date can't be before the issue date.", 422)
        await db.flush()
        if due_moved and a.status == "published":
            await notices.assignment_reminder(db, a)
        if changes:
            audit(
                principal,
                db,
                "assignment.updated",
                "assignment",
                a.id,
                fields=sorted(changes),
                status=a.status,
            )
        return await _one(db, principal, a)


@router.delete("/assignments/{assignment_id}", status_code=204)
async def delete_draft(
    assignment_id: uuid.UUID, principal: Principal = Depends(require(TEACH))
) -> None:
    async with tenant(principal) as db:
        a = await _staff_assignment(db, principal, assignment_id, manage=True)
        if a.status != "draft":
            raise AppError(
                "assignment_published", "Only a draft can be deleted. Close it instead.", 409
            )
        await db.execute(delete(AcademicFile).where(AcademicFile.assignment_id == a.id))
        await db.delete(a)
        audit(principal, db, "assignment.deleted", "assignment", a.id)


@router.post("/assignments/{assignment_id}/publish", response_model=HomeworkOut)
async def publish_assignment(
    assignment_id: uuid.UUID, principal: Principal = Depends(require(TEACH))
) -> HomeworkOut:
    async with tenant(principal) as db:
        a = await _staff_assignment(db, principal, assignment_id, manage=True)
        if a.status == "published":
            return await _one(db, principal, a)
        if a.status != "draft":
            raise AppError("assignment_closed", "This assignment is closed.", 409)
        await academics.open_year(db, a.academic_year_id)
        _check(a, principal, published=True)
        a.status, a.published_at = "published", datetime.now(UTC)
        await db.flush()
        now = await ops.school_now(db, principal.school_id)
        visible_at = (
            datetime.combine(a.issued_on, time(7), now.tzinfo) if a.issued_on > now.date() else None
        )
        await notices.assignment_published(db, a, visible_at)
        audit(principal, db, "assignment.published", "assignment", a.id)
        return await _one(db, principal, a)


@router.post("/assignments/{assignment_id}/close", response_model=HomeworkOut)
async def close_assignment(
    assignment_id: uuid.UUID, principal: Principal = Depends(require(TEACH))
) -> HomeworkOut:
    """No more hand-ins. Work already handed in can still be reviewed."""
    return await _set_open(principal, assignment_id, to_open=False)


@router.post("/assignments/{assignment_id}/reopen", response_model=HomeworkOut)
async def reopen_assignment(
    assignment_id: uuid.UUID, principal: Principal = Depends(require(TEACH))
) -> HomeworkOut:
    return await _set_open(principal, assignment_id, to_open=True)


async def _set_open(p: Principal, assignment_id: uuid.UUID, *, to_open: bool) -> HomeworkOut:
    async with tenant(p) as db:
        a = await _staff_assignment(db, p, assignment_id, manage=True)
        if a.status == "draft":
            raise AppError("assignment_draft", "Publish the assignment first.", 409)
        wanted = "published" if to_open else "closed"
        if a.status != wanted:
            if to_open:
                await academics.open_year(db, a.academic_year_id)
            a.status, a.closed_at = wanted, None if to_open else datetime.now(UTC)
            await db.flush()
            audit(p, db, f"assignment.{'reopened' if to_open else 'closed'}", "assignment", a.id)
        return await _one(db, p, a)


# ---- files -------------------------------------------------------------------------------------


async def _checked(db: AsyncSession, p: Principal, body: FileUpload) -> files.CheckedFile:
    if not (await ratelimit.hit("file_upload", str(p.user_id), 60, 3600)).allowed:
        raise AppError("rate_limited", "Too many uploads. Try again later.", 429)
    s = await academics.settings_row(db, p.school_id)
    return files.check_upload(
        body.file_name,
        body.content_base64,
        max_bytes=s.max_file_mb * 1_048_576,
        allowed=list(s.allowed_file_types),
    )


async def _store(
    db: AsyncSession,
    p: Principal,
    f: files.CheckedFile,
    *,
    limit: int,
    assignment_id: uuid.UUID | None = None,
    submission_id: uuid.UUID | None = None,
) -> AcademicFile:
    owner = (
        AcademicFile.assignment_id == assignment_id
        if assignment_id
        else AcademicFile.submission_id == submission_id
    )
    have = list(
        (await db.execute(select(AcademicFile.sha256).where(owner))).scalars()
    )  # the owner row is locked by the caller
    if len(have) >= limit:
        raise AppError("too_many_files", f"At most {limit} files can be attached.", 409)
    if f.sha256 in have:
        raise AppError("duplicate_file", "This file is already attached.", 409)
    row = AcademicFile(
        school_id=p.school_id,
        assignment_id=assignment_id,
        submission_id=submission_id,
        file_name=f.name,
        content_type=f.content_type,
        byte_size=len(f.data),
        sha256=f.sha256,
        data=f.data,
        uploaded_by=p.user_id,
    )
    db.add(row)
    await db.flush()
    audit(
        p,
        db,
        "academic_file.uploaded",
        "academic_file",
        row.id,
        bytes=row.byte_size,
        type=row.content_type,
    )
    return row


@router.get("/academic-files/limits", response_model=UploadLimits)
async def upload_limits(principal: Principal = Depends(require())) -> UploadLimits:
    if not principal.permissions & {TEACH, SUBMIT}:
        raise ForbiddenError
    async with tenant(principal) as db:
        s = await academics.settings_row(db, principal.school_id)
        return UploadLimits.model_validate(
            {"max_file_mb": s.max_file_mb, "allowed_file_types": s.allowed_file_types}
        )


@router.post("/assignments/{assignment_id}/files", response_model=FileOut, status_code=201)
async def attach_file(
    assignment_id: uuid.UUID, body: FileUpload, principal: Principal = Depends(require(TEACH))
) -> FileOut:
    async with tenant(principal) as db:
        a = await _staff_assignment(db, principal, assignment_id, manage=True)
        if a.status == "closed":
            raise AppError("assignment_closed", "This assignment is closed.", 409)
        checked = await _checked(db, principal, body)
        return file_out(
            await _store(db, principal, checked, limit=ATTACHMENTS_MAX, assignment_id=a.id)
        )


@router.delete("/assignments/{assignment_id}/files/{file_id}", status_code=204)
async def detach_file(
    assignment_id: uuid.UUID, file_id: uuid.UUID, principal: Principal = Depends(require(TEACH))
) -> None:
    async with tenant(principal) as db:
        a = await _staff_assignment(db, principal, assignment_id, manage=True)
        if a.status != "draft":
            raise AppError("assignment_published", "Students can already see this file.", 409)
        f = await db.get(AcademicFile, file_id)
        if f is None or f.assignment_id != a.id:
            raise NotFoundError("That file doesn't exist.")
        await db.delete(f)
        audit(principal, db, "academic_file.removed", "academic_file", f.id)


@router.get("/academic-files/{file_id}")
async def download_file(file_id: uuid.UUID, principal: Principal = Depends(require())) -> Response:
    async with tenant(principal) as db:
        f = (
            await db.execute(
                select(AcademicFile)
                .where(AcademicFile.id == file_id)
                .options(undefer(AcademicFile.data))
            )
        ).scalar_one_or_none()
        if f is None or not await _may_read(db, principal, f):
            raise NotFoundError("That file doesn't exist.")
        ascii_name = "".join(c if c.isascii() and c not in '"\\' else "_" for c in f.file_name)
        return Response(
            content=f.data,
            media_type=f.content_type,
            headers={
                # Always a download: a browser never renders an uploaded file on our origin.
                "Content-Disposition": f'attachment; filename="{ascii_name}"; '
                f"filename*=UTF-8''{quote(f.file_name)}",
                "Cache-Control": "private, no-store",
            },
        )


async def _may_read(db: AsyncSession, p: Principal, f: AcademicFile) -> bool:
    if f.submission_id is not None:
        row = (
            await db.execute(
                select(Submission, Assignment)
                .join(Assignment, Assignment.id == Submission.assignment_id)
                .where(Submission.id == f.submission_id)
            )
        ).one()
        s, a = row
        if SUBMIT in p.permissions:
            return bool(s.student_id == (await ops.own_student(db, p)).id)
        if READ_ALL in p.permissions or TEACH in p.permissions:
            if s.status == "draft":  # not handed in yet: the student's own business
                return False
            pairs = await _staff_pairs(db, p)
            return pairs is None or (a.section_id, a.subject_id) in pairs
        return False  # guardians see status and feedback, not the child's files
    found = await db.get(Assignment, f.assignment_id)
    assert found is not None
    if READ_ALL in p.permissions or TEACH in p.permissions:
        pairs = await _staff_pairs(db, p)
        return pairs is None or (found.section_id, found.subject_id) in pairs
    if SUBMIT in p.permissions:
        students = {(await ops.own_student(db, p)).id}
    elif CHILDREN in p.permissions:
        students = await ops.linked_student_ids(db, p)
    else:
        return False
    for student_id in students:
        if await _visible(db, p, student_id, found.id) is not None:
            return True
    return False


# ---- teacher: reviewing ------------------------------------------------------------------------


@router.get("/assignments/{assignment_id}/submissions", response_model=list[SubmissionRow])
async def list_submissions(
    assignment_id: uuid.UUID, principal: Principal = Depends(require())
) -> list[SubmissionRow]:
    """Everyone on the class register, with or without a submission."""
    async with tenant(principal) as db:
        a = await _staff_assignment(db, principal, assignment_id)
        today = await ops.school_today(db, principal.school_id)
        seats = await academics.roster(db, a.section_id, today)
        work = {
            s.student_id: s
            for s in (
                await db.execute(select(Submission).where(Submission.assignment_id == a.id))
            ).scalars()
        }
        left = {i for i, s in work.items() if s.status != "draft"} - {s.student.id for s in seats}
        if left:  # handed in, then moved to another class
            rows = await db.execute(select(Student).where(Student.id.in_(left)))
            seats += [academics.Seat(s, None) for s in rows.scalars()]
        out = []
        for seat in seats:
            s = work.get(seat.student.id)
            out.append(
                SubmissionRow(
                    student_id=seat.student.id,
                    full_name=seat.student.full_name,
                    roll_number=seat.roll_number,
                    submission_id=s.id if s and s.submitted_at else None,
                    status=s.status if s else "not_started",
                    is_late=s.is_late if s else False,
                    attempt=s.attempt if s else 0,
                    submitted_at=s.submitted_at if s else None,
                    marks=s.marks if s else None,
                    released=bool(s and s.released_at),
                )
            )
        return out


async def _staff_submission(
    db: AsyncSession, p: Principal, submission_id: uuid.UUID, *, manage: bool = False
) -> tuple[Submission, Assignment]:
    s = await db.get(Submission, submission_id)
    if s is None or s.submitted_at is None:
        raise NotFoundError("That submission doesn't exist.")
    a = await _staff_assignment(db, p, s.assignment_id, manage=manage)
    if manage:  # always assignment first, then submission: the same order as students
        await db.refresh(s, with_for_update=True)
    return s, a


async def _submission_detail(
    db: AsyncSession, p: Principal, s: Submission, a: Assignment
) -> SubmissionDetail:
    student = await db.get(Student, s.student_id)
    assert student is not None
    events = list(
        (
            await db.execute(
                select(SubmissionEvent)
                .where(SubmissionEvent.submission_id == s.id)
                .order_by(SubmissionEvent.created_at.desc())
            )
        ).scalars()
    )
    names = await academics.user_names(db, (e.actor_user_id for e in events))
    editing = s.status == "draft"  # taken back by the student: show only that it was
    attached = {} if editing else await _files(db, AcademicFile.submission_id, [s.id])
    return SubmissionDetail(
        id=s.id,
        assignment=await _one(db, p, a),
        student_id=student.id,
        full_name=student.full_name,
        status=s.status,
        body="" if editing else s.body,
        attempt=s.attempt,
        is_late=s.is_late,
        submitted_at=s.submitted_at,
        marks=s.marks,
        feedback=s.feedback,
        released=s.released_at is not None,
        files=[file_out(f) for f in attached.get(s.id, [])],
        history=[
            SubmissionEventOut(
                event=e.event,
                attempt=e.attempt,
                body=e.body,
                file_names=[f["name"] for f in e.files],
                marks=e.marks,
                feedback=e.feedback,
                actor_name=names.get(e.actor_user_id) if e.actor_user_id else None,
                created_at=e.created_at,
            )
            for e in events
        ],
    )


@router.get("/submissions/{submission_id}", response_model=SubmissionDetail)
async def get_submission(
    submission_id: uuid.UUID, principal: Principal = Depends(require())
) -> SubmissionDetail:
    async with tenant(principal) as db:
        if not principal.permissions & {TEACH, READ_ALL}:
            raise ForbiddenError
        s, a = await _staff_submission(db, principal, submission_id)
        return await _submission_detail(db, principal, s, a)


@router.post("/submissions/{submission_id}/review", response_model=SubmissionDetail)
async def review_submission(
    submission_id: uuid.UUID, body: ReviewInput, principal: Principal = Depends(require(TEACH))
) -> SubmissionDetail:
    async with tenant(principal) as db:
        s, a = await _staff_submission(db, principal, submission_id, manage=True)
        if s.status == "draft" or s.attempt != body.attempt:
            raise AppError(
                "submission_changed",
                "The student changed this work after you opened it. Reload to see the latest.",
                409,
            )
        if body.action == "return":
            if not a.allow_resubmission:
                raise AppError(
                    "resubmission_off", "This assignment doesn't allow resubmission.", 409
                )
            if a.status == "closed":
                raise AppError(
                    "assignment_closed", "Reopen the assignment before sending work back.", 409
                )
            if not body.feedback:
                raise AppError("feedback_needed", "Tell the student what to change.", 422)
            if body.marks is not None:
                raise AppError("no_marks", "Marks are given when you finish the review.", 422)
            if s.status != "submitted":
                raise AppError("not_submitted", "This work isn't waiting for review.", 409)
        elif s.status == "returned":
            raise AppError("with_student", "This work is with the student for changes.", 409)
        elif a.max_marks is None and body.marks is not None:
            raise AppError("no_marks", "This assignment has no marks.", 422)
        elif a.max_marks is not None and body.marks is None:
            raise AppError("marks_needed", "Enter the marks.", 422)
        elif body.marks is not None and a.max_marks is not None and body.marks > a.max_marks:
            raise AppError("marks_above_maximum", f"The maximum is {a.max_marks:g} marks.", 422)
        now = datetime.now(UTC)
        s.marks, s.feedback = body.marks, body.feedback or None
        s.reviewed_by_user_id, s.reviewed_at = principal.user_id, now
        if body.action == "return":
            s.status, s.released_at = "returned", None
        else:
            s.status = "reviewed"
            # "together": the teacher releases marks and feedback to the class in one go.
            released = a.release_mode == "on_review" or a.released_at is not None
            s.released_at = now if released else None
        event = SubmissionEvent(
            school_id=principal.school_id,
            submission_id=s.id,
            event="returned" if body.action == "return" else "reviewed",
            attempt=s.attempt,
            marks=s.marks,
            feedback=s.feedback,
            actor_user_id=principal.user_id,
        )
        db.add(event)
        await db.flush()
        if body.action == "return" or s.released_at:
            await notices.work_reviewed(db, s, event.id)
        audit(principal, db, f"submission.{event.event}", "submission", s.id, attempt=s.attempt)
        return await _submission_detail(db, principal, s, a)


@router.post("/assignments/{assignment_id}/release", response_model=HomeworkOut)
async def release_feedback(
    assignment_id: uuid.UUID, principal: Principal = Depends(require(TEACH))
) -> HomeworkOut:
    """Shows marks and feedback of all reviewed work to the students at once. Work reviewed
    afterwards is shown as soon as its review is saved."""
    async with tenant(principal) as db:
        a = await _staff_assignment(db, principal, assignment_id, manage=True)
        if a.release_mode != "together" or a.status == "draft":
            raise AppError("nothing_to_release", "Feedback is shown as soon as it's saved.", 409)
        now = datetime.now(UTC)
        rows = list(
            (
                await db.execute(
                    select(Submission)
                    .where(
                        Submission.assignment_id == a.id,
                        Submission.status == "reviewed",
                        Submission.released_at.is_(None),
                    )
                    .with_for_update()
                )
            ).scalars()
        )
        if not rows and a.released_at is None:
            raise AppError("nothing_to_release", "Review some work first.", 409)
        a.released_at = a.released_at or now
        for s in rows:
            s.released_at = now
            event = SubmissionEvent(
                school_id=principal.school_id,
                submission_id=s.id,
                event="released",
                attempt=s.attempt,
                actor_user_id=principal.user_id,
            )
            db.add(event)
            await db.flush()
            await notices.work_reviewed(db, s, event.id)
        audit(principal, db, "assignment.feedback_released", "assignment", a.id, count=len(rows))
        await db.flush()
        return await _one(db, principal, a)


# ---- students and guardians --------------------------------------------------------------------


def _visible_stmt(student_id: uuid.UUID, today: Any) -> Any:
    """Published work of sections the student is enrolled in now, and anything they handed in."""
    enrolled = select(Enrollment.section_id).where(
        Enrollment.student_id == student_id, Enrollment.status == "active"
    )
    worked_on = select(Submission.assignment_id).where(Submission.student_id == student_id)
    return (
        select(Assignment)
        .where(
            Assignment.status != "draft",
            Assignment.issued_on <= today,
            or_(Assignment.section_id.in_(enrolled), Assignment.id.in_(worked_on)),
        )
        .order_by(Assignment.due_at.desc(), Assignment.id)
    )


async def _visible(
    db: AsyncSession, p: Principal, student_id: uuid.UUID, assignment_id: uuid.UUID
) -> Assignment | None:
    today = await ops.school_today(db, p.school_id)
    found: Assignment | None = (
        await db.execute(_visible_stmt(student_id, today).where(Assignment.id == assignment_id))
    ).scalar_one_or_none()
    return found


def _open(a: Assignment, now: datetime) -> bool:
    if a.status != "published":
        return False
    return now <= a.due_at or (a.allow_late and (a.late_until is None or now <= a.late_until))


def _can_edit(a: Assignment, s: Submission | None, now: datetime) -> bool:
    if s is not None and s.status == "returned":
        return a.status == "published"  # sent back: the original deadline no longer applies
    if s is not None and s.status == "draft" and s.reviewed_at is not None:
        return a.status == "published"
    return (s is None or s.status == "draft") and _open(a, now)


async def student_assignments(
    db: AsyncSession,
    p: Principal,
    student_id: uuid.UUID,
    rows: list[Assignment],
    *,
    guardian: bool,
) -> list[StudentAssignment]:
    now = datetime.now(UTC)
    infos = await ops.section_infos(db, {a.section_id for a in rows})
    subjects = await academics.subject_names(db, (a.subject_id for a in rows))
    teachers = await academics.user_names(db, (a.created_by_user_id for a in rows))
    attached = await _files(db, AcademicFile.assignment_id, (a.id for a in rows))
    work = {
        s.assignment_id: s
        for s in (
            await db.execute(
                select(Submission).where(
                    Submission.student_id == student_id,
                    Submission.assignment_id.in_([a.id for a in rows]),
                )
            )
        ).scalars()
    }
    own_files = (
        {}
        if guardian
        else await _files(db, AcademicFile.submission_id, (s.id for s in work.values()))
    )
    show_feedback = (
        not guardian or (await academics.settings_row(db, p.school_id)).parents_see_feedback
    )
    out = []
    for a in rows:
        s = work.get(a.id)
        released = s is not None and s.released_at is not None
        # Work that was sent back always carries its feedback: the student needs it.
        feedback = s.feedback if s and (released or s.status in ("returned", "draft")) else None
        status = s.status if s else "not_started"
        if s and status == "reviewed" and not released:
            status = "submitted"  # the review isn't out yet
        editable = not guardian and _can_edit(a, s, now)
        out.append(
            StudentAssignment(
                **{
                    k: getattr(a, k)
                    for k in (
                        "id",
                        "subject_id",
                        "title",
                        "instructions",
                        "issued_on",
                        "due_at",
                        "max_marks",
                        "allow_late",
                        "late_until",
                        "accepts_text",
                        "accepts_files",
                        "max_files",
                        "status",
                    )
                },
                subject_name=subjects[a.subject_id],
                section_label=infos[a.section_id].label,
                teacher_name=teachers.get(a.created_by_user_id),
                overdue=status in ("not_started", "draft") and now > a.due_at,
                files=[file_out(f) for f in attached[a.id]],
                work=StudentWork(
                    status=status,
                    is_late=s.is_late if s else False,
                    attempt=s.attempt if s else 0,
                    submitted_at=s.submitted_at if s else None,
                    marks=s.marks if s and released else None,
                    feedback=feedback if show_feedback else None,
                    reviewed_at=s.reviewed_at if s and (released or feedback) else None,
                    body=None if guardian else (s.body if s else ""),
                    files=[file_out(f) for f in own_files.get(s.id, [])] if s else [],
                    can_edit=editable,
                    can_submit=editable,
                    can_withdraw=(
                        not guardian
                        and s is not None
                        and s.status == "submitted"
                        and a.status == "published"
                        and now <= a.due_at
                    ),
                ),
            )
        )
    return out


async def _list_for(
    db: AsyncSession,
    p: Principal,
    student_id: uuid.UUID,
    *,
    guardian: bool,
    subject_id: uuid.UUID | None,
    due: Literal["upcoming", "past"] | None,
) -> list[StudentAssignment]:
    stmt = _visible_stmt(student_id, await ops.school_today(db, p.school_id))
    if subject_id:
        stmt = stmt.where(Assignment.subject_id == subject_id)
    now = datetime.now(UTC)
    if due == "upcoming":
        stmt = stmt.where(Assignment.due_at >= now)
    elif due == "past":
        stmt = stmt.where(Assignment.due_at < now)
    rows = list((await db.execute(stmt.limit(200))).scalars())
    return await student_assignments(db, p, student_id, rows, guardian=guardian)


@router.get("/me/assignments", response_model=list[StudentAssignment])
async def my_assignments(
    subject_id: uuid.UUID | None = None,
    due: Literal["upcoming", "past"] | None = None,
    principal: Principal = Depends(require(SUBMIT)),
) -> list[StudentAssignment]:
    async with tenant(principal) as db:
        me = await ops.own_student(db, principal)
        return await _list_for(db, principal, me.id, guardian=False, subject_id=subject_id, due=due)


@router.get("/me/children/{student_id}/assignments", response_model=list[StudentAssignment])
async def child_assignments(
    student_id: uuid.UUID,
    subject_id: uuid.UUID | None = None,
    due: Literal["upcoming", "past"] | None = None,
    principal: Principal = Depends(require(CHILDREN)),
) -> list[StudentAssignment]:
    async with tenant(principal) as db:
        child = await ops.require_linked_student(db, principal, student_id)
        return await _list_for(
            db, principal, child.id, guardian=True, subject_id=subject_id, due=due
        )


async def _mine(
    db: AsyncSession, p: Principal, assignment_id: uuid.UUID
) -> tuple[Student, Assignment]:
    me = await ops.own_student(db, p)
    a = await _visible(db, p, me.id, assignment_id)
    if a is None:
        raise NotFoundError("That assignment doesn't exist.")
    return me, a


@router.get("/me/assignments/{assignment_id}", response_model=StudentAssignment)
async def my_assignment(
    assignment_id: uuid.UUID, principal: Principal = Depends(require(SUBMIT))
) -> StudentAssignment:
    async with tenant(principal) as db:
        me, a = await _mine(db, principal, assignment_id)
        return (await student_assignments(db, principal, me.id, [a], guardian=False))[0]


async def _editable(
    db: AsyncSession, p: Principal, assignment_id: uuid.UUID
) -> tuple[Student, Assignment, Submission]:
    """The caller's own submission, locked, if it may be changed right now."""
    me, a = await _mine(db, p, assignment_id)
    # Shares the assignment row with the teacher's "close", so neither misses the other.
    await db.refresh(a, with_for_update={"read": True})
    await db.execute(
        insert(Submission)
        .values(id=uuid.uuid4(), school_id=p.school_id, assignment_id=a.id, student_id=me.id)
        .on_conflict_do_nothing()
    )
    s = (
        await db.execute(
            select(Submission)
            .where(Submission.assignment_id == a.id, Submission.student_id == me.id)
            .with_for_update()
        )
    ).scalar_one()
    if not _can_edit(a, s, datetime.now(UTC)):
        if s.status in ("submitted", "reviewed"):
            raise AppError("already_submitted", "You've already handed this in.", 409)
        raise AppError("submissions_closed", "This assignment no longer accepts work.", 409)
    return me, a, s


@router.put("/me/assignments/{assignment_id}/submission", response_model=StudentAssignment)
async def save_submission(
    assignment_id: uuid.UUID, body: SubmissionSave, principal: Principal = Depends(require(SUBMIT))
) -> StudentAssignment:
    """Saves a draft. Nobody else sees it until it's handed in."""
    async with tenant(principal) as db:
        me, a, s = await _editable(db, principal, assignment_id)
        if body.body and not a.accepts_text:
            raise AppError("text_not_accepted", "Attach a file for this assignment.", 422)
        s.body = body.body
        await db.flush()
        return (await student_assignments(db, principal, me.id, [a], guardian=False))[0]


@router.post(
    "/me/assignments/{assignment_id}/files", response_model=StudentAssignment, status_code=201
)
async def add_submission_file(
    assignment_id: uuid.UUID, body: FileUpload, principal: Principal = Depends(require(SUBMIT))
) -> StudentAssignment:
    async with tenant(principal) as db:
        me, a, s = await _editable(db, principal, assignment_id)
        if not a.accepts_files:
            raise AppError("files_not_accepted", "This assignment needs a written answer.", 422)
        checked = await _checked(db, principal, body)
        await _store(db, principal, checked, limit=a.max_files, submission_id=s.id)
        return (await student_assignments(db, principal, me.id, [a], guardian=False))[0]


@router.delete("/me/assignments/{assignment_id}/files/{file_id}", response_model=StudentAssignment)
async def remove_submission_file(
    assignment_id: uuid.UUID, file_id: uuid.UUID, principal: Principal = Depends(require(SUBMIT))
) -> StudentAssignment:
    async with tenant(principal) as db:
        me, a, s = await _editable(db, principal, assignment_id)
        f = await db.get(AcademicFile, file_id)
        if f is None or f.submission_id != s.id:
            raise NotFoundError("That file doesn't exist.")
        await db.delete(f)
        await db.flush()
        audit(principal, db, "academic_file.removed", "academic_file", f.id)
        return (await student_assignments(db, principal, me.id, [a], guardian=False))[0]


@router.post("/me/assignments/{assignment_id}/submit", response_model=StudentAssignment)
async def submit_work(
    assignment_id: uuid.UUID, principal: Principal = Depends(require(SUBMIT))
) -> StudentAssignment:
    async with tenant(principal) as db:
        me, a, s = await _editable(db, principal, assignment_id)
        attached = (await _files(db, AcademicFile.submission_id, [s.id]))[s.id]
        if not s.body.strip() and not attached:
            raise AppError("nothing_to_submit", "Write an answer or attach a file first.", 422)
        now = datetime.now(UTC)
        if s.submitted_at is None:
            s.is_late = now > a.due_at
        else:
            s.attempt += 1
            # Taken back before the deadline and handed in after it: that is late. Changes the
            # teacher asked for are not.
            if s.status == "draft" and s.reviewed_at is None:
                s.is_late = now > a.due_at
        s.status, s.submitted_at = "submitted", now
        s.marks = s.released_at = None
        db.add(
            SubmissionEvent(
                school_id=principal.school_id,
                submission_id=s.id,
                event="submitted",
                attempt=s.attempt,
                body=s.body,
                files=[
                    {"name": f.file_name, "bytes": f.byte_size, "sha256": f.sha256}
                    for f in attached
                ],
                actor_user_id=principal.user_id,
            )
        )
        await db.flush()
        audit(
            principal,
            db,
            "submission.submitted",
            "submission",
            s.id,
            attempt=s.attempt,
            late=s.is_late,
        )
        return (await student_assignments(db, principal, me.id, [a], guardian=False))[0]


@router.post("/me/assignments/{assignment_id}/withdraw", response_model=StudentAssignment)
async def withdraw_work(
    assignment_id: uuid.UUID, principal: Principal = Depends(require(SUBMIT))
) -> StudentAssignment:
    """Takes work back to change it, until the deadline. It must be handed in again."""
    async with tenant(principal) as db:
        me, a = await _mine(db, principal, assignment_id)
        s = (
            await db.execute(
                select(Submission)
                .where(Submission.assignment_id == a.id, Submission.student_id == me.id)
                .with_for_update()
            )
        ).scalar_one_or_none()
        now = datetime.now(UTC)
        if s is None or s.status != "submitted" or a.status != "published" or now > a.due_at:
            raise AppError("cannot_withdraw", "This work can't be changed any more.", 409)
        s.status = "draft"
        await db.flush()
        audit(principal, db, "submission.withdrawn", "submission", s.id, attempt=s.attempt)
        return (await student_assignments(db, principal, me.id, [a], guardian=False))[0]
