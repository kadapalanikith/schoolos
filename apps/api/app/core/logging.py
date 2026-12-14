"""Structured JSON logging with request-id correlation (stdlib only)."""

import contextvars
import json
import logging
import sys
from datetime import UTC, datetime
from typing import Any

request_id_var: contextvars.ContextVar[str | None] = contextvars.ContextVar(
    "request_id", default=None
)

# Never log these keys' values — children's personal data and secrets.
# Exact keys whose values are always redacted.
REDACT_KEYS = {"phone", "email", "code", "variables", "secret", "body"}
# Any key containing one of these fragments is redacted (e.g. "access_token", "msg91_auth_key").
REDACT_FRAGMENTS = (
    "password",
    "token",
    "secret",
    "authorization",
    "cookie",
    "aadhaar",
    "otp",
    "authkey",
    "auth_key",
    "api_key",
)


def is_sensitive_key(key: str) -> bool:
    k = key.lower()
    if k.endswith("_masked"):
        return False
    return k in REDACT_KEYS or any(f in k for f in REDACT_FRAGMENTS)


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        payload: dict[str, Any] = {
            "ts": datetime.fromtimestamp(record.created, UTC).isoformat(),
            "level": record.levelname,
            "logger": record.name,
            "msg": record.getMessage(),
            "request_id": request_id_var.get(),
        }
        extra = getattr(record, "ctx", None)
        if isinstance(extra, dict):
            payload.update(
                {k: ("[redacted]" if is_sensitive_key(k) else v) for k, v in extra.items()}
            )
        if record.exc_info:
            payload["exc"] = self.formatException(record.exc_info)
        return json.dumps(payload, default=str)


def configure_logging(level: str = "INFO") -> None:
    handler = logging.StreamHandler(sys.stdout)
    handler.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers[:] = [handler]
    root.setLevel(level.upper())
    for name in ("uvicorn", "uvicorn.error", "uvicorn.access"):
        logging.getLogger(name).handlers[:] = []
        logging.getLogger(name).propagate = True
