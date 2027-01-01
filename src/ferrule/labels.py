"""Say where each text of a page stands by its line or its symbol, on a level page and on an upright one.

Every text of a level page reads from left to right. On an upright page, a
text about a line, such as a wire number, reads along the line, from the
bottom up. A text about a part, such as a tag or the name of a pin, stays
level. A style can turn the names of the pins too
(`ferrule.style.TextLevel.along`). So you can't
turn a level page's labels to get an upright page's labels. `LABELS` has
one `Labels` for each `Flow`, and it is the one table of what differs. The
code of a page looks up its `Labels` once, and it asks no other question
about labels.

Most rules are the same on both pages when you count along the lines and
across them, such as "a pin's name stands off the end of its line and
beside it". Each of those is one method of `Labels`. The fields of `Labels`
are what differs between the pages, and the methods read them.

`Labels.slots()` gives a symbol its text slots, from a `Drawing` that
`ferrule.drawing.turned()` has turned to the page. It reads the ink, the
pins and `Drawing.names`. So the function that draws a symbol states no
place for a text, and it does not know which way the page runs.

`name_slots()` places the texts of a name, such as the name of a rail at the
end of a line. The name goes by the sides that its own lines leave on, and
the rule is the same on both pages. There are two exceptions, because a level
name beside an upright line would push the lines about four gaps apart:

- The name that a page cut adds at an upright line reads along the line, when
  the table of the texts says so (`ferrule.style.TextLevel.along`).
- The name at an arrow to another sheet stands under the arrow on an upright
  page (`Labels.arrow_over_text`).
"""

from __future__ import annotations

from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, replace
from types import MappingProxyType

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
    slash,
    stub_end,
    stub_pin,
)
from ferrule.flow import LEVEL, UPRIGHT, WAY, Flow, Way
from ferrule.scene import Anchor, Font, Line, Side, Text
from ferrule.style import LabelStyle, Style

STACK: Mapping[Names, tuple[tuple[SlotName, ...], tuple[SlotName, ...]]] = MappingProxyType(
    {
        "outside": (("tag",), ("description", "refs")),
        "inside": (("tag", "port"), ("description", "refs")),
        "card": (("tag",), ("refs",)),
        "marking": ((), ("refs",)),
        "cable": (("cable", "description"), ("refs",)),
    }
)
"""The texts about a symbol as a whole, in the order that they read down the page.

A level symbol has the first group over it and the second group under it.
An upright symbol has them all in one stack on its left. A box prints its
"tag" or its "port", and never both, so each stands where the other would.
"""

# The angle of a text that reads from the bottom up.
_UP = -90.0


@dataclass(frozen=True)
class Sides:
    """The side of a line that each text by the line stands on.

    -1 is the side before the line: over a level line, and left of an
    upright one. 1 is the other side, and 0 is on the line itself.

    `number` is the side of a wire number. `pin` is the side of a pin's name
    outside its symbol. Inside a box the name centers on the line. `marking` is
    the side of a terminal that its strip and its screw stand on, when
    they print as one text.
    """

    number: Way
    pin: Way
    marking: Way


@dataclass(frozen=True)
class CardGaps:
    """The space around the texts in the box of a PLC card.

    Along a line, `edge` is the space from the edge of the box to a text,
    and `between` is the space between two texts. Across the lines, `ends`
    is the space from the texts of the first line, and of the last, to the
    edge. When `even` is True, a card that prints addresses has the same
    length whether its lines have terminals at one end or at both.
    """

    ends: float
    edge: float
    between: float
    even: bool


@dataclass(frozen=True)
class CoreTexts:
    """The text of each core in the capsule of a cable, and the room that the texts take.

    `texts` holds a text for each core, such as "BN" or "1 BK". `places` holds the x, the baseline
    and the anchor of each. They count from where the middle of the capsule is on the line of the
    core. `angle` turns the texts.

    `half` is how far the texts reach along the lines, to each side of the middle of the capsule.
    `before` holds how far each text reaches across the lines before its line, and `after` how far
    it reaches past it. On an upright page, a long text reaches further than a short one.
    """

    texts: tuple[str, ...]
    places: tuple[tuple[float, float, Anchor], ...]
    angle: float
    half: float
    before: tuple[float, ...]
    after: tuple[float, ...]

    def text(self, n: int, x: float, y: float) -> Text:
        """Return the text of core *n*, whose line crosses the middle of the capsule at (*x*, *y*)."""
        dx, dy, anchor = self.places[n]
        return Text(x + dx, y + dy, self.texts[n], "pin", anchor, self.angle)


