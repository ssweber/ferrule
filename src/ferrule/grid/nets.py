"""Read what a grid connects, and compare it with the wires of the built project.

`nets(grid)` joins cells by the one local rule of `ferrule.grid.cells`: two
cells side by side are joined when each has the side that faces the other
open, and `groups()` says which sides a token joins inside its cell. Every
name and arrow of one point is one net too, because that is what a name
means to a reader. A stub is one net with the names of its point, for the
same reason. Nothing here reads a coordinate, a text or a shape.

`check(grid, built, sheet)` returns what is wrong with the page:

- "short": a net that holds pins or names of two points.
- "undrawn": something that the sheet asks for and the page does not
  draw. The rules below say what a sheet asks for.
- "loose": an open side with no open side facing it.
- "false": a stretch of line that the build has no wire for. A stretch
  is the wire cells that are joined with no pin between them.
- "join": a wire cell with four open sides. Where two lines cross, the
  cell is a hop, so a reader never takes a crossing for a join.

A sheet asks its page for each of these:

- A cell for each pin that a header, a `load()`, a `sense()` or a
  `feed()` names: the first and the last pin of each line of a part, and
  the first terminal of a bank.
- A glyph with a cell for each part that a header or an end names. A part
  that the sheet names twice needs two glyphs.
- A cell for the pin that each line of a block starts at, or a name that
  gives the pin. A block that starts at the output of a supply is the
  exception, because the name of the output's rail stands for it.
- A name for each rail that a block starts from or returns to.
- An arrow for each `as` name of the sheet that a block of another sheet
  starts from.
- A net that joins the Return pin of each load with a name of the pin's
  point.
- A net that joins the first pin of each line of a block's body with the
  pin or the name that the block starts that line from. This holds for
  the blocks of the sheet itself, and not for a block inside a row.
- A net that holds both ends of each wire that the build puts on the
  sheet.
- A cell or a stub for each earth pin and each Return pin of a device on
  the page.

An end of a wire is on a net when the net has a port with that pin, or a
name that gives the pin or the rail. A wire can come from a pin that this
sheet does not name and no cell draws. That pin is on another page, and
the wire is on a net by its name: the net has a name, an arrow or a stub
of the wire's point. A pin that the sheet names is never on a net that
way. Neither is a terminal or a core that a wire of the sheet ends on.

A wire of another sheet counts for "false" too, because the line from a
pin to an arrow is the part of that wire that this page shows.

The check has three limits:

- "false" reads a stretch as a whole. When a stretch has one port on a
  pin and another port on a second pin of the same point, and the build
  has a wire between any two ports of the stretch, the check accepts
  every leg of the stretch. It does not ask for a wire along each leg.
- The check asks for a stub by the rule of `ferrule.grid.compose`: each
  earth pin and each Return pin of a device, when a glyph of the page
  draws the device with a symbol that has a pin for the stub. The check
  reads no symbol. It reads `Glyph.stubs`, which the composer fills from
  what its caller says about each symbol.
- The check does not ask for every name. It accepts a page without a
  name in three cases, because the page still joins the same pins:
  - Two names of one point stand on one net.
  - A rail has a name at each of two blocks, and no row hangs on one of
    them.
  - A name ends a line, and the block that starts from the name later
    joins no pin to it.
"""

from __future__ import annotations

from dataclasses import dataclass, field

from ferrule.built import (
    BuiltBranches,
    BuiltEnd,
    BuiltItem,
    BuiltLines,
    BuiltPartRef,
    BuiltPointRef,
    BuiltPower,
    BuiltProject,
    BuiltRailRef,
    BuiltRow,
    BuiltSheet,
    BuiltWire,
)
from ferrule.grid.cells import BACK, SIDES, STEP, Grid, Port, Side, groups

# The kinds of glyph that draw a part reference of a header or of an end.
_ROWS = ("part", "terminal", "core", "end")
# One net of one cell: its track, its column and the sides that it joins. Stub i of the grid is
# the node (-1, i, "stub").
Node = tuple[int, int, str]


@dataclass(frozen=True)
class Net:
    """One net of a page: its nodes, and the ports of its parts, screws, names and arrows."""

    nodes: frozenset[Node]
    ports: tuple[Port, ...]

    @property
    def points(self) -> frozenset[str]:
        """The ids of the built points of the net's ports."""
        return frozenset(p.point for p in self.ports if p.point is not None)


