"""Place the figure of each device drawn as a block, and of each device that no row draws.

A figure is a small drawing of the device: its body, and every terminal on
the face that the type's side lists give it. A type with no side lists has
every terminal on its west face, in the order of the module. Each terminal
with a point has a stub that ends at the point's name, or at an earth mark.
In a project with several earth rails, the mark has the name of its rail
beside it.
The stub of a device that no row draws ends at the pin that it goes to,
such as "LS1-14 / 1" (`ferrule.grid.boxed`). So does the stub of an output that
a `.pin()` grounds, as in "PE" or "TB1-1 / PE".
The rows of the ladder stay as they are. A figure only refers to them, and
they refer to it.

A device splits at the `Group`s of its type. Each group is a piece, and the
terminals in no group are one more piece. These rules say which pages draw
each piece:

- Each page whose rows draw one of its terminals draws it.
- A sheet whose `show=` lists the group draws it too. A sheet whose
  `show=` lists the device draws every piece that no `show=` lists by its
  group. When no page of that sheet draws the piece by the first rule, the
  sheet's first page draws it.
- A piece that neither rule places goes on the first page, in the order
  of the package, that draws another piece of the device.
- When no page has a figure of a device, the first page that names one of its
  outputs by number, such as "PS1 / 1", draws one. So does the first page
  with an arrow to one of its pins, such as "R3-A1".
- Any other device with no placed piece has no figure.

The rows draw the mark of a wire (`BuiltWire.mark`). A wire that only a
`.pin()` asks for is on no row, so its mark stands on the stub of its
terminal, on each figure that draws the terminal.

The pieces of one device on one page make one figure. So a device can have
a figure on several pages, and a piece can be on several of them. All five
published packages that ferrule was compared with, and that use one device
on several pages, draw a figure of it on each. The
figures of a page stand in a column at the top of the right edge,
right-aligned. A figure that would reach the title band starts another
column to the left.

This module reads which pins the rows of each page draw. It reads no
position of a row, so `ferrule.grid.page` can place the figures before the
rows and keep the rows clear of them. `ferrule.grid.page` fills in each
zone afterwards.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, replace
from itertools import combinations, groupby, product
from typing import TYPE_CHECKING

from ferrule import fonts, symbols, xref
from ferrule.board import Board, Line, crossings
from ferrule.built import BuiltDevice, BuiltProject, BuiltWire
from ferrule.ids import PinId, WireId
from ferrule.labels import ON_FIGURES
from ferrule.scene import Anchor, Arc, Box, Circle, Font, Group, Item, Rect, Shape, Text, struck
from ferrule.scene import Line as Stroke
from ferrule.style import STYLE, Style

if TYPE_CHECKING:
    from ferrule.ids import NodeId
    from ferrule.project import Side

SPARE = xref.SPARE
# The width that a note gets past its widest line, in points. Without it, a rounding error could
# break that line.
_SLACK = 0.01
REST = "rest: "

# The way out of the body through each face, as (dx, dy).
_OUT: dict[Side, tuple[int, int]] = {
    "west": (-1, 0),
    "east": (1, 0),
    "north": (0, -1),
    "south": (0, 1),
}


@dataclass(frozen=True)
class TextPlace:
    """A text of a figure, with its baseline at y and its `anchor` at x."""

    text: str
    role: Font
    x: float
    y: float
    anchor: Anchor = "start"

    def box(self, style: Style = STYLE) -> Box:
        """Return the box of the text."""
        return fonts.text_box(self.x, self.y, self.text, self.role, self.anchor, style)


@dataclass(frozen=True)
class TerminalPlace:
    """One terminal of a figure.

    `pin` is the pin's name on the device, such as "X1". The terminal's
    circle is centered on (x, y), inside the face `side`. `point` is the id
    of the pin's point, or None for a pin on no point, which has no stub.
    `earth` is True when the stub ends at an earth mark. `zone` is the place
    of the reference to a row that draws the pin, or None for a pin that
    no row names. That row is the first on the figure's own page that
    draws the pin, or else the first in the package. Its
    text is empty until `ferrule.grid.page` fills it in. `mark` is the text
    of the mark on the stub, or "". The stubs of one face are `longer` than
    `Style.figure_stub` by the room that the marks of the face take.
    """

    pin: str
    side: Side
    x: float
    y: float
    point: NodeId | None
    earth: bool = False
    zone: TextPlace | None = None
    mark: str = ""
    longer: float = 0.0

    def face(self, style: Style = STYLE) -> tuple[float, float]:
        """Return the place on the face that the terminal is behind."""
        dx, dy = _OUT[self.side]
        return self.x + dx * style.figure_terminal, self.y + dy * style.figure_terminal

    def end(self, style: Style = STYLE) -> tuple[float, float]:
        """Return the far end of the terminal's stub."""
        dx, dy = _OUT[self.side]
        x, y = self.face(style)
        long = style.figure_stub + self.longer
        return x + dx * long, y + dy * long

    def marking(self, style: Style = STYLE) -> tuple[Stroke, Text] | None:
        """Return the slash and the text of the mark, or None with no mark.

        They stand past `Style.figure_stub`, so a jumper that crosses the
        stub is clear of them.
        """
        if not self.mark:
            return None
        dx, dy = _OUT[self.side]
        x, y = self.face(style)
        half = style.sizes.core_slash_half
        # The text starts at the slash and reads to the right, on each side of the body.
        room = self.longer - style.pin_gap - half if dx < 0 else half
        if dy:
            room = self.longer / 2
        out = style.figure_stub + room
        return ON_FIGURES.mark(x + dx * out, y + dy * out, self.mark, style, stub=dy != 0)


