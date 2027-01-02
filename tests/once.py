"""Check how the pages of a sheet draw the parts and the pins of a block device.

Several parts of a block device can take a line in at one pin, such as
the outputs of a PLC at V1. Each wire of the build into such a pin is
drawn once on the sheet, by the topmost row whose header brings it in.
`shared_faults()` and `drawn_twice()`
read which wire each row brings in from the build, and which wire each
port brings in from `Port.wire`. They read no line. `undrawn()` asks that
the pages of a sheet draw every wire of the sheet, and a wire into such
a pin must reach the port that brings it in. The parts of a block device
on rows that follow each other are one box, a span.
`unspanned()` works out where the spans of a sheet must be from the rows
of the build and the tracks that the composer gave them. Only for a part
that no row starts from or ends at does it read the track from the page. `pieces()`
asks that a page cut split a span only where a page ends. The
tests of the grid, of the cut and of the drawings that Hypothesis
composes all read these checks, so they live in a module of their own
and import no test.
"""

from __future__ import annotations

from collections import Counter, defaultdict, deque
from collections.abc import Callable, Iterator, Sequence
from dataclasses import dataclass

from ferrule.boxes import Box, header
from ferrule.built import (
    BuiltBankRef,
    BuiltBranches,
    BuiltCords,
    BuiltEnd,
    BuiltGround,
    BuiltItem,
    BuiltLines,
    BuiltPartRef,
    BuiltPower,
    BuiltProject,
    BuiltRef,
    BuiltRow,
    BuiltSheet,
    BuiltWire,
    drawing_sheets,
    drawn_cords,
    row_pins,
)
from ferrule.grid.cells import (
    CAPSULES,
    CUT_KINDS,
    NAME_KINDS,
    Cell,
    Glyph,
    Grid,
    Port,
    cells_of,
    fixed_tracks,
    goes_on,
    groups,
    parts_of,
)
from ferrule.grid.joined import rows_joined
from ferrule.grid.nets import Node, edges
from ferrule.grid.started import started
from ferrule.ids import CoreId, NodeId, PinId, TerminalId, WireId

# The kinds of glyph that draw a part reference of a row.
PARTS = ("part", "terminal", "core", "end")

# The kinds of glyph that draw a core of a cable, alone or in its capsule.
CABLE_KINDS = ("core", "derived", "end")


@dataclass(frozen=True)
class Takes:
    """The pins that the headers of a sheet bring a wire into, at the parts of block devices.

    `lines` maps each line of a part, as (device, part, line), to each
    pin where a line enters it and the id of the wire that the row brings
    into that pin. The id is None when the row brings in no wire. `several`
    holds each pin that the headers of several parts take a line in at.
    `into` maps the id of each wire into a pin of `several` to that pin.
    """

    lines: dict[tuple[str, str | None, int], set[tuple[NodeId, WireId | None]]]
    several: frozenset[NodeId]
    into: dict[WireId, NodeId]


def takes(built: BuiltProject, sheet: BuiltSheet) -> Takes:
    """Return the pins that the headers of *sheet* bring a wire into, at the parts of block devices."""
    blocks = {d.tag for d in built.devices if d.drawn_as == "block"}
    rails = {rail.name: point.id for point in built.points for rail in point.rails}
    lines: defaultdict[tuple[str, str | None, int], set[tuple[NodeId, WireId | None]]] = (
        defaultdict(set)
    )
    parts: defaultdict[NodeId, set[str | None]] = defaultdict(set)
    for block in sheet.blocks:
        for row in _rows(block):
            for ref in _refs(header(row.items, rails)) if row.items else []:
                if ref.device not in blocks or ref.part is None:
                    continue
                for line, pins in enumerate(ref.pins):
                    if len(pins) > 1:
                        lines[ref.device, ref.part, line].add((pins[0].pin, pins[0].wire))
                        parts[pins[0].pin].add(ref.part)
    several = frozenset(pin for pin, each in parts.items() if len(each) > 1)
    into = {
        wire: pin
        for each in lines.values()
        for pin, wire in each
        if pin in several and wire is not None
    }
    return Takes(dict(lines), several, into)


def _part_lines(
    pages: Sequence[Grid],
) -> Iterator[tuple[tuple[int, int, int, int], Grid, int, Cell, str, str | None, int]]:
    """Yield each cell of a glyph of kind "part" on *pages*, with its place and its part.

    Each value holds the place of the cell on the sheet as (band of pages,
    track, column of pages, column), the page, the track, the cell, the
    device, the part, and the line of the part.
    """
    for page in pages:
        for (track, column), cell in page.cells.items():
            if cell.glyph is None:
                continue
            glyph = page.glyphs[cell.glyph]
            if glyph.kind != "part" or glyph.device is None:
                continue
            line = cell.line or 0
            first, part = max(each for each in parts_of(glyph) if each[0] <= line)
            where = (page.piece[0], track, page.piece[1], column)
            yield where, page, track, cell, glyph.device, part, line - first


def shared_faults(pages: Sequence[Grid], built: BuiltProject, sheet: BuiltSheet) -> list[str]:
    """Return each wire into a shared pin of a block device that *pages* draw at the wrong row, as a sentence.

    *pages* are the pages of *sheet*, in order. A pin of `Takes.several`
    is shared. The rows of *sheet* say which wire each line of a part
    brings into such a pin. For each wire, the topmost line that brings it
    in draws the pin, with a port that names the wire, and no other line
    that brings it in draws the pin or has a line into its W side. Pages
    above or left of others hold the higher lines. A wire into a pin that
    a ZIPLink cable joins to a module's terminal ends at the terminal, so
    the port of the pin names no wire.
    """
    cored = drawn_cords(built)
    found = takes(built, sheet)
    lines: defaultdict[tuple[NodeId, WireId], list[tuple[tuple[int, ...], Grid, int, Cell]]] = (
        defaultdict(list)
    )
    for where, page, track, cell, device, part, at in _part_lines(pages):
        for pin, wire in found.lines.get((device, part, at), ()):
            if pin in found.several and wire is not None:
                lines[pin, wire].append((where, page, track, cell))
    out: list[str] = []
    tops = {pair: min(held, key=lambda each: each[0]) for pair, held in lines.items()}
    owners = {top[0] for top in tops.values()}
    for (pin, wire), (_, page, track, cell) in sorted(tops.items()):
        drawn = None if pin in cored else wire
        if cell.w is None or (cell.w.pin, cell.w.wire) != (pin, drawn):
            out.append(
                f"{pin} is not drawn for {wire} on track {track} of page {page.label}, the"
                " topmost line that brings that wire in"
            )
    for (pin, wire), held in sorted(lines.items()):
        _, top, high, _ = tops[pin, wire]
        for where, page, track, cell in sorted(held, key=lambda each: each[0]):
            if where in owners:
                continue
            if (cell.w is not None and cell.w.pin == pin) or "W" in cell.sides:
                out.append(
                    f"{pin} is drawn for {wire} again on track {track} of page {page.label},"
                    f" below track {high} of page {top.label}"
                )
    return out


