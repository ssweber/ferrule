"""Draw a placed grid as a scene: each cell, then each layer entry.

`draw(placed, built)` returns a `Scene`, which `ferrule.svg.svg` writes.
It decides no place. `ferrule.grid.place` gave every cell its box and
every layer entry its texts and shapes.

`cell(placed, track, column)` returns the shapes of one cell. A line of
role "line" runs from the middle of each open side to what the cell
holds:

- A wire: the lines meet in the middle of the cell. Three lines that meet
  have a dot. In a cell with `Cell.slant`, one of them joins with a slant
  and there is no dot.
- A crossing: the line along the row arcs over the line across it, or
  crosses it straight when the style says so.
- A part or a screw: the line of the W side ends at pin "in" of the
  cell's line of the symbol, and the line of the E side at pin "out".
  The line past a core of a ZIPLink cable that the card has no pin for
  ends free at the edge of the cell, and stops short of it by
  `Style.free_end`.
- A name or an arrow: the lines end where the name's line ends, in the
  middle of the cell. An arrow that stands over its text ends before
  the middle. A name with no arrow or terminal draws no ink
  there (`Pin.bare`), so the one line into it ends free and stops short
  of it by `Style.free_end`.

The cell of a glyph's first line also holds the glyph's symbol. So the
lines of a page reach the edge of a cell only at the middle of an open
side, and two cells that are joined in the grid are joined on the page.

The shapes of a cell are a group with the classes ("cell", token) and the
data `cell`, as "track,column". A cell whose lines belong to several
owners has a group for each owner. The texts and shapes of a layer entry
are a group with the classes ("layer", layer).

Those groups sit in the groups of what they draw in the built project:

- a part has the classes ("part",) and the data `device`, its tag, and
  `part`, such as "OL1.trip";
- a terminal of a strip has ("terminal",), `device`, the strip's tag, and
  `terminal`, such as "TB4:2";
- a core of a cable has ("core",), `cable`, the cable's tag, and `core`,
  such as "CBL2:1";
- a point has ("point",) and `point`, its `BuiltPoint.id`, such as "OL1:96";
- a wire has ("wire",) and `wire`, its `BuiltWire.id`, such as
  "OL1:96>C1:A1". A wire's group sits inside the group of its point.

A glyph's group holds its symbol and the texts that hang on it. The group
of a point holds the lines of its wires, the names of the point, and
each line, number and stub that belongs to no single wire.
`ferrule.grid.owners` says which wire and which point each line draws. A
part that a page draws twice is one group. The groups carry no state at
rest. A live session adds "live" to the points and wires that have power,
and "on" to the parts that are on.
"""

from __future__ import annotations

from typing import Literal, TypeAlias

from ferrule.built import BuiltProject
from ferrule.grid.cells import (
    NAME_KINDS,
    SIDES,
    Cell,
    Glyph,
    Grid,
    Side,
    cells_of,
    groups,
    lead_sides,
)
from ferrule.grid.layers import AtBox, AtCell, AtComment, AtLead, AtRoom, AtWire, Entry
from ferrule.grid.owners import Owners, owners
from ferrule.grid.placed import Placed
from ferrule.ids import NodeId, WireId
from ferrule.scene import Arc, Circle, Group, Item, Line, Scene, Shape

Owner: TypeAlias = (
    tuple[Literal["wire"], WireId]
    | tuple[Literal["point"], NodeId]
    | tuple[Literal["glyph"], str]
    | None
)
"""What a group of a page sits in: ("wire", id), ("point", id), ("glyph", index), or nothing."""


