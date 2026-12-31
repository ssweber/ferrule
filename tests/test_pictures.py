"""The pictures of a `show=`: what ferrule reads, what it refuses, and how the two kinds of page draw one.

`tests/picture_files.py` makes the files. pypdf reads each PDF back in strict mode.
"""

from __future__ import annotations

import base64
import json
import random
import re
import struct
import xml.etree.ElementTree as ET
import zlib
from dataclasses import replace
from io import BytesIO
from pathlib import Path
from typing import Any

import pytest
from picture_files import (
    BASELINE,
    GRAY,
    PNG,
    PROGRESSIVE,
    SECRET,
    chunk,
    exif,
    png,
    profile,
    rows,
    segment,
    turned,
    with_segments,
)
from pypdf import PdfReader
from ways import WAYS

import ferrule
from ferrule.built import BuiltProject
from ferrule.cli import main
from ferrule.cover import covers
from ferrule.findings import Finding
from ferrule.grid.page import Page, draw, package
from ferrule.pdf import pdf
from ferrule.picturerow import in_row
from ferrule.pictures import Jpeg, Picture, Png, Refused, read_picture
from ferrule.scene import Box, Group, Image, Scene, Text
from ferrule.shown import whole_room
from ferrule.style import PAPERS, PRESETS, STYLE, Style
from ferrule.svg import svg
from ferrule.wirelist import wire_list_csv

HEAD = "from pathlib import Path; from ferrule import *\nfrom ferrule.hardware.generic import *\n"
WIRED = """\
PE = Rail.earth("PE")
P, N = Rail.supply("P", neutral="N", volts="24vdc")
with Location("Main") as main:
    lamp = PilotLight("H1")
    TB1 = Strip("TB1", A=Bank(2))
    PS1 = PowerSupply("PS1").spare("input", "pos", "neg").pin(Earth, PE)
"""


def read(data: bytes, name: str = "a.png") -> Png | Jpeg:
    found = read_picture(data, name)
    assert not isinstance(found, Refused), found
    return found


def record(folder: Path, text: str, files: dict[str, bytes] | None = None) -> Any:
    """Record the drawing *text* in *folder*, beside the picture *files*."""
    for name, data in (files or {}).items():
        (folder / name).parent.mkdir(parents=True, exist_ok=True)
        (folder / name).write_bytes(data)
    path = folder / "panel.py"
    path.write_text(HEAD + text, encoding="utf-8")
    return ferrule.record(path)


def findings(folder: Path, show: str, files: dict[str, bytes] | None = None) -> list[Finding]:
    return record(folder, f'{WIRED}with Sheet("S", show={show}): ...\n', files).findings


def sheet_of(folder: Path, files: dict[str, bytes], text: str = "") -> BuiltProject:
    """Build a drawing with one sheet that shows *files*, after the lines *text*."""
    project = record(folder, f'{text}with Sheet("Pictures", show={[*files]}): ...\n', files)
    assert project.findings == []
    return ferrule.build(project)


def pdf_of(scene: Scene) -> Any:
    """Return the one page of the PDF of *scene*, read back."""
    return PdfReader(BytesIO(pdf([("1", scene)], "T")), strict=True).pages[0]


def alone(picture: Picture) -> Scene:
    """Return a page of 100 by 100 points with *picture* on a rectangle at (10, 20)."""
    return Scene(100, 100, pictures=(Image(10, 20, 30, 40, picture),))


# --- What a picture is -----------------------------------------------------------------------

KINDS = [(0, 1), (0, 2), (0, 4), (0, 8), (0, 16), (2, 8), (2, 16), (3, 1), (3, 2), (3, 4), (3, 8)]


@pytest.mark.parametrize(("color", "bits"), KINDS)
def test_the_pdf_has_the_pixels_of_each_kind_of_flat_png(color: int, bits: int) -> None:
    picture = read(png(13, 5, color, bits, split=True))
    assert isinstance(picture, Png)
    assert (picture.width, picture.height, picture.file) == (13, 5, png(13, 5, color, bits))
    (image,) = pdf_of(alone(picture))["/Resources"]["/XObject"].values()
    image = image.get_object()
    # The file has the compressed pixels as they were, and a reader undoes the filters.
    assert image._data == picture.pixels
    assert image.get_data() == b"".join(rows(13, 5, color, bits))
    assert (image["/Width"], image["/Height"], image["/BitsPerComponent"]) == (13, 5, bits)
    space = image["/ColorSpace"]
    if color == 3:
        assert [*space][:3] == ["/Indexed", "/DeviceRGB", 1]
        assert space[3].original_bytes == b"\xff\xff\xff\xc8\x1e\x1e"
    else:
        assert space == ("/DeviceGray" if color == 0 else "/DeviceRGB")