def drawn_twice(pages: Sequence[Grid], built: BuiltProject, sheet: BuiltSheet) -> list[str]:
    """Return each pin of a block device that *pages* draw more often than the wires into it, as a sentence.

    *pages* are the pages of *sheet*. A pin may be drawn once for each
    wire that a port of it brings in (`Port.wire`), and once when no port
    brings one in. A Return pin may be drawn once for each line of a load
    that ends at it, because each of these lines leaves its own symbol.
    Two ports that bring in the same wire are one too many.
    A part that the rows name more than once draws its pins each time, so
    its pins do not count.
    """
    blocks = {d.tag for d in built.devices if d.drawn_as == "block"}
    named = Counter(
        (g.device, part)
        for page in pages
        for g in page.glyphs
        if g.kind in PARTS
        for _, part in parts_of(g)
    )
    cells: defaultdict[NodeId, list[str]] = defaultdict(list)
    wires: defaultdict[NodeId, Counter[WireId]] = defaultdict(Counter)
    for page in pages:
        for (track, _), cell in page.cells.items():
            if cell.glyph is None:
                continue
            glyph = page.glyphs[cell.glyph]
            part = glyph.parts[cell.line or 0] if glyph.parts else glyph.part
            if glyph.device not in blocks or named[glyph.device, part] > 1:
                continue
            for port in cell.ports:
                if port.pin is not None:
                    cells[port.pin].append(f"track {track} of page {page.label}")
                    if port.wire is not None:
                        wires[port.pin][port.wire] += 1
    returned = Counter(
        line[-1].pin
        for block in sheet.blocks
        for item in _walk(block)
        if isinstance(item, BuiltEnd) and item.kind == "load"
        for ref in (item.item.places if isinstance(item.item, BuiltLines) else (item.item,))
        for line in ref.pins
        if len(line) > 1
    )
    out: list[str] = []
    for pin, on in sorted(cells.items()):
        if len(on) > max(1, len(wires[pin]), returned[pin]):
            out.append(f"{pin} is drawn on {', '.join(on)}")
        out += [f"{pin} is drawn {n} times for {wire}" for wire, n in wires[pin].items() if n > 1]
    return out


def undrawn(pages: Sequence[Grid], built: BuiltProject, sheet: BuiltSheet) -> list[str]:
    """Return each wire of *sheet* that the pages of *pages* draw nowhere, as a sentence.

    The wires of a sheet are those that it draws (`drawing_sheets`), without
    the jumper bars. The check of `ferrule.grid.nets` asks for no bar either,
    because the terminal list shows them. A block that starts
    nothing asks for no wire (`ferrule.grid.started`). The pages draw a
    wire when a reader can follow it from a port of one end to a port of
    the other. The reader follows lines, the names and the stubs of a
    point to the other names and stubs of that point on the page, and the
    arrow and the name of a cut to the other page. A port holds an end by
    its pin, by its names, or as a name or an arrow of the wire's point on
    a page that does not draw the end's pin. A stub holds the ends of its
    pins and of its name.

    A wire that a row brings into a shared pin of a block device
    (`Takes.into`) ends only at the port that names the wire
    (`Port.wire`). Another port of the same pin, or a name of its point,
    does not hold that end.
    """
    built = rows_joined(built, sheet.number, any(page.apart for page in pages))
    into = takes(built, sheet).into
    here = [{port.pin for cell in page.cells.values() for port in cell.ports} for page in pages]
    rails = {
        p.id: frozenset(rail for rail in p.rails if rail.name == p.name)
        for p in built.points
        if p.origin == "rail"
    }
    joined = [edges(page) for page in pages]
    index = {page.label: k for k, page in enumerate(pages)}
    # The nodes of each arrow and name of a cut, by its page, the other page and its point.
    cuts: defaultdict[tuple[int, int, NodeId], list[tuple[int, Node]]] = defaultdict(list)
    for k, page in enumerate(pages):
        for glyph in page.glyphs:
            if glyph.kind in CUT_KINDS and glyph.page in index:
                cell = page.cells[glyph.track, glyph.column]
                assert cell.w is not None and cell.w.point is not None
                for group in groups(cell):
                    cuts[k, index[glyph.page], cell.w.point].append(
                        (k, (glyph.track, glyph.column, group))
                    )

    def holds(k: int, port: Port | None, wire: BuiltWire, end: NodeId) -> bool:
        # A name or an arrow of the wire's point stands for an end that its page does not draw.
        if port is None:
            return False
        if into.get(wire.id) == end:
            return port.pin == end and port.wire == wire.id
        if port.pin == end or end in port.names:
            return True
        if port.pin is not None:
            return False
        return (port.point is not None and end in rails.get(port.point, ())) or (
            end not in here[k] and wire.point is not None and port.point == wire.point
        )

    def ends(wire: BuiltWire, end: NodeId) -> set[tuple[int, Node]]:
        return {
            (k, (track, column, group))
            for k, page in enumerate(pages)
            for (track, column), cell in page.cells.items()
            if cell.token not in ("wire", "crossing")
            for group in groups(cell)
            if holds(k, cell.port(group), wire, end)
        } | {
            (k, (-1, i, "stub"))
            for k, page in enumerate(pages)
            for i, stub in enumerate(page.stubs)
            if any(holds(k, port, wire, end) for port in (*stub.pins, stub.to))
        }

    def reaches(starts: set[tuple[int, Node]], stops: set[tuple[int, Node]]) -> bool:
        if starts & stops:
            return True
        seen = set(starts)
        todo = deque(sorted(starts))
        while todo:
            k, node = todo.popleft()
            nexts = [(k, other) for other in joined[k].get(node, ())]
            cell = pages[k].cells.get(node[:2])
            glyph = None if cell is None or cell.glyph is None else pages[k].glyphs[cell.glyph]
            if glyph is not None and glyph.kind in CUT_KINDS and glyph.page in index:
                assert cell is not None and cell.w is not None and cell.w.point is not None
                nexts += cuts[index[glyph.page], k, cell.w.point]
            for other in nexts:
                if other in seen:
                    continue
                seen.add(other)
                if other in stops:
                    return True
                # A line goes on through line cells, names, arrows and stubs, and stops at a
                # part or a screw.
                there = pages[other[0]].cells.get(other[1][:2])
                if there is None or there.token in ("wire", "crossing", "name", "arrow"):
                    todo.append(other)
        return False

    out = []
    drawing = drawing_sheets(started(built))
    for wire in sorted(built.wires, key=lambda w: w.id):
        # The line between two terminals of a jumper bar can stand for several bars.
        if wire.kind == "bar" or sheet.number not in drawing[wire.id]:
            continue
        start, end = wire.drawn or (wire.start, wire.end)
        if not reaches(ends(wire, start), ends(wire, end)):
            out.append(f"{wire.id} of sheet {sheet.number} is drawn on no page")
    return out


