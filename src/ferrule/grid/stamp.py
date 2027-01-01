"""Say which wires of the build run along each link of a sheet, once the composer has set every link.

`stamp(built, cells, texts)` returns the cells of a composed sheet with
the wires of each link (`Link.wires`) and the run of each wire.

Each wire that the sheet draws (`BuiltWire.sheets`) runs
from one of its ends to the other along the links of its point. A wire
of another sheet runs along no link, though the sheet may draw a pin at
its end, as a block draws a bank's first terminal that a feed of another
sheet lands on. Its way still says which ports it starts and ends at, so
each drawn end names it (`Port.wires`). An end is a place of the sheet:

- the side of a part, or a screw, that draws the end's pin;
- a name or an arrow that lists the end (`Port.names`), for a way that
  runs along a line into it;
- every name and arrow of the point, when no cell of the sheet draws the
  end, such as a pin on another sheet. The symbol that a block starts at,
  such as `power(LS1["14"])`, can stand for a pin that a row of another
  sheet draws. The names of the point are places of that end too.

When a port draws the end of the wire at its pin (`Port.wire`), only
such ports are places of that end. Another cell of the pin can stand on
the same point, such as a terminal on the rail of its bank, and the wire
does not end there.

A wire runs along links between glyphs, and through wire cells, and it
crosses a crossing straight. It stops at the first glyph that it
reaches: a part, a screw or a name. The names and the arrows of one
point on a sheet stand for one place, so a wire can run into one of them
and on from another. That step costs more than any way along links, so
a wire runs through the names only when no way along links joins its
ends. Of the names, those with one text are nearer each other than
those with two. A wire whose ends the sheet both draws runs along at
least one link: a name that lists an end is not a way to it by itself.
A wire can start at a pin that the sheet draws and end at one that only
another sheet draws. The line from the pin to a name of the point draws
that wire. The name of a `ret=`, such as "LS1 14 / 1", can list the pin
too, and no part of the wire is drawn there. So a start at a name costs
more than any line, and such a wire starts at a name only when no line
leads from the pin to one.

A way takes each link once. A wire takes the shortest way: the fewest
links, and of ways of one length, the one whose links, sorted by their
tracks, columns and sides, come first. The search finds exactly that
way. It walks from glyph to glyph and from tee to tee, over the run of
links between them in one step (`_Run`), so a long line costs one step.
At each place it goes on from the first way to reach it, and from a
later way only when the rest can need it (`_Ways.shortest()`).
So the number of ways does not double with each branch. The links
are set before the stamper runs, and a way depends only on them, so the
stamps do not depend on the order in which the composer drew its lines.
A wire with no way, because the sheet draws neither end or no links join
them, is on no link.
"""

from __future__ import annotations

from collections.abc import Callable, Iterator, Mapping, Set
from heapq import heappop, heappush
from itertools import count
from typing import TYPE_CHECKING, Literal, NamedTuple

from ferrule.built import BuiltProject, BuiltWire
from ferrule.grid.cells import BACK, SIDES, Cell, Link, Port, Side, groups
from ferrule.ids import NodeId

if TYPE_CHECKING:
    from ferrule.ids import WireId

# One net of a cell: its track, its column and the sides that it joins.
_Node = tuple[int, int, str]
# A link, as the track and the column of the cell that owns it and "E" or "S".
_Key = tuple[int, int, Side]
# A place of a wire's way: a net of a cell, an end of a wire, the names with one text, or
# every name of the point.
_Place = (
    tuple[Literal["net"], _Node]
    | tuple[Literal["end"], NodeId]
    | tuple[Literal["text"], str]
    | tuple[Literal["across"], str]
)
# How a wire came to a place: along a link, by a step that takes no link, or from its start.
_By = Literal["link", "jump", "start"]
# How far a step takes a wire: 1 once it steps through the names of its point, else 0, and
# then its links, with the cost of each step between names of two texts.
_Cost = tuple[int, int]


