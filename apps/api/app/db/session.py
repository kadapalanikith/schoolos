"""Async engine/session and tenant context.

Tenant isolation is enforced in two layers:
1. Application: every query for tenant data runs inside `tenant_session(school_id)`,
   where school_id comes from the authenticated membership (P1), never the client.
2. Database: RLS policies compare each row's school_id to the transaction-local
   setting `app.current_school_id`. With no setting, tenant tables return nothing.
"""

import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from app.core.config import Settings, get_settings

_engine: AsyncEngine | None = None
_sessionmaker: async_sessionmaker[AsyncSession] | None = None


def create_engine(settings: Settings) -> AsyncEngine:
    return create_async_engine(
        str(settings.database_url),
        pool_size=settings.db_pool_size,
        pool_pre_ping=True,
        connect_args={
            "server_settings": {"statement_timeout": str(settings.db_statement_timeout_ms)}
        },
    )


def get_engine() -> AsyncEngine:
    global _engine, _sessionmaker
    if _engine is None:
        _engine = create_engine(get_settings())
        _sessionmaker = async_sessionmaker(_engine, expire_on_commit=False)
    return _engine


def get_sessionmaker() -> async_sessionmaker[AsyncSession]:
    get_engine()
    assert _sessionmaker is not None
    return _sessionmaker


async def dispose_engine() -> None:
    global _engine, _sessionmaker
    if _engine is not None:
        await _engine.dispose()
    _engine, _sessionmaker = None, None


async def set_tenant(session: AsyncSession, school_id: uuid.UUID) -> None:
    """Bind the current transaction to one school. `is_local=true` scopes it to the
    transaction, so pooled connections never leak tenant context."""
    if not isinstance(school_id, uuid.UUID):
        raise TypeError("school_id must be a UUID resolved server-side")
    await session.execute(
        text("SELECT set_config('app.current_school_id', :sid, true)"), {"sid": str(school_id)}
    )


@asynccontextmanager
async def tenant_session(
    school_id: uuid.UUID, maker: async_sessionmaker[AsyncSession] | None = None
) -> AsyncIterator[AsyncSession]:
    async with (maker or get_sessionmaker())() as session, session.begin():
        await set_tenant(session, school_id)
        yield session