def _refs(found: Box) -> list[BuiltRef]:
    """Return each part that *found* or a box inside it draws."""
    if found.kind == "part" and isinstance(found.item, BuiltPartRef | BuiltBankRef):
        return [found.item]
    return [ref for box in found.boxes for ref in _refs(box)]


def span_faults(found: Grid) -> list[str]:
    """Return each span of *found* that breaks a rule of a span, as a sentence.

    - A span has a line for each of its parts, two or more, and no part
      appears twice. A part of several lines, such as a channel with two
      pins, has them next to each other, each with its own pin. A cable's
      capsule can have one line.
      A line of a card's pin that is a part of none, such as C2, names
      the part "".
    - Each of its cells is on the page, so no span reaches past a page.
    - No line enters a cell of a span from above or below.
    """
    out: list[str] = []
    for index, glyph in enumerate(found.glyphs):
        if not glyph.parts:
            continue
        name = f"the span {glyph.text} at track {glyph.track} of page {found.label}"
        least = 1 if glyph.symbol in CAPSULES else 2
        if glyph.lines != len(glyph.parts) or glyph.lines < least:
            out.append(f"{name} has {glyph.lines} lines and the parts {glyph.parts}")
        named = [part for _, part in parts_of(glyph) if part]
        drawn = [each for each in zip(glyph.parts, glyph.pins, strict=True) if each[0]]
        if len(set(named)) != len(named) or len(set(drawn)) != len(drawn):
            out.append(f"{name} draws a part twice: {glyph.parts}")
        for line, at in enumerate(cells_of(glyph)):
            cell = found.cells.get(at)
            if cell is None or cell.glyph != index or cell.line != line:
                out.append(f"{name} has no cell of its own at {at}")
            elif set(cell.sides) & {"N", "S"}:
                out.append(f"a line enters {name} at {at} from {cell.sides}")
    return out


# One span: its device, its column, its first track and its parts from the top down.
Span = tuple[str, int, int, tuple[str, ...]]


def unspanned(
    found: Grid, built: BuiltProject, sheet: BuiltSheet, spreads: Callable[[str], bool]
) -> list[str]:
    """Return each run of parts that must be a span and that *found* draws as none, as a sentence.

    *found* is the grid of *sheet* that the composer made, with its
    `Grid.ranges`. The ranges say which track each row and each end of
    the sheet starts on. The rows say which part a row starts from, and
    the ends which part a row ends at. Every other part, such as one behind
    a switch or in an odd return, stands on the track where its glyph has
    it. Nothing else here comes from the composer.

    A part can join a run when it is a part of a block device, alone on its
    lines and on tracks that each reach the device once,
    with a symbol that can stand as one box over the rows (*spreads* says
    which symbols can), printing only the reference to the figure, and
    hanging no stub. A row ends at each part of a run, or a line runs
    through each part of it. The parts of a run stand
    on tracks that follow each other, in one column. A run ends where a
    part would appear in it a second time, and the next run starts there.
    No part moves to line up with another, so two such parts in two
    columns are two boxes. Each run of two parts or more must be one span,
    and each span must be such a run.
    """
    blocks = {d.tag for d in built.devices if d.drawn_as == "block"}
    moving = {(d.tag, p) for d in built.devices for k, v in d.moves.items() for p in (k, *v)}
    hung = {stub.glyph for stub in found.stubs}
    reach: Counter[tuple[int, str]] = Counter()
    lines: dict[tuple[int, str, str], tuple[int, Glyph]] = {}
    for index, glyph in enumerate(found.glyphs):
        if glyph.device is None:
            continue
        for track, _ in cells_of(glyph):
            reach[track, glyph.device] += 1
        for line, part in parts_of(glyph):
            if part is not None:
                lines[glyph.track + line, glyph.device, part] = (index, glyph)
    # Each part that can join a run, by its device, its kind and its column.
    can: defaultdict[tuple[str, str, int], list[tuple[int, int, str]]] = defaultdict(list)
    places = [
        (track, kind, ref.device, ref.part)
        for track, kind, ref in _starts_and_ends(found, sheet)
        if ref.part is not None
    ]
    named = {(device, part) for *_, device, part in places}
    places += [
        (track, "part", device, part)
        for (track, device, part), (_, glyph) in lines.items()
        if glyph.kind == "part" and (device, part) not in named
    ]
    for track, kind, device, part in places:
        held = lines.get((track, device, part))
        if device not in blocks or (device, part) in moving or held is None:
            continue
        index, glyph = held
        length = _length(glyph, track - glyph.track)
        if (
            glyph.kind == kind
            and index not in hung
            and spreads(glyph.symbol or "box")
            and all(reach[track + line, device] == 1 for line in range(length))
        ):
            can[device, kind, glyph.column].append((track, length, part))
    runs: set[Span] = set()
    for (device, _, column), parts in can.items():
        found_runs: list[list[tuple[int, int, str]]] = []
        for track, length, part in sorted(parts):
            run = found_runs[-1] if found_runs else []
            if run and track == sum(run[-1][:2]) and part not in {p for *_, p in run}:
                run.append((track, length, part))
            else:
                found_runs.append([(track, length, part)])
        runs |= {
            (device, column, run[0][0], tuple(p for *_, p in run))
            for run in found_runs
            if len(run) > 1
        }
    # A span may go on over the lines of the pins of pre-made cables that carry no wire, which
    # no row names. Only the lines that rows name make the run.
    tied = tied_pins(built)
    spans = {
        (g.device, g.column, g.track, parts)
        for g in found.glyphs
        if g.parts and g.device and g.symbol not in CAPSULES
        for rows in (g.lines - tied_lines(found, g, tied),)
        for parts in (tuple(part or "" for line, part in parts_of(g) if line < rows),)
        if len(parts) > 1
    }
    out = [
        f"{device}.{parts[0]} to {device}.{parts[-1]} from track {track} of page {found.label}"
        " are not one span"
        for device, _, track, parts in sorted(runs - spans)
    ]
    out += [
        f"the span of {device} {', '.join(parts)} at track {track} of page {found.label}"
        " is no run of parts that makes a span"
        for device, _, track, parts in sorted(spans - runs)
    ]
    return out


def _length(glyph: Glyph, line: int) -> int:
    """Return the number of lines of the part that *glyph* draws from line *line* on."""
    if not glyph.parts:
        return glyph.lines
    length = 1
    while line + length < glyph.lines and goes_on(glyph, line + length):
        length += 1
    return length


