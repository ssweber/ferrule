"""The symbols for the parts of a ladder row, drawn as scene shapes.

A part's `symbol=` names its symbol, such as "coil" or "limit_switch". The
symbols of the ANSI set were drawn for ferrule in the usual ANSI form, and
those of the IEC set in the form of IEC 60617. None is copied from another
symbol library. docs/symbols.md lists the drawings that each IEC symbol
looks like.

`symbol(name, lines, nc)` returns a `Symbol` in its own coordinates, on a
level path. Pin "in" of line 0 is at (0, 0), and line i runs at y = i *
`Style.line_gap`. Current enters each line at pin "in", on the left. It
leaves at pin "out", on the right, at x = `Symbol.width`. A motor has no
"out" pins. `place(symbol, x, y)` moves a symbol so that pin "in" of line 0
is at (x, y).

`symbol(name, lines, nc, upright=True)` returns the same symbol on an
upright path. One transform swaps x and y in every shape and pin of the
level symbol, so current enters at the top and line i runs at x = i *
`Style.line_gap`. No symbol is drawn twice.

A symbol says where its text goes, and the sheet says what the text is.
Each `Slot` has a name: "tag", "description", "refs", "pin", and on a
terminal "strip" and "screw". A symbol has a slot for each text that a
sheet prints with it, and for no other. So a box has no "description"
slot, and a terminal has no "tag" and no "pin" slot. A level symbol and
an upright symbol state their slots by different rules (`_level_slots`
and `_upright_slots`). Both have the same slot names. The entry of a
symbol says whether it prints a rating, and whether it can draw one box
over the rows of a span (`Entry`).

`SYMBOLS[set][name]` is the `Entry` of each symbol of each set. The sets
are "ansi" and "iec". Where IEC 60617 draws a symbol as the ANSI set
does, the IEC set lists the ANSI entry. Both levels of `SYMBOLS` are
read-only, so a symbol that `symbol()` drew and cached always matches its
entry. `Style.symbol_set` names the set that a sheet draws with.

Some symbols, such as a contact, repeat a pole on each line, with a dashed
link between the poles of one device. Others, such as a motor, span all
the lines. Every set lists the symbol "box". A name that the set does not
list is drawn as a box. A box prints each pin's name inside it
(`Symbol.names` "inside"), and its entry can spread over the rows of a
span (`Entry.spread`).

The symbols are built from a small kit of pieces that several symbols share:
the leads, the posts of a switch or a breaker, a contact's plates and the
slash of a normally closed contact, a switch's blade, the marks hung under a
contact, a round body such as a coil, the poles of one device with the link
between them, a box, the pins and the slots for the text, and the earth
mark. A symbol with a body of its own, such as a fuse or a transformer,
still uses the kit's leads, poles, pins and slots. Every size comes from
`style.py`, and every pin falls on the grid of `Style.grid`. The kit is
internal. Design §12 says that it becomes the public API once a project can
add symbols of its own.
"""

from __future__ import annotations

import copy
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import cache
from types import MappingProxyType
from typing import Literal

from ferrule import fonts
from ferrule.scene import (
    Anchor,
    Arc,
    Box,
    Circle,
    Font,
    Line,
    Polygon,
    Polyline,
    Rect,
    Shape,
    Stroke,
    Text,
    inked,
)
from ferrule.style import STYLE, Style, SymbolSet, SymbolSizes, Texts

Side = Literal["left", "right", "top", "bottom"]
PinName = Literal["in", "out", "earth", "return", "spare"]
StubName = Literal["earth", "return"]
"""A stub that a sheet can draw from a pin on the bottom of a symbol, by the name of that pin."""
SlotName = Literal["tag", "description", "refs", "pin", "strip", "screw", "rail"]
Names = Literal["outside", "inside", "marking", "cable"]
"""Where a symbol prints the names of its pins.

- "outside": by each pin, outside the symbol.
- "inside": inside the symbol, by each pin, as on a box.
- "marking": the symbol is a terminal. It prints its strip and its screw,
  and no pin name.
- "cable": the symbol is the capsule of a cable. It prints the marking of
  each core, such as its colour, by the core's slash, and "spare" at the end
  of a spare.
"""

Plugs = tuple[tuple[PinName, int, int], ...]
"""How many molded plugs each pin of a symbol goes through, as (pin, line, count)."""

FONTS: dict[SlotName, Font] = {
    "tag": "tag",
    "description": "description",
    "refs": "xref",
    "pin": "pin",
    "strip": "pin",
    "screw": "pin",
    "rail": "rail",
}
"""The text role of each slot."""

# The side that each side of a level symbol becomes on an upright path.
_UPRIGHT_SIDES: dict[Side, Side] = {
    "left": "top",
    "right": "bottom",
    "bottom": "right",
    "top": "left",
}


@dataclass(frozen=True)
class Pin:
    """A place where line *line* of a part meets its symbol: a port of the symbol.

    `name` is "in" where the line enters and "out" where it leaves. `side`
    is the side of the symbol that the pin is on. The wire leaves the pin
    away from the symbol, on that side. Pin "earth" is on the bottom of a
    level symbol, on line 0. No row's line meets it. The stub to an earth
    mark leaves it when the device has an earth pin on an earth rail. Pin
    "return" is on the bottom of a sensor too. The stub to the name of the
    device's return leaves it (decisions #175). Pin "spare" is the free
    end of the stub of a spare core, on a line of its own under the cores
    of a cable (decisions #229). No line meets it. On an upright path, "in" is
    on the top, "out" on the bottom, and "earth" and "return" on the right.

    `bare` is True when the symbol draws no ink at the pin, as a name
    without an arrow or a terminal. The Symbol that holds the pin works it
    out once, when it is built, from its shapes and the leads of its stubs
    (`ferrule.scene.inked`), so no maker of a symbol states it. A line
    that ends there alone ends free, and stops short of the pin
    (`Style.free_end`).
    """

    name: PinName
    line: int
    x: float
    y: float
    side: Side
    bare: bool = False


@dataclass(frozen=True)
class Slot:
    """A place for one text of a part, with the baseline of its first line at y.

    `name` says which text goes there. "tag" is the part's tag,
    "description" the device's description, "refs" the lines of
    cross-references, and "pin" the name of a pin. On a "pin" slot, `pin`
    and `line` name the pin, such as "in" of line 0. A box also has a "pin"
    slot in the middle of each line, with `pin` None, for a line whose two
    pins have one name. A terminal has "strip" and "screw" for the name of
    its strip and of its screw. "rail" is the name of a return, at the end
    of the stub from pin "return".

    `grow` says which way a second line of text goes. A slot that grows
    down has its first line at `y`, and a slot that grows up has its last
    line there.

    `after` names the slot that this one follows in a stack of texts, or
    None. A slot that grows down stands under the slot that it follows.
    Each line that the other slot prints moves it down by the size of
    that slot's font and `Style.text_gap`. A slot that grows up stands
    over the slot that it follows, and each of those lines moves it up by
    as much. `y` is where the slot stands when the other slot prints no
    line.

    A slot `beside` the slot that it follows stands on the first baseline
    of that slot instead, `Style.label_gap` past the end of its widest
    line, on the side away from the anchor. The name of a point prints
    its references so, such as "CALL_HEAT 15 (8-06)", when it is an
    arrow or an end of a page cut, beside its line.

    `into` names the slot that prints
    this slot's text joined to its own, or None. A terminal can print its
    strip and its screw as one text, such as "TB4-1". A slot with `into`
    prints nothing itself.

    `clear` names the slots whose texts stand between this slot and the
    symbol, or None. Only a slot that is anchored at its end has a
    `clear`. A symbol does not hold the texts, so `x` is where the slot
    stands when none of them prints. `Symbol.cleared()` takes the boxes
    of the texts and moves the slot left, until it ends
    `Style.label_gap` left of the leftmost box.
    """

    name: SlotName
    x: float
    y: float
    anchor: Anchor
    pin: PinName | None = None
    line: int = 0
    grow: Literal["up", "down"] = "down"
    after: SlotName | None = None
    into: SlotName | None = None
    clear: SlotName | None = None
    beside: bool = False

    @property
    def font(self) -> Font:
        """The text role that the slot prints in."""
        return FONTS[self.name]

    def moved(self, dx: float, dy: float) -> Slot:
        """Return the slot moved by (dx, dy)."""
        return replace(self, x=self.x + dx, y=self.y + dy)


@dataclass(frozen=True)
class Stub:
    """What a symbol draws when its earth pin or its return pin is used.

    `lead` is the line from the symbol's body to the pin, which is on the
    grid. It has no length when the body ends on the grid. The slots of a
    stub take the place of the symbol's own slots of the same names.

    `description` and `refs` are the slots that the description and the
    references move to. On a level path, an earth stub puts the description
    beside the symbol and the references under the description. A return
    stub puts both under the name of the return. On an upright path, they
    stay in the stack left of the symbol. `description` is None on a symbol
    that prints no description, such as a box.

    `name` is the slot of the return's name, at the end of the stub, which
    is `earth_stub` from the pin. An earth stub has no name slot, because
    the earth mark shows what the stub connects to.

    `pin` is the slot of the names of the pins that the stub draws, beside
    the stub. `mark` is the slot of a text beside the earth mark, such as
    the name of the earth rail when a project has two. A return stub has
    no `mark`. Neither slot is among `Symbol.slots_for()`.
    """

    lead: Line
    description: Slot | None
    refs: Slot
    name: Slot | None = None
    pin: Slot | None = None
    mark: Slot | None = None

    def moved(self, dx: float, dy: float) -> Stub:
        """Return the stub moved by (dx, dy)."""
        lead = move(self.lead, dx, dy)
        assert isinstance(lead, Line)

        def slot(found: Slot | None) -> Slot | None:
            return None if found is None else found.moved(dx, dy)

        return Stub(
            lead,
            slot(self.description),
            self.refs.moved(dx, dy),
            slot(self.name),
            slot(self.pin),
            slot(self.mark),
        )


