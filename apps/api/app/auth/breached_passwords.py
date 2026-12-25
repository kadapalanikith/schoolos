"""Privacy-preserving breached-password screening.

1. Always runs a local denylist of well-known compromised passwords (offline, zero latency).
2. When `SCHOOLOS_BREACHED_PASSWORD_CHECK=true`, queries the Have I Been Pwned Pwned Passwords
   range API using k-anonymity (only the first 5 uppercase hex chars of the SHA-1 hash are
   transmitted, never the password or full hash; `Add-Padding: true` hides response length).
"""

import hashlib
import logging

import httpx

from app.core.config import get_settings
from app.core.errors import AppError

log = logging.getLogger("schoolos.security.passwords")

# Always-blocked trivial/compromised passwords (lowercase).
COMMON_BREACHED_PASSWORDS: frozenset[str] = frozenset(
    {
        "password",
        "password1",
        "password123",
        "password1234",
        "12345678",
        "123456789",
        "1234567890",
        "qwerty123",
        "qwertyuiop",
        "admin123",
        "admin1234",
        "school123",
        "schoolos123",
        "welcome123",
        "letmein123",
        "iloveyou123",
        "changeme123",
        "abc123456",
        "passw0rd!",
        "p@ssw0rd123",
    }
)


async def is_breached_password(
    password: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> bool:
    """Return True if the password appears in the local denylist or HIBP k-anonymity range."""
    if password.strip().lower() in COMMON_BREACHED_PASSWORDS:
        return True

    settings = get_settings()
    if not settings.breached_password_check:
        return False

    digest = hashlib.sha1(password.encode("utf-8"), usedforsecurity=False).hexdigest().upper()
    prefix, suffix = digest[:5], digest[5:]
    try:
        async with httpx.AsyncClient(timeout=3.0, transport=transport) as client:
            resp = await client.get(
                f"https://api.pwnedpasswords.com/range/{prefix}",
                headers={"Add-Padding": "true", "User-Agent": "SchoolOS-Password-Check"},
            )
            resp.raise_for_status()
            for line in resp.text.splitlines():
                parts = line.split(":")
                if len(parts) == 2 and parts[0].strip().upper() == suffix:
                    count = int(parts[1].strip())
                    if count > 0:
                        return True
    except Exception as exc:
        log.warning(
            "breached_password_lookup_unavailable",
            extra={"ctx": {"error": type(exc).__name__}},
        )
    return False


async def reject_if_breached(
    password: str,
    *,
    transport: httpx.AsyncBaseTransport | None = None,
) -> None:
    if await is_breached_password(password, transport=transport):
        raise AppError(
            "breached_password",
            "This password appears in known data breaches or common lists. "
            "Choose a different password.",
            422,
        )
