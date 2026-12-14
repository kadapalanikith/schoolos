import os

import pytest
from httpx import ASGITransport, AsyncClient

os.environ.setdefault("SCHOOLOS_ENVIRONMENT", "test")


@pytest.fixture
async def client() -> AsyncClient:
    from app.main import create_app

    async with AsyncClient(transport=ASGITransport(app=create_app()), base_url="http://test") as c:
        yield c