@dataclass(frozen=True)
class JumperPlace:
    """A supplied jumper that is fitted, as one straight link outside a face.

    The link runs between the two `ends`. It has a dot at each of `dots`,
    on the stub of each terminal that it joins, and a hop at each of
    `hops`, where it crosses a stub that it does not join. `point` is the
    id of the point that the build has the joined pins on.
    """

    ends: tuple[tuple[float, float], tuple[float, float]]
    dots: tuple[tuple[float, float], ...]
    hops: tuple[tuple[float, float], ...]
    point: NodeId | None


@dataclass(frozen=True)
class RestRun:
    """A run of terminals, in the order of the module, that a figure leaves out.

    One other figure of the device draws all of them. The same figure is the
    first one in the package to draw each of them.
    """

    first: str
    last: str


@dataclass(frozen=True)
class FigurePlace:
    """The figure of one device on one page.

    `box` is the body. `texts` are the tag, the description with the part
    number, each terminal's name inside the body, and the point's name or
    "spare" outside it. `rest` lists the runs of terminals that other
    figures of the device draw. `note` is the place of the line that names
    them, or None for a figure of the whole device. Its text is empty
    until `ferrule.grid.page` fills it in, and `noted()` breaks the text into
    lines no wider than `note_width`. `ink` holds everything that the
    figure prints, with the room for each zone.
    """

    device: str
    box: Box
    terminals: tuple[TerminalPlace, ...]
    texts: tuple[TextPlace, ...]
    jumpers: tuple[JumperPlace, ...] = ()
    rest: tuple[RestRun, ...] = ()
    note: TextPlace | None = None
    note_width: float = 0.0
    ink: Box = Box(0, 0, 0, 0)

    def terminal(self, pin: str) -> TerminalPlace | None:
        """Return the terminal of *pin*, or None when the figure does not draw it."""
        return next((t for t in self.terminals if t.pin == pin), None)

    def noted(self, style: Style = STYLE) -> tuple[TextPlace, ...]:
        """Return each line of the note, at its place."""
        if self.note is None or not self.note.text:
            return ()
        step = style.types["xref"].size + style.text_gap
        lines = fonts.wrapped(self.note.text, "xref", self.note_width, style)
        return tuple(
            replace(self.note, text=line, y=self.note.y + k * step) for k, line in enumerate(lines)
        )


def blocks(built: BuiltProject) -> dict[str, BuiltDevice]:
    """Return each device of *built* that is drawn as a block, by its tag."""
    return {d.tag: d for d in built.devices if d.drawn_as == "block"}


def block_pin(devices: Mapping[str, BuiltDevice], pin: NodeId) -> tuple[str, str] | None:
    """Return the tag and the name of *pin* when it is a pin of a block of *devices*, else None.

    *devices* holds each device drawn as a block, by its tag (`blocks()`).
    """
    match pin:
        case PinId(tag, name) if tag in devices and name in devices[tag].points:
            return tag, name
        case _:
            return None


def pin_marks(built: BuiltProject) -> dict[PinId, tuple[str, tuple[WireId, ...]]]:
    """Return the mark that a figure prints on the stub of each pin, and the wires that have it.

    Those are the wires on the point of the pin that no row draws
    (`BuiltWire.sheets`). The stub ends at the name of that point, so a wire
    that bonds the pin to earth is not one of them. A pin whose wires have
    different marks is left out.
    """
    if not any(wire.mark for wire in built.wires):
        return {}
    points = {PinId(d.tag, pin): point for d in built.devices for pin, point in d.points.items()}
    held: dict[PinId, list[BuiltWire]] = {}
    for wire in built.wires:
        for pin in {wire.start, wire.end, *(wire.drawn or ())}:
            if isinstance(pin, PinId) and points.get(pin) == wire.point and not wire.sheets:
                held.setdefault(pin, []).append(wire)
    return {
        pin: (" ".join(wires[0].mark), tuple(wire.id for wire in wires))
        for pin, wires in held.items()
        if wires[0].mark and len({wire.mark for wire in wires}) == 1
    }


def pieces(built: BuiltProject) -> dict[str, dict[str, str]]:
    """Return the piece of each terminal of each block, by the device's tag and the pin.

    A piece is the name of a `Group` of the type, or "" for a terminal in
    no group. A pin that two groups name goes with the first.
    """
    found: dict[str, dict[str, str]] = {}
    for device in blocks(built).values():
        pins = {part.name: part.pins for part in device.parts}
        owner: dict[str, str] = {}
        for group in built.groups:
            if group.device != device.tag:
                continue
            for part in group.parts:
                for pin in pins.get(part, ()):
                    owner.setdefault(pin, group.name)
            for pin in group.common_pins:
                owner.setdefault(pin, group.name)
        found[device.tag] = {pin: owner.get(pin, "") for pin in device.points}
    return found


