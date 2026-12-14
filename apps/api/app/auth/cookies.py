"""Web session cookie and CSRF helpers."""

from datetime import datetime
from urllib.parse import urlsplit

from fastapi import Request, Response

from app.core.config import get_settings
from app.core.security import keyed_hash, token_hash

CSRF_COOKIE = "schoolos_csrf"


def session_cookie_name() -> str:
    # __Host- prefix: Secure, host-only, Path=/ — cannot be set by subdomains.
    return "__Host-schoolos_session" if get_settings().cookie_secure else "schoolos_session"


def csrf_token_for(session_token_hash: str) -> str:
    return keyed_hash("csrf", session_token_hash)


def set_session_cookies(response: Response, session_token: str, expires_at: datetime) -> None:
    s = get_settings()
    max_age = s.web_session_absolute_hours * 3600
    response.set_cookie(
        session_cookie_name(),
        session_token,
        max_age=max_age,
        path="/",
        secure=s.cookie_secure,
        httponly=True,
        samesite="lax",
    )
    # Readable by our own scripts (double-submit); useless to other origins.
    response.set_cookie(
        CSRF_COOKIE,
        csrf_token_for(token_hash(session_token)),
        max_age=max_age,
        path="/",
        secure=s.cookie_secure,
        httponly=False,
        samesite="strict",
    )


def clear_session_cookies(response: Response) -> None:
    s = get_settings()
    response.delete_cookie(
        session_cookie_name(), path="/", secure=s.cookie_secure, httponly=True, samesite="lax"
    )
    response.delete_cookie(CSRF_COOKIE, path="/", secure=s.cookie_secure, samesite="strict")


def origin_allowed(origin: str, request: Request) -> bool:
    s = get_settings()
    allowed = {o.rstrip("/") for o in s.cors_origins} | {s.web_app_url.rstrip("/")}
    if origin.rstrip("/") in allowed:
        return True
    # Same-origin requests (e.g. through the web app's /api proxy).
    host = request.headers.get("x-forwarded-host") or request.headers.get("host", "")
    return urlsplit(origin).netloc == host
