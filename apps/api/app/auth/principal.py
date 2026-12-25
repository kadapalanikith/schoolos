"""Request authentication and authorization.

Every protected endpoint depends on `require(permission)`. Permissions are computed on
the server from the session's active context (a membership the user really holds in a
school whose status allows access, or the platform role) — never from client input.
"""

import uuid
from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import Depends, Request
from sqlalchemy import select

from app.auth import cookies
from app.auth.sessions import resolve_access_token, resolve_web_session
from app.core.config import get_settings
from app.core.errors import AppError, ForbiddenError
from app.core.net import client_ip
from app.core.rbac import MFA_REQUIRED_ROLES, Role, permissions_for
from app.core.security import constant_time_equals
from app.db.session import scoped_session
from app.models import AuthSession, Membership, PlatformRoleAssignment, School, User
from app.services.audit import Actor

SAFE_METHODS = frozenset({"GET", "HEAD", "OPTIONS"})
# While a school is approved but not yet active, its admins may only complete setup.
SETUP_PERMISSIONS = frozenset({"school.settings.manage"})


class Unauthenticated(AppError):
    def __init__(self) -> None:
        super().__init__("unauthenticated", "Please sign in to continue.", 401)


@dataclass(frozen=True)
class ActiveMembership:
    id: uuid.UUID
    school_id: uuid.UUID
    role: Role
    school_status: str
    school_name: str


@dataclass(frozen=True)
class Principal:
    user_id: uuid.UUID
    full_name: str
    session_id: uuid.UUID
    client: str
    auth_method: str
    mfa_verified: bool
    platform_roles: frozenset[Role]
    platform_active: bool
    membership: ActiveMembership | None
    permissions: frozenset[str] = field(default_factory=frozenset)
    ip: str | None = None
    last_reauth_at: datetime | None = None

    @property
    def school_id(self) -> uuid.UUID:
        if self.membership is None:
            raise ForbiddenError("Choose a school to continue.")
        return self.membership.school_id

    def actor(self) -> Actor:
        return Actor(
            user_id=self.user_id,
            membership_id=self.membership.id if self.membership else None,
            role=(
                self.membership.role.value
                if self.membership
                else ("platform_super_admin" if self.platform_active else None)
            ),
            ip=self.ip,
        )


def compute_permissions(
    *,
    platform_roles: frozenset[Role],
    platform_active: bool,
    membership: ActiveMembership | None,
    mfa_verified: bool,
) -> frozenset[str]:
    if platform_active:
        if Role.PLATFORM_SUPER_ADMIN in platform_roles and mfa_verified:
            return permissions_for(Role.PLATFORM_SUPER_ADMIN)
        return frozenset()
    if membership is None:
        return frozenset()
    if membership.role in MFA_REQUIRED_ROLES and not mfa_verified:
        return frozenset()
    granted = permissions_for(membership.role)
    if membership.school_status == "active":
        return granted
    if membership.school_status == "approved" and membership.role == Role.SCHOOL_ADMIN:
        return granted & SETUP_PERMISSIONS
    return frozenset()


async def _load_principal(request: Request, row: AuthSession) -> Principal | None:
    async with scoped_session(scope="identity", user_id=row.user_id) as db:
        user = await db.get(User, row.user_id)
        if user is None or user.status != "active":
            return None
        roles = frozenset(
            Role(r)
            for r in (
                await db.execute(
                    select(PlatformRoleAssignment.role).where(
                        PlatformRoleAssignment.user_id == user.id
                    )
                )
            ).scalars()
        )
        membership: ActiveMembership | None = None
        if row.active_membership_id is not None:
            found = (
                await db.execute(
                    select(Membership, School)
                    .join(School, School.id == Membership.school_id)
                    .where(Membership.id == row.active_membership_id, Membership.user_id == user.id)
                )
            ).first()
            if found is not None and found[0].status == "active":
                m, school = found
                membership = ActiveMembership(
                    m.id, m.school_id, Role(m.role), school.status, school.name
                )
        platform_active = row.platform_active and Role.PLATFORM_SUPER_ADMIN in roles
        mfa = row.mfa_verified_at is not None
        return Principal(
            user_id=user.id,
            full_name=user.full_name,
            session_id=row.id,
            client=row.client,
            auth_method=row.auth_method,
            mfa_verified=mfa,
            platform_roles=roles,
            platform_active=platform_active,
            membership=membership,
            permissions=compute_permissions(
                platform_roles=roles,
                platform_active=platform_active,
                membership=membership,
                mfa_verified=mfa,
            ),
            ip=client_ip(request),
            last_reauth_at=row.last_reauth_at or row.mfa_verified_at or row.created_at,
        )


