"""M5 Secure attachment storage, scanning status, signed download URLs, and streaming endpoints."""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field

from app.api.v1.school import tenant
from app.auth.principal import Principal, require
from app.core.errors import AppError, ForbiddenError, NotFoundError
from app.models import StoredObject
from app.services import attachments
from app.services.audit import record_tenant
from app.services.storage import get_storage_backend

router = APIRouter(prefix="/attachments", tags=["secure attachments"])


class AttachmentUploadIn(BaseModel):
    file_name: str = Field(min_length=1, max_length=255)
    content_base64: str = Field(min_length=4)
    entity_type: str = Field(
        default="other", pattern="^(academic_file|communication_file|student_photo|other)$"
    )
    entity_id: uuid.UUID | None = None


class AttachmentOut(BaseModel):
    id: uuid.UUID
    file_name: str
    content_type: str
    size_bytes: int
    sha256: str
    storage_backend: str
    scan_status: str
    scan_engine: str
    scan_detail: str | None
    scanned_at: datetime | None
    created_at: datetime


class SignedDownloadOut(BaseModel):
    download_url: str
    expires_at: int


def _to_out(obj: StoredObject) -> AttachmentOut:
    return AttachmentOut(
        id=obj.id,
        file_name=obj.original_name,
        content_type=obj.content_type,
        size_bytes=obj.size_bytes,
        sha256=obj.sha256,
        storage_backend=obj.storage_backend,
        scan_status=obj.scan_status,
        scan_engine=obj.scan_engine,
        scan_detail=obj.scan_detail,
        scanned_at=obj.scanned_at,
        created_at=obj.created_at,
    )


@router.post("", response_model=AttachmentOut, status_code=201)
async def upload_attachment(
    body: AttachmentUploadIn,
    principal: Principal = Depends(require()),
) -> AttachmentOut:
    if principal.membership is None:
        raise ForbiddenError("Choose a school to upload attachments.")
    async with tenant(principal) as db:
        obj = await attachments.upload_and_scan(
            db,
            principal,
            name=body.file_name,
            content_base64=body.content_base64,
            entity_type=body.entity_type,
            entity_id=body.entity_id,
        )
        record_tenant(
            db,
            school_id=principal.school_id,
            actor=principal.actor(),
            action="attachment.uploaded",
            entity_type="stored_object",
            entity_id=obj.id,
            metadata={"scan_status": obj.scan_status, "size_bytes": obj.size_bytes},
        )
        return _to_out(obj)


_ATTACHMENT_STAFF_PERMS = frozenset(
    {"school.settings.manage", "notices.manage", "assignments.read.school"}
)


def _can_access_object(principal: Principal, obj: StoredObject) -> bool:
    return obj.uploaded_by_user_id == principal.user_id or bool(
        _ATTACHMENT_STAFF_PERMS & principal.permissions
    )


@router.get("/{object_id}", response_model=AttachmentOut)
async def get_attachment_meta(
    object_id: uuid.UUID,
    principal: Principal = Depends(require()),
) -> AttachmentOut:
    async with tenant(principal) as db:
        obj = await db.get(StoredObject, object_id)
        if obj is None or obj.deleted_at is not None:
            raise NotFoundError("Attachment not found.")
        if not _can_access_object(principal, obj):
            raise ForbiddenError("You do not have permission to access this attachment.")
        return _to_out(obj)


@router.post("/{object_id}/download-url", response_model=SignedDownloadOut)
async def issue_download_url(
    object_id: uuid.UUID,
    principal: Principal = Depends(require()),
) -> SignedDownloadOut:
    async with tenant(principal) as db:
        obj = await db.get(StoredObject, object_id)
        if obj is None or obj.deleted_at is not None:
            raise NotFoundError("Attachment not found.")
        if not _can_access_object(principal, obj):
            await attachments.record_download_audit(db, principal, obj.id, "denied_permission")
            raise ForbiddenError("You do not have permission to download this attachment.")
        if obj.scan_status == "infected":
            await attachments.record_download_audit(db, principal, obj.id, "denied_infected")
            raise AppError("file_quarantined", "This file failed security scanning.", 403)
        if obj.scan_status != "clean":
            await attachments.record_download_audit(db, principal, obj.id, "denied_quarantine")
            raise AppError("file_not_ready", "This file is still pending scan completion.", 409)
        token, exp = attachments.create_download_token(
            school_id=principal.school_id,
            object_id=obj.id,
            user_id=principal.user_id,
        )
        return SignedDownloadOut(
            download_url=f"/api/v1/attachments/{obj.id}/download?token={token}&exp={exp}",
            expires_at=exp,
        )


@router.get("/{object_id}/download")
async def download_attachment(
    object_id: uuid.UUID,
    token: str = Query(..., min_length=16),
    exp: int = Query(...),
    principal: Principal = Depends(require()),
) -> Response:
    async with tenant(principal) as db:
        if not attachments.verify_download_token(
            token=token,
            exp=exp,
            school_id=principal.school_id,
            object_id=object_id,
            user_id=principal.user_id,
        ):
            obj = await db.get(StoredObject, object_id)
            if obj is not None:
                await attachments.record_download_audit(db, principal, obj.id, "denied_expired")
            raise AppError("invalid_download_token", "Download link is invalid or expired.", 403)
        obj = await db.get(StoredObject, object_id)
        if obj is None or obj.deleted_at is not None:
            raise NotFoundError("Attachment not found.")
        if not _can_access_object(principal, obj):
            await attachments.record_download_audit(db, principal, obj.id, "denied_permission")
            raise ForbiddenError("You do not have permission to download this attachment.")
        obj, data = await attachments.fetch_clean_object(db, principal, object_id)
        safe_name = obj.original_name.replace('"', "")
        return Response(
            content=data,
            media_type=obj.content_type,
            headers={
                "Content-Disposition": f'attachment; filename="{safe_name}"',
                "Cache-Control": "private, no-store",
            },
        )


@router.delete("/{object_id}", status_code=204)
async def delete_attachment(
    object_id: uuid.UUID,
    principal: Principal = Depends(require("school.settings.manage")),
) -> Response:
    async with tenant(principal) as db:
        obj = await db.get(StoredObject, object_id)
        if obj is None or obj.deleted_at is not None:
            raise NotFoundError("Attachment not found.")
        obj.deleted_at = datetime.now(UTC)
        await get_storage_backend().delete_object(obj.object_key)
        record_tenant(
            db,
            school_id=principal.school_id,
            actor=principal.actor(),
            action="attachment.deleted",
            entity_type="stored_object",
            entity_id=obj.id,
        )
    return Response(status_code=204)
