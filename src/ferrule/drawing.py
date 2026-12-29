"""What draws a symbol, and what the symbol then consists of: ink, pins and text slots.

A symbol is drawn once, with its lines running to the right. The function
that draws it returns a `Drawing`: the shapes, the pins where the lines
meet them, and which texts the symbol prints (`Names`). A `Drawing` says
nothing about the direction of the page or about where a text stands.
`turned()` turns the drawing to the `Flow` of the page, and the rules of
`ferrule.labels` then give each text a `Slot`.

Every symbol is built with `line_ys()`, `snap()`, `line_pins()`,
`finish()` and `stubbed()`. docs/symbols.md, "How to write a symbol", shows
them in use.
"""

from __future__ import annotations

import math
from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Literal

from ferrule import fonts
from ferrule.flow import Way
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
from ferrule.style import Style

PinName = Literal["in", "out", "earth", "return", "spare"]
StubName = Literal["earth", "return"]
"""A stub that a sheet can draw from a symbol, by the name of its pin. It leaves the symbol across the lines."""
SlotName = Literal[
    "tag",
    "spring",
    "port",
    "cable",
    "description",
    "refs",
    "pin",
    "address",
    "position",
    "strip",
    "screw",
    "rail",
]
Terminals = tuple[tuple[PinName, int], ...]
"""The pins where a part has a terminal, as (pin, line)."""
Names = Literal["outside", "inside", "card", "marking", "cable"]
"""Where a symbol prints the names of its pins.

- "outside": by each pin, outside the symbol.
- "inside": inside the symbol, by each pin, as on a box.
- "card": the symbol is the box of a PLC card. It prints the name of each
  terminal inside the box, by the terminal, and the PLC address of each
  line past the name.
- "marking": the symbol is a terminal. It prints its strip and its screw,
  and no pin name.
- "cable": the symbol is the capsule of a cable. It prints the marking of
  each core, such as its color, in the middle of the capsule, and "spare" at
  the end of a spare.
"""

FONTS: dict[SlotName, Font] = {
    "tag": "tag",
    "spring": "description",
    "port": "port",
    "cable": "cable",
    "description": "description",
    "refs": "xref",
    "pin": "pin",
    "address": "description",
    "position": "pin",
    "strip": "pin",
    "screw": "pin",
    "rail": "rail",
}
"""The text role of each slot."""


