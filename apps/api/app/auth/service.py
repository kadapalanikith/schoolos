"""Authentication use-cases shared by the web and mobile API contracts."""

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import credentials
from app.auth import mfa as mfa_state
from app.auth.principal import ActiveMembership, compute_permissions
from app.auth.sessions import IssuedTokens, create_session
from app.core import ratelimit
from app.core.errors import AppError
from app.core.rbac import MFA_REQUIRED_ROLES, PASSWORD_ROLES, Role
from app.core.security import (
    InvalidPhoneError,
    decrypt_secret,
    hash_password_async,
    mask_email,
    mask_phone,
    normalize_phone,
    password_needs_rehash,
    verify_password_async,
    verify_totp,
)
from app.db.session import scoped_session
from app.models import AuthSession, Membership, PlatformRoleAssignment, School, User
from app.schemas.auth import ActiveContext, ContextOption, SessionInfo, SessionUser
from app.services.audit import Actor, record_platform, record_platform_now

LOGIN_IP_LIMIT = (30, 900)
LOGIN_IDENTIFIER_LIMIT = (10, 900)
# Per account, across sign-in attempts and IP addresses: knowing the password must not buy
# unlimited guesses at the second factor.
MFA_FAILURE_LIMIT = (10, 900)


class InvalidCredentials(AppError):
    def __init__(self) -> None:
        super().__init__(
            "invalid_credentials",
            "That sign-in didn't work. Check your details and try again.",
            401,
        )


class TooManyAttempts(AppError):
    def __init__(self, retry_after: int) -> None:
        super().__init__(
            "too_many_attempts",
            "Too many attempts. Please wait and try again.",
            429,
            {"retry_after": retry_after},
        )


def identifier_filter(identifier: str):  # type: ignore[no-untyped-def]
    ident = identifier.strip()
    if "@" in ident:
        low = ident.lower()
        return or_(User.email == low, User.login_id == low)
    try:
        return User.phone == normalize_phone(ident)
    except InvalidPhoneError:
        return User.login_id == ident.lower()


Roles = tuple[frozenset[Role], list[tuple[Membership, School]]]


async def _roles_in(db: AsyncSession, user_id: uuid.UUID) -> Roles:
    """`db` must already have the identity scope for this user. Callers that hold a
    transaction use this, so one request never needs two pooled connections at once."""
    platform = frozenset(
        Role(r)
        for r in (
            await db.execute(
                select(PlatformRoleAssignment.role).where(PlatformRoleAssignment.user_id == user_id)
            )
        ).scalars()
    )
    rows = (
        await db.execute(
            select(Membership, School)
            .join(School, School.id == Membership.school_id)
            .where(Membership.user_id == user_id)
            .order_by(School.name, Membership.role)
        )
    ).all()
    return platform, [(m, s) for m, s in rows]


async def _roles_for(user_id: uuid.UUID) -> Roles:
    async with scoped_session(scope="identity", user_id=user_id) as db:
        return await _roles_in(db, user_id)