@dataclass(frozen=True)
class Symbol:
    """A symbol: its shapes, the box of its ink, its width along the path, its pins and its text slots.

    `earth` is None for a symbol with no pin "earth". For any other, it
    holds what the sheet draws when the device's earth pin is used. `ret`
    is the same for pin "return". The shapes include neither. `names` says
    where the symbol prints its pins' names. `upright` is True on an
    upright path.

    Each pin's `bare` is worked out here, from whether a shape or the
    lead of a stub puts ink at the pin, whatever the maker of the symbol
    wrote. So a symbol that is moved or turned upright says it again for
    the new places.
    """

    shapes: tuple[Shape, ...]
    box: Box
    width: float
    pins: tuple[Pin, ...]
    slots: tuple[Slot, ...]
    earth: Stub | None = None
    ret: Stub | None = None
    names: Names = "outside"
    upright: bool = False

    def __post_init__(self) -> None:
        leads = [stub.lead for stub in (self.earth, self.ret) if stub is not None]
        ink = (*self.shapes, *leads)
        pins = tuple(replace(p, bare=not inked(ink, p.x, p.y)) for p in self.pins)
        object.__setattr__(self, "pins", pins)

    def pin(self, name: PinName, line: int) -> Pin | None:
        """Return pin *name* of line *line*, or None if the symbol has no such pin."""
        for pin in self.pins:
            if pin.name == name and pin.line == line:
                return pin
        return None

    def slot(self, name: SlotName) -> Slot | None:
        """Return the first slot named *name*, or None if the symbol has none."""
        for slot in self.slots:
            if slot.name == name:
                return slot
        return None

    def stub(self, name: StubName) -> Stub | None:
        """Return the stub from pin *name*, or None if the symbol has no such pin."""
        return self.earth if name == "earth" else self.ret

    def slots_at(self, name: StubName | None) -> tuple[Slot, ...]:
        """Return every slot of the symbol when the sheet draws stub *name*, or no stub when it is None.

        That is `slots_for()` of the stub, and then the slots beside the
        stub: `Stub.pin` and `Stub.mark`.
        """
        stub = None if name is None else self.stub(name)
        if stub is None:
            return self.slots
        beside = tuple(slot for slot in (stub.pin, stub.mark) if slot is not None)
        return self.slots_for(stub) + beside

    def slots_for(self, stub: Stub | None) -> tuple[Slot, ...]:
        """Return the slots of the symbol when the sheet draws *stub*, or no stub when it is None.

        The slots of the stub take the place of the symbol's slots of the
        same names, and come last.
        """
        if stub is None:
            return self.slots
        found = [slot for slot in (stub.description, stub.refs, stub.name) if slot is not None]
        moved = {slot.name for slot in found}
        return tuple(slot for slot in self.slots if slot.name not in moved) + tuple(found)

    def cleared(self, texts: Mapping[SlotName, Sequence[Box]], style: Style = STYLE) -> Symbol:
        """Return the symbol with each slot clear of the texts that its `clear` names.

        *texts* holds the box of each text that the sheet prints at the
        slots of each name, in the symbol's coordinates. Such a slot is
        anchored at its end. It moves left, until it ends
        `Style.label_gap` left of the leftmost of those boxes. The slots
        of a stub move too.
        """

        def moved(slot: Slot) -> Slot:
            if slot.clear is None:
                return slot
            assert slot.anchor == "end", slot
            held = texts.get(slot.clear)
            if not held:
                return slot
            return replace(slot, x=min(slot.x, min(b.x for b in held) - style.label_gap))

        def stub(found: Stub | None) -> Stub | None:
            if found is None:
                return None
            described = found.description
            return replace(
                found,
                description=None if described is None else moved(described),
                refs=moved(found.refs),
            )

        return self.reslotted(
            tuple(moved(slot) for slot in self.slots), stub(self.earth), stub(self.ret)
        )

    def reslotted(self, slots: tuple[Slot, ...], earth: Stub | None, ret: Stub | None) -> Symbol:
        """Return the symbol with *slots*, and with *earth* and *ret* as its stubs.

        Each stub has the lead of the symbol's own stub, and only its slots
        differ. The shapes, the leads and the places of the pins stay, so
        `__post_init__` would work out the same `bare` for each pin. This
        method copies the symbol without it, because testing every pin
        against the ink again is slow.
        """
        for given, own in ((earth, self.earth), (ret, self.ret)):
            assert (given is None) == (own is None), "a stub comes or goes"
            assert given is None or own is None or given.lead == own.lead, "a lead moves"
        found = copy.copy(self)
        object.__setattr__(found, "slots", slots)
        object.__setattr__(found, "earth", earth)
        object.__setattr__(found, "ret", ret)
        return found

    def baseline(self, slot: Slot, lines: Mapping[SlotName, int], style: Style = STYLE) -> float:
        """Return the first baseline of *slot* when each slot above it prints the lines that *lines* counts.

        The slots above *slot* are the ones that its `after` names, in turn.
        A slot that *lines* leaves out prints no line. A slot that grows up
        stands over the slot that its `after` names, and each line of that
        slot moves it up. A slot `beside` the slot that it follows has the
        first baseline of that slot when that slot prints a line.
        """
        named = {each.name: each for each in self.slots}
        if slot.beside and slot.after is not None and lines.get(slot.after, 0):
            return self.baseline(named[slot.after], lines, style)
        y = slot.y
        found = slot
        way = -1 if slot.grow == "up" else 1
        while found.after is not None:
            above = found.after
            y += way * lines.get(above, 0) * (style.types[FONTS[above]].size + style.text_gap)
            found = named[above]
        return y


Draw = Callable[[int, bool, Style], Symbol]
"""A function that returns a level symbol, from its number of lines, whether it is normally closed, and the style."""

Spread = Callable[[Sequence[float], Style, Sequence[str]], Symbol]
"""A function that returns a level symbol over lines at the given ys, which may stand any distance apart.

Its third argument holds the marking of each spare core of a cable, which
stands on one of the last lines, in order. Every other symbol takes none.
"""


@dataclass(frozen=True)
class Entry:
    """How one symbol is drawn, whether it prints a rating, and whether it spans rows.

    `draw` returns the level symbol. `per_line` is True for a symbol that
    repeats on each line, such as a contact. `nc` is True for a symbol that
    has a normally closed form. `symbol()` passes False to any other.

    `rated` is True for a symbol that prints the rating of its part above
    its description, such as "5 A" at a fuse.

    `spread` draws the symbol as one box over the rows of a span, whose
    lines stand as far apart as their rows (decisions #190). It is None
    for a symbol that joins no span. `spread()` calls it.
    """

    draw: Draw
    per_line: bool
    nc: bool = False
    rated: bool = False
    spread: Spread | None = None


@cache
def symbol(
    name: str,
    lines: int = 1,
    nc: bool = False,
    style: Style = STYLE,
    upright: bool = False,
    texts: Texts = STYLE.texts,
    plugs: Plugs = (),
) -> Symbol:
    """Return symbol *name* on *lines* lines, in its own coordinates, from the set that *style* names.

    *nc* is True for the normally closed form of a contact or a switch. A
    name that the set does not list returns the set's symbol "box". With
    *upright*, the symbol stands on an upright path. *plugs* puts a
    chevron at a pin for each molded plug that it goes through
    (`plugged()`).

    The slots stand where *texts* says, whatever `style.texts` holds.
    `ferrule.grid` passes `style.texts`.
    """
    if style.texts != texts:
        style = replace(style, texts=texts)
    found = entry(name, style.symbol_set)
    level = found.draw(max(lines, 1), nc and found.nc, style)
    drawn = _upright(level, style) if upright else level
    return plugged(drawn, plugs, style) if plugs else drawn


@cache
def spread(
    name: str,
    ys: tuple[float, ...],
    style: Style = STYLE,
    upright: bool = False,
    texts: Texts = STYLE.texts,
    spares: tuple[str, ...] = (),
    plugs: Plugs = (),
) -> Symbol:
    """Return symbol *name* as one box over lines at *ys*, which may stand any distance apart.

    That is the box of a span, whose lines are rows of their own heights
    (decisions #190), or the capsule of a cable over its cores (#229).
    *ys* holds how far each line stands below the first, or right of it on
    an upright path. A cable draws a spare core with each marking of
    *spares* on its last lines, one on each. *plugs* puts a chevron at a
    pin for each molded plug that it goes through (`plugged()`), such as
    where an extension's plug meets a bulkhead's receptacle (#235). Raise
    `LookupError` when the entry of *name* in the set has no `Entry.spread`.
    """
    if style.texts != texts:
        style = replace(style, texts=texts)
    draw = entry(name, style.symbol_set).spread
    if draw is None:
        raise LookupError(f"the entry of {name!r} in the set has no spread, so it spans no rows")
    level = draw(ys, style, spares)
    drawn = _upright(level, style) if upright else level
    return plugged(drawn, plugs, style) if plugs else drawn


def entry(name: str, symbol_set: SymbolSet = "ansi") -> Entry:
    """Return the entry of symbol *name* in *symbol_set*, or the entry of "box" if the set does not list it."""
    entries = SYMBOLS[symbol_set]
    return entries.get(name) or entries["box"]


def stubs(name: str, lines: int, style: Style) -> frozenset[StubName]:
    """Return the stubs that symbol *name* on *lines* lines has a pin for: "earth", "return", both or none."""
    found = symbol(name, lines, style=style)
    names: tuple[StubName, ...] = ("earth", "return")
    return frozenset(pin for pin in names if found.stub(pin) is not None)


def ref_mark_width(style: Style = STYLE) -> float:
    """Return the width of the small contact that `ref_mark()` draws."""
    k = style.sizes
    return 2 * (k.ref_lead + k.ref_half_gap)


def ref_mark(x: float, y: float, nc: bool, style: Style = STYLE) -> list[Shape]:
    """Return the small contact before a cross-reference under a coil, from x, on the line at y.

    It is the kit's contact at the size of the text, with the slash of a
    normally closed one when *nc* is True.
    """
    k = style.sizes
    c = x + k.ref_lead + k.ref_half_gap
    small = replace(k, slash_reach=k.ref_slash_reach)
    shapes = _leads(y, ref_mark_width(style), c - x - k.ref_half_gap, c - x + k.ref_half_gap)
    shapes = [move(shape, x, 0) for shape in shapes]
    return shapes + _plates(c, y, k.ref_half_gap, k.ref_half_height, nc, small)


def earth_mark(x: float, y: float, style: Style = STYLE, dx: int = 0, dy: int = 1) -> list[Shape]:
    """Return the earth mark at the end of a stub that ends at (x, y) and runs the way (dx, dy) points.

    The mark is three bars across the stub. The first bar is at the end of
    the stub. Each bar after it is `earth_step` further on, and shorter by
    `earth_step` at each end. A level sheet's stub runs down, (0, 1).
    """
    half, step = style.earth_half, style.earth_step
    shapes: list[Shape] = []
    for i in range(3):
        reach = half - i * step
        bx, by = x + dx * i * step, y + dy * i * step
        shapes.append(Line(bx - dy * reach, by - dx * reach, bx + dy * reach, by + dx * reach))
    return shapes


def _stub_end(pin: Pin, style: Style) -> tuple[float, float]:
    """Return where the stub that leaves *pin* ends: `Style.earth_stub` from the pin, away from the symbol."""
    dx, dy = _WAY[pin.side]
    return pin.x + dx * style.earth_stub, pin.y + dy * style.earth_stub


def stub_mark(pin: Pin, style: Style = STYLE) -> list[Shape]:
    """Return the stub that leaves *pin*, and the earth mark at its end when the pin is "earth".

    The stub of any other pin ends free, at the name of a return, and stops
    short of its end (`Style.free_end`).
    """
    dx, dy = _WAY[pin.side]
    ex, ey = _stub_end(pin, style)
    mark = earth_mark(ex, ey, style, dx, dy) if pin.name == "earth" else []
    return end_stub(Line(pin.x, pin.y, ex, ey, "line"), mark, style)