def assign(
    built: BuiltProject,
    pages: Sequence[tuple[str, int]],
    drawn: Mapping[str, Sequence[NodeId]],
) -> dict[str, dict[str, list[str]]]:
    """Return the terminals of each figure of each page, by the page's label and the device's tag.

    *pages* holds the label and the sheet number of each page, in the order
    of the package. *drawn* holds the ids of the pins that the rows of each
    page draw, in the order of the rows. The devices of a page are in the
    order that its rows first draw them, then in the order of `show=`, and
    then in the order of `built.devices`. A figure's terminals are in the
    order of the module.
    """
    devices = blocks(built)
    piece_of = pieces(built)
    sheet_of = dict(pages)
    # The pieces that the rows of each page draw, in the order of the rows.
    used: dict[str, list[tuple[str, str]]] = {}
    for label, _ in pages:
        seen: dict[tuple[str, str], None] = {}
        for pin_id in drawn.get(label, ()):
            if (found := block_pin(devices, pin_id)) is not None:
                tag, pin = found
                seen.setdefault((tag, piece_of[tag][pin]))
        used[label] = list(seen)
    first_page = {number: label for label, number in reversed(pages)}

    # The sheet whose show= lists each group, and the sheet whose show= lists each device.
    shown_group: dict[tuple[str, str], int] = {}
    shown_device: dict[str, int] = {}
    order: dict[int, list[str]] = {}
    groups = {(g.device, g.name) for g in built.groups}
    for sheet in built.sheets:
        if sheet.number not in first_page:
            continue
        for item in sheet.show:
            if item in piece_of:
                shown_device.setdefault(item, sheet.number)
                order.setdefault(sheet.number, []).append(item)
                continue
            tag, _, group = item.rpartition(".")
            if (tag, group) in groups and tag in piece_of:
                shown_group.setdefault((tag, group), sheet.number)
                order.setdefault(sheet.number, []).append(tag)

    rank = {label: k for k, (label, _) in enumerate(pages)}
    # The pages that draw each piece: each page whose rows draw one of its terminals, and the
    # first page of the sheet whose show= lists it, when no page of that sheet draws it.
    placed: dict[tuple[str, str], set[str]] = {}
    for label, _ in pages:
        for key in used[label]:
            placed.setdefault(key, set()).add(label)
    for tag, owners in piece_of.items():
        names = list(dict.fromkeys(owners.values()))
        for name in names:
            key = (tag, name)
            number = shown_group.get(key, shown_device.get(tag))
            on = placed.setdefault(key, set())
            if number is not None and not any(sheet_of[label] == number for label in on):
                on.add(first_page[number])
        # A piece that neither rule places goes with the device's first figure.
        drawn_on = [label for name in names for label in placed[tag, name]]
        if drawn_on:
            home = min(drawn_on, key=rank.__getitem__)
            for name in names:
                placed[tag, name] = placed[tag, name] or {home}

    out: dict[str, dict[str, list[str]]] = {}
    for label, number in pages:
        tags = [tag for tag, _ in used[label]]
        tags += order.get(number, []) if first_page[number] == label else []
        tags += [tag for (tag, _), on in placed.items() if label in on]
        for tag in dict.fromkeys(tags):
            pins = [pin for pin, name in piece_of[tag].items() if label in placed[tag, name]]
            if pins:
                out.setdefault(label, {})[tag] = pins
    return out


def _with_numbers(
    built: BuiltProject,
    pages: Sequence[tuple[str, int]],
    drawn: Mapping[str, Sequence[NodeId]],
    numbered: Mapping[str, Sequence[NodeId]],
) -> dict[str, dict[str, list[str]]]:
    """Return the figures of `assign()`, with one for each device that has none and that a page names.

    Only a figure says which output has the number of a name such as
    "PS1 / 1". So the first page with such a name gets the figure of PS1. The
    first page with an arrow such as "R3-A1" gets the figure of R3.
    """
    assigned = assign(built, pages, drawn)
    devices = blocks(built)
    have = {tag for figures in assigned.values() for tag in figures}
    asked = {label: list(pins) for label, pins in drawn.items()}
    for label, _ in pages:
        found = {pin: block_pin(devices, pin) for pin in numbered[label]}
        new = {pin: at[0] for pin, at in found.items() if at is not None and at[0] not in have}
        asked[label] += new
        have |= set(new.values())
    return assign(built, pages, asked) if asked != drawn else assigned


