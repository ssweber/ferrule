"""Measure text in the drawing's font, Helvetica, from the data in `data/helvetica.toml`.

The SVG writer names Helvetica as the first font, and the PDF writer sets
its texts in it and states the width of each character. The widths and the
extents are Adobe's, read from ReportLab's copy of the Core14 font metrics.
`data/helvetica.toml` has the characters of Windows-1252.
`data/corefonts.toml` has the other letters of Helvetica, such as ł and č,
and the characters that the PDF writer takes from the font Symbol, such as
θ. Their widths are those of the PDF. A browser can take a Greek letter from
another font and show it wider.

A browser and the PDF show two spaces as one. `printed()` returns the text
that they show, and `text_width()` measures that text. The placement of a
page uses the widths to keep each text clear of the others. `stem()` returns
the width of the stroke of a letter. Principle 3 of docs/symbols.md compares
that width with the pen.

A data table with a problem reads as missing (ferrule.data), and the build
reports it as a `data-file` error. A page still draws then. Without the
widths of Windows-1252, each character of it counts as `_PLAIN_WIDTH` wide.
Without the extents, a font takes `_PLAIN_EXTENTS`. Without the stems,
`stem()` returns None.
"""

from __future__ import annotations

import math
import re
import unicodedata
from dataclasses import replace
from functools import cache, lru_cache

from ferrule.data import rows
from ferrule.scene import Anchor, Box, Font, Text
from ferrule.style import STYLE, Style

# The width of a character that neither font has, in thousandths of the size.
# It is one em. The widest characters of Helvetica are one em wide.
_UNKNOWN = 1000

# The characters that reach under the baseline, and the marks that hang under a letter: a cedilla,
# an ogonek and a comma. Each character of the two data files counts when its box in Adobe's Core14
# font metrics reaches 50 thousandths of the size or more under the baseline. The curve of a round
# letter, such as "O", stays under 30. The first line holds those of Helvetica on a US
# keyboard, and "@", which reaches only 19. The second line holds the others of Helvetica, and the
# last two those of Symbol.
_HANGING = frozenset(
    "gjpqyQ,;()[]{}|@$_"
    "\u00b5\u00fe\u00b6\u00a7\u201e\u201a\u0327\u0328\u0326\u00b8\u02db\u0192\u00bf\u00a1\u2020\u2021\u00a6\u00a2"
    "\u03b2\u03b3\u03b6\u03b7\u03bc\u03be\u03c1\u03c2\u03c6\u03d5\u03c7\u03c8"
    "\u2118\u3008\u3009\u2286\u2287\u2284\u2209\u2211\u220f\u222b\u2320\u2321\u2111"
)

# The width of each character, and the ascent and descent of a font, in thousandths of the
# size, when the build can't read them from the data file. No source gives these numbers. They
# keep a page drawable until the user corrects the file.
_PLAIN_WIDTH = 650
_PLAIN_EXTENTS = (750, -250)


@cache
def symbols() -> dict[str, tuple[int, int]]:
    """Return the code and the width of each character that only Symbol has."""
    return {row["char"]: (row["code"], row["width"]) for row in rows("corefonts", "symbol")}


@cache
def letters() -> dict[str, str]:
    """Return the glyph name of each character that Helvetica has and that Windows-1252 lacks, such as ł."""
    return {row["char"]: row["glyph"] for row in rows("corefonts", "letters")}


@cache
def _widths() -> dict[str, tuple[int, int]]:
    """Return the regular and bold width of each character, in thousandths of the size.

    Symbol has no bold, so its characters have one width.
    """
    listed = {char: (width, width) for char, (_, width) in symbols().items()}
    for row in (*rows("corefonts", "letters"), *rows("helvetica", "widths")):
        listed[row["char"]] = (row["regular"], row["bold"])
    return listed


@cache
def _unlisted() -> int:
    """Return the width of a character that `_widths()` does not list, in thousandths of the size."""
    return _UNKNOWN if rows("helvetica", "widths") else _PLAIN_WIDTH


@cache
def _extents() -> dict[str, tuple[int, int]]:
    """Return the ascent and descent of each font, in thousandths of the size."""
    return {row["font"]: (row["ascent"], row["descent"]) for row in rows("helvetica", "extents")}