def draw(placed: Placed, built: BuiltProject) -> Scene:
    """Return the scene of *placed*, with each line, text and mark in the group of what it draws."""
    grid = placed.grid
    owned = owners(grid)
    pieces: list[tuple[Owner, Item]] = []
    for (track, column), found in sorted(grid.cells.items()):
        data: tuple[tuple[str, str], ...] = (("cell", f"{track},{column}"),)
        if found.glyph is not None:
            glyph = grid.glyphs[found.glyph]
            if glyph.device is not None:
                data += (("device", glyph.device),)
        for owner, shapes in _owned(placed, owned, track, column):
            if shapes:
                pieces.append((owner, Group(("cell", found.token), tuple(shapes), data)))
    stubs = _stub_owners(grid)
    for put in placed.puts:
        if put.texts or put.shapes:
            entry = placed.entries[put.entry]
            data, owner = _entry(placed, owned, stubs, entry)
            pieces.append((owner, Group(("layer", entry.layer), (*put.shapes, *put.texts), data)))
    return Scene(placed.width, placed.height, tuple(_grouped(grid, built, pieces)), fit_dashes=True)


def _owned(
    placed: Placed, owned: Owners, track: int, column: int
) -> list[tuple[Owner, list[Shape]]]:
    """Return the shapes of a cell, split by what each one draws."""
    found = placed.grid.cells[track, column]

    def of(key: str) -> Owner:
        wire = owned.cells.get((track, column, key))
        if wire is not None:
            return ("wire", wire)
        point = owned.points.get((track, column, key))
        return None if point is None else ("point", point)

    if found.token == "crossing":
        across, along = _hop(placed, track, column)
        return [(of("NS"), across), (of("EW"), along)]
    if found.glyph is None:
        arms: dict[Owner, list[Shape]] = {}
        for side, arm in placed.arms(track, column) if found.slant else ():
            # The row and the link of a `chain()` are two wires, and the line of the row can be long.
            wire = owned.leads.get((track, column, side))
            owner = of(found.sides) if wire is None else ("wire", wire)
            arms.setdefault(owner, []).extend(_line(*arm))
        return [*arms.items()] or [(of(found.sides), _wire(placed, track, column, found))]
    pieces: list[tuple[Owner, list[Shape]]] = []
    for side, shapes in _leads(placed, track, column):
        wire = owned.leads.get((track, column, side))
        nets = groups(found)
        group = next((g for g in nets if side in g or not g), nets[0])
        pieces.append((("wire", wire) if wire is not None else of(group), shapes))
    glyph = placed.grid.glyphs[found.glyph]
    if (found.line or 0) == 0:
        symbol = list(placed.glyphs[found.glyph].shapes)
        if glyph.kind in NAME_KINDS:
            pieces.append((_named(placed.grid, owned, track, column), symbol))
        else:
            pieces.append((("glyph", str(found.glyph)), symbol))
    return pieces


def _entry(
    placed: Placed, owned: Owners, stubs: dict[int, Owner], entry: Entry
) -> tuple[tuple[tuple[str, str], ...], Owner]:
    """Return the data of the group of *entry*, and what the group sits in."""
    grid = placed.grid
    # The line from a ground row up to an earth pin belongs to the wire of the row.
    at = entry.to if entry.layer == "stubs" and entry.to is not None else entry.at
    if isinstance(at, AtCell):
        return (("cell", f"{at.track},{at.column}"),), None
    if isinstance(at, (AtRoom, AtComment)):
        return (("track", str(at.track)),), None
    if isinstance(at, AtBox):
        return (("location", entry.text),), None
    index = at.glyph
    glyph = grid.glyphs[index]
    data: tuple[tuple[str, str], ...] = (("glyph", str(index)),)
    if glyph.device is not None:
        data += (("device", glyph.device),)
    if entry.stub is not None:
        return data, stubs.get(entry.stub)
    if entry.layer == "stubs" and entry.to is None:
        # The name at the end of a stub belongs where the stub belongs.
        under = [i for i, stub in enumerate(grid.stubs) if stub.glyph == index]
        return data, stubs.get(under[0]) if len(under) == 1 else ("glyph", str(index))
    if isinstance(at, AtLead | AtWire):
        track, column = cells_of(glyph)[at.line]
        side = "E" if isinstance(at, AtWire) and at.pin == "out" else "W"
        wire = owned.leads.get((track, column, side))
        if wire is not None:
            return data, ("wire", wire)
    if glyph.kind in NAME_KINDS or entry.layer == "numbers":
        line = at.line if isinstance(at, AtLead) else 0
        return data, _named(grid, owned, *cells_of(glyph)[line], entry.layer != "numbers")
    return data, ("glyph", str(index))


