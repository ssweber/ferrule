"""Write scenes as one PDF file, a page for each, with the standard library only.

`pdf()` draws the same scenes as `ferrule.svg`, and both read the rules of
a stroke from `ferrule.strokes`. So a page of the PDF looks the same as its
SVG file. The PDF leaves out what only a page in a browser uses: the
classes, the data and the click areas of the groups. The Greek letters look
a little different, because they come from another font.

A click on a cross-reference opens its page (`Group.href`). The link is an
area with no border and no ink.

Texts are in Helvetica and Helvetica-Bold. Every PDF reader has these two
fonts, so the file embeds none. It states the widths that placed the texts
(`ferrule.fonts`), so that every reader spaces the letters in the same way.
You can search each text, also a turned one.

These two fonts are used in the encoding Windows-1252, which lacks letters
such as ł and č. Helvetica has these too, so the file names both fonts a
second time, with an encoding of its own that lists them by their glyph
names (`fonts.letters`).

Helvetica lacks Greek letters and signs such as ≤. The writer takes such a
character from Symbol, which PDF lists as a standard font too. The mark θ of
an IEC temperature switch is one of them. A character that Symbol lacks too
prints as "?". `missing()` returns those characters, and the `ferrule`
command warns about them.

A picture stands in the file once, also when several pages show it. The file
holds the compressed pixels of a PNG and the whole of a JPEG as they are
(`ferrule.pictures`). It holds the PDF text of a layout as the other tool
wrote it (`ferrule.layouts`). It states PDF 1.4, unless a picture needs a
later version.

The same scenes always give the same bytes. The file holds no date, no
random number and no path. Its pages are not compressed, because two
versions of Python can compress the same page to different bytes.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Iterator, Mapping, Sequence
from itertools import groupby
from typing import assert_never

from ferrule import fonts
from ferrule.data import rows
from ferrule.layouts import Layout
from ferrule.pictures import Jpeg, Picture, Png
from ferrule.scene import (
    Arc,
    Box,
    Circle,
    Group,
    Image,
    Item,
    Line,
    Polygon,
    Polyline,
    Rect,
    Scene,
    Shape,
    Stroke,
    Text,
)
from ferrule.strokes import MITER_LIMIT, cap, dashes, join, num
from ferrule.style import STYLE, Style

# The name of each font on a page, and the font. F4 and F5 are the fonts of F1 and F2 in the
# encoding for the letters that Windows-1252 lacks.
_FONTS = {
    "F1": "Helvetica",
    "F2": "Helvetica-Bold",
    "F3": "Symbol",
    "F4": "Helvetica",
    "F5": "Helvetica-Bold",
}
_LETTERS = ("F4", "F5")

# The number that a PDF file writes for each end and each corner of a stroke.
_CAPS = {"butt": 0, "round": 1, "square": 2}
_JOINS = {"miter": 0, "round": 1, "bevel": 2}

# The code of each character in Windows-1252, which PDF calls WinAnsiEncoding. Codes below 32
# and 127 are control characters, and the other five stand for nothing.
_CODES = {
    bytes([code]).decode("cp1252"): code
    for code in range(32, 256)
    if code not in (0x7F, 0x81, 0x8D, 0x8F, 0x90, 0x9D)
}


# The first code in the encoding of F4 and F5. The codes below it are the space and the
# control characters.
_FIRST = 33


def _letters() -> dict[str, int]:
    """Return the code in F4 and F5 of each letter that Windows-1252 lacks."""
    return {char: code for code, char in enumerate(fonts.letters(), _FIRST)}


def missing(scene: Scene) -> str:
    """Return each character of the texts of *scene* that the PDF prints as "?", in drawing order."""
    found = dict.fromkeys(
        char
        for item in _flat(scene.items)
        if isinstance(item, Text)
        for char in fonts.printed(item.text)
        if _place(char, bold=False) is None
    )
    return "".join(found)


def _flat(items: Iterable[Item]) -> Iterator[Shape]:
    """Yield each shape of *items* in drawing order, without the groups."""
    for item in items:
        if isinstance(item, Group):
            yield from _flat(item.items)
        else:
            yield item


def _linked(items: Iterable[Item]) -> Iterator[tuple[Box, str]]:
    """Yield the area of each link of *items* and the number of the page that it opens."""
    for item in items:
        if isinstance(item, Group):
            if item.href is not None and item.box is not None:
                yield item.box, item.href
            yield from _linked(item.items)


def _link(box: Box, height: float, leaf: int) -> str:
    """Return the link over *box* of a page of *height* that opens the page of object *leaf*."""
    # A link is not part of the drawing of the page, so its y counts up from the bottom.
    corners = (box.x, height - box.y - box.h, box.x + box.w, height - box.y)
    return (
        f"<< /Type /Annot /Subtype /Link /Rect [{' '.join(num(v) for v in corners)}]"
        f" /Border [0 0 0] /Dest [{leaf} 0 R /Fit] >>"
    )


def pdf(pages: Sequence[tuple[str, Scene]], title: str, style: Style = STYLE) -> bytes:
    """Return a PDF file with a page for each scene of *pages*, in the sizes of *style*.

    Each scene comes after the text of its bookmark. *title* is the title
    of the file, which a reader shows on its window. A reference to a page
    that is not in *pages* is no link.
    """
    file = _File()
    catalog, tree, outline = file.reserve(), file.reserve(), file.reserve()
    info = file.add(f"<< /Title {_text(title)} >>")
    resources = " ".join(
        f"/{key} {_font(file, key)} 0 R"
        for key in _FONTS
        # Without the table of the letters, F4 and F5 would have no characters.
        if key not in _LETTERS or fonts.letters()
    )
    leaves = [file.reserve() for _ in pages]
    marks = [file.reserve() for _ in pages]
    leaf_of = {scene.page: leaf for (_, scene), leaf in zip(pages, leaves, strict=True)}
    # The number of the object of each picture. A page names the picture by it too, such as /P12.
    pictures: dict[Picture | Layout, int] = {}
    for n, (name, scene) in enumerate(pages):
        shown = dict.fromkeys(image.picture for image in scene.pictures)
        for picture in shown:
            if picture not in pictures:
                pictures[picture] = _picture(file, picture)
        named = " ".join(f"/P{pictures[each]} {pictures[each]} 0 R" for each in shown)
        drawn = f" /XObject << {named} >>" if shown else ""
        content = file.add_stream(_content(scene, style, pictures))
        links = [
            file.add(_link(box, scene.height, leaf_of[page]))
            for box, page in _linked(scene.items)
            if page in leaf_of
        ]
        annotations = f" /Annots [{_lines(f'{link} 0 R' for link in links)}]" if links else ""
        file.put(
            leaves[n],
            f"<< /Type /Page /Parent {tree} 0 R"
            f" /MediaBox [0 0 {num(scene.width)} {num(scene.height)}]"
            f" /Resources << /Font << {resources} >>{drawn} >> /Contents {content} 0 R{annotations} >>",
        )
        before = f" /Prev {marks[n - 1]} 0 R" if n else ""
        after = f" /Next {marks[n + 1]} 0 R" if n + 1 < len(marks) else ""
        file.put(
            marks[n],
            f"<< /Title {_text(name)} /Parent {outline} 0 R{before}{after}"
            f" /Dest [{leaves[n]} 0 R /Fit] >>",
        )
    kids = _lines(f"{leaf} 0 R" for leaf in leaves)
    file.put(tree, f"<< /Type /Pages /Count {len(leaves)} /Kids [{kids}] >>")
    ends = f" /First {marks[0]} 0 R /Last {marks[-1]} 0 R /Count {len(marks)}" if marks else ""
    file.put(outline, f"<< /Type /Outlines{ends} >>")
    file.put(
        catalog,
        f"<< /Type /Catalog /Pages {tree} 0 R /Outlines {outline} 0 R /PageMode /UseOutlines"
        " /ViewerPreferences << /DisplayDocTitle true >> >>",
    )
    return file.written(catalog, info, max(map(_version, pictures), default="1.4"))


class _File:
    """The objects of a PDF file, each by its number. The first object is number 1."""

    def __init__(self) -> None:
        self._objects: list[bytes] = []

    def reserve(self) -> int:
        """Return the number of an object that `put()` fills later."""
        self._objects.append(b"")
        return len(self._objects)

    def put(self, number: int, body: str) -> None:
        self._objects[number - 1] = body.encode("ascii")

    def add(self, body: str) -> int:
        number = self.reserve()
        self.put(number, body)
        return number

    def add_stream(self, text: str) -> int:
        return self.add(f"<< /Length {len(text)} >>\nstream\n{text}\nendstream")

    def add_data(self, entries: str, data: bytes) -> int:
        """Add a stream of any bytes, with *entries* in its dictionary, and return its number."""
        number = self.reserve()
        head = f"<< {entries} /Length {len(data)} >>\nstream\n".encode("ascii")
        self._objects[number - 1] = head + data + b"\nendstream"
        return number

    def written(self, catalog: int, info: int, version: str) -> bytes:
        """Return the file in the PDF *version*: its objects, the table of the place of each, and the trailer."""
        # The four bytes over 127 tell a program that copies the file that it is not a text.
        out = bytearray(b"%%PDF-%b\n%%\xe2\xe3\xcf\xd3\n" % version.encode("ascii"))
        places: list[int] = []
        for number, body in enumerate(self._objects, 1):
            places.append(len(out))
            out += b"%d 0 obj\n%b\nendobj\n" % (number, body)
        table = len(out)
        out += b"xref\n0 %d\n0000000000 65535 f \n" % (len(places) + 1)
        # Each line of the table is 20 bytes long, with a space before its line break.
        out += b"".join(b"%010d 00000 n \n" % place for place in places)
        out += b"trailer\n<< /Size %d /Root %d 0 R /Info %d 0 R >>\n" % (
            len(places) + 1,
            catalog,
            info,
        )
        return bytes(out + b"startxref\n%d\n%%%%EOF\n" % table)


def _version(picture: Picture | Layout) -> str:
    """Return the first version of PDF that has all that *picture* needs."""
    if isinstance(picture, Layout):
        return "1.4"
    if picture.profile is not None and picture.profile[8] > 2:
        # PDF 1.4 allows version 2 of the ICC profile. The last changes of version 4 came with 1.7.
        return "1.7"
    return "1.5" if isinstance(picture, Png) and picture.bits == 16 else "1.4"


def _picture(file: _File, picture: Picture | Layout) -> int:
    """Add *picture* to *file* as it is stored, and return the number of its object."""
    if isinstance(picture, Layout):
        box = f"0 0 {num(picture.width, 3)} {num(picture.height, 3)}"
        return file.add_data(
            f"/Type /XObject /Subtype /Form /BBox [{box}] /Resources {picture.pdf_resources}",
            picture.pdf.encode("ascii"),
        )
    assert isinstance(picture, Png | Jpeg)
    space = "/DeviceGray" if picture.channels == 1 else "/DeviceRGB"
    if picture.profile is not None:
        entries = f"/N {picture.channels} /Alternate {space}"
        space = f"[/ICCBased {file.add_data(entries, picture.profile)} 0 R]"
    match picture:
        case Png():
            samples, bits, data = picture.channels, picture.bits, picture.pixels
            if picture.palette is not None:
                samples = 1
                colors = [
                    picture.palette[n : n + 3].hex() for n in range(0, len(picture.palette), 3)
                ]
                space = f"[/Indexed {space} {len(colors) - 1} <{_lines(colors)}>]"
            # Predictor 15 says that each row starts with the number of its PNG filter.
            how = (
                f"/Filter /FlateDecode /DecodeParms << /Predictor 15 /Colors {samples}"
                f" /BitsPerComponent {bits} /Columns {picture.columns} >>"
            )
        case Jpeg():
            bits, data, how = 8, picture.file, "/Filter /DCTDecode"
        case _:
            assert_never(picture)
    return file.add_data(
        f"/Type /XObject /Subtype /Image /Width {picture.columns} /Height {picture.rows}"
        f" /ColorSpace {space} /BitsPerComponent {bits} {how}",
        data,
    )


def _runs(values: Iterable[str], size: int) -> list[list[str]]:
    """Return *values* in lists of *size*. The last one can be shorter."""
    each = list(values)
    return [each[n : n + size] for n in range(0, len(each), size)]


def _lines(values: Iterable[str]) -> str:
    """Return *values* in lines of 16, because a line of a PDF file has a greatest length."""
    return "\n".join(" ".join(line) for line in _runs(values, 16))


def _unicode(name: str, codes: dict[str, int]) -> str:
    """Return the table *name* with the character of each of *codes*, which a reader uses to search a text.

    Without it, a reader takes the character from the name of the glyph, so it
    takes the Δ for the sign of an increment, and the Romanian ț for ţ. Of two
    characters with one code, the table has the first in Unicode, the letter.
    """
    chars = {code: char for char, code in sorted(codes.items(), reverse=True)}
    pairs = [
        f"<{code:02X}> <{char.encode('utf-16-be').hex().upper()}>"
        for code, char in sorted(chars.items())
    ]
    # One list may hold 100 pairs.
    lists = [
        f"{len(some)} beginbfchar\n{chr(10).join(some)}\nendbfchar" for some in _runs(pairs, 100)
    ]
    return "\n".join(
        [
            "/CIDInit /ProcSet findresource begin",
            "12 dict begin",
            "begincmap",
            "/CIDSystemInfo << /Registry (Adobe) /Ordering (UCS) /Supplement 0 >> def",
            f"/CMapName /{name}-Unicode def",
            "/CMapType 2 def",
            "1 begincodespacerange",
            "<00> <FF>",
            "endcodespacerange",
            *lists,
            "endcmap",
            "CMapName currentdict /CMap defineresource pop",
            "end",
            "end",
        ]
    )


def _font(file: _File, key: str) -> int:
    """Add the font that a page names *key* to *file*, and return the number of its object.

    PDF wants the widths of a standard font together with its descriptor,
    or neither. When the build can't read the table of the descriptors, the
    file states neither.
    """
    font = _FONTS[key]
    head = f"/Type /Font /Subtype /Type1 /BaseFont /{font}"
    if font == "Symbol":
        # Symbol has an encoding of its own.
        table = _unicode(font, {char: code for char, (code, _) in fonts.symbols().items()})
        return file.add(f"<< {head} /ToUnicode {file.add_stream(table)} 0 R >>")
    codes = _CODES
    if key in _LETTERS:
        codes = _letters()
        glyphs = _lines(f"/{glyph}" for glyph in fonts.letters().values())
        head += (
            " /Encoding << /Type /Encoding /BaseEncoding /WinAnsiEncoding"
            f" /Differences [{_FIRST} {glyphs}] >>"
            f" /ToUnicode {file.add_stream(_unicode('Letters', codes))} 0 R"
        )
    else:
        head += " /Encoding /WinAnsiEncoding"
    box = next((row for row in rows("corefonts", "descriptors") if row["font"] == font), None)
    if box is None:
        return file.add(f"<< {head} >>")
    ascent, descent = fonts.extents(font)
    bold = font == "Helvetica-Bold"
    # Flag 32 says that the font holds the letters of the Latin alphabet.
    descriptor = file.add(
        f"<< /Type /FontDescriptor /FontName /{font} /Flags 32"
        f" /FontBBox [{box['left']} {box['bottom']} {box['right']} {box['top']}]"
        f" /ItalicAngle 0 /Ascent {ascent} /Descent {descent}"
        f" /CapHeight {box['cap_height']} /StemV {box['stem']} >>"
    )
    first, last = min(codes.values()), max(codes.values())
    widths = dict.fromkeys(range(first, last + 1), 0)
    widths |= {code: fonts.advance(char, bold) for char, code in codes.items()}
    stated = _lines(str(width) for width in widths.values())
    return file.add(
        f"<< {head} /FirstChar {first} /LastChar {last} /Widths [{stated}]"
        f" /FontDescriptor {descriptor} 0 R >>"
    )


def _text(text: str) -> str:
    """Return *text*, the title of the file or of a bookmark, as PDF writes it. It may hold any character."""
    if text.isascii() and text.isprintable():
        return _string(text.encode("ascii"))
    return f"<{(chr(0xFEFF) + text).encode('utf-16-be').hex().upper()}>"


def _string(codes: bytes) -> str:
    """Return *codes* as a string of a PDF file, with a number such as \\260 for each code that is not ASCII."""
    return "(" + "".join(_escaped(code) for code in codes) + ")"


def _escaped(code: int) -> str:
    if chr(code) in "\\()":
        return "\\" + chr(code)
    return chr(code) if 32 <= code < 127 else f"\\{code:03o}"


def _content(scene: Scene, style: Style, pictures: Mapping[Picture | Layout, int]) -> str:
    """Return the drawing operators of one page. *pictures* holds the number of the object of each picture.

    PDF counts y up from the bottom of the page. The first operator turns
    that over, so every number after it is the one that the SVG prints.
    """
    pen = _Pen(style, scene.fit_dashes)
    lines = [
        f"1 0 0 -1 0 {num(scene.height)} cm",
        f"{_JOINS[join(style)]} j {MITER_LIMIT} M",
    ]
    for item in _flat(scene.items):
        if isinstance(item, Text):
            lines.append(_words(item, style))
        else:
            lines += pen.operators(item)
    lines += [_placed(image, pictures[image.picture]) for image in scene.pictures]
    return "\n".join(lines)


def _placed(image: Image, number: int) -> str:
    """Return the operators that draw *image*, whose picture is object *number*."""
    x, y, w, h = image.x, image.y, image.w, image.h
    if isinstance(image.picture, Layout):
        # The page counts down here, and so does the layout, in mm.
        across, down = num(w / image.picture.width, 6), num(h / image.picture.height, 6)
        return f"q {across} 0 0 {down} {num(x)} {num(y)} cm /P{number} Do Q"
    a, b, c, d, e, f = image.picture.matrix
    # PDF draws a picture on a square of 1 by 1, with its first row at the top, where the square
    # counts up. The page counts down, so c and d change their signs.
    place = (w * a, h * b, -w * c, -h * d, x + w * (c + e), y + h * (d + f))
    return f"q {' '.join(num(v) for v in place)} cm /P{number} Do Q"


class _Pen:
    """Draws the shapes of one page, and states the width, the ends and the dashes only when they change."""

    def __init__(self, style: Style, fit: bool) -> None:
        self._style = style
        self._fit = fit
        self._set: dict[str, str] = {}

    def operators(self, item: Line | Polyline | Polygon | Arc | Circle | Rect) -> list[str]:
        """Return the operators that draw *item*. A line through no points draws nothing."""
        if isinstance(item, Polyline | Polygon) and not item.points:
            return []
        paint = "S"
        path: tuple[tuple[float, float], ...] = ()
        match item:
            case Line():
                path = ((item.x1, item.y1), (item.x2, item.y2))
                drawn = _path(path)
            case Polyline():
                path = item.points
                drawn = _path(path)
            case Polygon():
                drawn = _path(item.points) + " h"
                paint = "B" if item.fill else "S"
            case Arc():
                drawn = _arc(item.cx, item.cy, item.r, item.start, item.end)
            case Circle():
                drawn = _arc(item.cx, item.cy, item.r, 0, 360) + " h"
                paint = "B" if item.fill else "S"
            case Rect():
                drawn = f"{num(item.x)} {num(item.y)} {num(item.w)} {num(item.h)} re"
            case _:
                assert_never(item)
        return [*self._state(item.role, path), f"{drawn} {paint}"]

    def _state(self, role: Stroke, path: tuple[tuple[float, float], ...]) -> list[str]:
        """Return the operators that change the pen to that of *role*, with dashes that fit *path*.

        *path* is empty for a shape whose dashes are never fitted.
        """
        kind = self._style.pens[role]
        rule: list[float] = []
        if kind.dash is not None:
            rule = (dashes(path, kind) if self._fit else []) or [kind.dash, *kind.between]
        wanted = {
            "w": num(kind.width),
            "J": str(_CAPS[cap(self._style, role)]),
            "d": f"[{' '.join(num(v) for v in rule)}] 0",
        }
        changed = [f"{value} {key}" for key, value in wanted.items() if self._set.get(key) != value]
        self._set = wanted
        return changed


def _path(points: tuple[tuple[float, float], ...]) -> str:
    first, *rest = [f"{num(x)} {num(y)}" for x, y in points]
    return " ".join([f"{first} m", *(f"{point} l" for point in rest)])


def _arc(cx: float, cy: float, r: float, start: float, end: float) -> str:
    """Return the path of an arc, from angle *start* clockwise to *end*, in curves of 90 degrees at most.

    PDF has no arc. A Bezier curve of 90 degrees whose two control points
    stand on the tangents at its ends is within 0.03 % of the radius.
    """
    count = max(1, math.ceil((end - start) / 90))
    step = math.radians((end - start) / count)
    reach = 4 / 3 * math.tan(step / 4) * r
    turns = [math.radians(start) + step * n for n in range(count + 1)]

    def at(turn: float, ahead: float) -> str:
        """Return the point of the arc at *turn*, moved *ahead* along the tangent."""
        cos, sin = math.cos(turn), math.sin(turn)
        return f"{num(cx + r * cos - ahead * sin)} {num(cy + r * sin + ahead * cos)}"

    curves = [
        f"{at(a, reach)} {at(b, -reach)} {at(b, 0)} c"
        for a, b in zip(turns, turns[1:], strict=False)
    ]
    return " ".join([f"{at(turns[0], 0)} m", *curves])


def _words(text: Text, style: Style) -> str:
    """Return the operators that draw *text*, with a run for each change of its font."""
    kind = style.types[text.role]
    letters = [_letter(char, kind.bold) for char in fonts.printed(text.text)]
    width = sum(wide for _, _, wide in letters) * kind.size / 1000
    back = {"start": 0.0, "middle": -width / 2, "end": -width}[text.anchor]
    dx, dy = fonts.turned(back, 0, text.angle)
    cos, sin = fonts.turned(1, 0, text.angle)
    # The page is turned over, so the letters are turned over once more to stand upright.
    turn = " ".join(num(v, 6) for v in (cos, sin, sin, -cos))
    shown = " ".join(
        f"/{font} {num(kind.size)} Tf {_string(bytes(code for _, code, _ in run))} Tj"
        for font, run in groupby(letters, key=lambda letter: letter[0])
    )
    return f"BT {turn} {num(text.x + dx)} {num(text.y + dy)} Tm {shown} ET"


def _letter(char: str, bold: bool) -> tuple[str, int, int]:
    """Return the name of the font of *char*, its code there, and its width in thousandths of the size."""
    place = _place(char, bold)
    if place is None:
        return _letter("?", bold)
    return *place, fonts.advance(char, bold)


def _place(char: str, bold: bool) -> tuple[str, int] | None:
    """Return the name of the font that has *char* and its code there, or None when no font of the file has it."""
    if char in _CODES:
        return "F2" if bold else "F1", _CODES[char]
    if char in fonts.letters():
        return "F5" if bold else "F4", _letters()[char]
    if char in fonts.symbols():
        return "F3", fonts.symbols()[char][0]
    return None