def place(
    built: BuiltProject,
    pages: Sequence[tuple[str, int]],
    drawn: Mapping[str, Sequence[NodeId]],
    numbered: Mapping[str, Sequence[NodeId]],
    goes: Mapping[NodeId, str],
    ends: Collection[NodeId],
    widest: str,
    origin: tuple[float, float],
    style: Style = STYLE,
) -> dict[str, tuple[FigurePlace, ...]]:
    """Return the figures of each page of *pages*, by the page's label.

    *drawn* holds the ids of the pins that the rows of each page draw, and
    *numbered* those of the outputs that its names give by a number.
    *ends* holds each pin that a text at the end of a line stands for, such as
    "R3-A1" or "PS1 - / 6" (`ferrule.grid.refs.line_ends`). The stub of each pin
    that a row draws, or that such a text stands for, has a reference to that
    place.
    *widest* is the widest reference to a page. Every zone gets the width of
    that reference, so no place depends on a reference's text. *origin* is a
    place on the grid of the page: the x of the left rail and the y of the
    top rail. The top left corner of each body stands a whole number of
    grid units from it, so every line and every terminal of a figure is on
    the grid of the rows. A figure moves left and down
    onto the grid, by less than one unit each way.
    """
    st = style
    devices = blocks(built)
    named = {*ends, *(pin for pins in drawn.values() for pin in pins)}
    inner = st.margin + st.zone_band
    top = inner + st.figure_top
    bottom = st.page_height - inner - st.title_height - st.row_clear
    edge = st.page_width - inner - st.figure_edge
    assigned = _with_numbers(built, pages, drawn, numbered)
    marks = {pin: text for pin, (text, _) in pin_marks(built).items()}
    # The first page with a figure that draws each terminal of each device.
    firsts: dict[str, dict[str, str]] = {}
    for label, figures in assigned.items():
        for tag, pins in figures.items():
            for pin in pins:
                firsts.setdefault(tag, {}).setdefault(pin, label)
    out: dict[str, tuple[FigurePlace, ...]] = {}
    for label, figures in assigned.items():
        right, y = edge, top
        left = right
        placed: list[FigurePlace] = []
        for tag, pins in figures.items():
            figure = _figure(built, devices[tag], pins, firsts[tag], named, goes, marks, widest, st)
            ink = figure.ink
            dy = origin[1] + _grid(y - ink.y - origin[1], st)
            if placed and y > top and dy + ink.y + ink.h > bottom:
                right, y = left - st.figure_gap, top
                dy = origin[1] + _grid(y - ink.y - origin[1], st)
            dx = origin[0] + _down(right - (ink.x + ink.w) - origin[0], st)
            moved = _shift(figure, dx, dy, st)
            placed.append(moved)
            left = min(left, moved.ink.x)
            y = moved.ink.y + moved.ink.h + st.figure_gap
        out[label] = tuple(placed)
    return out


def width(figures: Iterable[FigurePlace], style: Style = STYLE) -> float:
    """Return how far the rows of a page stay left of where they end without *figures*.

    It is the width of the columns of figures, from the inner frame to
    their left side, and `figure_gap` more. With no figure it is 0.
    """
    lefts = [figure.ink.x for figure in figures]
    if not lefts:
        return 0.0
    inner = style.page_width - style.margin - style.zone_band
    return inner - min(lefts) + style.figure_gap


def spot(label: str, terminal: TerminalPlace) -> xref.Spot:
    """Return the place of *terminal* on page *label*, for a reference to it."""
    return xref.Spot(label, terminal.x, terminal.y)


def note_text(runs: Sequence[tuple[RestRun, str]]) -> str:
    """Return the text that names the terminals that other figures draw, each run with its zone.

    It reads "rest: C2..Y6 (4.1-B-12), C3..C4 (5-A-2)". Each of *runs* comes
    with the reference to its first terminal on another figure.
    """
    said = [
        f"{run.first} {zone}" if run.first == run.last else f"{run.first}..{run.last} {zone}"
        for run, zone in runs
    ]
    return REST + ", ".join(said)


def _ascent(role: Font, style: Style) -> float:
    return -fonts.text_box(0, 0, "", role, style=style).y


