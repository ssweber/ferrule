"""Check the links that the composer writes on the cells of a sheet (`Grid.link`).

The composer stamps each line with the wires of the build that it draws,
and `ferrule.grid.owners` reads only those stamps. `leg_faults()` holds
them against what the sheet joins, which `ferrule.grid.nets` reads from
the open sides of the cells alone:

- The lines that carry a wire run from a place of one of its ends to a
  place of the other, and no line carries it off that run. A place of
  an end is a port of the pin, or a name that lists the end. The names
  and the arrows of the wire's point are one place, because they join.
  When the sheet draws no cell of an end, each of them holds that end.
- Each net of a wire or a crossing cell that carries a wire has exactly
  two of its sides on links of it, and a link of a wire at a glyph's
  cell meets a port that is an end of the wire, a name that lists one,
  or a name of its point. So no wire is stamped on a spur off its run
  that the run can still reach.
- Each wire whose two ends the sheet draws is on a link, or on a name
  that lists both ends (`Glyph.wire`).
- The point of each link is the point of the net of its line.

A leg here is one side of a cell with the link on it. `link_faults()`
holds the cells to their links: each open side is one link, owned by
the cell on its W or N side.
"""

from __future__ import annotations

from heapq import heappop, heappush

from ferrule.built import BuiltProject, BuiltWire
from ferrule.grid.cells import BACK, SIDES, STEP, Grid, Link, Port, Side, groups
from ferrule.grid.nets import Node, edges, nets
from ferrule.grid.stamp import _Ways


def legs(found: Grid) -> dict[tuple[int, int, Side], Link]:
    """Return the link on each open side of each cell of *found*, by (track, column, side)."""
    return {
        (*at, side): link
        for at, cell in found.cells.items()
        for side in SIDES
        if side in cell.sides and (link := found.link(at, side)) is not None
    }


def link_faults(found: Grid) -> list[str]:
    """Return a sentence for each open side of a cell of *found* that is not one link.

    A cell owns a link on its E side and on its S side exactly where the
    side is open. Its W side and its N side are open exactly where the
    neighbour on that side owns a link toward it.
    """
    out: list[str] = []
    for (track, column), cell in sorted(found.cells.items()):
        owned = {"E": cell.east, "S": cell.south}
        for side, link in owned.items():
            if (side in cell.sides) != (link is not None):
                out.append(f"side {side} of {(track, column)} is {cell.sides}, and its link {link}")
        for side in "NW":
            step = STEP[side]
            far = found.cells.get((track + step[0], column + step[1]))
            link = None if far is None else far.east if side == "W" else far.south
            if (side in cell.sides) != (link is not None):
                out.append(
                    f"side {side} of {(track, column)} is {cell.sides}, and no link faces it"
                )
    return out


def leg_faults(found: Grid, built: BuiltProject) -> list[str]:
    """Return each rule of the module docstring that the legs of *found* break, as a sentence."""
    out: list[str] = []
    joined = edges(found)
    carried: dict[str, set[Node]] = {}
    ports: dict[Node, Port] = {}
    held = legs(found)
    legged = {wire for link in held.values() for wire in link.wires}
    for (track, column), cell in found.cells.items():
        for group in groups(cell):
            node = (track, column, group)
            if cell.token in ("wire", "crossing"):
                for side in (side for side in SIDES if side in group):
                    for wire in (held.get((track, column, side)) or Link(None)).wires:
                        carried.setdefault(wire, set()).add(node)
            elif (port := cell.port(group)) is not None:
                ports[node] = port
    for net in nets(found):
        if len(net.points) != 1:
            continue
        (point,) = net.points
        for track, column, group in net.nodes:
            for side in (side for side in SIDES if side in group):
                link = held.get((track, column, side))
                if link is not None and link.point != point:
                    out.append(
                        f"the link {side} at {(track, column)} says {link.point}, and its net {point}"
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
    for (track, column, side), link in legs(found).items():
        for wire in link.wires:
            held.setdefault(wire, set()).add((track, column, side))
    for wire_id, sides in sorted(held.items()):
        wire = wires[wire_id]
        for track, column, side in sorted(sides):
            cell = found.cells[track, column]
            group = next(group for group in groups(cell) if side in group)
            if cell.token in ("wire", "crossing"):
                n = sum((track, column, s) in sides for s in group)
                if n != 2:
                    out.append(f"{wire_id} has {n} legs in the net {group} at {(track, column)}")
            elif not _holds(cell.port(group), wire):
                out.append(f"{wire_id} is on side {side} at {(track, column)}, no place of it")
            step = STEP[side]
            there = (track + step[0], column + step[1])
            far = found.cells.get(there)
            if far is None or (*there, BACK[side]) in sides:
                continue
            back = next((g for g in groups(far) if BACK[side] in g), None)
            if (
                far.token in ("wire", "crossing")
                or back is None
                or not _holds(far.port(back), wire)
            ):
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


def exact_way(ways: _Ways) -> tuple[tuple[int, int, Side], ...] | None:
    """Return the links of the shortest way of a wire as `_Ways.shortest()` defines it, by the slowest search.

    This takes one link at a time, where the stamper takes a run of
    links in one step, and keeps every way apart by the place that it
    reached, how it came there and every link that it took. It returns
    the first way to reach the far end, which is the shortest with the
    links that come first, since no step makes a way shorter.
    """
    start, end = ways.ends[0], ways.ends[-1]
    if start == end:
        return None
    goal = ("end", end)
    first = ("end", start)
    todo: list = [(0, 0, (), first, "jump")]
    seen: set = set()
    while todo:
        named, cost, way, place, by = heappop(todo)
        if place == goal:
            return way
        if (place, by, way) in seen:
            continue
        seen.add((place, by, way))
        steps = [(c, other, came) for c, run, other, came in ways._steps(place, by) if run is None]
        if place[0] == "net":
            node = place[1]
            glyph = ways.cells[node[:2]].token not in ("wire", "crossing")
            if not (glyph and by == "link"):
                for key, point, side, far in ways.sheet.steps[node]:
                    if point != ways.wire.point or key in way:
                        continue
                    if not (ways._into(node, side) and ways._into(far, BACK[side])):
                        continue
                    more = tuple(sorted((*way, key)))
                    heappush(todo, (named, cost + 1, more, ("net", far), "link"))
        for (through, more), other, came in steps:
            if place == first:
                came = "start"
            if other[0] == "end" and other != goal:
                continue
            heappush(todo, (max(named, through), cost + more, way, other, came))
    return None


def links_of(ways: _Ways) -> tuple[tuple[int, int, Side], ...] | None:
    """Return the links of the way that `_Ways.shortest()` finds, in sorted order, or None."""
    way = ways.shortest()
    if way is None:
        return None
    return tuple(sorted(key for first in way for key in ways.sheet.keys[first]))
