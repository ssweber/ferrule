"""Measure text in the drawing's font, Helvetica, from the data in `data/helvetica.toml`.

The SVG writer names Helvetica as the first font. The widths and the
extents are Adobe's, read from ReportLab's copy of the Core14 font metrics.
The layout uses them to keep each text clear of the others.
"""

from __future__ import annotations

from functools import cache

from ferrule.data import rows
from ferrule.scene import Anchor, Box, Font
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
    x: float, y: float, text: str, role: Font, anchor: Anchor = "start", style: Style = STYLE
) -> Box:
    """Return the box of *text* with its baseline at y and its *anchor* at x.

    The box reaches from the font's ascent above the baseline to its
    descent below it.
    """
    kind = style.types[role]
    ascent, descent = _extents()["Helvetica-Bold" if kind.bold else "Helvetica"]
    w = text_width(text, role, style)
    left = {"start": x, "middle": x - w / 2, "end": x - w}[anchor]
    top = y - ascent * kind.size / 1000
    return Box(left, top, w, (ascent - descent) * kind.size / 1000)
