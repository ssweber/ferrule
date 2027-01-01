"""Say which wire and which point of the built project each line of a page draws.

`owners(grid)` returns an `Owners`. `ferrule.grid.draw` reads it to put
each line of a page in the group of its wire, and each wire in the group
of its point, so that a live view can find them by their ids.

`owners()` reads only what the composer wrote on the cells: the links of
each cell (`Grid.link`), the point of each port, the wire that a name
draws by itself (`Glyph.wire`) and the run of each wire (`Grid.runs`).
It does not follow the lines of the page.

A line that several wires share belongs to one of them: the wire with the
shortest run, and the one with the smallest id of those. The run of a
wire counts the links of its sheet that it runs along, the measure by
which the composer takes the shortest way of a wire, so a page of a cut
sheet ranks its wires as the whole sheet does. The line from a pin to the place where it splits to two branches
of an `Or` is such a line. So the wire into a join keeps its own short
stretch, and the wire that goes on past the join keeps the rest.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING

from ferrule.grid.cells import SIDES, Grid, Link, Side, groups

if TYPE_CHECKING:
    from ferrule.ids import NodeId, WireId

Node = tuple[int, int, str]
"""One net of a cell, as (track, column, the open sides that the net joins)."""

Lead = tuple[int, int, Side]
"""The line of a glyph's cell from one open side to its pin, as (track, column, side)."""


@dataclass(frozen=True)
class Owners:
    """The wire and the point of each line of a page.

    `cells` maps each net of a wire or a crossing cell to the id of the wire
    that it draws, and `leads` each lead of a glyph's cell and each side of a
    cell with `Cell.slant`. `names` maps
    the net of a name that draws a wire by itself to that wire. `points`
    maps each net of a cell to the id of its point.
    """

    cells: dict[Node, WireId] = field(default_factory=dict)
    leads: dict[Lead, WireId] = field(default_factory=dict)
    names: dict[Node, WireId] = field(default_factory=dict)
    points: dict[Node, NodeId] = field(default_factory=dict)


def owners(grid: Grid) -> Owners:
    """Return the wire and the point of each line of *grid*."""
    found = Owners()
    held: dict[Node, set[WireId]] = {}
    links: dict[tuple[int, int, Side], Link] = {
        (*at, side): link
        for at, cell in grid.cells.items()
        for side in SIDES
        if side in cell.sides and (link := grid.link(at, side)) is not None
    }
    for (track, column), cell in grid.cells.items():
        for group in groups(cell):
            node = (track, column, group)
            held_here = [
                links[k]
                for side in SIDES
                if (k := (track, column, side)) in links and side in group
            ]
            if cell.token in ("wire", "crossing"):
                wires = {wire for link in held_here for wire in link.wires}
                held[node] = wires
                point = next((link.point for link in held_here if link.point is not None), None)
            else:
                port = cell.port(group)
                point = port.point if port is not None else None
                wire = grid.glyphs[cell.glyph].wire if cell.glyph is not None else None
                if wire is not None:
                    found.names[node] = wire
            if point is not None:
                found.points[node] = point

    def shortest(wires: Iterable[WireId]) -> WireId:
        return min(wires, key=lambda wire: (grid.runs.get(wire, 0), wire))

    for node, wires in held.items():
        if wires:
            found.cells[node] = shortest(wires)
    for (track, column, side), link in links.items():
        cell = grid.cells[track, column]
        if (cell.glyph is not None or cell.slant) and link.wires:
            found.leads[track, column, side] = shortest(link.wires)
    return found
