import asyncio
import logging

from fastapi import APIRouter, Response, status
from redis.asyncio import Redis
from sqlalchemy import text

from app import __version__
from app.core.config import get_settings
from app.db.session import get_engine
from app.schemas.health import Check, HealthResponse, ReadinessResponse

router = APIRouter(prefix="/health", tags=["health"])
log = logging.getLogger("schoolos.health")


def _base() -> dict[str, str]:
    s = get_settings()
    return {"service": s.service_name, "version": __version__, "environment": s.environment}


@router.get("/live", response_model=HealthResponse)
async def live() -> HealthResponse:
    """Process is up. Never touches dependencies (safe for container liveness probes)."""
    return HealthResponse(status="ok", **_base())


async def _check_db() -> Check:
    try:
        async with asyncio.timeout(3), get_engine().connect() as conn:
            await conn.execute(text("SELECT 1"))
        return Check(ok=True)
    except Exception as exc:
        log.warning("readiness_db_failed", extra={"ctx": {"error": type(exc).__name__}})
        return Check(ok=False, detail="database unreachable")


async def _check_redis() -> Check:
    client: Redis = Redis.from_url(str(get_settings().redis_url))
    try:
        async with asyncio.timeout(3):
            await client.ping()
        return Check(ok=True)
    except Exception as exc:
        log.warning("readiness_redis_failed", extra={"ctx": {"error": type(exc).__name__}})
        return Check(ok=False, detail="redis unreachable")
    finally:
        await client.aclose()


@router.get("/ready", response_model=ReadinessResponse)
async def ready(response: Response) -> ReadinessResponse:
    """Dependencies reachable. Returns 503 when degraded (for load-balancer readiness)."""
    db, cache = await asyncio.gather(_check_db(), _check_redis())
    healthy = db.ok and cache.ok
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(
        status="ok" if healthy else "degraded",
        checks={"database": db, "redis": cache},
        **_base(),
    )
