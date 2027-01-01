"""The symbols for the parts of a ladder row, drawn as scene shapes.

A part's `symbol=` names its symbol, such as "coil" or "limit_switch". The
symbols of the ANSI set were drawn for ferrule in the usual ANSI form, and
those of the IEC set in the form of IEC 60617. None is copied from another
symbol library. A comment over the IEC pieces lists the drawings that each
IEC symbol looks like.

`symbol(name, lines, nc)` returns a `Symbol` in its own coordinates. Pin
"in" of line 0 is at (0, 0). The default style has level pages, so line i
runs at y = i * `Style.line_gap`. Current enters each line at pin "in", on
the left. It leaves at pin "out", on the right, at x = `Symbol.width`. A
motor has no "out" pins, and a thermocouple has no "in" pins. `place(symbol, x,
y)` moves a symbol by (x, y).

With a style whose pages are upright, it returns the same symbol on an
upright page, where current enters at the top and line i runs at x = i *
`Style.line_gap`. No symbol is drawn twice. The function of a symbol
returns a `Drawing`, with its lines running to the right. Then
`ferrule.drawing.turned()` turns the drawing to the direction of the style, and
`ferrule.labels` places its texts. No code here asks which way the lines
run.

A symbol says where its text goes, and the sheet says what the text is. Each
`Slot` has a name: "tag", "description", "refs" and "pin", "port" on a box,
"address" on a PLC card, "cable" on a cable, "position" and
"spring" on a selector switch, and "strip" and "screw" on a terminal. A
symbol has a slot for each text that a sheet prints with it, and for no
other. So a PLC card has no "description" slot, and a terminal has no "tag" and
no "pin" slot. `Drawing.names` says which texts a symbol has, and they are the
same on both pages. The entry of a symbol says
whether it prints a rating, and whether it can draw one box over the rows of
a span (`Entry`).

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
span (`Entry.spread`). The box of a PLC card (`Symbol.names` "card") has a
ring on its edge at each terminal, and it prints the PLC address of each
line too.

The symbols are built from a small kit of pieces that several symbols share:
the leads, the posts of a switch or a breaker, a contact's plates and the
slash of a normally closed contact, a switch's blade, the marks hung under a
contact, a round body such as a coil, the poles of one device with the link
between them, a box, the pins, and the earth mark. A symbol with a body of
its own, such as a fuse or a transformer, still uses the kit's leads, poles
and pins. Every size comes from `style.py`, and every pin falls on the grid
of `Style.grid`. The kit is internal, because a project can't add a symbol
of its own (issue #257).
"""

from __future__ import annotations

import copy
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from functools import cache
from itertools import pairwise
from types import MappingProxyType
from typing import Literal, TypeAlias

from ferrule import fonts
from ferrule.drawing import (
    FONTS,
    Drawing,
    Names,
    Pin,
    PinName,
    Slot,
    SlotName,
    Stub,
    StubName,
    Terminals,
    finish,
    ink,
    line_pins,
    line_ys,
    mirrored,
    move,
    slash,
    snap,
    stub_end,
    stub_pin,
    stubbed,
    turned,
)
from ferrule.flow import WAY
from ferrule.labels import CoreTexts, labels_of, name_slots
from ferrule.scene import (
    Arc,
    Box,
    Circle,
    Line,
    Polygon,
    Polyline,
    Rect,
    Shape,
    Side,
    Stroke,
    Text,
    inked,
)
from ferrule.style import STYLE, LabelStyle, Style, SymbolSet, SymbolSizes

Plugs = tuple[tuple[PinName, int, int], ...]
"""How many molded plugs each pin of a symbol goes through, as (pin, line, count)."""

STUBS: tuple[StubName, StubName] = ("earth", "return")
"""Every stub that a symbol can have."""


@dataclass(frozen=True)
class Symbol:
    """A symbol: its shapes, the box of its ink, its width along the path, its pins and its text slots.

    `earth` is None for a symbol with no pin "earth". For any other, it
    holds what the sheet draws when the device's earth pin is used. `ret`
    is the same for pin "return". The shapes include neither. `names` says
    where the symbol prints its pins' names.

    Each pin's `bare` is worked out here, from whether a shape or the
    lead of a stub puts ink at the pin, whatever the maker of the symbol
    wrote. So a symbol that is moved says it again for the new places.
    """

    shapes: tuple[Shape, ...]
    box: Box
    width: float
    pins: tuple[Pin, ...]
    slots: tuple[Slot, ...]
    earth: Stub | None = None
    ret: Stub | None = None
    names: Names = "outside"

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
        slots of each name, in the symbol's coordinates. A slot anchored at
        its end moves left, until it ends `Style.label_gap` left of the
        leftmost of those boxes. It ends twice as far from the word of a
        position, because a word of the stack on the same line would read as
        one text with it. It ends only `Style.text_gap` from a text that
        reads along its line. No level text reads as one with that text, and
        the stack stays by its symbol. The slots of a stub move too.

        The slots anchored at their middle are the stack under a level
        symbol, and they move down as one. The stack starts `Style.text_gap`
        under the lowest of the boxes, however short its texts are, so none
        reads as one text with the names of the pins. A stack that stands
        lower already, under the ink of a tall symbol, stays there.
        """
        stack = [slot for slot in self.slots if slot.clear and slot.anchor == "middle"]
        down = 0.0
        for slot in stack:
            top = fonts.text_box(0, slot.y, "", slot.font, style=style).y
            if texts.get(slot.name):
                boxes = [box for name in slot.clear for box in texts.get(name, ())]
                down = max([down, *(box.y + box.h + style.text_gap - top for box in boxes)])

        gaps = {slot.name: style.text_gap for slot in self.slots if slot.angle}
        gaps["position"] = 2 * style.label_gap

        def moved(slot: Slot) -> Slot:
            if not slot.clear:
                return slot
            if slot.anchor == "middle":
                return slot.moved(0, down)
            assert slot.anchor == "end", slot
            ends = [
                box.x - gaps.get(name, style.label_gap)
                for name in slot.clear
                for box in texts.get(name, ())
            ]
            return replace(slot, x=min(slot.x, *ends)) if ends else slot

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

    def grounded(self, style: Style) -> Symbol:
        """Return the symbol for a ground row that ends at its earth pin.

        The line of the row runs on through the place of the earth mark. So
        a text that is centered under the mark ends left of the line instead.
        """
        if self.earth is None or self.earth.refs.anchor != "middle":
            return self
        found = [slot for slot in (self.earth.description, self.earth.refs) if slot is not None]
        moved = {s.name: replace(s, x=s.x - style.label_gap, anchor="end") for s in found}
        earth = replace(self.earth, description=moved.get("description"), refs=moved["refs"])
        return self.reslotted(self.slots, earth, self.ret)

    def chained(self, style: Style) -> Symbol:
        """Return the symbol with room on an upright page for the links of a `chain()` at its first pins.

        The names of those pins stand over the links, and the stack stands under them, beside the symbol.
        """
        if self.names != "outside" or not labels_of(style).stack_before:
            return self
        stack = dict.fromkeys(("tag", "description", "refs"), style.types["tag"].size)
        down = [-style.text_gap if s.pin == "in" else stack.get(s.name, 0) for s in self.slots]
        slots = tuple(s.moved(0, dy) for s, dy in zip(self.slots, down, strict=True))
        return self.reslotted(slots, self.earth, self.ret)

    def lead(self, line: int) -> float:
        """Return how long the straight lead at pin "in" of line *line* is, or 0 without one."""
        pin, lines = self.pin("in", line), [s for s in self.shapes if isinstance(s, Line)]
        at = [s for s in lines if pin and (s.x1, s.y1) == (pin.x, pin.y)]
        straight = (abs(s.x2 - s.x1 + s.y2 - s.y1) for s in at if s.x1 == s.x2 or s.y1 == s.y2)
        return max(straight, default=0.0)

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


Draw = Callable[[int, bool, Style], Drawing]
"""A function that draws a symbol, from its number of lines, whether it is normally closed, and the style."""

Cores: TypeAlias = Sequence[tuple[str, ...]]
"""What each core in the capsule of a cable prints, such as ("1", "BK")."""

Spread = Callable[[Sequence[float], Style, Cores, int], Drawing]
"""A function that draws a symbol over lines at the given ys, which may stand any distance apart.

