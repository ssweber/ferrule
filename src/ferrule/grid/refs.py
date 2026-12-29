"""The references layer of a page: which glyph prints a cross-reference, and what the reference names.

`ferrule.xref` says what each reference reads. This module says where the
grid prints one. Each is an entry of the layer "references". The first is
an entry on a contact list (`AtList`), and the others are on slot "refs" of
a glyph:

- On the contact list of a coil, one entry for each contact that the coil
  moves (`ferrule.coils`). It names each place where a row draws the
  contact, and it has no text for a free contact. The coil prints no
  entry under it for a part that it moves. With `Style.contact_images`
  "off", no coil has a list, and a coil prints what any other part prints.
- Under a part that moves other parts, such as the poles of an overload,
  one entry for each place where a row names a part that it moves. Under a
  part that another part moves, such as a contact, one entry for each
  place where a row names the part that moves it.
- Under the window of a sensor, one entry for each place where a row names
  an output of the sensor, and under an output one for each place where a
  row passes through the window.
- Under a part of a device drawn as a block that moves no part in use and
  that no part moves, one entry with the mark of a figure. It names the
  figure of the device on each page whose rows draw this part, at the place
  of the part's first pin. So a coil whose contacts are all free has one. A
  span names the pages of each of its parts.
- At the name at an arrow to or from another sheet, one entry that names
  each arrow at the other end of the point.
- At the arrow from an output, such as X1 of a transformer, one entry that
  names each place where another sheet draws a name or a symbol of the
  output. At each of those places, one entry that names the arrow. A symbol
  of several outputs names the arrow of each. It is the same for any other pin
  that only another sheet draws (`Glyph.cites`).
- A sheet can take several pages. A text for a pin on another page of its own
  sheet names the arrow of the pin in the same way (`Grid.crossed`). A text on
  the page of the arrow has no reference, unless no other page has a text for
  the arrow.
- At the name at an arrow of a page cut, one entry that names the arrow
  at the other end of its line, on the other page.
- At each text at the end of a line that stands for a pin of a device drawn
  as a block, such as "PWS1 / 24vdc" or "PS1 - / 6", one entry that names the
  pin's terminal on one figure: the one on the same page, or else the first
  that draws it. The text can be the name of a rail, the name where a return
  ends, an arrow to a device that no row draws, or the name at the end of a
  short line that a `.pin()` asks for. `line_ends()` finds these texts, and
  each of them gets its reference from there.
- At the name of an earth pin where a ground row ends, such as "MTR1:PE",
  one entry that names the symbol of the device.

The references of the name at the end of a short line stand under the name.
Slot "refs" of a name stands under the name, or over the name when the
name stands over its line (`ferrule.symbols.name_mark`). Beside its line,
the references of an arrow and of each end of a page cut stand beside the
name (`ferrule.grid.symbol.NAME_MARKS`).

A reference names a place on a page, and a page has its places only when
it is placed. So `references()` returns each entry with a stand-in for
its text, which is as wide as the widest text that the entry can print,
and with a `Cite` that says what the entry names. The placement leaves
room for the stand-in. `ferrule.grid.page` then reads the places of every
page and gives each entry its text, so no place on a page depends on the
text of a reference.

`Room` holds what the count of the entries needs from the whole project:
which part moves which, where the rows name each part, and the arrows of
every sheet. `room()` reads it from the grids of the sheets before any
sheet is cut into pages. A cut moves no glyph from its sheet, so the
count holds for the pages. On how many pages the rows draw one part of a
block is known only once the pages are cut. So `Room.drawn_on` holds every
page that any earlier cut gave the rows of each pin, and
`ferrule.grid.page` cuts again while a reference names more pages
than that. A page that no longer has such a row stays in
the set, so the room is an upper bound, and a list can print in
fewer lines than it holds.

A list of several references can take several lines (`refs_at`). The
placement breaks it where its room ends, and it sizes that room for no
more than `ferrule.fonts.narrowest()`. So the width that a list takes from
the rows of a page has a limit, whatever the number of pages.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Container, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Literal

from ferrule import fonts, xref
from ferrule.built import BuiltProject
from ferrule.coils import Coils, Moved
from ferrule.grid.cells import CUT_KINDS, Glyph, Grid, cells_of, goes_out, parts_of
from ferrule.grid.layers import AtList, AtSlot, Entry, layers
from ferrule.grid.symbol import marks_figure
from ferrule.ids import NodeId, PinId
from ferrule.style import STYLE, Style

# The kinds of glyph that draw a part of a device.
PART_KINDS = frozenset({"part", "end", "source", "window"})
# The kinds of glyph whose text stands for the other end of a line. The text of a page cut
# does too, and `end()` finds those.
LINE_END_KINDS = frozenset({"rail", "point", "arrow", "return"})


@dataclass(frozen=True)
class Room:
    """What the sheets of one project leave room for under their parts and after their names.

    `moves` says which part of each device moves which others. `named`
    holds, for each part, whether each place where a row names it is NC.
    `ends` holds the arrow of each name of a point that goes on to another
    sheet or comes from one. `blocks` holds the tag of each device drawn
    as a block, and `figured` each pin of such a device, such as PWS1:+.
    `widest` is the widest reference to any place on a page of the project.
    `drawn_on` holds each page whose rows drew each pin of a block in any
    earlier cut, by the pin's id, such as PLC1:X1. It can hold a page whose
    rows no longer draw that pin.
    `coils` says which contacts each coil moves.
    `contacts` holds how many times the rows draw each contact that a coil
    moves. It leaves out a free contact, and one that they draw nowhere.
    `drawn` holds the tag of each device that a row draws a part of.
    """

    moves: xref.Moves
    named: Mapping[xref.Key, tuple[bool, ...]]
    ends: tuple[xref.End, ...]
    blocks: frozenset[str]
    figured: frozenset[PinId]
    widest: str
    coils: Coils
    contacts: Mapping[Moved, int]
    drawn_on: Mapping[PinId, frozenset[str]] = field(default_factory=dict)
    drawn: frozenset[str] = frozenset()

    def on_pages(self, parts: Iterable[Sequence[PinId]]) -> int:
        """Return on how many pages the rows draw one of *parts*, at least 1. Each part is its pins."""
        return max(1, len(frozenset().union(*(pages_with(self.drawn_on, pins) for pins in parts))))


def pages_with(drawn_on: Mapping[PinId, frozenset[str]], pins: Sequence[PinId]) -> frozenset[str]:
    """Return the pages whose rows draw every pin of *pins*, the pins of one part."""
    return frozenset.intersection(*(drawn_on.get(pin, frozenset()) for pin in pins))


def part_pins(grid: Grid, glyph: Glyph, blocks: Container[str]) -> list[list[PinId]]:
    """Return the pins of each part that *glyph* draws, for the devices in *blocks*.

    A span draws several parts, such as X1 to X4 of a PLC. A page that draws
    one of them has a place that the reader of the span looks for. A part
    without a pin of such a device is left out.
    """
    cells = cells_of(glyph)
    starts = [line for line, _ in parts_of(glyph)]
    found = [
        [
            port.pin
            for cell in cells[start:stop]
            for port in grid.cells[cell].ports
            if isinstance(port.pin, PinId) and port.pin.tag in blocks
        ]
        for start, stop in zip(starts, [*starts[1:], len(cells)], strict=True)
    ]
    return [pins for pins in found if pins]


@dataclass(frozen=True)
class Cite:
    """What one entry of the references layer names.

    `glyph` is the index of the glyph that prints the entry. `stub` is the
    index in `Grid.stubs` of the stub that the entry stands at the end of, or
    None. `kind` says what the entry names:

    - "part": line `line` of the references under the glyph's part
      (`xref.Moves.refs`).
    - "figure": the figure of the glyph's device on each page whose rows
      draw a part of the glyph, at the place of the part's first pin.
    - "arrow": each arrow at the other end of the point of the glyph,
      which is an arrow of a pin or of a page cut.
    - "terminal": the terminal of each of `pins` on the figure of its device
      on the page of the glyph, or else on the first figure that draws it.
    - "contact": each place where a row draws `contact`.
    - "pin": the first symbol of the glyph's device that has an earth pin,
      or else its first symbol.
    """

    glyph: int
    kind: Literal["part", "figure", "arrow", "terminal", "contact", "pin"]
    line: int = 0
    pins: tuple[PinId, ...] = ()
    contact: Moved | None = None
    stub: int | None = None

    @property
    def at(self) -> AtSlot:
        """The slot of the entry, when the entry is on no contact list."""
        return AtSlot(self.glyph, "refs" if self.stub is None else "rail")


@dataclass(frozen=True)
class LineEnd:
    """A text of a page at the end of a line, which stands for the place where the line goes on.

    `glyph` is the index of the glyph that prints the text. `stub` is the index
    of the stub under that glyph when the text stands at the end of it, and
    None otherwise. `figured` holds the pins of block devices that the text
    stands for, one for each device.
    """

    glyph: int
    stub: int | None
    figured: tuple[PinId, ...]


def room(
    built: BuiltProject,
    grids: Sequence[Grid],
    labels: Iterable[str],
    style: Style = STYLE,
    drawn_on: Mapping[PinId, frozenset[str]] | None = None,
) -> Room:
    """Return the room for references that *grids*, the grid of each sheet of *built*, need.

    *labels* holds the number of each page as it prints, such as "4.1".
    *drawn_on* holds each page whose rows drew each pin of a block in an
    earlier cut, by the pin's id. Without it, each reference to a figure
    gets room for one figure.
    """
    named: dict[xref.Key, list[bool]] = {}
    ends: list[xref.End] = []
    coils = Coils(built)
    contacts = Counter(
        contact
        for grid in grids
        for glyph in grid.glyphs
        for contact in contacts_of(grid, glyph, coils)
    )
    for grid in grids:
        for glyph in grid.glyphs:
            if glyph.kind in PART_KINDS and glyph.device is not None:
                for _, part in parts_of(glyph):
                    if part is not None:
                        named.setdefault((glyph.device, part), []).append(glyph.nc)
        ends += [found for _, _, found in arrow_ends(grid) if found.pair is None]
    return Room(
        xref.Moves(built),
        {key: tuple(sorted(found)) for key, found in named.items()},
        tuple(ends),
        frozenset(device.tag for device in built.devices if device.drawn_as == "block"),
        figured_pins(built),
        xref.widest_text(labels, style),
        coils,
        contacts,
        dict(drawn_on or {}),
        frozenset(
            glyph.device
            for grid in grids
            for glyph in grid.glyphs
            if glyph.kind in PART_KINDS and glyph.device is not None
        ),
    )


def contacts_of(grid: Grid, glyph: Glyph, coils: Coils) -> dict[Moved, int]:
    """Return each contact of *coils* that *glyph* draws, with the first line that draws it.

    The poles of one symbol are one place, so each of them has line 0. Only
    a span draws a part on each line. A free contact is left out, because a
    list gives it no reference.
    """
    if glyph.kind not in PART_KINDS or glyph.device is None:
        return {}
    found: dict[Moved, int] = {}
    for line, at in enumerate(cells_of(glyph)):
        part = glyph.parts[line] if glyph.parts else glyph.part
        pins = {port.pin for port in grid.cells[at].ports if port.pin is not None}
        for contact in coils.drawn(glyph.device, part, glyph.nc, pins):
            if not contact.free:
                found.setdefault(contact, line if glyph.parts else 0)
    return found


def end(grid: Grid, index: int, spot: xref.Spot | None = None) -> xref.End | None:
    """Return the arrow end that glyph *index* of *grid* is, at *spot*, or None for any other glyph.

    An arrow that a line runs into is where the line leaves the page
    (`ferrule.grid.cells.goes_out`). Any other glyph with `Glyph.cites` is where
    the line comes in. The two ends share a pin. An arrow of a page cut names
    its cut by the two pages and by its line through the cut. So it matches only
    the arrow at the other end of that line, on the other page, even when its
    point crosses the cut on several lines.
    """
    glyph = grid.glyphs[index]
    if glyph.kind in CUT_KINDS:
        cells = [grid.cells[at] for at in cells_of(glyph)]
        points = frozenset(p.point for cell in cells for p in cell.ports if p.point is not None)
        # The pages on the two sides of a cut keep the tracks or the columns across it in
        # line. So the line of an arrow has one number on both pages: its column when the
        # cut runs across the page, and its track when the cut runs down it.
        down = bool({side for cell in cells for side in cell.sides} & {"N", "S"})
        line = f"column {glyph.column}" if down else f"track {glyph.track}"
        if glyph.kind == "onward":
            return xref.End("to", points, spot, f"{grid.label}>{glyph.page} {line}")
        return xref.End("from", points, spot, f"{glyph.page}>{grid.label} {line}")
    if not glyph.cites:
        return None
    # The ports of an `as` name list no pin. The arrow of a pin lists the pin.
    ports = [port for at in cells_of(glyph) if at in grid.cells for port in grid.cells[at].ports]
    given = glyph.kind in ("point", "arrow") and not any(port.names for port in ports)
    side = "to" if goes_out(grid, glyph) else "from"
    return xref.End(side, frozenset(glyph.cites), spot, name=glyph.text if given else None)


def arrow_ends(grid: Grid) -> Iterator[tuple[int, int | None, xref.End]]:
    """Yield the arrow end of each glyph and each stub of *grid* that is one, with the two indices.

    The index of the stub is None for the end of a glyph.
    """
    for index in range(len(grid.glyphs)):
        if (found := end(grid, index)) is not None:
            yield index, None, found
    for k, stub in enumerate(grid.stubs):
        if stub.cites:
            yield stub.glyph, k, xref.End("from", frozenset(stub.cites))


def figured_pins(built: BuiltProject) -> frozenset[PinId]:
    """Return each pin of each device of *built* that is drawn as a block, such as PWS1:+."""
    return frozenset(
        PinId(device.tag, pin)
        for device in built.devices
        if device.drawn_as == "block"
        for pin in device.points
    )


def line_ends(grid: Grid, figured: Container[NodeId]) -> Iterator[LineEnd]:
    """Yield each text of *grid* at the end of a line that stands for a pin of *figured*.

    Every such text gets a reference, whatever draws it. So this function
    alone decides which texts of a page do.
    """
    texts: list[tuple[int, int | None, Sequence[NodeId]]] = []
    for index, glyph in enumerate(grid.glyphs):
        if glyph.kind in LINE_END_KINDS:
            ports = [port for at in cells_of(glyph) for port in grid.cells[at].ports]
            names = [name for port in ports for name in port.names]
            names += [glyph.output] if glyph.output is not None else []
            texts.append((index, None, names))
    texts += [
        (stub.glyph, k, stub.to.names) for k, stub in enumerate(grid.stubs) if stub.name == "return"
    ]
    for index, stub, names in texts:
        first: dict[str, PinId] = {}
        for name in names:
            if isinstance(name, PinId) and name in figured:
                first.setdefault(name.tag, name)
        if first:
            yield LineEnd(index, stub, tuple(first.values()))


def refs_at(at: AtSlot | AtList, text: str) -> Entry:
    """Return the entry of the references *text* at *at*. A list of several may take several lines."""
    return Entry("references", at, text, wrap=len(fonts.references(text)) > 1)


def figure_ref(index: int, glyph: Glyph, text: str, style: Style) -> Entry:
    """Return the entry of the reference *text* from part *glyph*, at *index*, to the figures of its device.

    The reference has the mark of a figure before it, unless `marks_figure`
    says that the part has none.
    """
    mark = "figure" if marks_figure(glyph, style) else None
    return replace(refs_at(AtSlot(index, "refs"), text), mark=mark)


def references(grid: Grid, room: Room, style: Style = STYLE) -> list[tuple[Entry, Cite]]:
    """Return each entry of the references layer of *grid*, with a stand-in for its text, and what it names."""
    wide = room.widest
    # A reference can read "(not drawn)", which can be wider than the widest reference.
    one = xref.stand_in(1, wide, style)
    found: list[tuple[Entry, Cite]] = []
    for index, stub, own in arrow_ends(grid):
        count = 1 if own.pair is not None else xref.expected(own, room.ends)
        if count:
            cite = Cite(index, "arrow", stub=stub)
            found.append((refs_at(cite.at, xref.stand_in(count, wide, style)), cite))
    for index, glyph in enumerate(grid.glyphs):
        at = AtSlot(index, "refs")
        if glyph.kind in PART_KINDS and glyph.device is not None:
            lists = _lists(index, glyph, room, style)
            found += lists
            key = (glyph.device, glyph.part or "")
            lines = room.moves.lines(key, room.named) if glyph.part else 0
            used = lines > 0
            listed = [cite.contact for _, cite in lists if cite.contact and cite.line == 0]
            if listed:
                # A list names the places of the contacts, so nothing under the coil does.
                lines, used = 0, not all(contact.free for contact in listed)
            mark = "no" if room.moves.marked(key) else None
            # Each part that a sheet draws is on a page, so its reference names a place.
            text = one if room.moves.undrawn(key, room.named) else wide
            for line in range(lines):
                found.append((Entry("references", at, text, mark=mark), Cite(index, "part", line)))
            if not used and glyph.device in room.blocks:
                count = room.on_pages(part_pins(grid, glyph, room.blocks))
                text = xref.stand_in(count, wide, style)
                found.append((figure_ref(index, glyph, text, style), Cite(index, "figure")))
            continue
        if glyph.kind == "pin" and glyph.joins is None and glyph.device in room.drawn:
            found.append((Entry("references", at, wide), Cite(index, "pin")))
    for each in line_ends(grid, room.figured):
        cite = Cite(each.glyph, "terminal", pins=each.figured, stub=each.stub)
        text = xref.stand_in(len(each.figured), wide, style)
        found.append((refs_at(cite.at, text), cite))
    return found


def _lists(index: int, glyph: Glyph, room: Room, style: Style) -> list[tuple[Entry, Cite]]:
    """Return an entry for each contact that a coil of *glyph* moves, with a stand-in for its references.

    `Cite.line` is the line of the glyph that draws the coil. A free contact
    has no text. Any other contact has room for a reference to each place
    where the rows draw it. If they draw it nowhere, as with a contact that
    `.pin()` wires, it reads "(not drawn)".
    """
    if style.contact_images == "off" or glyph.device is None:
        return []
    found: list[tuple[Entry, Cite]] = []
    for line, part in parts_of(glyph):
        for contact in room.coils.listed(glyph.device, part):
            places = room.contacts.get(contact, 0)
            text = " ".join([room.widest] * places)
            if not places and not contact.free:
                text = xref.NOT_DRAWN
            entry = replace(refs_at(AtList(index, line), text), contact=contact)
            found.append((entry, Cite(index, "contact", line, contact=contact)))
    return found


def entries(
    grid: Grid, built: BuiltProject, room: Room, style: Style = STYLE
) -> tuple[tuple[Entry, ...], dict[int, Cite]]:
    """Return every layer entry of *grid* for a page of a package, and what each reference names.

    The entries are those of `ferrule.grid.layers.layers` with the
    references of this module in place of its own. The second value holds
    the `Cite` of each reference, by the index of its entry.
    """
    base = [entry for entry in layers(grid, built, style) if entry.layer != "references"]
    found = references(grid, room, style)
    cites = {len(base) + k: cite for k, (_, cite) in enumerate(found)}
    return (*base, *(entry for entry, _ in found)), cites
