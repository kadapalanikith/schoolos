"""Private encrypted object-storage abstraction (Workstream C).

Supports:
- `local_encrypted`: AES-256-GCM authenticated encryption at rest on local/mounted volume with
  per-object 96-bit random nonces and HKDF-derived 256-bit keys.
- `s3`: AWS S3 / S3-compatible private bucket with SSE-KMS (or AES256) encryption at rest.

All object keys are strictly validated against path traversal and prefixed by `<school_id>/`.
"""

import asyncio
import hashlib
import hmac
import os
import re
import time
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Protocol

import httpx
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import get_settings
from app.core.errors import AppError

_SAFE_KEY = re.compile(r"^[0-9a-f-]{36}/[0-9a-f-]{36}\.bin$")
_LOCAL_HEALTH_OK_AT: dict[Path, float] = {}


class StorageError(AppError):
    def __init__(self, detail: str = "File storage is temporarily unavailable.") -> None:
        super().__init__("storage_error", detail, 503)


@dataclass(frozen=True)
class StoredMeta:
    backend: str
    object_key: str
    encryption_key_id: str


class ObjectStorageBackend(Protocol):
    backend_name: str
    key_id: str

    async def put_object(
        self, school_id: uuid.UUID, object_id: uuid.UUID, data: bytes
    ) -> StoredMeta: ...
    async def get_object(self, object_key: str) -> bytes: ...
    async def delete_object(self, object_key: str) -> None: ...
    async def health_check(self) -> tuple[bool, str]: ...


def make_object_key(school_id: uuid.UUID, object_id: uuid.UUID) -> str:
    return f"{school_id}/{object_id}.bin"


def validate_object_key(object_key: str) -> str:
    if not _SAFE_KEY.match(object_key) or ".." in object_key or "\x00" in object_key:
        raise AppError("invalid_object_key", "Invalid storage object key.", 400)
    return object_key


def _derive_aes_key(secret: str, key_id: str) -> bytes:
    return hmac.new(
        secret.encode("utf-8"),
        f"schoolos-object-storage:{key_id}".encode(),
        hashlib.sha256,
    ).digest()


class LocalEncryptedStorage:
    """AES-256-GCM encrypted local object store for development, CI, and single-node deployments."""

    backend_name = "local_encrypted"

    def __init__(self, root_dir: str | Path, secret: str, key_id: str = "local-v1") -> None:
        self.root = Path(root_dir).resolve()
        self.key_id = key_id
        self._aes = AESGCM(_derive_aes_key(secret, key_id))
        self._last_health_ok_at: float = 0.0

    def _resolve_path(self, object_key: str) -> Path:
        validate_object_key(object_key)
        target = (self.root / object_key).resolve()
        if not target.is_relative_to(self.root):
            raise AppError("invalid_object_key", "Path traversal rejected.", 400)
        return target

    def _write_sync(self, path: Path, payload: bytes) -> None:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_suffix(f".{uuid.uuid4().hex}.tmp")
        tmp.write_bytes(payload)
        tmp.replace(path)

    async def put_object(
        self, school_id: uuid.UUID, object_id: uuid.UUID, data: bytes
    ) -> StoredMeta:
        key = make_object_key(school_id, object_id)
        path = self._resolve_path(key)
        try:
            nonce = os.urandom(12)
            ciphertext = self._aes.encrypt(nonce, data, key.encode("utf-8"))
            await asyncio.to_thread(self._write_sync, path, nonce + ciphertext)
        except OSError as exc:
            raise StorageError("Unable to store encrypted file.") from exc
        return StoredMeta(backend=self.backend_name, object_key=key, encryption_key_id=self.key_id)

    async def get_object(self, object_key: str) -> bytes:
        path = self._resolve_path(object_key)
        try:
            raw = await asyncio.to_thread(path.read_bytes)
        except FileNotFoundError as exc:
            raise StorageError("Stored file payload is missing.") from exc
        except OSError as exc:
            raise StorageError("Unable to read stored file.") from exc
        if len(raw) < 29:
            raise StorageError("Stored file payload is corrupted.")
        nonce, ciphertext = raw[:12], raw[12:]
        try:
            return self._aes.decrypt(nonce, ciphertext, object_key.encode("utf-8"))
        except Exception as exc:
            raise StorageError("Unable to decrypt stored file.") from exc

    async def delete_object(self, object_key: str) -> None:
        path = self._resolve_path(object_key)
        try:
            await asyncio.to_thread(path.unlink, True)
        except OSError as exc:
            raise StorageError("Unable to delete stored file.") from exc

    def _probe_sync(self) -> tuple[bool, str]:
        self.root.mkdir(parents=True, exist_ok=True)
        if not os.access(self.root, os.W_OK):
            return False, "local_encrypted unwritable"
        probe = self.root / f".healthcheck.{uuid.uuid4().hex}"
        probe.write_bytes(b"ok")
        probe.unlink(missing_ok=True)
        return True, "local_encrypted writable"

    async def health_check(self) -> tuple[bool, str]:
        now = time.monotonic()
        if now - _LOCAL_HEALTH_OK_AT.get(self.root, 0.0) < 5.0:
            return True, "local_encrypted writable"
        try:
            ok, detail = await asyncio.to_thread(self._probe_sync)
            if ok:
                _LOCAL_HEALTH_OK_AT[self.root] = now
            return ok, detail
        except OSError:
            return False, "local_encrypted unwritable"