Its third argument holds what the core of a cable on each line prints, and the
fourth is how many of the last lines are spare cores. Every other symbol takes
none.
"""


@dataclass(frozen=True)
class Entry:
    """How one symbol is drawn, whether it prints a rating, and whether it spans rows.

    `draw` draws the symbol, with its lines running to the right. `per_line`
    is True for a symbol that repeats on each line, such as a contact. `nc`
    is True for a symbol that has a normally closed form. `symbol()` passes
    False to any other.

    `rated` is True for a symbol that prints the rating of its part above
    its description, such as "5 A" at a fuse.

    `colored` is True for a symbol that prints the color of its part under
    its description, such as "GN" at a lamp. The drawing of the symbol doesn't
    show the color.

    `spread` draws the symbol as one box over the rows of a span, whose
    lines stand as far apart as their rows. It is None
    for a symbol that joins no span. `spread()` calls it.

    `through` draws the symbol with both pins on each line, for a symbol that
    `draw` gives a pin on one side only. It is a motor with a `Return` pin,
    such as a 24 VDC motor, or a thermocouple that a row runs through. It is
    None for every other symbol.

    `partial` is True for a symbol that draws a lead only where its part has a
    pin, such as a transformer with two primary pins and three outputs.

    `outputs` is how many outputs the symbol has a place for when its part
    has a `Return` pin, such as the one wiper of a potentiometer. A part with
    any other number of outputs there is drawn as a plain box.

    `across` draws one body over all the lines, for a symbol that `draw`
    repeats on each line. The part is a load with one end on each line, such
    as a heating element on L1 and L2. A load whose symbol has `per_line` and
    no `across` is drawn as a plain box there.
    """

    draw: Draw
    per_line: bool
    nc: bool = False
    rated: bool = False
    colored: bool = False
    spread: Spread | None = None
    through: Draw | None = None
    partial: bool = False
    outputs: int = 0
    across: Draw | None = None


@cache
def symbol(
    name: str,
    lines: int = 1,
    nc: bool = False,
    style: Style = STYLE,
    labels: LabelStyle = STYLE.labels,
    plugs: Plugs = (),
    through: bool = False,
    terminals: Terminals | None = None,
    loop: int | None = None,
    ends: bool = False,
) -> Symbol:
    """Return symbol *name* on *lines* lines, in its own coordinates, from the set that *style* names.

    *nc* is True for the normally closed form of a contact or a switch. A
    name that the set does not list returns the set's symbol "box". The
    lines of the symbol run the way that `Style.circuits` says. *plugs* puts
    a chevron at a pin for each molded plug that it goes through
    (`plugged()`). *through* is True for a part that the lines
    go through. Every symbol then has both pins on each line (`Entry.through`).
    *terminals* lists the pins of the part. A PLC card draws a terminal only
    at these pins. A symbol whose entry has `Entry.partial`, such as a
    transformer or a potentiometer, draws a lead only there. None stands for
    every pin. No other symbol reads it. *loop* is the number of the one line that a
    sensor's window goes around. The other lines run straight past, and None
    puts the window around every line. *ends* is True for a part where two
    lines or more end, such as a coil on L1 and L2. The symbol then has one
    body over the lines (`Entry.across`), and no lead on its right.

    The slots stand where *labels* says, whatever `style.labels` holds.
    `ferrule.grid` passes `style.labels`.
    """
    if style.labels != labels:
        style = replace(style, labels=labels)
    found = entry(name, style.symbol_set)
    draw = (found.through or found.draw) if through else found.draw
    if ends and found.per_line:
        draw = found.across or _BOX.draw
    drawing = draw(max(lines, 1) if loop is None else 1, nc and found.nc, style)
    if loop is not None:
        ys, w = line_ys(lines, style), drawing.width
        straight = [Line(0, y, w, y) for i, y in enumerate(ys) if i != loop]
        around = [move(shape, 0, ys[loop]) for shape in drawing.shapes]
        drawing = finish([*straight, *around], w, line_pins(ys, w), style)
    # The build names no pin of a part when the row has a mistake there. Every lead stays then.
    # A thermocouple has its only leads on its right, and `through` moves them to its left.
    ends = ends and any(pin.name == "in" for pin in drawing.pins)
    if (found.partial or ends) and terminals:
        drawing = _without_leads(drawing, terminals, style)
    return _symbol(drawing, plugs, style, terminals)


def _without_leads(drawing: Drawing, terminals: Terminals, style: Style) -> Drawing:
    """Return *drawing* with only the pins of *terminals*, and no lead at any other pin.

    Each winding of a US transformer then runs from its own first lead to its
    own last, so that a lead in the middle is always a tap.
    """
    kept = [pin for pin in drawing.pins if (pin.name, pin.line) in terminals]
    gone = {(pin.x, pin.y) for pin in drawing.pins if pin not in kept}

    def goes(shape: Shape) -> bool:
        """Say whether *shape* is the lead of a pin that goes, or a loop past the last lead of its winding."""
        match shape:
            case Line():
                return not gone.isdisjoint({(shape.x1, shape.y1), (shape.x2, shape.y2)})
            case Polyline():
                return not gone.isdisjoint({shape.points[0], shape.points[-1]})
            case Arc():
                side = "in" if shape.cx < drawing.width / 2 else "out"
                ys = [pin.y for pin in kept if pin.name == side]
                return len(ys) > 1 and not min(ys) < shape.cy < max(ys)
        return False

    shapes = [shape for shape in drawing.shapes if not goes(shape)]
    found = finish(shapes, drawing.width, kept, style, drawing.names)
    return replace(found, leads=drawing.leads, cores=drawing.cores)


@cache
def spread(
    name: str,
    ys: tuple[float, ...],
    style: Style,
    labels: LabelStyle = STYLE.labels,
    cores: tuple[tuple[str, ...], ...] = (),
    spares: int = 0,
    plugs: Plugs = (),
    terminals: Terminals | None = None,
) -> Symbol:
    """Return symbol *name* as one box over lines at *ys*, which may stand any distance apart.

    That is the box of a span, whose lines are rows of their own heights,
    or the capsule of a cable over its cores. *ys*
    holds how far each line stands across the lines from the first. *cores*
    holds what the core of a cable on each line prints, and its last *spares*
    lines are spare cores. *plugs* puts a chevron at a pin for each molded plug that it
    goes through (`plugged()`), such as where an extension's plug meets a
    bulkhead's receptacle. *terminals* is as in `symbol()`. Raise
    `LookupError` when the entry of *name* in the set has no `Entry.spread`.
    """
    if style.labels != labels:
        style = replace(style, labels=labels)
    draw = entry(name, style.symbol_set).spread
    if draw is None:
        raise LookupError(f"the entry of {name!r} in the set has no spread, so it spans no rows")
    return _symbol(draw(ys, style, cores, spares), plugs, style, terminals)


@dataclass(frozen=True)
class Picture:
    """The ink of a contact on a line of text. Its line runs to the right from x = 0 to `width`, at y = 0."""

    shapes: tuple[Shape, ...]
    width: float


def picture(name: str, nc: bool, style: Style) -> Picture:
    """Return the ink of contact *name* on one line, with its blade on the left pin and over the line.

    The left pin of a changeover contact is its common, so the blade hangs
    there. The rows draw an IEC contact with its blade on the other pin
    (`HINGES`), and the blade of a closed one under the line. So the picture
    of an IEC contact is mirrored, and that of a closed one is upside down
    too. The mark of a timed contact turns with its blade, because the arc
    shows which way the blade is slow. *style* has level pages.
    """
    drawn = symbol(name, 1, nc, style, style.labels)
    shapes = drawn.shapes
    if entry(name, style.symbol_set).nc and HINGES[style.symbol_set] == "out":
        shapes = tuple(mirrored(shape, drawn.width, nc, style) for shape in shapes)
    return Picture(shapes, drawn.width)


def _symbol(
    drawing: Drawing, plugs: Plugs, style: Style, terminals: Terminals | None = None
) -> Symbol:
    """Return *drawing* as a symbol on a page of *style*: turned, with the slots of its texts and its *plugs*.

    A PLC card gets its *terminals* first (`_faced`).
    """
    if drawing.names == "card":
        drawing = _faced(drawing, terminals, style)
    drawn = turned(drawing, style)
    rules = labels_of(style)
    slots = rules.slots(drawn, style)
    earth, ret = (rules.stub(drawn, name, slots, style) for name in STUBS)
    pins = (*drawn.pins, *(stub_pin(name, lead, style) for name, lead in drawn.leads.items()))
    found = Symbol(drawn.shapes, drawn.box, drawn.width, pins, slots, earth, ret, drawn.names)
    return plugged(found, plugs, style) if plugs else found


def entry(name: str, symbol_set: SymbolSet = "ansi") -> Entry:
    """Return the entry of symbol *name* in *symbol_set*, or the entry of "box" if the set does not list it."""
    entries = SYMBOLS[symbol_set]
    return entries.get(name) or entries["box"]


def stubs(name: str, lines: int, style: Style) -> frozenset[StubName]:
    """Return the stubs that symbol *name* on *lines* lines has a pin for: "earth", "return", both or none."""
    found = symbol(name, lines, style=style)
    return frozenset(pin for pin in STUBS if found.stub(pin) is not None)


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


def stub_mark(pin: Pin, style: Style = STYLE) -> list[Shape]:
    """Return the stub that leaves *pin*, and the earth mark at its end when the pin is "earth".

    The stub of any other pin ends free, at the name of a return, and stops
    short of its end (`Style.free_end`).
    """
    dx, dy = pin.step
    ex, ey = stub_end(pin, style)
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


def place(sym: Symbol, x: float, y: float, style: Style = STYLE) -> Symbol:
    """Return *sym* moved so that the start of line 0 is at (x, y).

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


# ── Names ──────────────────────────────────────────────────────────────

Mark = Literal["name", "arrow", "return", "earth"]
"""What stands at a name.

That is nothing, an arrow for a line that goes on to another sheet, a
terminal for a pin that is drawn elsewhere, or an earth mark.
"""

_ACROSS: dict[Side, Side] = {"left": "right", "right": "left", "top": "bottom", "bottom": "top"}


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
    turned: bool = False,
    under: bool = False,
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

    With *turned*, the texts at the end of a line that runs up or down
    read along the line when `Style.types` says so for a name of kind
    "rail". The name and then its references then stand past the end of the
    line, in line with it. The texts at a level line stay level.

    With *under*, the texts stand under the lines, level and centered on
    them. No line may leave the name down the page then.

    A name of several lines has a bracket between its lines and its
    text, when the lines stand side by side along the text's side. With
    *mark* "arrow", each line has an arrow along it that points the way
    the current runs, which is to the right or down the page. With
    "return", each line has a terminal. With "earth", each line turns
    down the page to an earth mark, `Style.earth_stub` from its end.
    """
    side = "bottom" if under else _name_side(sides)
    angle = 0.0
    if turned and sides in (frozenset({"top"}), frozenset({"bottom"})):
        angle = labels_of(style).angle("rail", style)
        if angle:
            side = _ACROSS[min(sides)]
    dx, dy = WAY[side]
    length, half, gap = style.arrow_length, style.arrow_width / 2, style.label_gap
    shapes: list[Shape] = []
    # How far the marks reach from the ends of the lines toward the text.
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
            base = (x, y) if out else (x - ax * length, y - ay * length)
            tip = (base[0] + ax * length, base[1] + ay * length)
            shapes.append(
                Polygon(
                    (
                        (base[0] - ay * half, base[1] - ax * half),
                        (base[0] + ay * half, base[1] + ax * half),
                        tip,
                    ),
                    "line",
                    fill=True,
                )
            )
            if (ax, ay) in ((dx, dy), (-dx, -dy)):
                reach = length
            else:
                reach = half
                way = length / 2 if out else -length / 2
                slide = (ax * way, ay * way)
        elif mark == "return":
            r = style.sizes.terminal_radius
            shapes.append(Circle(x + dx * r, y + dy * r, r))
            reach = 2 * r
        elif mark == "earth":
            foot = y + style.earth_stub
            shapes += [Line(x, y, x, foot, "line"), *earth_mark(x, foot, style)]
            # A text under the mark stands clear of it. A text beside the line needs no room.
            reach = dy * (style.earth_stub + style.earth_extent[0])
    xs, ys = [x for x, _ in offsets], [y for _, y in offsets]
    level = side in ("top", "bottom")
    spread = (max(xs) - min(xs)) if level else (max(ys) - min(ys))
    if len(offsets) > 1 and spread > 0:
        # A bracket across the lines, with a tick back toward each end of it.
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
    cx, cy = (min(xs) + max(xs)) / 2 + slide[0], (min(ys) + max(ys)) / 2 + slide[1]
    # The middle of the edge of the marks that the text stands beside.
    edge = (
        {-1: min(xs), 0: cx, 1: max(xs)}[dx] + dx * reach,
        {-1: min(ys), 0: cy, 1: max(ys)}[dy] + dy * reach,
    )
    back = WAY[_ACROSS[side]]
    pins = tuple(Pin("in", i, x, y, back) for i, (x, y) in enumerate(offsets))
    drawn = shapes or [Line(min(xs), min(ys), max(xs), max(ys))]
    return Symbol(
        tuple(shapes), ink(drawn, style), 0.0, pins, name_slots(side, edge, style, beside, angle)
    )


# ── The kit ────────────────────────────────────────────────────────────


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


def _ring(ys: list[float], w: float, r: float, right: bool = True) -> tuple[list[Shape], float]:
    """Return a circle of radius *r* centered on the lines, with a lead from each line, and its center's y.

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


def _bent(
    ys: list[float], w: float, r: float, pad: float, right: bool
) -> tuple[list[Shape], float]:
    """Return a ring of radius *r* centered on the lines, with a lead from the left of each line, and its center's y.

    When the ring reaches each line within 65° above or below its middle,
    each lead runs level to the ring. Otherwise each lead that is off the
    middle runs *pad* along its line and then bends to meet the ring. The
    outer leads meet the ring 60° above and 60° below its middle. The leads
    between them meet the ring in the order of the lines, at heights spread
    evenly between those two. When *right* is True, the same leads run from
    the right of each line too, mirrored. An IEC transformer bends its leads
    the same way, but each one that would meet a ring past 60°.
    """
    c = w / 2
    cy = (ys[0] + ys[-1]) / 2
    reach = (ys[-1] - ys[0]) / 2
    # The ring of a motor reaches its outer lines at 63°. A bend to 60° there would be half a
    # pen high, and it would look like a slip.
    level = reach <= r * math.sin(math.radians(65))
    fit = 1 if level else r * math.sin(math.radians(60)) / reach
    shapes: list[Shape] = []
    for y in ys:
        meet = y if fit == 1 else cy + (y - cy) * fit
        left = c - math.sqrt(r * r - (meet - cy) ** 2)
        if meet == y:
            shapes.append(Line(0, y, left, y))
            if right:
                shapes.append(Line(w - left, y, w, y))
        else:
            shapes.append(Polyline(((0, y), (pad, y), (left, meet)), "symbol"))
            if right:
                shapes.append(Polyline(((w - left, meet), (w - pad, y), (w, y)), "symbol"))
    shapes.append(Circle(c, cy, r))
    return shapes, cy


Pole = Callable[[float, float, Style], list[Shape]]
"""A function that draws one pole on the line at y, from 0 to the width w."""

PoleNC = Callable[[float, float, bool, Style], list[Shape]]
"""A pole with a normally closed form, drawn closed when its third argument is True."""

Links = Callable[[list[float], float, SymbolSizes], list[Shape]]
"""A function that draws the links between the poles on the lines at the given ys, for the width w."""


def _poles(
    pole: Pole,
    link: bool | Links = True,
    width: Callable[[SymbolSizes], float] = lambda k: k.width,
    names: Names = "outside",
) -> Draw:
    """Return a symbol that repeats *pole* on each line, with a dashed link between the poles.

    *link* is False for no link, or a function that draws the links, on one
    line too.
    *width* returns the least width of a pole, which the grid rounds up.
    *names* says where the symbol prints its pins' names.
    """

    def draw(lines: int, nc: bool, style: Style) -> Drawing:
        k = style.sizes
        w = snap(width(k), style)
        ys = line_ys(lines, style)
        shapes: list[Shape] = []
        for y in ys:
            shapes += pole(y, w, style)
        if callable(link):
            shapes += link(ys, w, k)
        elif link and lines > 1:
            c = w / 2
            shapes.append(Line(c, ys[0] - k.link_reach, c, ys[-1] + k.link_reach, "link"))
        return finish(shapes, w, line_pins(ys, w), style, names)

    return draw


def _poles_nc(pole: PoleNC, link: bool | Links = True) -> Draw:
    """Return a symbol that repeats *pole*, which has a normally closed form, on each line."""

    def draw(lines: int, nc: bool, style: Style) -> Drawing:
        return _poles(lambda y, w, st: pole(y, w, nc, st), link)(lines, nc, style)

    return draw


def _between(half: Callable[[SymbolSizes], float]) -> Links:
    """Return a function that links each pole to the next, and draws nothing through a pole.

    *half* returns how far a pole reaches over and under its line.
    """

    def links(ys: list[float], w: float, k: SymbolSizes) -> list[Shape]:
        return [Line(w / 2, a + half(k), w / 2, b - half(k), "link") for a, b in pairwise(ys)]

    return links


Contact = Callable[[float, bool, SymbolSizes], tuple[list[Shape], float]]
"""A function that draws a contact with a blade on the line at 0, for the width w.

It returns the y of the middle of the blade too.
"""

