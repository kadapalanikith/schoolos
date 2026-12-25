import logging
import re
import time
import uuid

from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.core.logging import request_id_var
from app.core.observability import correlation_id_var, metrics, parse_trace_id, trace_id_var

log = logging.getLogger("schoolos.http")
# Largest request bodies. Only a CSV import and assignment/attachment files need more
# than a photo (720 kB as base64).
MAX_BODY_BYTES = 1_048_576
MAX_IMPORT_BYTES = 8_388_608
MAX_ATTACHMENT_BODY_BYTES = 15_728_640
_LARGE_PATHS = re.compile(
    r"^/api/v1/(school/students/import/preview|(me/)?assignments/[0-9a-f-]{36}/files|"
    r"announcements/[0-9a-f-]{36}/files|conversations/[0-9a-f-]{36}/messages)$"
)


def _limited(receive: Receive, limit: int) -> Receive:
    """Counts the bytes actually received, so a chunked body can't avoid the limit."""
    seen = 0

    async def wrapper() -> Message:
        nonlocal seen
        message = await receive()
        if message["type"] == "http.request":
            seen += len(message.get("body", b""))
            if seen > limit:
                raise HTTPException(413, "This request is too large.")
        return message

    return wrapper


_SAFE_ID = re.compile(r"^[A-Za-z0-9._-]{8,64}$")


class RequestContextMiddleware:
    """Assigns a request id, echoes it as X-Request-ID, adds baseline security headers
    and logs one structured line per request (no bodies, no query strings)."""

    def __init__(self, app: ASGIApp, *, hsts: bool = False) -> None:
        self.app = app
        self.hsts = hsts

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        header_map = {k.lower(): v for k, v in scope["headers"]}
        incoming = header_map.get(b"x-request-id", b"").decode("latin-1")
        request_id = incoming if _SAFE_ID.match(incoming) else uuid.uuid4().hex
        incoming_corr = header_map.get(b"x-correlation-id", b"").decode("latin-1")
        correlation_id = incoming_corr if _SAFE_ID.match(incoming_corr) else request_id
        trace_id = parse_trace_id(header_map.get(b"traceparent", b"").decode("latin-1"))
        token = request_id_var.set(request_id)
        corr_token = correlation_id_var.set(correlation_id)
        trace_token = trace_id_var.set(trace_id)
        started = time.perf_counter()
        status_code = 500
        metrics.inc_in_flight()

        if scope["path"] == "/api/v1/attachments":
            limit = MAX_ATTACHMENT_BODY_BYTES
        elif _LARGE_PATHS.match(scope["path"]):
            limit = MAX_IMPORT_BYTES
        else:
            limit = MAX_BODY_BYTES
        receive = _limited(receive, limit)

        async def send_wrapper(message: Message) -> None:
            nonlocal status_code
            if message["type"] == "http.response.start":
                status_code = message["status"]
                headers = message.setdefault("headers", [])
                if not scope["path"].startswith(("/docs", "/openapi.json")):
                    # JSON API: nothing may execute or be framed (docs UI is dev-only).
                    headers.append(
                        (b"content-security-policy", b"default-src 'none'; frame-ancestors 'none'")
                    )
                headers.extend(
                    [
                        (b"x-request-id", request_id.encode()),
                        (b"x-correlation-id", correlation_id.encode()),
                        (b"x-content-type-options", b"nosniff"),
                        (b"referrer-policy", b"no-referrer"),
                        (b"x-frame-options", b"DENY"),
                    ]
                )
                if not any(k.lower() == b"cache-control" for k, _ in headers):
                    headers.append((b"cache-control", b"no-store"))
                if self.hsts:
                    headers.append((b"strict-transport-security", b"max-age=31536000"))
            await send(message)

        try:
            await self.app(scope, receive, send_wrapper)
        finally:
            duration_ms = round((time.perf_counter() - started) * 1000, 1)
            metrics.dec_in_flight()
            metrics.observe_request(scope["method"], scope["path"], status_code, duration_ms)
            log.info(
                "request",
                extra={
                    "ctx": {
                        "method": scope["method"],
                        "path": scope["path"],
                        "status": status_code,
                        "duration_ms": duration_ms,
                    }
                },
            )
            request_id_var.reset(token)
            correlation_id_var.reset(corr_token)
            trace_id_var.reset(trace_token)