@dataclass(frozen=True)
class Labels:
    """The places of the texts of one flow.

    Each field is an entry of the table: a fact or a rule that differs
    between the pages. Each method is a rule that both pages share.

    - `sides(labels)` returns the side of its line that each text stands on.
    - `up` is the angle of a text that reads along a line. A text along a
      level line is level.
    - `stack_before` is True when all the texts of `STACK` stand before the
      first line of the symbol. On a level page it is False, and they
      stand over the symbol and under it.
    - `marking(along, across, style)` returns the x, the baseline and the
      anchor of the text of a slash whose middle is at (*along*, *across*).
      It is the mark of a wire (`mark`). The text reads at `angle("pin", style)`.
    - `core_gap(style)` returns how far the text of a core in a capsule stands
      from its line (`cores`).
    - `lever(style)` returns where the word of a position stands beside the
      lever of a selector switch: on which side across the lines, and how
      far from its place along them.
    - `stub_gap(half, reach, style)` returns how far the pin names beside a
      stub stand from its pin, back along the lines and out across them.
      The chevrons of the molded plugs on the stub reach *half* to each
      side of the stub and *reach* out from the pin. Both are 0 without a
      plug.
    - `box_gap(style)` returns the gap along a line before, between and
      after the pin names that it prints in a box.
    - `card_gaps(style)` returns the gaps in the box of a PLC card.
    - `card_mark` is True when the reference from a PLC card to its figure
      has the mark of a figure before it.
    - `listed(to_end, up, style)` returns where a coil's contact list
      starts, from the end of the coil's line: the x of its left edge and
      the y of its first line. Each picture ends *to_end* right of the
      left edge. The first line of the list reaches *up* over its own y.
    - `commented(first, last)` returns where the comments past the end of
      the lines start, along the lines. *first* is the first place clear
      of the contact lists. A comment that starts after *last* leaves the
      page.
    - `arrow_over_text` is True when an arrow to another sheet stands over
      its text, which is centered on the line of the arrow. The text ends
      before the loads start. On a
      level page it is False, and the text follows the arrow on one line.
    """

    flow: Flow
    sides: Callable[[LabelStyle], Sides]
    up: float
    stack_before: bool
    marking: Callable[[float, float, Style], tuple[float, float, Anchor]]
    core_gap: Callable[[Style], float]
    lever: Callable[[Style], tuple[Way, float]]
    stub_gap: Callable[[float, float, Style], tuple[float, float]]
    box_gap: Callable[[Style], float]
    card_gaps: Callable[[Style], CardGaps]
    card_mark: bool
    listed: Callable[[float, float, Style], tuple[float, float]]
    commented: Callable[[float, float], float]
    arrow_over_text: bool

    def angle(self, role: Font, style: Style) -> float:
        """Return the angle of a text of kind *role* that is about a line, or about a point on it."""
        return self.up if style.types[role].along else 0.0

    def room(self, style: Style) -> float:
        """Return the least room that a symbol needs before its first line, across the lines, for its stack.

        A stack over a level symbol needs none here, because each track
        grows for the texts that it has.
        """
        return style.label_room if self.stack_before else 0.0

    def comment(self, style: Style) -> tuple[float, float, Anchor]:
        """Return the x, the baseline and the anchor of the first line of a row's comment.

        The place counts from where the comments of the page start along the
        lines, and from the line of the row across them. Beside a level row
        the text starts there, level with the row. Under an upright row it
        is centered on the row.
        """
        return _off(self.flow, (0, 0), (1, 0), (0, 0), "note", style)

    def number(self, middle: float, across: float, text: str, style: Style) -> Text:
        """Return wire number *text* beside its line.

        *middle* is the middle of the line's run, counted along the lines,
        and *across* is where the line runs.
        """
        way: tuple[Way, Way] = (0, self.sides(style.labels).number)
        angle = self.angle("number", style)
        at, gap = (middle, across), (0, _over("number", style))
        x, y, anchor = _off(self.flow, at, way, gap, "number", style, angle)
        return Text(x, y, text, "number", anchor, angle)

    def mark(
        self, along: float, across: float, text: str, style: Style, stub: bool = False
    ) -> tuple[Line, Text]:
        """Return the slash across a wire at (*along*, *across*), and *text* beside it.

        With *stub*, the wire is a stub, which runs across the lines of the page.
        The text then stands on the side of the stub that the names of the
        stub's pins are not on.
        """
        half, rise = style.sizes.core_slash_half, style.sizes.core_slash_rise
        angle = 0.0
        if stub:
            half, rise = rise, half
            gap = (half + style.pin_gap, 0)
            x, y, anchor = _off(self.flow, (along, across), (1, 0), gap, "pin", style)
        else:
            x, y, anchor = self.marking(along, across, style)
            angle = self.angle("pin", style)
        drawn = slash(*self.flow.xy(along, across), *self.flow.xy(half, rise))
        return drawn, Text(x, y, text, "pin", anchor, angle)

    def cores(self, printed: Sequence[tuple[str, ...]], style: Style) -> CoreTexts:
        """Return the texts of the cores in a capsule. *printed* holds what each one prints (`BuiltCable.printed`).

        Each text stands beside its line, on the side of the marking of a terminal, and in the
        middle of the capsule. When the cores have a number and a color, the
        texts that read along the lines are two columns. The numbers end at one place, and the
        colors start at one place. The two columns together stand in the middle.
        """
        angle = self.angle("pin", style)
        way: tuple[Way, Way] = (0, self.sides(style.labels).marking)
        shifts = _columns(printed, style) if angle == self.up else [0.0] * len(printed)
        # A text that reads from the bottom up runs back along its line.
        back = -1 if angle else 1
        texts = tuple(" ".join(each) for each in printed)
        gap = (0, self.core_gap(style))
        places = tuple(
            _off(self.flow, (back * shift, 0), way, gap, "pin", style, angle) for shift in shifts
        )
        spans = [
            self.flow.spans(fonts.ink(Text(x, y, text, "pin", anchor, angle), style))
            if text
            else (0.0,) * 4
            for text, (x, y, anchor) in zip(texts, places, strict=True)
        ]
        starts, ends = [span[0] for span in spans], [span[1] for span in spans]
        # The middle that `_off` gives a text is a third of its size over its baseline. The middle
        # of the ink is a little off it, so a text that reads across the lines moves by the rest.
        dx, dy = self.flow.xy(-(min(starts, default=0.0) + max(ends, default=0.0)) / 2, 0)
        return CoreTexts(
            texts,
            tuple((x + dx, y + dy, anchor) for x, y, anchor in places),
            angle,
            (max(ends, default=0.0) - min(starts, default=0.0)) / 2,
            tuple(max(0.0, -first) for _, _, first, _ in spans),
            tuple(max(0.0, last) for _, _, _, last in spans),
        )

    def slots(self, drawing: Drawing, style: Style, chained: bool = False) -> tuple[Slot, ...]:
        """Return the slot of each text that *drawing* prints when the sheet draws no stub.

        *chained* is True when the links of a `chain()` run right before the symbol. They then run
        between the names of its first pins and its whole stack, when the stack stands before it.
        """
        names = [*self._names(drawing, style), *self._positions(drawing, style)]
        stack = _stack_before if self.stack_before else _over_and_under
        found = stack(drawing, names, self.sides(style.labels), style)
        if chained and self.stack_before and drawing.names == "outside":
            found = tuple(slot.moved(0, style.types["tag"].size) for slot in found)
            names = [s.moved(0, -style.text_gap) if s.pin == "in" else s for s in names]
        return (*found, *names)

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
        pin = stub_pin(name, lead, style)
        ex, ey = stub_end(pin, style)
        gap = self.stub_gap(0, 0, style)
        pins = self._slot("pin", self._at(pin.x, pin.y), (-1, 1), gap, style, name, about=False)
        end = mark = None
        foot = ey
        if name == "return":
            gap = (0, style.label_gap)
            end = self._slot("rail", self._at(ex, ey), (0, 1), gap, style, about=False)
            foot = end.y + style.text_gap
        else:
            reach, half = style.earth_extent
            right, _ = self.flow.xy(half, reach)
            _, middle = self.flow.xy(0, reach / 2)
            baseline = ey + middle + style.types["rail"].size / 3
            mark = Slot("rail", ex + right + style.label_gap, baseline, "start")
            foot = ey + reach + style.label_gap
        stack = [slot for slot in slots if slot.name in STACK[drawing.names][1]]
        if not self.stack_before:
            # The stub runs across the lines, to where these texts stand with no stub.
            stack = _past_the_stub(drawing, stack, name, (ex, foot), style)
        found = {slot.name: slot for slot in stack}
        return Stub(lead, found.get("description"), found["refs"], end, pins, mark)

    def plugged(self, pin: Pin, half: float, reach: float, style: Style) -> tuple[float, float]:
        """Return how far in x and y the names of *pin* move when molded plugs stand at the pin.

        The name of a pin on a line moves out along the line, past the
        chevrons of the plugs. The names beside a stub move to the
        `stub_gap` for those plugs. On a line, a level name that moves up the
        page stands over the chevrons. It rises by the depth of a descender
        too. The `stub_gap` has that depth already. A name that reads along
        its line has no descender on that side.
        """
        if pin.name in ("earth", "return"):
            back, out = self.stub_gap(0, 0, style)
            far_back, far_out = self.stub_gap(half, reach, style)
            return self.flow.xy(back - far_back, far_out - out)
        dx, dy = pin.step
        x, y = dx * reach, dy * reach
        level = not self.angle("pin", style)
        return (x, y - _descent("pin", style)) if y < 0 and level else (x, y)

    def _names(self, drawing: Drawing, style: Style) -> list[Slot]:
        """Return the slots of the pin names, or of the markings, as `Drawing.names` says."""
        sides = self.sides(style.labels)
        middle = drawing.width / 2
        match drawing.names:
            case "outside" | "inside":
                return self._pins(drawing, style, inside=drawing.names == "inside")
            case "card":
                return self._card(drawing, style)
            case "marking":
                # A terminal prints its strip before its line and its screw after it, or both
                # as one text on the side that the flow says.
                _, _, first, last = self.flow.spans(drawing.box)
                gap = (0, style.pin_gap)
                # The strip is a part, and the screw is a point on the line.
                strip = self._slot("strip", (middle, first), (0, -1), gap, style, about=False)
                screw = self._slot("screw", (middle, last), (0, 1), gap, style)
                if style.labels.terminals == "split":
                    return [strip, screw]
                one = screw
                if sides.marking < 0:
                    one = self._slot("screw", (middle, first), (0, -1), gap, style)
                return [one, replace(one, name="strip", into="screw")]
            case "cable":
                cores = [p for p in drawing.pins if p.name in ("in", "spare")]
                spares = [p for p in cores if p.name == "spare"]
                gap = (style.pin_gap, 0)
                held = self.cores(drawing.cores, style)
                slots: list[Slot] = []
                for p in cores:
                    x, y = self.flow.xy(middle, self.flow.across(p.x, p.y))
                    dx, dy, anchor = held.places[p.line]
                    slots.append(
                        Slot("pin", x + dx, y + dy, anchor, None, p.line, angle=held.angle)
                    )
                return slots + [
                    self._slot("pin", self._at(p.x, p.y), (1, 0), gap, style, p.name, p.line)
                    for p in spares
                ]

    def alone(self, strip: Slot, refs: Slot, style: Style) -> Slot:
        """Return the slot of a strip name that prints on a line of its own, and not in the screw's text.

        *strip* is the slot that joins the screw, and *refs* is the slot of
        the terminal's references. The strip name stands over a level screw.
        A screw that reads along the line has no level line over it. So the
        strip name, which stays level, is then the line over the references.
        """
        if not strip.angle:
            return replace(strip, into=None, after=strip.into, grow="up")
        y = refs.y - style.types[refs.font].size - style.text_gap
        return Slot("strip", refs.x, y, refs.anchor, grow="up")

    def _positions(self, drawing: Drawing, style: Style) -> list[Slot]:
        """Return the slot of the word of each position of a selector switch, by the end of its lever.

        The words of the first and the last position stand beside the lever,
        and the word of a middle one past its tip.
        """
        slots: list[Slot] = []
        side, gap = self.lever(style)
        last = len(drawing.stops) - 1
        for line, (x, y) in enumerate(drawing.stops):
            along: Way = -1 if line == 0 else 1
            way, off = (
                ((along, side), (gap, 0.0))
                if line in (0, last)
                else ((0, -1), (0.0, style.label_gap))
            )
            at = self._at(x, y)
            slots.append(self._slot("position", at, way, off, style, None, line, about=False))
        return slots

    def _pins(self, drawing: Drawing, style: Style, inside: bool) -> list[Slot]:
        """Return the slot of each name of a pin on a line.

        The name stands off its pin along the line, out of the symbol or
        into a box. It stands on its side of the line, or on the line
        itself inside a box, because no ink runs there. A box also
        has a slot in the middle of each line, for a line whose two pins
        have one name.
        """
        sides = self.sides(style.labels)
        side: Way = 0 if inside else sides.pin
        gap = (self.box_gap(style) if inside else style.pin_gap, style.pin_gap)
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
            lines = {pin.line: self.flow.across(pin.x, pin.y) for pin in drawing.pins}
            for line, across in lines.items():
                at = (drawing.width / 2, across)
                slots.append(self._slot("pin", at, (0, side), gap, style, None, line))
        return slots

    def _card(self, drawing: Drawing, style: Style) -> list[Slot]:
        """Return the slot of the name of each terminal of a PLC card, and of the address of each line.

        Each text stands on its line, inside the box. A name stands by its
        terminal. The addresses are in line with each other. They stand at
        the end of the box that has no terminal, or in the middle of a box
        with terminals at both ends (`card_length`).
        """
        gap = (style.sizes.terminal_radius + self.card_gaps(style).edge, 0.0)
        slots = [
            self._slot(
                "pin",
                self._at(pin.x, pin.y),
                (1 if pin.name == "in" else -1, 0),
                gap,
                style,
                pin.name,
                pin.line,
            )
            for pin in drawing.pins
            if (pin.name, pin.line) in drawing.terminals
        ]
        # `_off` puts the baseline of a level name a third of its size under the middle of the
        # name. A turned name starts or ends at its place, so it needs no correction.
        turned = any(slot.angle for slot in slots)
        third = 0.0 if turned else style.types[FONTS["pin"]].size / 3
        ends = {slot.pin: self.flow.along(slot.x, slot.y - third) for slot in slots}
        place, way = (drawing.width, -1) if "in" in ends else (0.0, 1)
        if len(ends) != 1:
            place, way = sum(ends.values()) / 2 if ends else drawing.width / 2, 0
        lines = {pin.line: self.flow.across(pin.x, pin.y) for pin in drawing.pins}
        for line, across in lines.items():
            slot = self._slot("address", (place, across), (way, 0), gap, style, None, line)
            if turned and not slot.angle:
                # `card_length` counts the whole height of a level address. Turned names fill
                # their own share of the box, so the address has to stand inside its share.
                box = fonts.text_box(0, 0, "", FONTS["address"], style=style)
                free = drawing.width - 2 * gap[0] - box.h
                slot = replace(slot, y=gap[0] + (1 - way) / 2 * free - box.y)
            slots.append(slot)
        return slots

    def card_length(self, first: float, last: float, address: float, style: Style) -> float:
        """Return the length along its lines that a PLC card needs for its texts.

        *first* is the length of the longest name at the start of a line,
        *last* that of the longest name at the end of one, and *address*
        that of the longest address. Each is 0 when the card prints no such
        text.
        """
        gaps = self.card_gaps(style)
        if address and (gaps.even or (first and last)):
            # The addresses are in the middle, clear of the longest name at either end.
            first = last = max(first, last)
        texts = [length for length in (first, address, last) if length]
        between = max(len(texts) - 1, 0) * gaps.between
        return 2 * (style.sizes.terminal_radius + gaps.edge) + sum(texts) + between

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
        about: bool = True,
    ) -> Slot:
        """Return slot *name* off the place *at*, as `_off` places its text.

        *about* is True for a text about a line of the page, or about a point
        on it. Any other text is level.
        """
        angle = self.angle(FONTS[name], style) if about else 0.0
        x, y, anchor = _off(self.flow, at, way, gap, FONTS[name], style, angle)
        lift = 0.0
        if not angle and self.flow.xy(*way)[1] < 0:
            lift = max(0.0, style.pin_gap + _descent(FONTS[name], style) - self.flow.xy(*gap)[1])
        return Slot(name, x, y, anchor, pin, line, angle=angle, lift=lift)