class S3ObjectStorage:
    """AWS S3 / S3-compatible private bucket client with SSE-KMS / AES256 and SigV4."""

    backend_name = "s3"

    def __init__(
        self,
        *,
        bucket: str,
        region: str,
        access_key_id: str,
        secret_access_key: str,
        endpoint: str | None = None,
        kms_key_id: str | None = None,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self.bucket = bucket
        self.region = region
        self.access_key_id = access_key_id
        self.secret_access_key = secret_access_key
        self.endpoint = (endpoint or f"https://{bucket}.s3.{region}.amazonaws.com").rstrip("/")
        self.kms_key_id = kms_key_id
        self.key_id = kms_key_id or "aws:s3:AES256"
        self._transport = transport

    def _sign_headers(
        self, method: str, object_key: str, payload: bytes, extra_headers: dict[str, str]
    ) -> dict[str, str]:
        now = datetime.now(UTC)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = now.strftime("%Y%m%d")
        payload_hash = hashlib.sha256(payload).hexdigest()
        host = self.endpoint.split("://", 1)[1].split("/", 1)[0]
        canonical_uri = f"/{object_key}" if object_key else "/"
        headers = {
            "host": host,
            "x-amz-content-sha256": payload_hash,
            "x-amz-date": amz_date,
            **{k.lower(): v for k, v in extra_headers.items()},
        }
        signed_keys = sorted(headers)
        canonical_headers = "".join(f"{k}:{headers[k].strip()}\n" for k in signed_keys)
        signed_headers = ";".join(signed_keys)
        canonical_req = "\n".join(
            [method, canonical_uri, "", canonical_headers, signed_headers, payload_hash]
        )
        scope = f"{date_stamp}/{self.region}/s3/aws4_request"
        string_to_sign = "\n".join(
            [
                "AWS4-HMAC-SHA256",
                amz_date,
                scope,
                hashlib.sha256(canonical_req.encode()).hexdigest(),
            ]
        )

        def _sign(key: bytes, msg: str) -> bytes:
            return hmac.new(key, msg.encode(), hashlib.sha256).digest()

        k_date = _sign(f"AWS4{self.secret_access_key}".encode(), date_stamp)
        k_region = _sign(k_date, self.region)
        k_service = _sign(k_region, "s3")
        k_signing = _sign(k_service, "aws4_request")
        signature = hmac.new(k_signing, string_to_sign.encode(), hashlib.sha256).hexdigest()
        auth = (
            f"AWS4-HMAC-SHA256 Credential={self.access_key_id}/{scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        )
        return {
            **extra_headers,
            "x-amz-date": amz_date,
            "x-amz-content-sha256": payload_hash,
            "Authorization": auth,
        }

    async def put_object(
        self, school_id: uuid.UUID, object_id: uuid.UUID, data: bytes
    ) -> StoredMeta:
        key = make_object_key(school_id, object_id)
        extra = (
            {
                "x-amz-server-side-encryption": "aws:kms",
                "x-amz-server-side-encryption-aws-kms-key-id": self.kms_key_id,
            }
            if self.kms_key_id
            else {"x-amz-server-side-encryption": "AES256"}
        )
        headers = self._sign_headers("PUT", key, data, extra)
        try:
            async with httpx.AsyncClient(timeout=15.0, transport=self._transport) as client:
                resp = await client.put(f"{self.endpoint}/{key}", content=data, headers=headers)
                resp.raise_for_status()
        except Exception as exc:
            raise StorageError("S3 object upload failed.") from exc
        return StoredMeta(backend=self.backend_name, object_key=key, encryption_key_id=self.key_id)

    async def get_object(self, object_key: str) -> bytes:
        validate_object_key(object_key)
        headers = self._sign_headers("GET", object_key, b"", {})
        try:
            async with httpx.AsyncClient(timeout=15.0, transport=self._transport) as client:
                resp = await client.get(f"{self.endpoint}/{object_key}", headers=headers)
                resp.raise_for_status()
                return resp.content
        except Exception as exc:
            raise StorageError("S3 object download failed.") from exc

    async def delete_object(self, object_key: str) -> None:
        validate_object_key(object_key)
        headers = self._sign_headers("DELETE", object_key, b"", {})
        try:
            async with httpx.AsyncClient(timeout=15.0, transport=self._transport) as client:
                resp = await client.delete(f"{self.endpoint}/{object_key}", headers=headers)
                resp.raise_for_status()
        except Exception as exc:
            raise StorageError("S3 object deletion failed.") from exc

    async def health_check(self) -> tuple[bool, str]:
        headers = self._sign_headers("HEAD", "", b"", {})
        try:
            async with httpx.AsyncClient(timeout=5.0, transport=self._transport) as client:
                resp = await client.head(f"{self.endpoint}/", headers=headers)
                if resp.status_code < 500:
                    return True, f"s3 bucket {self.bucket} reachable"
                return False, f"s3 status {resp.status_code}"
        except Exception:
            return False, "s3 unreachable"


def get_storage_backend() -> ObjectStorageBackend:
    s = get_settings()
    if s.storage_backend == "s3":
        if not (
            s.storage_s3_bucket and s.storage_s3_access_key_id and s.storage_s3_secret_access_key
        ):
            raise StorageError("S3 storage credentials are not configured.")
        return S3ObjectStorage(
            bucket=s.storage_s3_bucket,
            region=s.storage_s3_region,
            access_key_id=s.storage_s3_access_key_id,
            secret_access_key=s.storage_s3_secret_access_key.get_secret_value(),
            endpoint=s.storage_s3_endpoint,
            kms_key_id=s.storage_kms_key_id,
        )
    return LocalEncryptedStorage(
        root_dir=s.storage_local_dir,
        secret=s.secret_key.get_secret_value(),
        key_id=s.storage_kms_key_id or "local-v1",
    )