def end_stub(stub: Line, mark: Sequence[Shape], style: Style = STYLE) -> list[Shape]:
    """Return *stub* and the *mark* at its far end, (x2, y2).

    The far end is bare when the mark puts no ink there, as at the name
    of a return, and then the stub ends free and stops short of it
    (`Style.free_end`), as a line into a bare pin does.
    """
    if inked(mark, stub.x2, stub.y2):
        return [stub, *mark]
    return [stub.stopped(style.free_end), *mark]


def _stub_slots(pin: Pin, style: Style) -> tuple[Slot, Slot]:
    """Return the two slots beside the stub that leaves *pin*, on a level path or an upright one.

    The first holds the names of the pins that the stub draws. On a level
    path it stands left of the stub, under the pin. On an upright path it
    stands over the stub. The second holds a text beside an earth mark at
    the end of the stub: right of the mark on a level path, and past it on
    an upright path.
    """
    reach, half = style.earth_extent
    pin_size, rail = style.types["pin"].size, style.types["rail"].size
    ex, ey = _stub_end(pin, style)
    if pin.side == "bottom":
        names = Slot("pin", pin.x - style.line_clear, pin.y + pin_size + style.pin_gap, "end")
        mark = Slot("rail", ex + half + style.label_gap, ey + reach / 2 + rail / 3, "start")
    else:
        names = Slot("pin", pin.x + style.pin_gap, pin.y - style.pin_gap, "start")
        mark = Slot("rail", ex + reach + style.label_gap, ey + rail / 3, "start")
    return replace(names, pin=pin.name), mark


def place(sym: Symbol, x: float, y: float, style: Style = STYLE) -> Symbol:
    """Return *sym* moved so that pin "in" of line 0 is at (x, y).

    A pin that lands on the grid of *style* gets the exact place of its
    grid line (`Style.on_grid`), so that it equals the end of the line that
    reaches it.
    """
    on = style.on_grid
    return replace(
        sym,
        shapes=tuple(move(shape, x, y) for shape in sym.shapes),
        box=Box(sym.box.x + x, sym.box.y + y, sym.box.w, sym.box.h),
        pins=tuple(replace(p, x=on(p.x + x), y=on(p.y + y)) for p in sym.pins),
        slots=tuple(s.moved(x, y) for s in sym.slots),
        earth=None if sym.earth is None else sym.earth.moved(x, y),
        ret=None if sym.ret is None else sym.ret.moved(x, y),
    )


def move(shape: Shape, dx: float, dy: float) -> Shape:
    """Return *shape* moved by (dx, dy)."""
    match shape:
        case Line():
            return replace(
                shape, x1=shape.x1 + dx, y1=shape.y1 + dy, x2=shape.x2 + dx, y2=shape.y2 + dy
            )
        case Polyline() | Polygon():
            return replace(shape, points=tuple((px + dx, py + dy) for px, py in shape.points))
        case Arc() | Circle():
            return replace(shape, cx=shape.cx + dx, cy=shape.cy + dy)
        case Rect() | Text():
            return replace(shape, x=shape.x + dx, y=shape.y + dy)


# ── Names ──────────────────────────────────────────────────────────────

Mark = Literal["name", "arrow", "return"]
"""What stands at a name: nothing, an arrow for a line that goes on to another sheet, or a terminal for a Return pin."""

_ACROSS: dict[Side, Side] = {"left": "right", "right": "left", "top": "bottom", "bottom": "top"}
_WAY: dict[Side, tuple[int, int]] = {
    "left": (-1, 0),
    "right": (1, 0),
    "top": (0, -1),
    "bottom": (0, 1),
}


def _name_side(sides: frozenset[Side]) -> Side:
    """Return the side of a name's line that its text stands on.

    The text stands over a line that leaves down, over a level line that
    passes through and over a name with no line. It stands right of a line
    that comes from the left, and left of a line that leaves to the right
    or passes through upright. It stands under a line that comes from
    above.
    """
    if "top" not in sides and ("bottom" in sides or {"left", "right"} <= sides or not sides):
        return "top"
    for side in ("right", "left"):
        if side not in sides and _ACROSS[side] in sides:
            return side
    if "left" not in sides:
        return "left"
    return "bottom" if "bottom" not in sides else "top"


@cache
def name_mark(
    sides: frozenset[Side],
    offsets: tuple[tuple[float, float], ...] = ((0.0, 0.0),),
    mark: Mark = "name",
    style: Style = STYLE,
    beside: bool = False,
) -> Symbol:
    """Return what the grid draws at a name: an arrow or a terminal on each line, a bracket, and the slots of the text.

    A name has no symbol in a set. *offsets* holds where each line of the
    name ends, from the end of line 0 at (0, 0). *sides* holds each side
    on which a line leaves those places. Pin "in" of each line is at its
    place.

    Slot "rail" holds the name and slot "refs" its references. They stand
    on the side that `_name_side()` picks, clear of every line. The
    references follow the name. Over a line, the name stands over the
    references, so that it grows away from the line. Beside a line, the
    references stand under the name. With *beside*, they stand beside
    the name instead, on the side away from the line, such as
    "CALL_HEAT 15 (8-06)". `ferrule.grid.symbol` says which kinds of
    name ask for that.

    A name of several lines has a bracket between its lines and its
    text, when the lines stand side by side along the text's side. With
    *mark* "arrow", each line has an arrow along it that points the way
    the current runs, which is to the right or down the page. With
    "return", each line has a terminal.
    """
    side = _name_side(sides)
    dx, dy = _WAY[side]
    a, gap = style.arrow, style.label_gap
    shapes: list[Shape] = []
    # How far the marks reach from the ends of the lines towards the text.
    reach = 0.0
    # An arrow lies along its line, and points the way the current runs: to the right, or
    # down the page. It starts at the end of a line that comes from the left or from above,
    # and it ends there otherwise. `slide` moves the text beside an arrow that lies along
    # the text's edge to the middle of the arrow.
    ax, ay = (1, 0) if sides & {"left", "right"} else (0, 1)
    out = ("left" if ax else "top") in sides
    slide = (0.0, 0.0)
    for x, y in offsets:
        if mark == "arrow":
            base = (x, y) if out else (x - ax * 2 * a, y - ay * 2 * a)
            tip = (base[0] + ax * 2 * a, base[1] + ay * 2 * a)
            shapes.append(
                Polygon(
                    (
                        (base[0] - ay * a, base[1] - ax * a),
                        (base[0] + ay * a, base[1] + ax * a),
                        tip,
                    ),
                    "line",
                    fill=True,
                )
            )
            if (ax, ay) in ((dx, dy), (-dx, -dy)):
                reach = 2 * a
            else:
                reach = a
                way = a if out else -a
                slide = (ax * way, ay * way)
        elif mark == "return":
            r = style.sizes.terminal_radius
            shapes.append(Circle(x + dx * r, y + dy * r, r))
            reach = 2 * r
    xs, ys = [x for x, _ in offsets], [y for _, y in offsets]
    level = side in ("top", "bottom")
    spread = (max(xs) - min(xs)) if level else (max(ys) - min(ys))
    if len(offsets) > 1 and spread > 0:
        # A bracket across the lines, with a tick back towards each end of it.
        reach += gap
        tick = style.text_gap
        if level:
            at = (min(ys) if side == "top" else max(ys)) + dy * reach
            shapes.append(
                Polyline(
                    (
                        (min(xs), at - dy * tick),
                        (min(xs), at),
                        (max(xs), at),
                        (max(xs), at - dy * tick),
                    ),
                    "symbol",
                )
            )
        else:
            at = (min(xs) if side == "left" else max(xs)) + dx * reach
            shapes.append(
                Polyline(
                    (
                        (at - dx * tick, min(ys)),
                        (at, min(ys)),
                        (at, max(ys)),
                        (at - dx * tick, max(ys)),
                    ),
                    "symbol",
                )
            )
    rail, xref = style.types["rail"].size, style.types["xref"].size
    cx, cy = (min(xs) + max(xs)) / 2 + slide[0], (min(ys) + max(ys)) / 2 + slide[1]
    slots: list[Slot]
    match side:
        case "top":
            y = min(ys) - reach - gap
            slots = [
                Slot("refs", cx, y, "middle", grow="up"),
                Slot("rail", cx, y, "middle", grow="up", after="refs"),
            ]
        case "bottom":
            y = max(ys) + reach + gap
            slots = [
                Slot("rail", cx, y + rail, "middle"),
                Slot("refs", cx, y + xref, "middle", after="rail"),
            ]
        case "left" | "right":
            x = (min(xs) - reach - gap) if side == "left" else (max(xs) + reach + gap)
            anchor: Anchor = "end" if side == "left" else "start"
            slots = [
                Slot("rail", x, cy + rail / 3, anchor),
                Slot("refs", x, cy + rail / 3, anchor, after="rail", beside=beside),
            ]
    pins = tuple(Pin("in", i, x, y, _ACROSS[side]) for i, (x, y) in enumerate(offsets))
    drawn = shapes or [Line(min(xs), min(ys), max(xs), max(ys))]
    return Symbol(tuple(shapes), ink(list(drawn), style), 0.0, pins, tuple(slots))


# ── Upright ────────────────────────────────────────────────────────────


def _upright(sym: Symbol, style: Style) -> Symbol:
    """Return the level symbol *sym* on an upright path: x and y swapped in every shape and pin.

    The slots are not swapped. An upright path states its own
    (`_upright_slots`), because a text still reads left to right.
    """
    box = Box(sym.box.y, sym.box.x, sym.box.h, sym.box.w)
    pins = tuple(replace(p, x=p.y, y=p.x, side=_UPRIGHT_SIDES[p.side]) for p in sym.pins)
    slots = _upright_slots(box, sym.width, pins, style, sym.names)
    stack = {s.name: s for s in slots}

    def stub(found: Stub | None, named: bool) -> Stub | None:
        if found is None:
            return None
        lead = _swap(found.lead, style)
        assert isinstance(lead, Line)
        name = None
        if named:
            # The name of the return stands right of the end of the stub.
            x, y = lead.x2 + style.earth_stub + style.label_gap, lead.y2
            name = Slot("rail", x, y + style.types["rail"].size / 3, "start")
        pin = next(p for p in pins if p.name == ("return" if named else "earth"))
        beside, mark = _stub_slots(pin, style)
        return Stub(
            lead, stack.get("description"), stack["refs"], name, beside, None if named else mark
        )

    return replace(
        sym,
        shapes=tuple(_swap(shape, style) for shape in sym.shapes),
        box=box,
        pins=pins,
        slots=tuple(slots),
        earth=stub(sym.earth, named=False),
        ret=stub(sym.ret, named=True),
        upright=True,
    )