def _columns(printed: Sequence[tuple[str, ...]], style: Style) -> list[float]:
    """Return how far the middle of the text of each core stands from the middle of the capsule.

    When some core has a number and a color, a core with one text prints its color, such as GNYE.
    So that text stands in the column of the colors.
    """
    if all(len(each) < 2 for each in printed):
        return [0.0] * len(printed)

    def wide(text: str) -> float:
        return fonts.text_width(text, "pin", style)

    numbers = max(wide(each[0]) for each in printed if len(each) > 1)
    colors = max(wide(each[-1]) for each in printed if each)
    space = fonts.space("pin", style)
    start = (numbers + space - colors) / 2
    # The start of the colors is `start` from the middle.
    return [
        start + (wide(each[-1]) - sum(wide(t) + space for t in each[:-1])) / 2 if each else 0.0
        for each in printed
    ]


def _descent(role: Font, style: Style) -> float:
    """Return how far a text of kind *role* reaches under its baseline."""
    low = fonts.text_box(0, 0, "", role, style=style)
    return low.y + low.h


def _over(role: Font, style: Style) -> float:
    """Return how far over a line, or over the ink of a symbol, the baseline of a text of kind *role* stands.

    That is `Style.label_gap`, or more when the letters under the baseline
    of a large text would leave less than the clear gap.
    """
    return max(style.label_gap, style.pin_gap + _descent(role, style))