Actuator = Callable[[float, float, SymbolSizes], list[Shape]]
"""A function that draws the actuator of a switch at (x, y), where its stem ends."""


def _switch(
    contact: Contact,
    mark: Actuator | None = None,
    up: Callable[[SymbolSizes], float] | None = None,
) -> Entry:
    """Return the entry of a switch: *contact* on each line, a link from the first blade to the last, and one *mark*.

    One actuator works all the blades, so *mark* stands there once. In the US
    set, it hangs from the last blade on a stem. In the IEC set, it stands over
    the first blade on a dashed link, and *up* returns the length of the link.
    """

    def draw(lines: int, nc: bool, style: Style) -> Drawing:
        k = style.sizes
        w = snap(k.width, style)
        x, ys = w / 2, line_ys(lines, style)
        one, mid = contact(w, nc, k)
        last = ys[-1] + mid
        shapes = [move(piece, 0, y) for y in ys for piece in one]
        if lines > 1:
            shapes.append(Line(x, mid, x, last, "link"))
        if mark is not None and up is not None:
            shapes += [Line(x, mid, x, mid - up(k), "link"), *mark(x, mid - up(k), k)]
        elif mark is not None:
            foot = last + 2 * k.sensor_half
            shapes += [Line(x, last, x, foot), *mark(x, foot, k)]
        return finish(shapes, w, line_pins(ys, w), style)

    return Entry(draw, per_line=False, nc=True)


def _rect(ys: list[float], w: float, style: Style) -> list[Shape]:
    """Return a box from 0 to *w* across the lines at *ys*."""
    h = style.sizes.box_half_height
    return [Rect(0, ys[0] - h, w, ys[-1] - ys[0] + 2 * h)]


Body = Callable[[float, float, float, Style], list[Shape]]
"""A function that draws inside a ring, from the ring's middle x, its center's y and its radius."""


def _round(
    smallest: Callable[[SymbolSizes], float],
    body: Body,
    right: bool = True,
    earth: bool = False,
) -> Draw:
    """Return a round symbol, such as a coil, that grows with its lines.

    *smallest* returns its smallest radius. *right* is False for a symbol
    with no pin on its right, such as a three-phase motor. *earth* is True
    for a symbol with pin "earth" on its bottom, such as any motor. Its
    width is an even number of grid steps, so that the pin, under the
    middle of the ring, is on the grid.

    In a style with a look, the ring of a symbol with pin "earth" depends
    on the number of its lines, and not on how far apart a page spreads
    them. It is the smallest ring on up to three lines, so every three-phase
    motor has one size. Each line past the third adds half of the smallest
    ring to it. That ring reaches lines at the normal gap. The lead of each
    line that it does not reach bends in to meet it (`_bent`). The earth pin
    stands below the ring and below every line.
    """

    def draw(lines: int, nc: bool, style: Style) -> Drawing:
        k = style.sizes
        ys = line_ys(lines, style)
        half = (ys[-1] - ys[0]) / 2
        if style.look is not None and earth:
            r = smallest(k) * max(1, (lines - 1) / 2)
            bends = lines <= 3 or half >= r
        else:
            r, bends = max(smallest(k), half + k.round_margin), False
        w = max(k.width, 2 * (r + k.round_pad))
        w = 2 * snap(w / 2, style) if earth else snap(w, style)
        shapes, cy = _bent(ys, w, r, k.round_pad, right) if bends else _ring(ys, w, r, right)
        shapes += body(w / 2, cy, r, style)
        found = finish(shapes, w, line_pins(ys, w, out=right), style)
        foot = max(cy + r, ys[-1] + k.round_margin)
        return stubbed(found, "earth", cy + r, style, foot) if earth else found

    return draw


def _motor(phases: str = "") -> Entry:
    """Return a motor: a ring with an "M", *phases* such as "3~" under the "M", and pin "earth".

    Only a motor with a `Return` pin has pin "out" (`Entry.through`).
    """
    body = _motor_mark(phases)
    draw, through = (
        _round(lambda k: k.motor_radius, body, right, earth=True) for right in (False, True)
    )
    return Entry(draw, per_line=False, through=through)


Span = Callable[[list[float], float, Style], list[Shape]]
"""A function that draws a body across the lines at the given ys, from 0 to the width w."""


def _spans(body: Span, names: Names = "outside") -> Draw:
    """Return a symbol whose *body* spans every line, with a pin at each end of each line.

    *names* says where the symbol prints its pins' names.
    """
    return _evenly(_spread(body, names))


def _evenly(spread: Spread) -> Draw:
    """Return a symbol that *spread* draws over lines one line gap apart."""

    def draw(lines: int, nc: bool, style: Style) -> Drawing:
        return spread(line_ys(lines, style), style, (), 0)

    return draw


def _spread(body: Span, names: Names = "outside") -> Spread:
    """Return a symbol whose *body* spans lines at any ys, with a pin at each end of each line.

    It draws no spare core, so it takes none.
    """

    def spread(ys: Sequence[float], style: Style, cores: Cores, spares: int) -> Drawing:
        assert not cores and not spares, "only a cable draws cores"
        w = snap(style.sizes.width, style)
        shapes = body(list(ys), w, style)
        return finish(shapes, w, line_pins(ys, w), style, names)

    return spread


def _box(body: Span, names: Names = "inside") -> Entry:
    """Return the entry of a box: *body* over every line, each pin's name inside, and a spread for a span."""
    spread = _spread(body, names)
    return Entry(_evenly(spread), per_line=False, spread=spread)


def _faced(drawing: Drawing, terminals: Terminals | None, style: Style) -> Drawing:
    """Return the box *drawing* of a PLC card with a terminal at each pin of *terminals*, or at every pin.

    A terminal is an open ring. The line ends at the ring, and the edge of
    the box runs through its middle and stops at the ring on each side. A
    pin is at the outer side of its ring. So an edge that has pins stands
    one radius in from them. Every other shape of *drawing* is left out.
    """
    r = style.sizes.terminal_radius
    pins = [p for p in drawing.pins if terminals is None or (p.name, p.line) in terminals]
    left, right = r, drawing.width - r
    top, bottom = drawing.box.y, drawing.box.y + drawing.box.h
    # The outline runs from the top left corner to the right, and back up the left edge.
    pieces = [[(left, top), (right, top)]]
    for pin in sorted((p for p in pins if p.name == "out"), key=lambda p: p.y):
        pieces[-1].append((right, pin.y - r))
        pieces.append([(right, pin.y + r)])
    pieces[-1] += [(right, bottom), (left, bottom)]
    for pin in sorted((p for p in pins if p.name == "in"), key=lambda p: -p.y):
        pieces[-1].append((left, pin.y + r))
        pieces.append([(left, pin.y - r)])
    if len(pieces) == 1:
        outline: list[Shape] = [Rect(left, top, right - left, bottom - top)]
    else:
        # The last piece ends where the first one starts, so the two are one line.
        first, *others = pieces
        others[-1] += first
        outline = [Polyline(tuple(points), "symbol") for points in others]
    rings = [Circle(left if p.name == "in" else right, p.y, r) for p in pins]
    shapes = (*outline, *rings)
    held = tuple((p.name, p.line) for p in pins)
    return replace(drawing, shapes=shapes, box=ink(shapes, style), terminals=held)


# ── Poles ──────────────────────────────────────────────────────────────


def _contact(y: float, w: float, nc: bool, style: Style) -> list[Shape]:
    k = style.sizes
    c = w / 2
    shapes = _leads(y, w, c - k.plate_half_gap, c + k.plate_half_gap)
    return shapes + _plates(c, y, k.plate_half_gap, k.plate_half_height, nc, k)


# Square D Wiring Diagram Book 0140CT9201, table 1, p. 1. The limit, float,
# pressure and flow switches share a blade, and the last three a rod. The NO
# blade falls toward the actuator, and the NC blade rests on top of the fixed
# post. Capital X JIC 132–139 shows the same motion.
def _blade(y: float, w: float, nc: bool, k: SymbolSizes, way: int = 1) -> tuple[list[Shape], float]:
    """Return a US switch on the line at y, with its blade last, and the y of the middle of the blade.

    *way* is 1 for the blade that the comment above describes, and -1 for the same blade upside down.
    """
    c, post, r = w / 2, k.post, k.post_radius
    # A tangent touches the post even when the pen or grid changes size.
    run = 2 * post - r
    drop = k.blade_tilt
    if nc:
        # A custom style may make the posts touch. In that case the blade
        # lies across their tops like a pushbutton bridge.
        if run <= r:
            rest = y - way * r
            return _posts(y, w, k) + [Line(c - post, rest, c + post, rest)], rest
        drop = -2 * post * r / math.sqrt(run * run - r * r)
    drop *= way
    blade = Line(c - post + r, y, c + post + r, y + drop)
    return _posts(y, w, k) + [blade], y + drop * (post - r) / (2 * post)


def _us_contact(w: float, nc: bool, k: SymbolSizes) -> tuple[list[Shape], float]:
    """Return the contact of a US process switch or timer."""
    return _blade(0, w, nc, k)


def _limit(w: float, nc: bool, k: SymbolSizes) -> tuple[list[Shape], float]:
    """Return a US limit switch: a blade with a wedge on its lower side.

    The short side of the wedge stands on the middle of the blade, as in LS1
    of Tumbler sheet 4. There it is clear of the post under a closed blade.
    """
    shapes, mid = _blade(0, w, nc, k)
    return shapes + [_wedge(shapes[-1], 1 / 2, k)], mid


def _wedge(blade: Shape, at: float, k: SymbolSizes) -> Shape:
    """Return the wedge of a limit switch: under a US *blade*, and over an IEC one.

    It starts at the hinge of the blade. Its short side stands square on the
    blade, as in the table that `_blade` cites. *at* is the place of the short
    side, as a share of the blade from the hinge.
    """
    assert isinstance(blade, Line)
    dx, dy = blade.x2 - blade.x1, blade.y2 - blade.y1
    foot = (blade.x1 + at * dx, blade.y1 + at * dy)
    reach = k.wedge_height / math.hypot(dx, dy)
    tip = (foot[0] - reach * dy, foot[1] + reach * dx)
    return Polyline(((blade.x1, blade.y1), tip, foot), "symbol")


def _ball(x: float, top: float, k: SymbolSizes) -> list[Shape]:
    r = k.post / 2
    return [Circle(x, top + r, r)]


def _diaphragm(x: float, top: float, k: SymbolSizes) -> list[Shape]:
    # The diaphragm spans 120 degrees, so its rise is half a module.
    radius = k.blade_tilt
    cy = top + radius
    half = radius * math.sin(math.radians(60))
    return [
        Arc(x, cy, radius, 210, 330),
        Line(x - half, top + radius / 2, x + half, top + radius / 2),
    ]


def _vane(x: float, top: float, k: SymbolSizes) -> list[Shape]:
    return [
        Polygon(
            ((x, top), (x, top + k.sensor_half), (x + k.plate_half_height, top + k.sensor_half))
        )
    ]


def _heat(x: float, top: float, k: SymbolSizes) -> list[Shape]:
    """Return the thermal element of a US temperature switch: a line with two steps."""
    left, right = x - k.element_step_half, x + k.element_step_half
    middle, foot = top + k.element_step, top + 2 * k.element_step
    steps = ((x, top), (right, top), (right, middle), (left, middle), (left, foot))
    return [Polyline(steps, "symbol")]


# The marks of the timed contacts, "Contact action retarded after coil is: Energized,
# Deenergized", from table 1 of the Square D book that `_blade` cites. Rockwell Automation's
# "A Global Reference Guide for Reading Schematic Diagrams", page 3, "Time Delay Contacts",
# draws the same four. The mark tells the delay, and never whether the contact is NO or NC.
def _fork(x: float, top: float, k: SymbolSizes) -> list[Shape]:
    """Return the mark of an on-delay: the stem parts in two, like the tail of an arrow."""
    foot, half = top + k.delay_head, k.delay_half
    return [Polyline(((x - half, foot), (x, top), (x + half, foot)), "symbol")]


def _arrowhead(x: float, top: float, k: SymbolSizes) -> list[Shape]:
    """Return the mark of an off-delay: the stem ends in an arrowhead that points away from the blade."""
    foot, half = top + k.delay_head, k.delay_half
    head = Polyline(((x - half, top), (x, foot), (x + half, top)), "symbol")
    return [Line(x, top, x, foot), head]


# Capital X IEC 196–199 and 202–203, and QElectroTech's niv_liquide_no,
# pressostat_no and debit_fluide_no. The actuators stand to the left of
# the upright blade. The dashed link meets the middle of that blade.
def _actuator_half(k: SymbolSizes) -> float:
    # The actuator is a module and a half across.
    return 1.5 * k.sensor_half