def _named(grid: Grid, owned: Owners, track: int, column: int, wire: bool = True) -> Owner:
    """Return what the name in a cell belongs to: the wire that it draws, or its point.

    With *wire* False, only the point counts.
    """
    nets = [(track, column, group) for group in groups(grid.cells[track, column])]
    if wire:
        drawn = next((owned.names[net] for net in nets if net in owned.names), None)
        if drawn is not None:
            return ("wire", drawn)
    point = _point(grid, owned, track, column)
    return None if point is None else ("point", point)


def _point(grid: Grid, owned: Owners, track: int, column: int) -> NodeId | None:
    """Return the point of the first net of a cell that is on one, or None."""
    nets = [(track, column, group) for group in groups(grid.cells[track, column])]
    return next((owned.points[net] for net in nets if net in owned.points), None)


def _stub_owners(grid: Grid) -> dict[int, Owner]:
    """Return what each stub of *grid* sits in: the wire to one of its pins, or its point."""
    found: dict[int, Owner] = {}
    for index, stub in enumerate(grid.stubs):
        if stub.wire is not None:
            found[index] = ("wire", stub.wire)
        elif stub.to.point is not None:
            found[index] = ("point", stub.to.point)
    return found


def _grouped(grid: Grid, built: BuiltProject, pieces: list[tuple[Owner, Item]]) -> list[Item]:
    """Return the points, with their wires, then the parts, terminals and cores, then the rest."""
    point_of = {w.id: w.point for w in built.wires}
    cables = {cable.tag for cable in built.cables}
    strips = {strip.tag for strip in built.strips}
    wires: dict[NodeId | None, dict[WireId | None, list[Item]]] = {}
    glyphs: dict[tuple[str, str, str], list[Item]] = {}
    loose: list[Item] = []
    for owner, item in pieces:
        match owner:
            case ("wire", wire):
                wires.setdefault(point_of[wire], {}).setdefault(wire, []).append(item)
            case ("point", point):
                wires.setdefault(point, {}).setdefault(None, []).append(item)
            case ("glyph", index):
                glyph = grid.glyphs[int(index)]
                key = _part_key(grid, glyph, strips, cables)
                if key is None:
                    loose.append(item)
                else:
                    glyphs.setdefault(key, []).append(item)
            case _:
                loose.append(item)
    found: list[Item] = []
    for point, held in wires.items():
        items: list[Item] = [
            Group(("wire",), tuple(shapes), (("wire", str(wire)),))
            for wire, shapes in held.items()
            if wire is not None
        ]
        items += held.get(None, [])
        # A bar can be on no point when two banks repeat a marking (`BuiltWire.point`).
        text = "" if point is None else str(point)
        found.append(Group(("point",), tuple(items), (("point", text),)))
    for (kind, tag, name), items in glyphs.items():
        owner = "cable" if kind == "core" else "device"
        found.append(Group((kind,), tuple(items), ((owner, tag), (kind, name))))
    return found + loose


def _part_key(
    grid: Grid, glyph: Glyph, strips: set[str], cables: set[str]
) -> tuple[str, str, str] | None:
    """Return the kind, the tag and the name of the part, terminal or core that *glyph* draws."""
    tag = glyph.device
    if tag is None:
        return None
    # A core of a pre-made cable has the cable's class, under the tag that it prints.
    cable = tag in cables or glyph.cable is not None
    if tag in strips or cable:
        # The build gives each terminal or core of a row its own part, such as
        # each of TB[1, 2, 3], so the glyph of one draws one line. The capsule
        # of a cable draws a core on each line, and its group names each core that a row
        # wires. A spare core has no port.
        assert glyph.lines == 1 or cable, f"{tag} draws {glyph.lines} terminals as one glyph"
        names = []
        for track, column in cells_of(glyph)[: glyph.lines - len(glyph.spares)]:
            port = grid.cells[track, column].w
            names.append(str(port.pin) if port is not None and port.pin is not None else tag)
        return ("core" if cable else "terminal", tag, " ".join(names) or tag)
    if glyph.part is None:
        return ("part", tag, tag)
    # The box of a span draws several parts, and its group names each.
    names = [tag + p if p.startswith("[") else f"{tag}.{p}" for p in glyph.parts or (glyph.part,)]
    return ("part", tag, " ".join(names))


