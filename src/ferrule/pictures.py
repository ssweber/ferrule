"""Read a PNG or a JPEG that a sheet shows.

`read_picture(data, name)` returns a `Png` or a `Jpeg`, or a `Refused` that
says why ferrule can't draw the file and what to do. The bytes decide the
type, and the name of the file does not. Code past this module trusts the
picture and never looks at the file again.

An SVG page embeds the file (`Picture.file`), and a PDF page holds the
compressed pixels as they are. ferrule never packs pixels itself, because two
versions of Python can compress the same data to different bytes. So it
refuses a PNG with transparency or an interlace, which a PDF can't hold as it
is. It also refuses a JPEG in CMYK or of a rare kind, because viewers differ
in how they draw one. ferrule unpacks the pixels of a PNG only to
check that all of them are there. It does not check the pixels of a JPEG.

A photo from a phone holds the place where it was taken, and a package goes
to other people. So `Picture.file` has only the parts that a viewer needs to
draw the picture: the pixels, the color profile and what says how to read the
colors. The EXIF data, the XMP data, the comments, the preview pictures and
anything after the end of the picture stay out.

Both pages show the same colors. A picture keeps its color profile, and a
viewer shows a picture with no profile as sRGB. The other chunks of a PNG that
state colors, such as gAMA, stay out of both pages. Programs differ in how
they read a JPEG that has two markers for its colors, or none, so
`Picture.file` has one where it matters.

The EXIF data can say that a viewer has to turn the picture. `Picture.turn`
keeps that, and both writers turn the picture by it (`Picture.matrix`). The
embedded file no longer says it, so no viewer turns the picture a second time.
"""

from __future__ import annotations

import re
import zlib
from dataclasses import dataclass, field
from typing import ClassVar, Literal, TypeAlias

LEAST_PPI = 100
"""The fewest pixels per inch that a picture prints at."""

Matrix: TypeAlias = tuple[int, int, int, int, int, int]
"""(a, b, c, d, e, f): the point (u, v) of a stored picture shows at (a*u + c*v + e, b*u + d*v + f).

Both points count from the top left corner, and the picture is 1 wide and 1 high."""

# How a viewer turns the stored picture, by the orientation tag of the EXIF data. The tag says
# which sides of the upright picture the first stored row and the first stored column are.
_TURNS: dict[int, Matrix] = {
    1: (1, 0, 0, 1, 0, 0),  # the top and the left: upright as it is
    2: (-1, 0, 0, 1, 1, 0),  # the top and the right
    3: (-1, 0, 0, -1, 1, 1),  # the bottom and the right
    4: (1, 0, 0, -1, 0, 1),  # the bottom and the left
    5: (0, 1, 1, 0, 0, 0),  # the left and the top
    6: (0, 1, -1, 0, 1, 0),  # the right and the top
    7: (0, -1, -1, 0, 1, 1),  # the right and the bottom
    8: (0, -1, 1, 0, 0, 1),  # the left and the bottom
}


@dataclass(frozen=True)
class Refused:
    """Why ferrule can't draw a file or a layout, such as "box.png has transparency", and what to do."""

    problem: str
    fix: str


@dataclass(frozen=True)
class Picture:
    """A picture that a page can draw.

    `name` is the path as the drawing writes it. `columns` and `rows` count
    the pixels as the file stores them. `turn` is the orientation, from 1 to
    8. 1 is a picture that is stored upright. `file` is the file that an SVG
    embeds, without the data that says nothing about how the picture looks.
    `channels` is 1 for a gray picture and 3 for one in color. `profile` is
    the ICC color profile, or None.
    """

    kind: ClassVar[Literal["png", "jpeg"]]

    name: str
    columns: int
    rows: int
    turn: int
    channels: Literal[1, 3]
    file: bytes = field(repr=False)
    profile: bytes | None = field(repr=False)

    @property
    def sideways(self) -> bool:
        """Whether the stored rows are the columns of the upright picture."""
        return self.turn > 4

    @property
    def width(self) -> int:
        """The width of the upright picture, in pixels."""
        return self.rows if self.sideways else self.columns

    @property
    def height(self) -> int:
        """The height of the upright picture, in pixels."""
        return self.columns if self.sideways else self.rows

    @property
    def matrix(self) -> Matrix:
        """What turns the stored picture upright."""
        return _TURNS[self.turn]

    @property
    def largest(self) -> tuple[float, float]:
        """The largest width and height that the picture prints at, in points (`LEAST_PPI`)."""
        return self.width * 72 / LEAST_PPI, self.height * 72 / LEAST_PPI

    def as_dict(self) -> dict[str, str | int]:
        """Return the name, the kind and the upright size in pixels, without the bytes of the file."""
        return {
            "name": self.name,
            "kind": self.kind,
            "width": self.width,
            "height": self.height,
        }


