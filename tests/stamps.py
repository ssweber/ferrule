"""Check the wires that the stamper puts on the links of a sheet (`Grid.link`).

`ferrule.grid.stamp` puts the wires of the build on the links, and
`ferrule.grid.owners` reads only those. `leg_faults()` holds them against
what the sheet joins, which `ferrule.grid.nets` reads from the open sides
of the cells alone:

- The links that carry a wire run from a place of one of its ends to a
  place of the other, and no link carries it off that run. A place of an
  end is a port of the pin, or a name that lists the end. The names and
  the arrows of the wire's point are one place, because they join. When
  the sheet draws no cell of an end, each of them holds that end. On a
  page, a name or an arrow that the cut added, whose link carries the
  wire, is a place of either end.
- Each net of a wire or a crossing cell that carries a wire has exactly
  two of its sides on links of it, and a link of a wire at a glyph's cell
  meets a port that is an end of the wire, a name that lists one, or a
  name of its point. So no wire is on a spur off its run that the run can
  still reach.
- Each wire whose two ends the sheet draws is on a link, but for a
  jumper bar of a bank: where the page draws no line between its two
  terminals, the names of its point join them. So is each wire
  with one end at a pin, when the whole sheet does not draw the other
  end and a line runs from that pin through wire cells to a name or an
  arrow of its point. The W side of a screw takes only the wire that its
  row brings in (`Port.wire`), as in the stamper. A name that lists both
  ends, when the sheet draws neither as a pin, draws the wire by itself,
  with no link. This module finds such names from the ports, and does
  not read `Glyph.wire`, which the composer writes. A stub draws its wire
  (`Stub.wire`) with no link too, as the tail of a `.pin(Earth, PE)` does
  at an earth pin that a ground row also ends on.
- The point of each link is the point of the net of its line.
- A wire that the build lists other sheets for is on one line only: the line
  from an output at the symbol of its device, such as X1 of a transformer, to
  a name of the wire's point. That line carries each such wire. The other end
  of the wire can be on the sheet too, and the line does not run there.

Check a page of a cut sheet with the grid of the whole sheet as well
(`leg_faults(page, built, sheet)`), since only the sheet says which ends
another page draws.

A leg here is the link on one open side of a cell, as that cell sees it:
`legs()` maps each (track, column, side) to its link, and `leg_faults()`
checks them. The names keep the word, which this paragraph defines.
`link_faults()` holds the cells to their links: each open side is one
link, owned by the cell on its W or N side.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import replace
from heapq import heappop, heappush
from itertools import count

from ferrule.built import BuiltProject, BuiltWire, drawing_sheets, source_pins
from ferrule.grid.cells import BACK, CUT_KINDS, SIDES, STEP, Grid, Link, Port, Side, groups
from ferrule.grid.grounds import on_their_lines
from ferrule.grid.joined import rows_joined
from ferrule.grid.nets import Node, edges, nets
from ferrule.grid.screws import Screws
from ferrule.grid.stamp import _Ways, stamp
from ferrule.grid.started import started
from ferrule.ids import NodeId, RailId, WireId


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
    neighbor on that side owns a link toward it.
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


def leg_faults(found: Grid, built: BuiltProject, sheet: Grid | None = None) -> list[str]:
    """Return each rule of the module docstring that the links of *found* break, as a sentence.

    *found* is a sheet, or a page of *sheet*, the grid of the whole sheet.
    A page needs its sheet: it is a piece other than the first, or it
    holds a name or an arrow that a cut added.
    """
    assert sheet is not None or not _is_page(found), "check a page with its sheet"
    label = (sheet or found).label
    number = int(label) if label.isdigit() else None
    if number is not None:
        built = rows_joined(built, number, found.apart)
    out: list[str] = []
    joined = edges(found)
    carried: dict[WireId, set[Node]] = {}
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
    on = _drawn(found)
    # The ends that the whole sheet draws, on this page or another.
    drawn = on if sheet is None else _drawn(sheet)
    cut = _cut_places(found, held)
    rails = _rails(built)
    alone = _alone(found, built) | {stub.wire for stub in (sheet or found).stubs}
    listed = _listed(found, built)
    drawing = drawing_sheets(started(built))
    sheets = {wire.id: wire.sheets for wire in started(built).wires}
    # The wire of a ground row is on the point of the output that the row starts from.
    lined = {wire.id: wire for wire in on_their_lines(built).wires}
    # A mark of a rail stands on many pages, so it says nothing about the page of a wire.
    pins = {p.pin for p in ports.values() if p.pin is not None and not isinstance(p.pin, RailId)}
    # The outputs that leave a load, such as X1 of a transformer.
    sources = source_pins(built)
    led = {
        node: port
        for node, port in ports.items()
        if port.pin in sources and found.glyphs[found.cells[node[:2]].glyph or 0].kind == "end"
    }
    whole = {w for link in legs(sheet).values() for w in link.wires} if sheet is not None else set()
    for wire in built.wires:
        start, end = wire.drawn or (wire.start, wire.end)
        # Every page can have a name of either end, and one page draws the wire between them.
        # `count_faults` checks that the pages together draw it.
        named = wire.id in whole and not pins.issuperset((start, end))
        # A bar of a bank runs along the line that the page draws between its two terminals.
        # Where none is drawn, the names of its point join them. A wire of
        # another sheet may end at pins that this sheet draws too, such as a full bank's TB:P,
        # and is not asked for here: a wire is of the sheets that the build lists for it
        # (`drawing_sheets`).
        mine = number is None or number in drawing[wire.id]
        if wire.id not in legged and wire.id not in alone and wire.kind != "bar" and mine:
            if {start, end} <= on:
                if not named:
                    out.append(f"{wire.id} has both ends on the sheet, and no link carries it")
            elif wire.point in listed and any(
                port.pin in (start, end)
                and ({start, end} - {port.pin}).isdisjoint(drawn)
                and _reaches_a_name(found, joined, ports, node, wire)
                for node, port in ports.items()
            ):
                out.append(
                    f"{wire.id} runs from a pin on the sheet to a name of its point, and no link carries it"
                )
        if wire.id not in legged and number is not None and number not in sheets[wire.id]:
            if any(
                port.pin in (start, end)
                and _named(replace(port, pin=None), lined[wire.id])
                and _reaches_a_name(found, joined, ports, node, wire)
                for node, port in led.items()
            ):
                out.append(f"{wire.id} starts at an output on the sheet, and no link carries it")
        lines = carried.get(wire.id, set())
        if not lines:
            continue
        starts, ends = (_places(ports, wire, each, on, rails) for each in (start, end))
        if starts & ends:
            continue
        names = {n for n, port in ports.items() if _named(port, wire)}
        if number is not None and number not in sheets[wire.id]:
            # The wire of an output that another sheet draws whole ends at a name here.
            names = {n for n, port in ports.items() if _named(port, lined[wire.id])}
            starts, ends = starts | ends, set(names)
        # A name or an arrow that a cut added, whose link carries the wire, is a place of
        # either end: the wire goes on to that end on another page.
        starts |= cut.get(wire.id, set())
        ends |= cut.get(wire.id, set())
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


def _named(port: Port, wire: BuiltWire) -> bool:
    """Say whether *port* is a name or an arrow of the point of *wire*.

    A bar on no point has no name (`BuiltWire.point`).
    """
    return port.pin is None and wire.point is not None and port.point == wire.point


def _rails(built: BuiltProject) -> dict[NodeId, frozenset[NodeId]]:
    """Return the rails and the supplies that name each point that a rail names, by its point."""
    return {
        p.id: frozenset(rail for rail in p.rails if rail.name == p.name)
        for p in built.points
        if p.origin == "rail"
    }


def _listed(found: Grid, built: BuiltProject) -> dict[NodeId, list[set[NodeId]]]:
    """Return the names that each name and arrow of *found* lists, with the rail of its point, by its point."""
    rails = _rails(built)
    listed: dict[NodeId, list[set[NodeId]]] = {}
    for cell in found.cells.values():
        for group in groups(cell):
            port = cell.port(group)
            if cell.token in ("wire", "crossing") or port is None:
                continue
            if port.pin is None and port.point is not None:
                names = {*port.names, *rails.get(port.point, ())}
                listed.setdefault(port.point, []).append(names)
    return listed


def _alone(found: Grid, built: BuiltProject) -> set[WireId]:
    """Return each wire that a name of *found* draws by itself, with no link.

    A name that lists both ends draws the wire when the sheet draws neither
    end as a pin.
    """
    pins = {
        port.pin
        for cell in found.cells.values()
        if cell.token not in ("wire", "crossing")
        for group in groups(cell)
        if (port := cell.port(group)) is not None and port.pin is not None
    }
    listed = _listed(found, built)
    out: set[WireId] = set()
    for wire in built.wires:
        start, end = wire.drawn or (wire.start, wire.end)
        if start == end or (
            not {start, end} & pins
            and any({start, end} <= names for names in listed.get(wire.point, ()))
        ):
            out.add(wire.id)
    return out


def free_wires(built: BuiltProject, number: int) -> set[WireId]:
    """Return the wires at the terminals of the free pins that sheet *number* draws.

    The free pins of a ZIPLink cable stand on one sheet
    (`BuiltProject.free_pins`). At each terminal where a
    wire ends, the sheet draws a line to the name of the wire's point.
    """
    pins = [pin for cable in built.free_pins if cable.sheet == number for pin in cable.pins]
    return {wire for pin in pins for wire in pin.wires}


def sheet_faults(built: BuiltProject, sheets: Mapping[int, Grid]) -> list[str]:
    """Return a sentence for each wire that a sheet draws, and whose `BuiltWire.sheets` leave it out.

    *sheets* maps the number of each ladder sheet to the grid of the whole
    sheet. The stamper runs only the wires that list the sheet, so this
    stamps every wire of the build on the sheet's links again. A sheet
    draws a wire when it carries a line that no wire of the sheet runs
    along, or a name draws it by itself. A line that a wire of the sheet
    runs along is that wire's, though another wire may end at a pin of it,
    as a wire into a shared pin of a block device from another sheet does.
    The other way, that a sheet draws each wire that
    lists it, is what the check of a page asks (`ferrule.grid.nets`).

    A wire with an end at a terminal of a bank is left out. The terminals of
    a bank are on one point, so the stamp runs such a wire from a terminal
    that the sheet draws to any name of the point, and which names stand
    for a bank's terminals is the composer's choice. A wire that feeds a
    terminal of `ret=` is left out too, because the line of the block has the
    name of the strip. A return comes into that terminal and is not left out.

    A wire at the terminal of a free pin of a ZIPLink cable is left out on
    the sheet that draws the pin. That sheet draws a line from the terminal
    to the name of the wire's point, though a row of another sheet may draw
    the wire itself (`free_wires`).
    """
    screws = Screws(built)
    out: list[str] = []
    for number, found in sorted(sheets.items()):
        texts = [glyph.text for glyph in found.glyphs]
        every, _ = stamp(built, found.cells, texts.__getitem__, None)
        drawn = {
            wire
            for at, cell in every.items()
            for link, mine in (
                (cell.east, found.cells[at].east),
                (cell.south, found.cells[at].south),
            )
            if link is not None and mine is not None and not mine.wires
            for wire in link.wires
        }
        drawn |= _alone(found, built)
        at_free = free_wires(built, number)
        # The terminals before the line of a strip, and the wires that come into them.
        tags = {glyph.device for glyph in found.glyphs if glyph.kind == "rail"} - {None}
        passed: set[NodeId | None] = set()
        come: set[WireId] = set()
        for glyph in found.glyphs:
            if glyph.kind == "derived" and glyph.device in tags and glyph.column > found.end:
                passed |= {port.pin for port in every[glyph.track, glyph.column].ports}
                west = every[glyph.track, glyph.column - 1].east
                come.update(west.wires if west is not None else ())
        for wire in built.wires:
            ends = wire.drawn or (wire.start, wire.end)
            banked = not screws.bank_of.keys().isdisjoint(ends)
            banked = banked or (wire.id not in come and not passed.isdisjoint(ends))
            if wire.id in drawn - at_free and number not in wire.sheets and not banked:
                out.append(f"sheet {number} draws {wire.id}, which lists {list(wire.sheets)}")
    return out


def _reaches_a_name(
    found: Grid, joined: dict[Node, set[Node]], ports: dict[Node, Port], node: Node, wire: BuiltWire
) -> bool:
    """Return whether a line runs from the pin at *node* to a name or an arrow of *wire*'s point.

    The line runs through wire cells and crossings only, as a wire does,
    and stops at any other glyph. The W side of a screw takes only the
    wire that its row brings in (`Port.wire`), as in the stamper, so
    another wire leaves a screw by its E side alone.
    """
    port = ports[node]
    cell = found.cells[node[0], node[1]]
    if cell.token == "screw" and port.wire is not None and wire.id not in port.wires:
        if "E" not in node[2]:
            return False
    seen = {node}
    todo = [node]
    while todo:
        here = todo.pop()
        for other in joined.get(here, ()):
            if other in seen:
                continue
            seen.add(other)
            far = found.cells[other[0], other[1]]
            if far.token in ("wire", "crossing"):
                todo.append(other)
            elif (at := ports.get(other)) is not None and _named(at, wire):
                return True
    return False


def _is_page(found: Grid) -> bool:
    """Return whether *found* is a page of a cut sheet."""
    return found.piece != (0, 0) or any(glyph.kind in CUT_KINDS for glyph in found.glyphs)


def count_faults(pages: list[Grid], sheet: Grid) -> list[str]:
    """Return a sentence for each wire whose links on *pages* do not add up to its run on *sheet*.

    A wire runs along `Grid.runs` links of the whole sheet. Each page of
    the sheet holds its links on that page, and a cut ends a line on one
    page at an arrow and starts it on the next at a name. So a link that
    meets a name or an arrow that a cut added counts as half of one, and
    the links of a wire over all pages add up to its run.
    """
    halves: dict[WireId, int] = {}
    for found in pages:
        for (track, column), cell in found.cells.items():
            for side, link in (("E", cell.east), ("S", cell.south)):
                if link is None or not link.wires:
                    continue
                far = found.cells.get((track, column + 1) if side == "E" else (track + 1, column))
                cut = any(
                    each is not None
                    and each.glyph is not None
                    and found.glyphs[each.glyph].kind in CUT_KINDS
                    for each in (cell, far)
                )
                for wire in link.wires:
                    halves[wire] = halves.get(wire, 0) + (1 if cut else 2)
    return [
        f"{wire} runs along {halves.get(wire, 0) / 2} links of the pages, and {runs} of the sheet"
        for wire, runs in sorted({**dict.fromkeys(halves, 0), **sheet.runs}.items())
        if halves.get(wire, 0) != 2 * runs
    ]


def _drawn(found: Grid) -> set[NodeId]:
    """Return the ends that *found* draws: each pin of a part or a screw, and each name that a name lists."""
    return {
        name
        for cell in found.cells.values()
        for port in cell.ports
        for name in (port.pin, *port.names)
        if name is not None
    }


def _cut_places(found: Grid, held: dict[tuple[int, int, Side], Link]) -> dict[WireId, set[Node]]:
    """Return the nets of the names and arrows that a cut added, by each wire that their link carries."""
    out: dict[WireId, set[Node]] = {}
    for (track, column), cell in found.cells.items():
        if cell.glyph is None or found.glyphs[cell.glyph].kind not in CUT_KINDS:
            continue
        for group in groups(cell):
            for side in group:
                link = held.get((track, column, side))
                for wire in link.wires if link is not None else ():
                    out.setdefault(wire, set()).add((track, column, group))
    return out


def _places(
    ports: dict[Node, Port],
    wire: BuiltWire,
    end: NodeId,
    on: set[NodeId],
    rails: dict[NodeId, frozenset[NodeId]],
) -> set[Node]:
    """Return the nets of the ports that hold *end* of *wire*: its pin, a name that lists it, or a name of the point.

    An end that the page does not draw is at every name and arrow of the
    point, which join it to the rest of the sheet.
    """
    found = {
        node
        for node, port in ports.items()
        if port.pin == end
        or end in port.names
        or (port.pin is None and port.point is not None and end in rails.get(port.point, ()))
    }
    if found or end in on:
        return found
    return {node for node, port in ports.items() if _named(port, wire)}


def _spurs(found: Grid, built: BuiltProject) -> list[str]:
    """Return a sentence for each link of a wire that is not on a path of two links between its places."""
    out: list[str] = []
    wires = {wire.id: wire for wire in built.wires}
    held: dict[WireId, set[tuple[int, int, Side]]] = {}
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
                    out.append(f"{wire_id} has {n} links in the net {group} at {(track, column)}")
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
                    f"{wire_id} is on side {side} at {(track, column)}, and faces no link of it"
                )
    return out


def _holds(port: Port | None, wire: BuiltWire) -> bool:
    """Return whether a link of *wire* may meet *port*: an end of it, a name that lists one, or a name of its point.

    A pin of the wire's point that is no end of it is no such place. A
    page that draws the wire from the tee on the line of another wire of
    its point puts it on the line from the tee, not on the line to that
    pin.
    """
    if port is None:
        return False
    ends = set(wire.drawn or (wire.start, wire.end))
    return port.pin in ends or bool(ends & set(port.names)) or _named(port, wire)


def exact_way(ways: _Ways) -> tuple[tuple[int, int, Side], ...] | None:
    """Return the links of the shortest way of a wire as `_Ways.shortest()` defines it, by the slowest search.

    This takes one link at a time, where the stamper takes a run of
    links in one step, and keeps every way apart by the place that it
    reached, how it came there and every link that it took. It returns
    the first way to reach the far end, which is the shortest with the
    links that come first, since no step makes a way shorter. The number
    of ways can double with each line of the sheet, so call it on a small
    sheet only. It reads the steps through the names from
    `_Ways._steps()`, so it does not check those.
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
                    if ways.wire.point is None or point != ways.wire.point or key in way:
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


