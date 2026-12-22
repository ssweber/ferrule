"""What each writer of a scene works out about a stroke: its ends, its corners and its dashes.

`ferrule.svg` and `ferrule.pdf` draw the same scene, and each reads these
rules from here. So a page looks the same in both files.

Every line ends and joins round, or as the look of the style says
(`ferrule.style.Look`). With a look, a solid line in the role "line", such
as a wire, ends as `Look.wire_cap` says.

A scene of the grid asks for fitted dashes (`Scene.fit_dashes`). Then a
writer fits the dashes of each dashed line to the length of the line, so
that the line starts and ends on a full dash. `fitted()` returns the dash
and the gap, and `dashes()` returns them as a file prints them. It rounds
the gap to two decimals and then the dash up, from the printed gap, so that
the last dash reaches the end of the line. It fits each straight run of a
dashed polyline in the same way, so a dash stands on each side of every
corner. A scene that does not ask for fitted dashes draws each dashed line
with the dash of its pen.
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from itertools import pairwise

from ferrule.scene import Stroke
from ferrule.style import Cap, Join, Style

MITER_LIMIT = 4
"""How far a pointed corner may reach, in widths of its stroke. SVG uses 4 when a file states none."""


def cap(style: Style, role: Stroke | None = None) -> Cap:
    """Return how a stroke of *role* ends, or how a stroke ends whose role has no end of its own."""
    if style.look is None:
        return "round"
    if role == "line" and style.pens[role].dash is None:
        return style.look.wire_cap
    return style.look.cap


def join(style: Style) -> Join:
    """Return how two strokes join at a corner."""
    return style.look.join if style.look else "round"


def fitted(length: float, dash: float) -> tuple[float, float]:
    """Return the dash and the gap that fill *length* with whole dashes.

    *dash* is the dash of a pen, and the pen leaves a gap as long. The
    count of dashes is `round((length + dash) / (2 * dash))`, and at least
    1. The gap stays *dash*. The dash stretches or shrinks so that the
    dashes and the gaps between them fill *length* exactly. When the count
    is 1, one dash fills the whole length.
    """
    count = max(1, round((length + dash) / (2 * dash)))
    return (length - (count - 1) * dash) / count, dash


def dashes(points: Sequence[tuple[float, float]], dash: float) -> list[float]:
    """Return the dashes and the gaps, in turn, that fit the path through *points*, as a file prints it.

    For a path with no corner, that is one dash and one gap, because a
    reader repeats them. At a corner, the last dash of one straight run and
    the first dash of the next make one dash. A path with no length has none.
    """
    corners = [(float(num(x)), float(num(y))) for x, y in points]
    rule: list[float] = []
    for (x1, y1), (x2, y2) in pairwise(corners):
        length = math.hypot(x2 - x1, y2 - y1)
        if length == 0:
            continue
        on, off = fitted(length, dash)
        count = round((length + off) / (on + off))
        gap = round(off, 2)
        up = math.ceil((length - (count - 1) * gap) / count * 100 - 1e-6) / 100
        if len(corners) == 2:
            return [up, gap]
        run = [up, gap] * (count - 1) + [up]
        rule = [*rule[:-1], rule[-1] + run[0], *run[1:]] if rule else run
    return rule


def num(value: float, places: int = 2) -> str:
    """Return *value* with at most *places* decimals and no trailing zeros, such as "12.5"."""
    text = f"{value:.{places}f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text