@pytest.mark.parametrize(
    ("data", "space"), [(BASELINE, "RGB"), (PROGRESSIVE, "RGB"), (GRAY, "Gray")]
)
def test_the_pdf_has_a_jpeg_as_it_is(data: bytes, space: str) -> None:
    picture = read(data)
    assert (picture.kind, picture.width, picture.height, picture.file) == ("jpeg", 16, 8, data)
    (image,) = pdf_of(alone(picture))["/Resources"]["/XObject"].values()
    image = image.get_object()
    assert image._data == data
    assert (image["/Filter"], image["/ColorSpace"]) == ("/DCTDecode", f"/Device{space}")


def adobe(transform: int) -> bytes:
    """Return the marker of Adobe. A transform of 0 says that the file stores RGB, and 1 says that it does not."""
    return segment(0xEE, b"Adobe\0\x64\0\0\0\0" + bytes([transform]))


PLAIN = BASELINE[:2] + BASELINE[20:]
LETTERS = PLAIN.replace(b'\x03\x01"\x00\x02\x11\x01\x03\x11\x01', b'\x03R"\x00G\x11\x01B\x11\x01')


@pytest.mark.parametrize(
    ("data", "file"),
    [
        (PLAIN, PLAIN),
        (LETTERS, with_segments(LETTERS, adobe(0))),
        (with_segments(LETTERS, adobe(1)), with_segments(LETTERS, adobe(1))),
        (with_segments(PLAIN, adobe(0)), with_segments(PLAIN, adobe(0))),
        (with_segments(BASELINE, adobe(0)), BASELINE),
    ],
    ids=["no marker", "the letters RGB", "the letters and Adobe", "Adobe", "JFIF and Adobe"],
)
def test_a_jpeg_has_one_marker_that_settles_its_colors(data: bytes, file: bytes) -> None:
    """Ghostscript and the browsers read a file with two markers, or with only the letters, in two ways."""
    assert LETTERS != PLAIN
    assert read(data).file == file


@pytest.mark.parametrize("data", [png(), turned(6)], ids=["png", "jpeg"])
def test_the_svg_has_the_picture_file(data: bytes) -> None:
    picture = read(data)
    (image,) = ET.fromstring(svg(alone(picture))).iter("{http://www.w3.org/2000/svg}image")
    head, _, body = image.attrib["href"].partition(",")
    assert head == f"data:image/{picture.kind};base64"
    assert base64.b64decode(body) == picture.file


# --- What ferrule refuses --------------------------------------------------------------------

FLAT = "save it as a flat PNG, with no alpha channel"
SAVE = "save the picture as a flat PNG or a JPEG"
AGAIN = "save it again, or get a whole copy of it"
RARE = "save it as a baseline JPEG, or as a flat PNG"
SOF = BASELINE.index(b"\xff\xc0")


def framed(marker: int, *changes: tuple[int, int]) -> bytes:
    """Return a JPEG whose frame has *marker*, and another byte at each place of *changes*, from the marker on."""
    data = bytearray(BASELINE)
    data[SOF + 1] = marker
    for place, value in changes:
        data[SOF + place] = value
    return bytes(data)


def cmyk() -> bytes:
    """Return a JPEG with a frame of four colors."""
    size = 2 + int.from_bytes(BASELINE[SOF + 2 : SOF + 4])
    frame = segment(0xC0, b"\x08\0\x08\0\x10\x04" + b"\x01\x11\0\x02\x11\0\x03\x11\0\x04\x11\0")
    return BASELINE[:SOF] + frame + BASELINE[SOF + size :]