def _top(slot: Slot, style: Style) -> float:
    """Return the top of a text at *slot*."""
    return fonts.text_box(0, slot.y, "", FONTS[slot.name], style=style).y


def _off(
    flow: Flow,
    at: tuple[float, float],
    way: tuple[Way, Way],
    gap: tuple[float, float],
    role: Font,
    style: Style,
    angle: float = 0.0,
) -> tuple[float, float, Anchor]:
    """Return the x, the baseline and the anchor of a text of kind *role* that stands off a place.

    *at* is the place, *way* is the way that the text stands from it, and
    *gap* is the space between them. Each counts along the lines and then
    across them. A text with 0 for a way has its middle at the place, that
    way. The middle of a text is about a third of its size above its baseline.

    *angle* is 0 or `_UP`. A text at `_UP` reads back along the lines, from
    the bottom of the page up. It has ink on both sides of its baseline, so
    its box stands *gap* off a line beside it.
    """
    size = style.types[role].size
    if angle:
        _, _, first, last = flow.spans(fonts.text_box(0, 0, "", role, "middle", style, angle))
        base = {1: gap[1] - first, 0: size / 3, -1: -gap[1] - last}[way[1]]
        ends: dict[Way, Anchor] = {1: "end", 0: "middle", -1: "start"}
        return *flow.xy(at[0] + way[0] * gap[0], at[1] + base), ends[way[0]]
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
    clear: tuple[SlotName, ...] = (),
) -> tuple[Slot, ...]:
    """Return a slot for each of *names*, one under the other, with the top of the first at *top*."""
    slots: list[Slot] = []
    for name in names:
        after = slots[-1].name if slots else None
        y = top + style.types[FONTS[name]].size
        slots.append(Slot(name, x, y, anchor, after=after, clear=clear))
    return tuple(slots)