def _figure(
    built: BuiltProject,
    device: BuiltDevice,
    pins: Sequence[str],
    firsts: Mapping[str, str],
    named: set[NodeId],
    goes: Mapping[NodeId, str],
    marks: Mapping[PinId, str],
    widest: str,
    style: Style,
) -> FigurePlace:
    """Return the figure of *device* with the terminals *pins*, its body's top left corner at (0, 0).

    *firsts* holds the first page with a figure that draws each terminal of
    the device, and *marks* the text of the mark on the stub of a pin
    (`pin_marks`). The note that names the other terminals leaves room for
    one reference for each run (`_rest`).
    """
    st = style
    points = {point.id: point for point in built.points}
    earths = {rail.name for rail in built.rails if rail.earth}
    # The pages print nothing at the pins of a contact set that no row uses.
    contacts = {pin for part in device.parts if part.contact for pin in part.pins}
    spares = set(built.spares) - {PinId(device.tag, pin) for pin in contacts}
    drawn = set(pins)
    sides: dict[Side, list[str]] = {
        side: [pin for pin in listed if pin in drawn] for side, listed in device.sides.items()
    }
    if not device.sides:
        sides = {"west": list(pins)}
    west, east = sides.get("west", []), sides.get("east", [])
    north, south = sides.get("north", []), sides.get("south", [])
    one = xref.stand_in(1, widest, st)
    zone_w = fonts.text_width(one, "xref", st)

    def name_of(pin: str) -> str | None:
        """Return the text at the end of the stub of *pin*, or None for a pin with no name there.

        An earth mark has the name of its rail only when there are several earth rails.
        """
        point = device.points[pin]
        if point is None or (is_earth(pin) and len(earths) < 2):
            return None
        return goes.get(PinId(device.tag, pin)) or points[point].name or str(point)

    def is_earth(pin: str) -> bool:
        point = device.points[pin]
        if point is None or PinId(device.tag, pin) in goes:
            return False
        return any(rail.name in earths for rail in points[point].rails)

    def is_named(pin: str) -> bool:
        return PinId(device.tag, pin) in named

    def label_w(listed: Sequence[str]) -> float:
        return max((fonts.text_width(pin, "pin", st) for pin in listed), default=0.0)

    def beyond(pin: str) -> float:
        """Return how far the name of *pin* stands past the end of its stub, for the earth mark there."""
        return st.earth_extent[0] if is_earth(pin) else 0.0

    def name_w(listed: Sequence[str]) -> float:
        return max(
            (
                beyond(pin) + fonts.text_width(name, "number", st)
                for pin in listed
                if (name := name_of(pin))
            ),
            default=0.0,
        )

    def mark_w(listed: Sequence[str]) -> float:
        return max(
            (
                fonts.text_width(marks[key], "pin", st)
                for pin in listed
                if (key := PinId(device.tag, pin)) in marks
            ),
            default=0.0,
        )

    def longer(listed: Sequence[str], along: bool) -> float:
        """Return how much longer the stubs of a face are for their marks. *along* says that they are level."""
        wide = mark_w(listed)
        if not wide:
            return 0.0
        if along:
            return _grid(2 * st.sizes.core_slash_half + 2 * st.pin_gap + wide, st)
        return _grid(st.types["pin"].size + 2 * st.pin_gap, st)

    def pitch(listed: Sequence[str]) -> float:
        """Return how far apart the terminals of a top or a bottom face are."""
        widths = [label_w(listed), name_w(listed), fonts.text_width(SPARE, "xref", st)]
        if wide := max((fonts.text_width(first_word(pin), "pin", st) for pin in listed), default=0):
            # The mark stands right of its stub, and the room counts on both sides.
            widths.append(2 * (st.sizes.core_slash_rise + st.pin_gap + wide))
        if any(is_named(pin) for pin in listed):
            widths.append(zone_w)
        return max(_grid(max(widths) + 2 * st.line_clear, st), 3 * st.grid)

    def first_word(pin: str) -> str:
        """Return the first word of the mark on the stub of *pin*, or "" with no mark."""
        return marks.get(PinId(device.tag, pin), "").partition(" ")[0]

    def past(pin: str) -> float:
        """Return the room right of the terminal *pin* of a top or a bottom face, past its pitch.

        The pitch has room for the first word of each mark. The other words
        need room at their own terminal only. With the whole mark in the
        pitch, one long mark would push each terminal of the face apart.
        """
        words = marks.get(PinId(device.tag, pin), "")
        more = fonts.text_width(words, "pin", st) - fonts.text_width(first_word(pin), "pin", st)
        return _grid(more, st) if more > 0 else 0.0

    inset = st.figure_label
    across = [inset + label_w(west) + st.grid + label_w(east) + (inset if east else st.grid)]
    across += [
        len(listed) * pitch(listed) + sum(map(past, listed)) for listed in (north, south) if listed
    ]
    body_w = max(_grid(max(across), st), st.figure_body)
    band_top = st.figure_band if north else 0.0
    band_bottom = st.figure_band if south else 0.0
    rows = max(len(west), len(east))
    # The first terminal of a side face is one unit below the top band, and the last one
    # is one unit above the bottom band.
    side_h = (rows - 1) * st.figure_pitch + 2 * st.grid if rows else 0.0
    body_h = band_top + side_h + band_bottom
    box = Box(0.0, 0.0, body_w, body_h)

    terminals: list[TerminalPlace] = []
    texts: list[TextPlace] = []
    inks: list[Box] = [box]
    r = st.figure_terminal
    pin_drop = st.types["pin"].size / 3

    def add(pin: str, side: Side, x: float, y: float, name_room: float, extra: float) -> None:
        """Add the terminal of *pin* with its circle at (x, y), and the texts beside it."""
        dx, dy = _OUT[side]
        point = device.points[pin]
        earth = is_earth(pin)
        terminal = TerminalPlace(
            pin,
            side,
            x,
            y,
            point,
            earth,
            mark=marks.get(PinId(device.tag, pin), "") if point is not None else "",
            longer=extra,
        )
        fx, fy = terminal.face(st)
        ex, ey = terminal.end(st)
        size = st.types["xref"].size
        if dx:
            anchor: Anchor = "end" if dx < 0 else "start"
            inside: Anchor = "start" if dx < 0 else "end"
            texts.append(TextPlace(pin, "pin", fx - dx * st.figure_label, y + pin_drop, inside))
            outside = [(fx, y - st.figure_pitch / 2), (fx, y + st.figure_pitch / 2)]
            if point is None:
                if PinId(device.tag, pin) in spares:
                    spare = TextPlace(SPARE, "xref", fx + dx * (r - 3), y + size / 3, anchor)
                    texts.append(spare)
                    outside.append((spare.x + dx * fonts.text_width(SPARE, "xref", st), y))
            else:
                outside.append((ex, y))
                if earth:
                    reach, half = st.earth_extent
                    outside.append((ex + dx * reach, y - half))
                    outside.append((ex + dx * reach, y + half))
                if name := name_of(pin):
                    at = ex + dx * (beyond(pin) + st.label_gap)
                    texts.append(
                        TextPlace(name, "number", at, y + st.types["number"].size / 3, anchor)
                    )
                    outside.append((ex + dx * (st.label_gap + name_room), y))
                if is_named(pin):
                    at = ex + dx * (st.label_gap + name_room + st.label_gap + st.text_gap)
                    terminal = replace(
                        terminal, zone=TextPlace("", "xref", at, y + size / 3, anchor)
                    )
                    outside.append((at + dx * zone_w, y - size))
                    outside.append((at + dx * zone_w, y + size / 2))
        else:
            # The name of the terminal stands inside the body, past the circle.
            inner_y = y - dy * (st.sizes.terminal_radius + st.pin_gap)
            base = inner_y + (_ascent("pin", st) if dy < 0 else 0.0)
            texts.append(TextPlace(pin, "pin", x, base, "middle"))
            half = name_room / 2
            outside = [(x - half, fy), (x + half, fy)]
            number, ref = st.types["number"].size, size

            def baseline(at: float, role: Font) -> float:
                """Return the baseline of a text whose near side is at *at*, out from the face."""
                return at if dy < 0 else at + _ascent(role, st)

            if point is None:
                if PinId(device.tag, pin) in spares:
                    at = fy + dy * (r - 3)
                    texts.append(TextPlace(SPARE, "xref", x, baseline(at, "xref"), "middle"))
                    outside.append((x, at + dy * ref))
            else:
                outside.append((x, ey))
                at = ey + dy * st.label_gap
                if earth:
                    reach, half = st.earth_extent
                    at = ey + dy * (reach + st.label_gap)
                    outside.append((x - half, at))
                    outside.append((x + half, at))
                if name := name_of(pin):
                    texts.append(TextPlace(name, "number", x, baseline(at, "number"), "middle"))
                    at += dy * (number + st.text_gap)
                    outside.append((x, at))
                if is_named(pin):
                    terminal = replace(
                        terminal, zone=TextPlace("", "xref", x, baseline(at, "xref"), "middle")
                    )
                    outside.append((x - zone_w / 2, at + dy * (ref + st.text_gap)))
                    outside.append((x + zone_w / 2, at + dy * (ref + st.text_gap)))
        marking = terminal.marking(st)
        if marking is not None:
            inks.append(symbols.ink(marking, st))
        xs = [p[0] for p in outside]
        ys = [p[1] for p in outside]
        inks.append(Box(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys)))
        terminals.append(terminal)

    for side, listed, x in (("west", west, r), ("east", east, body_w - r)):
        room, extra = name_w(listed), longer(listed, along=True)
        for k, pin in enumerate(listed):
            add(pin, side, x, band_top + st.grid + k * st.figure_pitch, room, extra)
    for side, listed, y in (("north", north, r), ("south", south, body_h - r)):
        if not listed:
            continue
        step = pitch(listed)
        # Each terminal is on the grid, so the row can stand half a unit left of the middle.
        long = len(listed) * step + sum(map(past, listed))
        x = _down((body_w - long) / 2, st) + _down(step / 2, st)
        for pin in listed:
            add(pin, side, x, y, step - 2 * st.line_clear, longer(listed, along=False))
            x += step + past(pin)

    # The head: the tag, then the description and the part number.
    top = min(ink.y for ink in inks)
    head_y = top - st.label_gap - 1
    head = [TextPlace(device.tag, "tag", 0.0, head_y)]
    extra = " ".join(text for text in (device.description, device.part) if text)
    if extra:
        after = fonts.text_width(device.tag, "tag", st) + st.label_gap + st.text_gap
        head.append(TextPlace(extra, "xref", after, head_y))
    texts += head
    inks += [text.box(st) for text in head]

    # The note that names the terminals that other figures of the device draw.
    rest = _rest(list(device.points), drawn, firsts)
    note: TextPlace | None = None
    if rest:
        low = max(ink.y + ink.h for ink in inks)
        note = TextPlace("", "xref", 0.0, low + st.label_gap + _ascent("xref", st))
    lines: tuple[TextPlace, ...] = ()
    figure = FigurePlace(
        device.tag,
        box,
        tuple(terminals),
        tuple(texts),
        _jumpers(built, device.tag, terminals, st),
        tuple(rest),
        note,
        st.comment_width,
    )
    if note is not None:
        # The note gets the lines that the widest references need. The narrower references of the
        # page then break at the widest of these lines, so they take no more room.
        text = note_text([(run, one) for run in rest])
        lines = replace(figure, note=replace(note, text=text)).noted(st)
        inks += [replace(line.box(st), h=st.types["xref"].size) for line in lines]
    x0 = min(ink.x for ink in inks)
    y0 = min(ink.y for ink in inks)
    x1 = max(ink.x + ink.w for ink in inks)
    y1 = max(ink.y + ink.h for ink in inks)
    wide = max((line.box(st).w for line in lines), default=0.0)
    return replace(figure, note_width=wide + _SLACK, ink=Box(x0, y0, x1 - x0, y1 - y0))


