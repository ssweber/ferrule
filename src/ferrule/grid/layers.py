"""The layers of a ladder page: what each glyph of a grid prints, as entries on named anchors.

A page is its grid and its layers. The grid says what connects. A layer is
a list of entries (`Entry`). An entry states a text, or a mark, and the anchor that
it hangs on. It states no place. `ferrule.grid.place` finds each anchor
after it has sized the grid, so one list serves a level page and an
upright one.

The anchors:

- `AtSlot`: a named text slot of a glyph's symbol, such as "tag" or the
  name of pin "in" of line 0. `ferrule.symbols` states the slots.
- `AtPort`: a pin of a glyph's symbol, such as "earth".
- `AtLead`: the stretch of line into one line of a glyph.
- `AtWire`: the slash across the wire at a pin of a glyph's symbol.
- `AtCell`: the middle of a cell.
- `AtRoom`: the band between a track and the next track.
- `AtList`: the contact list of a coil, past the last column.
- `AtComment`: the place of a row's comment, in the column or the band of
  the comments of the page.
- `AtBox`: the box around the symbols of one location.

The layers:

- "labels": the tag, the rating, the description and the color of a part, the
  positions of a selector switch, and the words of a name.
- "pins": the name of each pin, the PLC address of each channel of a
  card, and the strip and the screw of a terminal. Terminals of one strip
  that stand side by side can print the strip once, at the first
  of them (`_run_tags`).
- "numbers": the wire number of the line into a glyph.
- "marks": a slash across a wire with the words of `BuiltWire.mark` beside
  it, such as the color "ORG" or the size "14 AWG". Only a wire whose
  drawing states an exception has them (`marked`).
- "references": the cross-references under a part and after a name, and
  each line of a contact list.
  `layers()` returns only the page that an arrow of a page cut goes on
  to. `ferrule.grid.refs` lists every reference of a page, because a
  reference names a place on a page of the whole package.
- "stubs": the stub from an earth pin to an earth mark or from a Return
  pin to the name of its point, with the names of the stub's pins. The
  line from an earth pin to the ground row under its symbol is one too.
- "comments": the text of each `comment()`, on the track of the first
  symbol of its row (`Cell.comments`).
- "links": the mark of a mechanical interlock, a dashed line with an open
  triangle between the poles of two devices (`Glyph.interlocked`,
  `ferrule.grid.links`). It hangs on a cell of each.
- "locations": the box around each run of devices that are in one location
  outside the panel, and the name of the location (`ferrule.grid.locations`).

`layers(grid, built, style)` returns the entries that the glyphs and the
stubs of a grid print. It reads the style for the symbol set and for
`Style.labels.terminals`. A part prints no tag, description, rating or screw when
its symbol in that set has no slot for it.
"""

from __future__ import annotations

from dataclasses import dataclass, replace
from typing import Literal

from ferrule import symbols
from ferrule.built import BuiltDevice, BuiltProject
from ferrule.coils import Moved
from ferrule.grid.cells import (
    NAME_KINDS,
    Glyph,
    Grid,
    cells_of,
    close_tracks,
    fixed_tracks,
    parts_of,
)
from ferrule.grid.locations import areas
from ferrule.grid.screws import Screws, dashed
from ferrule.grid.symbol import NAME_MARKS, symbol
from ferrule.ids import BankId, PinId, RailId, WireId
from ferrule.style import Style
from ferrule.under import Under

Layer = Literal[
    "labels",
    "pins",
    "numbers",
    "marks",
    "references",
    "stubs",
    "comments",
    "links",
    "locations",
]
RefMark = Literal["no", "nc", "figure"]


@dataclass(frozen=True)
class AtSlot:
    """Slot *name* of the symbol of glyph *glyph*.

    A "pin" slot is the one of pin *pin* on line *line*, and an "address"
    slot is the one of line *line*. A "position" slot is the one of the
    position that *line* counts.
    """

    glyph: int
    name: symbols.SlotName
    pin: symbols.PinName | None = None
    line: int = 0

    def names(self, slot: symbols.Slot) -> bool:
        """Say whether *slot* of the glyph's symbol is the slot that this anchor names."""
        if slot.name != self.name:
            return False
        if self.name not in ("pin", "address", "position"):
            return True
        return (slot.pin, slot.line) == (self.pin, self.line)


