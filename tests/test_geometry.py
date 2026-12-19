"""The lines that a page of Tumbler draws join the pins that the grid joins.

The oracle reads the grid by identity (decisions #167, as #186 amends it).
This file holds the one check that reads the drawn lines instead. It takes
the scene of each page of Tumbler and finds which pins its lines join from
their places alone:

- Two wire lines join when an end of one lies on the other. An arc of a
  hop joins the lines at its ends. A line that crosses another with no end
  on it does not join it.
- A pin of a symbol is on each wire line that passes over the place of
  the pin. A screw joins the lines at both its sides, through its symbol.
- The lines that end in the cell of a name or an arrow, and the stubs that
  end at the name of a point, are one group for each point. The group
  holds the point as a member, "@" and its id, so a group with no pin
  counts too. The grid's side holds the point of each name, arrow and
  stub in the same way.

The figures of a page are left out: their stubs are no part of the rows.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Sequence
from itertools import pairwise

import pytest
from test_grid import TUMBLER
from ways import STYLES

import ferrule
from ferrule.built import BuiltProject
from ferrule.grid.cells import CUT_KINDS, NAME_KINDS, cells_of, groups
from ferrule.grid.nets import nets
from ferrule.grid.page import Page, draw, package
from ferrule.grid.place import Placed
from ferrule.ids import NodeId
from ferrule.scene import Arc, Group, Item, Line, Polyline
from ferrule.style import PRESETS

NEAR = 0.01

Point = tuple[float, float]


def _drawn(items: Sequence[Item]) -> Iterator[Line | Polyline | Arc]:
    """Yield each wire line and each arc of a hop of *items*, outside the figures."""
    for item in items:
        if isinstance(item, Group):
            if item.classes != ("figure",):
                yield from _drawn(item.items)
        elif isinstance(item, (Line, Polyline, Arc)) and item.role == "line":
            yield item


def _on(at: Point, a: Point, b: Point) -> bool:
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = dx * dx + dy * dy
    if length == 0:
        return math.dist(at, a) <= NEAR
    t = max(0.0, min(1.0, ((at[0] - a[0]) * dx + (at[1] - a[1]) * dy) / length))
    return math.dist(at, (a[0] + t * dx, a[1] + t * dy)) <= NEAR


class Lines:
    """The wire lines of a scene, in groups of lines that touch."""

    def __init__(self, items: Sequence[Item]) -> None:
        self.pieces: list[tuple[list[tuple[Point, Point]], list[Point]]] = []
        for shape in _drawn(items):
            match shape:
                case Line():
                    ends = [(shape.x1, shape.y1), (shape.x2, shape.y2)]
                    self.pieces.append(([(ends[0], ends[1])], ends))
                case Polyline():
                    points = list(shape.points)
                    self.pieces.append((list(pairwise(points)), [points[0], points[-1]]))
                case Arc():
                    ends = [
                        (
                            shape.cx + shape.r * math.cos(math.radians(angle)),
                            shape.cy + shape.r * math.sin(math.radians(angle)),
                        )
                        for angle in (shape.start, shape.end)
                    ]
                    self.pieces.append(([], ends))
        self.parent = list(range(len(self.pieces)))
        for i, (_, ends) in enumerate(self.pieces):
            for end in ends:
                self.join([i, *self.over(end)])

    def find(self, i: int) -> int:
        while self.parent[i] != i:
            self.parent[i] = self.parent[self.parent[i]]
            i = self.parent[i]
        return i

    def join(self, pieces: Sequence[int]) -> None:
        for i in pieces[1:]:
            self.parent[self.find(i)] = self.find(pieces[0])

    def over(self, at: Point) -> list[int]:
        """Return each piece that passes over *at* or ends there."""
        return [
            i
            for i, (lines, ends) in enumerate(self.pieces)
            if any(_on(at, a, b) for a, b in lines) or any(math.dist(at, e) <= NEAR for e in ends)
        ]


def drawn_sets(items: Sequence[Item], put: Placed) -> set[frozenset[str]]:
    """Return the pins and points that the wire lines of *items* join, one set for each group."""
    lines = Lines(items)
    grid = put.grid
    named: dict[NodeId, list[int]] = {}
    places: list[tuple[str, Point]] = []
    for glyph, symbol in zip(grid.glyphs, put.glyphs, strict=True):
        if glyph.kind in CUT_KINDS:
            # The arrow and the name of a page cut are a piece of the line and no name.
            continue
        if glyph.kind in NAME_KINDS:
            for at in cells_of(glyph):
                box = put.box(*at)
                inside = [
                    i
                    for i, (_, ends) in enumerate(lines.pieces)
                    if any(
                        box.x - NEAR <= x <= box.x + box.w + NEAR
                        and box.y - NEAR <= y <= box.y + box.h + NEAR
                        for x, y in ends
                    )
                ]
                for port in grid.cells[at].ports:
                    if port.point is not None:
                        named.setdefault(port.point, []).extend(inside)
            continue
        for line, at in enumerate(cells_of(glyph)):
            cell = grid.cells[at]
            for sides, port in zip(groups(cell), cell.ports, strict=True):
                ins = ("in",) if sides == "W" else ("out",) if sides == "E" else ("in", "out")
                pins = [symbol.pin(name, line) for name in ins]
                at_pins = [(p.x, p.y) for p in pins if p is not None]
                if port.pin is not None:
                    places += [(str(port.pin), place) for place in at_pins]
                if len(ins) == 2:
                    # A screw joins the lines at both its sides, through its symbol.
                    lines.join([i for place in at_pins for i in lines.over(place)])
    for stub in grid.stubs:
        pin = put.glyphs[stub.glyph].pin(stub.name, 0)
        assert pin is not None
        places += [(str(port.pin), (pin.x, pin.y)) for port in stub.pins if port.pin is not None]
        if stub.to.point is not None:
            named.setdefault(stub.to.point, []).extend(lines.over((pin.x, pin.y)))
    for pieces in named.values():
        lines.join(pieces)
    held: dict[int, set[str]] = {}
    for pin, place in places:
        for i in lines.over(place):
            held.setdefault(lines.find(i), set()).add(pin)
    alone: set[frozenset[str]] = set()
    for point, pieces in named.items():
        for i in pieces:
            held.setdefault(lines.find(i), set()).add(f"@{point}")
        if not pieces:
            alone.add(frozenset({f"@{point}"}))
    return {frozenset(members) for members in held.values()} | alone


def grid_sets(page: Page) -> set[frozenset[str]]:
    """Return the pins of each net of the grid of *page*, and the point of each name on it."""
    found = {
        frozenset(
            str(p.pin) if p.pin is not None else f"@{p.point}"
            for p in net.ports
            if p.pin is not None or p.point is not None
        )
        for net in nets(page.placed.grid)
    }
    return found - {frozenset()}


@pytest.fixture(scope="module")
def tumbler() -> BuiltProject:
    return ferrule.build(ferrule.record(TUMBLER))


@pytest.mark.parametrize("preset", sorted(STYLES))
def test_the_lines_of_each_page_of_tumbler_join_the_pins_that_its_grid_joins(
    tumbler: BuiltProject, preset: str
) -> None:
    style = STYLES[preset]
    for page in package(tumbler, style).pages:
        items = draw(tumbler, page).items
        assert drawn_sets(items, page.placed) == grid_sets(page), page.label


def _cells(item: Item) -> Iterator[str]:
    """Yield the cell of each group of *item* that draws a wire cell with a shape."""
    if isinstance(item, Group):
        if item.classes == ("cell", "wire") and item.items:
            yield from (value for key, value in item.data if key == "cell")
        for inner in item.items:
            yield from _cells(inner)


def _without(item: Item, cut: str) -> Item | None:
    """Return *item* with no group of the wire cell *cut*."""
    if not isinstance(item, Group):
        return item
    if item.classes == ("cell", "wire") and ("cell", cut) in item.data:
        return None
    inner = [kept for each in item.items if (kept := _without(each, cut)) is not None]
    return Group(item.classes, tuple(inner), item.data, item.box, item.href)


def test_the_check_finds_each_wire_cell_taken_out(tumbler: BuiltProject) -> None:
    """Without the shapes of any one wire cell, the lines join other pins and points than the grid."""
    style = PRESETS["us"]
    cuts = 0
    for page in package(tumbler, style).pages:
        items = draw(tumbler, page).items
        # A cell of a column with no width draws no shape, so the test takes each one that does.
        for cut in sorted({at for item in items for at in _cells(item)}):
            fewer = [kept for item in items if (kept := _without(item, cut)) is not None]
            assert drawn_sets(fewer, page.placed) != grid_sets(page), (page.label, cut)
            cuts += 1
    assert cuts > 90


def test_the_check_finds_a_line_that_joins_two_nets(tumbler: BuiltProject) -> None:
    """A line drawn from a pin of one net to a pin of another joins what the grid keeps apart."""
    style = PRESETS["us"]
    falses = 0
    for page in package(tumbler, style).pages:
        items = draw(tumbler, page).items
        apart = sorted(sorted(each) for each in grid_sets(page) if any(":" in m for m in each))
        if len(apart) < 2:
            continue
        put = page.placed
        places: dict[str, tuple[float, float]] = {}
        for glyph, symbol in zip(put.grid.glyphs, put.glyphs, strict=True):
            for line, at in enumerate(cells_of(glyph)):
                cell = put.grid.cells[at]
                for name, port in (("in", cell.w), ("out", cell.e)):
                    pin = symbol.pin(name, line)
                    if port is not None and port.pin is not None and pin is not None:
                        places.setdefault(str(port.pin), (pin.x, pin.y))
        a, b = (next(m for m in pins if m in places) for pins in apart[:2])
        false = Line(*places[a], *places[b], role="line")
        assert drawn_sets([*items, false], put) != grid_sets(page), page.label
        falses += 1
    assert falses
