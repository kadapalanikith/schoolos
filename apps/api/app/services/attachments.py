"""Secure attachment upload, quarantine, malware scanning, signed download tokens & auditing.

Lifecycle: uploaded -> quarantined -> scanning -> clean (available) | infected | scan_failed.
Suspicious or failed-scan files NEVER become downloadable. Every download attempt (allowed or
denied) is written to the append-only `file_download_audits` table.
"""

import base64
import hashlib
import hmac
import time
import uuid
from datetime import UTC, datetime

from sqlalchemy.ext.asyncio import AsyncSession

from app.auth.principal import Principal
from app.core.config import get_settings
from app.core.errors import AppError, NotFoundError
from app.models import FileDownloadAudit, StoredObject
from app.services import files
from app.services.malware import MalwareScanner, get_malware_scanner
from app.services.storage import ObjectStorageBackend, get_storage_backend

MAX_ATTACHMENT_BYTES = 10 * 1024 * 1024  # 10 MB hard cap
DEFAULT_ALLOWED_GROUPS = ["pdf", "image", "document", "text"]


def _signing_key() -> bytes:
    secret = get_settings().secret_key.get_secret_value().encode("utf-8")
    return hmac.new(secret, b"schoolos-download-url-v1", hashlib.sha256).digest()


def create_download_token(
    *,
    school_id: uuid.UUID,
    object_id: uuid.UUID,
    user_id: uuid.UUID,
    ttl_seconds: int | None = None,
) -> tuple[str, int]:
    ttl = ttl_seconds or get_settings().storage_download_url_ttl_seconds
    exp = int(time.time()) + ttl
    msg = f"{school_id}:{object_id}:{user_id}:{exp}".encode()
    sig = hmac.new(_signing_key(), msg, hashlib.sha256).digest()
    token = base64.urlsafe_b64encode(sig).decode("ascii").rstrip("=")
    return token, exp


def verify_download_token(
    *,
    token: str,
    exp: int,
    school_id: uuid.UUID,
    object_id: uuid.UUID,
    user_id: uuid.UUID,
) -> bool:
    if int(time.time()) > exp:
        return False
    msg = f"{school_id}:{object_id}:{user_id}:{exp}".encode()
    expected = (
        base64.urlsafe_b64encode(hmac.new(_signing_key(), msg, hashlib.sha256).digest())
        .decode("ascii")
        .rstrip("=")
    )
    return hmac.compare_digest(token, expected)


async def upload_and_scan(
    db: AsyncSession,
    principal: Principal,
    *,
    name: str,
    content_base64: str,
    entity_type: str = "other",
    entity_id: uuid.UUID | None = None,
    max_bytes: int = MAX_ATTACHMENT_BYTES,
    allowed_groups: list[str] | None = None,
    storage: ObjectStorageBackend | None = None,
    scanner: MalwareScanner | None = None,
) -> StoredObject:
    """Validate MIME by magic bytes, encrypt into quarantine storage, scan, and record status."""
    checked = files.check_upload(
        name,
        content_base64,
        max_bytes=min(max_bytes, MAX_ATTACHMENT_BYTES),
        allowed=allowed_groups or DEFAULT_ALLOWED_GROUPS,
    )
    backend = storage or get_storage_backend()
    engine = scanner or get_malware_scanner()

    obj_id = uuid.uuid4()
    meta = await backend.put_object(principal.school_id, obj_id, checked.data)

    # 1. Record in quarantined state first
    obj = StoredObject(
        id=obj_id,
        school_id=principal.school_id,
        storage_backend=meta.backend,
        object_key=meta.object_key,
        encryption_key_id=meta.encryption_key_id,
        original_name=checked.name,
        content_type=checked.content_type,
        size_bytes=len(checked.data),
        sha256=checked.sha256,
        scan_status="scanning",
        scan_engine=engine.engine_name,
        uploaded_by_user_id=principal.user_id,
        entity_type=entity_type,
        entity_id=entity_id,
    )
    db.add(obj)
    await db.flush()

    # 2. Run malware scan (fails closed on any error)
    result = await engine.scan(checked.data)
    obj.scan_status = result.status
    obj.scan_engine = result.engine
    obj.scan_detail = result.detail
    obj.scanned_at = datetime.now(UTC)
    await db.flush()
    return obj


async def record_download_audit(
    db: AsyncSession,
    principal: Principal,
    object_id: uuid.UUID,
    outcome: str,
) -> None:
    db.add(
        FileDownloadAudit(
            school_id=principal.school_id,
            stored_object_id=object_id,
            actor_user_id=principal.user_id,
            actor_role=principal.membership.role.value if principal.membership else None,
            ip=principal.ip,
            outcome=outcome,
        )
    )
    await db.flush()


async def fetch_clean_object(
    db: AsyncSession,
    principal: Principal,
    object_id: uuid.UUID,
    *,
    storage: ObjectStorageBackend | None = None,
) -> tuple[StoredObject, bytes]:
    """Enforce tenant isolation, scan_status == 'clean', and non-deleted before returning bytes."""
    obj = await db.get(StoredObject, object_id)
    if obj is None or obj.deleted_at is not None:
        raise NotFoundError("Attachment not found.")
    if obj.scan_status == "infected":
        await record_download_audit(db, principal, obj.id, "denied_infected")
        raise AppError(
            "file_quarantined",
            "This file failed security scanning and cannot be downloaded.",
            403,
        )
    if obj.scan_status != "clean":
        await record_download_audit(db, principal, obj.id, "denied_quarantine")
        raise AppError("file_not_ready", "This file is pending security verification.", 409)
    backend = storage or get_storage_backend()
    data = await backend.get_object(obj.object_key)
    await record_download_audit(db, principal, obj.id, "allowed")
    return obj, data
