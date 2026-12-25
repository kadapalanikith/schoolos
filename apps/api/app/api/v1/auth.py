"""Authentication endpoints (shared by web and mobile)."""

import logging
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, Request, Response, status
from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.auth import cookies, credentials, otp, service
from app.auth import mfa as mfa_state
from app.auth.breached_passwords import reject_if_breached
from app.auth.principal import Principal, get_principal, get_principal_optional
from app.auth.sessions import (
    IssuedTokens,
    RefreshReuseError,
    refresh_mobile,
    revoke_all_for_user,
    revoke_session,
)
from app.core import ratelimit
from app.core.config import get_settings
from app.core.errors import AppError, NotFoundError
from app.core.net import client_ip, user_agent
from app.core.rbac import Role
from app.core.security import (
    InvalidPhoneError,
    decrypt_secret,
    encrypt_secret,
    hash_password_async,
    mask_email,
    new_token,
    new_totp_secret,
    normalize_phone,
    password_problem,
    token_hash,
    totp_uri,
    verify_password_async,
    verify_totp,
)
from app.db.session import scoped_session
from app.integrations import email as email_delivery
from app.integrations.sms import SmsMessage, get_sms_provider
from app.models import AccountToken, AuthSession, Invitation, Membership, School, User
from app.schemas.auth import (
    AcceptInvitation,
    AuthResult,
    ChangePassword,
    ForgotPassword,
    InvitationPreview,
    InvitationToken,
    LoginRequest,
    MfaEnrollment,
    MfaTokenOnly,
    MfaVerify,
    MobileTokens,
    OtpRequest,
    OtpRequestAccepted,
    OtpVerify,
    ReauthenticateRequest,
    RefreshRequest,
    SelectContext,
    SessionInfo,
    SessionSummary,
    StatusMessage,
    TokenPassword,
)
from app.services.audit import Actor, record_platform, record_platform_now, record_tenant

log = logging.getLogger("schoolos.auth")
router = APIRouter(prefix="/auth", tags=["auth"])

INVALID_CODE = AppError(
    "invalid_or_expired_code", "That code is incorrect or has expired. Request a new code.", 400
)
PASSWORD_RESET_TTL = timedelta(minutes=30)


def _weak(password: str) -> None:
    problem = password_problem(password)
    if problem:
        raise AppError("weak_password", problem, 422)


async def _authenticated(
    response: Response, tokens: IssuedTokens, user_id: uuid.UUID
) -> AuthResult:
    info = await service.session_info(tokens.session_id, user_id)
    if tokens.session_token:
        cookies.set_session_cookies(response, tokens.session_token, tokens.expires_at)
        return AuthResult(status="authenticated", session=info)
    assert tokens.access_token and tokens.refresh_token and tokens.access_expires_at
    return AuthResult(
        status="authenticated",
        session=info,
        tokens=MobileTokens(
            access_token=tokens.access_token,
            refresh_token=tokens.refresh_token,
            access_expires_at=tokens.access_expires_at,
            session_expires_at=tokens.expires_at,
        ),
    )


# ---- password + MFA -----------------------------------------------------------------------------


@router.post("/login", response_model=AuthResult)
async def login(body: LoginRequest, request: Request, response: Response) -> AuthResult:
    state, mfa_token, tokens, user_id = await service.password_login(
        body.identifier, body.password, body.client, client_ip(request), user_agent(request)
    )
    if state != "authenticated":
        return AuthResult(status=state, mfa_token=mfa_token)
    assert tokens is not None and user_id is not None
    return await _authenticated(response, tokens, user_id)