REFUSED = {
    "an alpha channel": (png(color=6), "box.png has transparency", FLAT),
    "gray with an alpha channel": (png(color=4), "box.png has transparency", FLAT),
    "a transparent color": (png(extra={b"tRNS": bytes(6)}), "box.png has transparency", FLAT),
    "an interlace": (
        png(interlace=1),
        "box.png is interlaced",
        "save it as a flat PNG, with no interlace",
    ),
    "a CMYK JPEG": (cmyk(), "box.png has CMYK colors", "save it as a JPEG in RGB"),
    "a JPEG with arithmetic codes": (framed(0xC9), "box.png is a rare kind of JPEG", RARE),
    "a lossless JPEG": (framed(0xC3), "box.png is a rare kind of JPEG", RARE),
    "a JPEG of 12 bits": (framed(0xC0, (4, 12)), "box.png is a rare kind of JPEG", RARE),
    "a GIF": (b"GIF89a" + bytes(20), "box.png is a GIF", SAVE),
    "an SVG": (b"<svg xmlns='x'/>", "box.png is an SVG", SAVE),
    "an SVG with a head": (
        b"\xef\xbb\xbf<?xml version='1.0'?>\n<!-- A -->\n<svg/>",
        "box.png is an SVG",
        SAVE,
    ),
    "a PDF": (b"%PDF-1.4\n", "box.png is a PDF", SAVE),
    "a WebP": (b"RIFF\x0a\0\0\0WEBPVP8 ", "box.png is a WebP", SAVE),
    "a HEIC": (b"\0\0\0\x18ftypheic\0", "box.png is a HEIC", SAVE),
    "an AVIF": (b"\0\0\0\x18ftypavif\0", "box.png is an AVIF", SAVE),
    "a TIFF": (b"II*\0" + bytes(8), "box.png is a TIFF", SAVE),
    "a BMP": (b"BM\x40\0\0\0" + bytes(20), "box.png is a BMP", SAVE),
    "a text": (b"BMW and so on, for a while", "box.png is not a PNG or a JPEG", SAVE),
    "nothing": (b"", "box.png is empty", SAVE),
}


@pytest.mark.parametrize("case", REFUSED)
def test_any_other_file_is_a_finding_that_says_what_to_do(tmp_path: Path, case: str) -> None:
    data, problem, fix = REFUSED[case]
    (found,) = findings(tmp_path, '["photos/box.png"]', {"photos/box.png": data})
    assert (found.code, found.level, found.message, found.hint) == (
        "picture-file",
        "error",
        problem,
        fix,
    )
    (frame,) = found.frames
    assert (frame.where.line, frame.token) == (9, '"photos/box.png"')


def packed(pixels: bytes) -> bytes:
    """Return a PNG of 16 by 8 pixels whose compressed data holds *pixels*."""
    return b"".join(
        [
            png()[: 8 + 25],
            chunk(b"IDAT", zlib.compress(pixels)),
            chunk(b"IEND", b""),
        ]
    )


WHOLE = 8 * (1 + 3 * 16)
DAMAGED = {
    **{f"a PNG cut to {n} bytes": png()[:n] for n in (8, 20, 33, 60, len(png()) - 1)},
    "a PNG with a wrong byte": png().replace(b"IDAT", b"IDAT\1", 1),
    "a PNG with another first chunk": PNG + chunk(b"IDAT", b""),
    "a PNG with no pixels": png()[: 8 + 25] + chunk(b"IEND", b""),
    "a PNG with too few pixels": packed(bytes(WHOLE - 1)),
    "a PNG with too many pixels": packed(bytes(WHOLE + 1)),
    "a PNG with a filter that does not exist": packed(bytes(3 * 49) + b"\5" + bytes(WHOLE - 148)),
    "a PNG with a part that no viewer knows": png(extra={b"ABCD": b""}),
    "a PNG of 3 bits": png(bits=8).replace(
        png()[8:33], chunk(b"IHDR", png()[16:24] + b"\3\2\0\0\0")
    ),
    "a PNG with a palette that is missing": png(color=3).replace(
        chunk(b"PLTE", b"\xff\xff\xff\xc8\x1e\x1e"), b""
    ),
    **{f"a JPEG cut to {n} bytes": BASELINE[:n] for n in (3, 30, SOF + 5, len(BASELINE) - 2)},
    "a JPEG with no pixels": BASELINE[: BASELINE.index(b"\xff\xda")] + b"\xff\xd9",
    "a JPEG with no frame": BASELINE[:20] + BASELINE[BASELINE.index(b"\xff\xda") :],
    "a JPEG with two frames": with_segments(BASELINE, BASELINE[SOF : SOF + 19]),
    "a JPEG with no width": framed(0xC0, (7, 0), (8, 0)),
    # Erased memory reads as 0xFF, so a photo that a memory card cut off can end like this. A reader
    # that starts again at each byte needs hours for it.
    "a JPEG that ends in 4 MB of 0xFF": BASELINE[:-2] + b"\xff" * (1 << 22),
}


def test_a_png_that_packs_all_its_pixels_is_whole() -> None:
    """The damaged files of `packed()` are wrong only in the number of bytes."""
    assert read(packed(bytes(WHOLE))).width == 16


