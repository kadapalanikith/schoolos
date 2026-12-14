"""Proves PostgreSQL RLS isolates tenants. Requires a migrated database reachable via
SCHOOLOS_DATABASE_URL (app role) and SCHOOLOS_MIGRATION_DATABASE_URL (owner role).
Skipped — and reported as skipped — when PostgreSQL is unavailable."""

import os
import uuid
from collections.abc import AsyncIterator

import pytest
from sqlalchemy import text
from sqlalchemy.exc import DBAPIError
from sqlalchemy.ext.asyncio import AsyncEngine, async_sessionmaker, create_async_engine

from app.db.session import set_tenant, tenant_session

pytestmark = pytest.mark.db

APP_URL = os.environ.get("SCHOOLOS_DATABASE_URL")
OWNER_URL = os.environ.get("SCHOOLOS_MIGRATION_DATABASE_URL")


@pytest.fixture(scope="module")
async def engines() -> AsyncIterator[tuple[AsyncEngine, AsyncEngine]]:
    if not APP_URL or not OWNER_URL:
        pytest.skip(
            "PostgreSQL not configured (SCHOOLOS_DATABASE_URL / SCHOOLOS_MIGRATION_DATABASE_URL)"
        )
    app_engine, owner_engine = create_async_engine(APP_URL), create_async_engine(OWNER_URL)
    try:
        async with owner_engine.connect() as c:
            await c.execute(text("SELECT 1"))
    except Exception as exc:
        pytest.skip(f"PostgreSQL unreachable: {type(exc).__name__}")
    yield app_engine, owner_engine
    await app_engine.dispose()
    await owner_engine.dispose()


@pytest.fixture(scope="module")
async def two_schools(
    engines: tuple[AsyncEngine, AsyncEngine],
) -> AsyncIterator[tuple[uuid.UUID, uuid.UUID]]:
    _, owner = engines
    a, b = uuid.uuid4(), uuid.uuid4()
    async with owner.begin() as c:
        # The owner is also subject to FORCE RLS, so it seeds each school in its own context.
        for sid in (a, b):
            await c.execute(
                text("SELECT set_config('app.current_school_id', :s, true)"), {"s": str(sid)}
            )
            await c.execute(
                text(
                    "INSERT INTO schools (id, slug, name, status) VALUES (:id, :slug, :name, 'active')"
                ),
                {"id": sid, "slug": f"t-{sid.hex[:12]}", "name": f"Test {sid.hex[:6]}"},
            )
            await c.execute(
                text(
                    "INSERT INTO audit_events (school_id, action, entity_type) VALUES (:s, 'test.seed', 'school')"
                ),
                {"s": sid},
            )
    yield a, b
    async with owner.begin() as c:
        await c.execute(text("ALTER TABLE audit_events NO FORCE ROW LEVEL SECURITY"))
        await c.execute(text("ALTER TABLE schools NO FORCE ROW LEVEL SECURITY"))
        await c.execute(
            text("DELETE FROM audit_events WHERE school_id = ANY(:ids)"), {"ids": [a, b]}
        )
        await c.execute(text("DELETE FROM schools WHERE id = ANY(:ids)"), {"ids": [a, b]})
        await c.execute(text("ALTER TABLE audit_events FORCE ROW LEVEL SECURITY"))
        await c.execute(text("ALTER TABLE schools FORCE ROW LEVEL SECURITY"))


async def test_no_tenant_context_sees_nothing(engines, two_schools) -> None:
    app_engine, _ = engines
    async with app_engine.connect() as c:
        assert (await c.execute(text("SELECT count(*) FROM schools"))).scalar_one() == 0
        assert (await c.execute(text("SELECT count(*) FROM audit_events"))).scalar_one() == 0


async def test_tenant_sees_only_own_rows(engines, two_schools) -> None:
    app_engine, _ = engines
    a, _ = two_schools
    maker = async_sessionmaker(app_engine)
    async with tenant_session(a, maker) as s:
        schools = (await s.execute(text("SELECT id FROM schools"))).scalars().all()
        events = (await s.execute(text("SELECT school_id FROM audit_events"))).scalars().all()
    assert schools == [a]
    assert events and all(e == a for e in events)


async def test_cannot_write_into_another_tenant(engines, two_schools) -> None:
    app_engine, _ = engines
    a, b = two_schools
    maker = async_sessionmaker(app_engine)
    with pytest.raises(DBAPIError, match="row-level security"):
        async with tenant_session(a, maker) as s:
            await s.execute(
                text(
                    "INSERT INTO audit_events (school_id, action, entity_type) VALUES (:b, 'x', 'y')"
                ),
                {"b": b},
            )


async def test_audit_events_are_append_only(engines, two_schools) -> None:
    app_engine, _ = engines
    a, _ = two_schools
    maker = async_sessionmaker(app_engine)
    with pytest.raises(DBAPIError, match="permission denied"):
        async with tenant_session(a, maker) as s:
            await s.execute(text("DELETE FROM audit_events"))


async def test_tenant_context_does_not_leak_across_transactions(engines, two_schools) -> None:
    app_engine, _ = engines
    a, _ = two_schools
    async with app_engine.connect() as c:
        async with c.begin():
            await c.execute(
                text("SELECT set_config('app.current_school_id', :s, true)"), {"s": str(a)}
            )
            assert (await c.execute(text("SELECT count(*) FROM schools"))).scalar_one() == 1
        # Same pooled connection, new transaction: context must be gone.
        assert (await c.execute(text("SELECT count(*) FROM schools"))).scalar_one() == 0


async def test_set_tenant_rejects_untrusted_strings() -> None:
    with pytest.raises(TypeError):
        await set_tenant(None, "not-a-uuid")  # type: ignore[arg-type]