@dataclass(frozen=True)
class Fault:
    """One thing that `check()` found. `where` is a cell, or None for a pin or a wire that is not drawn."""

    kind: str
    text: str
    where: tuple[int, int] | None = None


def edges(grid: Grid) -> dict[Node, set[Node]]:
    """Return, for each net of each cell, the nets that it is joined to.

    These are the nets of the neighbour cells, and for a name, an arrow
    or a stub the other names, arrows and stubs of its point.
    """
    found: dict[Node, set[Node]] = {}
    for (track, column), cell in grid.cells.items():
        for group in groups(cell):
            node = (track, column, group)
            found.setdefault(node, set())
            for side in SIDES:
                other = _facing(grid, track, column, side) if side in group else None
                if other is not None:
                    found[node].add(other)
    named: dict[str, list[Node]] = {}
    for (track, column), cell in sorted(grid.cells.items()):
        if cell.token in ("name", "arrow") and cell.w is not None and cell.w.point is not None:
            for group in groups(cell):
                named.setdefault(cell.w.point, []).append((track, column, group))
    for i, stub in enumerate(grid.stubs):
        found[-1, i, "stub"] = set()
        if stub.to.point is not None:
            named.setdefault(stub.to.point, []).append((-1, i, "stub"))
    for nodes in named.values():
        for node in nodes[1:]:
            found[nodes[0]].add(node)
            found[node].add(nodes[0])
    return found


def _facing(grid: Grid, track: int, column: int, side: Side) -> Node | None:
    """Return the net of the neighbour on *side* that has the facing side open, or None."""
    dt, dc = STEP[side]
    cell = grid.cells.get((track + dt, column + dc))
    if cell is None:
        return None
    for group in groups(cell):
        if BACK[side] in group:
            return (track + dt, column + dc, group)
    return None


def nets(grid: Grid) -> list[Net]:
    """Return the nets of *grid*."""
    joined = edges(grid)
    seen: set[Node] = set()
    found: list[Net] = []
    for start in sorted(joined):
        if start in seen:
            continue
        seen.add(start)
        todo = [start]
        nodes = []
        while todo:
            node = todo.pop()
            nodes.append(node)
            for other in joined[node]:
                if other not in seen:
                    seen.add(other)
                    todo.append(other)
        ports: list[Port] = []
        for node in sorted(nodes):
            ports += _ports(grid, node)
        found.append(Net(frozenset(nodes), tuple(ports)))
    return found


def _ports(grid: Grid, node: Node) -> tuple[Port, ...]:
    """Return the ports of *node*: those of a stub, the one of a glyph's cell, or none."""
    track, column, group = node
    if track < 0:
        stub = grid.stubs[column]
        return (*stub.pins, stub.to)
    at = grid.cells[track, column].port(group)
    return (at,) if at is not None else ()


def _on(port_: Port, end: str) -> bool:
    return port_.pin == end or end in port_.names


def _holds(net: Net, wire: BuiltWire, end: str, here: set[str]) -> bool:
    """Say whether *net* holds *end* of *wire*.

    The net holds a pin of *here*, the pins that the sheet names or the
    page draws, only by a port. It holds any other pin by a name of the
    wire's point too.
    """
    if any(_on(p, end) for p in net.ports):
        return True
    if end in here:
        return False
    return any(p.pin is None and p.point == wire.point for p in net.ports)