def _level(x: float, edge: float, k: SymbolSizes) -> list[Shape]:
    # Two arcs meet at the tips of the float. Its rod ends above the top arc.
    half = _actuator_half(k)
    r = 5 * half / 4
    angle = math.degrees(math.asin(4 / 5))  # half / r, also when a style makes both 0
    cy = edge - half
    return [
        Arc(x + r - half / 2, cy, r, 180 - angle, 180 + angle),
        Arc(x - r + half / 2, cy, r, -angle, angle),
        Line(x - half / 2, cy, x - half / 2 - k.hang, cy),
    ]


def _sensed(letter: str) -> Actuator:
    """Return a box with *letter* in it: "P" for pressure, and "θ" for temperature."""

    def mark(x: float, edge: float, k: SymbolSizes) -> list[Shape]:
        half = _actuator_half(k)
        return [
            Rect(x - half, edge - 2 * half, 2 * half, 2 * half),
            Text(x, edge - half + k.sensor_half, letter, "mark", "middle"),
        ]

    return mark


def _sensor(x: float, edge: float, k: SymbolSizes) -> list[Shape]:
    """Return the mark of an IEC proximity switch: a diamond with two bars across it."""
    half = _actuator_half(k)
    y, bar = edge - half, half / 3
    return [
        Polygon(((x, y - half), (x + half, y), (x, y + half), (x - half, y))),
        Line(x - 2 * bar, y - bar, x + 2 * bar, y - bar),
        Line(x - 2 * bar, y + bar, x + 2 * bar, y + bar),
    ]


def _paddle(x: float, edge: float, k: SymbolSizes) -> list[Shape]:
    half = _actuator_half(k)
    return [
        Rect(x - half, edge - 2 * half, 2 * half, 2 * half),
        Line(x - half, edge, x - half, edge + k.hang),
    ]


# QElectroTech's act_thermique_nf_esclave and con_centrifuge_no draw the next two marks.
def _thermal(x: float, edge: float, k: SymbolSizes) -> list[Shape]:
    """Return the mark of the contact of an IEC overload: the step of `_iec_overload`, toward the contact."""
    s, half = k.thermal_step, 2 * k.thermal_step
    foot = edge - s
    step = ((x - half, foot), (x - s, foot), (x - s, edge), (x + s, edge), (x + s, foot))
    return [Polyline((*step, (x + half, foot)), "symbol")]


def _governor(x: float, edge: float, k: SymbolSizes) -> list[Shape]:
    """Return the mark of an IEC speed switch: a centrifugal governor.

    Two arms run back from the end of the link, and each has a ball at its end.
    """
    half, r = 2 * k.sensor_half, k.post_radius
    ball = edge - r
    top = ball - _actuator_half(k)
    # Each arm ends at the edge of its ball.
    angle = math.atan2(ball - top, half)
    reach, foot = half - r * math.cos(angle), ball - r * math.sin(angle)
    arms = ((x - reach, foot), (x, top), (x + reach, foot))
    return [
        Line(x, edge, x, top, "link"),
        Polyline(arms, "symbol"),
        Circle(x - half, ball, r),
        Circle(x + half, ball, r),
    ]


def _pushed(x: float, edge: float, k: SymbolSizes) -> list[Shape]:
    """Return the head of an IEC pushbutton: a bar with a tail at each end, toward the contact."""
    a, foot = k.push_half, edge + k.push_tail
    return [Polyline(((x - a, foot), (x - a, edge), (x + a, edge), (x + a, foot)), "symbol")]


def _dome(x: float, edge: float, k: SymbolSizes) -> list[Shape]:
    """Return the mushroom head of an IEC pushbutton: a half circle on a bar.

    An emergency stop draws it, and so does a momentary mushroom button such as the GCX3221.
    """
    r = k.dome_radius
    return [Arc(x, edge, r, 180, 360), Line(x - r, edge, x + r, edge)]


def _pedal(x: float, edge: float, k: SymbolSizes) -> list[Shape]:
    """Return the pedal of an IEC foot switch: a sloped bar with a short heel at its far end.

    The source is Capital X 225/175 and 225/176. The link meets the middle of the bar.
    """
    a = k.push_half
    return [
        Polyline(((x - a, edge + a / 2), (x + a, edge - a / 2), (x + a / 2, edge - a)), "symbol")
    ]


def _latched(x: float, edge: float, k: SymbolSizes) -> list[Shape]:
    """Return the head of an IEC pushbutton that stays where it is pushed, with a notch halfway along its link.

    The source is the IEC column of Siemens B.5, p. 366, "Switch, NO contact
    by pressing". Capital X 225/131 and 225/132 draw the same.
    """
    d = k.detent
    top, bar = edge - d, edge - d - k.push_link / 2
    notch = ((x, edge), (x + d, edge - d / 2), (x, top))
    return [Polyline(notch, "symbol"), Line(x, top, x, bar, "link"), *_pushed(x, bar, k)]


# Half the angle of the arc on an IEC timed contact, in degrees. The arcs of LADT and LADR are
# about 45 across and 17 deep, which is 75 degrees to each side.
_DELAY_SWEEP = 75


# IEC 60617, by the drawings of three makers. Schneider Electric, "IEC Type Industrial Control
# Relays", class 8501, 04/01, page 8: LADT is on-delay and LADR off-delay. ABB, "Time relays
# CT-C, CT-S, CT-D", page 37: CT-ERS is on-delay and CT-ARS off-delay. Rockwell Automation's
# guide, page 3, column "International / British". They agree on one rule: the contact is slow
# to move from the arc toward the center of the arc. A blade moves down when its coil turns on,
# in both of its forms, so an on-delay has the center of its arc under the arc, and an off-delay
# over it. Only the curve of the arc tells the two apart. The arc can move to the other side of
# the contact and means the same, as long as it is not mirrored. An off-delay that is mirrored
# becomes an on-delay. Sam ruled that both marks stand over the contact.
def _iec_timed(dome: bool) -> Entry:
    """Return the entry of an IEC timed contact: a contact with an arc over it, on a double line.

    The arc of an on-delay is a dome over the contact. That of an off-delay
    is a dish, and opens away from the contact. The sources are Capital X
    225/113 to 116, Siemens B.5, pp. 347 and 349, and QElectroTech's
    con_simple_tmp_t and con_simple_tmp_r.
    """

    def draw(lines: int, nc: bool, style: Style) -> Drawing:
        k = style.sizes
        w = snap(k.width, style)
        ys = line_ys(lines, style)
        blade, (x, mid), (tip_x, tip_y) = _lean(0, w, nc, k)
        shapes = [move(piece, 0, y) for y in ys for piece in blade]
        if lines > 1:
            shapes.append(Line(x, mid, x, ys[-1] + mid, "link"))
        # The double line is no wider than the arc that it meets.
        r, half = k.delay_radius, min(k.sensor_bar_gap, k.delay_radius)
        # The arc clears the line too, because the double line of one form crosses the gap in it.
        top = min(mid, 0) - k.delay_reach
        slope = (tip_y - mid) / (tip_x - x)
        # The arc and the double line meet at the crown of a dome and at the bottom of a dish. The
        # tips of a dish are as high as the crown of a dome.
        cy = top + r if dome else top - r * math.cos(math.radians(_DELAY_SWEEP))
        out = -1 if dome else 1
        at_arc = cy + out * math.sqrt(r * r - half * half)
        shapes += [
            Line(x + side * half, mid + side * half * slope, x + side * half, at_arc)
            for side in (-1, 1)
        ]
        middle = 90 * out % 360
        shapes.append(Arc(x, cy, r, middle - _DELAY_SWEEP, middle + _DELAY_SWEEP))
        return finish(shapes, w, line_pins(ys, w), style)

    # One timer moves all the blades, so the mark is no part of a pole that repeats on each line.
    return Entry(draw, per_line=False, nc=True)


def _push(y: float, w: float, nc: bool, style: Style, head: bool = False) -> list[Shape]:
    """Return a pushbutton as Square D draws it: a bridge across two posts and a push rod up from it.

    The source is Table 1, "Push buttons – momentary contact", of Square D's
    Wiring Diagram Book.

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


def _lever(c: float, foot: float, top: float, way: int, k: SymbolSizes) -> list[Shape]:
    """Return the lever of a selector switch: a rod from (c, foot) up to (c, top), and an arrow from there.

    *way* is -1 for a lever that leans left, 1 for one that leans right and
    0 for one that points up.
    """
    tip = (c + way * k.lever, top - k.lever)
    # One step along the lever, and the middle of the base of its arrowhead, where the lever ends.
    long = math.hypot(way, 1)
    dx, dy = way / long, -1 / long
    base = (tip[0] - dx * k.lever_head, tip[1] - dy * k.lever_head)
    return [Line(c, foot, c, top), Line(c, top, *base), _head(tip, dx, dy, k.lever_head)]


# How far an arrowhead reaches to each side, for its length. Measured on the lever of a selector
# in the table "Selectors" of Square D's Wiring Diagram Book.
_HEAD_ASPECT = 0.42


def _head(tip: tuple[float, float], dx: float, dy: float, long: float) -> Polygon:
    """Return a filled arrowhead with its point at *tip*, *long* from its base to the point.

    It points the way (dx, dy), which is one long.
    """
    base = (tip[0] - dx * long, tip[1] - dy * long)
    half = _HEAD_ASPECT * long
    corners = (
        tip,
        (base[0] - dy * half, base[1] + dx * half),
        (base[0] + dy * half, base[1] - dx * half),
    )
    return Polygon(corners, "symbol", fill=True)


Turned = Callable[[float, bool, Style], tuple[list[Shape], float, list[Shape], float, float]]
"""A function that draws one contact of a selector switch on the line at 0, for the width w.

It returns the contact, the y of the part of it that moves, the actuator, the
y where the rod of the lever starts, and the y where it ends.
"""


def _bridged(
    w: float, nc: bool, style: Style
) -> tuple[list[Shape], float, list[Shape], float, float]:
    """Return the ANSI contact of a selector switch: the posts and the bridge of a pushbutton.

    Table 1, "Selectors", of Square D's Wiring Diagram Book puts a lever in
    place of the push rod.
    """
    k = style.sizes
    c, reach = w / 2, k.post + k.post_radius
    bridge = k.post_radius if nc else -k.bridge_rise
    shapes = [*_posts(0, w, k), Line(c - reach, bridge, c + reach, bridge)]
    return shapes, bridge, [], bridge, -k.bridge_rise - k.lever_rod


def _selector(contact: Turned, way: int, closed: bool) -> Entry:
    """Return the entry of a selector switch whose lever points *way*, drawn as *contact* draws it.

    *closed* says that the drawn position closes the NO side of the contact.
    The NC side is then drawn open. A lever that points up is one of three
    positions, and a lever that leans is one of two. One lever works the
    contact of each line, so it stands over the first line, and a dashed link
    joins the others to it.
    """

    def draw(lines: int, nc: bool, style: Style) -> Drawing:
        k = style.sizes
        w = snap(k.width, style)
        c, ys = w / 2, line_ys(lines, style)
        one, moving, actuator, foot, top = contact(w, nc != closed, style)
        shapes = [move(piece, 0, y) for y in ys for piece in one]
        if lines > 1:
            shapes.append(Line(c, moving, c, ys[-1] + moving, "link"))
        shapes += [*actuator, *_lever(c, foot, top, way, k)]
        tip, side = top - k.lever, k.lever
        stops = ((c - side, tip), (c + side, tip))
        if not way:
            # The words beside a lever that points up stand lower than the word over its tip.
            side /= 2
            stops = ((c - side, tip + side), (c, tip), (c + side, tip + side))
        return replace(finish(shapes, w, line_pins(ys, w), style), stops=stops)

    return Entry(draw, per_line=False, nc=True)


def _selectors(contact: Turned) -> dict[str, Entry]:
    """Return the entry of each way that a selector's lever points, open and closed (`Turn.symbol`)."""
    return {
        f"selector{name}{'_closed' if closed else ''}": _selector(contact, way, closed)
        for name, way in (("", 0), ("_left", -1), ("_right", 1))
        for closed in (False, True)
    }


def _prox(y: float, w: float, nc: bool, style: Style) -> list[Shape]:
    k = style.sizes
    c, d = w / 2, k.diamond_half
    shapes = _leads(y, w, c - d, c + d)
    shapes.append(Polygon(((c, y - d), (c + d, y), (c, y + d), (c - d, y))))
    g = k.inner_half_gap
    shapes += [Line(c - d, y, c - g, y), Line(c + g, y, c + d, y)]
    return shapes + _plates(c, y, g, k.inner_half_height, nc, k)


def _prox_switch(lines: int, nc: bool, style: Style) -> Drawing:
    """Return a US proximity switch: a diamond with a contact in it on each line.

    On several lines, the diamonds and their contacts are small enough that
    they stand `link_reach` apart.
    """
    if lines > 1:
        k = style.symbols
        room = style.pitch.pole - k.link_reach
        scale = min(1, room / (2 * k.diamond_half)) if k.diamond_half else 1
        small = replace(
            k,
            diamond_half=k.diamond_half * scale,
            inner_half_gap=k.inner_half_gap * scale,
            inner_half_height=k.inner_half_height * scale,
            slash_reach=k.slash_reach * scale,
        )
        style = replace(style, symbols=small)
    found = _poles_nc(_prox, _between(lambda k: k.diamond_half))(lines, nc, style)
    if lines > 1:
        return found
    # The stub of pin "return" leaves the diamond.
    return stubbed(found, "return", style.sizes.diamond_half, style)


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