# One link from a net: its key, its point, the side it leaves by, and the net it reaches. A
# plain tuple, since a large sheet has tens of thousands.
_Step = tuple[_Key, "NodeId | None", Side, _Node]


class _Run(NamedTuple):
    """The links from a glyph or a tee to the next glyph or tee, which a way takes whole.

    `first` and `last` are the sides that the run leaves its start by and
    enters its end by. `keys` is sorted.
    """

    start: _Node
    first: Side
    end: _Node
    last: Side
    point: NodeId | None
    keys: tuple[_Key, ...]


def stamp(
    built: BuiltProject,
    cells: Mapping[tuple[int, int], Cell],
    texts: Callable[[int], str],
    number: int | None,
    elsewhere: Set[NodeId] = frozenset(),
) -> tuple[dict[tuple[int, int], Cell], dict[WireId, int]]:
    """Return *cells* with the wires of each link, and the number of links of each wire.

    *texts* gives the text of the glyph of each index that a cell names.
    *number* is the number of the sheet: only the wires that it draws
    (`BuiltWire.sheets`) run on its links. None runs every wire.
    *elsewhere* holds the pins that a block of the sheet starts at and only
    rows of other sheets draw (`Uses.elsewhere`). The port
    of each net that a wire's way starts or ends at lists the wire
    (`Port.wires`), a wire of another sheet too, so the check asks for its
    line there.
    """
    sheet = _Sheet(cells, texts)
    # The wires along each run, by the first link of the run.
    along: dict[_Key, set[WireId]] = {}
    # The wires whose way starts or ends at each net of a glyph.
    met: dict[_Node, set[WireId]] = {}
    runs: dict[WireId, int] = {}
    for wire in sorted(built.wires, key=lambda w: w.id):
        # Another sheet draws the wire, though this one may draw a pin at its end.
        mine = number is None or number in wire.sheets
        ends = wire.drawn or (wire.start, wire.end)
        if ends[0] != ends[-1] and not sheet.drawn.intersection(ends):
            # The sheet draws neither end, so the wire runs through no link of it.
            if mine:
                runs[wire.id] = 0
            continue
        found = _Ways(sheet, wire, elsewhere).shortest()
        if found is None:
            continue
        way, at = found
        for node in at:
            met.setdefault(node, set()).add(wire.id)
        if not mine:
            continue
        runs[wire.id] = sum(len(sheet.keys[first]) for first in way)
        for first in way:
            along.setdefault(first, set()).add(wire.id)
    # The link on each side of each cell that a wire runs along. Every link of a run has the
    # point and the wires of the run, so they share one `Link`.
    owned: dict[tuple[int, int], dict[Side, Link]] = {}
    for first, wires in along.items():
        keys = sheet.keys[first]
        link = Link(sheet.points[first], tuple(sorted(wires)))
        for track, column, side in keys:
            owned.setdefault((track, column), {})[side] = link
    ported: dict[tuple[int, int], dict[str, set[WireId]]] = {}
    for (track, column, group), wires in met.items():
        ported.setdefault((track, column), {})[group] = wires
    out = dict(cells)
    for at in owned.keys() | ported.keys():
        cell = cells[at]
        sides = owned.get(at, {})
        w, e = cell.w, cell.e
        for group, wires in ported.get(at, {}).items():
            if cell.token == "part" and group == "E":
                e = _listing(e, wires)
            else:
                w = _listing(w, wires)
        # Made whole, as `replace()` would, at a fraction of its cost on a large sheet.
        out[at] = Cell(
            cell.token,
            cell.sides,
            cell.glyph,
            cell.line,
            w,
            e,
            cell.number,
            sides.get("E", cell.east),
            sides.get("S", cell.south),
        )
    return out, runs


def _listing(port: Port | None, wires: set[WireId]) -> Port | None:
    """Return *port* with *wires* among the wires whose end it draws."""
    if port is None:
        return None
    return Port(port.pin, port.point, port.names, port.wire, tuple(sorted({*port.wires, *wires})))