def extents(font: str) -> tuple[int, int]:
    """Return the ascent and descent of *font*, such as "Helvetica-Bold", in thousandths of the size."""
    return _extents().get(font, _PLAIN_EXTENTS)


def advance(char: str, bold: bool) -> int:
    """Return the width that `text_width()` counts for *char*, in thousandths of the size."""
    widths = _widths()
    return widths[char][1 if bold else 0] if char in widths else _unlisted()


@cache
def _stems() -> dict[str, float]:
    """Return the stem of each font, as a share of the size."""
    return {row["font"]: row["stem"] / row["em"] for row in rows("stems", "stems")}


def stem(role: Font, style: Style = STYLE) -> float | None:
    """Return the width of the stem of a letter set in the size of *role*, in points.

    The stem is that of Liberation Sans, from `data/stems.toml`, which
    stands in for Helvetica's. Return None when the build can't read it.
    """
    kind = style.types[role]
    share = _stems().get("bold" if kind.bold else "regular")
    return None if share is None else share * kind.size


@lru_cache(maxsize=4096)
def printed(text: str) -> str:
    """Return *text* as a browser shows it on an SVG page, and as the PDF writer prints it.

    A browser shows several spaces, tabs or line breaks as one space, and
    none at the ends of a text. It shows no soft hyphen, and it shows a
    letter and its accent as one character. A no-break space stays.
    """
    composed = unicodedata.normalize("NFC", text).replace("\xad", "")
    spaced = "".join(" " if c.isspace() and c != "\xa0" else c for c in composed)
    return " ".join(word for word in spaced.split(" ") if word)


def space(role: Font, style: Style = STYLE) -> float:
    """Return the width of the space between two words, in points, set in the size of *role*."""
    kind = style.types[role]
    return advance(" ", kind.bold) * kind.size / 1000


def text_width(text: str, role: Font, style: Style = STYLE) -> float:
    """Return the width of *text* as `printed()` returns it, in points, set in the size of *role*.

    A space at an end of *text* counts nothing. `space()` measures one.
    A character that neither Helvetica nor Symbol has counts as one em
    wide. When the build can't read `data/helvetica.toml`, each character of
    Windows-1252 counts as `_PLAIN_WIDTH` wide.
    """
    kind = style.types[role]
    return sum(advance(char, kind.bold) for char in printed(text)) * kind.size / 1000


# The space after a reference where a list of references may break.
_AFTER_REFERENCE = re.compile(r"(?<=\)) (?=\()|(?<=\),) ")

# The shape of a list of references in the least room (`narrowest`). A short list has one reference
# on a line, as the reference drawings do. With one on a line, 100 references would be taller than
# most pages. So a long list has more on a line, up to a limit.
_DOWN = 8
_ACROSS = 4


def references(text: str) -> list[str]:
    """Return the pieces between which a list of references may break."""
    return _AFTER_REFERENCE.split(text)


def narrowest(refs: str, style: Style = STYLE) -> float:
    """Return the least width that a page leaves for the list of references *refs*.

    A list of up to `_DOWN` references then has one on each line. A longer list has more on a
    line, and never more than `_ACROSS`. So the width has a limit, whatever the length of the list.
    """
    listed = references(refs)
    across = min(math.ceil(len(listed) / _DOWN), _ACROSS)
    # The last one can read "(not drawn)", which can be the widest (`ferrule.xref.stand_in`).
    return text_width(" ".join(listed[-across:]), "xref", style)


def wrapped(text: str, role: Font, width: float, style: Style = STYLE) -> tuple[str, ...]:
    """Return *text* as lines no wider than *width*. A word that is wider has a line of its own.

    A line break in *text* starts a new line too, as in "Lube pressure\\ncloses at 40 psi".
    A text in the role "xref" breaks only after a reference or after the comma behind one. So
    "(not drawn)" stays on one line, and so do a name and the reference that follows it.
    """
    if role != "xref" and len(written := [line for line in text.splitlines() if line.strip()]) > 1:
        return tuple(line for each in written for line in wrapped(each, role, width, style))
    lines: list[str] = []
    line = ""
    words = references(text) if role == "xref" else text.split()
    for word in words:
        longer = f"{line} {word}" if line else word
        if line and text_width(longer, role, style) > width:
            lines.append(line)
            line = word
        else:
            line = longer
    return (*lines, line) if line else (text,)