@router.post("/mfa/verify", response_model=AuthResult)
async def mfa_verify(body: MfaVerify, request: Request, response: Response) -> AuthResult:
    pending = await mfa_state.load_pending(body.mfa_token)
    if pending is None or pending.purpose != "verify":
        raise AppError("mfa_expired", "Your sign-in expired. Please start again.", 401)
    try:
        verified = await service.verify_user_totp(pending.user_id, body.code)
    except service.TooManyAttempts:
        await record_platform_now(
            actor=Actor(user_id=pending.user_id, ip=client_ip(request)),
            action="auth.mfa.verify",
            entity_type="user",
            entity_id=pending.user_id,
            outcome="denied",
            metadata={"reason": "rate_limited"},
        )
        raise
    if not verified:
        await record_platform_now(
            actor=Actor(user_id=pending.user_id, ip=client_ip(request)),
            action="auth.mfa.verify",
            entity_type="user",
            entity_id=pending.user_id,
            outcome="failure",
        )
        if not await mfa_state.count_failure(body.mfa_token):
            raise AppError("mfa_expired", "Too many incorrect codes. Please sign in again.", 401)
        raise AppError(
            "invalid_mfa_code", "That code didn't match. Check your authenticator app.", 400
        )
    if not await mfa_state.consume(body.mfa_token):
        raise AppError("mfa_expired", "Your sign-in expired. Please start again.", 401)
    tokens = await service.finish_login(
        pending.user_id,
        pending.client,
        "password",
        mfa_verified=True,
        ip=client_ip(request),
        user_agent=user_agent(request),
    )
    return await _authenticated(response, tokens, pending.user_id)


@router.post("/mfa/enroll/start", response_model=MfaEnrollment)
async def mfa_enroll_start(body: MfaTokenOnly) -> MfaEnrollment:
    pending = await mfa_state.load_pending(body.mfa_token)
    if pending is None or pending.purpose != "enroll":
        raise AppError("mfa_expired", "Your sign-in expired. Please start again.", 401)
    async with scoped_session(scope="identity") as db:
        user = await db.get(User, pending.user_id)
        assert user is not None
        account = user.email or user.login_id or "SchoolOS"
    secret = new_totp_secret()
    await mfa_state.set_enroll_secret(
        body.mfa_token, encrypt_secret(secret, f"enroll:{pending.user_id}")
    )
    return MfaEnrollment(secret=secret, otpauth_uri=totp_uri(secret, account))


@router.post("/mfa/enroll/confirm", response_model=AuthResult)
async def mfa_enroll_confirm(body: MfaVerify, request: Request, response: Response) -> AuthResult:
    pending = await mfa_state.load_pending(body.mfa_token)
    if pending is None or pending.purpose != "enroll" or pending.enroll_secret_enc is None:
        raise AppError("mfa_expired", "Your sign-in expired. Please start again.", 401)
    secret = decrypt_secret(pending.enroll_secret_enc, f"enroll:{pending.user_id}")
    step = verify_totp(secret, body.code, None)
    if step is None:
        if not await mfa_state.count_failure(body.mfa_token):
            raise AppError("mfa_expired", "Too many incorrect codes. Please sign in again.", 401)
        raise AppError(
            "invalid_mfa_code",
            "That code didn't match. Check the time on your phone and try again.",
            400,
        )
    if not await mfa_state.consume(body.mfa_token):
        raise AppError("mfa_expired", "Your sign-in expired. Please start again.", 401)
    async with scoped_session(scope="identity") as db:
        user = await db.get(User, pending.user_id)
        assert user is not None
        cred = await credentials.for_write(db, user.id)
        if cred.totp_enabled_at is not None:
            raise AppError("mfa_already_enabled", "Two-step verification is already set up.", 409)
        cred.totp_secret_enc = encrypt_secret(secret, f"totp:{user.id}")
        cred.totp_enabled_at = datetime.now(UTC)
        cred.totp_last_step = step
        record_platform(
            db,
            actor=Actor(user_id=user.id, ip=client_ip(request)),
            action="auth.mfa.enrolled",
            entity_type="user",
            entity_id=user.id,
        )
    tokens = await service.finish_login(
        pending.user_id,
        pending.client,
        "password",
        mfa_verified=True,
        ip=client_ip(request),
        user_agent=user_agent(request),
    )
    return await _authenticated(response, tokens, pending.user_id)


# ---- parent phone OTP ---------------------------------------------------------------------------


def _phone_or_422(raw: str) -> str:
    try:
        return normalize_phone(raw)
    except InvalidPhoneError as exc:
        raise AppError("invalid_phone", str(exc), 422) from exc


async def _parent_eligible(phone: str) -> uuid.UUID | None:
    """A user with this phone and an active parent membership in a school that is open."""
    async with scoped_session(scope="identity") as db:
        user = (await db.execute(select(User).where(User.phone == phone))).scalar_one_or_none()
        if user is None or user.status == "suspended":
            return None
        user_id = user.id
    _, memberships = await service._roles_for(user_id)
    ok = any(
        m.role == Role.PARENT and m.status == "active" and s.status == "active"
        for m, s in memberships
    )
    return user_id if ok else None