def _noted_cores(built: BuiltProject) -> dict[str, dict[str, tuple[str, ...]]]:
    """Return the spare cores of each cable of *built* that have a note, by its tag and the note."""
    free = _open_cores(built)
    return {
        c.tag: {
            note.text: cores
            for note in built.notes
            if note.tag == c.tag
            and (cores := tuple(core for core in note.cores if core in free[c.tag]))
        }
        for c in built.cables
    }


def _spare_cores(built: BuiltProject) -> dict[str, tuple[str, ...]]:
    """Return the spare cores of each cable of *built* that have no note, by its tag."""
    noted = _noted_cores(built)
    return {
        tag: tuple(c for c in cores if not any(c in each for each in noted[tag].values()))
        for tag, cores in _open_cores(built).items()
    }


def _open_cores(built: BuiltProject) -> dict[str, tuple[str, ...]]:
    """Return the cores that no wire ends at of each cable of *built*, by its tag."""
    used: defaultdict[str, set[str]] = defaultdict(set)
    for wire in built.wires:
        for end in (wire.start, wire.end):
            if isinstance(end, CoreId):
                used[end.tag].add(end.core)
    return {c.tag: tuple(core for core in c.cores if core not in used[c.tag]) for c in built.cables}


def _ties(built: BuiltProject) -> dict[NodeId, frozenset[NodeId]]:
    """Return the pins that each pin of *built* is tied to by mounting (`BuiltProject.ties`)."""
    tied: defaultdict[NodeId, set[NodeId]] = defaultdict(set)
    for a, b in built.ties:
        tied[a].add(b)
        tied[b].add(a)
    return {pin: frozenset(others) for pin, others in tied.items()}


def _cores(built: BuiltProject) -> dict[tuple[str, str], tuple[PinId, ...]]:
    """Return every pin of each ZIPLink cable of *built*, as its class lists them, by the cable's tag and class."""
    return {
        (cord.tag, cord.type): tuple(PinId(cord.tag, each) for each in cord.cores)
        for cords in drawn_cords(built).values()
        for cord in cords.cords
    }


def _rowed(built: BuiltProject) -> dict[PinId, int]:
    """Return how many sheets have a row that draws each pin of a ZIPLink cable, by the pin.

    A row draws it when the row names the pin of the card that it is tied to.
    """
    tied, cards = _ties(built), drawn_cords(built).keys()
    named = [row_pins(built, sheet) & cards for sheet in built.sheets]
    return {
        core: count
        for cores in _cores(built).values()
        for core in cores
        if (count := sum(not tied.get(core, frozenset()).isdisjoint(pins) for pins in named))
    }


def free_sheets(built: BuiltProject) -> dict[PinId, int]:
    """Return the sheet that must draw each pin of a ZIPLink cable that no row draws, by the pin.

    The search starts at the pin and goes one step at a time to both sides,
    in the order of the cable's pins. It stops at the first pin that a row
    draws, and looks at the earlier side first. A pin that rows of several
    sheets draw counts for the lowest number.
    """
    tied, cards = _ties(built), drawn_cords(built).keys()
    rows = sorted((sheet.number, row_pins(built, sheet) & cards) for sheet in built.sheets)
    found: dict[PinId, int] = {}
    for cores in _cores(built).values():
        on = [[n for n, pins in rows if tied.get(core, set()) & pins] for core in cores]
        for at, core in enumerate(cores):
            if on[at] or not any(on):
                continue
            found[core] = next(
                on[k][0]
                for step in range(1, len(cores))
                for k in (at - step, at + step)
                if 0 <= k < len(cores) and on[k]
            )
    return found


def tied_pins(built: BuiltProject) -> frozenset[NodeId]:
    """Return each pin of a ZIPLink cable that no row draws, and the pins tied to it.

    A page draws such a pin joined to its module terminal and to the
    card's pin, as the build ties them (`BuiltProject.ties`). No row names
    the card's pin.
    """
    tied, rowed = _ties(built), _rowed(built)
    free = [core for cores in _cores(built).values() for core in cores if core not in rowed]
    return frozenset(pin for core in free for pin in (core, *tied.get(core, ())))


def tied_lines(found: Grid, glyph: Glyph, tied: frozenset[NodeId]) -> int:
    """Return how many of the last lines of *glyph* draw only pins of *tied* (`tied_pins`).

    A line with no port counts too: a card's box keeps a line where the
    card leaves a pin of the cable free.
    """
    n = 0
    for at in reversed(cells_of(glyph)):
        cell = found.cells.get(at)
        if cell is None or any(p.pin not in tied for p in cell.ports):
            break
        n += 1
    return n


def _meets(
    pages: dict[str, Grid], label: str, track: int, column: int, way: int
) -> tuple[Grid, Cell] | None:
    """Return the first glyph that the level line from cell (*track*, *column*) meets going *way*, as its page and its cell.

    The line starts on the page *label* of *pages*. Where it meets the
    arrow of a cut, it goes on from the arrow of the other page that is on
    the same track and names this page. The value is None when no line
    leaves the cell that way.
    """
    found = pages[label]
    side = "E" if way > 0 else "W"
    at = column
    while side in found.cells[track, at].sides:
        at += way
        cell = found.cells.get((track, at))
        if cell is None:
            return None
        if cell.glyph is None:
            continue
        glyph = found.glyphs[cell.glyph]
        if glyph.kind not in CUT_KINDS or glyph.page not in pages:
            return found, cell
        other = pages[glyph.page]
        match = [
            g.column
            for g in other.glyphs
            if g.kind in CUT_KINDS and g.page == label and g.track == track
        ]
        if len(match) != 1:
            return None
        return _meets(pages, glyph.page, track, match[0], way)
    return None