def cell(placed: Placed, track: int, column: int) -> list[Shape]:
    """Return the shapes of the cell at (*track*, *column*)."""
    found = placed.grid.cells[track, column]
    if found.token == "crossing":
        across, along = _hop(placed, track, column)
        return across + along
    if found.glyph is None:
        return _wire(placed, track, column, found)
    shapes = [shape for _, lead in _leads(placed, track, column) for shape in lead]
    if (found.line or 0) == 0:
        shapes += placed.glyphs[found.glyph].shapes
    return shapes


def _leads(placed: Placed, track: int, column: int) -> list[tuple[Side, list[Shape]]]:
    """Return the line from each side of a glyph's cell that `lead_sides` gives to its pin, by side."""
    found = placed.grid.cells[track, column]
    assert found.glyph is not None
    glyph = placed.grid.glyphs[found.glyph]
    sym = placed.glyphs[found.glyph]
    line = found.line or 0
    leads: list[tuple[Side, list[Shape]]] = []
    for side in SIDES:
        if side not in lead_sides(glyph, found):
            continue
        name = "in" if glyph.kind in NAME_KINDS or side != "E" else "out"
        pin = sym.pin(name, line)
        if pin is None:
            continue
        start, end = placed.side(track, column, side), (pin.x, pin.y)
        lead: list[Shape] = []
        if start != end:
            drawn = Line(*start, *end, "line")
            if pin.bare and len(found.sides) == 1 and glyph.joins is None:
                # The one line into a pin with no ink ends free, and stops short of it.
                drawn = drawn.stopped(placed.style.free_end)
            elif side not in found.sides:
                # The line past a core that joins nothing on this side ends free at the edge of
                # the cell (`lead_sides`).
                drawn = Line(*end, *start, "line").stopped(placed.style.free_end)
            lead.append(drawn)
        leads.append((side, lead))
    return leads


def _line(a: tuple[float, float], b: tuple[float, float]) -> list[Shape]:
    """Return the line from *a* to *b*, or nothing when the two are one place."""
    return [] if a == b else [Line(*a, *b, "line")]


def _wire(placed: Placed, track: int, column: int, found: Cell) -> list[Shape]:
    shapes = [line for _, arm in placed.arms(track, column) for line in _line(*arm)]
    if len(found.sides) > 2 and not found.slant:
        shapes.append(Circle(*placed.middle(track, column), placed.style.dot, "line", fill=True))
    return shapes


def _hop(placed: Placed, track: int, column: int) -> tuple[list[Shape], list[Shape]]:
    """Return a crossing: the line across the row, which runs straight, and the line along the row.

    The line along the row arcs over the other when the style's crossing
    is "hop", and runs straight when it is "plain".
    """
    st = placed.style
    x, y = placed.middle(track, column)
    north, south = placed.side(track, column, "N"), placed.side(track, column, "S")
    west, east = placed.side(track, column, "W"), placed.side(track, column, "E")
    across: list[Shape] = [Line(*north, *south, "line")]
    along: list[Shape] = []
    if st.crossing == "plain":
        return across, [Line(*west, *east, "line")]
    dx, dy = placed.flow.xy(st.hop, 0.0)
    start = placed.flow.turn(180)
    along += _line(west, (x - dx, y - dy))
    along.append(Arc(x, y, st.hop, start, start + 180, "line"))
    along += _line((x + dx, y + dy), east)
    return across, along