def _swap(shape: Shape, style: Style) -> Shape:
    """Return *shape* with x and y swapped. A text keeps its middle in place and reads left to right."""
    match shape:
        case Line():
            return replace(shape, x1=shape.y1, y1=shape.x1, x2=shape.y2, y2=shape.x2)
        case Polyline() | Polygon():
            return replace(shape, points=tuple((y, x) for x, y in shape.points))
        case Circle():
            return replace(shape, cx=shape.cy, cy=shape.cx)
        case Arc():
            # Swapping the axes mirrors the arc: angle a becomes 90 - a, so it runs the other way.
            start = (90 - shape.end) % 360
            return replace(
                shape, cx=shape.cy, cy=shape.cx, start=start, end=start + shape.end - shape.start
            )
        case Rect():
            return replace(shape, x=shape.y, y=shape.x, w=shape.h, h=shape.w)
        case Text():
            # The middle of a text is about a third of its size above its baseline.
            third = style.types[shape.role].size / 3
            return replace(shape, x=shape.y - third, y=shape.x + third, anchor="middle")


# ── The kit ────────────────────────────────────────────────────────────


def _snap(w: float, style: Style) -> float:
    """Return *w* rounded up to the grid, so that a pin at x = *w* is on the grid."""
    return math.ceil(w / style.grid - 1e-9) * style.grid


def _ys(lines: int, style: Style) -> list[float]:
    """Return the y of each line."""
    return [i * style.line_gap for i in range(lines)]


def _pins(
    lines: int, w: float, style: Style, out: bool = True, ys: Sequence[float] | None = None
) -> list[Pin]:
    """Return pin "in" on the left of each line and pin "out" on the right.

    *out* is False for a symbol with no pin on its right, such as a motor.
    *ys* holds the y of each line, which are one line gap apart without it.
    """
    ys = _ys(lines, style) if ys is None else ys
    pins = [Pin("in", i, 0, y, "left") for i, y in enumerate(ys)]
    if out:
        pins += [Pin("out", i, w, y, "right") for i, y in enumerate(ys)]
    return pins


def _leads(y: float, w: float, left: float, right: float) -> list[Shape]:
    """Return the leads from 0 to *left* and from *right* to *w*, on the line at y."""
    return [Line(0, y, left, y), Line(right, y, w, y)]


def _plates(
    c: float, y: float, half_gap: float, half_height: float, nc: bool, k: SymbolSizes
) -> list[Shape]:
    """Return a contact's two plates across the line at y, with the slash of a normally closed one."""
    shapes: list[Shape] = [
        Line(c - half_gap, y - half_height, c - half_gap, y + half_height),
        Line(c + half_gap, y - half_height, c + half_gap, y + half_height),
    ]
    if nc:
        reach = half_gap + k.slash_reach
        shapes.append(Line(c - reach, y + half_height, c + reach, y - half_height))
    return shapes


def _posts(y: float, w: float, k: SymbolSizes) -> list[Shape]:
    """Return the two posts of a switch or a breaker, either side of the middle, with a lead to each."""
    c = w / 2
    reach = k.post + k.post_radius
    shapes = _leads(y, w, c - reach, c + reach)
    return shapes + [Circle(c - k.post, y, k.post_radius), Circle(c + k.post, y, k.post_radius)]


def _blade(y: float, w: float, nc: bool, k: SymbolSizes) -> tuple[list[Shape], float, float]:
    """Return a switch's blade between two posts, and the middle of the blade.

    The blade of a normally open switch rises clear of the right post. The
    blade of a normally closed one rests below it.
    """
    c = w / 2
    reach = k.post + k.post_radius
    shapes = _posts(y, w, k)
    start = (c - k.post + k.post_radius, y)
    end = (
        (c + reach - k.post_radius / 2, y + k.blade_drop) if nc else (c + k.post, y - k.blade_rise)
    )
    shapes.append(Line(*start, *end))
    return shapes, (start[0] + end[0]) / 2, (start[1] + end[1]) / 2


def _hang(
    mark: Callable[[float, float, SymbolSizes], list[Shape]],
    mx: float,
    my: float,
    under: float,
    k: SymbolSizes,
) -> list[Shape]:
    """Return a stem from (mx, my) down to *under*, and *mark* below the stem."""
    return [Line(mx, my, mx, under), *mark(mx, under, k)]


def _wedge(mx: float, top: float, k: SymbolSizes) -> list[Shape]:
    """Return the wedge of a limit switch, with its tip at (mx, top)."""
    base = top + k.wedge_height
    return [Polygon(((mx, top), (mx - k.wedge_half, base), (mx + k.wedge_half, base)))]


def _zigzag(mx: float, top: float, k: SymbolSizes) -> list[Shape]:
    """Return the zigzag of a temperature switch, down from (mx, top)."""
    points = [(mx, top)]
    for i in range(k.zigzag_turns):
        side = -1 if i % 2 == 0 else 1
        points.append((mx + side * k.zigzag_half, top + (i + 1) * k.zigzag_step))
    points.append((mx, top + (k.zigzag_turns + 1) * k.zigzag_step))
    return [Polyline(tuple(points), "symbol")]


def _ring(ys: list[float], w: float, r: float, right: bool = True) -> tuple[list[Shape], float]:
    """Return a circle of radius *r* centred on the lines, with a lead from each line, and its centre's y.

    *right* is False for a symbol with no pin on its right, such as a motor.
    """
    c = w / 2
    cy = (ys[0] + ys[-1]) / 2
    shapes: list[Shape] = []
    for y in ys:
        dx = math.sqrt(max(r * r - (y - cy) ** 2, 0))
        shapes.append(Line(0, y, c - dx, y))
        if right:
            shapes.append(Line(c + dx, y, w, y))
    shapes.append(Circle(c, cy, r))
    return shapes, cy


def _bent(ys: list[float], w: float, r: float, pad: float) -> tuple[list[Shape], float]:
    """Return a ring of radius *r* centred on the lines, with a lead from the left of each line, and its centre's y.

    When the ring reaches each line within 60° above or below its middle,
    each lead runs level to the ring. Otherwise each lead that is off the
    middle runs *pad* along its line and then bends to meet the ring. The
    outer leads meet the ring 60° above and 60° below its middle. The leads
    between them meet the ring in the order of the lines, at heights spread
    evenly between those two. The leads of an IEC transformer bend the same
    way. The ring has no pin on its right.
    """
    c = w / 2
    cy = (ys[0] + ys[-1]) / 2
    reach = (ys[-1] - ys[0]) / 2
    fit = min(1, r * math.sin(math.radians(60)) / reach) if reach else 1
    shapes: list[Shape] = []
    for y in ys:
        meet = y if fit == 1 else cy + (y - cy) * fit
        left = c - math.sqrt(r * r - (meet - cy) ** 2)
        if meet == y:
            shapes.append(Line(0, y, left, y))
        else:
            shapes.append(Polyline(((0, y), (pad, y), (left, meet)), "symbol"))
    shapes.append(Circle(c, cy, r))
    return shapes, cy


def ink(shapes: list[Shape], style: Style) -> Box:
    """Return the box of the ink of *shapes*.

    A text counts as its box in the drawing's font (`fonts.box`).
    """
    xs: list[float] = []
    ys: list[float] = []
    for shape in shapes:
        match shape:
            case Line():
                xs += [shape.x1, shape.x2]
                ys += [shape.y1, shape.y2]
            case Polyline() | Polygon():
                xs += [x for x, _ in shape.points]
                ys += [y for _, y in shape.points]
            case Circle():
                xs += [shape.cx - shape.r, shape.cx + shape.r]
                ys += [shape.cy - shape.r, shape.cy + shape.r]
            case Rect():
                xs += [shape.x, shape.x + shape.w]
                ys += [shape.y, shape.y + shape.h]
            case Arc():
                angles = [shape.start, shape.end]
                angles += [a for a in range(0, 720, 90) if shape.start < a < shape.end]
                xs += [shape.cx + shape.r * math.cos(math.radians(a)) for a in angles]
                ys += [shape.cy + shape.r * math.sin(math.radians(a)) for a in angles]
            case Text():
                box = fonts.box(shape, style)
                xs += [box.x, box.x + box.w]
                ys += [box.y, box.y + box.h]
    return Box(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))


def _level_slots(box: Box, w: float, pins: list[Pin], style: Style, names: Names) -> list[Slot]:
    """Return the slots of a symbol on a level path.

    The tag goes above *box*, the box of the ink, and the description under
    it. Both are centred on the symbol's width *w*. The references go under
    the description. A pin's name goes under its line, just outside the
    pin, anchored away from the symbol.

    With *names* "inside", as on a box, each pin's name goes inside the box
    on its line instead. Each line then also has a slot in the middle, with
    `pin` None, for a line whose pins have one name. A box prints no
    description, so it has no slot for one, and its references go under
    the ink.

    With *names* "marking", as on a terminal, the strip and the screw print
    as one text over the terminal, such as "TB4-1". A terminal prints no
    tag, no pin name and no description, so it has no slot for them. Its
    references go under the ink. When `Style.texts.terminals` is "split",
    the strip prints over the terminal and the screw under it, and the
    references start under the screw.

    With *names* "cable", the slots are those of a cable's capsule
    (`_cable_slots`).
    """
    if names == "cable":
        return _cable_slots(box, pins, style, upright=False)
    pin_size = style.types["pin"].size
    split = names == "marking" and style.texts.terminals == "split"
    mark = box.y - style.pin_gap
    inside = names == "inside"
    slots: list[Slot] = []
    if names != "marking":
        slots.append(Slot("tag", w / 2, box.y - style.label_gap, "middle", grow="up"))
        for pin in pins:
            right = pin.side == "right"
            anchor: Anchor
            if inside:
                x = pin.x - style.text_gap if right else pin.x + style.text_gap
                y = pin.y + pin_size / 3
                anchor = "end" if right else "start"
            else:
                x = pin.x + style.pin_gap if right else pin.x - style.pin_gap
                y = pin.y + pin_size + style.pin_gap
                anchor = "start" if right else "end"
            slots.append(Slot("pin", x, y, anchor, pin.name, pin.line))
    if inside:
        lines = sorted({(p.line, p.y) for p in pins})
        slots += [Slot("pin", w / 2, y + pin_size / 3, "middle", None, i) for i, y in lines]
    bottom = box.y + box.h
    # The screw of a split terminal stands under the ink, and the texts under the terminal
    # start under the screw.
    under = bottom + style.pin_gap + pin_size
    foot = under if split else bottom
    if names == "outside":
        # The references follow the lines of the description.
        last = max(p.y for p in pins)
        low = max(bottom, last + pin_size + style.pin_gap)
        size = style.types["description"].size
        below = Slot("description", w / 2, low + style.label_gap + size, "middle")
        slots += [below, Slot("refs", w / 2, below.y, "middle", after="description")]
    else:
        refs = foot + style.label_gap + style.types["xref"].size
        slots.append(Slot("refs", w / 2, refs, "middle"))
    if split:
        slots.append(Slot("strip", w / 2, mark, "middle"))
        slots.append(Slot("screw", w / 2, under, "middle"))
    elif names == "marking":
        slots.append(Slot("screw", w / 2, mark, "middle"))
        slots.append(Slot("strip", w / 2, mark, "middle", into="screw"))
    return slots