def premade_rules(
    pages: Sequence[Grid], built: BuiltProject, draw_spares: bool = True
) -> list[str]:
    """Return each place where *pages* break Sam's ruling on pre-made cables, as a sentence.

    *pages* are the pages of every sheet of *built*. Sam ruled on 2026-12-18:

    - No core and no capsule stands for a cordset, an extension or a
      receptacle. Its molded connector draws chevrons at the device's pin
      (`_plug_rules`), and its spare leads print as a note (`_note_rules`).
    - No spare core with a stub belongs to a pre-made cable.
    - A ZIPLink cable is plugged in at both ends. When the pages draw a
      pin of the cable, or a pin of the card that is in it, they draw each
      pin that the cable's class lists. A pin that no row draws stands once
      on all the pages, on the sheet that `free_sheets` gives. A pin that rows
      draw stands on each sheet with such a row.
    - The line of a pin that no row draws runs to the module terminal and
      to the card's pin that the build ties it to. When a wire of the build
      ends at the terminal, the line goes on from it to a name of the
      wire's point. Otherwise it ends at the terminal.
    """
    cables, tied, rowed = _cores(built), _ties(built), _rowed(built)
    cable_of: dict[NodeId, tuple[str, str]] = {
        core: key for key, cores in cables.items() for core in cores
    }
    names = {point.id: point.name for point in built.points}
    wired = {
        end: wire.point
        for wire in built.wires
        for end in (wire.start, wire.end)
        if wire.point is not None
    }
    out: list[str] = []
    seen: Counter[PinId] = Counter()
    sheets: defaultdict[PinId, set[str]] = defaultdict(set)
    shown: set[tuple[str, str]] = set()
    labels = {page.label: page for page in pages}
    for page in pages:
        for index, glyph in enumerate(page.glyphs):
            if glyph.device is None:
                continue
            if glyph.cable is None:
                for at in cells_of(glyph):
                    for port in page.cells[at].ports:
                        if port.pin in drawn_cords(built):
                            others = tied.get(port.pin, frozenset())
                            shown |= {cable_of[p] for p in others if p in cable_of}
                continue
            where = f"{glyph.device}'s {glyph.cable} at track {glyph.track} of page {page.label}"
            if (glyph.device, glyph.cable) not in cables:
                out.append(f"a core of {where} stands for a cable whose wire ends at its lead")
            if glyph.spares:
                out.append(f"{where} has the spares {glyph.spares}")
            for track, column in cells_of(glyph):
                cell = page.cells[track, column]
                core = cell.w.pin if cell.w is not None else None
                if cell.glyph != index or not isinstance(core, PinId) or core not in cable_of:
                    continue
                shown.add(cable_of[core])
                seen[core] += 1
                sheets[core].add(page.label.split(".")[0])
                if core in rowed:
                    continue
                ends: set[NodeId] = set()
                for way in (-1, 1):
                    met = _meets(labels, page.label, track, column, way)
                    if met is None:
                        continue
                    held = {p.pin for p in met[1].ports if p.pin is not None}
                    ends |= held
                    for end in held:
                        if not isinstance(end, TerminalId):
                            continue
                        on, at = met
                        there = next(a for a, c in on.cells.items() if c is at)
                        past = _meets(labels, on.label, *there, way)
                        name = None if past is None else past[0].glyphs[past[1].glyph or 0].text
                        want = names.get(wired[end]) if end in wired else None
                        if (end in wired) != (past is not None) or not (name or "").endswith(
                            want or ""
                        ):
                            out.append(
                                f"the terminal {end} on page {on.label} has the name {name},"
                                f" and the point of its wire is {want}"
                            )
                if ends != tied.get(core, frozenset()):
                    out.append(
                        f"the free pin {core} at track {track} of page {page.label} reaches"
                        f" {sorted(map(str, ends))}, and the build ties it to"
                        f" {sorted(map(str, tied.get(core, ())))}"
                    )
    near = free_sheets(built)
    for key, cores in sorted(cables.items()):
        for core in cores if key in shown else ():
            if core not in rowed and seen[core] != 1:
                out.append(f"the pages draw the free pin {core} {seen[core]} times")
            elif core not in rowed and sheets[core] != {str(near[core])}:
                out.append(f"the free pin {core} is on sheet {sheets[core]}, not on {near[core]}")
            elif core in rowed and len(sheets[core]) != rowed[core]:
                out.append(
                    f"the pages of {len(sheets[core])} sheets draw the pin {core}, and the rows"
                    f" of {rowed[core]} sheets draw it"
                )
    return out + _plug_rules(pages, built) + _note_rules(pages, built, draw_spares)


def _plug_rules(pages: Sequence[Grid], built: BuiltProject) -> list[str]:
    """Return each glyph of *pages* with another number of molded plugs at a pin than the cables of the pin have.

    A lead on a cordset goes through the plug of the device, and through
    the own plug of each cable under it that has one (`BuiltCord.plug`).
    A pin on the connector of a device that plugs straight into a field box
    goes through the plug of the device alone.
    """
    cored = drawn_cords(built)
    want: dict[NodeId | None, int] = {
        PinId(d.tag, name): 1
        for d in built.devices
        if d.hosts and not d.premade
        for name in d.numbers
        if name not in d.cords
    }
    want |= {
        pin: 1 + sum(cord.plug for cord in cords.cords)
        for d in built.devices
        for name, cords in d.cords.items()
        if (pin := PinId(d.tag, name)) not in cored
    }
    out: list[str] = []
    for page in pages:
        for index, glyph in enumerate(page.glyphs):
            if glyph.parts or glyph.cable is not None or glyph.kind in NAME_KINDS:
                continue
            asked: set[tuple[str, int, int]] = set()
            for line, at in enumerate(cells_of(glyph)):
                cell = page.cells[at]
                for side, port in (("in", cell.w), ("out", cell.e)):
                    if port is not None and port.pin in want:
                        asked.add((side, line, want[port.pin]))
            for stub in page.stubs:
                if stub.glyph == index:
                    counts = [want[p.pin] for p in stub.pins if p.pin in want]
                    asked |= {(stub.name, 0, max(counts))} if counts else set()
            if set(glyph.plugs) != asked:
                out.append(
                    f"{glyph.text} at track {glyph.track} of page {page.label} has the plugs"
                    f" {sorted(glyph.plugs)}, and its cables have {sorted(asked)}"
                )
    return out


def plugged_in(built: BuiltProject) -> dict[NodeId, BuiltCords]:
    """Return the pre-made cables of each device's pin whose last cable plugs into something, by the pin.

    The build says it without the code of the page: the chain is not
    flying, and the pin's wire lands on no flying lead of a home run
    (`BuiltDevice.lands`). `chained_cords` must give the same.
    """
    return {
        PinId(d.tag, name): cords
        for d in built.devices
        for name, cords in d.cords.items()
        if not cords.flying and name not in d.lands
    }


