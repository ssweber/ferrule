"""Check the legs that the composer writes on the cells of a sheet (`Cell.legs`).

The composer stamps each line with the wires of the build that it draws,
and `ferrule.grid.owners` reads only those stamps. `leg_faults()` holds
them against what the sheet joins, which `ferrule.grid.nets` reads from
the open sides of the cells alone:

- The lines that carry a wire run from a place of one of its ends to a
  place of the other, and no line carries it off that run. A place of
  an end is a port of the pin, or a name that lists the end. The names
  and the arrows of the wire's point are one place, because they join.
  When the sheet draws no cell of an end, each of them holds that end.
- Each wire whose two ends the sheet draws is on a leg, or on a name
  that lists both ends (`Glyph.wire`).
- The point of each leg is the point of the net of its line.
"""

from __future__ import annotations

from ferrule.built import BuiltProject, BuiltWire
from ferrule.grid.cells import Grid, Port, groups
from ferrule.grid.nets import Node, edges, nets


def leg_faults(found: Grid, built: BuiltProject) -> list[str]:
    """Return each rule of the module docstring that the legs of *found* break, as a sentence."""
    out: list[str] = []
    joined = edges(found)
    carried: dict[str, set[Node]] = {}
    ports: dict[Node, Port] = {}
    legged: set[str] = set()
    for (track, column), cell in found.cells.items():
        for leg in cell.legs:
            legged.update(leg.wires)
        for group in groups(cell):
            node = (track, column, group)
            if cell.token in ("wire", "hop"):
                for leg in cell.legs:
                    if leg.side in group:
                        for wire in leg.wires:
                            carried.setdefault(wire, set()).add(node)
            elif (port := cell.port(group)) is not None:
                ports[node] = port
    for net in nets(found):
        if len(net.points) != 1:
            continue
        (point,) = net.points
        for track, column, group in net.nodes:
            cell = found.cells.get((track, column))
            for leg in cell.legs if cell is not None else ():
                if leg.side in group and leg.point != point:
                    out.append(
                        f"the leg {leg.side} at {(track, column)} says {leg.point}, and its net {point}"
                    )
    on = {name for port in ports.values() for name in (port.pin, *port.names) if name}
    whole = {glyph.wire for glyph in found.glyphs if glyph.wire is not None}
    rails = {p.id: p.name for p in built.points if p.origin == "rail" and p.name is not None}
    for wire in built.wires:
        start, end = wire.drawn or (wire.start, wire.end)
        if wire.id not in legged and wire.id not in whole and {start, end} <= on:
            out.append(f"{wire.id} has both ends on the sheet, and no leg carries it")
        lines = carried.get(wire.id, set())
        if not lines:
            continue
        starts, ends = _places(ports, wire, start, on, rails), _places(ports, wire, end, on, rails)
        if starts & ends:
            continue
        names = {n for n, port in ports.items() if port.pin is None and port.point == wire.point}
        allowed = lines | starts | ends | names
        seen = set(starts)
        todo = list(starts)
        while todo:
            node = todo.pop()
            for other in joined.get(node, ()):
                if other in allowed and other not in seen:
                    seen.add(other)
                    todo.append(other)
        if not seen & ends:
            out.append(f"the lines of {wire.id} do not run from {start} to {end}")
        elif stray := sorted(lines - seen):
            out.append(f"{wire.id} is on {stray}, off its run from {start} to {end}")
    return out


def _places(
    ports: dict[Node, Port], wire: BuiltWire, end: str, on: set[str], rails: dict[str, str]
) -> set[Node]:
    """Return the nets of the ports that hold *end* of *wire*: its pin, a name that lists it, or a name of the point."""
    found = {
        node
        for node, port in ports.items()
        if port.pin == end
        or end in port.names
        or (port.pin is None and port.point is not None and rails.get(port.point) == end)
    }
    if found or end in on:
        return found
    return {node for node, port in ports.items() if port.pin is None and port.point == wire.point}
