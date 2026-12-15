"""Centralised error handling. Every error response uses one envelope:

{"error": {"code": str, "message": str, "request_id": str | null, "details": any}}
"""

import logging
from typing import Any

from fastapi import FastAPI, Request, status
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from sqlalchemy.exc import DBAPIError
from starlette.exceptions import HTTPException as StarletteHTTPException

from app.core.logging import request_id_var

log = logging.getLogger("schoolos.errors")


class AppError(Exception):
    """Raise for expected, user-presentable failures."""

    def __init__(
        self, code: str, message: str, status_code: int = 400, details: Any = None
    ) -> None:
        super().__init__(message)
        self.code = code
        self.message = message
        self.status_code = status_code
        self.details = details


class NotFoundError(AppError):
    def __init__(self, message: str = "Not found.") -> None:
        super().__init__("not_found", message, status.HTTP_404_NOT_FOUND)


class ForbiddenError(AppError):
    def __init__(self, message: str = "You do not have access to this resource.") -> None:
        super().__init__("forbidden", message, status.HTTP_403_FORBIDDEN)


def _envelope(status_code: int, code: str, message: str, details: Any = None) -> JSONResponse:
    body: dict[str, Any] = {
        "error": {"code": code, "message": message, "request_id": request_id_var.get()}
    }
    if details is not None:
        body["error"]["details"] = details
    return JSONResponse(status_code=status_code, content=body)


# PostgreSQL "data exception" states a malformed value can cause: not-a-character (NUL bytes),
# untranslatable character, numeric and date values out of range.
_BAD_VALUE_STATES = {"22021", "22P05", "22003", "22008"}


async def _audit_denied(request: Request, exc: "ForbiddenError") -> None:
    """A signed-in person was refused: keep a record for the school (or the platform).
    Throttled per person and route so that a retry loop can't flood the trail, and never
    allowed to change the response."""
    from app.core import ratelimit
    from app.services.audit import record_platform_now, record_tenant_now

    principal = getattr(request.state, "principal", None)
    if principal is None:
        return
    template = request.url.path
    for name, value in request.path_params.items():
        template = template.replace(str(value), "{" + name + "}")
    route = f"{request.method} {template}"
    try:
        if not await ratelimit.lock("authz_denied", f"{principal.user_id}:{route}", 60):
            return
        event: dict[str, Any] = {
            "actor": principal.actor(),
            "action": "authz.denied",
            "entity_type": "route",
            "outcome": "denied",
            "metadata": {"route": route, "message": exc.message},
        }
        if principal.membership is not None:
            await record_tenant_now(school_id=principal.membership.school_id, **event)
        else:
            await record_platform_now(**event)
    except Exception:
        log.exception("audit_denied_failed")


def register_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(AppError)
    async def _app_error(request: Request, exc: AppError) -> JSONResponse:
        if isinstance(exc, ForbiddenError):
            await _audit_denied(request, exc)
        return _envelope(exc.status_code, exc.code, exc.message, exc.details)

    @app.exception_handler(StarletteHTTPException)
    async def _http_error(_: Request, exc: StarletteHTTPException) -> JSONResponse:
        code = {
            404: "not_found",
            405: "method_not_allowed",
            401: "unauthenticated",
            403: "forbidden",
            413: "payload_too_large",
        }
        return _envelope(exc.status_code, code.get(exc.status_code, "http_error"), str(exc.detail))

    @app.exception_handler(RequestValidationError)
    async def _validation_error(_: Request, exc: RequestValidationError) -> JSONResponse:
        # Echo field locations and messages, never submitted values (may contain personal data).
        details = [
            {"loc": list(e["loc"]), "msg": e["msg"], "type": e["type"]} for e in exc.errors()
        ]
        return _envelope(422, "validation_error", "Some fields need attention.", details)

    @app.exception_handler(DBAPIError)
    async def _database_error(_: Request, exc: DBAPIError) -> JSONResponse:
        if getattr(exc.orig, "sqlstate", None) in _BAD_VALUE_STATES:
            return _envelope(422, "invalid_value", "One of the values contains invalid characters.")
        log.exception("database_error", exc_info=exc)
        return _envelope(
            500, "internal_error", "Something went wrong on our side. Please try again."
        )

    @app.exception_handler(Exception)
    async def _unhandled(_: Request, exc: Exception) -> JSONResponse:
        log.exception("unhandled_error", exc_info=exc)
        return _envelope(
            500, "internal_error", "Something went wrong on our side. Please try again."
        )
