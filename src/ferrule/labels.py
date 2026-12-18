"""Say where each text of a page stands by its line or its symbol, on a level page and on an upright one.

A text reads from left to right on both pages. So you can't turn a level
page's labels to get an upright page's labels. `LABELS` has one `Labels`
for each `Flow`, and it is the one table of what differs. The code of a
page looks up its `Labels` once, and it asks no other question about
labels.

Most rules are the same on both pages when you count along the lines and
across them, such as "a pin's name stands off the end of its line and
beside it". Each of those is one method of `Labels`. The entries of the
table are what the methods read: the side of a line that each text stands
on (`Sides`), and one function for each rule that differs.

`Labels.slots()` gives a symbol its text slots, from a `Drawing` that
`ferrule.drawing.turned()` has turned to the page. It reads the ink, the
pins and `Drawing.names`. So the function that draws a symbol states no
place for a text, and it does not know which way the page runs.
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from types import MappingProxyType
from typing import Literal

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
    core_slash,
    stub_end,
)
from ferrule.flow import LEVEL, UPRIGHT, WAY, Flow
from ferrule.scene import Anchor, Text
from ferrule.style import Style, Texts

Way = Literal[-1, 0, 1]
"""A way from a place: -1 is back along the lines, or to the side before a line. 1 is the other way, and 0 is neither.

The side before a line is over a level line, and left of an upright one.
"""

STACK: Mapping[Names, tuple[tuple[SlotName, ...], tuple[SlotName, ...]]] = MappingProxyType(
    {
        "outside": (("tag",), ("description", "refs")),
        "inside": (("tag",), ("refs",)),
        "marking": ((), ("refs",)),
        "cable": (("tag", "description"), ("refs",)),
    }
)
"""The texts about a symbol as a whole, in the order that they read down the page.