async def _deliver_otp(phone: str, code: str, challenge_id: str) -> None:
    result = await get_sms_provider().send(
        SmsMessage(
            to_e164=phone,
            template_key="parent_login_otp",
            variables={"otp": code},
            correlation_id=challenge_id,
        )
    )
    guarded = result.error_code in ("budget_exhausted", "destination_not_allowed")
    if guarded:
        # Operational alert: the spend guard refused a message (see integrations/sms/guard.py).
        log.warning("sms_guard_refused", extra={"ctx": {"reason": result.error_code}})
    await record_platform_now(
        actor=Actor(user_id=None),
        action="auth.otp.delivery",
        entity_type="sms",
        entity_id=challenge_id,
        outcome="success" if result.accepted else ("denied" if guarded else "failure"),
        metadata={
            "provider": result.provider,
            "error_code": result.error_code,
            "provider_message_id": result.provider_message_id,
        },
    )


@router.post(
    "/otp/request", status_code=status.HTTP_202_ACCEPTED, response_model=OtpRequestAccepted
)
async def otp_request(
    body: OtpRequest, request: Request, background: BackgroundTasks
) -> OtpRequestAccepted:
    """Identical response for registered and unregistered numbers (no enumeration)."""
    phone = _phone_or_422(body.phone)
    ip = client_ip(request)
    decision = await otp.check_issue_limits(phone, ip)
    if not decision.allowed:
        code = "otp_cooldown" if decision.reason == "cooldown" else "too_many_attempts"
        message = (
            "Please wait before requesting another code."
            if decision.reason == "cooldown"
            else "Too many code requests. Please try again later."
        )
        raise AppError(code, message, 429, {"retry_after": decision.retry_after})
    user_id = await _parent_eligible(phone)
    challenge_id, code_to_send = await otp.issue_challenge(phone, deliverable=user_id is not None)
    if code_to_send is not None:
        background.add_task(_deliver_otp, phone, code_to_send, challenge_id)
    return OtpRequestAccepted(retry_after=otp.RESEND_COOLDOWN_SECONDS)


@router.post("/otp/verify", response_model=AuthResult)
async def otp_verify(body: OtpVerify, request: Request, response: Response) -> AuthResult:
    phone = _phone_or_422(body.phone)
    ip = client_ip(request)
    outcome, retry_after = await otp.verify_and_consume(phone, body.code.strip(), ip)
    if outcome in ("locked", "ip_limited"):
        await record_platform_now(
            actor=Actor(user_id=None, ip=ip),
            action="auth.otp.verify",
            entity_type="user",
            outcome="denied",
            metadata={"reason": outcome},
        )
        raise service.TooManyAttempts(retry_after)
    user_id = await _parent_eligible(phone) if outcome == "ok" else None
    if user_id is None:
        await record_platform_now(
            actor=Actor(user_id=None, ip=ip),
            action="auth.otp.verify",
            entity_type="user",
            outcome="failure",
        )
        raise INVALID_CODE
    async with scoped_session(scope="identity") as db:
        user = await db.get(User, user_id)
        assert user is not None
        if user.status == "invited":
            user.status = "active"  # possession of the phone completes parent activation
    for name in ("otp_ip_hour", "otp_verify_ip"):  # a real parent isn't abuse of this address
        await ratelimit.refund(name, ip)
    tokens = await service.finish_login(
        user_id, body.client, "otp", mfa_verified=False, ip=ip, user_agent=user_agent(request)
    )
    return await _authenticated(response, tokens, user_id)


# ---- session ------------------------------------------------------------------------------------


@router.get("/session", response_model=SessionInfo)
async def get_session(principal: Principal = Depends(get_principal)) -> SessionInfo:
    return await service.session_info(principal.session_id, principal.user_id)


@router.post("/session/context", response_model=SessionInfo)
async def set_session_context(
    body: SelectContext, request: Request, principal: Principal = Depends(get_principal)
) -> SessionInfo:
    if body.kind == "school" and body.membership_id is None:
        raise AppError("validation_error", "Choose a school workspace.", 422)
    await service.select_context(
        principal.session_id, principal.user_id, body.kind, body.membership_id, client_ip(request)
    )
    return await service.session_info(principal.session_id, principal.user_id)