async def password_login(
    identifier: str, password: str, client: str, ip: str, user_agent: str
) -> tuple[str, str | None, IssuedTokens | None, uuid.UUID | None]:
    """Returns (status, mfa_token, tokens, user_id)."""
    for name, ident, (limit, window) in (
        ("login_ip", ip, LOGIN_IP_LIMIT),
        ("login_identifier", identifier.strip().lower(), LOGIN_IDENTIFIER_LIMIT),
    ):
        result = await ratelimit.hit(name, ident, limit, window)
        if not result.allowed:
            await record_platform_now(
                actor=Actor(user_id=None, ip=ip),
                action="auth.login",
                entity_type="user",
                outcome="denied",
                metadata={"reason": "rate_limited"},
            )
            raise TooManyAttempts(result.retry_after)

    async with scoped_session(scope="identity") as db:
        user = (
            await db.execute(select(User).where(identifier_filter(identifier)))
        ).scalar_one_or_none()
        cred = await credentials.get(db, user.id) if user else None
        stored_hash = cred.password_hash if cred else None
        totp_enabled = cred is not None and cred.totp_enabled_at is not None
        active = user is not None and user.status == "active"
        known_user_id = user.id if user else None
    # Outside the transaction: a slow hash must not hold a database connection.
    # Always runs one Argon2 verification (dummy hash when unknown) to equalise timing.
    authenticated = await verify_password_async(stored_hash, password) and active
    if authenticated and known_user_id and stored_hash and password_needs_rehash(stored_hash):
        new_hash = await hash_password_async(password)
        async with scoped_session(scope="identity") as db:
            fresh = await credentials.get(db, known_user_id, for_update=True)
            if fresh is not None and fresh.password_hash == stored_hash:
                fresh.password_hash = new_hash
    if not authenticated or known_user_id is None:
        # Recorded in its own transaction so the failure persists.
        await record_platform_now(
            actor=Actor(user_id=known_user_id, ip=ip),
            action="auth.login",
            entity_type="user",
            entity_id=known_user_id,
            outcome="failure",
            metadata={"method": "password"},
        )
        raise InvalidCredentials
    user_id = known_user_id

    platform_roles, memberships = await _roles_for(user_id)
    live_roles = {Role(m.role) for m, _ in memberships if m.status == "active"}
    if not (platform_roles or (live_roles & PASSWORD_ROLES)):
        # A parent-only account signs in with phone OTP, not a password.
        raise InvalidCredentials
    needs_mfa = bool((platform_roles | live_roles) & MFA_REQUIRED_ROLES)
    await ratelimit.clear("login_identifier", identifier.strip().lower())
    await ratelimit.refund("login_ip", ip)
    if needs_mfa:
        purpose = "verify" if totp_enabled else "enroll"
        token = await mfa_state.create_pending(user_id, client, purpose)  # type: ignore[arg-type]
        return ("mfa_required" if totp_enabled else "mfa_enrollment_required"), token, None, user_id
    tokens = await finish_login(
        user_id, client, "password", mfa_verified=False, ip=ip, user_agent=user_agent
    )
    return "authenticated", None, tokens, user_id


async def finish_login(
    user_id: uuid.UUID, client: str, method: str, *, mfa_verified: bool, ip: str, user_agent: str
) -> IssuedTokens:
    platform_roles, memberships = await _roles_for(user_id)
    options = _context_options(platform_roles, memberships, method, mfa_verified)
    available = [o for o in options if o.available]
    async with scoped_session(scope="identity", user_id=user_id) as db:
        tokens = await create_session(
            db,
            user_id=user_id,
            client="mobile" if client == "mobile" else "web",
            auth_method="otp" if method == "otp" else "password",
            mfa_verified=mfa_verified,
            ip=ip,
            user_agent=user_agent,
        )
        if len(available) == 1:
            row = await db.get(AuthSession, tokens.session_id)
            assert row is not None
            _apply_context(row, available[0])
        await db.execute(
            update(User).where(User.id == user_id).values(last_login_at=datetime.now(UTC))
        )
        record_platform(
            db,
            actor=Actor(user_id=user_id, ip=ip),
            action="auth.login",
            entity_type="session",
            entity_id=tokens.session_id,
            metadata={"method": method, "client": client, "mfa": mfa_verified},
        )
    return tokens


def _apply_context(row: AuthSession, option: ContextOption) -> None:
    if option.kind == "platform":
        row.platform_active, row.active_membership_id, row.active_school_id = True, None, None
    else:
        row.platform_active, row.active_membership_id, row.active_school_id = (
            False,
            option.membership_id,
            option.school_id,
        )


def _context_options(
    platform_roles: frozenset[Role],
    memberships: list[tuple[Membership, School]],
    method: str,
    mfa_verified: bool,
) -> list[ContextOption]:
    options: list[ContextOption] = []
    if Role.PLATFORM_SUPER_ADMIN in platform_roles and method == "password":
        options.append(
            ContextOption(
                kind="platform",
                role=Role.PLATFORM_SUPER_ADMIN.value,
                available=mfa_verified,
                unavailable_reason=None if mfa_verified else "mfa_required",
            )
        )
    for m, school in memberships:
        if m.status != "active":
            continue
        role = Role(m.role)
        reason: str | None = None
        if method == "otp" and role != Role.PARENT:
            reason = "password_required"
        elif role in MFA_REQUIRED_ROLES and not mfa_verified:
            reason = "mfa_required"
        elif school.status == "suspended":
            reason = "school_suspended"
        elif school.status == "archived":
            reason = "school_archived"
        elif school.status == "approved" and role != Role.SCHOOL_ADMIN:
            reason = "school_setup_pending"
        options.append(
            ContextOption(
                kind="school",
                membership_id=m.id,
                school_id=school.id,
                school_name=school.name,
                school_status=school.status,
                role=role.value,
                available=reason is None,
                unavailable_reason=reason,
            )
        )
    return options


