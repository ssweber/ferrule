"""Make the bytes of small picture files for the tests."""

from __future__ import annotations

import base64
import struct
import zlib
from collections.abc import Mapping

SECRET = b"SECRET PLACE"
"""A text that stands in the metadata of a picture, and that no page may have."""

PNG = b"\x89PNG\r\n\x1a\n"
_SAMPLES = {0: 1, 2: 3, 3: 1, 4: 2, 6: 4}

# Three JPEG files of 16 by 8 pixels, blue on the left and red on the right.
BASELINE = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDABsSFBcUERsXFhceHBsgKEIrKCUlKFE6PTBCYFVlZF9VXVtqeJmBanGQ"
    "c1tdhbWGkJ6jq62rZ4C8ybqmx5moq6T/2wBDARweHigjKE4rK06kbl1upKSkpKSkpKSkpKSkpKSkpKSkpKSkpKSk"
    "pKSkpKSkpKSkpKSkpKSkpKSkpKSkpKSkpKT/wAARCAAIABADASIAAhEBAxEB/8QAFgABAQEAAAAAAAAAAAAAAAAA"
    "AAMF/8QAFBABAAAAAAAAAAAAAAAAAAAAAP/EABUBAQEAAAAAAAAAAAAAAAAAAAME/8QAFxEAAwEAAAAAAAAAAAAA"
    "AAAAAARCgf/aAAwDAQACEQMRAD8AzVAO7OlCVYf/2Q=="
)
PROGRESSIVE = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDABsSFBcUERsXFhceHBsgKEIrKCUlKFE6PTBCYFVlZF9VXVtqeJmBanGQ"
    "c1tdhbWGkJ6jq62rZ4C8ybqmx5moq6T/2wBDARweHigjKE4rK06kbl1upKSkpKSkpKSkpKSkpKSkpKSkpKSkpKSk"
    "pKSkpKSkpKSkpKSkpKSkpKSkpKSkpKSkpKT/wgARCAAIABADASIAAhEBAxEB/8QAFgABAQEAAAAAAAAAAAAAAAAA"
    "AAIE/8QAFQEBAQAAAAAAAAAAAAAAAAAAAgP/2gAMAwEAAhADEAAAAc1Dp//EABQQAQAAAAAAAAAAAAAAAAAAABD/"
    "2gAIAQEAAQUCP//EABYRAAMAAAAAAAAAAAAAAAAAAAADQf/aAAgBAwEBPwFNP//EABYRAAMAAAAAAAAAAAAAAAAA"
    "AAADQf/aAAgBAgEBPwF0P//EABQQAQAAAAAAAAAAAAAAAAAAABD/2gAIAQEABj8CP//EABQQAQAAAAAAAAAAAAAA"
    "AAAAABD/2gAIAQEAAT8hP//aAAwDAQACAAMAAAAQC//EABURAQEAAAAAAAAAAAAAAAAAAADB/9oACAEDAQE/EJP/"
    "xAAVEQEBAAAAAAAAAAAAAAAAAAAAwf/aAAgBAgEBPxCz/8QAFBABAAAAAAAAAAAAAAAAAAAAEP/aAAgBAQABPxA/"
    "/9k="
)
GRAY = base64.b64decode(
    "/9j/4AAQSkZJRgABAQAAAQABAAD/2wBDABsSFBcUERsXFhceHBsgKEIrKCUlKFE6PTBCYFVlZF9VXVtqeJmBanGQ"
    "c1tdhbWGkJ6jq62rZ4C8ybqmx5moq6T/wAALCAAIABABAREA/8QAFQABAQAAAAAAAAAAAAAAAAAAAwX/xAAUEAEA"
    "AAAAAAAAAAAAAAAAAAAA/9oACAEBAAA/AJpH/9k="
)


def chunk(kind: bytes, body: bytes) -> bytes:
    """Return one chunk of a PNG."""
    return struct.pack(">I", len(body)) + kind + body + struct.pack(">I", zlib.crc32(kind + body))


def rows(width: int, height: int, color: int, bits: int) -> list[bytes]:
    """Return the samples of each row of `png()`."""
    size = (width * _SAMPLES[color] * bits + 7) // 8
    # The samples of a palette of four colors stay under 4, for each number of bits.
    fill = (
        [0x00] if color == 3 and bits == 1 else [0x11, 0x00] if color == 3 else [0x35, 0xC7, 0x0A]
    )
    return [bytes(fill[(y + n) % len(fill)] for n in range(size)) for y in range(height)]


def png(
    width: int = 16,
    height: int = 8,
    color: int = 2,
    bits: int = 8,
    *,
    interlace: int = 0,
    extra: Mapping[bytes, bytes] | None = None,
    split: bool = False,
) -> bytes:
    """Return a PNG of *width* by *height* pixels, with the chunks *extra* before its pixels.

    *color* is the color type: 0 is gray, 2 is RGB, 3 has a palette, and 4
    and 6 have an alpha channel. The pixels stand in one chunk, or in two
    when *split* is True.
    """
    head = struct.pack(">IIBBBBB", width, height, bits, color, 0, 0, interlace)
    # Every other row has the filter "up", so a reader has to undo the filters.
    raw, before = b"", bytes(len(rows(width, 1, color, bits)[0]))
    for y, row in enumerate(rows(width, height, color, bits)):
        up = bytes((a - b) % 256 for a, b in zip(row, before, strict=True))
        raw += b"\2" + up if y % 2 else b"\0" + row
        before = row
    packed = zlib.compress(raw)
    parts = [chunk(b"IHDR", head)]
    parts += [chunk(kind, body) for kind, body in (extra or {}).items()]
    if color == 3:
        parts.append(chunk(b"PLTE", b"\xff\xff\xff\xc8\x1e\x1e"))
    pixels = [packed[:9], packed[9:]] if split else [packed]
    parts += [chunk(b"IDAT", part) for part in pixels]
    return PNG + b"".join(parts) + chunk(b"IEND", b"")


def exif(turn: int, order: str = ">") -> bytes:
    """Return EXIF data with the orientation *turn* and a text, in the byte *order* of `struct`."""
    start = (b"MM\0*" if order == ">" else b"II*\0") + struct.pack(order + "I", 8)
    text = struct.pack(order + "HHII", 0x010E, 2, len(SECRET), 8 + 2 + 24 + 4)
    tag = struct.pack(order + "HHIHH", 0x0112, 3, 1, turn, 0)
    return start + struct.pack(order + "H", 2) + text + tag + bytes(4) + SECRET


def segment(marker: int, body: bytes) -> bytes:
    """Return one segment of a JPEG."""
    return bytes([0xFF, marker]) + struct.pack(">H", len(body) + 2) + body


def with_segments(jpeg: bytes, *segments: bytes) -> bytes:
    """Return *jpeg* with *segments* before its other segments."""
    return jpeg[:2] + b"".join(segments) + jpeg[2:]


def turned(turn: int, order: str = ">", jpeg: bytes = BASELINE) -> bytes:
    """Return *jpeg* with EXIF data that states the orientation *turn*."""
    return with_segments(jpeg, segment(0xE1, b"Exif\0\0" + exif(turn, order)))


def profile(space: bytes = b"RGB ", version: int = 2) -> bytes:
    """Return the head of an ICC profile, and a few bytes after it."""
    head = struct.pack(">I4sB3x4s4s4s", 140, b"none", version, b"mntr", space, b"XYZ ")
    return (head.ljust(36, b"\0") + b"acsp").ljust(140, b"\x01")
