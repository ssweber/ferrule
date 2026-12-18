"""Draw one ladder sheet of a built project from its grid: compose, layers, place, draw.

`placed()` is the one way to a drawn page. The composer, the layers and
the placement each read the symbols of a style, and `placed()` gives all
three the same style. `composed()` is the one way to a grid that the
placement takes, and `measure()` is the one place that states the frame
of a page, for `ferrule.grid.cut`.

`ferrule.grid.page` draws whole pages from the same steps, with the
border, the figures and the cross-references.

The outputs of ferrule draw whole pages with `ferrule.grid.page`.
`placed()` and `scene()` draw one sheet with no border and no cut.
"""

from __future__ import annotations

from collections.abc import Mapping

from ferrule.built import BuiltProject, BuiltSheet
from ferrule.frame import Frame
from ferrule.grid.cells import Grid
from ferrule.grid.compose import grid
from ferrule.grid.cut import Measure, Over
from ferrule.grid.draw import draw
from ferrule.grid.layers import layers
from ferrule.grid.place import Placed, pitched, place, size
from ferrule.grid.refs import Room, entries
from ferrule.grid.symbol import spreads, stubs
from ferrule.scene import Scene
from ferrule.style import STYLE, Style

# A placed page may reach this far past its frame, in points, so that a sum of sizes that
# rounds up moves no cut.
_SLACK = 0.01


def composed(
    built: BuiltProject,
    sheet: BuiltSheet,
    style: Style = STYLE,
    upright: bool = False,
) -> Grid:
    """Return the grid of *sheet* that the placement of *style* takes.

    A stub hangs under a glyph only when the symbol that *style* draws
    for it has a pin for the stub. Only a part whose symbol in *style* can
    spread over the rows joins a span (`ferrule.grid.symbol.spreads`).
    Each free pin of a ZIPLink cable has the pitch that the texts of the
    whole sheet need (`ferrule.grid.place.pitched`, decisions #237).
    """
    found = grid(
        built,
        sheet,
        lambda name, lines: stubs(name, lines, style),
        lambda name: spreads(name, style),
    )
    return pitched(found, layers(found, built, style), upright, style)


def placed(
    built: BuiltProject, sheet: BuiltSheet, upright: bool = False, style: Style = STYLE
) -> Placed:
    """Return the placed grid of *sheet* as one page, with its labels, pins, numbers and stubs."""
    found = composed(built, sheet, style, upright)
    return place(found, layers(found, built, style), upright, style)


def measure(
    built: BuiltProject,
    upright: bool = False,
    style: Style = STYLE,
    room: Room | None = None,
    taken: Mapping[str, float] | None = None,
) -> Measure:
    """Return the measure that says whether a placed page of *built* reaches past its frame.

    The frame is the room for the rows, `ferrule.frame.Frame.rows`. It
    reaches to the inner rectangle of the border on the right, and it
    ends `row_clear` above the title band.

    With *room*, the page is placed with a stand-in for each of its
    cross-references (`ferrule.grid.refs`). *taken* holds the width that
    the figures of a page take at its right edge, by the number of the
    page as it prints. The frame of that page is that much narrower.

    A quick question stops placing the page as soon as it is wider or
    taller than the frame (`ferrule.grid.place.size`). The answer then
    says True on that side, and it can say False on the other side
    although the page reaches past the frame there too.
    """
    rows = Frame(style).rows
    # The size of a placed page counts the margin and the zone band past its ink.
    edge = style.margin + style.zone_band
    tall = rows.y + rows.h + edge + _SLACK

    def over(page: Grid, quick: bool = False) -> Over:
        found = layers(page, built, style) if room is None else entries(page, built, room, style)[0]
        wide = rows.x + rows.w + edge - (taken or {}).get(page.label, 0.0) + _SLACK
        width, height = size(page, found, upright, style, (wide, tall) if quick else None)
        if upright:
            return Over(along=height > tall, across=width > wide)
        return Over(along=width > wide, across=height > tall)

    return over


def scene(
    built: BuiltProject, sheet: BuiltSheet, upright: bool = False, style: Style = STYLE
) -> Scene:
    """Return the scene of *sheet*, drawn from its grid."""
    return draw(placed(built, sheet, upright, style), built)