@pytest.mark.parametrize("case", DAMAGED)
def test_a_damaged_file_is_a_finding(case: str) -> None:
    assert read_picture(DAMAGED[case], "a/box.png") == Refused("box.png is damaged", AGAIN)


def test_a_filter_is_checked_in_each_row_of_a_large_png() -> None:
    """ferrule unpacks the pixels in parts, and a part can end inside a row."""
    rows, row = 3000, 1 + 3 * 1001
    raw = bytearray(random.Random(1).randbytes(rows * row))
    raw[::row] = bytes(n % 5 for n in range(rows))
    head = PNG + chunk(b"IHDR", struct.pack(">IIBBBBB", 1001, rows, 8, 2, 0, 0, 0))

    def file(pixels: bytearray) -> bytes:
        return head + chunk(b"IDAT", zlib.compress(pixels, 1)) + chunk(b"IEND", b"")

    assert read(file(raw)).height == rows
    for n in (0, 1, 1234, rows - 1):
        wrong = raw.copy()
        wrong[n * row] = 5
        assert read_picture(file(wrong), "a.png") == Refused("a.png is damaged", AGAIN)


def test_no_cut_of_a_file_is_a_picture() -> None:
    for data in (png(color=3), png(), BASELINE, PROGRESSIVE, turned(6)):
        for n in range(len(data)):
            assert isinstance(read_picture(data[:n], "a"), Refused), n


HOW = "To list a strip, a cable or a device, write its name with no quotes"
START = "The path starts at the folder of panel.py. "
TEXT = 'write the path as text, such as "a.png"'


@pytest.mark.parametrize(
    ("show", "message", "hint"),
    [
        ('["main.png"]', "there is no file 'main.png'", f"check the path. {START}{HOW}"),
        ('[""]', "there is no file ''", f"check the path. {START}{HOW}"),
        (r'["a\0b"]', r"there is no file 'a\x00b'", None),
        (
            r'["photos\box.png"]',
            r"there is no file 'photos\x08ox.png'",
            f"check the path. {START}Write / between two folders. {HOW}",
        ),
        (r'[r"photos\b.png"]', r"'photos\\b.png' has a backslash", 'write "photos/b.png"'),
        ('[Path("a.png")]', "this path is not text", TEXT),
        ('Path("a.png")', "this path is not text", TEXT),
        ('[b"a.png"]', "this path is not text", TEXT),
        ('b"a.png"', "this path is not text", TEXT),
        (
            '{"photos/b.png", "a.png"}',
            "show= takes a list",
            "write the items in [ ], because a set has no order",
        ),
        ('["photos"]', "'photos' is a folder", "list each picture file that is in it"),
        (
            '["H1"]',
            "'H1' is text, so ferrule looks for a picture file",
            "list the device itself, with no quotes: lamp",
        ),
        (
            '["TB1"]',
            "'TB1' is text, so ferrule looks for a picture file",
            "list the strip itself, with no quotes: TB1",
        ),
        ('["a.png", "photos/../a.png"]', "'photos/../a.png' is listed twice", None),
        ('"a.png"', "show= takes a list", 'write show=["a.png"]'),
        (
            "[5]",
            "not a strip, a cable, a device or a picture file",
            "list only strips, cables, devices and picture files in show=",
        ),
    ],
)
def test_a_text_that_is_no_picture_file_is_a_finding(
    tmp_path: Path, show: str, message: str, hint: str | None
) -> None:
    (found,) = findings(tmp_path, show, {"a.png": png(), "photos/b.png": png()})
    assert (found.level, found.message) == ("error", message)
    assert hint is None or found.hint == hint


def test_the_order_of_a_set_is_the_same_in_each_run(tmp_path: Path) -> None:
    """Python puts texts in a set in another order in each run."""
    names = [f"{n}.png" for n in range(9)]
    project = record(
        tmp_path, f'with Sheet("S", show={{*{names}}}): ...\n', dict.fromkeys(names, png())
    )
    assert [picture.name for picture in project.sheets[0].pictures] == names


def test_an_absolute_path_that_is_wrong_names_no_folder(tmp_path: Path) -> None:
    (found,) = findings(tmp_path, f'["{(tmp_path / "no.png").as_posix()}"]')
    assert found.hint == f"check the path. {HOW}"


def test_a_png_shows_the_same_colors_on_both_pages() -> None:
    """The PDF has none of these chunks, so the SVG has none of them. A color profile stays."""
    icc = {b"iCCP": b"ICC\0\0" + zlib.compress(profile())}
    odd = {
        b"gAMA": (100000).to_bytes(4),
        b"cHRM": bytes(32),
        b"cICP": b"\x09\x10\0\1",
        b"sRGB": b"\0",
    }
    assert read(png(extra=odd)).file == png()
    assert read(png(extra=odd | icc)).file == png(extra=icc)


