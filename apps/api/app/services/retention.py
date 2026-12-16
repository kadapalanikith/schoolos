"""Erasing personal data that has outlived its purpose.

Only data that is certainly disposable is handled here: an uncommitted import preview is a
full second copy of children's details, and an attendance check-in IP address is only useful
while a disputed scan can still be looked into. How long the school record itself (students,
attendance, audit) must be kept is a decision for each school and its legal adviser, so it is
deliberately not automated: see docs/compliance/INDIA_DATA_PRIVACY_READINESS.md."""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any, cast

from sqlalchemy import CursorResult, delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.db.session import scoped_session
from app.models import AttendanceRecord, BackgroundJob, ImportBatch, Notification, School
from app.services.audit import Actor, record_platform

# Not shorter: rule 8(3) of the DPDP Rules, 2025 requires logs and associated traffic data to be
# kept for at least one year (in force from 13 May 2027).
CHECK_IN_IP_DAYS = 400
# Notices only point to things that stay available elsewhere; finished jobs have no use at all.
NOTICE_DAYS = 180
FINISHED_JOB_DAYS = 30


def _count(result: Any) -> int:
    return int(cast(CursorResult[Any], result).rowcount)


async def erase_expired_previews(db: AsyncSession) -> int:
    """`db` is a tenant transaction: only this school's previews are touched."""
    result = await db.execute(
        update(ImportBatch)
        .where(ImportBatch.status == "previewed", ImportBatch.expires_at < datetime.now(UTC))
        .values(status="discarded", rows=None, errors=[])
    )
    return _count(result)


async def purge_expired() -> dict[str, int]:
    """Every school, each in its own tenant transaction (row-level security stays on)."""
    async with scoped_session(scope="platform") as db:
        schools: list[uuid.UUID] = list((await db.execute(select(School.id))).scalars())
    totals = {"import_previews": 0, "check_in_addresses": 0, "notices": 0, "finished_jobs": 0}
    cutoff = datetime.now(UTC) - timedelta(days=CHECK_IN_IP_DAYS)
    for school_id in schools:
        async with scoped_session(school_id=school_id) as db:
            totals["import_previews"] += await erase_expired_previews(db)
            totals["check_in_addresses"] += _count(
                await db.execute(
                    update(AttendanceRecord)
                    .where(
                        AttendanceRecord.check_in_ip.is_not(None),
                        AttendanceRecord.marked_at < cutoff,
                    )
                    .values(check_in_ip=None)
                )
            )
            now = datetime.now(UTC)
            totals["notices"] += _count(
                await db.execute(
                    delete(Notification).where(
                        Notification.created_at < now - timedelta(days=NOTICE_DAYS)
                    )
                )
            )
            totals["finished_jobs"] += _count(
                await db.execute(
                    delete(BackgroundJob).where(
                        BackgroundJob.status == "done",
                        BackgroundJob.finished_at < now - timedelta(days=FINISHED_JOB_DAYS),
                    )
                )
            )
    async with scoped_session(scope="platform") as db:
        record_platform(
            db,
            actor=Actor(user_id=None),
            action="retention.purged",
            entity_type="platform",
            metadata=dict(totals),
        )
    return totals