@router.post("/refresh", response_model=AuthResult)
async def refresh(body: RefreshRequest, request: Request) -> AuthResult:
    ip = client_ip(request)
    limited = await ratelimit.hit("refresh_ip", ip, 120, 3600)
    if not limited.allowed:
        raise service.TooManyAttempts(limited.retry_after)
    try:
        async with scoped_session(scope="identity") as db:
            tokens = await refresh_mobile(db, body.refresh_token)
            user_id = None
            if tokens is not None:
                row = await db.get(AuthSession, tokens.session_id)
                assert row is not None
                user_id = row.user_id
    except RefreshReuseError:
        # The exception rolled back the transaction that detected the reuse, so the
        # revocation is applied in a fresh transaction.
        async with scoped_session(scope="identity") as db:
            h = token_hash(body.refresh_token)
            await db.execute(
                update(AuthSession)
                .where(AuthSession.previous_token_hash == h, AuthSession.revoked_at.is_(None))
                .values(revoked_at=datetime.now(UTC), revoked_reason="refresh_reuse")
            )
        await record_platform_now(
            actor=Actor(user_id=None, ip=client_ip(request)),
            action="auth.refresh.reuse_detected",
            entity_type="session",
            outcome="denied",
        )
        raise AppError("unauthenticated", "Please sign in to continue.", 401) from None
    if tokens is None or user_id is None:
        raise AppError("unauthenticated", "Please sign in to continue.", 401)
    await ratelimit.refund("refresh_ip", ip)
    return await _authenticated(Response(), tokens, user_id)


@router.post("/logout", response_model=StatusMessage)
async def logout(
    request: Request,
    response: Response,
    principal: Principal | None = Depends(get_principal_optional),
) -> StatusMessage:
    cookies.clear_session_cookies(response)
    if principal is not None:
        async with scoped_session(scope="identity", user_id=principal.user_id) as db:
            await revoke_session(db, principal.session_id, "logout")
            record_platform(
                db,
                actor=principal.actor(),
                action="auth.logout",
                entity_type="session",
                entity_id=principal.session_id,
            )
    return StatusMessage(status="signed_out")


@router.post("/logout-all", response_model=StatusMessage)
async def logout_all(
    response: Response, principal: Principal = Depends(get_principal)
) -> StatusMessage:
    cookies.clear_session_cookies(response)
    async with scoped_session(scope="identity", user_id=principal.user_id) as db:
        count = await revoke_all_for_user(db, principal.user_id, "logout_all")
        record_platform(
            db,
            actor=principal.actor(),
            action="auth.logout_all",
            entity_type="user",
            entity_id=principal.user_id,
            metadata={"sessions": count},
        )
    return StatusMessage(status="signed_out")


@router.get("/sessions", response_model=list[SessionSummary])
async def list_sessions(principal: Principal = Depends(get_principal)) -> list[SessionSummary]:
    now = datetime.now(UTC)
    async with scoped_session(user_id=principal.user_id) as db:
        rows = (
            await db.execute(
                select(AuthSession)
                .where(
                    AuthSession.user_id == principal.user_id,
                    AuthSession.revoked_at.is_(None),
                    AuthSession.idle_expires_at > now,
                )
                .order_by(AuthSession.last_seen_at.desc())
            )
        ).scalars()
        return [
            SessionSummary(
                id=r.id,
                client=r.client,
                auth_method=r.auth_method,
                created_at=r.created_at,
                last_seen_at=r.last_seen_at,
                user_agent=r.user_agent,
                current=r.id == principal.session_id,
            )
            for r in rows
        ]


@router.delete("/sessions/{session_id}", response_model=StatusMessage)
async def revoke_one(
    session_id: uuid.UUID, principal: Principal = Depends(get_principal)
) -> StatusMessage:
    async with scoped_session(user_id=principal.user_id) as db:
        row = await db.get(AuthSession, session_id)  # RLS: only the user's own sessions are visible
        if row is None or row.user_id != principal.user_id:
            raise NotFoundError
        await revoke_session(db, session_id, "revoked_by_user")
        record_platform(
            db,
            actor=principal.actor(),
            action="auth.session.revoked",
            entity_type="session",
            entity_id=session_id,
        )
    return StatusMessage(status="revoked")


# ---- invitations --------------------------------------------------------------------------------