def test_the_file_of_a_png_has_each_chunk_once_in_the_order_that_a_viewer_needs() -> None:
    whole, colors = png(color=3), chunk(b"PLTE", b"\xff\xff\xff\xc8\x1e\x1e")
    head, pixels, end = whole[8:33], whole[33 + len(colors) : -12], whole[-12:]
    packed_up, gamma = pixels[8:-4], chunk(b"gAMA", (45455).to_bytes(4))
    halves = [chunk(b"IDAT", part) for part in (packed_up[:9], packed_up[9:])]
    for parts in (
        [head, head, colors, pixels, end],
        [head, pixels, colors, end],
        [head, colors, halves[0], gamma, halves[1], end],
        [head, colors, chunk(b"IDAT", packed_up + SECRET), chunk(b"IEND", SECRET)],
    ):
        assert read(PNG + b"".join(parts)).file == whole


def test_an_animated_png_shows_its_first_frame() -> None:
    assert read(png(extra={b"acTL": bytes(8), b"fcTL": bytes(26)})).file == png()


# --- The orientation -------------------------------------------------------------------------

# The side of the upright picture where the first stored row is, and the one where the first
# stored column is, from the table of the orientation tag in the EXIF standard.
SIDES = {
    1: ("top", "left"),
    2: ("top", "right"),
    3: ("bottom", "right"),
    4: ("bottom", "left"),
    5: ("left", "top"),
    6: ("right", "top"),
    7: ("right", "bottom"),
    8: ("left", "bottom"),
}
OTHER = {"top": "bottom", "bottom": "top", "left": "right", "right": "left"}


def corner(one: str, two: str) -> tuple[float, float]:
    """Return the corner between two sides of the rectangle of `alone()`."""
    return 10 + 30 * ("right" in (one, two)), 20 + 40 * ("bottom" in (one, two))


@pytest.mark.parametrize("order", ["<", ">"], ids=["little-endian", "big-endian"])
@pytest.mark.parametrize("turn", SIDES)
def test_both_pages_turn_a_photo_by_its_tag(turn: int, order: str) -> None:
    picture = read(turned(turn, order))
    assert picture.turn == turn
    assert (picture.width, picture.height) == ((8, 16) if turn > 4 else (16, 8))
    row, column = SIDES[turn]
    # Where the stored corners show: the top left, the top right and the bottom left one.
    want = [corner(row, column), corner(row, OTHER[column]), corner(OTHER[row], column)]

    (image,) = ET.fromstring(svg(alone(picture))).iter("{http://www.w3.org/2000/svg}image")
    x, y, w, h = (float(image.attrib[key]) for key in ("x", "y", "width", "height"))
    text = image.attrib.get("transform", "matrix(1 0 0 1 0 0)")
    a, b, c, d, e, f = map(float, text.removeprefix("matrix(").removesuffix(")").split())
    corners = [(x, y), (x + w, y), (x, y + h)]
    assert [(a * u + c * v + e, b * u + d * v + f) for u, v in corners] == want

    content = pdf_of(alone(picture)).get_contents().get_data().decode()
    (place,) = re.findall(r"^q (.*) cm /P\d+ Do Q$", content, re.M)
    a, b, c, d, e, f = map(float, place.split())
    # A PDF puts the first stored row at the top of a square that counts up.
    corners = [(0, 1), (1, 1), (0, 0)]
    assert [(a * u + c * v + e, b * u + d * v + f) for u, v in corners] == want


@pytest.mark.parametrize(
    "data",
    [turned(0), turned(9), with_segments(BASELINE, segment(0xE1, b"Exif\0\0MM\0*\0\0")), BASELINE],
)
def test_a_photo_with_no_orientation_that_counts_is_upright(data: bytes) -> None:
    assert read(data).turn == 1


def test_a_png_with_an_orientation_is_turned_too() -> None:
    assert read(png(extra={b"eXIf": exif(6)})).turn == 6


# --- What stays out of the files -------------------------------------------------------------


