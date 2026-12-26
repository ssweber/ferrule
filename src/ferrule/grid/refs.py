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
  of several outputs names the arrow of each (`Glyph.outlets`).
- At the name at an arrow of a page cut, one entry that names the arrow
  at the other end of its line, on the other page.
- At the name of a rail that stands for a supply output of a device drawn
  as a block, one entry that names the output's terminal on one figure:
  the one on the same page, or else the first that draws it.
- At an arrow to a device that no row draws, one entry that names the
  pin on the figure of the device.
- At the name of an earth pin where a ground row ends, such as "MTR1:PE",
  one entry that names the symbol of the device.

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
from collections.abc import Container, Iterable, Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Literal

from ferrule import fonts, xref
from ferrule.built import BuiltProject
from ferrule.coils import Coils, Moved
from ferrule.grid.cells import CUT_KINDS, Glyph, Grid, cells_of, parts_of
from ferrule.grid.layers import AtList, AtSlot, Entry, layers
from ferrule.grid.symbol import marks_figure
from ferrule.ids import PinId
from ferrule.style import STYLE, Style

# The kinds of glyph that draw a part of a device.
PART_KINDS = frozenset({"part", "end", "source", "window"})


@dataclass(frozen=True)
class Room:
    """What the sheets of one project leave room for under their parts and after their names.

    `moves` says which part of each device moves which others. `named`
    holds, for each part, whether each place where a row names it is NC.
    `ends` holds the arrow of each name of a point that goes on to another
    sheet or comes from one. `blocks` holds the tag of each device drawn
    as a block, and `outputs` each pin of a supply output of such a
    device, such as PWS1:+. `widest` is the widest reference to any
    place on a page of the project. `drawn_on` holds each page whose rows
    drew each pin of a block in any earlier cut, by the pin's id, such as
    PLC1:X1. It can hold a page whose rows no longer draw that pin.
    `coils` says which contacts each coil moves.
    `contacts` holds how many times the rows draw each contact that a coil
    moves. It leaves out a free contact, and one that they draw nowhere.
    `drawn` holds the tag of each device that a row draws a part of.
    """

    moves: xref.Moves
    named: Mapping[xref.Key, tuple[bool, ...]]
    ends: tuple[xref.End, ...]
    blocks: frozenset[str]
    outputs: frozenset[PinId]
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

    `glyph` is the index of the glyph that prints the entry. `kind` says
    what the entry names:

    - "part": line `line` of the references under the glyph's part
      (`xref.Moves.refs`).
    - "figure": the figure of the glyph's device on each page whose rows
      draw a part of the glyph, at the place of the part's first pin.
    - "arrow": each arrow at the other end of the point of the glyph,
      which is an arrow of a point or of a page cut. For an output
      (`Glyph.outlets`), it is the arrow or each place at the other end.
    - "output": the terminal of `pin` on the figure of its device on the
      page of the glyph, or else on the first figure that draws it. The pin
      is a supply output, or the pin that an arrow names.
    - "contact": each place where a row draws `contact`.
    - "pin": the first symbol of the glyph's device that has an earth pin,
      or else its first symbol.
    """

    glyph: int
    kind: Literal["part", "figure", "arrow", "output", "contact", "pin"]
    line: int = 0
    pin: PinId | None = None
    contact: Moved | None = None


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
        for index, glyph in enumerate(grid.glyphs):
            if glyph.kind in PART_KINDS and glyph.device is not None:
                for _, part in parts_of(glyph):
                    if part is not None:
                        named.setdefault((glyph.device, part), []).append(glyph.nc)
            found = end(grid, index)
            if found is not None and found.pair is None:
                ends.append(found)
    blocks = [device for device in built.devices if device.drawn_as == "block"]
    outputs = frozenset(
        PinId(device.tag, pin)
        for device in blocks
        for part in device.parts
        if part.role == "Source"
        for pin in part.pins
    )
    return Room(
        xref.Moves(built),
        {key: tuple(sorted(found)) for key, found in named.items()},
        tuple(ends),
        frozenset(device.tag for device in blocks),
        outputs,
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

    An arrow that a line runs into from the left or from above is where
    its point leaves the page. Any other arrow is where the point comes
    in. An arrow of a page cut names its cut by the two pages and by its
    line through the cut. So it matches only the arrow at the other end
    of that line, on the other page, even when its point crosses the cut
    on several lines. A name or a symbol of an output of another sheet is
    where the output comes in (`Glyph.outlets`).
    """
    glyph = grid.glyphs[index]
    if glyph.kind != "arrow" and glyph.kind not in CUT_KINDS and not glyph.outlets:
        return None
    if arrow_to(grid, glyph) is not None:
        return None
    cells = [grid.cells[at] for at in cells_of(glyph)]
    points = frozenset(p.point for cell in cells for p in cell.ports if p.point is not None)
    if glyph.outlets:
        side = "to" if glyph.kind == "arrow" else "from"
        return xref.End(side, points, spot, outlets=frozenset(glyph.outlets))
    if glyph.kind in CUT_KINDS:
        # The pages on the two sides of a cut keep the tracks or the columns across it in
        # line. So the line of an arrow has one number on both pages: its column when the
        # cut runs across the page, and its track when the cut runs down it.
        down = bool({side for cell in cells for side in cell.sides} & {"N", "S"})
        line = f"column {glyph.column}" if down else f"track {glyph.track}"
        if glyph.kind == "onward":
            return xref.End("to", points, spot, f"{grid.label}>{glyph.page} {line}")
        return xref.End("from", points, spot, f"{glyph.page}>{grid.label} {line}")
    sides = {side for cell in cells for side in cell.sides}
    return xref.End("to" if sides <= {"W", "N"} else "from", points, spot)


def arrow_to(grid: Grid, glyph: Glyph) -> PinId | None:
    """Return the pin of a device that no row draws, when *glyph* is an arrow to it, or None."""
    if glyph.kind != "arrow":
        return None
    names = (name for port in grid.cells[cells_of(glyph)[0]].ports for name in port.names)
    return next((name for name in names if isinstance(name, PinId)), None)


def output(grid: Grid, glyph: Glyph, room: Room) -> PinId | None:
    """Return the pin on a figure that the name *glyph* stands for, or None.

    That is the supply output of a block device at the name of a rail, and
    the pin of a device that no row draws at an arrow (`arrow_to`).
    """
    if glyph.kind == "arrow":
        return arrow_to(grid, glyph)
    if glyph.kind != "rail":
        return None
    names = [name for at in cells_of(glyph) for port in grid.cells[at].ports for name in port.names]
    names += [glyph.output] if glyph.output is not None else []
    return next((name for name in names if isinstance(name, PinId) and name in room.outputs), None)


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
    for index, glyph in enumerate(grid.glyphs):
        at = AtSlot(index, "refs")
        own = end(grid, index)
        if own is not None:
            count = 1 if own.pair is not None else xref.expected(own, room.ends)
            if count:
                found.append((refs_at(at, xref.stand_in(count, wide, style)), Cite(index, "arrow")))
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
        if own is not None:
            continue
        pin = output(grid, glyph, room)
        if pin is not None:
            found.append((Entry("references", at, one), Cite(index, "output", pin=pin)))
        elif glyph.kind == "pin" and glyph.joins is None and glyph.device in room.drawn:
            found.append((Entry("references", at, wide), Cite(index, "pin")))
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