@dataclass(frozen=True)
class AtPort:
    """Pin *pin* of line *line* of the symbol of glyph *glyph*, where a line meets the symbol."""

    glyph: int
    pin: symbols.StubName
    line: int = 0


@dataclass(frozen=True)
class AtLead:
    """The stretch of line into line *line* of glyph *glyph*, from the start of its column."""

    glyph: int
    line: int = 0


@dataclass(frozen=True)
class AtWire:
    """The slash across the wire at pin *pin* of line *line* of the symbol of glyph *glyph*.

    Pin "in" has the line into the glyph and pin "out" the line out of
    it. The pins "earth" and "return" have a stub.
    """

    glyph: int
    pin: symbols.PinName
    line: int = 0


@dataclass(frozen=True)
class AtCell:
    """The middle of the cell at (*track*, *column*)."""

    track: int
    column: int


@dataclass(frozen=True)
class AtRoom:
    """The band between track *track* and the next track."""

    track: int


@dataclass(frozen=True)
class AtComment:
    """The place of the comments of track *track*, with the other comments of the page (`Style.comments`)."""

    track: int


@dataclass(frozen=True)
class AtList:
    """The contact list of the coil on line *line* of glyph *glyph*, past the last column of the grid."""

    glyph: int
    line: int = 0


@dataclass(frozen=True)
class AtBox:
    """The box around the symbols of the glyphs *glyphs*, which holds no other symbol."""

    glyphs: tuple[int, ...]


OnGlyph = AtSlot | AtPort | AtLead | AtWire
Anchor = OnGlyph | AtCell | AtRoom | AtComment | AtList | AtBox


@dataclass(frozen=True)
class Entry:
    """One thing that a layer puts on the page, at anchor `at`.

    `text` is one text. Placement breaks it into lines when `wrap` is
    True and the text is too long for its place. Two entries at one slot
    print one under the other, in the order of the list.

    `mark` is the small symbol before a reference: a contact that is
    normally open ("no") or closed ("nc"), or the box of a figure. `stub`
    is the index in `Grid.stubs` of the stub that an entry of layer "stubs"
    draws at a port, or that an entry of layer "marks" stands on. `to` is
    the second anchor of a link. On an entry of layer "stubs", it is the
    line of the ground row that the stub runs to (`Glyph.joins`).

    `apart` is True for the strip of a terminal that prints on a line of
    its own over the screw, in a style that prints the two as one text.

    `contact` is the contact of a line of a contact list, on an entry at
    `AtList`. The line prints the pins and the picture of the contact, and
    `text` is its references. The entries at one list are its lines, in
    order.
    """

    layer: Layer
    at: Anchor
    text: str = ""
    wrap: bool = False
    mark: RefMark | None = None
    stub: int | None = None
    to: Anchor | None = None
    apart: bool = False
    contact: Moved | None = None


def line_of(grid: Grid, at: Anchor) -> int | None:
    """Return the line of its glyph that the text at *at* names, or None for a text of the whole glyph.

    That is a wire number, the mark of a wire on a line, the name of a
    pin on a line, the PLC address of a line or the marking of a core.
    The marking of a terminal names its line, and so do the name of a
    point on one line and its references. So do the references from a symbol
    of one line to its output (`Glyph.cites`).
    """
    if not isinstance(at, OnGlyph) or grid.glyphs[at.glyph].across:
        return None
    if isinstance(at, AtLead) or (isinstance(at, AtWire) and at.pin in ("in", "out")):
        return at.line
    if not isinstance(at, AtSlot):
        return None
    glyph = grid.glyphs[at.glyph]
    if at.name in ("pin", "address") and at.pin not in ("earth", "return"):
        return at.line
    own = at.name in ("strip", "screw") or (at.name == "refs" and glyph.cites)
    whole = glyph.lines == 1 and (glyph.kind in NAME_KINDS or own)
    return 0 if whole else None