def test_the_pages_have_no_metadata_of_a_picture(tmp_path: Path) -> None:
    preview = segment(0xE0, b"JFIF\0\1\1\0\0\1\0\1\2\2" + SECRET)
    photo = with_segments(
        BASELINE[:2] + BASELINE[20:],
        preview,
        segment(0xE0, b"JFXX\0\x10" + SECRET),
        segment(0xE1, b"Exif\0\0" + exif(6)),
        segment(0xE1, b"http://ns.adobe.com/xap/1.0/\0" + SECRET),
        segment(0xE2, b"MPF\0" + SECRET),
        segment(0xED, SECRET),
        segment(0xFE, SECRET),
    )
    texts = {kind: SECRET for kind in (b"tEXt", b"zTXt", b"iTXt", b"tIME", b"prVt", b"sRGB")}
    files = {"a.jpg": photo + SECRET, "b.png": png(extra={**texts, b"eXIf": exif(1)}) + SECRET}
    built = sheet_of(tmp_path, files)
    jpeg, flat = built.sheets[0].pictures
    assert isinstance(jpeg, Picture) and isinstance(flat, Picture)
    # Only the picture is left. The photo keeps its JFIF marker, with no preview.
    assert (jpeg.file, jpeg.turn, flat.file) == (BASELINE, 6, png())
    (page,) = package(built).pages
    scene = draw(built, page)
    assert SECRET not in pdf([("1", scene)], "T")
    assert SECRET not in jpeg.file + flat.file


@pytest.mark.parametrize("version", [2, 4])
def test_the_color_profile_stays(version: int) -> None:
    whole = profile(version=version)
    # The parts can stand in any order.
    parts = [
        segment(0xE2, b"ICC_PROFILE\0" + bytes([n, 2]) + whole[(n - 1) * 70 : n * 70])
        for n in (2, 1)
    ]
    packed_up = zlib.compress(whole)
    # A viewer skips a profile with a name this long, and nothing after the profile may stay.
    icc = b"a" * 100 + b"\0\0" + packed_up + SECRET
    photo, flat = read(with_segments(BASELINE, *parts)), read(png(extra={b"iCCP": icc}))
    assert photo.profile == flat.profile == whole
    assert parts[1] + parts[0] in photo.file
    assert flat.file == png(extra={b"iCCP": b"ICC\0\0" + packed_up})
    for picture in (photo, flat):
        data = pdf([("1", alone(picture))], "T")
        # Version 4 of the profile needs a later version of PDF.
        assert data.startswith(b"%PDF-1.4" if version == 2 else b"%PDF-1.7")
        (image,) = pdf_of(alone(picture))["/Resources"]["/XObject"].values()
        name, stream = image.get_object()["/ColorSpace"]
        assert (name, stream.get_object()["/N"]) == ("/ICCBased", 3)
        assert stream.get_object().get_data() == whole


def test_a_profile_that_does_not_fit_the_picture_goes_from_both_pages() -> None:
    wrong = profile(b"GRAY")
    one = segment(0xE2, b"ICC_PROFILE\0\1\1" + wrong)
    first_of_two = segment(0xE2, b"ICC_PROFILE\0\1\2" + profile())
    for data in (
        with_segments(BASELINE, one),
        with_segments(BASELINE, first_of_two),
        png(extra={b"iCCP": b"n\0\0" + zlib.compress(wrong)}),
        png(extra={b"iCCP": b"n\0\0no profile"}),
        png(extra={b"iCCP": b"n\0\0" + zlib.compress(profile())[:-1]}),
        # A small file must not fill the memory.
        png(extra={b"iCCP": b"n\0\0" + zlib.compress(profile() + bytes(1 << 24))}),
    ):
        picture = read(data)
        assert picture.profile is None and picture.file in (BASELINE, png())


# --- The row ---------------------------------------------------------------------------------

ROOM = Box(50, 40, 1000, 600)
GAP = 20.0
LARGEST = {
    "one wide": [(5000, 1000)],
    "one tall": [(500, 4000)],
    "one small": [(90, 60)],
    "two": [(4000, 3000), (3000, 4000)],
    "five": [(4000, 3000), (3000, 4000), (9000, 1000), (800, 9000), (2000, 2000)],
    "a small one beside a large one": [(4000, 3000), (72, 36)],
    "small ones that leave more room": [(4000, 1000), (100, 90), (4000, 1000), (150, 130)],
    "only small ones": [(100, 90), (150, 130)],
    "far too many": [(400, 300)] * 200,
}