@dataclass(frozen=True)
class Pin:
    """A place where line *line* of a part meets its symbol: a port of the symbol.

    `name` is "in" where the line enters and "out" where it leaves. `step`
    is how x and y change on the way out of the symbol. The wire leaves
    the pin that way. Pin "earth" is on the bottom of a level symbol, on
    line 0. No row's line meets it. The stub to an earth
    mark leaves it when the device has an earth pin on an earth rail. Pin
    "return" is on the bottom of a sensor too. The stub to the name of the
    device's return leaves it. Pin "spare" is the free
    end of the stub of a spare core, on a line of its own under the cores
    of a cable. No line meets it. On an upright page, "in" is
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
    step: tuple[Way, Way]
    bare: bool = False


@dataclass(frozen=True)
class Slot:
    """A place for one text of a part, with the baseline of its first line at y.

    `name` says which text goes there. "tag" is the part's tag, and
    "cable" is the tag of a cable. "port" is the tag and a pin as one
    text, such as "HMI1:+". A box prints it in place of the tag when its
    line has one pin name. "description" is the device's description,
    "refs" the lines of cross-references, and "pin" the name of a pin. On
    a "pin" slot, `pin` and `line` name the pin, such as "in" of line 0. A box also has a "pin"
    slot in the middle of each line, with `pin` None, for a line whose two
    pins have one name. The box of a PLC card has an "address" slot for the
    PLC address of each line, such as "X001". A terminal has "strip" and
    "screw" for the name of its strip and of its screw. "rail" is the name
    of a return, at the end of the stub from pin "return". A selector switch has a "position" slot
    for the word of each position, by its lever, and `line` counts them from
    left to right. Its "spring" slot says which positions spring back.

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

    `lift` is how far up a text moves when a letter of it reaches under the
    baseline (`ferrule.fonts.hangs`). A slot has one when it stands so close
    over the ink of its symbol that such a letter would touch the ink.

    `angle` turns the text about its place, clockwise. On an upright page,
    the name and the references of a page cut read from the bottom up, at -90.
    If the style turns the names of the pins, then the names of the pins, the
    screw of a terminal and the marking of a core do too. "Past the end of the
    widest line" then counts along the text.

    `into` names the slot that prints
    this slot's text joined to its own, or None. A terminal can print its
    strip and its screw as one text, such as "TB4-1". A slot with `into`
    prints nothing itself.

    `clear` names the slots whose texts stand between this slot and the
    symbol. It is empty when no text does. A symbol does not hold the
    texts, so `x` and `y` are where the slot stands when none of them prints.
    `Symbol.cleared()` takes the boxes of the texts. It moves a slot that is
    anchored at its end left, until the slot ends `Style.label_gap` left of
    the leftmost box, or `Style.text_gap` left of a text that reads along
    its line. It moves the slots that are anchored at their middle
    down together, until they stand under each box.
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
    clear: tuple[SlotName, ...] = ()
    beside: bool = False
    angle: float = 0.0
    lift: float = 0.0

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
    references move to. On a level page, a return stub puts both under the
    name of the return. An earth stub puts them under the earth mark when
    the symbol has a pin "out", and beside the symbol when it has none. On an upright page, they
    stay in the stack left of the symbol. `description` is None on a symbol
    that prints no description, such as a PLC card.

    `name` is the slot of the return's name, at the end of the stub, which
    is `Style.earth_stub` from the pin. An earth stub has no name slot, because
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
class Drawing:
    """The ink and the pins of a symbol, and which texts it prints.

    Pin "in" of line 0 is at (0, 0). `width` is the length of the symbol
    along its lines, and `box` is the box of its ink. `names` says where
    the symbol prints the names of its pins, and so which texts it has.

    `leads` has the lead of each stub that the symbol can draw. A lead runs
    from the body of the symbol to the pin of the stub, and it is the one
    place that says where that pin is (`stub_pin()`). So `pins` holds only
    the pins on the lines, and it is an error to list an "earth" or a
    "return" there.

    `stops` has the place by the lever of a selector switch where the word
    of each position goes, from left to right. It is empty for any other
    symbol.

    `terminals` lists the pins of a PLC card where the box has a terminal.
    A box over several outputs prints a supply terminal once, on the first
    line that it feeds. So a card can have fewer terminals than `pins`. The
    tuple is empty for any other symbol.

    `cores` holds what each core in the capsule of a cable prints, such as
    ("1", "BK") (`ferrule.built.BuiltCable.printed`). It is empty for any
    other symbol.

    The function that draws a symbol draws it with its lines running to
    the right, and `turned()` returns it on the page. A text among the
    shapes, such as the "M" of a motor, has the anchor "middle".
    """

    shapes: tuple[Shape, ...]
    box: Box
    width: float
    pins: tuple[Pin, ...]
    names: Names = "outside"
    leads: Mapping[StubName, Line] = field(default_factory=dict)
    stops: tuple[tuple[float, float], ...] = ()
    terminals: Terminals = ()
    cores: tuple[tuple[str, ...], ...] = ()

    def __post_init__(self) -> None:
        for pin in self.pins:
            if pin.name in ("earth", "return"):
                raise ValueError(
                    f"pin {pin.name!r} is in the pins of a drawing. "
                    f"Add its stub with stubbed() instead, and the pin stands at the end of it"
                )
        for shape in self.shapes:
            if isinstance(shape, Text) and shape.anchor != "middle":
                raise ValueError(f"the text {shape.text!r} of a symbol needs the anchor 'middle'")


def turned(drawing: Drawing, style: Style) -> Drawing:
    """Return *drawing* with its lines running the way that `Style.circuits` says.

    Every shape and every pin goes through `Flow.xy`. A text inside the
    symbol, such as the "M" of a motor, is anchored at its middle. The
    middle moves with the symbol, and the text still reads from left to
    right.
    """
    flow = style.circuits

    def points(*found: tuple[float, float]) -> tuple[tuple[float, float], ...]:
        return tuple(flow.xy(x, y) for x, y in found)

    def line(found: Line) -> Line:
        (x1, y1), (x2, y2) = points((found.x1, found.y1), (found.x2, found.y2))
        return replace(found, x1=x1, y1=y1, x2=x2, y2=y2)

    def pin(found: Pin) -> Pin:
        x, y = flow.xy(found.x, found.y)
        return replace(found, x=x, y=y, step=flow.xy(*found.step))

    def box(found: Box) -> Box:
        return Box(*flow.xy(found.x, found.y), *flow.xy(found.w, found.h))

    def shape(found: Shape) -> Shape:
        match found:
            case Line():
                return line(found)
            case Polyline() | Polygon():
                return replace(found, points=points(*found.points))
            case Circle():
                cx, cy = flow.xy(found.cx, found.cy)
                return replace(found, cx=cx, cy=cy)
            case Arc():
                cx, cy = flow.xy(found.cx, found.cy)
                start, end = flow.sweep(found.start, found.end)
                return replace(found, cx=cx, cy=cy, start=start, end=end)
            case Rect():
                at = box(Box(found.x, found.y, found.w, found.h))
                return replace(found, x=at.x, y=at.y, w=at.w, h=at.h)
            case Text():
                # The middle of a text is about a third of its size above its baseline.
                third = style.types[found.role].size / 3
                x, y = flow.xy(found.x, found.y - third)
                return replace(found, x=x, y=y + third)

    return Drawing(
        tuple(shape(each) for each in drawing.shapes),
        box(drawing.box),
        drawing.width,
        tuple(pin(each) for each in drawing.pins),
        drawing.names,
        {name: line(lead) for name, lead in drawing.leads.items()},
        points(*drawing.stops),
        drawing.terminals,
        drawing.cores,
    )