# ── Level ──────────────────────────────────────────────────────────────


def _level_sides(labels: LabelStyle) -> Sides:
    """Return the sides of a level line: a pin's name stands under it, and the other texts over it."""
    return Sides(number=-1, pin=1, marking=-1)


def _over_and_under(
    drawing: Drawing, names: Sequence[Slot], sides: Sides, style: Style
) -> tuple[Slot, ...]:
    """Return the stack of a level symbol: the first group of `STACK` over its ink, and the second under it.

    Both are centered on the width of the symbol. The group over the ink
    grows up, away from the ink. `_over()` says how far over the ink it
    stands, and it stands `text_gap` over the highest of *names* too. The
    top of the group under the ink stands `label_gap` under it.
    `Symbol.cleared()` moves that group down under the names of the pins
    that print (`Slot.clear`). The words about the spring return of a
    selector switch stand beside its tag.
    """
    above, below = STACK[drawing.names]
    middle, box = drawing.width / 2, drawing.box
    head = box.y - max((_over(FONTS[name], style) for name in above), default=0.0)
    if above:
        low = _descent(FONTS[above[-1]], style) + style.text_gap
        head = min(head, *(_top(slot, style) - low for slot in names))
    over: list[Slot] = []
    for name in reversed(above):
        after = over[-1].name if over else None
        over.append(Slot(name, middle, head, "middle", grow="up", after=after))
    if drawing.stops:
        over.append(Slot("spring", middle, head, "start", grow="up", after="tag", beside=True))
    clear: tuple[SlotName, ...] = ("pin",) if drawing.names in ("outside", "cable") else ()
    others = [slot.y for slot in names if slot.name not in clear]
    foot = max(box.y + box.h, *(pin.y for pin in drawing.pins), *others) + style.label_gap
    under = _column(below, middle, foot, "middle", style, clear)
    # The top of a letter is lower than the size of its font says, so each text moves up to it.
    return (*over, *(replace(slot, y=slot.y + foot - _top(slot, style)) for slot in under))


