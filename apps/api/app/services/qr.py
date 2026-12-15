"""QR attendance tokens.

A token proves only that its holder saw the teacher's screen recently. It is never
identity: the server records attendance for the *authenticated* student who submits it,
after checking that student is actively enrolled in the session's section.

Format: ``SOSQR1.<session uuid hex>.<window>.<signature>``
- window = floor(unix_time / token_seconds) — the token rotates every `token_seconds`;
  the current and the immediately previous window are accepted (scan latency);
- signature = HMAC-SHA256 over ("qr1", school_id, session_id, window) with a key derived
  from the server secret and the session's random nonce (truncated to 128 bits). The
  school is bound into the signature, so a token cannot be replayed in another tenant;
  regenerating the nonce invalidates every token issued so far.
"""

import base64
import hashlib
import hmac
import secrets
import time
import uuid
from dataclasses import dataclass

from app.core.security import constant_time_equals, derive_key

PREFIX = "SOSQR1"


def new_nonce() -> str:
    return secrets.token_hex(16)


def _signature(school_id: uuid.UUID, session_id: uuid.UUID, nonce: str, window: int) -> str:
    key = hmac.new(derive_key("qr-attendance"), nonce.encode(), hashlib.sha256).digest()
    msg = f"qr1|{school_id}|{session_id}|{window}".encode()
    digest = hmac.new(key, msg, hashlib.sha256).digest()[:16]
    return base64.urlsafe_b64encode(digest).rstrip(b"=").decode()


def current_window(token_seconds: int, now: float | None = None) -> int:
    return int((time.time() if now is None else now) // token_seconds)


def issue(
    school_id: uuid.UUID,
    session_id: uuid.UUID,
    nonce: str,
    token_seconds: int,
    now: float | None = None,
) -> tuple[str, int]:
    """Returns (token, seconds until it rotates)."""
    t = time.time() if now is None else now
    window = current_window(token_seconds, t)
    token = f"{PREFIX}.{session_id.hex}.{window}.{_signature(school_id, session_id, nonce, window)}"
    rotates_in = max(1, int((window + 1) * token_seconds - t))
    return token, rotates_in


@dataclass(frozen=True)
class Parsed:
    session_id: uuid.UUID
    window: int
    signature: str


def parse(token: str) -> Parsed | None:
    parts = token.strip().split(".")
    if len(parts) != 4 or parts[0] != PREFIX or len(token) > 200:
        return None
    try:
        return Parsed(uuid.UUID(hex=parts[1]), int(parts[2]), parts[3])
    except ValueError:
        return None


def verify(
    parsed: Parsed,
    *,
    school_id: uuid.UUID,
    nonce: str,
    token_seconds: int,
    now: float | None = None,
) -> str:
    """'ok', 'expired' (an old window) or 'invalid' (bad signature / future window)."""
    window = current_window(token_seconds, now)
    if parsed.window > window:
        return "invalid"
    expected = _signature(school_id, parsed.session_id, nonce, parsed.window)
    if not constant_time_equals(expected, parsed.signature):
        return "invalid"
    if parsed.window < window - 1:
        return "expired"
    return "ok"
