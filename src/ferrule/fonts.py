"""Measure text in the drawing's font, Helvetica, from the data in `data/helvetica.toml`.

The SVG writer names Helvetica as the first font. The widths and the
extents are Adobe's, read from ReportLab's copy of the Core14 font metrics.
The placement of a page uses them to keep each text clear of the others. `stem()`
returns the width of the stroke of a letter. Principle 3 of
docs/symbols.md compares that width with the pen.
"""

from __future__ import annotations

import math
from functools import cache

from ferrule.data import rows
from ferrule.scene import Anchor, Box, Font, Text
from ferrule.style import STYLE, Style

# The width of a character that the table does not list, in thousandths of the size.
# It is one em. The widest characters in the table are one em wide.
_UNKNOWN = 1000


@cache
def _widths() -> dict[str, tuple[int, int]]:
    """Return the regular and bold width of each character, in thousandths of the size."""
    return {row["char"]: (row["regular"], row["bold"]) for row in rows("helvetica", "widths")}


@cache
def _extents() -> dict[str, tuple[int, int]]:
    """Return the ascent and descent of each font, in thousandths of the size."""
    return {row["font"]: (row["ascent"], row["descent"]) for row in rows("helvetica", "extents")}


@cache
def _stems() -> dict[str, float]:
    """Return the stem of each font, as a share of the size."""
    return {row["font"]: row["stem"] / row["em"] for row in rows("stems", "stems")}


def stem(role: Font, style: Style = STYLE) -> float:
    """Return the width of the stem of a letter set in the size of *role*, in points.

    The stem is that of Liberation Sans, from `data/stems.toml`, which
    stands in for Helvetica's.
    """
    kind = style.types[role]
    return _stems()["bold" if kind.bold else "regular"] * kind.size


def text_width(text: str, role: Font, style: Style = STYLE) -> float:
    """Return the width of *text*, in points, set in the size of *role*.

    A character that the table does not list counts as one em wide.
    """
    kind = style.types[role]
    widths = _widths()
    bold = 1 if kind.bold else 0
    total = sum(widths[c][bold] if c in widths else _UNKNOWN for c in text)
    return total * kind.size / 1000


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
    ascent, descent = _extents()["Helvetica-Bold" if kind.bold else "Helvetica"]
    w = text_width(text, role, style)
    if not angle:
        left = {"start": x, "middle": x - w / 2, "end": x - w}[anchor]
        top = y - ascent * kind.size / 1000
        return Box(left, top, w, (ascent - descent) * kind.size / 1000)
    left = {"start": 0.0, "middle": -w / 2, "end": -w}[anchor]
    top, bottom = -ascent * kind.size / 1000, -descent * kind.size / 1000
    turn = math.radians(angle)
    # Rounding gives a quarter turn a sine and a cosine of exactly 0 and 1, so the box of a
    # text turned 90 degrees is as exact as a level box.
    cos, sin = round(math.cos(turn), 12), round(math.sin(turn), 12)
    corners = [
        (dx * cos - dy * sin, dx * sin + dy * cos)
        for dx in (left, left + w)
        for dy in (top, bottom)
    ]
    xs, ys = [cx for cx, _ in corners], [cy for _, cy in corners]
    return Box(x + min(xs), y + min(ys), max(xs) - min(xs), max(ys) - min(ys))


def box(text: Text, style: Style = STYLE) -> Box:
    """Return the box of *text* on the page, turned as the text is turned."""
    return text_box(text.x, text.y, text.text, text.role, text.anchor, style, text.angle)