def _upright_slots(
    box: Box, w: float, pins: tuple[Pin, ...], style: Style, names: Names
) -> list[Slot]:
    """Return the slots of a symbol on an upright path, from the box of its upright ink and its upright pins.

    The tag, the description and the references stand in one stack left of
    the ink, right-aligned to it, from the top of the ink down. A box has no
    description in its stack, and a terminal has only its references. A
    pin's name stands beside its line, just outside the pin, on the side
    that `Style.texts.upright_pins` names. On the left, it stands between
    the stack and the line, and the stack stays clear of it (`Slot.clear`).
    With *names* "inside", the name stands inside the box, right of its
    line, and each line has a slot in the middle with `pin` None.

    A terminal prints its strip and its screw as one text beside it, such
    as "TB4-1", on the side of the pin names. When `Style.texts.terminals`
    is "split", its strip stands left of it and its screw right of it, such
    as "TB4 o 1". The stack of a terminal starts under the text on its left.

    A cable's capsule has slots of its own (`_cable_slots`).
    """
    if names == "cable":
        return _cable_slots(box, pins, style, upright=True)
    pin_size = style.types["pin"].size
    on_left = style.texts.upright_pins == "left"
    split = style.texts.terminals == "split"
    left = box.x - style.label_gap
    middle = box.y + box.h / 2 + pin_size / 3
    # The baseline of the text left of a terminal, with the room under it that a descender takes.
    top = middle + style.text_gap if names == "marking" and (split or on_left) else box.y
    # A terminal prints no pin name. Its stack has nothing to stand clear of.
    clear: SlotName | None = "pin" if on_left and names != "marking" else None
    # Each slot of the stack follows the slot above it that the symbol has.
    stack: list[Slot] = []
    if names != "marking":
        stack.append(Slot("tag", left, top + style.types["tag"].size, "end", clear=clear))
    if names == "outside":
        size = style.types["description"].size
        stack.append(Slot("description", left, top + size, "end", after="tag", clear=clear))
    after = stack[-1].name if stack else None
    refs = Slot("refs", left, top + style.types["xref"].size, "end", after=after, clear=clear)
    slots = [*stack, refs]
    inside = names == "inside"
    # A name inside a box stands right of its line, where the box has room on every line.
    anchor: Anchor = "end" if on_left and not inside else "start"
    beside = -style.pin_gap if anchor == "end" else style.pin_gap
    for pin in pins:
        # A terminal prints no pin name.
        if pin.side not in ("top", "bottom") or names == "marking":
            continue
        first = pin.side == "top"
        if inside:
            y = pin.y + style.text_gap + pin_size if first else pin.y - style.text_gap
        else:
            y = pin.y - style.pin_gap if first else pin.y + style.pin_gap + pin_size
        slots.append(Slot("pin", pin.x + beside, y, anchor, pin.name, pin.line))
    if inside:
        lines = sorted({(p.line, p.x) for p in pins if p.side == "top"})
        halfway = w / 2 + pin_size / 3
        slots += [Slot("pin", x + beside, halfway, anchor, None, i) for i, x in lines]
    if names == "marking":
        before = Slot("strip", box.x - style.pin_gap, middle, "end")
        past = Slot("screw", box.x + box.w + style.pin_gap, middle, "start")
        if split:
            slots += [past, before]
        else:
            one = replace(before, name="screw") if on_left else past
            slots += [one, replace(one, name="strip", into="screw")]
    return slots


def _finish(
    shapes: list[Shape], w: float, pins: list[Pin], style: Style, names: Names = "outside"
) -> Symbol:
    """Return a level symbol, with the box of its ink and its slots worked out from *shapes* and *pins*."""
    box = ink(shapes, style)
    slots = _level_slots(box, w, pins, style, names)
    return Symbol(tuple(shapes), box, w, tuple(pins), tuple(slots), names=names)


Pole = Callable[[float, float, Style], list[Shape]]
"""A function that draws one pole on the line at y, from 0 to the width w."""

PoleNC = Callable[[float, float, bool, Style], list[Shape]]
"""A pole with a normally closed form, drawn closed when its third argument is True."""


def _poles(
    pole: Pole,
    link: bool = True,
    width: Callable[[SymbolSizes], float] = lambda k: k.width,
    names: Names = "outside",
) -> Draw:
    """Return a symbol that repeats *pole* on each line, with a dashed link between the poles.

    *width* returns the least width of a pole, which the grid rounds up.
    *names* says where the symbol prints its pins' names.
    """

    def draw(lines: int, nc: bool, style: Style) -> Symbol:
        k = style.sizes
        w = _snap(width(k), style)
        ys = _ys(lines, style)
        shapes: list[Shape] = []
        for y in ys:
            shapes += pole(y, w, style)
        if link and lines > 1:
            c = w / 2
            shapes.append(Line(c, ys[0] - k.link_reach, c, ys[-1] + k.link_reach, "link"))
        return _finish(shapes, w, _pins(lines, w, style), style, names)

    return draw


def _poles_nc(pole: PoleNC) -> Draw:
    """Return a symbol that repeats *pole*, which has a normally closed form, on each line."""

    def draw(lines: int, nc: bool, style: Style) -> Symbol:
        return _poles(lambda y, w, st: pole(y, w, nc, st))(lines, nc, style)

    return draw


def _rect(ys: list[float], w: float, style: Style) -> list[Shape]:
    """Return a box from 0 to *w* across the lines at *ys*."""
    h = style.sizes.box_half_height
    return [Rect(0, ys[0] - h, w, ys[-1] - ys[0] + 2 * h)]


Body = Callable[[float, float, float, Style], list[Shape]]
"""A function that draws inside a ring, from the ring's middle x, its centre's y and its radius."""


def _round(smallest: Callable[[SymbolSizes], float], body: Body, right: bool = True) -> Draw:
    """Return a round symbol, such as a coil, that grows to reach every line.

    *smallest* returns its smallest radius. *right* is False for a symbol
    with no pin on its right, such as a motor. Such a symbol has pin
    "earth" on its bottom, and a slot on its right for the description when
    that pin is used. Its width is an even number of grid steps, so that
    the pin, under the middle of the ring, is on the grid.

    In a style with a look, a symbol with no pin on its right keeps its
    smallest ring on any number of lines. The lead of each line that the
    ring does not reach bends in to meet it (`_bent`).
    """

    def draw(lines: int, nc: bool, style: Style) -> Symbol:
        k = style.sizes
        ys = _ys(lines, style)
        bends = style.look is not None and not right
        r = smallest(k) if bends else max(smallest(k), (ys[-1] - ys[0]) / 2 + k.round_margin)
        w = max(k.width, 2 * (r + k.round_pad))
        w = _snap(w, style) if right else 2 * _snap(w / 2, style)
        shapes, cy = _bent(ys, w, r, k.round_pad) if bends else _ring(ys, w, r, right)
        shapes += body(w / 2, cy, r, style)
        found = _finish(shapes, w, _pins(lines, w, style, out=right), style)
        if right:
            return found
        c = w / 2
        earth = Pin("earth", 0, c, _snap(cy + r, style), "bottom")
        size = style.types["description"].size
        beside = Slot("description", c + r + style.label_gap, cy + size / 3, "start")
        # The references stack under the description beside the ring. The earth mark at the
        # end of the stub prints none of them, so none stands under it (principle 7).
        refs = Slot("refs", beside.x, beside.y, "start", after="description")
        stub = Stub(Line(c, cy + r, c, earth.y), beside, refs, None, *_stub_slots(earth, style))
        return replace(found, pins=(*found.pins, earth), earth=stub)

    return draw


Span = Callable[[list[float], float, Style], list[Shape]]
"""A function that draws a body across the lines at the given ys, from 0 to the width w."""


def _spans(body: Span, names: Names = "outside") -> Draw:
    """Return a symbol whose *body* spans every line, with a pin at each end of each line.

    *names* says where the symbol prints its pins' names.
    """
    return _evenly(_spread(body, names))


def _evenly(spread: Spread) -> Draw:
    """Return a symbol that *spread* draws over lines one line gap apart."""

    def draw(lines: int, nc: bool, style: Style) -> Symbol:
        return spread(_ys(lines, style), style, ())

    return draw


def _spread(body: Span, names: Names = "outside") -> Spread:
    """Return a symbol whose *body* spans lines at any ys, with a pin at each end of each line.

    It draws no spare core, so it takes none.
    """

    def spread(ys: Sequence[float], style: Style, spares: Sequence[str]) -> Symbol:
        assert not spares, "only a cable draws spare cores"
        w = _snap(style.sizes.width, style)
        shapes = body(list(ys), w, style)
        return _finish(shapes, w, _pins(len(ys), w, style, ys=ys), style, names)

    return spread


def _box(body: Span) -> Entry:
    """Return the entry of a box: *body* over every line, each pin's name inside, and a spread for a span."""
    spread = _spread(body, names="inside")
    return Entry(_evenly(spread), per_line=False, spread=spread)


# ── Poles ──────────────────────────────────────────────────────────────


def _contact(y: float, w: float, nc: bool, style: Style) -> list[Shape]:
    k = style.sizes
    c = w / 2
    shapes = _leads(y, w, c - k.plate_half_gap, c + k.plate_half_gap)
    return shapes + _plates(c, y, k.plate_half_gap, k.plate_half_height, nc, k)


def _limit(y: float, w: float, nc: bool, style: Style) -> list[Shape]:
    k = style.sizes
    shapes, mx, my = _blade(y, w, nc, k)
    return shapes + _hang(_wedge, mx, my, y + k.hang, k)


def _temp(y: float, w: float, nc: bool, style: Style) -> list[Shape]:
    """Return a contact with a temperature switch's zigzag hung below it."""
    k = style.sizes
    c = w / 2
    return _contact(y, w, nc, style) + _hang(
        _zigzag, c, y + k.plate_half_height, y + k.plate_half_height + k.hang, k
    )


def _push(y: float, w: float, nc: bool, style: Style, head: bool = False) -> list[Shape]:
    """Return a pushbutton as Square D draws it: a bridge across two posts and a push rod up from it.

    The source is Table 1, "Push buttons – momentary contact", of Square D's
    Wiring Diagram Book (docs/symbols.md).

    The bridge of a normally open button stands `bridge_rise` above the
    posts. The bridge of a normally closed one runs under the posts and
    touches them. The rod ends at the same height in both forms. *head* puts
    a mushroom head on the rod. The table draws it as a shallow arc whose
    top is the end of the rod, so the arc hangs down to each side of the
    rod and the rod never shows above it.
    """
    k = style.sizes
    c, reach = w / 2, k.post + k.post_radius
    bridge = y + k.post_radius if nc else y - k.bridge_rise
    top = y - k.bridge_rise - k.push_rod
    shapes = _posts(y, w, k) + [Line(c - reach, bridge, c + reach, bridge), Line(c, bridge, c, top)]
    if head:
        r = k.head_radius
        shapes.append(Arc(c, top + r, r, 270 - _HEAD_SWEEP, 270 + _HEAD_SWEEP))
    return shapes