async def _open_invitation(token: str) -> tuple[Invitation, User, School, str | None]:
    """Returns the open invitation, the invitee, the school and the invitee's current
    password hash (None for a person who has never set a password)."""
    now = datetime.now(UTC)
    async with scoped_session(scope="identity") as db:
        inv = (
            await db.execute(select(Invitation).where(Invitation.token_hash == token_hash(token)))
        ).scalar_one_or_none()
        if (
            inv is None
            or inv.accepted_at
            or inv.revoked_at
            or inv.superseded_at
            or inv.expires_at <= now
        ):
            raise AppError(
                "invitation_invalid",
                "This invitation link is invalid or has expired. Ask your school for a new one.",
                404,
            )
        user = await db.get(User, inv.user_id)
        school = await db.get(School, inv.school_id)
        assert user is not None and school is not None
        if school.status in ("suspended", "archived"):
            raise AppError(
                "invitation_invalid",
                "This invitation link is invalid or has expired. Ask your school for a new one.",
                404,
            )
        cred = await credentials.get(db, user.id)
        return inv, user, school, (cred.password_hash if cred else None)


@router.post("/invitations/preview", response_model=InvitationPreview)
async def preview_invitation(body: InvitationToken, request: Request) -> InvitationPreview:
    """The token is a credential, so it is sent in the body: URLs end up in access logs."""
    ip = client_ip(request)
    limited = await ratelimit.hit("invite_lookup_ip", ip, 60, 3600)
    if not limited.allowed:
        raise service.TooManyAttempts(limited.retry_after)
    inv, user, school, password_hash = await _open_invitation(body.token)
    await ratelimit.refund("invite_lookup_ip", ip)
    return InvitationPreview(
        school_name=school.name,
        role=inv.role,
        full_name=user.full_name,
        email_masked=mask_email(user.email) if user.email else None,
        requires_new_password=password_hash is None,
        expires_at=inv.expires_at,
    )


@router.post("/invitations/accept", response_model=StatusMessage)
async def accept_invitation(body: AcceptInvitation, request: Request) -> StatusMessage:
    ip = client_ip(request)
    limited = await ratelimit.hit("invite_accept_ip", ip, 20, 3600)
    if not limited.allowed:
        raise service.TooManyAttempts(limited.retry_after)
    inv, user, _school, password_hash = await _open_invitation(body.token)
    new_hash = None
    if password_hash is None:
        _weak(body.password)
        new_hash = await hash_password_async(body.password)
    else:
        # Existing account: the holder must prove they own it (prevents takeover via a
        # mistyped or malicious invitation to someone else's email). Limited per account: a
        # school can invite any address, so this must not become a way to guess passwords.
        tries = await ratelimit.hit(
            "invite_password", str(user.id), *service.LOGIN_IDENTIFIER_LIMIT
        )
        if not tries.allowed:
            raise service.TooManyAttempts(tries.retry_after)
        if not await verify_password_async(password_hash, body.password):
            await record_platform_now(
                actor=Actor(user_id=user.id, ip=ip),
                action="invitation.accept",
                entity_type="user",
                entity_id=user.id,
                outcome="failure",
            )
            raise AppError(
                "invalid_credentials", "Enter the password for your existing SchoolOS account.", 401
            )
        await ratelimit.clear("invite_password", str(user.id))
    now = datetime.now(UTC)
    async with scoped_session(school_id=inv.school_id, user_id=user.id) as db:
        claimed = await db.execute(
            update(Invitation)
            .where(
                Invitation.id == inv.id,
                Invitation.accepted_at.is_(None),
                Invitation.revoked_at.is_(None),
                Invitation.superseded_at.is_(None),
                Invitation.expires_at > now,
            )
            .values(accepted_at=now)
        )
        if claimed.rowcount != 1:  # type: ignore[attr-defined]
            raise AppError(
                "invitation_invalid",
                "This invitation link is invalid or has expired. Ask your school for a new one.",
                404,
            )
        # Runs as the invitee (app.current_user_id = user.id): the memberships_guard trigger
        # lets only the member themself record acceptance.
        await db.execute(
            update(Membership)
            .where(Membership.id == inv.membership_id, Membership.accepted_at.is_(None))
            .values(accepted_at=now)
        )
        await db.execute(
            update(Membership)
            .where(Membership.id == inv.membership_id, Membership.status == "invited")
            .values(status="active")
        )
        record_tenant(
            db,
            school_id=inv.school_id,
            actor=Actor(user_id=user.id, ip=ip),
            action="invitation.accepted",
            entity_type="membership",
            entity_id=inv.membership_id,
            metadata={"role": inv.role},
        )
    async with scoped_session(scope="identity") as db:
        u = await db.get(User, user.id)
        assert u is not None
        cred = await credentials.for_write(db, u.id)
        if cred.password_hash is None and new_hash is not None:
            cred.password_hash = new_hash
            cred.password_changed_at = now
        if u.status == "invited":
            u.status = "active"
    await ratelimit.refund("invite_accept_ip", ip)
    return StatusMessage(status="accepted", message="Your account is ready. Sign in to continue.")


