"""Read what a grid connects, and compare it with the wires of the built project.

`nets(grid)` joins cells by the one local rule of `ferrule.grid.cells`: two
cells side by side are joined when each has the side that faces the other
open, and `groups()` says which sides a token joins inside its cell. Every
name and arrow of one point is one net too, because that is what a name
means to a reader. A stub is one net with the names of its point, for the
same reason. Nothing here reads a coordinate, a text or a shape.

`check(grid, built, sheet)` returns what is wrong with a sheet of one page.
`check_pages(pages, built, sheet)` does the same for a sheet that
`ferrule.grid.cut` cut into pages. It joins the cells of each page by
itself. Then every name, arrow and stub of one point is one net over all
the pages, because a reader follows a name from page to page.

The arrow and the name that a page cut puts on a line are the exception.
The two are one line: the check joins the arrow with the name that
answers it on the next page, and with nothing else. Neither is a name of
its point to the rules below, so the pages must draw every name and
arrow that the sheet draws as one page. Each fault is one of these:

- "short": a net that holds pins or names of two points.
- "undrawn": something that the sheet asks for and the page does not
  draw. The rules below say what a sheet asks for.
- "loose": an open side with no open side facing it, or an open side
  that no net of its cell joins, such as a line into a part from above.
- "false": a stretch of line that the build has no wire for. A stretch
  is the wire cells that are joined with no pin between them. A W port
  whose wire the build does not bring into its pin is "false" too.
- "join": a wire cell with four open sides. Where two lines cross, the
  cell is a crossing, so a reader never takes a crossing for a join.
- "continued": an arrow where a line goes on to another page, or a name
  where a line comes from one, that the other page does not answer. The
  rules for the two follow the list of what a sheet asks for.

A sheet asks its pages for each of these:

- A cell for each pin that a header, a `load()`, a `sense()` or a
  `feed()` names: the first and the last pin of each line of a part, and
  the first terminal of a bank.
- A glyph with a cell for each part that a header or an end names. A part
  that the sheet names twice needs two glyphs.
- For each wire that the build brings into the first pin of a line of
  such a part, a W port of that pin whose `Port.wire` is that wire. No
  W port of the pin names another wire. A W port of the pin names no
  wire only when the build brings none in. The composer draws a wire
  into a shared pin of a block device once on the sheet. The other
  lines into that pin have no W port.
- A cell for the pin that each line of a block starts at, or a name that
  gives the pin. A block that starts at the output of a supply is the
  exception, because the name of the output's rail stands for it.
- A name for each rail that a block starts from or returns to.
- An arrow for each `as` name of the sheet that a block of another sheet
  starts from.
- A net that joins the Return pin of each load with a name of the pin's
  point.
- For a Return pin with an odd return, such as
  `.pin("X2", And(~K1, DC_0V))`:
  - A glyph and a cell for each contact, as for a part of a header. A
    load that has the Return pin on two lines draws the contacts once.
  - A net that holds both ends of the wire into each contact.
  - A net that joins the pin after the last contact with a name of that
    pin's point. It holds both ends of each wire that a declaration lands
    on that pin. The page has such a net at one cell of that pin for
    each odd return that ends on it, right of the column where the rows
    end. A drawing can name the same contact a second time, which the
    build reports, and those other cells of the pin need no such net.
- A net that joins the first pin of each line of a block's body with the
  pin or the name that the block starts that line from. This holds for
  the blocks of the sheet itself, and not for a block inside a row.
  When the W port of the pin names the wire that it brings in, the net
  holds the far end of that wire instead, as for a wire of the sheet,
  because the wire says where the line comes from (decisions #196).
- A net that joins each cell of a terminal that the build picks from a
  bank with the pin or the name that a block of the sheet starts from
  the bank on the terminal's point. This holds for the terminals of the
  blocks of the sheet and of the blocks nested in them with no row
  between, and not for the first terminal of such a block, a full bank,
  or a terminal that a block inside a row picks. The terminal's cell
  brings in no wire, so this is what says that the line into it is
  drawn (decisions #196).
- A net that holds both ends of each wire that the build puts on the
  sheet.
- A cell or a stub for each earth pin and each Return pin of a device on
  one of the pages.

A page cut puts an arrow where a line leaves a page, and a name where the
line goes on. The glyph of the arrow is of the kind "onward", and the
glyph of the name is of the kind "from". The check asks each of them for
these:

- The arrow has one open side. It is N on the last track of its page, or
  W in the last column. The name has one open side. It is S on the first
  track of its page, or E in the first column.
- The glyph names the page that the line goes on to: the piece of the
  sheet below this one for an arrow under a column, and the piece right
  of it for an arrow at the end of a track (`Grid.piece`). A name names
  the piece above, or the piece to the left.
- That page has the other end of the line in the place that faces this
  one. For an arrow under a column, that is a name over the same column.
  For an arrow at the end of a track, that is a name at the start of the
  same track. The other end names this page, and it stands for the same
  point.
- The glyph stands for the point of its line, when the pins and the
  names on the line have a point.

So a line that a cut goes through has an arrow on the page before the cut
and a name on the page after. A side that a cut left open with no arrow
or name is "loose", because each page is read by itself.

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
  every link of the stretch. It does not ask for a wire along each link.
- The check asks for a stub by the rule of `ferrule.grid.compose`: each
  earth pin and each Return pin of a device, when a glyph of the page
  draws the device with a symbol that has a pin for the stub. The check
  reads no symbol. It reads `Glyph.stubs`, which the composer fills from
  what its caller says about each symbol.
- The check does not ask for every name of a rail or of an `as` point. It
  accepts a page without such a name in three cases, because the page
  still joins the same pins:
  - Two names of one point stand on one net.
  - A rail has a name at each of two blocks, and no row hangs on one of
    them.
  - A name ends a line, and the block that starts from the name later
    joins no pin to it.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field

from ferrule.built import (
    BuiltBranches,
    BuiltEnd,
    BuiltItem,
    BuiltLines,
    BuiltPartRef,
    BuiltPinAt,
    BuiltPointRef,
    BuiltPower,
    BuiltProject,
    BuiltRailRef,
    BuiltRow,
    BuiltSheet,
    BuiltWire,
    odd_returns,
)
from ferrule.grid.cells import (
    BACK,
    CUT_KINDS,
    SIDES,
    STEP,
    Cell,
    Grid,
    Port,
    Side,
    groups,
    parts_of,
)
from ferrule.grid.screws import Screws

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
class Joined:
    """One net of a sheet: the nets of its pages that are one net to a reader.

    The names of one point join them, and so does a line that a page cut
    goes through. `nodes` holds each node with the index of its page
    first.
    """

    nodes: frozenset[tuple[int, Node]]
    ports: tuple[Port, ...]

    @property
    def points(self) -> frozenset[str]:
        """The ids of the built points of the net's ports."""
        return frozenset(p.point for p in self.ports if p.point is not None)