@dataclass(frozen=True)
class Png(Picture):
    """A flat PNG.

    `bits` is the size of a sample. `palette` holds three bytes for each
    color, or is None for a picture with no palette. Each pixel of a picture
    with a palette is one sample. `pixels` is the compressed data of the
    picture.
    """

    kind = "png"

    bits: int
    palette: bytes | None = field(repr=False)
    pixels: bytes = field(repr=False)


@dataclass(frozen=True)
class Jpeg(Picture):
    """A JPEG, baseline or progressive."""

    kind = "jpeg"


def read_picture(data: bytes, name: str) -> Png | Jpeg | Refused:
    """Return the picture in *data*, the bytes of the file that the drawing calls *name*."""
    file = re.split(r"[/\\]", name)[-1]
    if data.startswith(_PNG):
        found = _png(data, name, file)
    elif data.startswith(b"\xff\xd8\xff"):
        found = _jpeg(data, name, file)
    elif not data:
        return Refused(f"{file} is empty", _SAVE)
    else:
        kinds = (kind for kind, start in _OTHERS.items() if re.match(start, data, re.DOTALL))
        return Refused(f"{file} is {next(kinds, 'not a PNG or a JPEG')}", _SAVE)
    if found is None:
        return Refused(f"{file} is damaged", "save it again, or get a whole copy of it")
    return found


_SAVE = "save the picture as a flat PNG or a JPEG"

# The start of each other kind of file that somebody is likely to list.
_OTHERS = {
    "a GIF": rb"GIF8",
    "an SVG": rb"(\xef\xbb\xbf)?\s*(<[?!].{0,4000})?<svg\b",
    "a PDF": rb"%PDF",
    "a WebP": rb"RIFF.{4}WEBP",
    "a HEIC": rb".{4}ftyp(hei|hev|mif1|msf1)",
    "an AVIF": rb".{4}ftypavi",
    "a TIFF": rb"II\*\0|MM\0\*",
    "a BMP": rb"BM.{4}\0{4}",
}

# The most bytes that ferrule reads of a color profile. A JPEG has no room for a larger one.
_MOST = 1 << 24

# --- PNG (https://www.w3.org/TR/png-3/) -------------------------------------------------------

_PNG = b"\x89PNG\r\n\x1a\n"

# The bits that a sample can have, by the color type.
_BITS = {0: (1, 2, 4, 8, 16), 2: (8, 16), 3: (1, 2, 4, 8), 4: (8, 16), 6: (8, 16)}

# The chunks that no viewer may skip. ferrule reads three others: the color profile (iCCP), the EXIF
# data (eXIf) and a transparent color (tRNS).
_NEEDED = {b"IHDR", b"PLTE", b"IDAT", b"IEND"}