def _note_rules(pages: Sequence[Grid], built: BuiltProject, draw_spares: bool) -> list[str]:
    """Return each device on *pages* whose lines do not list its spare leads, as a sentence.

    A lead is spare when no wire ends at it and the device has no pin on
    it, or only a spare pin. Each lead with a note, of a cordset or of a
    pigtail, is in the line of its note. The others are in the line
    "spare" when the pages draw the spares. The pages
    print the lines once when a row of theirs draws the device, on
    whichever sheet.
    """
    open_pins = set(built.spares)
    # A pin whose cables stand on its line, such as an extension into a field box, notes no
    # lead: each spare core plugs into a pin of the box, and hangs loose nowhere.
    cored = plugged_in(built)
    ends = {end for wire in built.wires for end in (wire.start, wire.end)}
    shown = {
        g.device for page in pages for g in page.glyphs if not g.cable and g.kind not in NAME_KINDS
    }
    out: list[str] = []
    for d in built.devices:
        corded = {name: cords for name, cords in d.cords.items() if PinId(d.tag, name) not in cored}
        stated = [note for note in built.notes if note.tag == d.tag]
        if d.premade or not (corded or stated):
            continue
        under = [cord for cords in corded.values() for cord in cords.cords]
        taken = {
            cord.core
            for name, cords in corded.items()
            if PinId(d.tag, name) not in open_pins
            for cord in cords.cords
        }
        # A cordset has the tag of its sensor or a tag of its own, and its leads are pins there.
        tags = {d.tag, *(cord.tag for cord in under)}
        wired = {end.pin for end in ends if isinstance(end, PinId) and end.tag in tags}
        leads = {lead for cord in under for lead in cord.cores} - taken
        spare = leads - wired
        wanted: dict[str, set[str]] = {}
        for note in stated:
            if landed := [core for core in note.cores if core in wired]:
                out.append(f"a wire ends at {landed} of {d.tag}, which have a note")
            wanted[f"{{}} {note.text}"] = set(note.cores)
        if rest := spare.difference(*wanted.values()) if draw_spares else set():
            # A core with only a number says that it is of the cable, and not a pin of the sensor.
            numbered = "cable core " if len(rest) == 1 else "cable cores "
            wanted[f"{numbered if all(map(str.isdecimal, rest)) else ''}{{}} spare"] = rest
        notes = [n for page in pages for g in page.glyphs if g.device == d.tag for n in g.notes]
        left = list(notes)
        for form, leads in wanted.items() if d.tag in shown else ():
            before, after = form.split("{}")
            match = [
                n
                for n in left
                if n.startswith(before)
                and n.endswith(after)
                and set(n[len(before) : len(n) - len(after)].split(", ")) == leads
            ]
            if len(match) != 1:
                out.append(f"the notes of {d.tag} are {notes}, and it has {form.format(leads)}")
            left = [n for n in left if n not in match]
        if left:
            out.append(f"the notes of {d.tag} are {notes}, and its spare leads are {sorted(spare)}")
    return out


def uncabled(found: Grid, built: BuiltProject) -> list[str]:
    """Return each run of cores that must be a capsule and that *found* draws as none, as a sentence.

    A run is the cores of one cable, of one kind of glyph, each alone on
    its line, in one column, on tracks that follow each other. Each run
    must be one capsule, and each capsule such a run, with the spare
    cores that it draws under the run. A run of one core may stand alone,
    a lone core with no capsule, when it is the only core of its cable
    that *found* draws and *found* draws none of the cable's spares and
    prints none of its notes. A run
    that starts one line gap under the line above it is lone cores, since
    no tag has room over it (`fixed_tracks`). Each
    core of a capsule is a core of the cable that the capsule names.
    Each spare is a core of the cable that no wire ends at, on one of the
    capsule's last lines. A capsule that holds spares only stands under
    the rows of its cable, so it names no run. A core with a note is a
    spare only there, when the capsule prints the notes.
    """
    cables = {cable.tag: cable for cable in built.cables}
    spare, noted = _spare_cores(built), _noted_cores(built)
    lines: defaultdict[tuple[str, str, int], list[tuple[int, str]]] = defaultdict(list)
    capsules: set[tuple[str, int, int, tuple[str, ...]]] = set()
    lone: set[tuple[str, int, int, tuple[str, ...]]] = set()
    spared: set[str] = set()
    fixed = fixed_tracks(found)
    out: list[str] = []
    for glyph in found.glyphs:
        if glyph.kind not in CABLE_KINDS or glyph.device not in cables:
            continue
        if not glyph.parts and glyph.lines != 1:
            continue
        cores = tuple(part or "" for _, part in parts_of(glyph))
        for line, part in enumerate(cores):
            lines[glyph.device, glyph.kind, glyph.column].append((glyph.track + line, part))
        if glyph.spares or glyph.notes:
            spared.add(glyph.device)
        free = set(spare[glyph.device])
        if glyph.notes and not cores:
            free.update(*noted[glyph.device].values())
        if cores:
            at = (glyph.device, glyph.column, glyph.track, cores)
            (capsules if glyph.parts else lone).add(at)
            if glyph.parts and fixed[glyph.track]:
                out.append(
                    f"the capsule of {glyph.device} at track {glyph.track} has no room for its tag"
                )
        if glyph.symbol not in (CAPSULES if glyph.parts else {"core"}):
            out.append(f"{glyph.text} at track {glyph.track} draws the symbol {glyph.symbol}")
        drawn = {pin for line in glyph.pins for pin in line if pin}
        if not drawn <= set(cables[glyph.device].cores):
            out.append(f"the capsule of {glyph.device} draws the cores {drawn}")
        if glyph.parts[len(cores) :] != glyph.spares or not set(glyph.spares) <= free:
            out.append(
                f"the capsule of {glyph.device} at track {glyph.track} of page {found.label}"
                f" draws the spares {glyph.spares} on the lines {glyph.parts[len(cores) :]},"
                f" and the spare cores of the cable are {spare[glyph.device]}"
            )
    runs: set[tuple[str, int, int, tuple[str, ...]]] = set()
    count: Counter[str] = Counter()
    for (tag, _, column), cores in lines.items():
        cores.sort()
        count[tag] += len(cores)
        run = [cores[0]]
        for track, core in cores[1:]:
            if track != run[-1][0] + 1:
                runs.add((tag, column, run[0][0], tuple(c for _, c in run)))
                run = []
            run.append((track, core))
        runs.add((tag, column, run[0][0], tuple(c for _, c in run)))
    alone = {run for run in lone if count[run[0]] == 1 and run[0] not in spared}
    for tag, column, track, parts in runs:
        if fixed[track]:
            alone.add((tag, column, track, parts))
            out += [
                f"the core {part} of {tag} at track {track + k} of page {found.label} is no lone core"
                for k, part in enumerate(parts)
                if (tag, column, track + k, (part,)) not in lone
            ]
    out += [
        f"the cores {', '.join(parts)} of {tag} from track {track} of page {found.label}"
        " are not one capsule"
        for tag, _, track, parts in sorted(runs - capsules - alone)
    ]
    out += [
        f"the capsule of {tag} {', '.join(parts)} at track {track} of page {found.label}"
        " is no run of cores that makes a capsule"
        for tag, _, track, parts in sorted(capsules - runs)
    ]
    return out


