import pytest
from fastapi import APIRouter
from httpx import ASGITransport, AsyncClient
from pydantic import BaseModel

from app.core.config import Settings
from app.core.errors import NotFoundError


async def test_liveness(client: AsyncClient) -> None:
    r = await client.get("/api/v1/health/live")
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ok"
    assert body["environment"] == "test"


async def test_request_id_and_security_headers(client: AsyncClient) -> None:
    r = await client.get("/api/v1/health/live", headers={"X-Request-ID": "abc12345-test"})
    assert r.headers["x-request-id"] == "abc12345-test"
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["content-security-policy"] == "default-src 'none'; frame-ancestors 'none'"


async def test_unsafe_request_id_is_replaced(client: AsyncClient) -> None:
    r = await client.get("/api/v1/health/live", headers={"X-Request-ID": "<script>"})
    assert r.headers["x-request-id"] != "<script>"


async def test_unknown_route_uses_error_envelope(client: AsyncClient) -> None:
    r = await client.get("/api/v1/does-not-exist")
    assert r.status_code == 404
    err = r.json()["error"]
    assert err["code"] == "not_found"
    assert err["request_id"] == r.headers["x-request-id"]


def _app_with_test_routes() -> AsyncClient:
    from app.main import create_app

    app = create_app()
    router = APIRouter()

    class Body(BaseModel):
        phone: str
        age: int

    @router.post("/t/validate")
    async def validate(body: Body) -> dict[str, str]:
        return {"ok": "yes"}

    @router.get("/t/missing")
    async def missing() -> None:
        raise NotFoundError("Student not found.")

    @router.get("/t/boom")
    async def boom() -> None:
        raise RuntimeError("secret internal detail")

    app.include_router(router)
    return AsyncClient(
        transport=ASGITransport(app=app, raise_app_exceptions=False), base_url="http://test"
    )


async def test_validation_errors_do_not_echo_input() -> None:
    async with _app_with_test_routes() as c:
        r = await c.post("/t/validate", json={"phone": "9876543210", "age": "not-a-number"})
    assert r.status_code == 422
    assert r.json()["error"]["code"] == "validation_error"
    assert "9876543210" not in r.text
    assert "not-a-number" not in r.text


async def test_app_errors_and_unhandled_errors() -> None:
    async with _app_with_test_routes() as c:
        missing = await c.get("/t/missing")
        boom = await c.get("/t/boom")
    assert missing.json()["error"] == {
        "code": "not_found",
        "message": "Student not found.",
        "request_id": missing.headers["x-request-id"],
    }
    assert boom.status_code == 500
    assert boom.json()["error"]["code"] == "internal_error"
    assert "secret internal detail" not in boom.text


def test_production_rejects_dev_credentials() -> None:
    with pytest.raises(ValueError, match="Development database credentials"):
        Settings(
            environment="production",
            database_url="postgresql+asyncpg://u:pw_dev@db:5432/x",  # type: ignore[arg-type]
        )


def test_production_rejects_wildcard_cors() -> None:
    with pytest.raises(ValueError, match="Wildcard CORS"):
        Settings(
            environment="production",
            database_url="postgresql+asyncpg://u:strong@db:5432/x",  # type: ignore[arg-type]
            migration_database_url="postgresql+asyncpg://o:strong@db:5432/x",  # type: ignore[arg-type]
            cors_origins=["*"],
            _env_file=None,  # type: ignore[call-arg]
        )
