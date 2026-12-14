"""Server-side sessions. Tokens are random 256-bit values; only HMAC hashes are stored.

web:    one opaque session token in an HttpOnly cookie; sliding idle expiry + absolute cap.
mobile: short-lived access token (bearer) + rotating refresh token. Presenting an
        already-rotated refresh token is treated as theft: the session is revoked.
"""

import uuid
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from typing import Literal

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import get_settings
from app.core.security import new_token, token_hash
from app.models import AuthSession

Client = Literal["web", "mobile"]


def utcnow() -> datetime:
    return datetime.now(UTC)


@dataclass(frozen=True)
class IssuedTokens:
    session_id: uuid.UUID
    session_token: str | None  # web cookie value
    access_token: str | None  # mobile
    refresh_token: str | None  # mobile
    access_expires_at: datetime | None
    expires_at: datetime


async def create_session(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    client: Client,
    auth_method: Literal["password", "otp"],
    mfa_verified: bool,
    ip: str | None,
    user_agent: str | None,
) -> IssuedTokens:
    s = get_settings()
    now = utcnow()
    primary = new_token()
    if client == "web":
        idle = now + timedelta(minutes=s.web_session_idle_minutes)
        absolute = now + timedelta(hours=s.web_session_absolute_hours)
        access, access_exp = None, None
    else:
        idle = now + timedelta(days=s.mobile_session_idle_days)
        absolute = now + timedelta(days=s.mobile_session_absolute_days)
        access = new_token()
        access_exp = now + timedelta(minutes=s.mobile_access_token_minutes)
    row = AuthSession(
        user_id=user_id,
        token_hash=token_hash(primary),
        access_token_hash=token_hash(access) if access else None,
        access_expires_at=access_exp,
        client=client,
        auth_method=auth_method,
        mfa_verified_at=now if mfa_verified else None,
        last_seen_at=now,
        idle_expires_at=min(idle, absolute),
        absolute_expires_at=absolute,
        ip_address=ip,
        user_agent=user_agent,
    )
    db.add(row)
    await db.flush()
    return IssuedTokens(
        session_id=row.id,
        session_token=primary if client == "web" else None,
        access_token=access,
        refresh_token=primary if client == "mobile" else None,
        access_expires_at=access_exp,
        expires_at=row.idle_expires_at,
    )


def _live(row: AuthSession, now: datetime) -> bool:
    return row.revoked_at is None and row.idle_expires_at > now and row.absolute_expires_at > now


async def resolve_web_session(db: AsyncSession, token: str) -> AuthSession | None:
    row = (
        await db.execute(
            select(AuthSession).where(
                AuthSession.token_hash == token_hash(token), AuthSession.client == "web"
            )
        )
    ).scalar_one_or_none()
    now = utcnow()
    if row is None or not _live(row, now):
        return None
    # Sliding idle expiry, written at most once a minute.
    if (now - row.last_seen_at).total_seconds() > 60:
        s = get_settings()
        row.last_seen_at = now
        row.idle_expires_at = min(
            now + timedelta(minutes=s.web_session_idle_minutes), row.absolute_expires_at
        )
    return row


async def resolve_access_token(db: AsyncSession, token: str) -> AuthSession | None:
    row = (
        await db.execute(
            select(AuthSession).where(AuthSession.access_token_hash == token_hash(token))
        )
    ).scalar_one_or_none()
    now = utcnow()
    if (
        row is None
        or not _live(row, now)
        or row.access_expires_at is None
        or row.access_expires_at <= now
    ):
        return None
    if (now - row.last_seen_at).total_seconds() > 60:
        row.last_seen_at = now
    return row


class RefreshReuseError(Exception):
    """A rotated refresh token was presented again; the session has been revoked."""


async def refresh_mobile(db: AsyncSession, refresh_token: str) -> IssuedTokens | None:
    h = token_hash(refresh_token)
    row = (
        await db.execute(
            select(AuthSession)
            .where(
                AuthSession.client == "mobile",
                or_(AuthSession.token_hash == h, AuthSession.previous_token_hash == h),
            )
            .with_for_update()
        )
    ).scalar_one_or_none()
    now = utcnow()
    if row is None:
        return None
    if row.previous_token_hash == h:
        if row.revoked_at is None:
            row.revoked_at, row.revoked_reason = now, "refresh_reuse"
        raise RefreshReuseError
    if not _live(row, now):
        return None
    s = get_settings()
    new_refresh, new_access = new_token(), new_token()
    row.previous_token_hash = row.token_hash
    row.token_hash = token_hash(new_refresh)
    row.access_token_hash = token_hash(new_access)
    row.access_expires_at = now + timedelta(minutes=s.mobile_access_token_minutes)
    row.rotated_at = now
    row.last_seen_at = now
    row.idle_expires_at = min(
        now + timedelta(days=s.mobile_session_idle_days), row.absolute_expires_at
    )
    return IssuedTokens(
        session_id=row.id,
        session_token=None,
        access_token=new_access,
        refresh_token=new_refresh,
        access_expires_at=row.access_expires_at,
        expires_at=row.idle_expires_at,
    )


async def revoke_session(db: AsyncSession, session_id: uuid.UUID, reason: str) -> None:
    await db.execute(
        update(AuthSession)
        .where(AuthSession.id == session_id, AuthSession.revoked_at.is_(None))
        .values(revoked_at=utcnow(), revoked_reason=reason)
    )


async def revoke_all_for_user(
    db: AsyncSession, user_id: uuid.UUID, reason: str, except_session: uuid.UUID | None = None
) -> int:
    stmt = update(AuthSession).where(
        AuthSession.user_id == user_id, AuthSession.revoked_at.is_(None)
    )
    if except_session is not None:
        stmt = stmt.where(AuthSession.id != except_session)
    result = await db.execute(stmt.values(revoked_at=utcnow(), revoked_reason=reason))
    return int(result.rowcount or 0)  # type: ignore[attr-defined]