A level symbol has the first group over it and the second group under it.
An upright symbol has them all in one stack on its left.
"""

# The angle of a text that reads from the bottom up.
_UP = -90.0


@dataclass(frozen=True)
class Sides:
    """The side of a line that each text by the line stands on.

    `number` is the side of a wire number, and `number_angle` is the angle
    that the number reads at. `pin` is the side of a pin's name outside
    its symbol, and `inside` the side of one inside a box. `marking` is
    the side of a terminal that its strip and its screw stand on, when
    they print as one text.
    """

    number: Way
    pin: Way
    inside: Way
    marking: Way
    number_angle: float = 0.0


@dataclass(frozen=True)
class Labels:
    """The places of the texts of one flow.

    The fields are the entries of the table, and the methods are the
    rules that both flows share.

    - `sides(texts)` returns the side of its line that each text stands on.
    - `stack(drawing, names, style)` returns the slots of the texts of
      `STACK`. *names* holds the slots of the pin names and the markings,
      which the stack stands clear of.
    - `by_stub(drawing, stack, name, style)` returns the slots of *stack*
      when the sheet draws a stub. *name* is the slot of the name at the
      end of the stub, or None.
    - `core(drawing, across, line, style)` returns the slot of the marking
      of a cable's core. *across* is where the core runs.
    - `stub_clear(style)` returns the least space between a stub and the
      pin names beside it.
    - `past_plugs(half, reach)` returns how far the pin names beside a stub
      move when molded plugs stand on the stub, along the lines and across
      them. The chevrons of the plugs reach *half* to each side of the
      stub and *reach* out from the pin.
    - `room(style)` returns the least room that a symbol needs before its
      first line, across the lines, for the labels that stand there.
    - `end(x, y, style)` returns where the first text past the end of a
      line starts, for a line that ends at (*x*, *y*).
    """

    flow: Flow
    sides: Callable[[Texts], Sides]
    stack: Callable[[Drawing, Sequence[Slot], Style], tuple[Slot, ...]]
    by_stub: Callable[[Drawing, Sequence[Slot], Slot | None, Style], tuple[Slot, ...]]
    core: Callable[[Drawing, float, int, Style], Slot]
    stub_clear: Callable[[Style], float]
    past_plugs: Callable[[float, float], tuple[float, float]]
    room: Callable[[Style], float]
    end: Callable[[float, float, Style], tuple[float, float]]

    def number(self, middle: float, across: float, text: str, style: Style) -> Text:
        """Return wire number *text* beside its line.

        *middle* is the middle of the line's run, counted along the lines,
        and *across* is where the line runs.
        """
        sides = self.sides(style.texts)
        gap = style.label_gap
        if not sides.number_angle:
            size = style.types["number"].size
            x, y, anchor = _off(self.flow, (middle, across), (0, sides.number), (0, gap), size)
            return Text(x, y, text, "number", anchor)
        # A turned text has ink on both sides of its baseline, so it stands by its box.
        box = fonts.text_box(0, 0, "", "number", "middle", style, sides.number_angle)
        _, _, first, last = self.flow.spans(box)
        base = gap - first if sides.number > 0 else -gap - last
        x, y = self.flow.xy(middle, across + base)
        return Text(x, y, text, "number", "middle", sides.number_angle)

    def slots(self, drawing: Drawing, style: Style) -> tuple[Slot, ...]:
        """Return the slot of each text that *drawing* prints when the sheet draws no stub."""
        names = self._names(drawing, style)
        return (*self.stack(drawing, names, style), *names)

    def stub(
        self, drawing: Drawing, name: StubName, slots: Sequence[Slot], style: Style
    ) -> Stub | None:
        """Return stub *name* of *drawing* with its slots, or None when the symbol has no such stub.

        *slots* holds the slots of the symbol with no stub. The names of
        the stub's pins stand beside the stub, off its pin. The name of a
        return stands past the end of the stub. A text beside an earth
        mark stands right of the mark, at the middle of its height.
        """
        lead = drawing.leads.get(name)
        if lead is None:
            return None
        pin = next(p for p in drawing.pins if p.name == name)
        ex, ey = stub_end(pin, style)
        beside = (self.stub_clear(style), style.pin_gap)
        pins = self._slot("pin", self._at(pin.x, pin.y), (-1, 1), beside, style, name)
        end = mark = None
        if name == "return":
            end = self._slot("rail", self._at(ex, ey), (0, 1), (0, style.label_gap), style)
        else:
            reach, half = style.earth_extent
            right, _ = self.flow.xy(half, reach)
            _, middle = self.flow.xy(0, reach / 2)
            baseline = ey + middle + style.types["rail"].size / 3
            mark = Slot("rail", ex + right + style.label_gap, baseline, "start")
        stack = [slot for slot in slots if slot.name in STACK[drawing.names][1]]
        found = {slot.name: slot for slot in self.by_stub(drawing, stack, end, style)}
        return Stub(lead, found.get("description"), found["refs"], end, pins, mark)

    def plugged(self, pin: Pin, half: float, reach: float) -> tuple[float, float]:
        """Return how far in x and y the names of *pin* move when molded plugs stand at the pin.

        The name of a pin on a line moves out along the line, past the
        chevrons of the plugs. *half* and *reach* are those of
        `past_plugs`, which says how the names beside a stub move.
        """
        if pin.name in ("earth", "return"):
            return self.flow.xy(*self.past_plugs(half, reach))
        dx, dy = WAY[pin.side]
        return dx * reach, dy * reach

    def _names(self, drawing: Drawing, style: Style) -> list[Slot]:
        """Return the slots of the pin names, or of the markings, as `Drawing.names` says."""
        sides = self.sides(style.texts)
        middle = drawing.width / 2
        match drawing.names:
            case "outside" | "inside":
                return self._pins(drawing, style, inside=drawing.names == "inside")
            case "marking":
                # A terminal prints its strip before its line and its screw after it, or both
                # as one text on the side that the flow says.
                _, _, first, last = self.flow.spans(drawing.box)
                gap = (0, style.pin_gap)
                strip = self._slot("strip", (middle, first), (0, -1), gap, style)
                screw = self._slot("screw", (middle, last), (0, 1), gap, style)
                if style.texts.terminals == "split":
                    return [strip, screw]
                one = strip if sides.marking < 0 else screw
                return [replace(one, name="screw"), replace(one, name="strip", into="screw")]
            case "cable":
                cores = [p for p in drawing.pins if p.name in ("in", "spare")]
                spares = [p for p in cores if p.name == "spare"]
                gap = (style.pin_gap, 0)
                return [
                    self.core(drawing, self.flow.across(p.x, p.y), p.line, style) for p in cores
                ] + [
                    self._slot("pin", self._at(p.x, p.y), (1, 0), gap, style, p.name, p.line)
                    for p in spares
                ]

    def _pins(self, drawing: Drawing, style: Style, inside: bool) -> list[Slot]:
        """Return the slot of each name of a pin on a line.

        The name stands off its pin along the line, out of the symbol or
        into a box. It stands on its side of the line, or on the line
        itself inside a level box, because no ink runs there. A box also
        has a slot in the middle of each line, for a line whose two pins
        have one name.
        """
        sides = self.sides(style.texts)
        side = sides.inside if inside else sides.pin
        gap = (style.text_gap if inside else style.pin_gap, style.pin_gap)
        slots: list[Slot] = []
        for pin in drawing.pins:
            if pin.name not in ("in", "out"):
                continue
            out = (pin.name == "out") != inside
            way: tuple[Way, Way] = (1 if out else -1, side)
            slots.append(
                self._slot("pin", self._at(pin.x, pin.y), way, gap, style, pin.name, pin.line)
            )
        if inside:
            for pin in (p for p in drawing.pins if p.name == "in"):
                at = (drawing.width / 2, self.flow.across(pin.x, pin.y))
                slots.append(self._slot("pin", at, (0, side), gap, style, None, pin.line))
        return slots

    def _at(self, x: float, y: float) -> tuple[float, float]:
        """Return how far (*x*, *y*) is along the lines and across them."""
        return self.flow.along(x, y), self.flow.across(x, y)

    def _slot(
        self,
        name: SlotName,
        at: tuple[float, float],
        way: tuple[Way, Way],
        gap: tuple[float, float],
        style: Style,
        pin: PinName | None = None,
        line: int = 0,
    ) -> Slot:
        """Return slot *name* off the place *at*, as `_off` places its text."""
        x, y, anchor = _off(self.flow, at, way, gap, style.types[FONTS[name]].size)
        return Slot(name, x, y, anchor, pin, line)


def _off(
    flow: Flow,
    at: tuple[float, float],
    way: tuple[Way, Way],
    gap: tuple[float, float],
    size: float,
) -> tuple[float, float, Anchor]:
    """Return the x, the baseline and the anchor of a level text that stands off a place.

    *at* is the place, *way* is the way that the text stands from it, and
    *gap* is the space between them. Each counts along the lines and then
    across them. A text with 0 for a way has its middle at the place, that
    way. *size* is the size of the text. Its middle is about a third of its
    size above its baseline.
    """
    x, y = flow.xy(at[0] + way[0] * gap[0], at[1] + way[1] * gap[1])
    dx, dy = flow.xy(*way)
    anchor: Anchor = "start" if dx > 0 else "end" if dx < 0 else "middle"
    return x, y + (size if dy > 0 else 0 if dy < 0 else size / 3), anchor


def _column(
    names: Sequence[SlotName],
    x: float,
    top: float,
    anchor: Anchor,
    style: Style,
    clear: SlotName | None = None,
) -> tuple[Slot, ...]:
    """Return a slot for each of *names*, one under the other, with the top of the first at *top*."""
    slots: list[Slot] = []
    for name in names:
        after = slots[-1].name if slots else None
        y = top + style.types[FONTS[name]].size
        slots.append(Slot(name, x, y, anchor, after=after, clear=clear))
    return tuple(slots)


# ── Level ──────────────────────────────────────────────────────────────


def _level_sides(texts: Texts) -> Sides:
    """Return the sides of a level line: a pin's name stands under it, and the other texts over it."""
    return Sides(number=-1, pin=1, inside=0, marking=-1)