# ---- account tokens: activation and password reset ----------------------------------------------


async def _retire_account_tokens(db: AsyncSession, user_id: uuid.UUID, now: datetime) -> None:
    """Once a password is set, every other outstanding link for the account stops working."""
    await db.execute(
        update(AccountToken)
        .where(AccountToken.user_id == user_id, AccountToken.used_at.is_(None))
        .values(used_at=now)
    )


async def _use_account_token(token: str, purpose: str, password: str, ip: str) -> uuid.UUID:
    _weak(password)
    new_hash = await hash_password_async(password)
    now = datetime.now(UTC)
    async with scoped_session(scope="identity") as db:
        row = (
            await db.execute(
                select(AccountToken)
                .where(
                    AccountToken.token_hash == token_hash(token), AccountToken.purpose == purpose
                )
                .with_for_update()
            )
        ).scalar_one_or_none()
        if row is None or row.used_at is not None or row.expires_at <= now:
            raise AppError("token_invalid", "This link is invalid or has expired.", 404)
        row.used_at = now
        user = await db.get(User, row.user_id)
        assert user is not None
        if user.status == "suspended":
            raise AppError("token_invalid", "This link is invalid or has expired.", 404)
        cred = await credentials.for_write(db, user.id)
        cred.password_hash = new_hash
        cred.password_changed_at = now
        await _retire_account_tokens(db, user.id, now)
        if user.status == "invited":
            user.status = "active"
        await revoke_all_for_user(db, user.id, f"{purpose}_completed")
        record_platform(
            db,
            actor=Actor(user_id=user.id, ip=ip),
            action=f"auth.{purpose}.completed",
            entity_type="user",
            entity_id=user.id,
        )
        return user.id


@router.post("/account/activate", response_model=StatusMessage)
async def activate_account(body: TokenPassword, request: Request) -> StatusMessage:
    limited = await ratelimit.hit("token_use_ip", client_ip(request), 20, 3600)
    if not limited.allowed:
        raise service.TooManyAttempts(limited.retry_after)
    await _use_account_token(body.token, "activation", body.password, client_ip(request))
    await ratelimit.refund("token_use_ip", client_ip(request))
    return StatusMessage(status="activated", message="Your account is ready. Sign in to continue.")


@router.post("/password/reset", response_model=StatusMessage)
async def reset_password(body: TokenPassword, request: Request) -> StatusMessage:
    limited = await ratelimit.hit("token_use_ip", client_ip(request), 20, 3600)
    if not limited.allowed:
        raise service.TooManyAttempts(limited.retry_after)
    await _use_account_token(body.token, "password_reset", body.password, client_ip(request))
    await ratelimit.refund("token_use_ip", client_ip(request))
    return StatusMessage(
        status="password_reset",
        message="Your password was changed. Sign in with your new password.",
    )


@router.post("/password/forgot", status_code=status.HTTP_202_ACCEPTED, response_model=StatusMessage)
async def forgot_password(
    body: ForgotPassword, request: Request, background: BackgroundTasks
) -> StatusMessage:
    """Same response whether or not the email exists. Delivery happens after the response, so
    a slow email provider doesn't reveal which addresses have accounts."""
    ip = client_ip(request)
    email = body.email.strip().lower()
    for name, ident, limit, window in (
        ("forgot_ip", ip, 10, 3600),
        ("forgot_email", email, 3, 3600),
    ):
        r = await ratelimit.hit(name, ident, limit, window)
        if not r.allowed:
            raise service.TooManyAttempts(r.retry_after)
    reply = StatusMessage(
        status="sent_if_eligible", message="If an account uses this email, we've sent a reset link."
    )
    if get_settings().email_provider == "disabled":
        # Nothing can be sent, so don't create a token or claim that it was.
        return StatusMessage(
            status="unavailable",
            message="Reset links can't be emailed yet. Ask your school to reset your access.",
        )
    async with scoped_session(scope="identity") as db:
        user = (await db.execute(select(User).where(User.email == email))).scalar_one_or_none()
        if (
            user is None
            or user.status != "active"
            or not await credentials.has_password(db, user.id)
        ):
            return reply
        token = new_token()
        db.add(
            AccountToken(
                user_id=user.id,
                purpose="password_reset",
                token_hash=token_hash(token),
                expires_at=datetime.now(UTC) + PASSWORD_RESET_TTL,
            )
        )
        record_platform(
            db,
            actor=Actor(user_id=None, ip=ip),
            action="auth.password_reset.requested",
            entity_type="user",
            entity_id=user.id,
        )
        name = user.full_name
    link = f"{get_settings().web_app_url}/reset-password#token={token}"
    background.add_task(
        email_delivery.send_email,
        email,
        "Reset your SchoolOS password",
        f"Hello {name},\n\nReset your password: {link}\n"
        "This link expires in 30 minutes. If you didn't ask for this, ignore this email.",
    )
    return reply


