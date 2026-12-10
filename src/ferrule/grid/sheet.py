"""Draw one ladder sheet of a built project from its grid: compose, layers, place, draw.

`placed()` is the one way to a drawn page. The composer, the layers and
the placement each read the symbols of a style, and `placed()` gives all
three the same style.

No output of ferrule calls this yet. `ferrule.ladder` draws every sheet
that ferrule writes.
"""

from __future__ import annotations

from ferrule import symbols
from ferrule.built import BuiltProject, BuiltSheet
from ferrule.grid.compose import grid
from ferrule.grid.draw import draw
from ferrule.grid.layers import layers
from ferrule.grid.place import Placed, place
from ferrule.scene import Scene
from ferrule.style import STYLE, Style


def placed(
    built: BuiltProject, sheet: BuiltSheet, upright: bool = False, style: Style = STYLE
) -> Placed:
    """Return the placed grid of *sheet*, with its labels, pins, numbers and stubs.

    A stub hangs under a glyph only when the symbol that *style* draws
    for it has a pin for the stub.
    """
    found = grid(built, sheet, lambda name, lines: symbols.stubs(name, lines, style))
    return place(found, layers(found, built, style), upright, style)


def scene(
    built: BuiltProject, sheet: BuiltSheet, upright: bool = False, style: Style = STYLE
) -> Scene:
    """Return the scene of *sheet*, drawn from its grid."""
    return draw(placed(built, sheet, upright, style))