@dataclass(frozen=True)
class Fault:
    """One thing that `check()` found.

    `where` is a cell, or None for a pin or a wire that is not drawn.
    `page` is the label of the page that the cell is on. It is None when
    `where` is None.
    """

    kind: str
    text: str
    where: tuple[int, int] | None = None
    page: str | None = None


def edges(grid: Grid) -> dict[Node, set[Node]]:
    """Return, for each net of each cell, the nets that it is joined to.

    These are the nets of the neighbour cells, and for a name, an arrow
    or a stub the other names, arrows and stubs of its point. The arrow
    and the name of a page cut join no name of their point.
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
        if _cut(grid, cell):
            continue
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
    """Return the ports of *node*: those of a stub, the one of a glyph's cell, or none.

    The arrow and the name of a page cut have none, because they are a
    piece of the line and no name of its point.
    """
    track, column, group = node
    if track < 0:
        stub = grid.stubs[column]
        return (*stub.pins, stub.to)
    cell = grid.cells[track, column]
    at = None if _cut(grid, cell) else cell.port(group)
    return (at,) if at is not None else ()


def _on(port_: Port, end: str) -> bool:
    return port_.pin == end or end in port_.names


def _holds(ports: Sequence[Port], wire: BuiltWire, end: str, here: set[str]) -> bool:
    """Say whether the net of *ports* holds *end* of *wire*.

    The net holds a pin of *here*, the pins that the sheet names or its
    pages draw, only by a port. It holds any other pin by a name of the
    wire's point too.
    """
    if any(_on(p, end) for p in ports):
        return True
    if end in here:
        return False
    return any(p.pin is None and p.point == wire.point for p in ports)


def joined(pages: Sequence[Grid]) -> list[Joined]:
    """Return the nets of a sheet whose pages are *pages*.

    A net of one page that has a name, an arrow or a stub of a point is
    one net with each net of another page that has one of the same point.
    The net of an arrow of a page cut is one net with the net of the name
    that answers it.
    """
    found: list[tuple[int, Net]] = [(k, net) for k, page in enumerate(pages) for net in nets(page)]
    of = {(k, node[:2]): i for i, (k, net) in enumerate(found) for node in net.nodes}
    parent = list(range(len(found)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    first: dict[str, int] = {}
    for i, (k, net) in enumerate(found):
        for point in sorted(_named(pages[k], net)):
            if point in first:
                parent[root(i)] = root(first[point])
            else:
                first[point] = i
    for k, page in enumerate(pages):
        for at, cell in sorted(page.cells.items()):
            other = _answer(pages, k, at) if _cut(page, cell) else None
            if other is not None:
                parent[root(of[k, at])] = root(of[other])
    merged: dict[int, list[int]] = {}
    for i in range(len(found)):
        merged.setdefault(root(i), []).append(i)
    return [
        Joined(
            frozenset((found[i][0], node) for i in each for node in found[i][1].nodes),
            tuple(port for i in each for port in found[i][1].ports),
        )
        for each in merged.values()
    ]


def _named(grid: Grid, net: Net) -> set[str]:
    """Return the point of each name, arrow and stub of *net*, which is a net of *grid*.

    The arrow and the name of a page cut are left out.
    """
    found: set[str] = set()
    for track, column, _ in net.nodes:
        if track < 0:
            at = grid.stubs[column].to
        else:
            cell = grid.cells[track, column]
            named = cell.token in ("name", "arrow") and not _cut(grid, cell)
            at = cell.w if named else None
        if at is not None and at.point is not None:
            found.add(at.point)
    return found


def check(grid: Grid, built: BuiltProject, sheet: BuiltSheet) -> list[Fault]:
    """Return what the page of *grid* draws wrong, against what *built* puts on *sheet*.

    *grid* is the whole sheet. `check_pages()` checks a sheet of several
    pages.
    """
    return check_pages((grid,), built, sheet)


def check_pages(pages: Sequence[Grid], built: BuiltProject, sheet: BuiltSheet) -> list[Fault]:
    """Return what *pages* draw wrong, against what *built* puts on *sheet*.

    *pages* holds every page of the sheet, in order.
    """
    found = [
        Fault(p.kind, p.text, (p.track, p.column), page.label)
        for page in pages
        for p in page.problems
    ]
    whole = joined(pages)
    for net in whole:
        if len(net.points) > 1:
            k, node = min(net.nodes)
            found.append(Fault("short", " and ".join(sorted(net.points)), node[:2], pages[k].label))
    every: list[tuple[int, tuple[int, int], Cell]] = [
        (k, at, cell) for k, page in enumerate(pages) for at, cell in sorted(page.cells.items())
    ]
    stubs = [stub for page in pages for stub in page.stubs]
    ports = [p for _, _, cell in every for p in cell.ports]
    cells = {p.pin for p in ports if p.pin is not None}
    given = {name for p in ports for name in p.names}
    given |= {name for stub in stubs for name in stub.to.names}
    asked = _asked(built, sheet)
    found += [Fault("undrawn", pin) for pin in sorted(asked.named - cells)]
    found += [Fault("undrawn", pin) for pin in sorted(asked.started - asked.named - cells - given)]
    found += [Fault("undrawn", f"the name of rail {name}") for name in sorted(asked.rails - given)]
    placed: dict[tuple[str, str | None], int] = {}
    for page in pages:
        for key, times in _placed(page).items():
            placed[key] = placed.get(key, 0) + times
    for key, times in sorted(asked.parts.items(), key=str):
        if placed.get(key, 0) < times:
            found.append(Fault("undrawn", f"{key[0]}.{key[1]}" if key[1] else key[0]))
    # The arrow of a page cut is no arrow to another sheet.
    arrows = {
        cell.w.point
        for k, _, cell in every
        if cell.token == "arrow" and cell.w is not None and not _cut(pages[k], cell)
    }
    found += [Fault("undrawn", f"the arrow of {point}") for point in sorted(asked.away - arrows)]
    carried = {(p.pin, p.wire) for _, _, cell in every if (p := cell.w) is not None}
    for pin, wires in sorted(asked.into.items()):
        found += [
            Fault("undrawn", f"{w} into {pin}") for w in sorted(wires) if (pin, w) not in carried
        ]
    for k, at, cell in every:
        port = cell.w
        if port is None or port.pin not in asked.into:
            continue
        wires = asked.into[port.pin]
        if port.wire in wires or (port.wire is None and not wires):
            continue
        text = f"{port.wire or 'no wire'} into {port.pin}"
        found.append(Fault("false", text, at, pages[k].label))
    of = {node: net for net in whole for node in net.nodes}
    here = asked.named | asked.started | asked.rails | cells | given
    here |= {p.pin for stub in stubs for p in stub.pins if p.pin is not None}
    here |= asked.screws
    by_id = {wire.id: wire for wire in built.wires}
    # The cells right of the loads that draw the pin after the last contact of an odd return,
    # by the pin: those whose net has a name of the pin's point, and the others.
    landed: dict[str, int] = {}
    open_cells: dict[str, list[Fault]] = {}
    for k, (track, column), cell in every:
        label = pages[k].label
        # The line leaves a part on its E side. A terminal that ends an odd return is one net.
        leaves = cell.e if cell.token == "part" else cell.w if cell.token == "screw" else None
        if leaves is not None and leaves.pin in asked.returns:
            net = of.get((k, (track, column, "E" if cell.token == "part" else cell.sides)))
            point = asked.returns[leaves.pin]
            lands = net is not None and any(p.pin is None and p.point == point for p in net.ports)
            fault = Fault(
                "undrawn", f"the name that {leaves.pin} returns to", (track, column), label
            )
            if leaves.pin not in asked.switched:
                if not lands:
                    found.append(fault)
            elif column > pages[k].end:
                if lands:
                    landed[leaves.pin] = landed.get(leaves.pin, 0) + 1
                else:
                    open_cells.setdefault(leaves.pin, []).append(fault)
        pin = cell.w.pin if cell.token == "screw" and cell.w and cell.w.wire is None else None
        if pin is not None and pin in asked.banked:
            net = of.get((k, (track, column, cell.sides)))
            if net is None or not any(_starts_at(net.ports, s) for s in asked.banked[pin]):
                text = f"the line into {pin}"
                found.append(Fault("undrawn", text, (track, column), label))
        if cell.w is None or cell.w.pin not in asked.hung:
            continue
        net = of.get((k, (track, column, "W" if cell.token == "part" else cell.sides)))
        # A W port that names the wire it brings in asks for the far end of that wire
        # (decisions #196). A port with no wire asks for the point or the pin of the block.
        brought = by_id.get(cell.w.wire) if cell.w.wire is not None else None
        if brought is not None:
            start, end = brought.drawn or (brought.start, brought.end)
            far = start if end == cell.w.pin else end
            fine = net is not None and _holds(net.ports, brought, far, here)
        else:
            points, pins = asked.hung[cell.w.pin]
            fine = net is not None and any(
                (p.point in points if p.pin is None else p.pin in pins)
                or pins.intersection(p.names)
                for p in net.ports
            )
        if not fine:
            text = f"the line into {cell.w.pin}"
            found.append(Fault("undrawn", text, (track, column), label))
    # A drawing can name a contact of an odd return a second time, which the build reports:
    # in a header, or among the contacts of another odd return. So the page must land as
    # many cells of the pin, right of the loads, as odd returns end on it.
    for name, count in sorted(asked.switched.items()):
        if landed.get(name, 0) < count:
            found += open_cells.get(name) or [Fault("undrawn", f"the name that {name} returns to")]
    for wire in built.wires:
        start, end = wire.drawn or (wire.start, wire.end)
        asks = wire.sheet == sheet.number or wire.id in asked.wires
        if asks and not any(
            _holds(n.ports, wire, start, here) and _holds(n.ports, wire, end, here) for n in whole
        ):
            found.append(Fault("undrawn", wire.id))
    found += [Fault("undrawn", pin) for pin in _unstubbed(pages, built)]
    for k, (track, column), cell in every:
        page = pages[k]
        for group in groups(cell):
            for side in SIDES:
                if side in group and _facing(page, track, column, side) is None:
                    found.append(Fault("loose", f"side {side}", (track, column), page.label))
        for side in set(cell.sides).difference(*groups(cell)):
            text = f"side {side}, which no net of the cell joins"
            found.append(Fault("loose", text, (track, column), page.label))
        if cell.token == "wire" and len(cell.sides) < 2:
            text = "a line that ends in the air"
            found.append(Fault("loose", text, (track, column), page.label))
        if cell.token == "wire" and len(cell.sides) == 4:
            text = "a wire with four open sides"
            found.append(Fault("join", text, (track, column), page.label))
    for stretch, ends in _stretches(pages):
        if not _wired(ends, built):
            k, at = min(stretch)
            text = f"a line of no wire, of {len(stretch)} cells"
            found.append(Fault("false", text, at, pages[k].label))
    found += _continued(pages, whole)
    return found


def _cut(grid: Grid, cell: Cell) -> bool:
    """Say whether *cell* of *grid* is an arrow or a name that a page cut put."""
    return cell.glyph is not None and grid.glyphs[cell.glyph].kind in CUT_KINDS


def _faces(page: Grid, at: tuple[int, int]) -> tuple[tuple[int, int], bool] | None:
    """Return the piece that the arrow or the name of a page cut at cell *at* leads to.

    The second value says whether the line runs down the sheet, between
    two tracks. The value is None when the cell is not at the edge of
    the page that its kind and its open side ask for.
    """
    cell = page.cells[at]
    assert cell.glyph is not None
    onward = page.glyphs[cell.glyph].kind == "onward"
    i, j = page.piece
    if onward:
        down = cell.sides == "N" and at[0] == len(page.tracks) - 1
        along = cell.sides == "W" and at[1] == page.columns - 1
    else:
        down = cell.sides == "S" and at[0] == 0
        along = cell.sides == "E" and at[1] == 0
    if cell.token != ("arrow" if onward else "name") or not (down or along):
        return None
    step = 1 if onward else -1
    return ((i + step, j) if down else (i, j + step)), down


def _answer(
    pages: Sequence[Grid], k: int, at: tuple[int, int]
) -> tuple[int, tuple[int, int]] | None:
    """Return the page and the cell of the other end of the cut line at cell *at* of page *k*.

    The value is None when no cell answers. The module docstring states
    the rules.
    """
    page = pages[k]
    cell = page.cells[at]
    faces = _faces(page, at)
    if faces is None or cell.glyph is None:
        return None
    piece, down = faces
    glyph = page.glyphs[cell.glyph]
    onward = glyph.kind == "onward"
    for other, far in enumerate(pages):
        if far.piece != piece or far.label != glyph.page or other == k:
            continue
        if onward:
            there = (0, at[1]) if down else (at[0], 0)
        else:
            there = (len(far.tracks) - 1, at[1]) if down else (at[0], far.columns - 1)
        end = far.cells.get(there)
        if (
            end is not None
            and end.glyph is not None
            and far.glyphs[end.glyph].kind == ("from" if onward else "onward")
            and far.glyphs[end.glyph].page == page.label
            and _faces(far, there) == (page.piece, down)
            and end.w is not None
            and cell.w is not None
            and end.w.point == cell.w.point
        ):
            return other, there
    return None


def _continued(pages: Sequence[Grid], whole: Sequence[Joined]) -> list[Fault]:
    """Return each arrow and name of a page cut that is wrong.

    The other page does not answer it, or it stands for a point that its
    line is not on. *whole* holds the nets of the sheet. The module
    docstring states the rules.
    """
    labels = {page.piece: page.label for page in pages}
    of = {(k, node[:2]): net for net in whole for k, node in net.nodes}
    found: list[Fault] = []
    for k, page in enumerate(pages):
        for at, cell in sorted(page.cells.items()):
            if not _cut(page, cell):
                continue
            assert cell.glyph is not None
            glyph = page.glyphs[cell.glyph]
            point = cell.w.point if cell.w is not None else None
            if _answer(pages, k, at) is not None:
                on = of[k, at].points
                if on and point not in on:
                    text = f"the {cell.token} stands for {point}, and its line is on {min(on)}"
                    found.append(Fault("continued", text, at, page.label))
                continue
            faces = _faces(page, at)
            if faces is None:
                text = f"{cell.token} with the sides {cell.sides or 'none'} is no end of a cut line"
            elif labels.get(faces[0]) != glyph.page or glyph.page is None:
                way = "goes on to" if glyph.kind == "onward" else "comes from"
                text = (
                    f"the line of {point} {way} page {labels.get(faces[0])}, and its"
                    f" {cell.token} names page {glyph.page}"
                )
            else:
                text = f"page {glyph.page} has no other end of the line of {point}"
            found.append(Fault("continued", text, at, page.label))
    return found


def _placed(grid: Grid) -> dict[tuple[str, str | None], int]:
    """Return how many glyphs with a cell on the page draw each part in a header or at an end."""
    drawn = {cell.glyph for cell in grid.cells.values() if cell.glyph is not None}
    found: dict[tuple[str, str | None], int] = {}
    for index, glyph in enumerate(grid.glyphs):
        if index in drawn and glyph.kind in _ROWS and glyph.device is not None:
            for _, part in parts_of(glyph):
                key = (glyph.device, part)
                found[key] = found.get(key, 0) + 1
    return found


@dataclass
class _Asked:
    """What a sheet asks its page to draw. The module docstring states each rule.

    `named` holds the pins of the headers and the ends, and `started` the
    pins that the blocks start at. `rails` holds the name of each rail
    that a block starts from or returns to. `parts` counts the part
    references of the headers and the ends, by device and part. The
    contacts of an odd return count in `named` and in `parts`. `returns`
    holds the Return pin of each line of each load, with its point. For a
    Return pin with an odd return, it holds the pin that the line leaves
    the last contact at, and `switched` counts the odd returns that end
    on that pin. `wires` holds
    the id of each wire of an odd return that no sheet asks for: the wire
    into each contact, and each wire that a declaration lands on the pin
    after the last contact. `away`
    holds the points of each `as` name that a block of another sheet
    starts from. `screws` holds each terminal and each core that a wire of
    the sheet ends on. `hung` holds the first pin of each line that the
    body of a block of the sheet starts with, when the pin is on the point
    that the block starts that line from. Its value is those points, and
    the pins that the block starts from on them. `banked` holds each
    terminal that the build picks from a bank for a block of the sheet, or
    for a block nested in it with no row between, with the point and the
    pin that each block of the sheet from the bank starts from on the
    terminal's point. It leaves out the first terminal of such a block,
    a full bank, and a terminal that a block inside a row picks. `into` holds each wire
    that the build brings into the first pin of a line that a header or
    an end names, by the pin.
    """

    named: set[str] = field(default_factory=set)
    started: set[str] = field(default_factory=set)
    rails: set[str] = field(default_factory=set)
    parts: dict[tuple[str, str | None], int] = field(default_factory=dict)
    returns: dict[str, str] = field(default_factory=dict)
    switched: dict[str, int] = field(default_factory=dict)
    wires: set[str] = field(default_factory=set)
    away: set[str] = field(default_factory=set)
    screws: set[str] = field(default_factory=set)
    hung: dict[str, tuple[set[str], set[str]]] = field(default_factory=dict)
    banked: dict[str, list[tuple[str | None, str | None]]] = field(default_factory=dict)
    into: dict[str, set[str]] = field(default_factory=dict)


def _asked(built: BuiltProject, sheet: BuiltSheet) -> _Asked:
    """Return what *sheet* asks its page to draw."""
    screws = Screws(built)
    strips = screws.strips
    supplied = {p.id for p in built.points if p.origin == "rail" and p.name}
    elsewhere = {
        name
        for other in built.sheets
        if other is not sheet
        for block in other.blocks
        for name in _starts(block)
    }
    rails = {name: p.id for p in built.points for name in p.rails}
    # The odd return of each Return pin that has one, by the pin (decisions #166).
    switched = odd_returns(built)
    found = _Asked()

    def returns(ref: BuiltPartRef) -> list[BuiltPartRef]:
        """Note where each Return pin of load *ref* ends, and return the contacts of its odd returns.

        The line of a Return pin with an odd return ends at the last pin
        of the last contact.
        """
        contacts: list[BuiltPartRef] = []
        seen: set[str] = set()
        for line in ref.pins:
            if len(line) < 2 or line[-1].pin in seen:
                continue
            last: BuiltPinAt | None = line[-1]
            seen.add(line[-1].pin)
            chain = switched.get(line[-1].pin)
            for contact in chain.contacts if chain else ():
                contacts.append(contact)
                into = contact.pins[0] if contact.pins else ()
                last = into[-1] if into else None
                if into and into[0].wire is not None:
                    found.wires.add(into[0].wire)
            if last is None or last.point is None:
                continue
            found.returns[last.pin] = last.point
            if chain is not None:
                found.switched[last.pin] = found.switched.get(last.pin, 0) + 1
                found.wires.update(
                    wire.id
                    for wire in built.wires
                    if wire.sheet is None
                    and wire.point == last.point
                    and last.pin in (wire.drawn or (wire.start, wire.end))
                )
        return contacts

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
                    heads += tuple(returns(ref))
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
                        # A bank that no wire ends at starts its lines at a name of its rail.
                        bare = strip and screws.bare(leaves.pin)
                        if (len(line) > 1 or leaves.point not in supplied) and not bare:
                            found.started.add(leaves.pin)
        for ref in (ref for head in heads for ref in _parts(head)):
            strip = ref.device in strips or ref.part is None
            key = (ref.device, ref.part)
            found.parts[key] = found.parts.get(key, 0) + 1
            for line in filter(None, ref.pins):
                found.named.update(pin.pin for pin in (line[:1] if strip else (line[0], line[-1])))
                wires = found.into.setdefault(line[0].pin, set())
                wires.update([line[0].wire] if line[0].wire is not None else [])
        if not isinstance(item, BuiltEnd):
            for each in item.body:
                walk(each)

    for block in sheet.blocks:
        walk(block)
        # A block inside a row may go on from a line of the row, so only the sheet's own blocks
        # count here.
        for each in block.body:
            hang(each, starts(block))
    # Each terminal that the build picks from a bank for a block of the sheet, or for a block
    # nested in it with no row between, hangs on a line that one of those blocks starts from
    # the bank, on the terminal's point. Mostly that is its own block's line, but a row of the
    # block can bring its first wire from a terminal of another block, and the terminals of the
    # row's Or then hang on that line. A block inside a row may go on from a line of the row,
    # so no terminal that such a block picks is asked for. A full bank is drawn once (decisions
    # #197), wherever a line first needs it, so it stands for the start of its own block only,
    # and a name of its point for the start of another block. The wires from it are asked for.
    picked: dict[str, tuple[str | None, set[int]]] = {}
    firsts: dict[int, tuple[str | None, str]] = {}
    inside: set[str] = set()

    def picks(item: BuiltPower | BuiltRow | BuiltEnd, tree: int | None, root: bool) -> None:
        """Note each bank terminal that the blocks of *item* pick, by the block of the sheet."""
        if isinstance(item, BuiltEnd):
            return
        if isinstance(item, BuiltPower):
            for ref in (ref for source in item.sources for ref in _parts(source)):
                if ref.device in strips and screws.bank(f"{ref.device}:{ref.part}"):
                    for line in filter(None, ref.pins):
                        if tree is not None and root:
                            firsts.setdefault(tree, (line[0].point, line[0].pin))
                        for at in line:
                            if tree is None:
                                inside.add(at.pin)
                            else:
                                picked.setdefault(at.pin, (at.point, set()))[1].add(tree)
        for each in item.body:
            picks(each, tree if isinstance(item, BuiltPower) else None, False)

    for tree, block in enumerate(sheet.blocks):
        picks(block, tree, True)
    leading = {pin for _, pin in firsts.values()}
    for pin, (point, trees) in picked.items():
        if pin in inside or pin in leading or screws.bank(pin):
            continue
        found.banked[pin] = [
            (at, first if tree in trees or not screws.bank(first) else None)
            for tree, (at, first) in sorted(firsts.items())
            if at == point
        ]
    for wire in built.wires:
        if wire.sheet == sheet.number or wire.id in found.wires:
            ends = wire.drawn or (wire.start, wire.end)
            found.screws.update(end for end in ends if end.partition(":")[0] in strips)
    return found


def _starts_at(ports: Sequence[Port], start: tuple[str | None, str | None]) -> bool:
    """Say whether *ports* hold the start of a block's line: its pin, or a name of its point.

    A start with no pin is a name of its point alone.
    """
    point, pin = start
    return any(
        (p.point == point if p.pin is None else p.pin == pin)
        or (pin is not None and pin in p.names)
        for p in ports
    )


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


def _unstubbed(pages: Sequence[Grid], built: BuiltProject) -> list[str]:
    """Return each earth pin and each Return pin of a device on *pages* that nothing draws.

    A device counts when it is not drawn as a block, and a glyph of one of
    the pages draws one of its parts with a symbol that has a pin for the
    stub (`Glyph.stubs`). Its earth pins are the pins that a `.pin()` puts
    on an earth rail. Its Return pins are those that no part holds and
    that the build has on a point (decisions #175). One page draws each of
    them, and the other pages need not.
    """
    kinds = ("part", "end", "source")
    on_page = {
        (g.device, name)
        for grid in pages
        for g in grid.glyphs
        if g.kind in kinds
        for name in g.stubs
    }
    drawn = {
        p.pin
        for grid in pages
        for cell in grid.cells.values()
        for p in (cell.w, cell.e)
        if p is not None
    }
    drawn |= {p.pin for grid in pages for stub in grid.stubs for p in stub.pins}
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
    return [({at for _, at in cells}, ports) for cells, ports in _stretches((grid,))]


def _stretches(pages: Sequence[Grid]) -> list[tuple[set[tuple[int, tuple[int, int]]], list[Port]]]:
    """Return each stretch of line of a sheet whose pages are *pages*, and the ports at its ends.

    A stretch goes on through the arrow and the name of a page cut, so
    it is the stretch that the sheet has as one page. Each cell has the
    index of its page first.
    """
    joined = [edges(page) for page in pages]
    seen: set[tuple[int, Node]] = set()
    found = []
    for k, page in enumerate(pages):
        for start in sorted(joined[k]):
            if (k, start) in seen or start[0] < 0:
                continue
            if page.cells[start[0], start[1]].token not in ("wire", "crossing"):
                continue
            seen.add((k, start))
            todo = [(k, start)]
            cells: set[tuple[int, tuple[int, int]]] = set()
            ports: list[Port] = []
            while todo:
                on, node = todo.pop()
                here = pages[on].cells[node[0], node[1]]
                around = [(on, other) for other in sorted(joined[on][node])]
                if _cut(pages[on], here):
                    far = _answer(pages, on, node[:2])
                    if far is not None:
                        around.append((far[0], (*far[1], pages[far[0]].cells[far[1]].sides)))
                else:
                    cells.add((on, node[:2]))
                for to, other in around:
                    cell = pages[to].cells[other[0], other[1]]
                    at = None if _cut(pages[to], cell) else cell.port(other[2])
                    if at is not None:
                        ports.append(at)
                    elif (to, other) not in seen:
                        seen.add((to, other))
                        todo.append((to, other))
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