@router.post("/password/change", response_model=StatusMessage)
async def change_password(
    body: ChangePassword,
    request: Request,
    response: Response,
    principal: Principal = Depends(get_principal),
) -> StatusMessage:
    limited = await ratelimit.hit("password_change", str(principal.user_id), 10, 3600)
    if not limited.allowed:
        raise service.TooManyAttempts(limited.retry_after)
    _weak(body.new_password)
    await reject_if_breached(body.new_password)
    wrong = AppError("invalid_credentials", "Your current password is incorrect.", 401)
    async with scoped_session(scope="identity", user_id=principal.user_id) as db:
        found = await credentials.get(db, principal.user_id)
        current_hash = found.password_hash if found else None
    if not await verify_password_async(current_hash, body.current_password):
        raise wrong
    new_hash = await hash_password_async(body.new_password)
    async with scoped_session(scope="identity", user_id=principal.user_id) as db:
        user = await db.get(User, principal.user_id)
        assert user is not None
        cred = await credentials.get(db, user.id, for_update=True)
        if cred is None or cred.password_hash != current_hash:  # changed meanwhile
            raise wrong
        now = datetime.now(UTC)
        cred.password_hash, cred.password_changed_at = new_hash, now
        await _retire_account_tokens(db, user.id, now)
        revoked = await revoke_all_for_user(
            db, user.id, "password_changed", except_session=principal.session_id
        )
        record_platform(
            db,
            actor=principal.actor(),
            action="auth.password.changed",
            entity_type="user",
            entity_id=user.id,
            metadata={"other_sessions_revoked": revoked},
        )
    return StatusMessage(
        status="password_changed", message="Password updated. Other devices were signed out."
    )


@router.post("/reauthenticate", response_model=StatusMessage)
async def reauthenticate(
    body: ReauthenticateRequest,
    principal: Principal = Depends(get_principal),
) -> StatusMessage:
    """Confirm current password or TOTP code to refresh step-up re-authentication window."""
    limited = await ratelimit.hit("reauth", str(principal.user_id), 10, 900)
    if not limited.allowed:
        raise service.TooManyAttempts(limited.retry_after)
    if not body.password and not body.totp_code:
        raise AppError("validation_error", "Provide your password or authenticator code.", 422)
    async with scoped_session(scope="identity", user_id=principal.user_id) as db:
        cred = await credentials.get(db, principal.user_id)
        verified = False
        if body.password and cred and cred.password_hash:
            verified = await verify_password_async(cred.password_hash, body.password)
        if not verified and body.totp_code and cred and cred.totp_secret_enc:
            secret = decrypt_secret(cred.totp_secret_enc, f"totp:{principal.user_id}")
            step = verify_totp(secret, body.totp_code, cred.totp_last_step)
            if step is not None:
                cred.totp_last_step = step
                verified = True
        if not verified:
            raise AppError(
                "invalid_credentials", "Verification failed. Check your credentials.", 401
            )
        now = datetime.now(UTC)
        await db.execute(
            update(AuthSession)
            .where(AuthSession.id == principal.session_id, AuthSession.user_id == principal.user_id)
            .values(last_reauth_at=now)
        )
        record_platform(
            db,
            actor=principal.actor(),
            action="auth.reauthenticated",
            entity_type="session",
            entity_id=principal.session_id,
        )
    return StatusMessage(status="reauthenticated", message="Identity confirmed.")