def check(grid: Grid, built: BuiltProject, sheet: BuiltSheet) -> list[Fault]:
    """Return what the page of *grid* draws wrong, against what *built* puts on *sheet*."""
    found = [Fault(p.kind, p.text, (p.track, p.column)) for p in grid.problems]
    page = nets(grid)
    for net in page:
        if len(net.points) > 1:
            where = min(net.nodes)[:2]
            found.append(Fault("short", " and ".join(sorted(net.points)), where))
    ports = [p for cell in grid.cells.values() for p in cell.ports]
    cells = {p.pin for p in ports if p.pin is not None}
    given = {name for p in ports for name in p.names}
    given |= {name for stub in grid.stubs for name in stub.to.names}
    asked = _asked(built, sheet)
    found += [Fault("undrawn", pin) for pin in sorted(asked.named - cells)]
    found += [Fault("undrawn", pin) for pin in sorted(asked.started - asked.named - cells - given)]
    found += [Fault("undrawn", f"the name of rail {name}") for name in sorted(asked.rails - given)]
    placed = _placed(grid)
    for key, times in sorted(asked.parts.items(), key=str):
        if placed.get(key, 0) < times:
            found.append(Fault("undrawn", f"{key[0]}.{key[1]}" if key[1] else key[0]))
    arrows = {c.w.point for c in grid.cells.values() if c.token == "arrow" and c.w is not None}
    found += [Fault("undrawn", f"the arrow of {point}") for point in sorted(asked.away - arrows)]
    of = {node: net for net in page for node in net.nodes}
    for (track, column), cell in sorted(grid.cells.items()):
        if cell.token == "part" and cell.e is not None and cell.e.pin in asked.returns:
            net = of.get((track, column, "E"))
            point = asked.returns[cell.e.pin]
            if net is None or not any(p.pin is None and p.point == point for p in net.ports):
                where = (track, column)
                found.append(Fault("undrawn", f"the name that {cell.e.pin} returns to", where))
        if cell.w is None or cell.w.pin not in asked.hung:
            continue
        net = of.get((track, column, "W" if cell.token == "part" else cell.sides))
        points, pins = asked.hung[cell.w.pin]
        if net is None or not any(
            (p.point in points if p.pin is None else p.pin in pins) or pins.intersection(p.names)
            for p in net.ports
        ):
            found.append(Fault("undrawn", f"the line into {cell.w.pin}", (track, column)))
    here = asked.named | asked.started | asked.rails | cells | given
    here |= {p.pin for stub in grid.stubs for p in stub.pins if p.pin is not None}
    here |= asked.screws
    for wire in built.wires:
        start, end = wire.drawn or (wire.start, wire.end)
        if wire.sheet == sheet.number and not any(
            _holds(n, wire, start, here) and _holds(n, wire, end, here) for n in page
        ):
            found.append(Fault("undrawn", wire.id))
    found += [Fault("undrawn", pin) for pin in _unstubbed(grid, built)]
    for (track, column), cell in sorted(grid.cells.items()):
        for group in groups(cell):
            for side in SIDES:
                if side in group and _facing(grid, track, column, side) is None:
                    found.append(Fault("loose", f"side {side}", (track, column)))
        if cell.token == "wire" and len(cell.sides) < 2:
            found.append(Fault("loose", "a line that ends in the air", (track, column)))
        if cell.token == "wire" and len(cell.sides) == 4:
            found.append(Fault("join", "a wire with four open sides", (track, column)))
    for stretch, ends in stretches(grid):
        if not _wired(ends, built):
            where = min(stretch)
            found.append(Fault("false", f"a line of no wire, of {len(stretch)} cells", where))
    return found


def _placed(grid: Grid) -> dict[tuple[str, str | None], int]:
    """Return how many glyphs with a cell on the page draw each part in a header or at an end."""
    drawn = {cell.glyph for cell in grid.cells.values() if cell.glyph is not None}
    found: dict[tuple[str, str | None], int] = {}
    for index, glyph in enumerate(grid.glyphs):
        if index in drawn and glyph.kind in _ROWS and glyph.device is not None:
            key = (glyph.device, glyph.part)
            found[key] = found.get(key, 0) + 1
    return found


@dataclass
class _Asked:
    """What a sheet asks its page to draw. The module docstring states each rule.

    `named` holds the pins of the headers and the ends, and `started` the
    pins that the blocks start at. `rails` holds the name of each rail
    that a block starts from or returns to. `parts` counts the part
    references of the headers and the ends, by device and part. `returns`
    holds the Return pin of each line of each load, with its point. `away`
    holds the points of each `as` name that a block of another sheet
    starts from. `screws` holds each terminal and each core that a wire of
    the sheet ends on. `hung` holds the first pin of each line that the
    body of a block of the sheet starts with, when the pin is on the point
    that the block starts that line from. Its value is those points, and
    the pins that the block starts from on them.
    """

    named: set[str] = field(default_factory=set)
    started: set[str] = field(default_factory=set)
    rails: set[str] = field(default_factory=set)
    parts: dict[tuple[str, str | None], int] = field(default_factory=dict)
    returns: dict[str, str] = field(default_factory=dict)
    away: set[str] = field(default_factory=set)
    screws: set[str] = field(default_factory=set)
    hung: dict[str, tuple[set[str], set[str]]] = field(default_factory=dict)