def layers(grid: Grid, built: BuiltProject, style: Style) -> tuple[Entry, ...]:
    """Return the entries of the labels, pins, numbers, stubs, marks, comments, links and locations of *grid*."""
    under = Under(built, style)
    screws = Screws(built)
    earths = sum(rail.earth for rail in built.rails)
    tags = _run_tags(grid, screws, style)
    found: list[Entry] = []
    for index, glyph in enumerate(grid.glyphs):
        cells = [grid.cells[at] for at in cells_of(glyph)]
        if glyph.kind in NAME_KINDS:
            # A line into a name has its number over it. A name of one line prints the
            # number after its words too, such as "CALL_HEAT 15", when no line runs into
            # it or its kind is `numbered`.
            into = ["W" in cell.sides for cell in cells]
            alone = len(cells) == 1 and (NAME_MARKS[glyph.kind].numbered or not into[0])
            number = cells[0].number if alone else None
            screw = _socket_screw(glyph, built)
            name = glyph.text if screw is None else str(screw)
            text = " ".join(t for t in (name, number) if t)
            if glyph.joins is not None:
                # The line runs up to the earth pin of a symbol, and the name of the pin stands there.
                pin = glyph.pins[0][0] if screw is None else screw.pin
                found.append(Entry("stubs", AtPort(glyph.joins, "earth"), to=AtLead(index)))
                found.append(Entry("pins", AtSlot(glyph.joins, "pin", "earth"), pin or ""))
            elif glyph.kind != "ground" or earths > 1:
                # An earth mark needs the name of its rail only when there are several rails.
                found.append(Entry("labels", AtSlot(index, "rail"), text))
            if glyph.page is not None:
                # The arrow and the name of a page cut print the page of the other end.
                found.append(Entry("references", AtSlot(index, "refs"), glyph.page))
        else:
            into = [True] * len(cells)
            entries = _part(index, glyph, under, screws, style)
            if index in tags:
                entries = [_tagged(entry, tags[index]) for entry in entries]
            found += [entry for entry in entries if entry is not None]
        for line, cell in enumerate(cells):
            if cell.number and into[line]:
                found.append(Entry("numbers", AtLead(index, line), cell.number))
    found += _stubs(grid, built, screws, style)
    words = {wire.id: " ".join(wire.mark) for wire in built.wires}
    stubs = {(stub.glyph, stub.name): index for index, stub in enumerate(grid.stubs)}
    found += [
        Entry("marks", at, words[wires[0]], stub=stubs.get((at.glyph, at.pin)))
        for at, wires in marked(grid, built).items()
    ]
    found += [
        Entry("comments", AtComment(track), text, wrap=True)
        for (track, _), cell in sorted(grid.cells.items(), key=lambda each: each[0])
        for text in cell.comments
        if text.strip()
    ]
    found += [
        Entry("links", AtCell(*cells_of(glyph)[-1]), to=AtCell(*cells_of(grid.glyphs[other])[0]))
        for glyph in grid.glyphs
        for other in glyph.interlocked
    ]
    found += [Entry("locations", AtBox(area.glyphs), area.location) for area in areas(grid, built)]
    return tuple(found)


def marked(grid: Grid, built: BuiltProject) -> dict[AtWire, tuple[WireId, ...]]:
    """Return each place on *grid* that prints the mark of a wire (`BuiltWire.mark`), with its wires.

    Each line into a glyph has the mark of the wires that it draws. A line
    out of a part has the mark too when it draws a wire that no line into a
    glyph of this page draws. Two examples are the wire that joins two
    branches of an `Or`, and a wire whose far end is on another page. So one
    wire can have several marks: at both ends between two branches, and on
    each page that draws a piece of it. A stub has the mark of the wires that
    it draws. When wires with different marks share a line, no mark there
    would be true of them all, so the line has none.
    """
    marks = {wire.id: wire.mark for wire in built.wires if wire.mark}
    if not marks:
        return {}
    found: dict[AtWire, tuple[WireId, ...]] = {}

    def add(at: AtWire, wires: tuple[WireId, ...]) -> None:
        if len({marks.get(wire) for wire in wires}) == 1 and wires[0] in marks:
            found[at] = wires

    sides: tuple[tuple[Literal["W", "E"], symbols.PinName], ...] = (("W", "in"), ("E", "out"))
    for side, pin in sides:
        done = {wire for wires in found.values() for wire in wires}
        for index, glyph in enumerate(grid.glyphs):
            if glyph.across or (side == "E" and glyph.kind in NAME_KINDS):
                continue
            for line, at in enumerate(cells_of(glyph)):
                link = grid.link(at, side)
                if link is not None and not done.issuperset(link.wires):
                    add(AtWire(index, pin, line), link.wires)
    for stub in grid.stubs:
        pins = {port.pin for port in stub.pins}
        # The stub draws the wires from its pins to the point that it ends at.
        wires = tuple(
            wire.id
            for wire in built.wires
            if wire.point == stub.to.point
            and not pins.isdisjoint((wire.start, wire.end, *(wire.drawn or ())))
        )
        add(AtWire(stub.glyph, stub.name), wires)
    return found