def _knife(y: float, w: float, style: Style, way: int = 1) -> list[Shape]:
    """Return the open blade of a disconnect: an open IEC contact, with its blade below the line.

    *way* is 1 for a blade below the line, and -1 for one above it. The US
    blade opens to the other side of the line from the IEC blade. The source
    is Table 1, p. 1, of Square D's Wiring Diagram Book.
    """
    fixed, lead, blade = _iec_contact(y, w, False, style)
    assert isinstance(lead, Line) and isinstance(blade, Line)
    tip = (blade.x2, y + way * style.sizes.blade_tilt)
    # One stroke draws the lead and the blade, because two would leave a notch at their corner.
    return [fixed, Polyline(((lead.x2, y), (lead.x1, y), tip), "symbol")]


def _fused_knife(y: float, w: float, style: Style) -> list[Shape]:
    """Return a US fused disconnect: a fuse with a blade on each side of it.

    The two blades open the line on both sides of the fuse, as p. 35 of
    ABB System proS 1SXP133001C0201 shows.
    """
    third = w / 3
    blade = _knife(y, third, style)
    return [
        *blade,
        *(move(s, third, 0) for s in _fuse(y, third, style)),
        *(move(s, 2 * third, 0) for s in blade),
    ]


def _blade_links(way: int) -> Links:
    """Return a function that links the middles of the blades of a disconnect.

    *way* is the side of the line that the blades open to, as in `_knife`.
    """

    def links(ys: list[float], w: float, k: SymbolSizes) -> list[Shape]:
        if len(ys) == 1:
            return []
        middle = way * k.blade_tilt / 2
        return [Line(w / 2, ys[0] + middle, w / 2, ys[-1] + middle, "link")]

    return links


def _handle_link(ys: list[float], w: float, k: SymbolSizes) -> list[Shape]:
    """Return the link of a US fused disconnect, whose one handle moves both blades of every line.

    It is one path from the first blade of the last line, around the fuse of
    the first line, to the second blade of the last line. It passes
    `link_reach` outside that fuse. P. 35 of ABB System proS 1SXP133001C0201
    draws it so.
    """
    left, right = w / 6, 5 * w / 6
    top = ys[0] - k.fuse_half_height - k.link_reach
    foot = ys[-1] + k.blade_tilt / 2
    return [Polyline(((left, foot), (left, top), (right, top), (right, foot)), "link")]


def _breaker(y: float, w: float, style: Style) -> list[Shape]:
    k = style.sizes
    c = w / 2
    shapes = _posts(y, w, k)
    # The arc of a breaker: part of a circle through both posts, centered below the line.
    r = k.breaker_radius
    d = math.degrees(math.asin(k.post / r))
    cy = y + r * math.cos(math.radians(d)) - k.breaker_rise
    shapes.append(Arc(c, cy, r, 270 - d, 270 + d))
    return shapes


def _overload(y: float, w: float, style: Style) -> list[Shape]:
    """Return a US thermal overload: two hooks that cross in the middle.

    The source is Table 1, p. 2. Siemens B.5, p. 361, draws the same.
    """
    c, r = w / 2, style.sizes.loop_radius
    # The middle of each hook stands less than a radius from the middle, so that the two cross.
    off = 9 / 10 * r
    return [
        *_leads(y, w, c - off - r, c + off + r),
        Arc(c - off, y, r, 180, 450),
        Arc(c + off, y, r, 0, 270),
    ]


