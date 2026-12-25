import asyncio
import logging
import time
from typing import Any

from fastapi import APIRouter, Depends, Header, Response, status
from sqlalchemy import text

from app import __version__
from app.auth.principal import Principal, Unauthenticated, get_principal_optional
from app.core.config import get_settings
from app.core.errors import ForbiddenError
from app.core.observability import metrics
from app.core.redis import get_redis
from app.core.security import constant_time_equals
from app.db.session import get_engine, scoped_session
from app.schemas.health import Check, HealthResponse, ReadinessResponse
from app.services.malware import get_malware_scanner
from app.services.storage import get_storage_backend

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
        t0 = time.perf_counter()
        async with asyncio.timeout(3), get_engine().connect() as conn:
            await conn.execute(text("SELECT 1"))
        ms = round((time.perf_counter() - t0) * 1000, 1)
        return Check(ok=True, detail=f"{ms}ms")
    except Exception as exc:
        log.warning("readiness_db_failed", extra={"ctx": {"error": type(exc).__name__}})
        return Check(ok=False, detail="database unreachable")


async def _check_redis() -> Check:
    try:
        t0 = time.perf_counter()
        async with asyncio.timeout(3):
            await get_redis().ping()
        ms = round((time.perf_counter() - t0) * 1000, 1)
        return Check(ok=True, detail=f"{ms}ms")
    except Exception as exc:
        log.warning("readiness_redis_failed", extra={"ctx": {"error": type(exc).__name__}})
        return Check(ok=False, detail="redis unreachable")


async def _check_storage() -> Check:
    try:
        ok, detail = await get_storage_backend().health_check()
        return Check(ok=ok, detail=detail)
    except Exception as exc:
        return Check(ok=False, detail=f"storage error: {type(exc).__name__}")


async def _check_malware() -> Check:
    try:
        ok, detail = await get_malware_scanner().health_check()
        return Check(ok=ok, detail=detail)
    except Exception as exc:
        return Check(ok=False, detail=f"scanner error: {type(exc).__name__}")


@router.get("/ready", response_model=ReadinessResponse)
async def ready(response: Response) -> ReadinessResponse:
    """Dependencies reachable. Returns 503 when degraded (for load-balancer readiness)."""
    db, cache, storage = await asyncio.gather(_check_db(), _check_redis(), _check_storage())
    healthy = db.ok and cache.ok and storage.ok
    if not healthy:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return ReadinessResponse(
        status="ok" if healthy else "degraded",
        checks={"database": db, "redis": cache, "storage": storage},
        **_base(),
    )


@router.get("/detailed")
async def detailed_health(
    principal: Principal | None = Depends(get_principal_optional),
) -> dict[str, Any]:
    """Operational dependency & provider status for platform/school administrators."""
    if principal is None:
        raise Unauthenticated
    if not ({"platform.audit.read", "school.settings.manage"} & principal.permissions):
        raise ForbiddenError("Administrator access required.")

    s = get_settings()
    db_chk, redis_chk, storage_chk, scanner_chk = await asyncio.gather(
        _check_db(), _check_redis(), _check_storage(), _check_malware()
    )

    outbox_stats: dict[str, int] = {"queued": 0, "running": 0, "failed": 0}
    try:
        async with scoped_session(scope="platform") as db:
            rows = (
                await db.execute(
                    text("SELECT status, count(*) FROM background_jobs GROUP BY status")
                )
            ).all()
            for st, cnt in rows:
                if st in outbox_stats:
                    outbox_stats[st] = int(cnt)
    except Exception:
        outbox_stats["error"] = 1

    return {
        **_base(),
        "status": "ok" if (db_chk.ok and redis_chk.ok and storage_chk.ok) else "degraded",
        "checks": {
            "database": db_chk.model_dump(),
            "redis": redis_chk.model_dump(),
            "storage": storage_chk.model_dump(),
            "malware_scanner": scanner_chk.model_dump(),
        },
        "outbox": outbox_stats,
        "providers": {
            "sms": s.sms_provider,
            "email": s.email_provider,
            "whatsapp": s.whatsapp_provider,
            "payments_live_enabled": s.payments_live_enabled,
        },
        "http_metrics": metrics.snapshot(),
    }


@router.get("/metrics")
async def prometheus_metrics(
    x_metrics_token: str | None = Header(default=None),
    principal: Principal | None = Depends(get_principal_optional),
) -> Response:
    """Prometheus-compatible metrics endpoint gated by platform role or `SCHOOLOS_METRICS_TOKEN`."""
    s = get_settings()
    token_ok = bool(
        x_metrics_token
        and s.metrics_token
        and constant_time_equals(x_metrics_token, s.metrics_token.get_secret_value())
    )
    role_ok = bool(principal and "platform.audit.read" in principal.permissions)
    if not (token_ok or role_ok):
        if principal is None:
            raise Unauthenticated
        raise ForbiddenError("Metrics access requires platform authorization.")
    return Response(
        content=metrics.render_prometheus(),
        media_type="text/plain; version=0.0.4; charset=utf-8",
    )
