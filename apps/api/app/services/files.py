"""Validation of uploaded assignment files.

The type is decided from the bytes, never from the name or a claimed content type. Images lose
their metadata (GPS position, device). Office files with macros are refused. Files are only
ever served as downloads, never rendered inline (see api/v1/assignments.py). There is no
malware scanner in this release: docs/academics/M3_SECURITY_REVIEW.md records that limit."""

import base64
import binascii
import hashlib
import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass

from app.core.errors import AppError
from app.services import images

TYPES: dict[str, tuple[str, str]] = {
    # content type -> (group a school can allow, file extension)
    "application/pdf": ("pdf", ".pdf"),
    "image/jpeg": ("image", ".jpg"),
    "image/png": ("image", ".png"),
    "image/webp": ("image", ".webp"),
    "application/vnd.openxmlformats-officedocument.wordprocessingml.document": (
        "document",
        ".docx",
    ),
    "application/vnd.openxmlformats-officedocument.presentationml.presentation": (
        "document",
        ".pptx",
    ),
    "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet": ("document", ".xlsx"),
    "text/plain": ("text", ".txt"),
}
_OFFICE = {
    "word/document.xml": ".docx",
    "ppt/presentation.xml": ".pptx",
    "xl/workbook.xml": ".xlsx",
}
_BY_EXTENSION = {ext: ct for ct, (_, ext) in TYPES.items()}
GROUP_LABELS = {
    "pdf": "PDF",
    "image": "JPEG, PNG or WebP images",
    "document": "Word, PowerPoint or Excel files",
    "text": "plain text",
}


@dataclass(frozen=True)
class CheckedFile:
    name: str
    content_type: str
    data: bytes
    sha256: str


def sniff(data: bytes) -> str | None:
    if data[:5] == b"%PDF-":
        return "application/pdf"
    if data[:3] == b"\xff\xd8\xff":
        return "image/jpeg"
    if data[:8] == b"\x89PNG\r\n\x1a\n":
        return "image/png"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if data[:4] == b"PK\x03\x04":
        return _office(data)
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:
        return None
    if any(ord(c) < 32 and c not in "\t\n\r\f" for c in text):
        return None
    # Markup could be opened by a browser from the download folder: not "plain text".
    if re.search(r"<\s*(!doctype|html|script|svg|\?xml)", text[:4096], re.IGNORECASE):
        return None
    return "text/plain"


def _office(data: bytes) -> str | None:
    """Reads only the archive's directory (nothing is decompressed, so no zip bombs)."""
    try:
        with zipfile.ZipFile(io.BytesIO(data)) as z:
            names = {n.lower() for n in z.namelist()}
    except (zipfile.BadZipFile, ValueError, NotImplementedError):
        return None
    if "[content_types].xml" not in names:
        return None
    if any(n.endswith("vbaproject.bin") or "/activex/" in n for n in names):
        raise AppError(
            "file_has_macros", "Files with macros aren't accepted. Save a copy without them.", 422
        )
    for member, ext in _OFFICE.items():
        if member in names:
            return _BY_EXTENSION[ext]
    return None


def clean_name(name: str, extension: str) -> str:
    """A safe display name whose extension matches the real type."""
    name = unicodedata.normalize("NFC", name).replace("\\", "/").rsplit("/", 1)[-1]
    name = "".join(
        c for c in name if unicodedata.category(c)[0] != "C" and c not in '<>:"|?*%'
    ).strip(" .")
    stem = name.rsplit(".", 1)[0] if "." in name else name
    return f"{stem.strip(' .')[:120] or 'file'}{extension}"


def check_upload(
    name: str, content_base64: str, *, max_bytes: int, allowed: list[str]
) -> CheckedFile:
    try:
        data = base64.b64decode(content_base64.split(",")[-1], validate=True)
    except (ValueError, binascii.Error) as exc:
        raise AppError("invalid_file", "The file couldn't be read.", 422) from exc
    if not data:
        raise AppError("invalid_file", "The file is empty.", 422)
    if len(data) > max_bytes:
        raise AppError("file_too_large", f"Files can be at most {max_bytes // 1_048_576} MB.", 422)
    content_type = sniff(data)
    group = TYPES[content_type][0] if content_type else None
    if content_type is None or group not in allowed:
        wanted = ", ".join(GROUP_LABELS[g] for g in GROUP_LABELS if g in allowed)
        raise AppError(
            "file_type_not_allowed", f"This file type isn't accepted. Use: {wanted}.", 422
        )
    if group == "image":
        try:
            data = images.strip_metadata(data, content_type)
        except images.ImageMetadataError as exc:
            raise AppError("invalid_file", "The image couldn't be read.", 422) from exc
    return CheckedFile(
        clean_name(name, TYPES[content_type][1]),
        content_type,
        data,
        hashlib.sha256(data).hexdigest(),
    )