def text_box(
    x: float,
    y: float,
    text: str,
    role: Font,
    anchor: Anchor = "start",
    style: Style = STYLE,
    angle: float = 0,
) -> Box:
    """Return the box of *text* with its baseline at y and its *anchor* at x.

    The box reaches from the font's ascent above the baseline to its
    descent below it. With *angle*, the text is turned about (x, y),
    clockwise in degrees, and the box is the upright box around the turned
    text. A text at -90 reads from the bottom up.
    """
    kind = style.types[role]
    font = "Helvetica-Bold" if kind.bold else "Helvetica"
    ascent, descent = extents(font)
    w = text_width(text, role, style)
    if not angle:
        left = {"start": x, "middle": x - w / 2, "end": x - w}[anchor]
        top = y - ascent * kind.size / 1000
        return Box(left, top, w, (ascent - descent) * kind.size / 1000)
    left = {"start": 0.0, "middle": -w / 2, "end": -w}[anchor]
    top, bottom = -ascent * kind.size / 1000, -descent * kind.size / 1000
    corners = [turned(dx, dy, angle) for dx in (left, left + w) for dy in (top, bottom)]
    xs, ys = [cx for cx, _ in corners], [cy for _, cy in corners]
    return Box(x + min(xs), y + min(ys), max(xs) - min(xs), max(ys) - min(ys))


def piece_box(text: Text, start: int, stop: int, style: Style = STYLE) -> Box:
    """Return the box on the page of the characters of *text* from index *start* up to *stop*."""
    piece = text.text[start:stop]
    # The piece comes with the text before it, so that the space between the two counts.
    before = text_width(text.text[:stop], text.role, style) - text_width(piece, text.role, style)
    whole = text_width(text.text, text.role, style)
    left = {"start": 0.0, "middle": -whole / 2, "end": -whole}[text.anchor]
    dx, dy = turned(left + before, 0, text.angle)
    return text_box(text.x + dx, text.y + dy, piece, text.role, "start", style, text.angle)


def turned(dx: float, dy: float, angle: float) -> tuple[float, float]:
    """Return (*dx*, *dy*) turned by *angle*, clockwise in degrees."""
    cos, sin = _cos_sin(angle)
    return dx * cos - dy * sin, dx * sin + dy * cos


@lru_cache
def _cos_sin(angle: float) -> tuple[float, float]:
    """Return the cosine and the sine of *angle*, in degrees."""
    turn = math.radians(angle)
    # Rounding gives a quarter turn a sine and a cosine of exactly 0 and 1, so the box of a
    # text turned 90 degrees is as exact as a level box.
    return round(math.cos(turn), 12), round(math.sin(turn), 12)


def hangs(text: str) -> bool:
    """Say whether a character of *text* reaches under the baseline, such as a "g"."""
    # A mark such as a cedilla counts by itself, and "∉" counts only as one character.
    apart, whole = (unicodedata.normalize(form, text) for form in ("NFD", "NFC"))
    return not _HANGING.isdisjoint(apart + whole)


def ink(text: Text, style: Style = STYLE) -> Box:
    """Return the box of *text* from the top of its font down to its lowest letter.

    That is its baseline, or the descent of the font for a text that `hangs()`.
    """
    found = box(text, style)
    if hangs(text.text):
        return found
    if text.angle:
        assert text.angle == -90, "a text is level, or it reads from the bottom up"
        return replace(found, w=text.x - found.x)
    return replace(found, h=text.y - found.y)


def clear(text: Text, style: Style = STYLE) -> Box:
    """Return the paper that *text* needs to itself: its ink, with the clear gap of the style on each side."""
    return cleared(ink(text, style), style)


def cleared(ink: Box, style: Style = STYLE) -> Box:
    """Return *ink*, the ink of a text, with the clear gap of the style on each side."""
    gap = style.clear_gap
    return Box(ink.x - gap, ink.y - gap, ink.w + 2 * gap, ink.h + 2 * gap)


def stands(touches: bool) -> str:
    """Return how a finding says that a text has no room by another thing, which it *touches* or not."""
    return "stands on" if touches else "stands too close to"


def box(text: Text, style: Style = STYLE) -> Box:
    """Return the box of *text* on the page, turned as the text is turned."""
    return text_box(text.x, text.y, text.text, text.role, text.anchor, style, text.angle)