@pytest.mark.parametrize("case", LARGEST)
def test_a_row_is_as_high_as_the_page_allows(case: str) -> None:
    largest = LARGEST[case]
    boxes = in_row([(w, h, h) for w, h in largest], ROOM, GAP)
    assert len(boxes) == len(largest)
    # The row is in the middle of the room, and each picture is in the middle of the row.
    left, right = boxes[0].x - ROOM.x, ROOM.x + ROOM.w - boxes[-1].x - boxes[-1].w
    assert left == pytest.approx(right, abs=1e-6) and left > -1e-6
    assert all(box.y + box.h / 2 == pytest.approx(340) and box.h <= 600 + 1e-6 for box in boxes)
    gaps = [b.x - a.x - a.w for a, b in zip(boxes, boxes[1:], strict=False)]
    assert all(gap == pytest.approx(gaps[0]) and gap > 0 for gap in gaps)
    assert len(boxes) > 50 or all(gap == pytest.approx(GAP) for gap in gaps)
    tall = max(box.h for box in boxes)
    grown = []
    for box, (w, h) in zip(boxes, largest, strict=True):
        assert box.w / box.h == pytest.approx(w / h)
        assert box.h == pytest.approx(min(h, tall))
        grown.append(box.h == pytest.approx(h))
    # Something stops the row from being higher: the width, the height, or each picture's own size.
    assert left == pytest.approx(0, abs=1e-6) or tall == pytest.approx(600) or all(grown)


def test_a_small_picture_does_not_make_the_others_smaller() -> None:
    small = (72.0, 36.0)
    large, other = in_row([(4000, 1000, 1000), (*small, small[1])], ROOM, GAP)
    assert (other.w, other.h) == small
    assert large.w == pytest.approx(1000 - GAP - 72)


# --- The pages -------------------------------------------------------------------------------


def shown(built: BuiltProject, style: Style = STYLE) -> list[Page]:
    return [page for page in package(built, style).pages if page.pictures]


def texts(item: Scene | Group) -> list[str]:
    found = []
    for each in item.items:
        if isinstance(each, Group):
            found += texts(each)
        elif isinstance(each, Text):
            found.append(each.text)
    return found


@pytest.mark.parametrize("layout", ["landscape", "portrait"])
@pytest.mark.parametrize("paper", PAPERS)
@pytest.mark.parametrize("name", PRESETS)
def test_the_pictures_stand_inside_the_border_on_each_paper(
    tmp_path: Path, name: str, paper: str, layout: Any
) -> None:
    style = replace(PRESETS[name], sheet_size=PAPERS[paper], sheet_layout=layout)
    files = {"a.png": png(3000, 1750, 0, 1), "b.jpg": turned(6), "c.png": png(900, 2700, 0, 1)}
    built = sheet_of(tmp_path, files)
    (page,) = shown(built, style)
    room = whole_room(style)
    first, second, third = page.pictures
    for image in page.pictures:
        assert image.x >= room.x - 1e-6 and image.x + image.w <= room.x + room.w + 1e-6
        assert image.y >= room.y - 1e-6 and image.y + image.h <= room.y + room.h + 1e-6
        assert image.w / image.h == pytest.approx(image.picture.width / image.picture.height)
        assert image.w * 100 / 72 <= image.picture.width + 1e-6
    # The photo is 8 by 16 pixels, and it stands upright at 100 pixels per inch.
    assert (second.w, second.h) == pytest.approx((8 * 0.72, 16 * 0.72))
    assert first.h == pytest.approx(third.h) and first.x < second.x < third.x
    assert package(built, style).findings == ()


def test_a_page_with_a_picture_has_its_border_its_number_and_its_line_on_the_cover(
    tmp_path: Path,
) -> None:
    text = (
        f'Project("Pump", job="77")\n{WIRED}with main: start = Pushbutton("PB1", contacts="NO")\n'
    )
    text += 'with Sheet("Rows"), power(P, ret=N), wire(start): load(lamp)\n'
    built = sheet_of(tmp_path, {"a.png": png()}, text)
    pages = package(built)
    (page,) = shown(built)
    assert (page.label, page.title) == ("3", "Pictures")
    assert built.draft
    assert {"Pump", "Pictures", "77", "Sheet 3", "DRAFT"} <= {*texts(draw(built, page))}
    (cover,) = covers(built, pages)
    lines = texts(cover.scene)
    assert ("3", "Pictures") in zip(lines, lines[1:], strict=False)


BESIDE = {
    "rows": ('with Sheet("S", show=["a.png"]), power(P, ret=N): load(lamp)', ["2", "2.1"]),
    "a strip": ('with Sheet("S", show=["a.png", TB1]): ...', ["2", "2.1"]),
    "a box": ('with Sheet("S", show=["a.png", PS1]): ...', ["2", "2.1"]),
    "rows and a strip": (
        'with Sheet("S", show=[TB1, "a.png"]), power(P, ret=N): load(lamp)',
        ["2", "2.1", "2.2"],
    ),
    "nothing": ('with Sheet("S", show=["a.png"]): ...', ["2"]),
}