class _Sheet:
    """What every wire of a sheet reads: the ends that each glyph holds, the names of each point, and the runs of links."""

    def __init__(self, cells: Mapping[tuple[int, int], Cell], texts: Callable[[int], str]) -> None:
        self.cells = cells
        # The ends that each net of a glyph holds: its pin and what it lists.
        self.holds: dict[_Node, frozenset[NodeId]] = {}
        # The text of each name and arrow of each point, by its net.
        self.names: dict[NodeId, dict[_Node, str]] = {}
        self.drawn: set[NodeId] = set()
        # The nets of the glyphs that hold each end.
        self.at: dict[NodeId, list[_Node]] = {}
        # The nets of the ports that draw the end of a wire at their pin (`Port.wire`), by the
        # pin and the wire.
        self.claims: dict[tuple[NodeId, WireId], list[_Node]] = {}
        # The net of each open side of each cell.
        nets: dict[tuple[int, int, Side], _Node] = {}
        # The links from each net.
        self.steps: dict[_Node, list[_Step]] = {}
        steps = self.steps
        for (track, column), cell in cells.items():
            if cell.token == "wire":
                # Most cells of a sheet: one net of every open side.
                if cell.sides:
                    node = (track, column, cell.sides)
                    steps[node] = []
                    for side in cell.sides:
                        nets[track, column, side] = node  # ty: ignore[invalid-assignment]
                continue
            for group in groups(cell):
                node = (track, column, group)
                steps[node] = []
                for side in SIDES:
                    if side in group:
                        nets[track, column, side] = node
                if cell.token == "crossing":
                    continue
                port = cell.port(group)
                if port is None:
                    continue
                held = {name for name in (port.pin, *port.names) if name is not None}
                self.drawn |= held
                if cell.token in ("name", "arrow") and port.pin is None and port.point is not None:
                    assert cell.glyph is not None
                    self.names.setdefault(port.point, {})[node] = texts(cell.glyph)
                self.holds[node] = frozenset(held)
                for name in held:
                    self.at.setdefault(name, []).append(node)
                if port.pin is not None and port.wire is not None:
                    self.claims.setdefault((port.pin, port.wire), []).append(node)
        links = 0
        for (track, column), cell in cells.items():
            east, south = cell.east, cell.south
            if east is not None:
                links += 1
                near = nets.get((track, column, "E"))
                far = nets.get((track, column + 1, "W"))
                if near is not None and far is not None:
                    key: _Key = (track, column, "E")
                    steps[near].append((key, east.point, "E", far))
                    steps[far].append((key, east.point, "W", near))
            if south is not None:
                links += 1
                near = nets.get((track, column, "S"))
                far = nets.get((track + 1, column, "N"))
                if near is not None and far is not None:
                    key = (track, column, "S")
                    steps[near].append((key, south.point, "S", far))
                    steps[far].append((key, south.point, "N", near))
        # Each step through the names costs more than every way along links of the sheet.
        self.step = 1 + links
        # The runs that leave each glyph or tee that a way has reached (`runs()`), and the
        # links and the point of each run by its first link.
        self._runs: dict[_Node, list[_Run]] = {}
        self.keys: dict[_Key, tuple[_Key, ...]] = {}
        self.points: dict[_Key, NodeId | None] = {}
        self.turns = {node for node in self.steps if self._turns(node)}

    def runs(self, node: _Node) -> list[_Run]:
        """Return the runs that leave *node*, made the first time that a way reaches it."""
        found = self._runs.get(node)
        if found is None:
            found = (
                [self._run(node, step) for step in self.steps[node]] if node in self.turns else []
            )
            self._runs[node] = found
            for run in found:
                self.keys[run.keys[0]] = run.keys
                self.points[run.keys[0]] = run.point
        return found

    def _turns(self, node: _Node) -> bool:
        """Say whether a way can do more at *node* than go on along its line.

        A glyph, a tee, an end of a line and a cell where links of two
        points meet each start and end runs. Every other net of a wire
        cell or a crossing has two links of one point, and a way that
        comes in by one leaves by the other.
        """
        cell = self.cells[node[:2]]
        steps = self.steps[node]
        return (
            cell.token not in ("wire", "crossing") or len(steps) != 2 or steps[0][1] != steps[1][1]
        )

    def _run(self, node: _Node, step: _Step) -> _Run:
        """Return the run that leaves *node* by *step*."""
        key, point, first, at = step
        keys = [key]
        came = BACK[first]
        while at not in self.turns:
            two = self.steps[at]
            key, point, side, at = two[0] if two[0][2] != came else two[1]
            keys.append(key)
            came = BACK[side]
        return _Run(node, first, at, came, point, tuple(sorted(keys)))


