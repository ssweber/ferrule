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
from ferrule.grid.cut import Edge, Measure, Over
from ferrule.grid.draw import draw
from ferrule.grid.layers import layers
from ferrule.grid.place import past, place, size
from ferrule.grid.placed import Placed
from ferrule.grid.refs import Room, entries
from ferrule.grid.symbol import outputs, prints, spreads, stubs
from ferrule.grid.uses import Crossed
from ferrule.scene import Scene
from ferrule.style import PAPERS, STYLE, Style


def composed(
    built: BuiltProject,
    sheet: BuiltSheet,
    style: Style = STYLE,
    apart: bool = False,
    crossed: Crossed = frozenset(),
) -> Grid:
    """Return the grid of *sheet* that the placement of *style* takes.

    A stub hangs under a glyph only when the symbol that *style* draws
    for it has a pin for the stub. Only a part whose symbol in *style* can
    spread over the rows joins a span (`ferrule.grid.symbol.spreads`). A
    device with the symbol of a PLC card on one part is a card on each row
    where it would be a plain box (`ferrule.grid.symbol.prints`). A load
    with a `Return` pin and an output is a plain box, unless its symbol in
    *style* has a place for the output (`ferrule.grid.symbol.outputs`).
    `Style.draw_spares` says whether the spare conductors are drawn. A
    style with a foot rail (`Style.foot`) draws one return rail for a block.
    *apart* keeps the rows that end at one place apart (`ferrule.grid.joined`).
    *crossed* holds the pins and the `as` names that a text on another page
    of the sheet stands for (`Grid.crossed`).
    """
    return grid(
        built,
        sheet,
        lambda name, lines: stubs(name, lines, style),
        lambda name: spreads(name, style),
        style.draw_spares,
        style.foot is not None,
        lambda name: prints(name, style),
        apart,
        lambda name: outputs(name, style),
        crossed,
    )


def placed(built: BuiltProject, sheet: BuiltSheet, style: Style) -> Placed:
    """Return the placed grid of *sheet* as one page, with its labels, pins, numbers and stubs."""
    found = composed(built, sheet, style)
    return place(found, layers(found, built, style), style)


def edges(style: Style) -> tuple[Edge, Edge]:
    """Return the side that something too wide for a page of *style* reaches past, and that of something too tall."""
    longest = max(paper.width for paper in PAPERS.values())
    return (
        Edge("wider", larger=style.page_width < longest),
        Edge("taller", larger=style.page_height < longest),
    )


def measure(
    built: BuiltProject,
    style: Style,
    room: Room | None = None,
    taken: Mapping[str, float] | None = None,
) -> Measure:
    """Return the measure that says whether a placed page of *built* reaches past its frame.

    The frame is the room for the rows of the page, `ferrule.frame.Frame.room`.
    It reaches to the figures or to the inner rectangle of the border on
    the right, and it ends `row_clear` above the title band.

    With *room*, the page is placed with a stand-in for each of its
    cross-references (`ferrule.grid.refs`). *taken* holds the width that
    the figures of a page take at its right edge, by the number of the page. The
    frame of that page is that much narrower.

    A quick question stops placing the page as soon as it is wider or
    taller than the frame (`ferrule.grid.place.size`). The answer then
    says so on that side, and it can say None on the other side
    although the page reaches past the frame there too.
    """
    frame, words = Frame(style), style.circuits.xy(*edges(style))

    def over(page: Grid, quick: bool = False) -> Over:
        found = layers(page, built, style) if room is None else entries(page, built, room, style)[0]
        boxes = (taken or {}).get(page.label, 0.0)
        rows = frame.room(boxes)
        # The boxes stand right of the rows, so they take from the width only.
        named = [each._replace(boxes=boxes > 0 and each.more == "wider") for each in words]
        along, across = past(size(page, found, style, rows, quick), rows, style)
        return Over(named[0] if along else None, named[1] if across else None)

    return over


def scene(built: BuiltProject, sheet: BuiltSheet, style: Style) -> Scene:
    """Return the scene of *sheet*, drawn from its grid."""
    return draw(placed(built, sheet, style), built)