def _terminal(y: float, w: float, style: Style, slash: bool = True) -> list[Shape]:
    """Return a terminal: a circle, with a slash when *slash* is True and the style has no look.

    In a style with a look, a terminal is an open round mark.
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


# "Table 1" is table 1 of Square D's Wiring Diagram Book 0140CT9201, pages 1 and 2. "Siemens
# B.5" is appendix B.5 of "A Guide for Practical Use", Siemens A5E02118900A, 08/2014. Its
# tables have a column "IEC symbol" and a column "ANSI symbol". "Capital X" is the symbol
# library at symbols.radicasoftware.com, by the number of the stencil and of the symbol.
# Nobody has checked a drawing that cites them against the text of IEC 60617 or of NEMA ICS 19.


# Half the angle of the arc of a speed switch, in degrees, measured on Table 1.
_TURN_SWEEP = 50


def _speed(lines: int, nc: bool, style: Style) -> Drawing:
    """Return a US speed switch, or an anti-plugging switch when *nc* is True.

    The source is Table 1, "Speed (Plugging)" and "Anti-Plug". A dashed rod
    runs through the blades, with an arrow at its end for each direction of
    the motor. A curved arrow around the rod stands between the contacts of
    the two directions. The contacts of a speed switch are open at rest, and
    the contacts of an anti-plugging switch are closed.

    The contacts of forward stand first. Table 1 has one contact for each
    direction. On one line, the drawing is the upper half of the one in the
    table, without the letter, because one contact does not say a direction.
    """
    k = style.sizes
    w, ys = snap(k.width, style), line_ys(lines, style)
    c, forward = w / 2, (lines + 1) // 2
    shapes: list[Shape] = []
    for i, y in enumerate(ys):
        # The open blades of the two directions lean toward each other.
        shapes += _blade(y, w, nc, k, 1 if nc or i < forward else -1)[0]
    # The rod reaches as far past the first and the last line as the rod of a pushbutton.
    reach = k.bridge_rise + k.push_rod
    top = ys[0] - reach
    r = k.turn_radius
    sweep = math.radians(_TURN_SWEEP)
    # The arc and its two heads stand in the middle of the gap, or under the only contact.
    high = r * (1 - math.cos(sweep)) + k.turn_head * math.sin(sweep)
    arc = ys[forward - 1] + (style.line_gap - high) / 2
    foot = ys[-1] + reach
    shapes += [
        Line(c, top + k.lever_head, c, arc if lines == 1 else foot - k.lever_head, "link"),
        _head((c, top), 0, -1, k.lever_head),
        Arc(c, arc + r, r, 270 - _TURN_SWEEP, 270 + _TURN_SWEEP),
    ]
    for side in (-1, 1):
        # The base of the head is at the end of the arc.
        dx, dy = side * math.cos(sweep), math.sin(sweep)
        x, y = c + side * r * math.sin(sweep), arc + r * (1 - math.cos(sweep))
        shapes.append(_head((x + dx * k.turn_head, y + dy * k.turn_head), dx, dy, k.turn_head))
    if lines > 1:
        size = style.types.mark.size
        shapes += [
            _head((c, foot), 0, 1, k.lever_head),
            Text(c, top - style.text_gap, "F", "mark", "middle"),
            Text(c, foot + style.text_gap + size * 3 / 4, "R", "mark", "middle"),
        ]
    return finish(shapes, w, line_pins(ys, w), style)


def _element(word: str) -> Pole:
    """Return a US resistor or heating element: a box with *word* in it.

    The source is Table 1, "Resistors": "RES" is a fixed resistor, and "H" a
    heating element. Siemens B.5 draws an empty box for a resistor, p. 378,
    and a square wave for a heating element, p. 376. Capital X 226/4 draws a
    zigzag for a resistor.
    """

    def pole(y: float, w: float, style: Style) -> list[Shape]:
        k = style.sizes
        c, hw, hh = w / 2, k.element_half_width, k.element_half_height
        return [
            *_leads(y, w, c - hw, c + hw),
            Rect(c - hw, y - hh, 2 * hw, 2 * hh),
            Text(c, y + style.types.mark.size / 3, word, "mark", "middle"),
        ]

    return pole


def _element_across(word: str) -> Draw:
    """Return a US resistor or heating element with one end on each line: a box over the lines, with *word* in it."""

    def draw(lines: int, nc: bool, style: Style) -> Drawing:
        k = style.sizes
        ys, w = line_ys(lines, style), snap(k.width, style)
        c, hw, cy = w / 2, k.element_half_width, (ys[0] + ys[-1]) / 2
        shapes: list[Shape] = [Line(0, y, c - hw, y) for y in ys]
        shapes += [
            Rect(c - hw, ys[0] - k.round_margin, 2 * hw, ys[-1] - ys[0] + 2 * k.round_margin),
            Text(c, cy + style.types.mark.size / 3, word, "mark", "middle"),
        ]
        return finish(shapes, w, line_pins(ys, w, out=False), style)

    return draw


def _potentiometer(resistor: Pole, half: Callable[[SymbolSizes], float]) -> Draw:
    """Return a potentiometer: *resistor* on the first line, and its wiper on the lines under it.

    An arrow from the second line points at the middle of the resistor. The
    sources are Capital X 226/7, and Siemens B.5, p. 378, "Resistor with
    moving contact / potentiometer". Table 1 puts the arrow near one end.

    *half* returns half the height of the resistor. The arrow ends there. The
    wiper is pin "out" of the second line. Its entry is `Entry.partial`, so a
    page draws no lead to a pin that the part lacks. On one line, the arrow
    stands alone.
    """

    def draw(lines: int, nc: bool, style: Style) -> Drawing:
        k = style.sizes
        w, ys = snap(k.width, style), line_ys(lines, style)
        c, tip = w / 2, half(k)
        base = tip + k.lever_head
        shapes = [*resistor(0, w, style), _head((c, tip), 0, -1, k.lever_head)]
        if lines > 1:
            shapes.append(Line(c, base, c, ys[-1]))
        for y in ys[1:]:
            shapes += _leads(y, w, c, c)
        return finish(shapes, w, line_pins(ys, w), style)

    return draw


def _foot(w: float, nc: bool, k: SymbolSizes) -> tuple[list[Shape], float]:
    """Return a US foot switch: a blade over the line, with a flag on it.

    The source is Table 1, "Foot Switches". Capital X 224/134 and 224/135
    draw the same. An open blade leans up, and a closed one touches the post
    from below. The flag stands square on the blade and points back toward
    the hinge. It stands halfway along the blade, as the wedge of `_limit`
    does, so that it is clear of the post. The table has it a little further
    along.
    """
    shapes, mid = _blade(0, w, nc, k, -1)
    blade = shapes[-1]
    assert isinstance(blade, Line)
    dx, dy = blade.x2 - blade.x1, blade.y2 - blade.y1
    rise = k.pedal_height / math.hypot(dx, dy)
    foot = (blade.x1 + dx / 2, blade.y1 + dy / 2)
    top = (foot[0] + rise * dy, foot[1] - rise * dx)
    return shapes + [Polyline((foot, top, (top[0] - dx / 3, top[1] - dy / 3)), "symbol")], mid


def _maintained(y: float, w: float, nc: bool, style: Style) -> list[Shape]:
    """Return a US pushbutton that stays where it is pushed: a pushbutton whose rod has a flat head.

    The source is the ANSI column of Siemens B.5, p. 366, "Switch, NO
    contact by pressing". Table 1 has no drawing of one maintained button.
    """
    k = style.sizes
    c, top = w / 2, y - k.bridge_rise - k.push_rod
    return [*_push(y, w, nc, style), Line(c - k.cap_half, top, c + k.cap_half, top)]


def _held(w: float, nc: bool, k: SymbolSizes) -> tuple[list[Shape], float]:
    """Return a US limit switch that the machine holds: an NO one held closed, or an NC one held open.

    The source is Table 1, "Limit Switches, Held Closed" and "Held Open". The
    blade of the NO switch touches the post from below. The blade of the NC
    switch stands over the post. The wedge is the one of `_limit`.
    """
    shapes, mid = _blade(0, w, not nc, k, -1)
    return shapes + [_wedge(shapes[-1], 1 / 2, k)], mid


def _coiled(y: float, w: float, style: Style) -> list[Shape]:
    """Return a winding of four half loops over the line, no longer than *w*."""
    r = min(style.sizes.loop_radius, w / 8)
    left = w / 2 - 4 * r
    loops = [Arc(left + (2 * i + 1) * r, y, r, 180, 360) for i in range(4)]
    return [*_leads(y, w, left, left + 8 * r), *loops]


def _reactor(y: float, w: float, style: Style) -> list[Shape]:
    """Return a US reactor: a winding, with the bar of its iron core over it.

    The source is Table 1, "Inductors, Iron Core".
    """
    k = style.sizes
    r = min(k.loop_radius, w / 8)
    core = y - r - k.core_width
    return [*_coiled(y, w, style), Line(w / 2 - 4 * r, core, w / 2 + 4 * r, core)]


# How far the curved plate of a US capacitor turns to each side of its middle, in degrees,
# measured on Table 1.
_PLATE_SWEEP = 40


def _capacitor(y: float, w: float, style: Style) -> list[Shape]:
    """Return a US capacitor: a straight plate, and a curved one that bulges toward it.

    The source is Table 1, "Capacitors, Fixed". The ANSI column of Siemens
    B.5, p. 378, draws the same.
    """
    k = style.sizes
    c, g, h = w / 2, k.inner_half_gap, k.plate_half_height
    r = h / math.sin(math.radians(_PLATE_SWEEP))
    return [
        *_leads(y, w, c - g, c + g),
        Line(c - g, y - h, c - g, y + h),
        Arc(c + g + r, y, r, 180 - _PLATE_SWEEP, 180 + _PLATE_SWEEP),
    ]


def _upended(pole: Pole) -> Draw:
    """Return the symbol of a load with one end on each of two lines: *pole* stands between them.

    On more lines, it is a plain box, because nothing says which two lines
    each body would stand between.
    """

    def draw(lines: int, nc: bool, style: Style) -> Drawing:
        if lines != 2:
            return _BOX.draw(lines, nc, style)
        ys, w = line_ys(lines, style), snap(style.sizes.width, style)
        top, bottom = ys
        c, long = w / 2, bottom - top
        shapes: list[Shape] = [Line(0, y, c, y) for y in ys]
        # A quarter turn clockwise puts the start of the pole's line at the upper line.
        for shape in pole(0, long, style):
            match shape:
                case Line(x1, y1, x2, y2) if (x1, y1) != (x2, y2):
                    shapes.append(replace(shape, x1=c - y1, y1=top + x1, x2=c - y2, y2=top + x2))
                case Arc(cx, cy, _, start, end):
                    shapes.append(
                        replace(shape, cx=c - cy, cy=top + cx, start=start + 90, end=end + 90)
                    )
        return finish(shapes, w, line_pins(ys, w, out=False), style)

    return draw


# ── Cables ─────────────────────────────────────────────────────────────


def _core(y: float, w: float, style: Style) -> list[Shape]:
    """Return a core drawn alone: the line through, with a slash in the middle."""
    k = style.sizes
    return [Line(0, y, w, y), slash(w / 2, y, k.core_slash_half, k.core_slash_rise)]


def capsule(
    cx: float, ys: Sequence[float], cores: CoreTexts, dashed: bool, style: Style, start: int = 0
) -> list[Shape]:
    """Return the capsule around the texts of *cores*, with its middle at x = *cx*.

    *ys* holds the line of each core in it, from core *start* on. There is
    `capsule_room` between each side and the texts. Each end is a half
    circle as wide as the capsule, and it reaches so far over the texts
    that their corners stay clear of it. A capsule that is too low for two
    half circles, such as one around one core, is an oval. An end reaches
    at most `capsule_rise` over the texts. So a capsule over a wide text
    has a rounded corner at each side, and a straight piece between them.
    A dashed capsule is a shielded cable. It draws in the role "link", and
    a solid one in the role "detail". A core keeps the role of a symbol,
    because the line of its wire runs through it.
    """
    role = "link" if dashed else "detail"
    clear, half = style.pin_gap, cores.half + style.sizes.capsule_room
    # The corner of a text stays `clear` of the curve to the side, and `above` it up. So the curve
    # goes through a point that is `aside` from the side and `down` from the top. `curve` is the
    # radius of the circle that touches the side and the top and goes through that point. A very
    # wide text gap gets a higher end.
    above = 1.2 * clear
    aside = max(0.0, style.sizes.capsule_room - clear)
    down = max(style.sizes.capsule_rise, 1.5 * clear) - above
    curve = min(half, aside + down + math.sqrt(2 * aside * down))
    # How high the curve still is over the corner of the text, as a part of the height of the end.
    share = math.sqrt(max(0.0, 1 - ((curve - aside) / curve) ** 2))
    top = min(y - before for y, before in zip(ys, cores.before[start:], strict=False)) - above
    foot = max(y + after for y, after in zip(ys, cores.after[start:], strict=False)) + above
    middle, tall = (top + foot) / 2, (foot - top) / 2
    # When the two ends make one oval, it is this high to each side of its middle. Its arcs run a
    # little inside a true ellipse, so it gets a twentieth more.
    oval = max(0.75 * curve, 1.05 * tall / share if share else curve)
    end = min(curve, oval)
    reach = max(end, tall + end * (1 - share))
    c, d = middle - reach + end, middle + reach - end
    sides = [Line(x, c, x, d, role) for x in (cx - half, cx + half) if d - c > 1e-6]
    flat = half - curve
    ends = [*_arch(cx, c, curve, flat, end, 180, role), *_arch(cx, d, curve, flat, end, 0, role)]
    return [*sides, *ends]


def _arch(
    cx: float, y: float, curve: float, flat: float, high: float, start: float, role: Stroke
) -> list[Shape]:
    """Return the end of a capsule on the line at *y*, *high* over it: a half oval, *curve* wide to each side.

    A half oval has a wide arc in the middle and a tight one at each side,
    which meet with no corner. It is a half circle when *high* is *curve*.
    With *flat*, it is parted in the middle by a straight piece that
    reaches *flat* to each side. The end goes clockwise from the angle
    *start*: 180 for a top and 0 for a foot.
    """
    way = -1 if start == 180 else 1
    small, wide, turn = 0.0, curve, 0.0
    if curve - high > 1e-6:
        small = 0.75 * high
        wide = ((curve - small) ** 2 + high**2 - small**2) / (2 * (high - small))
        turn = math.degrees(math.atan2(wide - high, curve - small))
    middle, stop = y - way * (wide - high), start + 180
    first, last = cx + way * flat, cx - way * flat
    found: list[Shape] = [Arc(cx, middle, wide, start + turn, stop - turn, role)]
    if flat > 1e-6:
        peak = y + way * high
        found = [
            Arc(first, middle, wide, start + turn, start + 90, role),
            Line(cx - flat, peak, cx + flat, peak, role),
            Arc(last, middle, wide, start + 90, stop - turn, role),
        ]
    if turn:
        one = Arc(first + way * (curve - small), y, small, start, start + turn, role)
        two = Arc(last - way * (curve - small), y, small, stop - turn, stop, role)
        found = [one, *found, two]
    return found


# What each core prints in a capsule whose drawing gives no text, as on the page of all symbols.
_SOME_COLOR = ("BK",)


def _cable(dashed: bool) -> Spread:
    """Return the capsule of a cable over its cores at any ys, dashed for a shielded cable.

    Each core runs straight through, with a pin at each end. The capsule
    stands in the middle of the symbol, so that the tag over it and the
    references under it are centered as on every symbol. It is as large as
    the texts of the cores need, as `Labels.cores` places them, and it
    reaches over every line.

    The last lines are the spare cores. A spare is a stub that reaches
    `spare_tail` past the capsule, and as far as the ends of the symbol. It
    ends at pin "spare", and the word "spare" stands past it.
    """

    def spread(ys: Sequence[float], style: Style, cores: Cores, spares: int) -> Drawing:
        printed = tuple(cores) or (_SOME_COLOR,) * len(ys)
        texts = labels_of(style).cores(printed, style)
        half = texts.half + style.sizes.capsule_room
        w = snap(max(style.sizes.capsule_width, 2 * half), style)
        cx, wired = w / 2, len(ys) - spares
        shapes: list[Shape] = [Line(0, y, w, y) for y in dict.fromkeys(ys[:wired])]
        pins = line_pins(ys[:wired], w)
        end = snap(max(w, cx + half + style.sizes.spare_tail), style)
        for line in range(wired, len(ys)):
            y = ys[line]
            shapes.append(Line(w - end, y, end, y))
            pins.append(Pin("spare", line, end, y, (1, 0)))
        shapes += capsule(cx, ys, texts, dashed, style)
        return replace(finish(shapes, w, pins, style, "cable"), cores=printed)

    return spread


def plugged(sym: Symbol, plugs: Plugs, style: Style) -> Symbol:
    """Return *sym* with a chevron at a pin for each molded plug that the pin goes through.

    *plugs* holds (pin, line, count). The point of the first chevron is at
    the pin, on the line, and the chevron opens away from the symbol. Each
    next one stands `chevron_pitch` further out. The names at the pin move
    clear of the chevrons, as the labels of *style* say
    (`ferrule.labels.Labels.plugged`).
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
        dx, dy = pin.step
        for i in range(count):
            ax, ay = pin.x + dx * i * k.chevron_pitch, pin.y + dy * i * k.chevron_pitch
            bx, by = ax + dx * h, ay + dy * h
            arms = ((bx - dy * h, by - dx * h), (ax, ay), (bx + dy * h, by + dx * h))
            marks.append(Polyline(arms, "symbol"))
        mx, my = labels_of(style).plugged(pin, h, h + (count - 1) * k.chevron_pitch, style)
        slots = [
            s.moved(mx, my) if s.name == "pin" and (s.pin, s.line) == (name, line) else s
            for s in slots
        ]
        if name == "earth" and earth is not None and earth.pin is not None:
            earth = replace(earth, pin=earth.pin.moved(mx, my))
        if name == "return" and ret is not None and ret.pin is not None:
            ret = replace(ret, pin=ret.pin.moved(mx, my))
    if not marks:
        return sym
    more = ink(marks, style)
    left, top = min(sym.box.x, more.x), min(sym.box.y, more.y)
    right = max(sym.box.x + sym.box.w, more.x + more.w)
    bottom = max(sym.box.y + sym.box.h, more.y + more.h)
    box = Box(left, top, right - left, bottom - top)
    shapes = (*sym.shapes, *marks)
    return replace(sym, shapes=shapes, box=box, slots=tuple(slots), earth=earth, ret=ret)


# ── Windows ────────────────────────────────────────────────────────────


def _window(ys: list[float], w: float, style: Style) -> list[Shape]:
    """Return a US current transformer: a winding of two loops around every line, with its two leads.

    It has the form of Table 1 of Square D's Wiring Diagram Book. The lines
    are not cut, so the marks draw in the role "detail" and none ends on a
    line. The loops start half their radius above the first.
    """
    k = style.sizes
    c, r = w / 2, k.window_loop
    top, low = ys[0] - r / 2, ys[-1] + k.window_lead
    return [
        *(Line(0, y, w, y) for y in ys),
        Arc(c - r, top, r, 180, 360, "detail"),
        Arc(c + r, top, r, 180, 360, "detail"),
        Line(c - 2 * r, top, c - 2 * r, low, "detail"),
        Line(c, top, c, low - k.window_lead / 2, "detail"),
        Line(c + 2 * r, top, c + 2 * r, low, "detail"),
    ]


def _iec_window(ys: list[float], w: float, style: Style) -> list[Shape]:
    """Return an IEC current transformer: a loop around every line, with a lead that has two strokes.

    It is form 1 of IEC 60617. The two strokes across the lead count the
    conductors of the secondary. Around several lines, the half circles start
    a third of their radius outside, so that no mark ends on a line.
    """
    k = style.sizes
    c, r = w / 2, k.window_radius
    shapes: list[Shape] = [Line(0, y, w, y) for y in ys]
    foot, half = ys[-1] + r, k.window_stroke
    if len(ys) == 1:
        shapes.append(Circle(c, ys[0], r, "detail"))
    else:
        top, bottom = ys[0] - r / 3, ys[-1] + r / 3
        shapes += [Arc(c, top, r, 180, 360, "detail"), Arc(c, bottom, r, 0, 180, "detail")]
        shapes += [Line(x, top, x, bottom, "detail") for x in (c - r, c + r)]
        foot = bottom + r
    shapes.append(Line(c, foot, c, foot + k.window_lead, "detail"))
    for at in (1 / 3, 2 / 3):
        y = foot + k.window_lead * at
        shapes.append(Line(c - half, y + half / 2, c + half, y - half / 2, "detail"))
    return shapes


# ── Bodies ─────────────────────────────────────────────────────────────


def _nothing(c: float, cy: float, r: float, style: Style) -> list[Shape]:
    return []


def _pilot(letter: str) -> Entry:
    """Return a pilot light: a ring with four rays, and *letter* inside it.

    The drawing follows Square D's Wiring Diagram Book, table 1, page 1.
    """

    def body(c: float, cy: float, r: float, style: Style) -> list[Shape]:
        start = r / math.sqrt(2) + style.sizes.lamp_gap
        end = start + style.sizes.lamp_ray
        shapes: list[Shape] = [
            Line(c + dx * start, cy + dy * start, c + dx * end, cy + dy * end)
            for dx in (-1, 1)
            for dy in (-1, 1)
        ]
        if letter:
            shapes.append(Text(c, cy + style.types.mark.size / 3, letter, "mark", "middle"))
        return shapes

    return Entry(_round(lambda k: k.lamp_radius, body), per_line=False)


def _lamp_cross(c: float, cy: float, r: float, style: Style) -> list[Shape]:
    d = r / math.sqrt(2)
    return [Line(c - d, cy - d, c + d, cy + d), Line(c - d, cy + d, c + d, cy - d)]