def _past_the_stub(
    drawing: Drawing,
    stack: Sequence[Slot],
    name: StubName,
    foot: tuple[float, float],
    style: Style,
) -> tuple[Slot, ...]:
    """Return the slots of *stack* moved clear of a stub, which runs down to where they stand with no stub.

    They go under *foot*, which is just under what the stub ends at: the
    name of a return, or an earth mark. With an earth stub on a symbol that
    has no pin "out", they go right of the ink instead, and the first of
    them is level with the middle of the ink. With a pin "out", its line
    and its name are there.
    """
    moved = [slot.name for slot in stack]
    if name == "return" or any(pin.name == "out" for pin in drawing.pins):
        x, top = foot
        return _column(moved, x, top, "middle", style)
    box = drawing.box
    # The middle of a text is about a third of its size above its baseline.
    top = box.y + box.h / 2 - style.types[FONTS[moved[0]]].size * 2 / 3
    return _column(moved, box.x + box.w + style.label_gap, top, "start", style)


def over_line(along: float, across: float, style: Style) -> tuple[float, float, Anchor]:
    """Return the place of the text of a slash on a level line: over the line, just past the slash.

    It stands `pin_gap` over the line from the lowest point of its text.
    """
    x = along + style.sizes.core_slash_half + style.pin_gap
    return x, across - style.pin_gap - _descent("pin", style), "start"


