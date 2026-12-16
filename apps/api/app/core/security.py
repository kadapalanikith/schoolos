"""Cryptographic primitives. Nothing here logs secrets, tokens or codes."""

import asyncio
import base64
import hashlib
import hmac
import os
import secrets
import time
from functools import lru_cache

import pyotp
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings

# Argon2id with RFC 9106 "low memory" parameters (64 MiB, t=3, p=4).
_hasher = PasswordHasher(time_cost=3, memory_cost=65536, parallelism=4)

PASSWORD_MIN_LENGTH = 10
PASSWORD_MAX_LENGTH = 128
# Small local deny-list of the most common passwords (an online breached-password
# check is a P4 enhancement). Compared case-insensitively.
_COMMON_PASSWORDS = frozenset(
    {
        "password",
        "password1",
        "password12",
        "password123",
        "1234567890",
        "12345678910",
        "qwertyuiop",
        "iloveyou12",
        "admin12345",
        "welcome123",
        "letmein123",
        "school1234",
        "schoolos123",
        "abcdefghij",
        "0987654321",
        "1111111111",
        "india12345",
        "teacher123",
        "principal1",
        "qwerty1234",
        "passw0rd12",
        "changeme12",
        "sunshine12",
        "football12",
    }
)


def password_problem(password: str) -> str | None:
    """Return a user-presentable problem with a new password, or None if acceptable."""
    if len(password) < PASSWORD_MIN_LENGTH:
        return f"Use at least {PASSWORD_MIN_LENGTH} characters."
    if len(password) > PASSWORD_MAX_LENGTH:
        return f"Use at most {PASSWORD_MAX_LENGTH} characters."
    if password.lower() in _COMMON_PASSWORDS or len(set(password)) < 4:
        return "This password is too easy to guess. Try a short phrase of several words."
    return None


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    """Constant-work verification: unknown users are checked against a dummy hash."""
    try:
        return (
            _hasher.verify(password_hash or _dummy_hash(), password) and password_hash is not None
        )
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


# Argon2 is deliberately slow and uses 64 MiB per call. It runs in a worker thread so it never
# blocks the event loop, and the semaphore bounds memory during a sign-in rush.
_hash_slots = asyncio.Semaphore(4)


async def verify_password_async(password_hash: str | None, password: str) -> bool:
    async with _hash_slots:
        return await asyncio.to_thread(verify_password, password_hash, password)


async def hash_password_async(password: str) -> str:
    async with _hash_slots:
        return await asyncio.to_thread(hash_password, password)


def password_needs_rehash(password_hash: str) -> bool:
    return _hasher.check_needs_rehash(password_hash)


@lru_cache
def _dummy_hash() -> str:
    return _hasher.hash(secrets.token_urlsafe(16))


# --- Key derivation ----------------------------------------------------------------------


@lru_cache
def derive_key(purpose: str) -> bytes:
    """Purpose-bound 32-byte subkey from the root secret (HMAC-SHA256 as a KDF)."""
    root = get_settings().secret_key.get_secret_value().encode()
    return hmac.new(root, b"schoolos-kdf:" + purpose.encode(), hashlib.sha256).digest()


def keyed_hash(purpose: str, *parts: str) -> str:
    """Fast keyed MAC for random tokens, one-time codes and lookup keys. Never for passwords:
    those go through hash_password (Argon2id)."""
    msg = "\x1f".join(parts).encode()
    return hmac.new(derive_key(purpose), msg, hashlib.sha256).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


# --- Opaque tokens (sessions, invitations, account tokens) ---------------------------------


def new_token(nbytes: int = 32) -> str:
    return secrets.token_urlsafe(nbytes)


def token_hash(token: str) -> str:
    """Only this hash is stored. Tokens are high-entropy, so HMAC-SHA256 is sufficient."""
    return keyed_hash("token", token)


# --- Secret encryption at rest (TOTP secrets) ------------------------------------------------


def encrypt_secret(plaintext: str, associated_data: str) -> str:
    nonce = os.urandom(12)
    ct = AESGCM(derive_key("secret-encryption")).encrypt(
        nonce, plaintext.encode(), associated_data.encode()
    )
    return base64.urlsafe_b64encode(nonce + ct).decode()


def decrypt_secret(token: str, associated_data: str) -> str:
    raw = base64.urlsafe_b64decode(token.encode())
    return (
        AESGCM(derive_key("secret-encryption"))
        .decrypt(raw[:12], raw[12:], associated_data.encode())
        .decode()
    )


# --- TOTP (RFC 6238) --------------------------------------------------------------------------


def new_totp_secret() -> str:
    return pyotp.random_base32()


def totp_uri(secret: str, account: str) -> str:
    return pyotp.TOTP(secret).provisioning_uri(name=account, issuer_name="SchoolOS")


def verify_totp(secret: str, code: str, last_used_step: int | None) -> int | None:
    """Verify a 6-digit TOTP allowing ±1 step of clock drift. Returns the matched time
    step, or None. A step <= last_used_step is rejected (replay protection)."""
    if not (len(code) == 6 and code.isdigit()):
        return None
    totp = pyotp.TOTP(secret)
    now_step = int(time.time()) // totp.interval
    for step in (now_step - 1, now_step, now_step + 1):
        if last_used_step is not None and step <= last_used_step:
            continue
        if constant_time_equals(totp.generate_otp(step), code):
            return step
    return None


# --- Phone numbers -----------------------------------------------------------------------------


class InvalidPhoneError(ValueError):
    pass


def normalize_phone(raw: str) -> str:
    """Normalise to E.164. Indian 10-digit mobiles (6-9 prefix) get +91."""
    digits = "".join(ch for ch in raw if ch.isdigit())
    has_plus = raw.strip().startswith("+")
    if not has_plus:
        if len(digits) == 11 and digits.startswith("0"):
            digits = digits[1:]
        if len(digits) == 10:
            digits = "91" + digits
        elif not (len(digits) == 12 and digits.startswith("91")):
            raise InvalidPhoneError("Enter a 10-digit mobile number.")
    if digits.startswith("91"):
        if len(digits) != 12 or digits[2] not in "6789":
            raise InvalidPhoneError("Enter a valid Indian mobile number.")
    elif not 8 <= len(digits) <= 15:
        raise InvalidPhoneError("Enter a valid mobile number with country code.")
    return "+" + digits


def mask_phone(e164: str) -> str:
    return f"{e164[:3]}******{e164[-4:]}" if len(e164) > 7 else "******"


def mask_email(email: str) -> str:
    local, _, domain = email.partition("@")
    return f"{local[:1]}***@{domain}" if domain else "***"