# Half the angle of the ANSI mushroom head's arc, in degrees. Measured on Table 1 of Square
# D's Wiring Diagram Book: the arc spans about 100 degrees.
_HEAD_SWEEP = 50


def _mushroom(y: float, w: float, nc: bool, style: Style) -> list[Shape]:
    """Return a pushbutton with a mushroom head.

    An emergency stop draws it, and so does a momentary mushroom button such as the GCX3221.
    """
    return _push(y, w, nc, style, head=True)


def _returned(draw: Draw, bottom: Callable[[SymbolSizes, bool], float]) -> Draw:
    """Return *draw* with pin "return" under the middle of its body, on one line (decisions #175).

    *bottom* returns how far below the line the body ends, from the sizes
    and whether the contact is normally closed. The pin is on
    the grid below that. When the pin is used, the return's name goes
    under the end of the stub, and the description and the references
    under the name.
    """

    def draw_returned(lines: int, nc: bool, style: Style) -> Symbol:
        found = draw(lines, nc, style)
        if lines != 1:
            return found
        c, low = found.width / 2, bottom(style.sizes, nc)
        pin = Pin("return", 0, c, _snap(low, style), "bottom")
        name = pin.y + style.earth_stub + style.label_gap + style.types["rail"].size
        below = name + style.text_gap + style.types["description"].size
        stub = Stub(
            Line(c, low, c, pin.y),
            Slot("description", c, below, "middle"),
            Slot("refs", c, below, "middle", after="description"),
            Slot("rail", c, name, "middle"),
            _stub_slots(pin, style)[0],
        )
        return replace(found, pins=(*found.pins, pin), ret=stub)

    return draw_returned


def _prox(y: float, w: float, nc: bool, style: Style) -> list[Shape]:
    k = style.sizes
    c, d = w / 2, k.diamond_half
    shapes = _leads(y, w, c - d, c + d)
    shapes.append(Polygon(((c, y - d), (c + d, y), (c, y + d), (c - d, y))))
    g = k.inner_half_gap
    shapes += [Line(c - d, y, c - g, y), Line(c + g, y, c + d, y)]
    return shapes + _plates(c, y, g, k.inner_half_height, nc, k)


def _fuse(y: float, w: float, style: Style) -> list[Shape]:
    """Return an ANSI fuse: a box on the line.

    With no look, the line runs through the box. In a style with a look,
    the fuse is a capped box, a cartridge seen from the side. The line
    stops at the box, a bar crosses the box `fuse_bar` in from each end,
    and nothing else is inside it.
    """
    if style.look is None:
        return _iec_fuse(y, w, style)
    k = style.sizes
    c = w / 2
    hw, hh, bar = k.fuse_half_width, k.fuse_half_height, k.fuse_bar
    return _leads(y, w, c - hw, c + hw) + [
        Rect(c - hw, y - hh, 2 * hw, 2 * hh),
        Line(c - hw + bar, y - hh, c - hw + bar, y + hh),
        Line(c + hw - bar, y - hh, c + hw - bar, y + hh),
    ]


def _breaker(y: float, w: float, style: Style) -> list[Shape]:
    k = style.sizes
    c = w / 2
    shapes = _posts(y, w, k)
    # The arc of a breaker: part of a circle through both posts, centred below the line.
    r = k.breaker_radius
    d = math.degrees(math.asin(k.post / r))
    cy = y + r * math.cos(math.radians(d)) - k.breaker_rise
    shapes.append(Arc(c, cy, r, 270 - d, 270 + d))
    return shapes


def _overload(y: float, w: float, style: Style) -> list[Shape]:
    k = style.sizes
    c, r = w / 2, k.loop_radius
    shapes = _leads(y, w, c - 2 * r, c + 2 * r)
    # A thermal element: one half loop above the line and one below.
    shapes += [Arc(c - r, y, r, 180, 360), Arc(c + r, y, r, 0, 180)]
    return shapes


def _terminal(y: float, w: float, style: Style, slash: bool = True) -> list[Shape]:
    """Return a terminal: a circle, with a slash when *slash* is True and the style has no look.

    In a style with a look, a terminal is an open round mark (decisions #184).
    """
    slash = slash and style.look is None
    r = style.sizes.terminal_radius
    c = w / 2
    d = r / math.sqrt(2)
    shapes: list[Shape] = [Circle(c, y, r)]
    if slash:
        shapes.append(Line(c - d, y + d, c + d, y - d))
    if c > r:
        # The grid made the terminal wider than its circle.
        shapes += _leads(y, w, c - r, c + r)
    return shapes


# ── Cables ─────────────────────────────────────────────────────────────


def _capsule_x(style: Style) -> tuple[float, float, float]:
    """Return the width of a cable's capsule, and where its middle and each core's slash stand, along the row.

    The capsule stands in the middle of the width, so that the tag over it
    and the references under it are centred as on every symbol. Each
    slash stands `slash_offset` past the middle.
    """
    k = style.sizes
    w = _snap(2 * (k.slash_offset + k.core_slash_half), style)
    return w, w / 2, w / 2 + k.slash_offset


def _marking_x(style: Style) -> float:
    """Return where the marking of a core starts along a level row: just past the core's slash."""
    _, _, sx = _capsule_x(style)
    return sx + style.sizes.core_slash_half + style.pin_gap


def _core_slash(x: float, y: float, k: SymbolSizes) -> Line:
    """Return the slash of a core, with its middle at (x, y)."""
    half, rise = k.core_slash_half, k.core_slash_rise
    return Line(x - half, y + rise, x + half, y - rise)


def _core(y: float, w: float, style: Style) -> list[Shape]:
    """Return a core drawn alone: the line through, with a slash in the middle."""
    return [Line(0, y, w, y), _core_slash(w / 2, y, style.sizes)]


def _capsule(cx: float, first: float, last: float, dashed: bool, k: SymbolSizes) -> list[Shape]:
    """Return a capsule with its middle at x = *cx*, from `capsule_reach` over *first* to as far under *last*.

    A dashed capsule is a shielded cable. It takes the pen of the dashed
    link (`Stroke` "link").
    """
    half = k.capsule_half
    role: Stroke = "link" if dashed else "symbol"
    top, bottom = first - k.capsule_reach + half, last + k.capsule_reach - half
    return [
        Line(cx - half, top, cx - half, bottom, role),
        Line(cx + half, top, cx + half, bottom, role),
        Arc(cx, top, half, 180, 360, role),
        Arc(cx, bottom, half, 0, 180, role),
    ]


def _cable(dashed: bool) -> Spread:
    """Return the capsule of a cable over its cores at any ys, dashed for a shielded cable.

    Each core runs straight through, with a pin at each end, and has a
    slash. The last lines are the spare cores, one for each marking of
    the spares. A spare is a stub with a slash. It starts a capsule's
    width before the capsule and ends at pin "spare", `spare_tail` past
    its slash or past the widest marking of the spares, whichever is
    further. So the marking over the stub ends before the stub does, and
    "spare" stands past the end of the stub. The capsule reaches over every
    line (decisions #229).
    """

    def spread(ys: Sequence[float], style: Style, spares: Sequence[str]) -> Symbol:
        k = style.sizes
        w, cx, sx = _capsule_x(style)
        cores = len(ys) - len(spares)
        shapes: list[Shape] = []
        for y in ys[:cores]:
            shapes += [Line(0, y, w, y), _core_slash(sx, y, k)]
        pins = _pins(cores, w, style, ys=ys[:cores])
        wide = max((fonts.text_width(s, "pin", style) for s in spares), default=0.0)
        start = cx - 2 * k.capsule_half
        end = _snap(max(sx + k.spare_tail, _marking_x(style) + wide + style.pin_gap), style)
        for line in range(cores, len(ys)):
            y = ys[line]
            shapes += [Line(start, y, end, y), _core_slash(sx, y, k)]
            pins.append(Pin("spare", line, end, y, "right"))
        shapes += _capsule(cx, ys[0], ys[-1], dashed, k)
        return _finish(shapes, w, pins, style, "cable")

    return spread


def _cable_slots(box: Box, pins: Sequence[Pin], style: Style, upright: bool) -> list[Slot]:
    """Return the slots of a cable's capsule, from the box of its ink and its pins.

    On a level path, the tag stands over the capsule and the description
    between the tag and the capsule. The references stand under it. The
    colour of each core, and of each spare, stands over its line, just past
    its slash. "spare" stands past the end of each spare. On an upright path,
    the tag, the description and the references stand in one stack left of
    the ink, from its top down. The colour stands beside its line, by its
    slash, on the side that `Style.texts.upright_pins` names, and the stack
    stays clear of it. "spare" stands under the end of each spare.
    """
    k = style.sizes
    pin_size = style.types["pin"].size
    _, cx, sx = _capsule_x(style)
    lines = sorted({(p.line, p.x if upright else p.y) for p in pins if p.name in ("in", "spare")})
    spares = [p for p in pins if p.name == "spare"]
    slots: list[Slot] = []
    if upright:
        left = box.x - style.label_gap
        top = box.y
        on_left = style.texts.upright_pins == "left"
        clear: SlotName | None = "pin" if on_left else None
        tag, description, xref = (style.types[f].size for f in ("tag", "description", "xref"))
        slots += [
            Slot("tag", left, top + tag, "end", clear=clear),
            Slot("description", left, top + description, "end", after="tag", clear=clear),
            Slot("refs", left, top + xref, "end", after="description", clear=clear),
        ]
        beside = k.core_slash_rise + style.pin_gap
        anchor: Anchor = "end" if on_left else "start"
        way = -1 if on_left else 1
        slots += [
            Slot("pin", x + way * beside, sx + pin_size / 3, anchor, None, line)
            for line, x in lines
        ]
        under = style.pin_gap + pin_size
        slots += [Slot("pin", p.x, p.y + under, "middle", "spare", p.line) for p in spares]
        return slots
    over = box.y - style.label_gap
    refs = box.y + box.h + style.label_gap + style.types["xref"].size
    slots += [
        Slot("description", cx, over, "middle", grow="up"),
        Slot("tag", cx, over, "middle", grow="up", after="description"),
        Slot("refs", cx, refs, "middle"),
    ]
    past = _marking_x(style)
    # The marking stands `pin_gap` over its line, from the lowest point of its text.
    low = fonts.text_box(0, 0, "", "pin", style=style)
    over_line = style.pin_gap + low.y + low.h
    slots += [Slot("pin", past, y - over_line, "start", None, line) for line, y in lines]
    slots += [
        Slot("pin", p.x + style.pin_gap, p.y + pin_size / 3, "start", "spare", p.line)
        for p in spares
    ]
    return slots