def _rest(order: Sequence[str], drawn: set[str], firsts: Mapping[str, str]) -> list[RestRun]:
    """Return the runs of the terminals in *order* that are not in *drawn*.

    A run ends at a terminal in *drawn*. It also ends when the next terminal is
    first drawn on a different page. *firsts* holds that page for each terminal.
    """
    pages = groupby(order, lambda pin: None if pin in drawn else firsts[pin])
    runs = [list(run) for page, run in pages if page is not None]
    return [RestRun(run[0], run[-1]) for run in runs]


def _jumpers(
    built: BuiltProject, tag: str, terminals: Sequence[TerminalPlace], style: Style
) -> tuple[JumperPlace, ...]:
    """Return the fitted jumpers of device *tag* that join terminals on one face of its figure.

    Links that share a terminal make one jumper. The jumper stands halfway
    along the stubs, on the grid.
    """
    by_pin = {t.pin: t for t in terminals if t.point is not None}
    joined: list[set[str]] = []
    for link in built.links:
        if link.device != tag or not link.fitted:
            continue
        a, b = link.pins
        if a not in by_pin or b not in by_pin or by_pin[a].side != by_pin[b].side:
            continue
        hit = [pins for pins in joined if a in pins or b in pins]
        merged = {a, b}.union(*hit)
        joined = [pins for pins in joined if pins not in hit] + [merged]
    out: list[JumperPlace] = []
    for pins in joined:
        members = [by_pin[pin] for pin in by_pin if pin in pins]
        side = members[0].side
        dx, dy = _OUT[side]
        half = _grid(style.figure_stub / 2, style)

        def at(
            terminal: TerminalPlace, dx: float = dx, dy: float = dy, half: float = half
        ) -> tuple[float, float]:
            x, y = terminal.face(style)
            return x + dx * half, y + dy * half

        along = (lambda p: p[1]) if dx else (lambda p: p[0])
        dots = sorted((at(t) for t in members), key=along)
        # The jumper is a run and each stub a branch, so the jumper hops (`board.crossings`).
        jumper = Line((dots[0], dots[-1]), None, members[0].point, False, "run")
        stubs = [
            Line((t.face(style), t.end(style)), None, t.point, False, "branch")
            for t in by_pin.values()
            if t.pin not in pins
        ]
        hops = sorted(crossings([*stubs, jumper])[-1], key=along)
        out.append(JumperPlace((dots[0], dots[-1]), tuple(dots), tuple(hops), members[0].point))
    return tuple(out)


