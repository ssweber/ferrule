"""The wire of a row that grounds a supply, on the point of the line that the page draws it on.

`with power(X2), wire(TB2[22]): feed(PE)` bonds X2 to earth. A bond joins
no points, and its wire has the number and the point of the earth rail
(`BuiltWire.point`). The page draws that wire at the end of the line from
X2, and a line of the grid is on one point (`ferrule.grid.cells.Link`).
So the composer and the check of `ferrule.grid.nets` read the build
through `on_their_lines()`, which puts the wire on the point of its line.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from dataclasses import replace

from ferrule.built import BuiltEnd, BuiltGround, BuiltPinAt, BuiltPower, BuiltProject, BuiltRow


def on_their_lines(built: BuiltProject) -> BuiltProject:
    """Return *built* with the wire of each `feed(PE)` on the point of the row's line."""
    points = {
        pin.wire: pin.point
        for sheet in built.sheets
        for pin in _landings(sheet.blocks)
        if pin.wire is not None and pin.point is not None
    }
    if all(points.get(wire.id, wire.point) == wire.point for wire in built.wires):
        return built
    return replace(
        built,
        wires=[replace(wire, point=points.get(wire.id, wire.point)) for wire in built.wires],
    )


def _landings(body: Iterable[BuiltPower | BuiltRow | BuiltEnd]) -> Iterator[BuiltPinAt]:
    """Yield where each `feed(PE)` in *body* lands on its rail, at any depth."""
    for item in body:
        if not isinstance(item, BuiltEnd):
            yield from _landings(item.body)
        elif isinstance(item.item, BuiltGround):
            yield from (pin for line in item.item.pins for pin in line)