def _over_and_under(drawing: Drawing, names: Sequence[Slot], style: Style) -> tuple[Slot, ...]:
    """Return the stack of a level symbol: the first group of `STACK` over its ink, and the second under it.

    Both are centred on the width of the symbol. The group under the ink
    starts under the lowest of *names* too. The group over the ink grows
    up, away from the ink.
    """
    above, below = STACK[drawing.names]
    middle, box = drawing.width / 2, drawing.box
    over: list[Slot] = []
    for name in reversed(above):
        after = over[-1].name if over else None
        over.append(Slot(name, middle, box.y - style.label_gap, "middle", grow="up", after=after))
    foot = max(box.y + box.h, *(slot.y for slot in names))
    return (*over, *_column(below, middle, foot + style.label_gap, "middle", style))


def _past_the_stub(
    drawing: Drawing, stack: Sequence[Slot], name: Slot | None, style: Style
) -> tuple[Slot, ...]:
    """Return the slots of *stack* moved clear of a stub, which runs down to where they stand with no stub.

    They go under the name at the end of the stub. An earth mark prints no
    such name. Then they go right of the ink, with the first of them level
    with the middle of the ink.
    """
    moved = [slot.name for slot in stack]
    if name is not None:
        return _column(moved, name.x, name.y + style.text_gap, "middle", style)
    box = drawing.box
    # The middle of a text is about a third of its size above its baseline.
    top = box.y + box.h / 2 - style.types[FONTS[moved[0]]].size * 2 / 3
    return _column(moved, box.x + box.w + style.label_gap, top, "start", style)