def board(figures: Iterable[FigurePlace], style: Style = STYLE) -> Board:
    """Return a board with the stubs and the jumpers of *figures*, the figures of one page.

    Each stub is a line of its pin's point, and each jumper a line of its
    own point with a pin at each dot. The board raises `Short` when a
    jumper ends on, or puts a dot on, the stub of a pin of another point.
    That is a bug in ferrule, as it is for the rows of a sheet.
    """
    found = Board()
    for figure in figures:
        for terminal in figure.terminals:
            if terminal.point is not None:
                stub = (terminal.face(style), terminal.end(style))
                found.add(Line(stub, None, terminal.point, False, "branch"))
        for jumper in figure.jumpers:
            found.add(Line(jumper.ends, None, jumper.point, False, "run"))
            for dot in jumper.dots:
                found.pin(dot, jumper.point)
    return found


def draw(figure: FigurePlace, style: Style = STYLE) -> Group:
    """Return the group that draws *figure*.

    The group has the classes ("figure",) and the data `figure`, the
    device's tag. Each terminal is a group inside it with the classes
    ("pin",), and each jumper a group with the classes ("jumper",).
    """
    st = style
    box = figure.box
    items: list[Item] = [Rect(box.x, box.y, box.w, box.h)]
    items += [Text(t.x, t.y, t.text, t.role, t.anchor) for t in figure.texts]
    r = st.sizes.terminal_radius
    for terminal in figure.terminals:
        dx, dy = _OUT[terminal.side]
        x, y = terminal.x, terminal.y
        shapes: list[Shape] = [Circle(x, y, r)]
        if terminal.point is not None:
            ex, ey = terminal.end(st)
            stub = Stroke(x + dx * r, y + dy * r, ex, ey, "line")
            mark = symbols.earth_mark(ex, ey, st, dx, dy) if terminal.earth else []
            shapes += symbols.end_stub(stub, mark, st)
            shapes += terminal.marking(st) or ()
        zone = terminal.zone
        if zone is not None and zone.text:
            shapes.append(Text(zone.x, zone.y, zone.text, zone.role, zone.anchor))
        data = [("pin", f"{figure.device}:{terminal.pin}")]
        if terminal.point is not None:
            data.append(("point", str(terminal.point)))
        items.append(Group(("pin",), tuple(shapes), tuple(data)))
    for jumper in figure.jumpers:
        on = (("point", str(jumper.point)),) if jumper.point is not None else ()
        items.append(Group(("jumper",), tuple(_jumper_shapes(jumper, st)), on))
    items += [Text(line.x, line.y, line.text, line.role) for line in figure.noted(st)]
    ink = figure.ink
    return Group(
        ("figure",),
        tuple(items),
        (("figure", figure.device),),
        box=Box(ink.x, ink.y, ink.w, ink.h),
    )