# ── Upright ────────────────────────────────────────────────────────────


def _upright_sides(labels: LabelStyle) -> Sides:
    """Return the sides of an upright line: the pin names on the side of `Style.labels.upright_pins`, and the number on the other.

    Only the names outside the symbol follow the side setting.
    """
    side: Way = -1 if labels.upright_pins == "left" else 1
    number: Way = 1 if side < 0 else -1
    return Sides(number=number, pin=side, marking=side)


def _stack_before(
    drawing: Drawing, names: Sequence[Slot], sides: Sides, style: Style
) -> tuple[Slot, ...]:
    """Return the stack of an upright symbol: every text of `STACK` left of its ink, from its top down.

    The stack stands clear of the pin names that are left of the lines
    (`Slot.clear`). On a terminal, it starts under a level marking that is
    left of it, with the room that a descender takes, and it stands clear of
    a marking that reads along the line. On a selector switch, the
    words about its spring return stand under its tag, and the stack stands
    clear of the words of its positions.
    """
    above, below = STACK[drawing.names]
    left, top = drawing.box.x - style.label_gap, drawing.box.y
    clear: tuple[SlotName, ...]
    if drawing.names == "marking":
        marked = [slot.y + style.text_gap for slot in names if slot.anchor == "end"]
        clear = ("screw",) if any(slot.angle and slot.x < drawing.box.x for slot in names) else ()
        return _column((*above, *below), left, max([top, *marked]), "end", style, clear)
    clear = ()
    if drawing.names not in ("inside", "card") and sides.pin < 0:
        clear = ("pin",)
    if drawing.stops:
        above, clear = (*above, "spring"), (*clear, "position")
    return _column((*above, *below), left, top, "end", style, clear)


def _beside_line(along: float, across: float, style: Style) -> tuple[float, float, Anchor]:
    """Return the place of the text of a slash on an upright line, on the side of the pin names.

    A level text stands beside the slash. A text that reads along the line
    stands beside the line, just past the slash.
    """
    side = _upright_sides(style.labels).pin
    if style.types["pin"].along:
        gap = (style.sizes.core_slash_half + style.pin_gap, style.pin_gap)
        return _off(UPRIGHT, (along, across), (1, side), gap, "pin", style, _UP)
    gap = (0, style.sizes.core_slash_rise + style.pin_gap)
    return _off(UPRIGHT, (along, across), (0, side), gap, "pin", style)


# ── Names ──────────────────────────────────────────────────────────────