def past_slash(width: float, style: Style) -> float:
    """Return where the marking of a core starts along a level cable of *width*: just past the core's slash."""
    return core_slash(width, style) + style.sizes.core_slash_half + style.pin_gap


def _core_over(drawing: Drawing, across: float, line: int, style: Style) -> Slot:
    """Return the marking of a core over its line, past its slash.

    It stands `pin_gap` over the line from the lowest point of its text.
    """
    low = fonts.text_box(0, 0, "", "pin", style=style)
    y = across - style.pin_gap - (low.y + low.h)
    return Slot("pin", past_slash(drawing.width, style), y, "start", None, line)


def _no_room(style: Style) -> float:
    """Return no room. The labels stand over a symbol, and each track grows for the texts that it has."""
    return 0.0


def _end_beside(x: float, y: float, style: Style) -> tuple[float, float]:
    """Return the start of a text whose middle is level with the line.

    The middle of a text is about a third of its size above its baseline.
    """
    return x + style.label_gap, y + style.types["note"].size / 3


# ── Upright ────────────────────────────────────────────────────────────


def _upright_sides(texts: Texts) -> Sides:
    """Return the sides of an upright line: the pin names on the side of `Texts.upright_pins`, and the number on the other.

    A name inside a box stands right of its line, where the box has room
    on every line.
    """
    side: Way = -1 if texts.upright_pins == "left" else 1
    number: Way = 1 if side < 0 else -1
    angle = _UP if texts.upright_numbers == "turned" else 0.0
    return Sides(number=number, pin=side, inside=1, marking=side, number_angle=angle)


def _on_the_left(drawing: Drawing, names: Sequence[Slot], style: Style) -> tuple[Slot, ...]:
    """Return the stack of an upright symbol: every text of `STACK` left of its ink, from its top down.

    The stack stands clear of the pin names left of the lines
    (`Slot.clear`). It starts under the marking left of a terminal, with
    the room that a descender takes.
    """
    before = [slot for slot in names if slot.anchor == "end"]
    marked = [slot.y + style.text_gap for slot in before if slot.name != "pin"]
    clear: SlotName | None = "pin" if any(slot.name == "pin" for slot in before) else None
    above, below = STACK[drawing.names]
    left, top = drawing.box.x - style.label_gap, max([drawing.box.y, *marked])
    return _column((*above, *below), left, top, "end", style, clear)


def _unmoved(
    drawing: Drawing, stack: Sequence[Slot], name: Slot | None, style: Style
) -> tuple[Slot, ...]:
    """Return *stack* as it stands. A stub of an upright symbol leaves on the right, away from the stack."""
    return tuple(stack)


def _core_beside(drawing: Drawing, across: float, line: int, style: Style) -> Slot:
    """Return the marking of a core beside its slash, on the side of the pin names."""
    side = _upright_sides(style.texts).pin
    gap = (0, style.sizes.core_slash_rise + style.pin_gap)
    at = (core_slash(drawing.width, style), across)
    x, y, anchor = _off(UPRIGHT, at, (0, side), gap, style.types["pin"].size)
    return Slot("pin", x, y, anchor, None, line)


def _room_beside(style: Style) -> float:
    """Return the room for the labels that stand left of a symbol."""
    return style.label_room


def _end_under(x: float, y: float, style: Style) -> tuple[float, float]:
    """Return the start of a text whose top is at the end of the line."""
    return x + style.label_gap, y + style.types["note"].size


LABELS: Mapping[Flow, Labels] = MappingProxyType(
    {
        LEVEL: Labels(
            LEVEL,
            sides=_level_sides,
            stack=_over_and_under,
            by_stub=_past_the_stub,
            core=_core_over,
            # The stub runs down beside the names.
            stub_clear=lambda style: style.line_clear,
            # The names stand left of a stub that runs down. They move down with the plugs.
            past_plugs=lambda half, reach: (0, reach),
            room=_no_room,
            end=_end_beside,
        ),
        UPRIGHT: Labels(
            UPRIGHT,
            sides=_upright_sides,
            stack=_on_the_left,
            by_stub=_unmoved,
            core=_core_beside,
            # The stub runs level under the names.
            stub_clear=lambda style: style.pin_gap,
            # The names stand over a stub that runs to the right. The name of a return stands
            # at its end, so they rise over the chevrons and do not move out past them.
            past_plugs=lambda half, reach: (-half, 0),
            room=_room_beside,
            end=_end_under,
        ),
    }
)
"""What differs between the two flows, side by side."""