async def select_context(
    session_id: uuid.UUID, user_id: uuid.UUID, kind: str, membership_id: uuid.UUID | None, ip: str
) -> None:
    async with scoped_session(scope="identity", user_id=user_id) as db:
        row = await db.get(AuthSession, session_id)
        if row is None or row.user_id != user_id:
            raise AppError("unauthenticated", "Please sign in to continue.", 401)
        platform_roles, memberships = await _roles_in(db, user_id)
        options = _context_options(
            platform_roles, memberships, row.auth_method, row.mfa_verified_at is not None
        )
        chosen = next(
            (
                o
                for o in options
                if o.kind == kind and (kind == "platform" or o.membership_id == membership_id)
            ),
            None,
        )
        if chosen is not None and chosen.available:
            _apply_context(row, chosen)
            return
    await record_platform_now(
        actor=Actor(user_id=user_id, ip=ip),
        action="auth.context.select",
        entity_type="membership",
        entity_id=membership_id,
        outcome="denied",
        metadata={"kind": kind},
    )
    raise AppError("context_unavailable", "That workspace isn't available to you.", 403)


async def session_info(session_id: uuid.UUID, user_id: uuid.UUID) -> SessionInfo:
    async with scoped_session(scope="identity", user_id=user_id) as db:
        row = await db.get(AuthSession, session_id)
        user = await db.get(User, user_id)
        assert row is not None and user is not None
        platform_roles, memberships = await _roles_in(db, user_id)
        mfa = row.mfa_verified_at is not None
        options = _context_options(platform_roles, memberships, row.auth_method, mfa)
        context: ActiveContext | None = None
        active: ActiveMembership | None = None
        if row.platform_active and Role.PLATFORM_SUPER_ADMIN in platform_roles:
            context = ActiveContext(kind="platform", role=Role.PLATFORM_SUPER_ADMIN.value)
        elif row.active_membership_id:
            for m, school in memberships:
                if m.id == row.active_membership_id and m.status == "active":
                    active = ActiveMembership(
                        m.id, school.id, Role(m.role), school.status, school.name
                    )
                    context = ActiveContext(
                        kind="school",
                        role=m.role,
                        membership_id=m.id,
                        school_id=school.id,
                        school_name=school.name,
                        school_status=school.status,
                    )
        perms = compute_permissions(
            platform_roles=platform_roles,
            platform_active=context is not None and context.kind == "platform",
            membership=active,
            mfa_verified=mfa,
        )
        return SessionInfo(
            user=SessionUser(
                id=user.id,
                full_name=user.full_name,
                email_masked=mask_email(user.email) if user.email else None,
                phone_masked=mask_phone(user.phone) if user.phone else None,
                mfa_enabled=await credentials.mfa_enabled(db, user_id),
            ),
            session_id=row.id,
            client=row.client,
            auth_method=row.auth_method,
            context=context,
            contexts=options,
            permissions=sorted(perms),
        )


async def verify_user_totp(user_id: uuid.UUID, code: str) -> bool:
    limit, window = MFA_FAILURE_LIMIT
    attempt = await ratelimit.hit("mfa_failures", str(user_id), limit, window)
    if not attempt.allowed:
        raise TooManyAttempts(attempt.retry_after)
    async with scoped_session(scope="identity") as db:
        user = await db.get(User, user_id)
        cred = await credentials.get(db, user_id, for_update=True)
        if user is None or cred is None or cred.totp_secret_enc is None or user.status != "active":
            return False
        secret = decrypt_secret(cred.totp_secret_enc, f"totp:{user_id}")
        step = verify_totp(secret, code, cred.totp_last_step)
        if step is None:
            return False
        cred.totp_last_step = step  # a code can be used once
    await ratelimit.clear("mfa_failures", str(user_id))
    return True


def expires_in(seconds: int) -> datetime:
    return datetime.now(UTC) + timedelta(seconds=seconds)