async def get_principal_optional(request: Request) -> Principal | None:
    cached = getattr(request.state, "principal", None)
    if cached is not None:
        return cached  # type: ignore[no-any-return]
    auth = request.headers.get("authorization", "")
    row: AuthSession | None = None
    if auth.lower().startswith("bearer "):
        token = auth[7:].strip()
        if token:
            async with scoped_session(scope="identity") as db:
                row = await resolve_access_token(db, token)
    else:
        cookie = request.cookies.get(cookies.session_cookie_name())
        if cookie:
            token = cookie
            async with scoped_session(scope="identity") as db:
                row = await resolve_web_session(db, token)
            if row is not None and request.method not in SAFE_METHODS:
                verify_csrf(request, row)
    if row is None:
        return None
    principal = await _load_principal(request, row)
    request.state.principal = principal
    return principal


def verify_csrf(request: Request, row: AuthSession) -> None:
    """Cookie-authenticated unsafe requests need a matching X-CSRF-Token header (a value
    bound to this session that a cross-site page cannot read) and a same-origin Origin."""
    header = request.headers.get("x-csrf-token", "")
    if not header or not constant_time_equals(header, cookies.csrf_token_for(row.token_hash)):
        raise AppError(
            "csrf_failed",
            "Your session could not be verified. Refresh the page and try again.",
            403,
        )
    origin = request.headers.get("origin")
    if origin and not cookies.origin_allowed(origin, request):
        raise AppError(
            "csrf_failed",
            "Your session could not be verified. Refresh the page and try again.",
            403,
        )


async def get_principal(principal: Principal | None = Depends(get_principal_optional)) -> Principal:
    if principal is None:
        raise Unauthenticated
    return principal


def deny_if_school_closed(principal: Principal) -> None:
    if principal.membership and principal.membership.school_status in ("suspended", "archived"):
        raise AppError(
            "school_suspended", "This school's access is suspended. Contact SchoolOS support.", 403
        )


def require(*permissions: str) -> Callable[..., Coroutine[Any, Any, Principal]]:
    """Dependency: the principal must hold every listed permission (deny by default)."""

    async def _dep(principal: Principal = Depends(get_principal)) -> Principal:
        if not permissions:
            deny_if_school_closed(principal)
        if not principal.permissions.issuperset(permissions):
            deny_if_school_closed(principal)
            raise ForbiddenError
        return principal

    return _dep


def require_recent_auth(
    *permissions: str, max_age_minutes: int | None = None
) -> Callable[..., Coroutine[Any, Any, Principal]]:
    """Step-up authorization for high-risk actions (gateway config, financial approvals,
    erasure decisions). Requires recent password/MFA verification within the configured window."""
    base_dep = require(*permissions)

    async def _dep(principal: Principal = Depends(base_dep)) -> Principal:
        window = max_age_minutes or get_settings().reauth_window_minutes
        if principal.last_reauth_at is None or (
            datetime.now(UTC) - principal.last_reauth_at > timedelta(minutes=window)
        ):
            raise AppError(
                "reauth_required",
                "Please confirm your password or authenticator code to continue.",
                403,
            )
        return principal

    return _dep
