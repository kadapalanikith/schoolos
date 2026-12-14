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
    yield
    from app.core.redis import close_redis
    from app.db.session import dispose_engine

    await close_redis()
    await dispose_engine()
