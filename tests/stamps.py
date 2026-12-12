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
- Each net of a wire or a hop cell that carries a wire holds exactly
  two legs of it, and each leg of a wire faces a leg of the wire, or a
  port that is an end of the wire, a name that lists one, or a name of
  its point. So no wire is stamped on a spur off its run that the run
  can still reach.
- Each wire whose two ends the sheet draws is on a leg, or on a name
  that lists both ends (`Glyph.wire`).
- The point of each leg is the point of the net of its line.
"""

from __future__ import annotations

from ferrule.built import BuiltProject, BuiltWire
from ferrule.grid.cells import BACK, STEP, Grid, Port, Side, groups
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
    out += _spurs(found, built)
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
            # The names and the arrows of the point are one place: a run may go on from any of them.
            through = names if node in names else ()
            for other in (*joined.get(node, ()), *through):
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


def _spurs(found: Grid, built: BuiltProject) -> list[str]:
    """Return a sentence for each leg of a wire that is not on a path of two legs between its places."""
    out: list[str] = []
    wires = {wire.id: wire for wire in built.wires}
    held: dict[str, set[tuple[int, int, Side]]] = {}
    for (track, column), cell in found.cells.items():
        for leg in cell.legs:
            for wire in leg.wires:
                held.setdefault(wire, set()).add((track, column, leg.side))
    for wire_id, legs in sorted(held.items()):
        wire = wires[wire_id]
        for track, column, side in sorted(legs):
            cell = found.cells[track, column]
            group = next(group for group in groups(cell) if side in group)
            if cell.token in ("wire", "hop"):
                n = sum((track, column, s) in legs for s in group)
                if n != 2:
                    out.append(f"{wire_id} has {n} legs in the net {group} at {(track, column)}")
            elif not _holds(cell.port(group), wire):
                out.append(f"{wire_id} is on side {side} at {(track, column)}, no place of it")
            step = STEP[side]
            there = (track + step[0], column + step[1])
            far = found.cells.get(there)
            if far is None or (*there, BACK[side]) in legs:
                continue
            back = next((g for g in groups(far) if BACK[side] in g), None)
            if far.token in ("wire", "hop") or back is None or not _holds(far.port(back), wire):
                out.append(
                    f"{wire_id} is on side {side} at {(track, column)}, and faces no leg of it"
                )
    return out


def _holds(port: Port | None, wire: BuiltWire) -> bool:
    """Return whether a leg of *wire* may meet *port*: an end of it, a name that lists one, or a name of its point.

    A pin of the wire's point that is no end of it is no such place. A
    page that draws the wire from the tee on the line of another wire of
    its point puts it on the line from the tee, not on the line to that
    pin.
    """
    if port is None:
        return False
    ends = set(wire.drawn or (wire.start, wire.end))
    named = port.pin is None and port.point == wire.point
    return port.pin in ends or bool(ends & set(port.names)) or named