def plugged(sym: Symbol, plugs: Plugs, style: Style = STYLE) -> Symbol:
    """Return *sym* with a chevron at a pin for each molded plug that the pin goes through.

    *plugs* holds (pin, line, count). The point of the first chevron is at
    the pin, on the line, and the chevron opens away from the symbol. Each
    next one stands `chevron_pitch` further out. The name of the pin moves
    out past the chevrons, and so do the names beside a stub from the pin
    on a level path (decisions #229). On an upright path the names beside
    a stub stand over it, and they rise clear of the chevrons instead, so
    they stay clear of the name of the return at the end of the stub.
    """
    k = style.sizes
    h = k.chevron_half
    marks: list[Shape] = []
    slots = list(sym.slots)
    earth, ret = sym.earth, sym.ret
    for name, line, count in plugs:
        pin = sym.pin(name, line)
        if pin is None or count < 1:
            continue
        dx, dy = _WAY[pin.side]
        for i in range(count):
            ax, ay = pin.x + dx * i * k.chevron_pitch, pin.y + dy * i * k.chevron_pitch
            bx, by = ax + dx * h, ay + dy * h
            arms = ((bx - dy * h, by - dx * h), (ax, ay), (bx + dy * h, by + dx * h))
            marks.append(Polyline(arms, "symbol"))
        shift = h + (count - 1) * k.chevron_pitch
        mx, my = dx * shift, dy * shift
        slots = [
            s.moved(mx, my) if s.name == "pin" and (s.pin, s.line) == (name, line) else s
            for s in slots
        ]
        # The names beside a stub stand over it on an upright path, where the name of the
        # return stands at the end of the stub. There they rise clear of the chevrons.
        sx, sy = (mx, my) if pin.side == "bottom" else (0.0, -h)
        if name == "earth" and earth is not None and earth.pin is not None:
            earth = replace(earth, pin=earth.pin.moved(sx, sy))
        if name == "return" and ret is not None and ret.pin is not None:
            ret = replace(ret, pin=ret.pin.moved(sx, sy))
    if not marks:
        return sym
    more = ink(marks, style)
    left, top = min(sym.box.x, more.x), min(sym.box.y, more.y)
    right = max(sym.box.x + sym.box.w, more.x + more.w)
    bottom = max(sym.box.y + sym.box.h, more.y + more.h)
    box = Box(left, top, right - left, bottom - top)
    shapes = (*sym.shapes, *marks)
    return replace(sym, shapes=shapes, box=box, slots=tuple(slots), earth=earth, ret=ret)


# ── Bodies ─────────────────────────────────────────────────────────────


def _nothing(c: float, cy: float, r: float, style: Style) -> list[Shape]:
    return []


def _lamp_rays(c: float, cy: float, r: float, style: Style) -> list[Shape]:
    d = r / math.sqrt(2)
    return [Line(c - d, cy - d, c + d, cy + d), Line(c - d, cy + d, c + d, cy - d)]


def _motor_mark(c: float, cy: float, r: float, style: Style) -> list[Shape]:
    size = style.types["mark"].size
    return [Text(c, cy + size / 3, "M", "mark", "middle")]


def _valve(ys: list[float], w: float, style: Style) -> list[Shape]:
    k = style.sizes
    c, hw = w / 2, k.valve_half_width
    top, bottom = ys[0] - k.valve_pad, ys[-1] + k.valve_pad
    shapes: list[Shape] = []
    for y in ys:
        shapes += _leads(y, w, c - hw, c + hw)
    # A solenoid: a box with its winding drawn as a diagonal.
    shapes += [Rect(c - hw, top, 2 * hw, bottom - top), Line(c - hw, bottom, c + hw, top)]
    return shapes


def _horn(ys: list[float], w: float, style: Style) -> list[Shape]:
    k = style.sizes
    c, hw = w / 2, k.horn_half_width
    top, bottom = ys[0] - k.horn_pad, ys[-1] + k.horn_pad
    shapes: list[Shape] = []
    for y in ys:
        shapes += _leads(y, w, c - hw, c + hw)
    body = c - hw + k.horn_body
    shapes.append(Rect(c - hw, top, k.horn_body, bottom - top))
    flare = k.horn_flare
    shapes.append(
        Polygon(((body, top), (c + hw, top - flare), (c + hw, bottom + flare), (body, bottom)))
    )
    return shapes


def _windings(ys: list[float], w: float, style: Style) -> list[Shape]:
    k = style.sizes
    # The windings reach past the first and last line, so that a winding across two
    # lines is about as tall as a coil.
    top, bottom = ys[0] - k.winding_pad, ys[-1] + k.winding_pad
    wind = k.winding_lead
    shapes: list[Shape] = [Line(0, y, wind, y) for y in ys]
    # The primary winding, as half loops between the first and last line, then the
    # core, then the secondary winding.
    h = (bottom - top) / k.winding_loops
    for i in range(k.winding_loops):
        cy = top + h * (i + 0.5)
        shapes.append(Arc(wind, cy, h / 2, 270, 450))
        shapes.append(Arc(wind + k.winding_gap, cy, h / 2, 90, 270))
    core = wind + k.core_gap
    shapes += [
        Line(core, top, core, bottom),
        Line(core + k.core_width, top, core + k.core_width, bottom),
    ]
    # A lead from the secondary winding to each pin "out", as from each pin "in" to the primary.
    shapes += [Line(wind + k.winding_gap, y, w, y) for y in ys]
    return shapes


def _transformer(lines: int, nc: bool, style: Style) -> Symbol:
    """Return a transformer's windings across the lines, or a box on one line.

    The box on one line is not a module, so its pin names go outside it.
    """
    return _spans(_windings if lines > 1 else _rect)(lines, nc, style)


def _thermocouple(ys: list[float], w: float, style: Style) -> list[Shape]:
    k = style.sizes
    cy = (ys[0] + ys[-1]) / 2
    junction = (k.junction_inset, cy)
    shapes: list[Shape] = [Circle(*junction, k.junction_radius, fill=True)]
    for y in ys:
        # A lead from each pin "in" to the junction, and from the junction to each pin "out".
        shapes.append(Line(0, y, *junction))
        shapes.append(Polyline((junction, (w - k.junction_inset, y), (w, y)), "symbol"))
    return shapes


# ── The IEC pieces ─────────────────────────────────────────────────────
#
# The IEC set draws a switching contact as a blade that leans off the line, in the form
# of IEC 60617. Each drawing below follows the look of the QElectroTech element library
# and of the OpenECraft pump starter (docs/symbols.md lists the source of each). Every
# size comes from `SymbolSizes`, and the blade spans the same width as the posts of an
# ANSI switch.


def _blade_low(nc: bool, k: SymbolSizes) -> float:
    """Return how far below the line an IEC contact reaches.

    Only the blade of a normally closed contact reaches below the line.
    """
    span = 2 * k.post
    return k.blade_tilt * (span + k.blade_over) / span if nc else 0


def _lean(
    y: float, w: float, nc: bool, k: SymbolSizes
) -> tuple[list[Shape], tuple[float, float], tuple[float, float]]:
    """Return an IEC contact on the line at y, with the middle and the free end of its blade.

    The middle of the blade is where it crosses the middle of the width.
    The fixed lead ends `post` left of the middle, and the blade leaves
    the moving lead `post` right of it. A normally open blade leans up and
    ends `blade_tilt` above the end of the fixed lead. A normally closed
    contact has a hook down from the end of the fixed lead, and its blade
    leans down across the end of the hook and ends `blade_over` past it.
    """
    c = w / 2
    fixed, moving = c - k.post, c + k.post
    shapes = _leads(y, w, fixed, moving)
    if nc:
        shapes.append(Line(fixed, y, fixed, y + k.blade_tilt))
        tip = (fixed - k.blade_over, y + _blade_low(nc, k))
    else:
        tip = (fixed, y - k.blade_tilt)
    shapes.append(Line(moving, y, *tip))
    t = (moving - c) / (moving - tip[0])
    return shapes, (c, y + t * (tip[1] - y)), tip


def _iec_contact(y: float, w: float, nc: bool, style: Style) -> list[Shape]:
    return _lean(y, w, nc, style.sizes)[0]


def _iec_power(y: float, w: float, nc: bool, style: Style) -> list[Shape]:
    """Return an IEC contact with the half circle of a contactor's main contact at its fixed end."""
    k = style.sizes
    r = k.contactor_radius
    fixed = w / 2 - k.post
    return _iec_contact(y, w, nc, style) + [Arc(fixed - r, y, r, 180, 360)]


def _iec_breaker(y: float, w: float, style: Style) -> list[Shape]:
    """Return an IEC contact with a cross at its fixed end."""
    k = style.sizes
    a = k.cross_half
    fixed = w / 2 - k.post
    return _iec_contact(y, w, False, style) + [
        Line(fixed - a, y - a, fixed + a, y + a),
        Line(fixed - a, y + a, fixed + a, y - a),
    ]


def _iec_limit(y: float, w: float, nc: bool, style: Style) -> list[Shape]:
    """Return an IEC contact with a flag on its blade, between the middle of the blade and its free end.

    The flag points away from the line, `wedge_height` past the free end.
    """
    k = style.sizes
    shapes, (mx, my), (tx, ty) = _lean(y, w, nc, k)
    way = 1 if nc else -1
    return shapes + [Polygon(((mx, my), (tx, ty), (mx, ty + way * k.wedge_height)))]


def _iec_temp(y: float, w: float, nc: bool, style: Style) -> list[Shape]:
    """Return an IEC contact with the mark θ over the middle of its fixed lead, on the side of its blade.

    The box of the mark stands `text_gap` off the line.
    """
    gap = style.text_gap
    mark = fonts.text_box(0, 0, "θ", "mark", "middle", style)
    base = y + gap - mark.y if nc else y - gap - (mark.y + mark.h)
    fixed = w / 2 - style.sizes.post
    return _iec_contact(y, w, nc, style) + [Text(fixed / 2, base, "θ", "mark", "middle")]


def _iec_temp_switch(lines: int, nc: bool, style: Style) -> Symbol:
    """Return an IEC temperature switch, wide enough for the mark θ on its fixed lead.

    The fixed lead is as long as the mark is wide, and `text_gap` longer.
    The grid rounds the width up.
    """
    room = style.sizes.post + fonts.text_width("θ", "mark", style) + style.text_gap
    return _poles(lambda y, w, st: _iec_temp(y, w, nc, st), width=lambda k: 2 * room)(
        lines, nc, style
    )


def _sensor_top(nc: bool, k: SymbolSizes) -> float:
    """Return how far below the line the diamond of an IEC proximity switch starts."""
    return _blade_low(nc, k) + k.sensor_gap