def spare_faults(found: Grid) -> list[str]:
    """Return each spare core of a cable that stands apart or where a line is, as a sentence.

    A spare stands on a track that holds only spares, with a cell of its
    own in the capsule's column. That cell joins nothing. No cell on the
    track joins a level line, so neither the spare's stub nor its word
    "spare" stands on a line of another row. The capsule's ink reaches over its
    own cells only, which `span_faults` asks.

    The spares stand in a capsule of their own only when no capsule of
    the cable's cores on *found* has room under it. A capsule has
    room when no line goes down from its last cell. Each glyph with lines
    on both its last track and the track below must then be a capsule
    whose spares stand on the track below, and the capsule's column must
    be empty there. A lone core takes
    no spares, so they stand in a capsule of their own under its rows.
    """
    out: list[str] = []

    def room(capsule: Glyph) -> bool:
        last = capsule.track + capsule.lines - 1
        cell = found.cells.get((last, capsule.column))
        held = [g for g in found.glyphs if not g.across and g.track <= last < g.track + g.lines - 1]
        spared = all(g.spares and last + 1 >= g.track + g.lines - len(g.spares) for g in held)
        return (
            (cell is None or cell.south is None)
            and spared
            and not (held and (last + 1, capsule.column) in found.cells)
        )

    roomy = {
        (glyph.device, glyph.cable)
        for glyph in found.glyphs
        if glyph.kind in CABLE_KINDS
        and glyph.symbol in CAPSULES
        and parts_of(glyph)
        and room(glyph)
    }
    for index, glyph in enumerate(found.glyphs):
        if not glyph.spares:
            continue
        first = glyph.lines - len(glyph.spares)
        if first == 0 and (glyph.device, glyph.cable) in roomy:
            out.append(
                f"the spares {', '.join(glyph.spares)} of {glyph.device} at track {glyph.track}"
                f" of page {found.label} stand apart from a capsule of their cable with room"
            )
        for line, marking in enumerate(glyph.spares, start=first):
            track, column = cells_of(glyph)[line]
            name = f"the spare {marking} of {glyph.device} at track {track} of page {found.label}"
            cell = found.cells.get((track, column))
            if cell != Cell("screw", "", glyph=index, line=line):
                out.append(f"{name} has the cell {cell}")
            level = sorted(
                c
                for (t, c), each in found.cells.items()
                if t == track and set(each.sides) & {"E", "W"}
            )
            if level:
                out.append(f"{name} shares its track with the lines of the columns {level}")
    return out


def premade_faults(found: Grid, built: BuiltProject) -> list[str]:
    """Return each pin of *found* whose pre-made cores stand wrong, as a sentence.

    The wire of a pin with pre-made cables that a page draws as cores (`drawn_cords`) runs
    through a core of each of them. A core is the cable's tag, its class
    and the pin of the core. These must hold of a grid of one sheet:

    - Where a part draws such a pin, the glyphs next to it on its track,
      on the side of the pin, are its cores from the pin outward, or no
      core of its cables. A source draws no cores in front of it.
    - The cores of a pin stand on as many tracks as the sheet has wires
      that end where the pin's wire lands, or on fewer. So a core stands
      once for each wire, and never on a line that carries no wire. When no
      wire ends there, as on a row with a mistake, the cores stand once on
      the row that names the pin.
    - The cores of a pin stand on one track at least, when a part draws
      the pin beside a line and the sheet has a wire that lands there.
    """
    cords = drawn_cords(built)
    tied = tied_pins(built)
    # The pin of a device that each core is a core of, by the core. A pin of a cable that no
    # row draws stands on a track of its own, which `premade_rules` checks.
    owner = {
        (c.tag, c.type, c.pin): pin
        for pin, each in cords.items()
        for c in each.cords
        if c.pin not in tied
    }
    sheet = int(found.label.split(".")[0])
    rowed = {p for s in built.sheets if s.number == sheet for p in row_pins(built, s)}
    ends = Counter(
        end for wire in built.wires if sheet in wire.sheets for end in {wire.start, wire.end}
    )
    tracks: defaultdict[NodeId, set[int]] = defaultdict(set)
    for (track, _), cell in found.cells.items():
        if cell.glyph is None or cell.w is None:
            continue
        held = found.glyphs[cell.glyph]
        if held.device is None or held.cable is None or cell.w.pin is None:
            continue
        pin = owner.get((held.device, held.cable, cell.w.pin))
        if pin is not None:
            tracks[pin].add(track)
    out: list[str] = []
    beside_a_line: set[NodeId] = set()
    for (track, column), cell in sorted(found.cells.items()):
        if cell.glyph is None:
            continue
        glyph = found.glyphs[cell.glyph]
        if glyph.cable is not None or glyph.kind in NAME_KINDS:
            continue
        sides = [] if glyph.kind == "source" else [(cell.w, -1, "W")]
        sides += [(cell.e, 1, "E")] if cell.token == "part" else []
        for port, way, side in sides:
            each = cords.get(port.pin) if port is not None else None
            if port is None or port.pin is None or each is None or port.pin in tied:
                continue
            if side in cell.sides:
                beside_a_line.add(port.pin)
            chain = each.cords
            cables = {(cord.tag, cord.type) for cord in chain}
            beside: list[tuple[str | None, str | None, NodeId | None]] = []
            at = column + way
            while len(beside) < len(chain) and (track, at) in found.cells:
                other = found.cells[track, at]
                if other.glyph is not None and other.glyph != cell.glyph:
                    held = found.glyphs[other.glyph]
                    pin = other.w.pin if other.w is not None else None
                    beside.append((held.device, held.cable, pin))
                at += way
            want = [(cord.tag, cord.type, cord.pin) for cord in chain]
            stray = [core for core in beside if core[:2] in cables]
            if beside != want and stray:
                out.append(
                    f"{port.pin} at track {track} of page {found.label} has {beside}"
                    f" beside it, not the cores {want}"
                )
    for pin, each in sorted(cords.items(), key=str):
        wires, on = ends[each.lands], len(tracks[pin])
        if on > max(wires, 1 if pin in rowed else 0):
            out.append(
                f"the cores of {pin} stand on {on} tracks of page {found.label},"
                f" and the wires of the sheet that land at {each.lands} number {wires}"
            )
        if not on and wires and pin in beside_a_line:
            out.append(f"{pin} has no cores on page {found.label}")
    return out