def crowded(
    figure: FigurePlace,
    style: Style = STYLE,
    rows: Sequence[Text] = (),
    lines: Sequence[Box] = (),
) -> list[str]:
    """Return a sentence for each text that stands on another text or on a stroke in *figure*, or too close to one.

    *rows* holds the texts of the rows beside the figure, and *lines* the
    boxes of their wires and symbols. A row that is too wide for its page
    can run into the figure.
    """
    shapes = list(_shapes(draw(figure, style)))
    strokes = [(s, symbols.ink([s], style)) for s in shapes if not isinstance(s, Text)]

    def boxed(texts: Iterable[Text]) -> list[tuple[Text, Box, Box]]:
        """Return each text with the box of its ink and the box of the paper that it needs."""
        return [(text, fonts.ink(text, style), fonts.clear(text, style)) for text in texts]

    texts, beside = boxed(s for s in shapes if isinstance(s, Text)), boxed(rows)
    found = [
        f'"{a.text}" {fonts.stands(one.meets(two))} "{b.text}"'
        for (a, one, room), (b, two, _) in (*combinations(texts, 2), *product(beside, texts))
        if room.meets(two)
    ]
    for text, ink, room in (*texts, *beside):
        near = [s for s, box in strokes if room.meets(box)]
        if struck(near, room):
            found.append(f'"{text.text}" {fonts.stands(struck(near, ink))} a line of the figure')
    for text, ink, room in texts:
        if near := [line for line in lines if room.meets(line)]:
            touches = any(ink.meets(line) for line in near)
            found.append(f'"{text.text}" {fonts.stands(touches)} a line or a symbol of a row')
    return found


def _shapes(item: Item) -> Iterator[Shape]:
    """Yield each shape of *item*, in the order that it draws."""
    if isinstance(item, Group):
        for each in item.items:
            yield from _shapes(each)
    else:
        yield item


def _jumper_shapes(jumper: JumperPlace, style: Style) -> list[Shape]:
    """Return a jumper's link, with a dot at each terminal it joins and a hop over each other stub."""
    st = style
    (x1, y1), (x2, y2) = jumper.ends
    upright = x1 == x2
    shapes: list[Shape] = []
    x, y = x1, y1
    for hx, hy in jumper.hops:
        if upright:
            shapes.append(Stroke(x, y, x, hy - st.hop, "line"))
            shapes.append(Arc(hx, hy, st.hop, 90, 270, "line"))
            y = hy + st.hop
        else:
            shapes.append(Stroke(x, y, hx - st.hop, y, "line"))
            shapes.append(Arc(hx, hy, st.hop, 180, 360, "line"))
            x = hx + st.hop
    shapes.append(Stroke(x, y, x2, y2, "line"))
    shapes += [Circle(dx, dy, st.dot, "line", fill=True) for dx, dy in jumper.dots]
    return shapes


def _shift(figure: FigurePlace, dx: float, dy: float, style: Style) -> FigurePlace:
    """Return *figure* moved by (dx, dy).

    The body, each terminal and each jumper are on the grid, and each of
    their places is the exact number of its grid line (`Style.on_grid`).
    """

    def text(t: TextPlace) -> TextPlace:
        return replace(t, x=t.x + dx, y=t.y + dy)

    def box(b: Box) -> Box:
        return Box(b.x + dx, b.y + dy, b.w, b.h)

    def at(p: tuple[float, float]) -> tuple[float, float]:
        return style.on_grid(p[0] + dx), style.on_grid(p[1] + dy)

    body = figure.box
    return replace(
        figure,
        box=Box(*at((body.x, body.y)), style.on_grid(body.w), style.on_grid(body.h)),
        terminals=tuple(
            replace(
                t,
                x=style.on_grid(t.x + dx),
                y=style.on_grid(t.y + dy),
                zone=text(t.zone) if t.zone else None,
            )
            for t in figure.terminals
        ),
        texts=tuple(text(t) for t in figure.texts),
        jumpers=tuple(
            JumperPlace(
                (at(j.ends[0]), at(j.ends[1])),
                tuple(at(p) for p in j.dots),
                tuple(at(p) for p in j.hops),
                j.point,
            )
            for j in figure.jumpers
        ),
        note=text(figure.note) if figure.note else None,
        ink=box(figure.ink),
    )


def _grid(x: float, style: Style) -> float:
    """Return *x* moved onto the next line of the grid, or *x* when it is on one."""
    return -(-round(x / style.grid, 9) // 1) * style.grid


def _down(x: float, style: Style) -> float:
    """Return *x* moved back onto the line of the grid before it, or *x* when it is on one."""
    return (round(x / style.grid, 9) // 1) * style.grid