def _motor_mark(phases: str) -> Body:
    def body(c: float, cy: float, r: float, style: Style) -> list[Shape]:
        size = style.types["mark"].size
        if not phases:
            return [Text(c, cy + size / 3, "M", "mark", "middle")]
        # The Flow turns the step between the two texts, so that `turned()` turns it back. The
        # phases then stand under the "M" on every page.
        dx, dy = style.circuits.xy(0, size * 0.55)
        return [
            Text(c - dx, cy - dy + size / 3, "M", "mark", "middle"),
            Text(c + dx, cy + dy + size / 3, phases, "mark", "middle"),
        ]

    return body


def _valve(lines: int, nc: bool, style: Style) -> Drawing:
    """Return a US solenoid valve: a bolt between two posts.

    The source is Capital X 224/112. Siemens B.5, p. 377, draws the same. The
    bolt has one lead at each end, so several lines get the IEC valve. The
    lead of every line meets its box.
    """
    if lines > 1:
        return _iec_valve(lines, nc, style)
    k = style.sizes
    w = snap(k.width, style)
    c, reach, half, rise = w / 2, k.post - k.post_radius, k.bolt_half, k.bolt_rise
    bolt = ((c - reach, 0), (c - half, 0), (c, -rise), (c, rise), (c + half, 0), (c + reach, 0))
    shapes = [*_posts(0, w, k), Polyline(bolt, "symbol")]
    return finish(shapes, w, line_pins([0], w), style)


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
    top, bottom, wind = ys[0], ys[-1], k.winding_lead
    shapes: list[Shape] = [Line(0, y, wind, y) for y in ys]
    # The primary winding, as half loops from the first line to the last, then the core, then
    # the secondary winding. Two loops meet at each line between the first and the last.
    loops = k.winding_loops * (len(ys) - 1)
    h = (bottom - top) / loops
    for i in range(loops):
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


def _transformer(lines: int, nc: bool, style: Style) -> Drawing:
    """Return a transformer's windings across the lines, or a box on one line.

    The box on one line is not a module, so its pin names go outside it.
    """
    found = _spans(_windings if lines > 1 else _rect)(lines, nc, style)
    # The stub leaves the core, or the box. Each reaches the bottom of the ink.
    k, low = style.sizes, found.box.y + found.box.h
    if lines == 1:
        return stubbed(found, "earth", low, style)
    # The core ends at the last line, and the pin stands clear of that line.
    core = k.winding_lead + k.core_gap + k.core_width / 2
    return stubbed(found, "earth", low, style, foot=low + style.grid, middle=core)


def _thermocouple(left: bool) -> Draw:
    """Return a thermocouple: a lead from its junction to the right end of each line.

    The source is Table 1, p. 3. A row starts at a thermocouple, so each line
    has pin "out" and no pin "in". When *left* is True, a lead runs to the
    left end of each line too, and each line has both pins.
    """

    def draw(lines: int, nc: bool, style: Style) -> Drawing:
        k, ys = style.sizes, line_ys(lines, style)
        reach, lead = k.junction_reach, k.junction_lead
        w = snap(2 * reach if left else reach, style)
        junction = (w - reach, (ys[0] + ys[-1]) / 2)
        shapes: list[Shape] = [Circle(*junction, k.junction_radius, fill=True)]
        shapes += [Polyline((junction, (w - lead, y), (w, y)), "symbol") for y in ys]
        if left:
            shapes += [Polyline((junction, (lead, y), (0, y)), "symbol") for y in ys]
        pins = [pin for pin in line_pins(ys, w) if left or pin.name == "out"]
        return finish(shapes, w, pins, style)

    return draw


# ── The IEC pieces ─────────────────────────────────────────────────────
#
# The IEC set draws a switching contact as a blade that leans off the line, in the form
# of IEC 60617. Every size comes from `SymbolSizes`, and the blade spans the same width
# as the posts of an ANSI switch.
#
# No drawing copies the geometry of another library. Each one follows the look of these
# public drawings:
#
# - The QElectroTech element library, github.com/qelectrotech/qelectrotech-elements, in
#   10_electric/10_allpole. The list names each element by its file.
# - The OpenECraft example "Pump P1 – direct-on-line starter", github.com/nilres/OpenECraft,
#   docs/launch/ai/demo/control.svg.
#
# contact: con_simple, con_simple_nf, and OpenECraft's contacts 13-14 and 21-22
# overload_contact: act_thermique_nf_esclave
# speed_switch: con_centrifuge_no, con_centrifuge_nf
# power_contact: com_puiss1, com_puiss_nf1
# breaker: disjoncteur2
# limit_switch: fin_de_course_no, fin_de_course_nf
# prox: capteur_inductif_no, capteur_inductif_nc
# pushbutton: poussoir, poussoir_nf, in 380_signaling_operating/20_push_buttons
# mushroom: au, in the same folder
# fuse: pojistka1p
# overload: relais_mono
# terminal: borne_2, and OpenECraft's terminals of strip X2
# coil: bobine3, and OpenECraft's coil K1
# valve: electrovanne
# transformer: transfo_mono
# lamp: lampe2
#
# These match the ANSI drawing: moteur_tri, avertisseur (a horn) and thermocouple.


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


def _iec_disconnect(y: float, w: float, style: Style) -> list[Shape]:
    """Return an IEC switch-disconnector: a contact with a bar across its fixed end, and a circle.

    The bar means that the open switch isolates, and the circle that it may
    open under load. The circle stands on the line and touches the bar, as
    in the symbols IEC 228/44 and 228/49 of Capital X.
    """
    k = style.sizes
    a, r = k.cross_half, k.isolator_radius
    fixed = w / 2 - k.post
    return _knife(y, w, style, way=-1) + [
        Line(fixed, y - a, fixed, y + a),
        Circle(fixed + r, y, r),
    ]


# The fuse stands on the middle of the blade and is half as long as the blade, as in the symbols
# IEC 228/32 and 228/34 of Capital X. It is two fifths as wide as it is long, and theirs is
# one half.
_FUSE_ASPECT = 2 / 5


def _iec_fused_disconnect(y: float, w: float, style: Style) -> list[Shape]:
    """Return an IEC switch-disconnector with a fuse on its blade."""
    k = style.sizes
    x, mid = w / 2, y - k.blade_tilt / 2
    # From the middle of the fuse to the middle of its short edge, along the blade.
    dx, dy = k.post / 2, k.blade_tilt / 4
    b = _FUSE_ASPECT
    corners = tuple(
        (x + i * dx - j * dy, mid + i * dy + j * dx)
        for i, j in ((-1, -b), (1, -b), (1, b), (-1, b))
    )
    return _iec_disconnect(y, w, style) + [Polygon(corners)]


def _fuse_links(ys: list[float], w: float, k: SymbolSizes) -> list[Shape]:
    """Return the links between the fuses of an IEC fused disconnect, from the edge of each to the next."""
    dx, dy = k.post / 2, k.blade_tilt / 4
    # How far above and below its middle a link meets the long edge of the leaning fuse.
    reach = _FUSE_ASPECT * (dx + dy * dy / dx)
    centers = [y - k.blade_tilt / 2 for y in ys]
    return [Line(w / 2, a + reach, w / 2, b - reach, "link") for a, b in pairwise(centers)]


def _iec_blade(w: float, nc: bool, k: SymbolSizes) -> tuple[list[Shape], float]:
    """Return the contact of an IEC switch, with its blade last."""
    shapes, (_, mid), _ = _lean(0, w, nc, k)
    return shapes, mid


def _sensing(mark: Actuator) -> Entry:
    """Return the entry of an IEC switch that no hand moves, with *mark* as its actuator."""
    return _switch(_iec_blade, mark, lambda k: k.sense_link)


def _iec_limit(w: float, nc: bool, k: SymbolSizes) -> tuple[list[Shape], float]:
    """Return an IEC limit switch: a contact with a thin wedge that lies along its blade."""
    shapes, mid = _iec_blade(w, nc, k)
    return shapes + [_wedge(shapes[-1], 2 / 3, k)], mid


def _iec_prox(lines: int, nc: bool, style: Style) -> Drawing:
    """Return an IEC proximity switch: a contact with a diamond over it.

    On one line the diamond stands under the contact. Pin "return" hangs from
    it there, so the lead of the supply crosses neither the blade nor the link.
    """
    if lines != 1:
        return _sensing(_sensor).draw(lines, nc, style)
    k = style.sizes
    w = snap(k.width, style)
    shapes, mid = _iec_blade(w, nc, k)
    top = mid + k.sense_link
    low = top + 2 * _actuator_half(k)
    shapes += [Line(w / 2, mid, w / 2, top, "link"), *_sensor(w / 2, low, k)]
    return stubbed(finish(shapes, w, line_pins([0], w), style), "return", low, style)


def _iec_turned(
    w: float, nc: bool, style: Style
) -> tuple[list[Shape], float, list[Shape], float, float]:
    """Return the IEC contact of a selector switch, with the actuator that turns it.

    A dashed link runs from the blade up to the bar of a push actuator, with
    one tail toward the contact and one away from it. The lever stands on
    the bar, because the actuator alone does not say which position is drawn.
    """
    k = style.sizes
    shapes, (mx, my), _ = _lean(0, w, nc, k)
    bar = my - k.sense_link
    a, t = k.push_half, k.push_tail
    turned = ((mx - a, bar + t), (mx - a, bar), (mx + a, bar), (mx + a, bar - t))
    actuator: list[Shape] = [Line(mx, my, mx, bar, "link"), Polyline(turned, "symbol")]
    return shapes, my, actuator, bar, bar - k.lever_rod


def _iec_overload(y: float, w: float, style: Style) -> list[Shape]:
    """Return an IEC thermal overload: a box, with a step down in the line through it."""
    k = style.sizes
    c, hw, hh, s = w / 2, k.thermal_half_width, k.thermal_half_height, k.thermal_step
    step = ((c - hw, y), (c - s, y), (c - s, y + s), (c + s, y + s), (c + s, y), (c + hw, y))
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


def _iec_coil(lines: int, nc: bool, style: Style) -> Drawing:
    """Return an IEC coil: a box across the lines, with a lead from each line to each side.

    Across the lines, the box is as tall as the ring of an ANSI coil on as
    many lines.
    """
    k = style.sizes
    ys = line_ys(lines, style)
    half = max(k.coil_radius, (ys[-1] - ys[0]) / 2 + k.round_margin)
    a = k.coil_half_along
    w = snap(max(k.width, 2 * (a + k.round_pad)), style)
    c, cy = w / 2, (ys[0] + ys[-1]) / 2
    shapes: list[Shape] = []
    for y in ys:
        shapes += _leads(y, w, c - a, c + a)
    shapes.append(Rect(c - a, cy - half, 2 * a, 2 * half))
    return finish(shapes, w, line_pins(ys, w), style)


def _iec_valve(lines: int, nc: bool, style: Style) -> Drawing:
    """Return an IEC solenoid valve: a coil with a diagonal across its box."""
    coil = _iec_coil(lines, nc, style)
    box = next(shape for shape in coil.shapes if isinstance(shape, Rect))
    return replace(
        coil,
        shapes=(*coil.shapes, Line(box.x, box.y + box.h, box.x + box.w, box.y)),
    )


# ABB, "Time relays CT-C, CT-S, CT-D", page 19, draws the coil K1T of an on-delay timer with a
# crossed box at its side. Page 37 marks each on-delay relay with a crossed box and each
# off-delay relay with a solid one.
def _iec_timer_coil(way: Literal["on", "off"]) -> Draw:
    """Return the coil of an IEC timer: a coil with a crossed box in its end for an on-delay, and a solid box for an off-delay."""

    def draw(lines: int, nc: bool, style: Style) -> Drawing:
        coil = _iec_coil(lines, nc, style)
        a = style.sizes.coil_half_along
        left, right = coil.width / 2 - a, coil.width / 2 + a
        # On several lines, the leads of the first line meet the middle of the sides of the mark.
        top = coil.box.y
        low = top + style.sizes.delay_box if lines == 1 else -top
        if way == "on":
            mark: list[Shape] = [
                Line(left, low, right, low),
                Line(left, top, right, low),
                Line(left, low, right, top),
            ]
        else:
            corners = ((left, top), (right, top), (right, low), (left, low))
            mark = [Polygon(corners, fill=True)]
        return replace(coil, shapes=(*coil.shapes, *mark))

    return draw


def _iec_transformer(lines: int, nc: bool, style: Style) -> Drawing:
    """Return an IEC transformer: two rings that overlap, with a lead from each line to each ring.

    The rings keep their size on any number of lines, so the transformer
    is as wide as an ANSI one. Each lead runs `round_pad` along its line,
    then bends to meet its ring. The leads meet each ring at most 60°
    above or below its middle, in the order of the lines. At 60°, the lead
    of the first line of four passes well clear of the pin of the second.
    """
    k = style.sizes
    ys = line_ys(lines, style)
    r = k.transformer_radius
    d = r - k.transformer_overlap / 2
    w = snap(max(k.width, 2 * (d + r + k.round_pad)), style)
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
    # The earth stub starts where the two rings cross, under the middle. A style can draw rings
    # too small to cross, and the stub then starts at the height of their middles.
    low = cy + math.sqrt(max(0.0, r * r - d * d))
    found = finish(shapes, w, line_pins(ys, w), style)
    return stubbed(found, "earth", low, style, max(cy + r, ys[-1] + k.round_margin))