def _run_tags(grid: Grid, screws: Screws, style: Style) -> dict[int, bool]:
    """Return each terminal that shares its strip's name with others, and whether it prints that name.

    There are two kinds of run:

    - The free pins of a ZIPLink cable: the tracks that stand close under
      each other, with the track over them (`close_tracks`).
      Every module terminal in such a run is in the result.
    - The terminals on the lines of one row, in one column
      (`fixed_tracks`). They share the name only in a
      style that prints the strip and the screw as two texts. Only the
      terminals after the first are in the result, because the first
      prints as any terminal does.

    The first terminal of a run prints the name, and so does a terminal of
    another strip than the one before it. Each other terminal prints only
    its marking. A page cut starts a run, so the name stands on each page
    of the run.
    """
    close = close_tracks(grid)
    on = {
        glyph.track: index
        for index, glyph in enumerate(grid.glyphs)
        if glyph.kind == "derived" and glyph.symbol == "terminal"
    }
    found: dict[int, bool] = {}
    last: str | None = None
    for t in range(len(close)):
        if not close[t]:
            last = None
            if t + 1 == len(close) or not close[t + 1]:
                continue
        if t in on:
            tag = grid.glyphs[on[t]].device
            found[on[t]] = tag != last
            last = tag
    if style.labels.terminals != "split":
        return found
    fixed = fixed_tracks(grid)
    lines = {
        (glyph.track, glyph.column): (index, glyph.device)
        for index, glyph in enumerate(grid.glyphs)
        if glyph.kind in ("terminal", "derived", "end")
        and glyph.symbol == "terminal"
        and not _whole_bank(glyph, screws)
    }
    for (track, column), (index, strip) in lines.items():
        _, before = lines.get((track - 1, column), (None, None))
        if fixed[track] and strip is not None and strip == before:
            found[index] = False
    return found


def _whole_bank(glyph: Glyph, screws: Screws) -> bool:
    """Say whether the terminal *glyph* names a whole bank of its strip, such as TB:P."""
    return glyph.device is not None and screws.bank(BankId(glyph.device, _screw(glyph)))


def _screw(glyph: Glyph) -> str:
    """Return the marking of the terminal or the core *glyph*, with the color of a core that has one."""
    colors = dict(glyph.colors)
    return ", ".join(
        " ".join((w, *([colors[w]] if w in colors else []))) for w, _ in glyph.pins if w
    )


def _socket_screw(glyph: Glyph, built: BuiltProject) -> PinId | None:
    """Return the socket's screw that *glyph* prints for its one pin, or None when it prints the pin itself."""
    if glyph.device is None or len(glyph.pins) != 1:
        return None
    return built.on_screws.get(PinId(glyph.device, glyph.pins[0][0] or ""))


def _tagged(entry: Entry, tag: bool) -> Entry | None:
    """Return *entry* of a terminal of `_run_tags`, or None when it is a name that does not print.

    The terminal prints its strip on a line of its own when *tag* is True
    and leaves it out otherwise.
    """
    if not isinstance(entry.at, AtSlot) or entry.at.name != "strip":
        return entry
    return replace(entry, apart=True) if tag else None


