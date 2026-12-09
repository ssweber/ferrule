"""ANSI symbols for the parts of a ladder row, drawn as scene shapes.

A part's `symbol=` names its symbol, such as "coil" or "limit_switch". Every
symbol here was drawn for ferrule in the usual ANSI form. None is copied
from another symbol library.

`symbol(name, lines, nc)` returns a `Symbol` in its own coordinates. Pin
"in" of line 0 is at (0, 0), and line i runs at y = i * `Style.line_gap`.
Current enters each line at pin "in", on the left. It leaves at pin "out",
on the right, at x = `Symbol.width`. A motor has no "out" pins.
`place(symbol, x, y)` moves a symbol so that pin "in" of line 0 is at (x, y).

A symbol says where its text goes, and the ladder sheet says what the text
is. Each `Slot` names a role: "tag" for the part's tag, "description" for
the device's description, and "pin" for the name of one pin.

`SYMBOLS` lists every symbol by name, each as an `Entry`. Some symbols,
such as a contact, repeat a pole on each line, with a dashed link between
the poles of one device. Others, such as a motor, span all the lines. A
symbol that `SYMBOLS` does not list is drawn as a box.

The symbols are built from a small kit of pieces that several symbols share:
the leads, a contact's plates and the slash of a normally closed contact, a
switch's blade, the marks hung under a contact, a round body such as a coil,
the poles of one device with the link between them, a box, the pins and the
slots for the text. A symbol with a body of its own, such as a fuse or a
transformer, still uses the kit's leads, poles, pins and slots. Every size
comes from `style.py`, and every pin falls on the grid of `Style.grid`. The
kit is internal. Design §12 says that it becomes the public API once a
project can add symbols of its own.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import dataclass, replace
from typing import Literal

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
    Text,
)
from ferrule.style import STYLE, Style, SymbolSizes

Side = Literal["left", "right", "top", "bottom"]
PinName = Literal["in", "out", "earth", "return"]


@dataclass(frozen=True)
class Pin:
    """A place where line *line* of a part meets its symbol.

    `name` is "in" where the line enters and "out" where it leaves. `side`
    is the side of the symbol that the pin is on. The wire leaves the pin
    away from the symbol, on that side. Pin "earth" is on the bottom, on
    line 0. No row's line meets it. The stub to an earth mark leaves it
    when the device has an earth pin on an earth rail. Pin "return" is on
    the bottom of a sensor too. The stub to the name of the device's return
    leaves it (decisions #175).
    """

    name: PinName
    line: int
    x: float
    y: float
    side: Side


@dataclass(frozen=True)
class Slot:
    """A place for one text of a part, with its baseline at y.

    `role` says which text goes there: "tag" for the part's tag,
    "description" for the device's description, or "pin" for the name of a
    pin. On a "pin" slot, `pin` and `line` name the pin, such as "in" of
    line 0. A terminal's one "pin" slot has `pin` None. It holds the
    terminal's own marking.
    """

    role: Font
    x: float
    y: float
    anchor: Anchor
    pin: PinName | None = None
    line: int = 0


@dataclass(frozen=True)
class Stub:
    """What a symbol draws when its earth pin or its return pin is used.

    `lead` is the line from the symbol's body down to the pin, which is on
    the grid. It has no length when the body ends on the grid. The stub
    takes the place of the description under the symbol.

    `description` is the slot that the description moves to. For an earth
    stub, the slot is beside the symbol. For a return stub, it is under the
    name of the return.

    `name` is the slot of the return's name. It is under the end of the
    stub, which is `earth_stub` below the pin. An earth stub has no name
    slot, because the earth mark shows what the stub connects to.
    """

    lead: Line
    description: Slot
    name: Slot | None = None


@dataclass(frozen=True)
class Symbol:
    """A symbol: its shapes, the box of its ink, its width along the row, its pins and its text slots.

    `earth` is None for a symbol with no pin "earth". For any other, it
    holds what the sheet draws when the device's earth pin is used. `ret`
    is the same for pin "return". The shapes include neither.
    """

    shapes: tuple[Shape, ...]
    box: Box
    width: float
    pins: tuple[Pin, ...]
    slots: tuple[Slot, ...]
    earth: Stub | None = None
    ret: Stub | None = None

    def pin(self, name: PinName, line: int) -> Pin | None:
        """Return pin *name* of line *line*, or None if the symbol has no such pin."""
        for pin in self.pins:
            if pin.name == name and pin.line == line:
                return pin
        return None

    def slot(self, role: Font) -> Slot | None:
        """Return the first slot for *role*, or None if the symbol has none."""
        for slot in self.slots:
            if slot.role == role:
                return slot
        return None


Draw = Callable[[int, bool, Style], Symbol]
"""A function that returns a symbol, from its number of lines, whether it is normally closed, and the style."""


@dataclass(frozen=True)
class Entry:
    """How one symbol is drawn.

    `draw` returns the symbol. `per_line` is True for a symbol that repeats
    on each line, such as a contact. `box` is True for a symbol drawn as a
    box, with each pin's name inside it. `nc` is True for a symbol that has
    a normally closed form. `symbol()` passes False to any other.
    """

    draw: Draw
    per_line: bool
    box: bool = False
    nc: bool = False


def symbol(name: str, lines: int = 1, nc: bool = False, style: Style = STYLE) -> Symbol:
    """Return symbol *name* on *lines* lines, in its own coordinates.

    *nc* is True for the normally closed form of a contact or a switch. A
    name that `SYMBOLS` does not list returns a box.
    """
    found = entry(name)
    return found.draw(max(lines, 1), nc and found.nc, style)


def entry(name: str) -> Entry:
    """Return the entry of symbol *name*, or the entry of a box if `SYMBOLS` does not list it."""
    return SYMBOLS.get(name, _BOX)


def ref_mark_width(style: Style = STYLE) -> float:
    """Return the width of the small contact that `ref_mark()` draws."""
    k = style.symbols
    return 2 * (k.ref_lead + k.ref_half_gap)


def ref_mark(x: float, y: float, nc: bool, style: Style = STYLE) -> list[Shape]:
    """Return the small contact before a cross-reference under a coil, from x, on the line at y.

    It is the kit's contact at the size of the text, with the slash of a
    normally closed one when *nc* is True.
    """
    k = style.symbols
    c = x + k.ref_lead + k.ref_half_gap
    small = replace(k, slash_reach=k.ref_slash_reach)
    shapes = _leads(y, ref_mark_width(style), c - x - k.ref_half_gap, c - x + k.ref_half_gap)
    shapes = [_move(shape, x, 0) for shape in shapes]
    return shapes + _plates(c, y, k.ref_half_gap, k.ref_half_height, nc, small)


def place(sym: Symbol, x: float, y: float, style: Style = STYLE) -> Symbol:
    """Return *sym* moved so that pin "in" of line 0 is at (x, y).

    A pin that lands on the grid of *style* gets the exact place of its
    grid line (`Style.on_grid`), so that it equals the end of the line that
    reaches it.
    """
    on = style.on_grid
    return Symbol(
        tuple(_move(shape, x, y) for shape in sym.shapes),
        Box(sym.box.x + x, sym.box.y + y, sym.box.w, sym.box.h),
        sym.width,
        tuple(replace(p, x=on(p.x + x), y=on(p.y + y)) for p in sym.pins),
        tuple(replace(s, x=s.x + x, y=s.y + y) for s in sym.slots),
        _move_stub(sym.earth, x, y),
        _move_stub(sym.ret, x, y),
    )


def _move_stub(stub: Stub | None, dx: float, dy: float) -> Stub | None:
    if stub is None:
        return None
    slot, name = stub.description, stub.name
    lead = _move(stub.lead, dx, dy)
    assert isinstance(lead, Line)
    return Stub(
        lead,
        replace(slot, x=slot.x + dx, y=slot.y + dy),
        None if name is None else replace(name, x=name.x + dx, y=name.y + dy),
    )


def _move(shape: Shape, dx: float, dy: float) -> Shape:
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


# ── The kit ────────────────────────────────────────────────────────────


def _snap(w: float, style: Style) -> float:
    """Return *w* rounded up to the grid, so that a pin at x = *w* is on the grid."""
    return math.ceil(w / style.grid - 1e-9) * style.grid


def _ys(lines: int, style: Style) -> list[float]:
    """Return the y of each line."""
    return [i * style.line_gap for i in range(lines)]


def _pins(lines: int, w: float, style: Style, out: bool = True) -> list[Pin]:
    """Return pin "in" on the left of each line and pin "out" on the right.

    *out* is False for a symbol with no pin on its right, such as a motor.
    """
    ys = _ys(lines, style)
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


def _blade(y: float, w: float, nc: bool, k: SymbolSizes) -> tuple[list[Shape], float, float]:
    """Return a switch's blade between two posts, and the middle of the blade.

    The blade of a normally open switch rises clear of the right post. The
    blade of a normally closed one rests below it.
    """
    c = w / 2
    reach = k.post + k.post_radius
    shapes = _leads(y, w, c - reach, c + reach)
    shapes += [Circle(c - k.post, y, k.post_radius), Circle(c + k.post, y, k.post_radius)]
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


def _ink(shapes: list[Shape], style: Style) -> Box:
    """Return the box of the ink of *shapes*."""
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
                xs.append(shape.x)
                ys += [shape.y - style.types[shape.role].size, shape.y]
    return Box(min(xs), min(ys), max(xs) - min(xs), max(ys) - min(ys))


def _slots(box: Box, w: float, pins: list[Pin], style: Style, inside: bool) -> list[Slot]:
    """Return the tag slot above *box*, the slots for the pins' names, and the description slot.

    The tag and the description are centred on the symbol's width *w*. A
    pin's name goes under its line, just outside the pin, anchored away
    from the symbol. With *inside*, as on a box, each pin's name goes inside
    the box on its line instead. Each line then also has a slot in the
    middle, with `pin` None, for a line whose pins have one name. A box has
    no description slot.
    """
    pin_size = style.types["pin"].size
    slots = [Slot("tag", w / 2, box.y - style.label_gap, "middle")]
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
        return slots
    last = max(p.y for p in pins)
    low = max(box.y + box.h, last + pin_size + style.pin_gap)
    size = style.types["description"].size
    slots.append(Slot("description", w / 2, low + style.label_gap + size, "middle"))
    return slots


def _finish(
    shapes: list[Shape], w: float, pins: list[Pin], style: Style, inside: bool = False
) -> Symbol:
    """Return a symbol, with the box of its ink and its slots worked out from *shapes* and *pins*."""
    box = _ink(shapes, style)
    return Symbol(tuple(shapes), box, w, tuple(pins), tuple(_slots(box, w, pins, style, inside)))


Pole = Callable[[float, float, Style], list[Shape]]
"""A function that draws one pole on the line at y, from 0 to the width w."""

PoleNC = Callable[[float, float, bool, Style], list[Shape]]
"""A pole with a normally closed form, drawn closed when its third argument is True."""


def _poles(pole: Pole, link: bool = True) -> Draw:
    """Return a symbol that repeats *pole* on each line, with a dashed link between the poles."""

    def draw(lines: int, nc: bool, style: Style) -> Symbol:
        k = style.symbols
        w = _snap(k.width, style)
        ys = _ys(lines, style)
        shapes: list[Shape] = []
        for y in ys:
            shapes += pole(y, w, style)
        if link and lines > 1:
            c = w / 2
            shapes.append(Line(c, ys[0] - k.link_reach, c, ys[-1] + k.link_reach, "link"))
        return _finish(shapes, w, _pins(lines, w, style), style)

    return draw


def _poles_nc(pole: PoleNC) -> Draw:
    """Return a symbol that repeats *pole*, which has a normally closed form, on each line."""

    def draw(lines: int, nc: bool, style: Style) -> Symbol:
        return _poles(lambda y, w, st: pole(y, w, nc, st))(lines, nc, style)

    return draw


def _rect(ys: list[float], w: float, style: Style) -> list[Shape]:
    """Return a box from 0 to *w* across the lines at *ys*."""
    h = style.symbols.box_half_height
    return [Rect(0, ys[0] - h, w, ys[-1] - ys[0] + 2 * h)]


def _boxed(lines: int, nc: bool, style: Style) -> Symbol:
    """Return a box across every line: a part of a module, or a symbol with no drawing of its own."""
    w = _snap(style.symbols.width, style)
    shapes = _rect(_ys(lines, style), w, style)
    return _finish(shapes, w, _pins(lines, w, style), style, inside=True)


Body = Callable[[float, float, float, Style], list[Shape]]
"""A function that draws inside a ring, from the ring's middle x, its centre's y and its radius."""


def _round(smallest: Callable[[SymbolSizes], float], body: Body, right: bool = True) -> Draw:
    """Return a round symbol, such as a coil, that grows to reach every line.

    *smallest* returns its smallest radius. *right* is False for a symbol
    with no pin on its right, such as a motor. Such a symbol has pin
    "earth" on its bottom, and a slot on its right for the description when
    that pin is used. Its width is an even number of grid steps, so that
    the pin, under the middle of the ring, is on the grid.
    """

    def draw(lines: int, nc: bool, style: Style) -> Symbol:
        k = style.symbols
        ys = _ys(lines, style)
        r = max(smallest(k), (ys[-1] - ys[0]) / 2 + k.round_margin)
        w = max(k.width, 2 * (r + k.round_pad))
        w = _snap(w, style) if right else 2 * _snap(w / 2, style)
        shapes, cy = _ring(ys, w, r, right)
        shapes += body(w / 2, cy, r, style)
        found = _finish(shapes, w, _pins(lines, w, style, out=right), style)
        if right:
            return found
        c = w / 2
        earth = Pin("earth", 0, c, _snap(cy + r, style), "bottom")
        size = style.types["description"].size
        beside = Slot("description", c + r + style.label_gap, cy + size / 3, "start")
        stub = Stub(Line(c, cy + r, c, earth.y), beside)
        return replace(found, pins=(*found.pins, earth), earth=stub)

    return draw


Span = Callable[[list[float], float, Style], list[Shape]]
"""A function that draws a body across the lines at the given ys, from 0 to the width w."""


def _spans(body: Span) -> Draw:
    """Return a symbol whose *body* spans every line, with a pin at each end of each line."""

    def draw(lines: int, nc: bool, style: Style) -> Symbol:
        w = _snap(style.symbols.width, style)
        shapes = body(_ys(lines, style), w, style)
        return _finish(shapes, w, _pins(lines, w, style), style)

    return draw


# ── Poles ──────────────────────────────────────────────────────────────


def _contact(y: float, w: float, nc: bool, style: Style) -> list[Shape]:
    k = style.symbols
    c = w / 2
    shapes = _leads(y, w, c - k.plate_half_gap, c + k.plate_half_gap)
    return shapes + _plates(c, y, k.plate_half_gap, k.plate_half_height, nc, k)


def _limit(y: float, w: float, nc: bool, style: Style) -> list[Shape]:
    k = style.symbols
    shapes, mx, my = _blade(y, w, nc, k)
    return shapes + _hang(_wedge, mx, my, y + k.hang, k)


def _temp(y: float, w: float, nc: bool, style: Style) -> list[Shape]:
    """Return a contact with a temperature switch's zigzag hung below it."""
    k = style.symbols
    c = w / 2
    return _contact(y, w, nc, style) + _hang(
        _zigzag, c, y + k.plate_half_height, y + k.plate_half_height + k.hang, k
    )


def _returned(draw: Draw, bottom: Callable[[SymbolSizes], float]) -> Draw:
    """Return *draw* with pin "return" under the middle of its body, on one line (decisions #175).

    *bottom* returns how far below the line the body ends. The pin is on
    the grid below that. When the pin is used, the return's name goes
    under the end of the stub, and the description under the name.
    """

    def draw_returned(lines: int, nc: bool, style: Style) -> Symbol:
        found = draw(lines, nc, style)
        if lines != 1:
            return found
        c, low = found.width / 2, bottom(style.symbols)
        pin = Pin("return", 0, c, _snap(low, style), "bottom")
        name = pin.y + style.earth_stub + style.label_gap + style.types["rail"].size
        below = name + style.text_gap + style.types["description"].size
        stub = Stub(
            Line(c, low, c, pin.y),
            Slot("description", c, below, "middle"),
            Slot("rail", c, name, "middle"),
        )
        return replace(found, pins=(*found.pins, pin), ret=stub)

    return draw_returned


def _prox(y: float, w: float, nc: bool, style: Style) -> list[Shape]:
    k = style.symbols
    c, d = w / 2, k.diamond_half
    shapes = _leads(y, w, c - d, c + d)
    shapes.append(Polygon(((c, y - d), (c + d, y), (c, y + d), (c - d, y))))
    g = k.inner_half_gap
    shapes += [Line(c - d, y, c - g, y), Line(c + g, y, c + d, y)]
    return shapes + _plates(c, y, g, k.inner_half_height, nc, k)


def _fuse(y: float, w: float, style: Style) -> list[Shape]:
    k = style.symbols
    c = w / 2
    hw, hh = k.fuse_half_width, k.fuse_half_height
    return [Line(0, y, w, y), Rect(c - hw, y - hh, 2 * hw, 2 * hh)]


def _breaker(y: float, w: float, style: Style) -> list[Shape]:
    k = style.symbols
    c = w / 2
    reach = k.post + k.post_radius
    shapes = _leads(y, w, c - reach, c + reach)
    shapes += [Circle(c - k.post, y, k.post_radius), Circle(c + k.post, y, k.post_radius)]
    # The arc of a breaker: part of a circle through both posts, centred below the line.
    r = k.breaker_radius
    d = math.degrees(math.asin(k.post / r))
    cy = y + r * math.cos(math.radians(d)) - k.breaker_rise
    shapes.append(Arc(c, cy, r, 270 - d, 270 + d))
    return shapes


def _overload(y: float, w: float, style: Style) -> list[Shape]:
    k = style.symbols
    c, r = w / 2, k.loop_radius
    shapes = _leads(y, w, c - 2 * r, c + 2 * r)
    # A thermal element: one half loop above the line and one below.
    shapes += [Arc(c - r, y, r, 180, 360), Arc(c + r, y, r, 0, 180)]
    return shapes


def _terminal(lines: int, nc: bool, style: Style) -> Symbol:
    """Return a terminal on each line, a circle with a slash, with a slot for its marking above it."""
    k = style.symbols
    r = k.terminal_radius
    w = _snap(2 * r, style)
    c = w / 2
    d = r / math.sqrt(2)
    shapes: list[Shape] = []
    for y in _ys(lines, style):
        shapes += [Circle(c, y, r), Line(c - d, y + d, c + d, y - d)]
        if c > r:
            # The grid made the terminal wider than its circle.
            shapes += _leads(y, w, c - r, c + r)
    box = _ink(shapes, style)
    slots = (Slot("pin", c, box.y - style.pin_gap, "middle"),)
    return Symbol(tuple(shapes), box, w, tuple(_pins(lines, w, style)), slots)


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
    k = style.symbols
    c, hw = w / 2, k.valve_half_width
    top, bottom = ys[0] - k.valve_pad, ys[-1] + k.valve_pad
    shapes: list[Shape] = []
    for y in ys:
        shapes += _leads(y, w, c - hw, c + hw)
    # A solenoid: a box with its winding drawn as a diagonal.
    shapes += [Rect(c - hw, top, 2 * hw, bottom - top), Line(c - hw, bottom, c + hw, top)]
    return shapes


def _horn(ys: list[float], w: float, style: Style) -> list[Shape]:
    k = style.symbols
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
    k = style.symbols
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
    return shapes


def _transformer(lines: int, nc: bool, style: Style) -> Symbol:
    """Return a transformer's windings across the lines, or a box on one line.

    The box on one line is not a module, so its pin names go outside it and
    it keeps a slot for its description.
    """
    if lines < 2:
        w = _snap(style.symbols.width, style)
        return _finish(_rect(_ys(1, style), w, style), w, _pins(1, w, style), style)
    return _spans(_windings)(lines, nc, style)


def _thermocouple(ys: list[float], w: float, style: Style) -> list[Shape]:
    k = style.symbols
    cy = (ys[0] + ys[-1]) / 2
    junction = (k.junction_inset, cy)
    shapes: list[Shape] = [Circle(*junction, k.junction_radius, fill=True)]
    for y in ys:
        shapes.append(Polyline((junction, (w - k.junction_inset, y), (w, y)), "symbol"))
    return shapes


# ── The table ──────────────────────────────────────────────────────────

_BOX = Entry(_boxed, per_line=False, box=True)
_CONTACT = Entry(_poles_nc(_contact), per_line=True, nc=True)
_COIL = Entry(_round(lambda k: k.coil_radius, _nothing), per_line=False)

SYMBOLS: dict[str, Entry] = {
    "contact": _CONTACT,
    "power_contact": _CONTACT,
    "overload_contact": _CONTACT,
    "limit_switch": Entry(_poles_nc(_limit), per_line=True, nc=True),
    "temp_switch": Entry(_poles_nc(_temp), per_line=True, nc=True),
    # The outside advisor of the ladder sheet found no mark for a speed switch on the
    # Tumbler drawings or on the published packages that it compared.
    "speed_switch": _CONTACT,
    "prox": Entry(_returned(_poles_nc(_prox), lambda k: k.diamond_half), per_line=True, nc=True),
    "fuse": Entry(_poles(_fuse, link=False), per_line=True),
    "breaker": Entry(_poles(_breaker), per_line=True),
    "overload": Entry(_poles(_overload), per_line=True),
    "terminal": Entry(_terminal, per_line=True),
    "coil": _COIL,
    "relay_coil": _COIL,
    "lamp": Entry(_round(lambda k: k.coil_radius, _lamp_rays), per_line=False),
    "motor": Entry(_round(lambda k: k.motor_radius, _motor_mark, right=False), per_line=False),
    "valve": Entry(_spans(_valve), per_line=False),
    "horn": Entry(_spans(_horn), per_line=False),
    "transformer": Entry(_transformer, per_line=False),
    "thermocouple": Entry(_spans(_thermocouple), per_line=False),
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
"""Every symbol, by the name that a part's `symbol=` gives."""

NAMES = frozenset(SYMBOLS)
"""Every `symbol=` that this set knows. The build warns about any other (`symbol-unknown`)."""