def _iec_resistor(y: float, w: float, style: Style) -> list[Shape]:
    """Return an IEC resistor: an empty box three times as long as it is high.

    The source is Siemens B.5, p. 378, "Resistor, general". The line of a
    fuse runs through its box, and the line of a resistor stops at it.
    """
    k = style.sizes
    c, hw, hh = w / 2, k.element_half_width, k.resistor_half_height
    return [*_leads(y, w, c - hw, c + hw), Rect(c - hw, y - hh, 2 * hw, 2 * hh)]


def _iec_heating(y: float, w: float, style: Style) -> list[Shape]:
    """Return an IEC heating element: a resistor with three bars across it.

    The source is Siemens B.5, p. 376, "Heater element". Capital X 225/81
    draws the same.
    """
    k = style.sizes
    c, hh = w / 2, k.resistor_half_height
    bars = [c + i * k.element_half_width / 2 for i in (-1, 0, 1)]
    return _iec_resistor(y, w, style) + [Line(x, y - hh, x, y + hh) for x in bars]


def _iec_across(bars: int) -> Draw:
    """Return an IEC resistor or heating element with one end on each line: a body that stands over the lines.

    *bars* is how many bars it has across it: none for a resistor, and three for a heating element.
    """

    def draw(lines: int, nc: bool, style: Style) -> Drawing:
        k = style.sizes
        ys, w = line_ys(lines, style), snap(k.width, style)
        c, hw = w / 2, k.resistor_half_height
        top, high = ys[0] - k.round_margin, ys[-1] - ys[0] + 2 * k.round_margin
        shapes: list[Shape] = [Line(0, y, c - hw, y) for y in ys]
        shapes.append(Rect(c - hw, top, 2 * hw, high))
        for i in range(1, bars + 1):
            y = top + high * i / (bars + 1)
            shapes.append(Line(c - hw, y, c + hw, y))
        return finish(shapes, w, line_pins(ys, w, out=False), style)

    return draw


def _iec_reactor(y: float, w: float, style: Style) -> list[Shape]:
    """Return an IEC reactor: a winding alone.

    The source is Siemens B.5, p. 378, "Inductance / coil / winding / reactor".
    """
    return _coiled(y, w, style)


def _iec_capacitor(y: float, w: float, style: Style) -> list[Shape]:
    """Return an IEC capacitor: two straight plates.

    The source is Siemens B.5, p. 378, "Capacitor, general". Capital X 226/3
    draws the same.
    """
    k = style.sizes
    c, g = w / 2, k.inner_half_gap
    return [*_leads(y, w, c - g, c + g), *_plates(c, y, g, k.plate_half_height, False, k)]


# ── The table ──────────────────────────────────────────────────────────

_BOX = _box(_rect)
_CARD = _box(_rect, "card")
_CONTACT = Entry(
    _poles_nc(_contact, _between(lambda k: k.plate_half_height)), per_line=True, nc=True
)
_COIL = Entry(_round(lambda k: k.coil_radius, _nothing), per_line=False)
# IEC 60617 marks the cores of one cable with a loop across them, and a shielded cable with
# a dashed loop. Nobody has checked the capsule and the slash against the text of the standard.
_CABLE = _cable(dashed=False)
_SHIELDED_CABLE = _cable(dashed=True)

_PILOTS = {"lamp": _pilot(""), **{"lamp_" + name: _pilot(name) for name in "RGAYWB"}}
_IEC_LAMP = Entry(_round(lambda k: k.coil_radius, _lamp_cross), per_line=False, colored=True)

ANSI: Mapping[str, Entry] = MappingProxyType(
    {
        "contact": _CONTACT,
        "power_contact": _CONTACT,
        "overload_contact": _CONTACT,
        "on_delay_contact": _switch(_us_contact, _fork),
        "off_delay_contact": _switch(_us_contact, _arrowhead),
        "limit_switch": _switch(_limit),
        "float_switch": _switch(_us_contact, _ball),
        "pressure_switch": _switch(_us_contact, _diaphragm),
        "flow_switch": _switch(_us_contact, _vane),
        "temp_switch": _switch(_us_contact, _heat),
        "pushbutton": Entry(_poles_nc(_push), per_line=True, nc=True),
        "mushroom": Entry(_poles_nc(_mushroom), per_line=True, nc=True),
        **_selectors(_bridged),
        "limit_switch_held": _switch(_held),
        "maintained_pushbutton": Entry(_poles_nc(_maintained), per_line=True, nc=True),
        "foot_switch": _switch(_foot),
        "speed_switch": Entry(_speed, per_line=False, nc=True),
        "prox": Entry(_prox_switch, per_line=True, nc=True),
        "fuse": Entry(_poles(_fuse, link=False), per_line=True, rated=True),
        "breaker": Entry(_poles(_breaker), per_line=True, rated=True),
        "disconnect": Entry(_poles(_knife, link=_blade_links(1)), per_line=True),
        "fused_disconnect": Entry(
            _poles(
                _fused_knife,
                link=_handle_link,
                width=lambda k: 6 * (k.post + k.post_radius),
            ),
            per_line=True,
            rated=True,
        ),
        "overload": Entry(
            _poles(_overload, _between(lambda k: k.loop_radius)), per_line=True, rated=True
        ),
        "terminal": Entry(
            _poles(_terminal, link=False, width=lambda k: 2 * k.terminal_radius, names="marking"),
            per_line=True,
        ),
        # A core of a cable that a sheet draws alone is a slash on its line. A run of cores
        # is a capsule over them with no slash, and a shielded cable's capsule is
        # dashed. The IEC set draws them so too.
        "core": Entry(
            _poles(_core, link=False, width=lambda k: 4 * k.core_slash_half, names="marking"),
            per_line=True,
        ),
        "cable": Entry(_evenly(_CABLE), per_line=False, spread=_CABLE),
        "shielded_cable": Entry(_evenly(_SHIELDED_CABLE), per_line=False, spread=_SHIELDED_CABLE),
        # The window of a sensor that the lines pass through, whatever the sensor puts out.
        "current_transformer": Entry(_spans(_window), per_line=False, rated=True),
        "resistor": Entry(
            _poles(_element("RES"), link=False), per_line=True, across=_element_across("RES")
        ),
        "potentiometer": Entry(
            _potentiometer(_element("RES"), lambda k: k.element_half_height),
            per_line=False,
            partial=True,
            outputs=1,
        ),
        "reactor": Entry(
            _poles(_reactor, link=False), per_line=True, rated=True, across=_upended(_reactor)
        ),
        "capacitor": Entry(
            _poles(_capacitor, link=False), per_line=True, across=_upended(_capacitor)
        ),
        "heating_element": Entry(
            _poles(_element("H"), link=False), per_line=True, across=_element_across("H")
        ),
        "coil": _COIL,
        # A US drawing marks the timer's contact, and prints the delay in words at the coil.
        "on_delay_coil": _COIL,
        "off_delay_coil": _COIL,
        **_PILOTS,
        "motor": _motor(),
        # These two state the phases of the motor too, and the NEC table of its current follows
        # from them (`ferrule.motors.PHASES`).
        "motor_1ph": _motor("1~"),
        "motor_3ph": _motor("3~"),
        "valve": Entry(_valve, per_line=False),
        "horn": Entry(_spans(_horn), per_line=False),
        "transformer": Entry(_transformer, per_line=False, partial=True),
        "thermocouple": Entry(
            _thermocouple(left=False), per_line=False, through=_thermocouple(left=True)
        ),
        # The symbol of a part whose `symbol=` the set does not list (`ferrule.built.BOX`).
        "box": _BOX,
        # The default of a role that has no drawing of its own, and the parts of a module.
        # The figure of the module's block draws the parts of a module.
        **dict.fromkeys(
            (
                "path",
                "transform",
                "input",
                "source",
                "port",
                "reference",
                "hmi",
                "power_supply",
            ),
            _BOX,
        ),
        **dict.fromkeys(("plc_input", "plc_output", "plc_analog_input", "plc_power"), _CARD),
    }
)
"""Every symbol of the ANSI set, by the name that a part's `symbol=` gives."""

_IEC_CONTACT = Entry(_poles_nc(_iec_contact), per_line=True, nc=True)
_IEC_COIL = Entry(_iec_coil, per_line=False)

IEC: Mapping[str, Entry] = MappingProxyType(
    {
        # The IEC set draws the ANSI drawing of each symbol that it does not list below,
        # because the drawing is the same in IEC 60617: a motor, a horn, a thermocouple and a box.
        **ANSI,
        **dict.fromkeys(_PILOTS, _IEC_LAMP),
        "contact": _IEC_CONTACT,
        "power_contact": Entry(_poles_nc(_iec_power), per_line=True, nc=True),
        "overload_contact": _sensing(_thermal),
        "on_delay_contact": _iec_timed(dome=True),
        "off_delay_contact": _iec_timed(dome=False),
        "limit_switch": _switch(_iec_limit),
        "float_switch": _sensing(_level),
        "pressure_switch": _sensing(_sensed("P")),
        "flow_switch": _sensing(_paddle),
        "temp_switch": _sensing(_sensed("θ")),
        "pushbutton": _switch(_iec_blade, _pushed, lambda k: k.push_link),
        "mushroom": _switch(_iec_blade, _dome, lambda k: k.push_link),
        # Sam ruled for the drawing of an ordinary limit switch here. IEC draws a held contact as
        # the other form of the contact, so only the pin numbers would say that it is held.
        "limit_switch_held": _switch(_iec_limit),
        "maintained_pushbutton": _switch(_iec_blade, _latched, lambda k: k.push_link / 2),
        "foot_switch": _switch(_iec_blade, _pedal, lambda k: k.push_link),
        **_selectors(_iec_turned),
        "speed_switch": _sensing(_governor),
        "prox": Entry(_iec_prox, per_line=False, nc=True),
        "valve": Entry(_iec_valve, per_line=False),
        "fuse": Entry(_poles(_iec_fuse, link=False), per_line=True, rated=True),
        "breaker": Entry(_poles(_iec_breaker), per_line=True, rated=True),
        "disconnect": Entry(_poles(_iec_disconnect, link=_blade_links(-1)), per_line=True),
        "fused_disconnect": Entry(
            _poles(_iec_fused_disconnect, link=_fuse_links), per_line=True, rated=True
        ),
        "overload": Entry(
            _poles(_iec_overload, _between(lambda k: k.thermal_half_height)),
            per_line=True,
            rated=True,
        ),
        "terminal": Entry(
            _poles(
                _iec_terminal, link=False, width=lambda k: 2 * k.terminal_radius, names="marking"
            ),
            per_line=True,
        ),
        "current_transformer": Entry(_spans(_iec_window), per_line=False, rated=True),
        "resistor": Entry(
            _poles(_iec_resistor, link=False), per_line=True, across=_iec_across(bars=0)
        ),
        "potentiometer": Entry(
            _potentiometer(_iec_resistor, lambda k: k.resistor_half_height),
            per_line=False,
            partial=True,
            outputs=1,
        ),
        "reactor": Entry(
            _poles(_iec_reactor, link=False),
            per_line=True,
            rated=True,
            across=_upended(_iec_reactor),
        ),
        "capacitor": Entry(
            _poles(_iec_capacitor, link=False), per_line=True, across=_upended(_iec_capacitor)
        ),
        "heating_element": Entry(
            _poles(_iec_heating, link=False), per_line=True, across=_iec_across(bars=3)
        ),
        "coil": _IEC_COIL,
        "on_delay_coil": Entry(_iec_timer_coil("on"), per_line=False),
        "off_delay_coil": Entry(_iec_timer_coil("off"), per_line=False),
        "transformer": Entry(_iec_transformer, per_line=False, partial=True),
    }
)
"""Every symbol of the IEC set, by the name that a part's `symbol=` gives."""

SYMBOLS: Mapping[SymbolSet, Mapping[str, Entry]] = MappingProxyType({"ansi": ANSI, "iec": IEC})
"""Every set of symbols, by its name. `Style.symbol_set` names the set that a sheet draws."""

HINGES: Mapping[SymbolSet, Literal["in", "out"]] = MappingProxyType({"ansi": "in", "iec": "out"})
"""The pin that the blade of a contact hangs on, in each set.

The plates of an ANSI contact have no hinge, and its other contacts hang on
pin "in". An IEC blade hangs on pin "out". It leans over the line when the
contact is open at rest, and under the line when it is closed. The blade of a
selector switch leans by the position of its lever instead.
"""

NAMES = frozenset.intersection(*(frozenset(entries) for entries in SYMBOLS.values()))
"""Every `symbol=` that every set lists. The build warns about any other (`symbol-unknown`)."""