def stub_pin(name: StubName, lead: Line, style: Style) -> Pin:
    """Return pin *name*, at the end of the *lead* of its stub.

    A stub leaves the symbol across the lines of the pages of *style*.
    """
    return Pin(name, 0, lead.x2, lead.y2, style.circuits.xy(0, 1))


def stub_end(pin: Pin, style: Style) -> tuple[float, float]:
    """Return where the stub that leaves *pin* ends: `Style.earth_stub` from the pin, away from the symbol."""
    dx, dy = pin.step
    return pin.x + dx * style.earth_stub, pin.y + dy * style.earth_stub


def slash(x: float, y: float, dx: float, dy: float) -> Line:
    """Return the slash across a wire, with its middle at (x, y), that reaches *dx* to each side and *dy* up and down."""
    return Line(x - dx, y + dy, x + dx, y - dy, "detail")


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


def mirrored(shape: Shape, width: float, over: bool, style: Style) -> Shape:
    """Return *shape* of a level symbol of *width*, with its left and its right swapped.

    With *over*, what stands under the line at y = 0 stands over it too, and
    the other way round. A text still reads from left to right.
    """
    way = -1 if over else 1

    def at(x: float, y: float) -> tuple[float, float]:
        return width - x, way * y

    match shape:
        case Line():
            (x1, y1), (x2, y2) = at(shape.x1, shape.y1), at(shape.x2, shape.y2)
            return replace(shape, x1=x1, y1=y1, x2=x2, y2=y2)
        case Polyline() | Polygon():
            return replace(shape, points=tuple(at(x, y) for x, y in shape.points))
        case Circle():
            cx, cy = at(shape.cx, shape.cy)
            return replace(shape, cx=cx, cy=cy)
        case Arc():
            cx, cy = at(shape.cx, shape.cy)
            # Two swaps are half a turn. One swap also changes which end of the arc comes first.
            start = (shape.start + 180 if over else 180 - shape.end) % 360
            return replace(shape, cx=cx, cy=cy, start=start, end=start + shape.end - shape.start)
        case Rect():
            top = -shape.y - shape.h if over else shape.y
            return replace(shape, x=width - shape.x - shape.w, y=top)
        case Text():
            # The middle of a text is about a third of its size above its baseline.
            third = style.types[shape.role].size / 3
            x, y = at(shape.x, shape.y - third)
            return replace(shape, x=x, y=y + third)


def ink(shapes: Sequence[Shape], style: Style) -> Box:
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


# ── To write a symbol ──────────────────────────────────────────────────


def snap(length: float, style: Style) -> float:
    """Return *length* rounded up to the grid, so that a pin at that distance is on the grid."""
    return math.ceil(length / style.grid - 1e-9) * style.grid


def line_ys(lines: int, style: Style) -> list[float]:
    """Return the y of each line of a symbol on *lines* lines. Line 0 is at 0."""
    return [i * style.line_gap for i in range(lines)]


def line_pins(ys: Sequence[float], width: float, out: bool = True) -> list[Pin]:
    """Return pin "in" on the left of the line at each of *ys*, and pin "out" on the right, at x = *width*.

    *out* is False for a symbol with no pin on its right, such as a motor.
    """
    pins = [Pin("in", i, 0, y, (-1, 0)) for i, y in enumerate(ys)]
    if out:
        pins += [Pin("out", i, width, y, (1, 0)) for i, y in enumerate(ys)]
    return pins


def finish(
    shapes: Sequence[Shape],
    width: float,
    pins: Sequence[Pin],
    style: Style,
    names: Names = "outside",
) -> Drawing:
    """Return the drawing of *shapes* and *pins*, with the box of its ink worked out."""
    return Drawing(tuple(shapes), ink(shapes, style), width, tuple(pins), names)


def stubbed(
    drawing: Drawing,
    name: StubName,
    low: float,
    style: Style,
    foot: float | None = None,
    middle: float | None = None,
) -> Drawing:
    """Return *drawing* with stub *name* under the middle of its body, which ends at y = *low*.

    The pin of the stub is on the grid, at *foot* or below it. *foot* is
    *low* when it is not given. The lead of the stub runs down to the pin.
    *middle* is the x of a body that is not in the middle of the width, such
    as the core of a US transformer. Its pin is on the grid only in y.
    """
    middle = drawing.width / 2 if middle is None else middle
    lead = Line(middle, low, middle, snap(low if foot is None else foot, style))
    return replace(drawing, leads={**drawing.leads, name: lead})
