import os

# Test configuration. Real PostgreSQL and Redis are required for the integration suites;
# the URLs come from the environment (CI service containers or local docker compose).
os.environ.setdefault("SCHOOLOS_ENVIRONMENT", "test")
os.environ.setdefault("SCHOOLOS_REDIS_URL", "redis://localhost:6389/15")
os.environ.setdefault("SCHOOLOS_SECRET_KEY", "test-secret-key-for-automated-tests-only-0123456789")
os.environ.setdefault("SCHOOLOS_WEB_APP_URL", "https://app.test")

from collections.abc import AsyncIterator

import pytest
from httpx import ASGITransport, AsyncClient


@pytest.fixture
async def client() -> AsyncIterator[AsyncClient]:
    from app.main import create_app

    async with AsyncClient(transport=ASGITransport(app=create_app()), base_url="http://test") as c:
        yield c


@pytest.fixture(scope="session")
def app():  # type: ignore[no-untyped-def]
    from app.main import create_app

    return create_app()


@pytest.fixture(scope="session", autouse=True)
async def _close_shared_resources() -> AsyncIterator[None]:
    # The SMS spend guard's global counters persist in Redis; start each run with a fresh
    # budget so repeated local runs don't trip it.
    from app.core import ratelimit
    from app.integrations.sms.guard import BUDGET_IDENTITY

    for name in ("sms_budget_hour", "sms_budget_day"):
        await ratelimit.clear(name, BUDGET_IDENTITY)
    yield
    from app.core.redis import close_redis
    from app.db.session import dispose_engine

    await close_redis()
    await dispose_engine()