@pytest.mark.parametrize("way", WAYS)
@pytest.mark.parametrize("case", BESIDE)
def test_the_pictures_come_after_what_else_the_sheet_draws(
    tmp_path: Path, case: str, way: str
) -> None:
    line, labels = BESIDE[case]
    style = WAYS[way]

    def pages_of(text: str) -> tuple[BuiltProject, Any]:
        built = ferrule.build(record(tmp_path, f"{WIRED}{text}\n", {"a.png": png()}))
        return built, package(built, style)

    built, found = pages_of(line)
    pages = [page for page in found.pages if page.number == 2]
    assert [page.label for page in pages] == labels
    assert [bool(page.pictures) for page in pages] == [False] * (len(pages) - 1) + [True]
    last = pages[-1]
    assert not last.figures and not last.tables and not last.placed.grid.cells
    # Without the picture, the other pages, the findings and the wire list are the same.
    bare, plain = pages_of(
        line.replace('"a.png", ', "").replace(', "a.png"', "").replace('"a.png"', "")
    )
    before = [page for page in plain.pages if page.number == 2]
    assert [svg(draw(built, p), style) for p in pages[:-1]] == [
        svg(draw(bare, p), style) for p in (before if case != "nothing" else [])
    ]
    assert [str(f) for f in found.findings] == [str(f) for f in plain.findings]
    assert [f.message for f in built.findings] == [f.message for f in bare.findings]
    assert wire_list_csv(built, found) == wire_list_csv(bare, plain)


def test_the_built_project_says_which_pictures_a_sheet_shows(tmp_path: Path) -> None:
    built = sheet_of(tmp_path, {"photos/a.jpg": turned(6), "b.png": png()})
    (sheet,) = json.loads(json.dumps(built.as_dict()))["sheets"]
    assert sheet["show"] == []
    assert sheet["pictures"] == [
        {"name": "photos/a.jpg", "kind": "jpeg", "width": 8, "height": 16},
        {"name": "b.png", "kind": "png", "width": 16, "height": 8},
    ]


def test_a_path_starts_at_the_folder_of_the_drawing_that_you_build(tmp_path: Path) -> None:
    elsewhere = tmp_path / "elsewhere"
    (tmp_path / "project" / "sheets").mkdir(parents=True)
    elsewhere.mkdir()
    (elsewhere / "b.png").write_bytes(png(20, 20))
    # Without this file, Python keeps the package "sheets" after the test, and another test finds it.
    (tmp_path / "project" / "sheets" / "__init__.py").touch()
    (tmp_path / "project" / "sheets" / "hmi.py").write_text(
        "from ferrule import *\n"
        f'with Sheet("HMI", show=["a.png", "{(elsewhere / "b.png").as_posix()}"]): ...\n',
        encoding="utf-8",
    )
    project = record(tmp_path / "project", "import sheets.hmi\n", {"a.png": png()})
    assert project.findings == []
    assert [p.width for p in project.sheets[0].pictures] == [16, 20]


def test_a_picture_on_two_sheets_is_in_the_pdf_once(tmp_path: Path) -> None:
    line = 'with Sheet("{}", show=["a.png"]): ...\n'
    built = ferrule.build(record(tmp_path, line.format("A") + line.format("B"), {"a.png": png()}))
    pages = [(page.label, draw(built, page)) for page in package(built).pages]
    assert pdf(pages, "T").count(b"/Subtype /Image") == 1


def test_a_16_bit_png_needs_a_later_version_of_pdf() -> None:
    assert pdf([("1", alone(read(png(bits=16))))], "T").startswith(b"%PDF-1.5")
    assert pdf([("1", alone(read(png())))], "T").startswith(b"%PDF-1.4")


def test_two_builds_write_the_same_bytes(tmp_path: Path) -> None:
    files = {"a.png": png(color=3, bits=4), "b.jpg": turned(6)}
    record(tmp_path, f'with Sheet("A", show={[*files]}): ...\n', files)
    outs = [tmp_path / "one", tmp_path / "two"]
    for out in outs:
        assert main(["build", str(tmp_path / "panel.py"), "--out", str(out)]) == 0
    one, two = ({path.name: path.read_bytes() for path in out.iterdir()} for out in outs)
    assert one == two
    assert {"panel.page-2.svg", "panel.package.pdf"} <= {*one}