def spares_once(pages: Sequence[Grid], built: BuiltProject, draw_spares: bool = True) -> list[str]:
    """Return each spare core of a cable that *pages* do not draw once, as a sentence.

    When the pages draw a core of a cable, they draw each of its spare
    cores once, on the first sheet that draws a core of the cable. They
    draw none when *draw_spares* is False, and none of a cable that a
    `show=` lists. Only the drawing of that cable has them
    (`ferrule.cablesheet`), and `tests/test_leftovers.py` reads it.

    The first sheet that draws a core of the cable prints a line for each
    note, once, with every core that has the note. It prints the line
    whatever *draw_spares* is, and also when a `show=` lists the cable. A
    core with a note draws no stub, unless its stub is in the capsule that
    prints the notes and holds no core of a row.
    """
    noted = _noted_cores(built)
    lines: defaultdict[str, list[tuple[str, str]]] = defaultdict(list)
    spare = _spare_cores(built)
    drawn: Counter[tuple[str, str]] = Counter()
    first: dict[str, int] = {}
    sheets: defaultdict[str, set[str]] = defaultdict(set)
    for page in pages:
        for glyph in page.glyphs:
            if glyph.kind in CABLE_KINDS and glyph.device is not None:
                if parts_of(glyph) and (glyph.parts or glyph.symbol == "core"):
                    number = int(page.label.split(".")[0])
                    first[glyph.device] = min(first.get(glyph.device, number), number)
                number = page.label.split(".")[0]
                lines[glyph.device] += [(number, line) for line in glyph.notes]
                for marking in glyph.spares:
                    if glyph.notes and not parts_of(glyph) and marking not in spare[glyph.device]:
                        continue
                    drawn[glyph.device, marking] += 1
                    sheets[glyph.device].add(page.label.split(".")[0])
    out: list[str] = []
    for tag, notes in sorted(noted.items()):
        wanted = [
            (str(first[tag]), f"{', '.join(c)} {n}") for n, c in notes.items() if tag in first
        ]
        if sorted(lines[tag]) != sorted(wanted):
            out.append(f"the pages print the notes {lines[tag]} of {tag}, not {wanted}")
        out += [
            f"the pages draw a stub for the core {core} of {tag}, which has the note {note!r}"
            for note, cores in notes.items()
            for core in cores
            if drawn[tag, core]
        ]
    for tag, cores in sorted(spare.items()):
        if tag not in first:
            continue
        if not draw_spares or any(tag in sheet.show for sheet in built.sheets):
            out += [f"the pages draw the spare {c} of {tag}" for c in cores if drawn[tag, c]]
            continue
        for core in cores:
            if drawn[tag, core] != 1:
                out.append(f"the pages draw the spare {core} of {tag} {drawn[tag, core]} times")
        if cores and sheets[tag] != {str(first[tag])}:
            out.append(
                f"the spares of {tag} stand on the sheets {sorted(sheets[tag])}, not on {first[tag]}"
            )
    return out


def pieces(pages: Sequence[Grid], whole: Grid) -> list[str]:
    """Return each span of *pages* that is no piece of a span of *whole*, as a sentence.

    *pages* are the pages that the cut made of *whole*. A cut splits a
    span only where a page ends. So each span of a page
    holds parts that follow each other in a span of *whole*. Two pieces of
    one span that stand one under the other on a page are one piece too
    many.
    """
    runs = [(g.device, g.parts) for g in whole.glyphs if g.parts]

    def inside(device: str | None, parts: tuple[str | None, ...]) -> bool:
        n = len(parts)
        return any(
            device == d and any(each[i : i + n] == parts for i in range(len(each)))
            for d, each in runs
        )

    out: list[str] = []
    for page in pages:
        for glyph in page.glyphs:
            if glyph.parts and not inside(glyph.device, glyph.parts):
                out.append(
                    f"the span of {glyph.device} {', '.join(glyph.parts)} at track {glyph.track}"
                    f" of page {page.label} is no piece of a span of the sheet"
                )
        # Each piece of a span on the page, by the cell of its first line.
        held = {
            (g.track, g.column): g
            for g in page.glyphs
            if g.kind in ("part", "end") and g.device is not None and not g.across
        }
        for (track, column), glyph in sorted(held.items()):
            below = held.get((track + glyph.lines, column))
            if below is None or below.device != glyph.device or below.kind != glyph.kind:
                continue
            joined = tuple(p for _, p in parts_of(glyph)) + tuple(p for _, p in parts_of(below))
            if len(joined) == glyph.lines + below.lines and inside(glyph.device, joined):
                out.append(
                    f"{glyph.device} {', '.join(map(str, joined))} from track {track} of page"
                    f" {page.label} is one span of the sheet split on its page"
                )
    return out


def _starts_and_ends(found: Grid, sheet: BuiltSheet) -> list[tuple[int, str, BuiltRef]]:
    """Return each part of *sheet* that a row starts from or ends at, with its track in *found*.

    Each value holds the track, "part" or "end", and the part. The track
    of each row and each end is that of its range (`Grid.ranges`). Rows
    and ends on one line of the file take its ranges from the top down,
    in the order of the file.
    """
    tracks: defaultdict[tuple[str, str, int], deque[int]] = defaultdict(deque)
    for each in sorted(found.ranges, key=lambda r: r.track):
        tracks[each.kind, each.file, each.line].append(each.track)
    out: list[tuple[int, str, BuiltRef]] = []
    for block in sheet.blocks:
        for item in _walk(block):
            match item:
                case BuiltRow():
                    queue = tracks["row", item.file, item.line]
                    track = queue.popleft() if queue else None
                    ref = _head(item.items[0]) if item.items else None
                    if track is not None and ref is not None:
                        out.append((track, "part", ref))
                case BuiltEnd():
                    queue = tracks["end", item.file, item.line]
                    track = queue.popleft() if queue else None
                    places = item.item.places if isinstance(item.item, BuiltLines) else (item.item,)
                    for place in places:
                        # A `feed(PE)` ends on a rail, which is no part.
                        if track is not None and not isinstance(place, BuiltGround):
                            out.append((track, "end", place))
                            track += max(len(place.pins), 1)
    return out


def _walk(item: BuiltPower | BuiltRow | BuiltEnd) -> Iterator[BuiltRow | BuiltEnd]:
    """Yield each row and each end in *item*, at any depth, in the order of the file."""
    if isinstance(item, BuiltEnd):
        yield item
        return
    if isinstance(item, BuiltRow):
        yield item
    for each in item.body:
        yield from _walk(each)


def _rows(item: BuiltPower | BuiltRow | BuiltEnd) -> list[BuiltRow]:
    """Return each row in *item*, at any depth."""
    return [each for each in _walk(item) if isinstance(each, BuiltRow)]


def _head(item: BuiltItem) -> BuiltRef | None:
    """Return the part that the lines of a row enter *item* at, or None.

    The value is None when the lines enter a name, places in parentheses
    or an `Or`. An `And` is entered at its first item.

    This reads the first item directly, where compose goes through
    `header()`. The two can differ only on a header that `header()` drops
    an item of, which the recorder rejects (`point-in-header`).
    """
    match item:
        case BuiltPartRef() | BuiltBankRef():
            return item
        case BuiltBranches(kind="and"):
            return _head(item.items[0]) if item.items else None
        case _:
            return None