def _iec_prox(y: float, w: float, nc: bool, style: Style) -> list[Shape]:
    """Return an IEC contact with a dashed link from its blade down to a diamond with two bars in it."""
    k = style.sizes
    shapes, (mx, my), _ = _lean(y, w, nc, k)
    c, d = w / 2, k.sensor_half
    cy = y + _sensor_top(nc, k) + d
    g, b = k.sensor_bar_gap, k.sensor_bar_half
    return shapes + [
        Line(mx, my, mx, cy - d, "link"),
        Polygon(((c, cy - d), (c + d, cy), (c, cy + d), (c - d, cy))),
        Line(c - b, cy - g, c + b, cy - g),
        Line(c - b, cy + g, c + b, cy + g),
    ]


def _iec_push(y: float, w: float, nc: bool, style: Style, head: bool = False) -> list[Shape]:
    """Return an IEC contact with a dashed link from its blade up to a push actuator.

    The actuator is a bar across the link, `push_gap` above the highest
    point of the contact, with a tail at each end toward the contact. *head*
    puts a mushroom head, a dome, on the bar.
    """
    k = style.sizes
    shapes, (mx, my), _ = _lean(y, w, nc, k)
    bar = y - (0 if nc else k.blade_tilt) - k.push_gap
    a, t = k.push_half, k.push_tail
    shapes += [
        Line(mx, my, mx, bar, "link"),
        Polyline(((mx - a, bar + t), (mx - a, bar), (mx + a, bar), (mx + a, bar + t)), "symbol"),
    ]
    if head:
        shapes.append(Arc(mx, bar, k.dome_radius, 180, 360))
    return shapes


def _iec_mushroom(y: float, w: float, nc: bool, style: Style) -> list[Shape]:
    """Return an IEC pushbutton with a mushroom head.

    An emergency stop draws it, and so does a momentary mushroom button such as the GCX3221.
    """
    return _iec_push(y, w, nc, style, head=True)


def _iec_overload(y: float, w: float, style: Style) -> list[Shape]:
    """Return an IEC thermal overload: a box, with a step in the line through it."""
    k = style.sizes
    c, hw, hh, s = w / 2, k.thermal_half_width, k.thermal_half_height, k.thermal_step
    step = ((c - hw, y), (c - s, y), (c - s, y - s), (c + s, y - s), (c + s, y), (c + hw, y))
    return _leads(y, w, c - hw, c + hw) + [
        Rect(c - hw, y - hh, 2 * hw, 2 * hh),
        Polyline(step, "symbol"),
    ]


def _iec_fuse(y: float, w: float, style: Style) -> list[Shape]:
    """Return a fuse as IEC 60617 draws it: a box with the line through it.

    The ANSI set draws this fuse too, in a style with no look.
    """
    k = style.sizes
    c = w / 2
    hw, hh = k.fuse_half_width, k.fuse_half_height
    return [Line(0, y, w, y), Rect(c - hw, y - hh, 2 * hw, 2 * hh)]


def _iec_terminal(y: float, w: float, style: Style) -> list[Shape]:
    """Return an IEC terminal, a circle."""
    return _terminal(y, w, style, slash=False)


def _iec_coil(lines: int, nc: bool, style: Style) -> Symbol:
    """Return an IEC coil: a box across the lines, with a lead from each line to each side.

    Across the lines, the box is as tall as the ring of an ANSI coil on as
    many lines.
    """
    k = style.sizes
    ys = _ys(lines, style)
    half = max(k.coil_radius, (ys[-1] - ys[0]) / 2 + k.round_margin)
    a = k.coil_half_along
    w = _snap(max(k.width, 2 * (a + k.round_pad)), style)
    c, cy = w / 2, (ys[0] + ys[-1]) / 2
    shapes: list[Shape] = []
    for y in ys:
        shapes += _leads(y, w, c - a, c + a)
    shapes.append(Rect(c - a, cy - half, 2 * a, 2 * half))
    return _finish(shapes, w, _pins(lines, w, style), style)


def _iec_transformer(lines: int, nc: bool, style: Style) -> Symbol:
    """Return an IEC transformer: two rings that overlap, with a lead from each line to each ring.

    The rings keep their size on any number of lines, so the transformer
    is as wide as an ANSI one. Each lead runs `round_pad` along its line,
    then bends to meet its ring. The leads meet each ring at most 60°
    above or below its middle, in the order of the lines. At 60°, the lead
    of the first line of four passes well clear of the pin of the second.
    """
    k = style.sizes
    ys = _ys(lines, style)
    r = k.transformer_radius
    d = r - k.transformer_overlap / 2
    w = _snap(max(k.width, 2 * (d + r + k.round_pad)), style)
    c, cy = w / 2, (ys[0] + ys[-1]) / 2
    reach = (ys[-1] - ys[0]) / 2
    fit = min(1, r * math.sin(math.radians(60)) / reach) if reach else 1
    shapes: list[Shape] = []
    for y in ys:
        meet = y if fit == 1 else cy + (y - cy) * fit
        dx = math.sqrt(r * r - (meet - cy) ** 2)
        left, right = c - d - dx, c + d + dx
        if meet == y:
            shapes += _leads(y, w, left, right)
            continue
        pad = k.round_pad
        shapes += [
            Polyline(((0, y), (pad, y), (left, meet)), "symbol"),
            Polyline(((w, y), (w - pad, y), (right, meet)), "symbol"),
        ]
    shapes += [Circle(c - d, cy, r), Circle(c + d, cy, r)]
    return _finish(shapes, w, _pins(lines, w, style), style)


# ── The table ──────────────────────────────────────────────────────────

_BOX = _box(_rect)
_CONTACT = Entry(_poles_nc(_contact), per_line=True, nc=True)
_COIL = Entry(_round(lambda k: k.coil_radius, _nothing), per_line=False)
_CABLE = _cable(dashed=False)
_SHIELDED_CABLE = _cable(dashed=True)

ANSI: Mapping[str, Entry] = MappingProxyType(
    {
        "contact": _CONTACT,
        "power_contact": _CONTACT,
        "overload_contact": _CONTACT,
        "limit_switch": Entry(_poles_nc(_limit), per_line=True, nc=True),
        "temp_switch": Entry(_poles_nc(_temp), per_line=True, nc=True),
        "pushbutton": Entry(_poles_nc(_push), per_line=True, nc=True),
        "mushroom": Entry(_poles_nc(_mushroom), per_line=True, nc=True),
        # The outside advisor of the ladder sheet found no mark for a speed switch on the
        # Tumbler drawings or on the published packages that it compared.
        "speed_switch": _CONTACT,
        "prox": Entry(
            _returned(_poles_nc(_prox), lambda k, nc: k.diamond_half), per_line=True, nc=True
        ),
        "fuse": Entry(_poles(_fuse, link=False), per_line=True, rated=True),
        "breaker": Entry(_poles(_breaker), per_line=True, rated=True),
        "overload": Entry(_poles(_overload), per_line=True, rated=True),
        "terminal": Entry(
            _poles(_terminal, link=False, width=lambda k: 2 * k.terminal_radius, names="marking"),
            per_line=True,
        ),
        # A core of a cable that a sheet draws alone is a slash on its line. A run of cores
        # is a capsule over them, with a slash on each, and a shielded cable's capsule is
        # dashed. The IEC set draws them so too (decisions #229).
        "core": Entry(
            _poles(_core, link=False, width=lambda k: 2 * k.capsule_half, names="marking"),
            per_line=True,
        ),
        "cable": Entry(_evenly(_CABLE), per_line=False, spread=_CABLE),
        "shielded_cable": Entry(_evenly(_SHIELDED_CABLE), per_line=False, spread=_SHIELDED_CABLE),
        "coil": _COIL,
        "lamp": Entry(_round(lambda k: k.coil_radius, _lamp_rays), per_line=False),
        "motor": Entry(_round(lambda k: k.motor_radius, _motor_mark, right=False), per_line=False),
        "valve": Entry(_spans(_valve), per_line=False),
        "horn": Entry(_spans(_horn), per_line=False),
        "transformer": Entry(_transformer, per_line=False),
        "thermocouple": Entry(_spans(_thermocouple), per_line=False),
        # The symbol of a part whose `symbol=` the set does not list (`ferrule.built.BOX`).
        "box": _BOX,
        # The default of a role that has no drawing of its own, and the parts of a module.
        # Step 4 draws a module's parts with the module's block.
        **dict.fromkeys(
            (
                "path",
                "transform",
                "input",
                "source",
                "port",
                "reference",
                "plc_input",
                "plc_output",
                "plc_analog_input",
                "plc_power",
                "hmi",
                "power_supply",
                "disconnect",
            ),
            _BOX,
        ),
    }
)
"""Every symbol of the ANSI set, by the name that a part's `symbol=` gives."""

_IEC_CONTACT = Entry(_poles_nc(_iec_contact), per_line=True, nc=True)
_IEC_COIL = Entry(_iec_coil, per_line=False)

IEC: Mapping[str, Entry] = MappingProxyType(
    {
        # The IEC set draws the ANSI drawing of each symbol that it does not list below.
        # docs/symbols.md says why for each: the drawing is the same in IEC 60617 (a lamp,
        # a motor, a solenoid valve, a horn, a thermocouple and a box), or the ANSI set
        # draws no mark for it either (a speed switch and an overload's contact).
        **ANSI,
        "contact": _IEC_CONTACT,
        "power_contact": Entry(_poles_nc(_iec_power), per_line=True, nc=True),
        "overload_contact": _IEC_CONTACT,
        "limit_switch": Entry(_poles_nc(_iec_limit), per_line=True, nc=True),
        "temp_switch": Entry(_iec_temp_switch, per_line=True, nc=True),
        "pushbutton": Entry(_poles_nc(_iec_push), per_line=True, nc=True),
        "mushroom": Entry(_poles_nc(_iec_mushroom), per_line=True, nc=True),
        "speed_switch": _IEC_CONTACT,
        "prox": Entry(
            _returned(_poles_nc(_iec_prox), lambda k, nc: _sensor_top(nc, k) + 2 * k.sensor_half),
            per_line=True,
            nc=True,
        ),
        "fuse": Entry(_poles(_iec_fuse, link=False), per_line=True, rated=True),
        "breaker": Entry(_poles(_iec_breaker), per_line=True, rated=True),
        "overload": Entry(_poles(_iec_overload), per_line=True, rated=True),
        "terminal": Entry(
            _poles(
                _iec_terminal, link=False, width=lambda k: 2 * k.terminal_radius, names="marking"
            ),
            per_line=True,
        ),
        "coil": _IEC_COIL,
        "transformer": Entry(_iec_transformer, per_line=False),
    }
)
"""Every symbol of the IEC set, by the name that a part's `symbol=` gives."""

SYMBOLS: Mapping[SymbolSet, Mapping[str, Entry]] = MappingProxyType({"ansi": ANSI, "iec": IEC})
"""Every set of symbols, by its name. `Style.symbol_set` names the set that a sheet draws."""

NAMES = frozenset.intersection(*(frozenset(entries) for entries in SYMBOLS.values()))
"""Every `symbol=` that every set lists. The build warns about any other (`symbol-unknown`)."""
