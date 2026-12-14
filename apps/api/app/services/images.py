"""Image metadata stripping for uploaded photos (student photos are personal data).

Phone cameras embed EXIF (GPS position, device, time) and XMP in photos. We remove those
blocks by walking the container structure — no pixel decoding, no image library, so no
decoder attack surface. Anything we can't parse confidently is rejected rather than stored
with its metadata.

- JPEG: drop APP1 to APP15 segments (EXIF, XMP, ICC profiles, vendor data) and COM comments;
  keep APP0 (JFIF), quantisation/Huffman tables, frame headers and the entropy-coded scan.
  (Without an ICC profile colours are shown as sRGB, which suits a student ID photo.)
- PNG: keep only critical chunks plus colour/transparency/physical-size ancillaries; drop
  eXIf, tEXt, zTXt, iTXt, tIME and everything else.
- WebP: drop EXIF and XMP chunks and clear their VP8X flags.
"""

import struct
import zlib


class ImageMetadataError(ValueError):
    """The image structure couldn't be parsed safely."""


def strip_metadata(data: bytes, content_type: str) -> bytes:
    if content_type == "image/jpeg":
        return _jpeg(data)
    if content_type == "image/png":
        return _png(data)
    if content_type == "image/webp":
        return _webp(data)
    raise ImageMetadataError(content_type)


def _jpeg(data: bytes) -> bytes:
    if data[:2] != b"\xff\xd8":
        raise ImageMetadataError("not a JPEG")
    out = bytearray(b"\xff\xd8")
    i = 2
    while i < len(data):
        if data[i] != 0xFF:
            raise ImageMetadataError("bad JPEG marker")
        while i < len(data) and data[i] == 0xFF:  # fill bytes
            i += 1
        if i >= len(data):
            raise ImageMetadataError("truncated JPEG")
        marker = data[i]
        i += 1
        if marker == 0xD9:  # EOI
            out += b"\xff\xd9"
            return bytes(out)
        if 0xD0 <= marker <= 0xD7 or marker == 0x01:  # standalone markers
            out += bytes((0xFF, marker))
            continue
        if i + 2 > len(data):
            raise ImageMetadataError("truncated JPEG")
        (length,) = struct.unpack(">H", data[i : i + 2])
        if length < 2 or i + length > len(data):
            raise ImageMetadataError("bad JPEG segment length")
        segment = data[i : i + length]
        i += length
        if 0xE1 <= marker <= 0xEF or marker == 0xFE:  # APP1..APP15, COM
            continue
        out += bytes((0xFF, marker)) + segment
        if marker == 0xDA:  # SOS: the rest is entropy-coded data up to EOI
            out += data[i:]
            return bytes(out)
    raise ImageMetadataError("JPEG has no image data")


_PNG_SIG = b"\x89PNG\r\n\x1a\n"
_PNG_KEEP = {b"IHDR", b"PLTE", b"IDAT", b"IEND", b"tRNS", b"gAMA", b"cHRM", b"sRGB", b"pHYs"}


def _png(data: bytes) -> bytes:
    if data[:8] != _PNG_SIG:
        raise ImageMetadataError("not a PNG")
    out = bytearray(_PNG_SIG)
    i = 8
    while i + 8 <= len(data):
        length, kind = struct.unpack(">I4s", data[i : i + 8])
        end = i + 12 + length
        if end > len(data):
            raise ImageMetadataError("truncated PNG chunk")
        chunk = data[i:end]
        if zlib.crc32(chunk[4:-4]) != struct.unpack(">I", chunk[-4:])[0]:
            raise ImageMetadataError("corrupt PNG chunk")
        if kind in _PNG_KEEP:
            out += chunk
        i = end
        if kind == b"IEND":
            return bytes(out)
    raise ImageMetadataError("PNG has no end")


def _webp(data: bytes) -> bytes:
    if len(data) < 12 or data[:4] != b"RIFF" or data[8:12] != b"WEBP":
        raise ImageMetadataError("not a WebP")
    body = bytearray()
    i = 12
    while i + 8 <= len(data):
        kind = data[i : i + 4]
        (length,) = struct.unpack("<I", data[i + 4 : i + 8])
        end = i + 8 + length + (length & 1)  # chunks are padded to even size
        if i + 8 + length > len(data):
            raise ImageMetadataError("truncated WebP chunk")
        chunk = bytearray(data[i:end])
        if kind in (b"EXIF", b"XMP "):
            i = end
            continue
        if kind == b"VP8X" and length >= 1:
            chunk[8] &= ~(0x08 | 0x04) & 0xFF  # clear the EXIF and XMP flags
        body += chunk
        i = end
    return b"RIFF" + struct.pack("<I", len(body) + 4) + b"WEBP" + bytes(body)