def _part(index: int, glyph: Glyph, under: Under, screws: Screws, style: Style) -> list[Entry]:
    """Return what a part, a terminal or a core prints, in the slots that its symbol has.

    Each text goes in one slot. A tag, a description, a rating or a screw
    whose slot the symbol leaves out does not print (`_OPTIONAL`). A text
    of any other slot that the symbol lacks raises `LookupError` when the
    page places it. A symbol with a slot for a screw, such as a terminal,
    prints its strip and its screw. A full bank prints its text alone
    where the strip goes, "TB:P", as the wire list writes it.
    A symbol with a slot in the middle of each line, such as a
    box, prints its tag and the name of its pins as one text in its slot
    "port", such as "HMI1:+", when its pins have one name. It prints one
    name in the middle of a line whose two pins have one name. A PLC card
    prints its tag, the name of each terminal and the PLC address of each
    channel. Any other symbol prints its tag, the name of each pin and the
    description, after the rating when its entry is `rated`. The color of a
    lamp follows when its entry is `colored`, and then the
    notes on its spare leads (`Glyph.notes`). A contact of a selector switch
    prints the positions that close it before all of these, and the word of
    each position by the lever. A pin on a connector prints as
    `Style.labels.leads` says, and a lead that meets a molded plug prints
    its number and its color. A box of a device that has a figure prints no
    description, because the figure prints it.
    """
    assert glyph.symbol is not None
    sym = symbol(glyph, style)
    found: list[Entry] = []
    described = sym.names != "inside" or not under.has_figure(glyph.device)
    description = glyph.description if described else None
    if sym.names == "cable":
        return _capsule(index, glyph)
    if sym.slot("screw") is not None:
        if _whole_bank(glyph, screws):
            found.append(Entry("pins", AtSlot(index, "strip"), glyph.text))
        else:
            strip, marking = glyph.device or glyph.text, _screw(glyph)
            if (screw := _socket_screw(glyph, under.built)) is not None:
                strip, marking = screw.tag, screw.pin
            found.append(Entry("pins", AtSlot(index, "strip"), strip))
            found.append(Entry("pins", AtSlot(index, "screw"), marking))
        return _held(sym, found)
    middle = any(slot.name == "pin" and slot.pin is None for slot in sym.slots)
    pins = _leads(glyph, under, style)
    named = {name for line in pins for name in line if name}
    # A relay of a module prints the name that `relays=` gives it.
    tag = under.tag_of(glyph.device, glyph.part, glyph.text)
    if middle and len(named) == 1:
        found.append(Entry("labels", AtSlot(index, "port"), f"{tag}:{named.pop()}"))
        if description:
            found.append(Entry("labels", AtSlot(index, "description"), description, wrap=True))
        found += [Entry("labels", AtSlot(index, "description"), note) for note in glyph.notes]
        return _held(sym, found)
    found.append(Entry("labels", AtSlot(index, "tag"), tag))
    for line, (first, last) in enumerate(pins):
        if first is None:
            # The line of a span under a pin that a line above draws names only its own pin.
            if last is not None:
                found.append(Entry("pins", AtSlot(index, "pin", "out", line), last))
            continue
        if middle and last in (None, first):
            found.append(Entry("pins", AtSlot(index, "pin", None, line), first))
            continue
        # A thermocouple that starts a row has only pin "out" on each line.
        end: symbols.PinName = "out" if sym.pin("in", line) is None else "in"
        found.append(Entry("pins", AtSlot(index, "pin", end, line), first))
        # A card has a terminal at each end that has a pin, and each terminal has its name.
        if last is not None and (last != first or sym.names == "card"):
            found.append(Entry("pins", AtSlot(index, "pin", "out", line), last))
    if sym.names == "card" and glyph.device is not None:
        for line, part in parts_of(glyph):
            if address := under.address_of(glyph.device, part):
                found.append(Entry("pins", AtSlot(index, "address", None, line), address))
        return _held(sym, found)
    if glyph.device is not None:
        if (turn := under.turn_of(glyph.device, glyph.part)) is not None:
            found += [
                Entry("labels", AtSlot(index, "position", None, line), mark)
                for line, mark in enumerate(turn.marks)
            ]
            if turn.springs:
                found.append(Entry("labels", AtSlot(index, "spring"), turn.spring_words()))
            text = " ".join(turn.closing)
            found.append(Entry("labels", AtSlot(index, "description"), text))
        rating = under.rating_of(glyph.device, glyph.part, glyph.symbol)
        if rating:
            found.append(Entry("labels", AtSlot(index, "description"), rating))
        if description:
            found.append(Entry("labels", AtSlot(index, "description"), description, wrap=True))
        color = under.color_of(glyph.device, glyph.part, glyph.symbol)
        if color:
            found.append(Entry("labels", AtSlot(index, "description"), color, wrap=True))
    found += [Entry("labels", AtSlot(index, "description"), note) for note in glyph.notes]
    return _held(sym, found)


def _capsule(index: int, glyph: Glyph) -> list[Entry]:
    """Return what the capsule of a cable prints.

    The tag, the description and the notes on the spare cores
    (`Glyph.notes`) stand over the capsule. Each core prints
    its marking, and its color when the cable states one, inside the
    capsule. A spare prints "spare" at the end of its stub too.
    """
    found = [Entry("labels", AtSlot(index, "cable"), glyph.text)]
    if glyph.description:
        found.append(Entry("labels", AtSlot(index, "description"), glyph.description))
    found += [Entry("labels", AtSlot(index, "description"), note) for note in glyph.notes]
    cores = glyph.lines - len(glyph.spares)
    for line, words in enumerate(glyph.printed):
        if words:
            found.append(Entry("pins", AtSlot(index, "pin", None, line), " ".join(words)))
    for line in range(cores, glyph.lines):
        found.append(Entry("pins", AtSlot(index, "pin", "spare", line), "spare"))
    return found


