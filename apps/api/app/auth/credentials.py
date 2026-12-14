"""Access to `user_credentials` (password hash, TOTP). Only call these inside an identity
or platform database scope: PostgreSQL RLS hides the table from every tenant transaction."""

import uuid

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import UserCredential


async def get(
    db: AsyncSession, user_id: uuid.UUID, *, for_update: bool = False
) -> UserCredential | None:
    stmt = select(UserCredential).where(UserCredential.user_id == user_id)
    if for_update:
        stmt = stmt.with_for_update()
    return (await db.execute(stmt)).scalar_one_or_none()


async def for_write(db: AsyncSession, user_id: uuid.UUID) -> UserCredential:
    """The user's credential row, created if missing, locked for this transaction."""
    await db.execute(
        insert(UserCredential)
        .values(user_id=user_id)
        .on_conflict_do_nothing(index_elements=["user_id"])
    )
    row = await get(db, user_id, for_update=True)
    assert row is not None
    return row


async def has_password(db: AsyncSession, user_id: uuid.UUID) -> bool:
    row = await get(db, user_id)
    return row is not None and row.password_hash is not None


async def mfa_enabled(db: AsyncSession, user_id: uuid.UUID) -> bool:
    row = await get(db, user_id)
    return row is not None and row.totp_enabled_at is not None