class _Ways:
    """The places that one wire can run through on a sheet, and the steps between them."""

    def __init__(
        self, sheet: _Sheet, wire: BuiltWire, elsewhere: Set[NodeId] = frozenset()
    ) -> None:
        self.sheet = sheet
        self.cells = sheet.cells
        self.wire = wire
        self.ends = tuple(wire.drawn or (wire.start, wire.end))
        self.holds = sheet.holds
        # The nets that hold each end. When a port draws the end of this wire at its pin
        # (`Port.wire`), the wire ends there, and at no other cell of the pin. Another cell of
        # the pin can stand on the same point, such as a terminal of a bank's rail.
        self.at = {
            end: sheet.claims.get((end, wire.id)) or sheet.at.get(end, []) for end in self.ends
        }
        self.names = sheet.names.get(wire.point, {}) if wire.point is not None else {}
        self.away = {end for end in self.ends if end not in sheet.drawn}
        # When rows of other sheets draw both ends, the lines between their symbols here count.
        if not self.away and len(starts := elsewhere & {*self.ends}) == 1:
            self.away = starts
        self.step = sheet.step

    def shortest(self) -> tuple[frozenset[_Key], tuple[_Node, ...]] | None:
        """Return the runs of the shortest way from one end of the wire to the other, or None.

        Each run is given by its first link (`_Sheet.keys`). The second
        value holds the nets of the glyphs that the way starts and ends
        at. An end that no cell draws, which the way reaches through the
        names of its point, has none.

        A step never makes a way shorter, so the first way to reach the far
        end is the shortest. The search goes on from the first way to
        reach each place. For ways that came there in the same manner, what
        lies ahead differs in one thing only: a way can't take a run twice.
        A way that comes back to a run that it took can leave out the loop,
        and is then shorter. So this matters only for the runs into a glyph
        that holds the far end, because a way can leave such a glyph by the
        run that it has to come back by. A later way goes on too when it
        leaves free such a run that every earlier way to the place had
        taken. Each such way frees at least one more run. So at each place,
        for each manner below, there are at most as many of them as there
        are runs into the glyphs of the far end.

        A way that came by a link has other steps than one that came by a
        jump, so the search keeps the two apart. It also keeps apart the
        ways that stepped through the names and those that did not. A long
        way without names comes first, but a short way with names is the
        better one when the rest of the way needs the names anyway.
        """
        start, end = self.ends[0], self.ends[-1]
        if start == end:
            return None
        goal: _Place = ("end", end)
        first: _Place = ("end", start)
        tie = count()
        # Each way keeps the net that it left its start from, and the place it came from when
        # that was a net.
        todo: list[
            tuple[
                int,
                int,
                tuple[_Key, ...],
                int,
                _Place,
                _By,
                frozenset[_Key],
                _Node | None,
                _Node | None,
            ]
        ] = [(0, 0, (), next(tie), first, "jump", frozenset(), None, None)]
        # The runs that a way can end by: those at each glyph that holds the far end.
        doors = {run.keys[0] for node in self.at.get(end, ()) for run in self.sheet.runs(node)}
        # The doors that every way that went on from each place had taken.
        shut: dict[tuple[_Place, _By, int], frozenset[_Key]] = {}
        while todo:
            named, cost, way, _, place, by, taken, began, last = heappop(todo)
            if place == goal:
                return taken, tuple(node for node in (began, last) if node is not None)
            used = taken & doors
            before = shut.get((place, by, named))
            if before is not None and before <= used:
                continue
            shut[place, by, named] = used if before is None else before & used
            # The net that the way is at, which is the end's net when the next step is the end.
            last = place[1] if place[0] == "net" else None
            for (through, more), run, other, came in self._steps(place, by):
                if place == first:
                    came = "start"
                if other[0] == "end" and other != goal:
                    continue
                start = other[1] if place == first and other[0] == "net" else began
                if run is None:
                    heappush(
                        todo,
                        (
                            max(named, through),
                            cost + more,
                            way,
                            next(tie),
                            other,
                            came,
                            taken,
                            start,
                            last,
                        ),
                    )
                elif run.keys[0] not in taken:
                    longer = tuple(sorted((*way, *run.keys)))
                    heappush(
                        todo,
                        (
                            named,
                            cost + len(run.keys),
                            longer,
                            next(tie),
                            other,
                            came,
                            taken | {run.keys[0]},
                            start,
                            last,
                        ),
                    )
        return None

    def _steps(self, place: _Place, by: _By) -> Iterator[tuple[_Cost, _Run | None, _Place, _By]]:
        """Yield each step from *place*, which the wire came to *by*: its cost, the run it takes or None, where it goes, and how.

        A glyph that the wire starts at joins no other end of it: a name
        that lists both ends draws the wire by itself (`Glyph.wire`), and
        the wire runs along links from there too, when it can.
        """
        match place:
            case ("end", name):
                # A wire to another sheet starts at its pin, unless only a name is left.
                away = name == self.ends[0] and self.ends[-1] in self.away
                for node in self.at.get(name, ()):
                    more = 2 * self.step if away and node in self.names else 0
                    yield (0, more), None, ("net", node), "jump"
                if name in self.away:
                    yield (1, 0), None, ("across", ""), "jump"
            case ("text", text):
                for node, other in sorted(self.names.items()):
                    if other == text:
                        yield (1, 0), None, ("net", node), "jump"
                yield (1, self.step), None, ("across", ""), "jump"
            case ("across", _):
                for text in sorted(set(self.names.values())):
                    yield (1, self.step), None, ("text", text), "jump"
                for end in sorted(self.away):
                    yield (1, 0), None, ("end", end), "jump"
            case ("net", node):
                glyph = self.cells[node[:2]].token not in ("wire", "crossing")
                # A glyph holds its ends for a way that runs along a line into it. A name
                # that lists a screw drawn elsewhere is not a way to the screw by itself.
                if glyph and by == "link":
                    for name in sorted(self.holds.get(node, ())):
                        if node in self.at.get(name, ()):
                            yield (0, 0), None, ("end", name), "jump"
                if glyph and node in self.names:
                    yield (0, 0), None, ("text", self.names[node]), "jump"
                if glyph and by == "link":
                    # A wire stops at the first glyph that it reaches.
                    return
                for run in self.sheet.runs(node):
                    if self.wire.point is None or run.point != self.wire.point:
                        continue
                    if not (self._into(run.start, run.first) and self._into(run.end, run.last)):
                        continue
                    yield (0, len(run.keys)), run, ("net", run.end), "link"

    def _into(self, node: _Node, side: Side) -> bool:
        """Say whether the wire may run along the link on *side* of the net *node*.

        The W side of a screw takes in the wire that its row brings into
        the screw (`Port.wire`), and the wires that the composer lists there
        because their rows meet at the screw (`ferrule.grid.joined`). A wire
        of a `chain()` may run there at any screw, because the next row starts on
        that side. Every other line from a screw leaves it on its E side.
        """
        cell = self.cells[node[:2]]
        if side != "W" or cell.token != "screw" or cell.w is None or cell.w.wire is None:
            return True
        return self.wire.chain or self.wire.id in (cell.w.wire, *cell.w.wires)
