"""Say which wire and which point of the built project each line of a page draws (decisions #136).

`owners(grid, built)` returns an `Owners`. `ferrule.grid.draw` reads it to
put each line of a page in the group of its wire, and each wire in the
group of its point, so that a live view can find them by their ids.

The point of a net is the one point that the ports of the net are on. A
net whose ports are on no point, or on several, has none.

A wire of the build is drawn along the shortest run of line cells from a
port of one of its ends to a port of the other. A port of an end is the
cell of the pin, or a name or an arrow of the wire's point when the page
draws no cell of that pin. Wires of one point can share cells, such as
the wires of a chain that start at one pin. A cell that several runs take
belongs to the wire with the shortest run, and to the one with the
smallest id of those. So the wire into a join keeps its own short stretch,
and the wire that goes on past the join keeps the rest.

The lead of a glyph's cell is the line from one open side to the pin of
the symbol. It belongs to the wire whose run leaves the cell by that side.

A page can draw a wire as one name that names both its ends, such as the
wire from a supply to the rail that a block starts from. A name names an
end that it lists, or the rail that it is the name of. The name then
belongs to that wire, or to the one with the smallest id when it names
several.
"""

from __future__ import annotations

from collections import deque
from collections.abc import Iterable
from dataclasses import dataclass, field

from ferrule.built import BuiltProject, BuiltWire
from ferrule.grid.cells import SIDES, STEP, Grid, Port, Side, groups
from ferrule.grid.nets import Node, edges, nets

Lead = tuple[int, int, Side]
"""The line of a glyph's cell from one open side to its pin, as (track, column, side)."""


@dataclass(frozen=True)
class Owners:
    """The wire and the point of each line of a page.

    `cells` maps each net of a wire or a hop cell to the id of the wire
    that it draws, and `leads` each lead of a glyph's cell. `names` maps
    the net of a name or an arrow that holds both ends of a wire to that
    wire. `points` maps each net of a cell to the id of its point.
    """

    cells: dict[Node, str] = field(default_factory=dict)
    leads: dict[Lead, str] = field(default_factory=dict)
    names: dict[Node, str] = field(default_factory=dict)
    points: dict[Node, str] = field(default_factory=dict)


def owners(grid: Grid, built: BuiltProject) -> Owners:
    """Return the wire and the point of each line of *grid*."""
    found = Owners()
    for net in nets(grid):
        if len(net.points) == 1:
            (point,) = net.points
            for node in net.nodes:
                found.points[node] = point
    runs: list[tuple[int, str, list[Node], list[Lead]]] = []
    for wire, drawing in _drawings(grid, built, built.wires).items():
        if isinstance(drawing, tuple):
            nodes, leads = drawing
            runs.append((len(nodes), wire.id, nodes, leads))
        else:
            for node in drawing:
                found.names.setdefault(node, wire.id)
    for _, wire, nodes, leads in sorted(runs):
        for node in nodes:
            found.cells.setdefault(node, wire)
        for lead in leads:
            found.leads.setdefault(lead, wire)
    return found


def _drawings(
    grid: Grid, built: BuiltProject, wires: Iterable[BuiltWire]
) -> dict[BuiltWire, tuple[list[Node], list[Lead]] | list[Node]]:
    """Return how *grid* draws each wire of *wires* that it draws, in the order of the ids.

    A wire drawn as a line has its line nodes and its two leads. A wire
    drawn as one name that names both its ends has the nets of those
    names.
    """
    joined = edges(grid)
    ports = [port for cell in grid.cells.values() for port in cell.ports]
    here = {port.pin for port in ports if port.pin}
    named = here | {name for port in ports for name in port.names}
    points = {port.point for port in ports if port.point}
    rails = {p.id: p.name for p in built.points if p.origin == "rail" and p.name is not None}
    found: dict[BuiltWire, tuple[list[Node], list[Lead]] | list[Node]] = {}
    for wire in sorted(wires, key=lambda w: w.id):
        start, end = wire.drawn or (wire.start, wire.end)
        # A port holds an end of a wire only by its pin, its names or the point of the wire.
        if wire.point not in points and not {start, end} & named:
            continue
        starts = _ports(grid, wire, start, here)
        ends = _ports(grid, wire, end, here)
        run = _run(grid, joined, starts, ends)
        if run is not None:
            found[wire] = run
            continue
        names = []
        for node in sorted(starts & ends):
            port = grid.cells[node[0], node[1]].port(node[2])
            assert port is not None
            if port.pin is None and all(_names(port, e, rails) for e in (start, end)):
                names.append(node)
        if names:
            found[wire] = names
    return found


def _run(
    grid: Grid, joined: dict[Node, set[Node]], starts: set[Node], ends: set[Node]
) -> tuple[list[Node], list[Lead]] | None:
    """Return the line nodes and the two leads of the shortest line from *starts* to *ends*, or None."""
    if not starts or not ends:
        return None
    # A breadth-first search through line cells, from every port of the start at once.
    before: dict[Node, Node | None] = dict.fromkeys(sorted(starts))
    todo = deque(sorted(starts))
    last: Node | None = None
    while todo and last is None:
        node = todo.popleft()
        for other in sorted(joined.get(node, ())):
            if other in before or other[0] < 0 or not _beside(node, other):
                continue
            if other in ends:
                before[other] = node
                last = other
                break
            if _line(grid, other):
                before[other] = node
                todo.append(other)
    if last is None:
        return None
    path: list[Node] = [last]
    while (prev := before[path[-1]]) is not None:
        path.append(prev)
    path.reverse()
    return path[1:-1], [_lead(path[0], path[1]), _lead(path[-1], path[-2])]


def _ports(grid: Grid, wire: BuiltWire, end: str, here: set[str]) -> set[Node]:
    """Return the nets of the glyph cells of *grid* that hold *end* of *wire*.

    A name or an arrow of the wire's point holds *end* only when no cell of
    the page holds the pin.
    """
    found: set[Node] = set()
    for (track, column), cell in grid.cells.items():
        if cell.token in ("wire", "hop"):
            continue
        for group in groups(cell):
            port = cell.port(group)
            if port is not None and _holds(port, wire, end, here):
                found.add((track, column, group))
    return found


def _names(port: Port, end: str, rails: dict[str, str]) -> bool:
    """Say whether the name of *port* lists *end* or is the name of rail *end*."""
    return end in port.names or (port.point is not None and rails.get(port.point) == end)


def _holds(port: Port, wire: BuiltWire, end: str, here: set[str]) -> bool:
    if port.pin == end or end in port.names:
        return True
    return end not in here and port.pin is None and port.point == wire.point


def _line(grid: Grid, node: Node) -> bool:
    """Say whether *node* is a net of a wire or a hop cell."""
    return grid.cells[node[0], node[1]].token in ("wire", "hop")


def _beside(a: Node, b: Node) -> bool:
    """Say whether *a* and *b* are in cells side by side, and not joined by a name alone."""
    return abs(a[0] - b[0]) + abs(a[1] - b[1]) == 1


def _lead(node: Node, toward: Node) -> Lead:
    """Return the lead of *node* on the side that faces *toward*."""
    step = (toward[0] - node[0], toward[1] - node[1])
    return (node[0], node[1], next(s for s in SIDES if STEP[s] == step))
