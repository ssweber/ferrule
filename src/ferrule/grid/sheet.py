"""Draw one ladder sheet of a built project from its grid: compose, layers, place, draw.

`placed()` is the one way to a drawn page. The composer, the layers and
the placement each read the symbols of a style, and `placed()` gives all
three the same style. `composed()` is the one way to a grid that the
placement takes. `Fitter` is the one place that states the frame of a page.
It tells `ferrule.grid.cut` whether a page fits, and it keeps the placed page
for `ferrule.grid.page`.

`ferrule.grid.page` draws whole pages from the same steps, with the
border, the figures and the cross-references.

The outputs of ferrule draw whole pages with `ferrule.grid.page`.
`placed()` and `scene()` draw one sheet with no border and no cut.
"""

from __future__ import annotations

from collections.abc import Mapping

from ferrule.built import BuiltProject, BuiltSheet
from ferrule.frame import Frame
from ferrule.grid.cells import Ask, Grid
from ferrule.grid.compose import grid
from ferrule.grid.cut import Edge, Over
from ferrule.grid.draw import draw
from ferrule.grid.layers import layers
from ferrule.grid.place import finished, past, place, settles, trial
from ferrule.grid.placed import Placed
from ferrule.grid.refs import Room, entries
from ferrule.grid.symbol import outputs, prints, spreads, stubs
from ferrule.grid.uses import Crossed
from ferrule.scene import Box, Scene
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


class Fitter:
    """Places the pages of *built*, says whether each one reaches past its frame, and keeps the placed page.

    The frame is the room for the rows of the page, `ferrule.frame.Frame.room`.
    It reaches to the figures or to the inner rectangle of the border on
    the right, and it ends `row_clear` above the title band.

    With *room*, the page is placed with a stand-in for each of its
    cross-references (`ferrule.grid.refs`). *taken* holds the width that
    the figures of a page take at its right edge, by the number of the page. The
    frame of that page is that much narrower.

    A `Fitter` is the `ferrule.grid.cut.Measure` of the cut. It remembers its
    answer for each page. It places a page again only when the last
    placement ended early and that answer doesn't settle the new question.
    """

    def __init__(
        self,
        built: BuiltProject,
        style: Style,
        room: Room | None = None,
        taken: Mapping[str, float] | None = None,
    ) -> None:
        self.built, self.style, self.room, self.taken = built, style, room, taken or {}
        # The answer for each page, and the placed page, or None when the placement ended early.
        self._known: dict[object, tuple[Over, Placed | None]] = {}

    def __call__(self, page: Grid, /, ask: Ask = "sides") -> Over:
        """Say where *page* reaches past its frame, as far as *ask* needs it (`ferrule.grid.cut.Measure`)."""
        return self._tried(page, ask)[0]

    def placed(self, page: Grid) -> Placed:
        """Return *page* with a place for everything, ready to draw."""
        _, found = self._tried(page, "sides")
        assert found is not None
        return finished(found)

    def rows(self, page: Grid) -> Box:
        """Return the frame of *page*."""
        return Frame(self.style).room(self.taken.get(page.label, 0.0))

    def _tried(self, page: Grid, ask: Ask) -> tuple[Over, Placed | None]:
        """Return where *page* reaches past its frame, and the placed page, or None when its placement ended early."""
        # The key is all that the page holds, in a form that a dict can look up.
        fields = vars(page).values()
        key = tuple(frozenset(f.items()) if isinstance(f, Mapping) else f for f in fields)
        known = self._known.get(key)
        if known is not None and (known[1] is not None or settles(ask, *known[0])):
            return known
        built, style, rows = self.built, self.style, self.rows(page)
        if self.room is None:
            given = layers(page, built, style)
        else:
            given = entries(page, built, self.room, style)[0]
        size, found = trial(page, given, style, rows, ask)
        along, across = past(size, rows, style)
        # The boxes stand right of the rows, so they take from the width only.
        boxes = self.taken.get(page.label, 0.0) > 0
        words = style.circuits.xy(*edges(style))
        named = [each._replace(boxes=boxes and each.more == "wider") for each in words]
        over = Over(named[0] if along else None, named[1] if across else None)
        self._known[key] = over, found
        return over, found


def scene(built: BuiltProject, sheet: BuiltSheet, style: Style) -> Scene:
    """Return the scene of *sheet*, drawn from its grid."""
    return draw(placed(built, sheet, style), built)
