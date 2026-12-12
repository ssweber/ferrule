"""Say which wire and which point of the built project each line of a page draws (decisions #136).

`owners(grid)` returns an `Owners`. `ferrule.grid.draw` reads it to put
each line of a page in the group of its wire, and each wire in the group
of its point, so that a live view can find them by their ids.

`owners()` reads only what the composer wrote on the cells: the legs of
each cell (`Cell.legs`), the point of each port, the wire that a name
draws by itself (`Glyph.wire`) and the run of each wire (`Grid.runs`).
It does not follow the lines of the page.

A line that several wires share belongs to one of them: the wire with the
shortest run, and the one with the smallest id of those. The run of a
wire counts the wire and hop cells of its sheet that its lines go
through, so a page of a cut sheet ranks its wires as the whole sheet
does. The line from a pin to the place where it splits to two branches
of an `Or` is such a line. So the wire into a join keeps its own short
stretch, and the wire that goes on past the join keeps the rest.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field

from ferrule.grid.cells import Grid, Side, groups

Node = tuple[int, int, str]
"""One net of a cell, as (track, column, the open sides that the net joins)."""

Lead = tuple[int, int, Side]
"""The line of a glyph's cell from one open side to its pin, as (track, column, side)."""


@dataclass(frozen=True)
class Owners:
    """The wire and the point of each line of a page.

    `cells` maps each net of a wire or a hop cell to the id of the wire
    that it draws, and `leads` each lead of a glyph's cell. `names` maps
    the net of a name that draws a wire by itself to that wire. `points`
    maps each net of a cell to the id of its point.
    """

    cells: dict[Node, str] = field(default_factory=dict)
    leads: dict[Lead, str] = field(default_factory=dict)
    names: dict[Node, str] = field(default_factory=dict)
    points: dict[Node, str] = field(default_factory=dict)


def owners(grid: Grid) -> Owners:
    """Return the wire and the point of each line of *grid*."""
    found = Owners()
    held: dict[Node, set[str]] = {}
    for (track, column), cell in grid.cells.items():
        for group in groups(cell):
            node = (track, column, group)
            legs = [leg for leg in cell.legs if leg.side in group]
            if cell.token in ("wire", "hop"):
                wires = {wire for leg in legs for wire in leg.wires}
                held[node] = wires
                point = next((leg.point for leg in legs if leg.point is not None), None)
            else:
                port = cell.port(group)
                point = port.point if port is not None else None
                wire = grid.glyphs[cell.glyph].wire if cell.glyph is not None else None
                if wire is not None:
                    found.names[node] = wire
            if point is not None:
                found.points[node] = point

    def shortest(wires: Iterable[str]) -> str:
        return min(wires, key=lambda wire: (grid.runs.get(wire, 0), wire))

    for node, wires in held.items():
        if wires:
            found.cells[node] = shortest(wires)
    for (track, column), cell in grid.cells.items():
        if cell.glyph is not None:
            for leg in cell.legs:
                if leg.wires:
                    found.leads[track, column, leg.side] = shortest(leg.wires)
    return found