def every_way(
    ways: _Ways,
) -> tuple[frozenset[tuple[int, int, Side]], tuple[Node, ...]] | None:
    """Return what `_Ways.shortest()` must return, by a search that goes on from every way.

    Two ways can have the same links and start or end at different
    glyphs. `shortest()` returns the one that this search finds first.
    `exact_way()` takes one link at a time, so it can find the other one
    first. That is why it returns the links only. The number of ways can
    double with each line of the sheet, so call it on a small sheet only.
    It reads every step from `_Ways._steps()`, so it checks the search and
    not the steps.
    """
    start, end = ways.ends[0], ways.ends[-1]
    if start == end:
        return None
    first = ("end", start)
    tie = count()
    todo: list = [(0, 0, (), next(tie), first, "jump", frozenset(), None, None)]
    seen: set = set()
    while todo:
        named, cost, way, _, place, by, taken, began, last = heappop(todo)
        if place == ("end", end):
            return taken, tuple(node for node in (began, last) if node is not None)
        if (place, by, taken) in seen:
            continue
        seen.add((place, by, taken))
        last = place[1] if place[0] == "net" else None
        for (through, more), run, other, came in ways._steps(place, by):
            if other[0] == "end" and other[1] != end:
                continue
            keys = () if run is None else run.keys
            if run is not None and keys[0] in taken:
                continue
            heappush(
                todo,
                (
                    max(named, through),
                    cost + more,
                    tuple(sorted((*way, *keys))),
                    next(tie),
                    other,
                    "start" if place == first else came,
                    taken.union(keys[:1]),
                    other[1] if place == first and other[0] == "net" else began,
                    last,
                ),
            )
    return None


def links_of(ways: _Ways) -> tuple[tuple[int, int, Side], ...] | None:
    """Return the links of the way that `_Ways.shortest()` finds, in sorted order, or None."""
    found = ways.shortest()
    if found is None:
        return None
    return tuple(sorted(key for first in found[0] for key in ways.sheet.keys[first]))