_OPTIONAL: frozenset[symbols.SlotName] = frozenset(
    {"tag", "spring", "position", "port", "description", "screw"}
)
"""The slots that a symbol may leave out by design.

Without them it prints no tag, no description and no rating, no position,
or no screw. A symbol that lacks a slot of another name, such as the name of a
pin, does not match its glyph. Placing that text raises `LookupError`.
"""


def _leads(glyph: Glyph, under: Under, style: Style) -> tuple[tuple[str | None, str | None], ...]:
    """Return the pin names of *glyph*, with each pin on a connector printed as `Style.labels.leads` says.

    "color" leaves the names as they are, such as "BK". "pin" prints the
    connector's pin number, "4", and "both" prints "4 BK".
    """
    device = None if glyph.device is None else under.devices.get(glyph.device)
    return tuple(
        (_lead(first, device, under.built, style), _lead(last, device, under.built, style))
        for first, last in glyph.pins
    )


def _lead(
    name: str | None, device: BuiltDevice | None, built: BuiltProject, style: Style
) -> str | None:
    """Return how pin *name* of *device* prints, as `Style.labels.leads` says for a pin on a connector.

    A pin on a cordset prints as the lead that it sits on (`BuiltCords.lead`).
    The name of a lead at the end of an extension is its number, and
    "both" prints it once. A pin in a socket whose screws have other
    numbers prints the number of the screw (`BuiltProject.screw`).
    """
    if name is not None and device is not None:
        pin = PinId(device.tag, name)
        name = built.on_screws.get(pin, pin).pin
    setting = style.labels.leads
    number = None if name is None or device is None else device.numbers.get(name)
    if device is not None and name in device.cords:
        name = device.cords[name].lead or name
    if number is None or setting == "color":
        return name
    return number if setting == "pin" or number == name else f"{number} {name}"


def _held(sym: symbols.Symbol, found: list[Entry]) -> list[Entry]:
    """Return *found* without each entry whose slot *sym* leaves out by design (`_OPTIONAL`)."""
    return [
        entry
        for entry in found
        if not isinstance(entry.at, AtSlot)
        or entry.at.name not in _OPTIONAL
        or any(entry.at.names(slot) for slot in sym.slots)
    ]


def _stubs(grid: Grid, built: BuiltProject, screws: Screws, style: Style) -> list[Entry]:
    """Return the entries of each stub: the stub at its port, the names of its pins, and its name.

    A return stub ends at the name of its point, with each screw that its
    wires land on before it, such as "TB-2 / 0V". An earth stub ends at an
    earth mark. The mark has the name of its rail beside it only when the
    project has several earth rails. When the stub ends at a pin, such as
    VFD1:PE, the mark always has the name of the pin. A pin on a connector prints as
    `Style.labels.leads` says.
    """
    devices = {d.tag: d for d in built.devices}
    points = {p.id: p.name for p in built.points}
    earths = [rail.name for rail in built.rails if rail.earth]
    found: list[Entry] = []
    for index, stub in enumerate(grid.stubs):
        found.append(Entry("stubs", AtPort(stub.glyph, stub.name), stub=index))
        pins = ", ".join(
            _lead(p.pin.pin, devices.get(p.pin.tag), built, style) or p.pin.pin
            for p in stub.pins
            if isinstance(p.pin, PinId)
        )
        found.append(Entry("pins", AtSlot(stub.glyph, "pin", stub.name), pins))
        if stub.name == "earth":
            rail = all(isinstance(name, RailId) for name in stub.to.names)
            text = "" if rail and len(earths) < 2 else ", ".join(map(dashed, stub.to.names))
        else:
            lands = ", ".join(screws.text(s) or str(s) for s in stub.to.names)
            point = stub.to.point
            name = "" if point is None else points.get(point) or str(built.screw(point))
            text = f"{lands} / {name}" if lands and name else lands or name
        if text:
            found.append(Entry("stubs", AtSlot(stub.glyph, "rail"), text))
    return found