def _asked(built: BuiltProject, sheet: BuiltSheet) -> _Asked:
    """Return what *sheet* asks its page to draw."""
    strips = {s.tag for s in built.strips} | {c.tag for c in built.cables}
    supplied = {p.id for p in built.points if p.origin == "rail" and p.name}
    elsewhere = {
        name
        for other in built.sheets
        if other is not sheet
        for block in other.blocks
        for name in _starts(block)
    }
    rails = {name: p.id for p in built.points for name in p.rails}
    found = _Asked()

    def starts(block: BuiltPower) -> list[tuple[str | None, str | None]]:
        """Return the point and the pin that each line of *block* starts from."""
        lines: list[tuple[str | None, str | None]] = []
        for source in block.sources:
            match source:
                case BuiltRailRef():
                    lines.append((rails.get(source.name), None))
                case BuiltPointRef():
                    lines += [(point, None) for point in source.points]
                case _:
                    for ref in _parts(source):
                        strip = ref.device in strips or ref.part is None
                        for line in ref.pins:
                            leaves = (line[0] if strip else line[-1]) if line else None
                            lines.append((leaves.point, leaves.pin) if leaves else (None, None))
        return lines

    def hang(
        item: BuiltPower | BuiltRow | BuiltEnd, lines: list[tuple[str | None, str | None]]
    ) -> None:
        """Note each pin that a line of *lines* enters *item* at."""
        match item:
            case BuiltPower():
                return
            case BuiltRow() if not item.items:
                for each in item.body:
                    hang(each, lines)
                return
            case BuiltRow():
                first = _first(item.items[0])
            case BuiltEnd():
                first = _first(item.item)
        for ref in first:
            for (point, pin), line in zip(lines, ref.pins, strict=False):
                if line and point is not None and line[0].point == point:
                    points, pins = found.hung.setdefault(line[0].pin, (set(), set()))
                    points.add(point)
                    pins.update([pin] if pin else [])

    def walk(item: BuiltPower | BuiltRow | BuiltEnd) -> None:
        match item:
            case BuiltEnd():
                heads: tuple[BuiltItem, ...] = (item.item,)
                for ref in _parts(item.item) if item.kind == "load" else ():
                    for line in ref.pins:
                        if len(line) > 1 and line[-1].point is not None:
                            found.returns[line[-1].pin] = line[-1].point
            case BuiltRow():
                heads = item.items
                for name in item.points:
                    if name.name is not None and name.name in elsewhere:
                        found.away.update(name.points)
            case BuiltPower():
                heads = ()
                for source in (*item.sources, item.ret):
                    if isinstance(source, BuiltRailRef):
                        found.rails.add(source.name)
                for ref in (ref for source in item.sources for ref in _parts(source)):
                    strip = ref.device in strips or ref.part is None
                    for line in filter(None, ref.pins):
                        leaves = line[0] if strip else line[-1]
                        if len(line) > 1 or leaves.point not in supplied:
                            found.started.add(leaves.pin)
        for ref in (ref for head in heads for ref in _parts(head)):
            strip = ref.device in strips or ref.part is None
            key = (ref.device, ref.part)
            found.parts[key] = found.parts.get(key, 0) + 1
            for line in filter(None, ref.pins):
                found.named.update(pin.pin for pin in (line[:1] if strip else (line[0], line[-1])))
        if not isinstance(item, BuiltEnd):
            for each in item.body:
                walk(each)

    for block in sheet.blocks:
        walk(block)
        # A block inside a row may go on from a line of the row, so only the sheet's own blocks
        # count here.
        for each in block.body:
            hang(each, starts(block))
    for wire in built.wires:
        if wire.sheet == sheet.number:
            ends = wire.drawn or (wire.start, wire.end)
            found.screws.update(end for end in ends if end.partition(":")[0] in strips)
    return found


def _starts(item: BuiltPower | BuiltRow | BuiltEnd) -> list[str]:
    """Return the `as` name of each point that a block in *item* starts from, at any depth."""
    if isinstance(item, BuiltEnd):
        return []
    found = [name for each in item.body for name in _starts(each)]
    if isinstance(item, BuiltPower):
        found += [s.name for s in item.sources if isinstance(s, BuiltPointRef) and s.name]
    return found