def _png(data: bytes, name: str, file: str) -> Png | Refused | None:
    """Return the picture of the PNG *data*, or None when the file is damaged."""
    chunks: dict[bytes, bytes] = {}
    packed = bytearray()
    at = len(_PNG)
    while b"IEND" not in chunks:
        size = int.from_bytes(data[at : at + 4])
        kind, body = data[at + 4 : at + 8], data[at + 8 : at + 8 + size]
        end = at + 12 + size
        if len(data) < end or zlib.crc32(kind + body) != int.from_bytes(data[end - 4 : end]):
            return None
        # A capital first letter marks a chunk that no viewer may skip.
        if (not chunks and kind != b"IHDR") or (kind[:1].isupper() and kind not in _NEEDED):
            return None
        chunks.setdefault(kind, body)
        if kind == b"IDAT":
            packed += body
        at = end
    head = chunks[b"IHDR"]
    if len(head) != 13:
        return None
    columns, rows = int.from_bytes(head[:4]), int.from_bytes(head[4:8])
    bits, color, packing, filtering, interlace = head[8:]
    if not columns or not rows or bits not in _BITS.get(color, ()) or packing or filtering:
        return None
    if color in (4, 6) or b"tRNS" in chunks:
        return Refused(f"{file} has transparency", "save it as a flat PNG, with no alpha channel")
    if interlace:
        return Refused(f"{file} is interlaced", "save it as a flat PNG, with no interlace")
    palette = chunks.get(b"PLTE") if color == 3 else None
    if color == 3 and (not palette or len(palette) % 3 or len(palette) > 3 << bits):
        return None
    channels: Literal[1, 3] = 1 if color == 0 else 3
    pixels = _pixels(packed, rows, 1 + (columns * (3 if color == 2 else 1) * bits + 7) // 8)
    if pixels is None:
        return None
    # The name of the profile, a zero, the kind of compression and the compressed profile.
    compressed, stream = chunks.get(b"iCCP", b"").partition(b"\0")[2][1:], zlib.decompressobj()
    try:
        unpacked = stream.decompress(compressed, _MOST)
    except zlib.error:
        unpacked = b""
    profile = _profile(unpacked, channels) if stream.eof else None
    # Some viewers skip a profile with an odd name, so each one gets the same name.
    named = b"ICC\0\0" + compressed.removesuffix(stream.unused_data)
    kept = {
        b"IHDR": head,
        b"iCCP": None if profile is None else named,
        b"PLTE": palette,
        b"IDAT": pixels,
        b"IEND": b"",
    }
    return Png(
        name=name,
        columns=columns,
        rows=rows,
        turn=_orientation(chunks.get(b"eXIf", b"")),
        channels=channels,
        file=_PNG + b"".join(_chunk(kind, body) for kind, body in kept.items() if body is not None),
        profile=profile,
        bits=bits,
        palette=palette,
        pixels=pixels,
    )


def _chunk(kind: bytes, body: bytes) -> bytes:
    """Return the chunk *kind* of a PNG, with its length and its checksum."""
    return len(body).to_bytes(4) + kind + body + zlib.crc32(kind + body).to_bytes(4)


def _pixels(packed: bytearray, rows: int, row: int) -> bytes | None:
    """Return the compressed pixels in *packed*, or None unless they unpack to *rows* rows of *row* bytes.

    Bytes after the end of the compressed pixels stay out.
    """
    stream, found = zlib.decompressobj(), 0
    # A part of 16 KB unpacks to 17 MB at most, so a small file can't fill the memory.
    for at in range(0, len(packed), 1 << 14):
        try:
            part = stream.decompress(packed[at : at + (1 << 14)])
        except zlib.error:
            return None
        # The first byte of each row says which of the filters 0 to 4 the row has.
        if max(part[-found % row :: row], default=0) > 4:
            return None
        found += len(part)
        if stream.eof and found == rows * row:
            return bytes(packed[: at + (1 << 14)].removesuffix(stream.unused_data))
        if stream.eof or found > rows * row:
            return None
    return None


# --- JPEG (ITU-T T.81, and T.871 for the JFIF marker) -----------------------------------------

_END, _SCAN = 0xD9, 0xDA
_BASELINE, _PROGRESSIVE = 0xC0, 0xC2
# The start of a frame of any kind. The other three codes are tables and a reserved one.
_FRAMES = {*range(0xC0, 0xD0)} - {0xC4, 0xC8, 0xCC}
# The tables of the pixels: the codes, the steps of the colors, and the distance between restarts.
_TABLES = {0xC4, 0xDB, 0xDD}
# A marker with no length, which can't stand between two segments.
_BARE = {0x00, 0x01, *range(0xD0, 0xD9)}
# The end of the pixels of a scan: a marker that is no restart and no stored 0xFF. More bytes 0xFF
# can stand before the marker, and they stay with the pixels.
_AFTER_SCAN = re.compile(rb"\xff[^\x00\xd0-\xd7\xff]")
_ICC = b"ICC_PROFILE\0"


def _jpeg(data: bytes, name: str, file: str) -> Jpeg | Refused | None:
    """Return the picture of the JPEG *data*, or None when the file is damaged."""
    kept = bytearray()
    frame: tuple[int, bytes] | None = None
    exif = jfif = adobe = b""
    scanned = False
    # The segments of the color profile, by their numbers.
    parts: dict[int, bytes] = {}
    count = 0
    at = 2
    while True:
        # More bytes 0xFF can stand before a marker.
        while data[at : at + 2] == b"\xff\xff":
            at += 1
        if data[at : at + 1] != b"\xff" or len(data) < at + 2 or data[at + 1] in _BARE:
            return None
        marker = data[at + 1]
        if marker == _END:
            break
        size = int.from_bytes(data[at + 2 : at + 4])
        end = at + 2 + size
        if size < 2 or len(data) < end:
            return None
        body, segment = data[at + 4 : end], data[at:end]
        if marker in _FRAMES:
            if frame is not None:
                return None
            frame = marker, body
            kept += segment
        elif marker == _SCAN:
            after = _AFTER_SCAN.search(data, end)
            if frame is None or after is None:
                return None
            scanned, end = True, after.start()
            kept += data[at:end]
        elif marker in _TABLES:
            kept += segment
        elif marker == 0xE0 and body.startswith(b"JFIF\0") and len(body) >= 14:
            # The last two bytes are the size of a preview picture, which follows them.
            jfif = b"\xff\xe0\x00\x10" + body[:12] + b"\0\0"
        elif marker == 0xE1 and body.startswith(b"Exif\0\0"):
            exif = exif or body[6:]
        elif marker == 0xE2 and body.startswith(_ICC) and len(body) > 14:
            count = body[13]
            parts[body[12]] = segment
        elif marker == 0xEE and body.startswith(b"Adobe") and len(body) >= 12:
            adobe = b"\xff\xee\x00\x0e" + body[:12]
        at = end
    if frame is None or not scanned:
        return None
    kind, head = frame
    if len(head) < 6 or len(head) != 6 + 3 * head[5]:
        return None
    rows, columns, colors = int.from_bytes(head[1:3]), int.from_bytes(head[3:5]), head[5]
    if colors == 4:
        return Refused(f"{file} has CMYK colors", "save it as a JPEG in RGB")
    # A frame with no height states it after the first scan. That is as rare as the other kinds.
    if kind not in (_BASELINE, _PROGRESSIVE) or head[0] != 8 or colors not in (1, 3) or not rows:
        return Refused(
            f"{file} is a rare kind of JPEG", "save it as a baseline JPEG, or as a flat PNG"
        )
    if not columns:
        return None
    channels: Literal[1, 3] = 1 if colors == 1 else 3
    ordered = [parts[n] for n in sorted(parts)]
    profile = None
    if sorted(parts) == [*range(1, count + 1)]:
        profile = _profile(b"".join(segment[4 + len(_ICC) + 2 :] for segment in ordered), channels)
    # Most viewers read the colors as libjpeg does. A JFIF marker counts more than an Adobe marker.
    # With neither, a file that names its three colors "RGB" stores RGB. Ghostscript does not
    # follow these two rules, so the file has one marker, and "RGB" gets the Adobe marker for it.
    if not adobe and head[6::3] == b"RGB":
        adobe = b"\xff\xee\x00\x0eAdobe\0\x64\0\0\0\0\0"
    front = (jfif or adobe) + (b"" if profile is None else b"".join(ordered))
    return Jpeg(
        name=name,
        columns=columns,
        rows=rows,
        turn=_orientation(exif),
        channels=channels,
        file=b"\xff\xd8" + front + bytes(kept) + b"\xff\xd9",
        profile=profile,
    )


# --- Both -------------------------------------------------------------------------------------


def _profile(data: bytes, channels: int) -> bytes | None:
    """Return the ICC profile *data*, or None when a PDF can't use it for a picture of *channels*.

    Then neither page has it, so that both show the same colors.
    """
    usable = (
        len(data) > 128
        and data[36:40] == b"acsp"
        and data[8] in (2, 4)
        and data[12:16] in (b"scnr", b"mntr", b"prtr", b"spac")
        and data[16:20] == (b"GRAY" if channels == 1 else b"RGB ")
    )
    return data if usable else None


def _orientation(exif: bytes) -> int:
    """Return the orientation that the EXIF data *exif* states, or 1 when it states none that counts.

    EXIF data is a TIFF file: the order of its bytes, the place of the first
    table, and the table, with 12 bytes for each entry.
    """
    if exif[:4] not in (b"II*\0", b"MM\0*"):
        return 1
    order: Literal["little", "big"] = "little" if exif[:1] == b"I" else "big"

    def number(at: int, size: int) -> int:
        return int.from_bytes(exif[at : at + size], order)

    table = number(4, 4)
    for entry in range(table + 2, table + 2 + 12 * number(table, 2), 12):
        # The tag of the orientation, as one number of two bytes.
        if number(entry, 2) == 0x0112 and number(entry + 2, 2) == 3:
            turn = number(entry + 8, 2)
            return turn if turn in _TURNS else 1
    return 1
