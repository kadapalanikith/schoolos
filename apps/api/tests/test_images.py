"""Photo metadata stripping: GPS/device metadata never reaches storage."""

import struct
import zlib

import pytest

from app.services.images import ImageMetadataError, strip_metadata

SECRET = b"GPSLatitude 14.1167N Kadiri"


def _seg(marker: int, payload: bytes) -> bytes:
    return bytes((0xFF, marker)) + struct.pack(">H", len(payload) + 2) + payload


def _jpeg() -> bytes:
    return (
        b"\xff\xd8"
        + _seg(0xE0, b"JFIF\x00\x01\x01\x00\x00\x01\x00\x01\x00\x00")
        + _seg(0xE1, b"Exif\x00\x00" + SECRET)
        + _seg(0xE1, b"http://ns.adobe.com/xap/1.0/\x00" + SECRET)
        + _seg(0xFE, b"comment " + SECRET)
        + _seg(0xDB, b"\x00" + bytes(64))
        + _seg(0xC0, b"\x08\x00\x01\x00\x01\x01\x01\x11\x00")
        + _seg(0xDA, b"\x01\x01\x00\x00\x3f\x00")
        + b"\x12\x34\xff\x00\x56"
        + b"\xff\xd9"
    )


def _chunk(kind: bytes, payload: bytes) -> bytes:
    return (
        struct.pack(">I", len(payload))
        + kind
        + payload
        + struct.pack(">I", zlib.crc32(kind + payload))
    )


def _png() -> bytes:
    return (
        b"\x89PNG\r\n\x1a\n"
        + _chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + _chunk(b"tEXt", b"Comment\x00" + SECRET)
        + _chunk(b"eXIf", SECRET)
        + _chunk(b"IDAT", zlib.compress(b"\x00\x00\x00\x00"))
        + _chunk(b"IEND", b"")
    )


def _riff(kind: bytes, payload: bytes) -> bytes:
    return kind + struct.pack("<I", len(payload)) + payload + (b"\x00" if len(payload) & 1 else b"")


def _webp() -> bytes:
    body = (
        _riff(b"VP8X", bytes((0x08 | 0x04, 0, 0, 0)) + bytes(6))
        + _riff(b"VP8L", b"\x2f\x00\x00\x00\x00")
        + _riff(b"EXIF", SECRET)
        + _riff(b"XMP ", SECRET)
    )
    return b"RIFF" + struct.pack("<I", len(body) + 4) + b"WEBP" + body


@pytest.mark.parametrize(
    ("make", "kind"), [(_jpeg, "image/jpeg"), (_png, "image/png"), (_webp, "image/webp")]
)
def test_metadata_is_removed_and_image_kept(make, kind) -> None:  # type: ignore[no-untyped-def]
    original = make()
    assert SECRET in original
    clean = strip_metadata(original, kind)
    assert SECRET not in clean
    assert len(clean) < len(original)
    assert strip_metadata(clean, kind) == clean  # idempotent: nothing more to remove


def test_jpeg_keeps_image_segments_and_scan() -> None:
    clean = strip_metadata(_jpeg(), "image/jpeg")
    assert clean.startswith(b"\xff\xd8\xff\xe0") and clean.endswith(b"\x12\x34\xff\x00\x56\xff\xd9")
    assert b"\xff\xdb" in clean and b"\xff\xc0" in clean


def test_webp_flags_and_size_are_rewritten() -> None:
    clean = strip_metadata(_webp(), "image/webp")
    assert struct.unpack("<I", clean[4:8])[0] == len(clean) - 8
    assert clean[20] & 0x0C == 0  # EXIF/XMP flags cleared in VP8X


@pytest.mark.parametrize(
    ("data", "kind"),
    [
        (b"\xff\xd8\xff\xe1\xff\xff" + SECRET, "image/jpeg"),  # segment longer than the file
        (_png()[:-6], "image/png"),  # truncated
        (_png().replace(b"IDAT", b"IDAx"), "image/png"),  # CRC mismatch
        (b"RIFF\x00\x00\x00\x00WEBPVP8X\xff\xff\x00\x00", "image/webp"),
    ],
)
def test_malformed_images_are_rejected_not_stored(data: bytes, kind: str) -> None:
    with pytest.raises(ImageMetadataError):
        strip_metadata(data, kind)


@pytest.mark.parametrize(
    "tiff_bytes",
    [
        b"II*\x00\x08\x00\x00\x00\x00\x00",  # Little-endian TIFF header
        b"MM\x00*\x00\x00\x00\x08\x00\x00",  # Big-endian TIFF header
    ],
)
def test_tiff_uploads_are_rejected_before_pillow(tiff_bytes: bytes) -> None:
    """CVE-2026-137940 mitigation check: TIFF inputs are rejected by magic-byte sniffing and
    never accepted as photos or communication/academic attachments."""
    import base64

    from app.core.errors import AppError
    from app.services.files import check_upload

    with pytest.raises(ImageMetadataError):
        strip_metadata(tiff_bytes, "image/tiff")
    with pytest.raises(AppError) as exc:
        check_upload(
            "scan.tiff",
            base64.b64encode(tiff_bytes).decode(),
            max_bytes=5_000_000,
            allowed=["pdf", "image", "document", "text"],
        )
    assert exc.value.code == "file_type_not_allowed"