def _first(item: BuiltItem) -> list[BuiltPartRef]:
    """Return each part reference that a line enters *item* at."""
    match item:
        case BuiltPartRef():
            return [item]
        case BuiltBranches() if item.kind == "or":
            return [ref for each in item.items for ref in _first(each)]
        case BuiltBranches():
            return _first(item.items[0]) if item.items else []
        case _:
            return []


def _parts(item: BuiltItem) -> list[BuiltPartRef]:
    """Return each part reference in *item*, at any depth."""
    match item:
        case BuiltPartRef():
            return [item]
        case BuiltLines():
            return list(item.places)
        case BuiltBranches():
            return [ref for each in item.items for ref in _parts(each)]
        case _:
            return []


def _unstubbed(grid: Grid, built: BuiltProject) -> list[str]:
    """Return each earth pin and each Return pin of a device on the page that nothing draws.

    A device counts when it is not drawn as a block, and a glyph of the
    page draws one of its parts with a symbol that has a pin for the stub
    (`Glyph.stubs`). Its earth pins are the pins that a `.pin()` puts on
    an earth rail. Its Return pins are those that no part holds and that
    the build has on a point (decisions #175).
    """
    kinds = ("part", "end", "source")
    on_page = {(g.device, name) for g in grid.glyphs if g.kind in kinds for name in g.stubs}
    drawn = {p.pin for cell in grid.cells.values() for p in (cell.w, cell.e) if p is not None}
    drawn |= {p.pin for stub in grid.stubs for p in stub.pins}
    earth = {rail.name for rail in built.rails if rail.earth}
    found: list[str] = []
    for device in built.devices:
        if device.drawn_as == "block":
            continue
        pins: list[str] = []
        if (device.tag, "earth") in on_page:
            pins += [
                pin
                for entry in device.pinned
                if isinstance(entry.target, BuiltRailRef) and entry.target.name in earth
                for pin in entry.pins
            ]
        if (device.tag, "return") in on_page:
            pins += [pin for pin in device.returns if device.points.get(pin) is not None]
        found += [f"{device.tag}:{pin}" for pin in pins if f"{device.tag}:{pin}" not in drawn]
    return found


def stretches(grid: Grid) -> list[tuple[set[tuple[int, int]], list[Port]]]:
    """Return each stretch of line: wire cells joined with no pin between them, and the ports at its ends."""
    joined = edges(grid)
    seen: set[Node] = set()
    found = []
    for start in sorted(joined):
        if start in seen or start[0] < 0:
            continue
        if grid.cells[start[0], start[1]].token not in ("wire", "hop"):
            continue
        seen.add(start)
        todo = [start]
        cells: set[tuple[int, int]] = set()
        ports: list[Port] = []
        while todo:
            node = todo.pop()
            cells.add(node[:2])
            for other in sorted(joined[node]):
                at = grid.cells[other[0], other[1]].port(other[2])
                if at is not None:
                    ports.append(at)
                elif other not in seen:
                    seen.add(other)
                    todo.append(other)
        found.append((cells, ports))
    return found


def _wired(ports: list[Port], built: BuiltProject) -> bool:
    """Say whether the build has a reason for a line between two of *ports*.

    The reason is a wire or a link between two of their pins, or a point
    that the build gave no wire, such as an overload mounted on its
    contactor. A name or an arrow stands for every pin of its point. A
    line between two cells of one pin needs no wire: a header that names
    a contact twice draws it twice.
    """
    if len(ports) > 1 and ports[0].pin is not None and all(p.pin == ports[0].pin for p in ports):
        return True
    points = {p.point for p in ports if p.point is not None}
    if any(not p.wired for p in built.points if p.id in points):
        return True
    names = {p.point for p in ports if p.pin is None}

    def on(end: str, point: str) -> bool:
        return any(_on(p, end) for p in ports) or point in names

    for wire in built.wires:
        start, end = wire.drawn or (wire.start, wire.end)
        if on(start, wire.point) and on(end, wire.point):
            return True
    for link in built.links:
        if all(any(_on(p, f"{link.device}:{pin}") for p in ports) for pin in link.pins):
            return True
    return False