def name_slots(
    side: Side, edge: tuple[float, float], style: Style, beside: bool, angle: float = 0.0
) -> tuple[Slot, Slot]:
    """Return slot "rail" for a name and slot "refs" for its references, on side *side* of the place *edge*.

    Over the lines, the name stands over the references, so that it grows
    away from the lines. On any other side, the references follow the name.
    With *beside*, the two stand on one baseline beside the lines.

    *angle* is `_UP` for texts that read from the bottom up, which only a
    name over its line or under it can do. The two then stand on one
    baseline, in line with the line, with the name next to the line.

    The text goes by the sides of the page, and not by the way that the
    lines run. So the places count in x and y, as on a level page.
    """
    if angle:
        assert angle == _UP and side in ("top", "bottom"), (side, angle)
        # The middle of a text is about a third of its size above its baseline, which is left
        # of the baseline of a turned text.
        x = edge[0] + style.types[FONTS["rail"]].size / 3
        y = edge[1] + WAY[side][1] * style.label_gap
        name = Slot("rail", x, y, "start" if side == "top" else "end", angle=angle)
        return name, replace(name, name="refs", after="rail", beside=True)

    def slot(name: SlotName, size: SlotName, after: SlotName | None = None) -> Slot:
        over = _over(FONTS[size], style) if side == "top" else style.label_gap
        x, y, anchor = _off(LEVEL, edge, WAY[side], (style.label_gap, over), FONTS[size], style)
        return Slot(name, x, y, anchor, grow="up" if side == "top" else "down", after=after)

    match side:
        case "top":
            return slot("refs", "refs"), slot("rail", "rail", after="refs")
        case "bottom":
            return slot("rail", "rail"), slot("refs", "refs", after="rail")
        case "left" | "right":
            # The references start on the baseline of the name.
            refs = slot("refs", "rail", after="rail")
            return slot("rail", "rail"), replace(refs, beside=beside)


LABELS: Mapping[Flow, Labels] = MappingProxyType(
    {
        LEVEL: Labels(
            LEVEL,
            sides=_level_sides,
            up=0.0,
            stack_before=False,
            marking=over_line,
            core_gap=lambda style: style.pin_gap + _descent("pin", style),
            lever=lambda style: (0, style.pin_gap),
            # The stub runs down, and the names stand left of it. They move down past the plugs.
            stub_gap=lambda half, reach, style: (style.line_clear, style.pin_gap + reach),
            box_gap=lambda style: style.text_gap,
            # A name and an address read on one line, so they need room to read as two columns.
            card_gaps=lambda style: CardGaps(style.grid, style.grid, style.grid, even=True),
            card_mark=True,
            # The list stands right of the return rail, with its first contact level with the coil.
            listed=lambda to_end, up, style: (style.label_gap, 0.0),
            # The comments are a column right of the lists, near the rows.
            commented=lambda first, last: first,
            arrow_over_text=False,
        ),
        UPRIGHT: Labels(
            UPRIGHT,
            sides=_upright_sides,
            up=_UP,
            stack_before=True,
            marking=_beside_line,
            # A level text beside an upright line needs more room than the foot of a letter does.
            core_gap=lambda style: style.pin_gap if style.types["pin"].along else style.text_gap,
            # The words of the first and the last position stand over and under the word past
            # the tip, so each needs the room of a descender. They end where the lever does,
            # so that a long word stays off the contact.
            lever=lambda style: (-1, style.pin_gap + _descent(FONTS["position"], style)),
            # The stub runs to the right, and the names stand over it. The name of a return
            # stands at the end of the stub, so they rise over the plugs and do not move past them.
            # The gap leaves room for a descender, so that no name touches the stub.
            stub_gap=lambda half, reach, style: (
                style.pin_gap + half + _descent("pin", style),
                style.pin_gap,
            ),
            # The name at the foot of a box stands over the end of its line. So the gap leaves
            # room for the part of the text under its baseline.
            box_gap=lambda style: max(style.text_gap, _descent("pin", style)),
            # An address stands under a name or over it, as a second line of text does. The gap at
            # the edge keeps the names clear of the rings on it.
            card_gaps=lambda style: CardGaps(
                ends=style.text_gap,
                edge=style.sizes.terminal_radius + _over("pin", style),
                between=style.text_gap,
                even=False,
            ),
            # The stack stands beside the card, so its width pushes the lines apart.
            card_mark=False,
            # The list stands under the return rail, and the pictures end where the path does.
            listed=lambda to_end, up, style: (-to_end, style.label_gap + up),
            # The comments are a band along the foot of the page.
            commented=max,
            arrow_over_text=True,
        ),
    }
)
"""What differs between the two flows, side by side."""

ON_FIGURES: Labels = LABELS[LEVEL]
"""The places of the texts on the figure of a block. A figure reads level on both pages."""


def as_read(style: Style) -> Style:
    """Return *style* for a drawing inside a line of text, whose own lines run from left to right on every page."""
    return replace(style, circuits=LEVEL)


def labels_of(style: Style) -> Labels:
    """Return the `Labels` of the pages that *style* draws."""
    return LABELS[style.circuits]
