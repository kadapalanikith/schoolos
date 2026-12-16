"""Background jobs on PostgreSQL (TD-046): a transactional outbox plus a small worker.

- `enqueue` writes the job in the caller's transaction, so a notice exists exactly when the
  change it announces was committed. A unique key per school makes it idempotent.
- The worker claims due jobs with SKIP LOCKED (any number of workers can run), does each one
  in its own tenant transaction, and marks it done in that same transaction, so a crash
  repeats the work or keeps it, never half of it.
- Failures are retried with growing delays and then stay visible as `failed` to the school's
  admins. Only the error's type is stored or logged: messages can contain personal data.

Run `python -m app.cli run-worker` next to the API.
"""

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import or_, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import scoped_session
from app.models import BackgroundJob

log = logging.getLogger("schoolos.jobs")

Handler = Callable[[AsyncSession, uuid.UUID, dict[str, Any]], Awaitable[None]]
HANDLERS: dict[str, Handler] = {}

LEASE = timedelta(minutes=5)
BACKOFF_MINUTES = (1, 5, 15, 60, 240)
BATCH = 20


def handler(kind: str) -> Callable[[Handler], Handler]:
    def register(fn: Handler) -> Handler:
        HANDLERS[kind] = fn
        return fn

    return register


async def enqueue(
    db: AsyncSession,
    school_id: uuid.UUID,
    kind: str,
    payload: dict[str, Any],
    *,
    key: str,
    run_at: datetime | None = None,
) -> None:
    await db.execute(
        insert(BackgroundJob)
        .values(
            id=uuid.uuid4(),
            school_id=school_id,
            kind=kind,
            payload=payload,
            dedupe_key=key,
            run_at=run_at or datetime.now(UTC),
        )
        .on_conflict_do_nothing()
    )


def _due(now: datetime) -> Any:
    return or_(
        (BackgroundJob.status == "queued") & (BackgroundJob.run_at <= now),
        # A worker that died mid-job: its lease runs out and the job is taken again.
        (BackgroundJob.status == "running") & (BackgroundJob.locked_until < now),
    )


async def _claim(school_id: uuid.UUID) -> list[uuid.UUID]:
    now = datetime.now(UTC)
    async with scoped_session(school_id=school_id) as db:
        jobs = list(
            (
                await db.execute(
                    select(BackgroundJob)
                    .where(_due(now), BackgroundJob.school_id == school_id)
                    .order_by(BackgroundJob.run_at)
                    .limit(BATCH)
                    .with_for_update(skip_locked=True)
                )
            ).scalars()
        )
        for j in jobs:
            j.status, j.locked_until, j.attempts = "running", now + LEASE, j.attempts + 1
        return [j.id for j in jobs]


async def _run(school_id: uuid.UUID, job_id: uuid.UUID) -> bool:
    try:
        async with scoped_session(school_id=school_id) as db:
            job = (
                await db.execute(
                    select(BackgroundJob)
                    .where(BackgroundJob.id == job_id, BackgroundJob.status == "running")
                    .with_for_update(skip_locked=True)
                )
            ).scalar_one_or_none()
            if job is None:
                return False
            await HANDLERS[job.kind](db, school_id, job.payload)
            job.status, job.finished_at = "done", datetime.now(UTC)
            job.locked_until = job.last_error = None
        return True
    except Exception as exc:
        await _failed(school_id, job_id, exc)
        return False


async def _failed(school_id: uuid.UUID, job_id: uuid.UUID, exc: Exception) -> None:
    async with scoped_session(school_id=school_id) as db:
        job = await db.get(BackgroundJob, job_id, with_for_update=True)
        if job is None or job.status != "running":
            return
        now = datetime.now(UTC)
        job.last_error, job.locked_until = type(exc).__name__[:200], None
        if job.attempts >= job.max_attempts:
            job.status, job.finished_at = "failed", now
        else:
            job.status = "queued"
            delay = BACKOFF_MINUTES[min(job.attempts, len(BACKOFF_MINUTES)) - 1]
            job.run_at = now + timedelta(minutes=delay)
        log.error(
            "job_failed",
            extra={
                "ctx": {
                    "job_id": str(job_id),
                    "kind": job.kind,
                    "attempt": job.attempts,
                    "final": job.status == "failed",
                    "error": type(exc).__name__,
                }
            },
        )


async def run_due_jobs(school_id: uuid.UUID | None = None) -> int:
    """Runs everything that is due (for one school, or all). Returns how many succeeded."""
    if school_id is not None:
        schools = [school_id]
    else:
        async with scoped_session(scope="platform") as db:
            schools = list(
                (
                    await db.execute(
                        select(BackgroundJob.school_id).where(_due(datetime.now(UTC))).distinct()
                    )
                ).scalars()
            )
    done = 0
    for school in schools:
        while ids := await _claim(school):
            for job_id in ids:
                done += await _run(school, job_id)
    return done


async def run_worker(poll_seconds: float = 5.0) -> None:
    log.info("worker_started")
    while True:
        try:
            await run_due_jobs()
        except Exception as exc:  # the database was away: keep trying, say so
            log.error("worker_poll_failed", extra={"ctx": {"error": type(exc).__name__}})
        await asyncio.sleep(poll_seconds)
