"""Say what each cross-reference of the ladder sheets reads.

A reference names a place on a sheet in one of three forms, as
`Style.border` says. By zone, it reads
sheet-row-column, such as "(8-E-2)": the sheet's number, then the zone row
A to K and the zone column 1 to 14 that the place is in. By
line, it reads the sheet's number and the grid line that the place is on,
such as "(8-06)". By hundreds, it reads the same two numbers as one, such
as "(806)" (`line_number`). An extra page of a sheet prints its own number,
such as "(4.1-B-7)", "(4.1-06)" or "(4.106)". The list below says "the
zone" for the place that a reference names. When the border has line
numbers, the reference names the line instead. These are the references:

- By a coil, a list with a line for each contact that it moves
  (`ferrule.coils`): the pins, a picture of the contact, and the zone of
  each place where the contact is drawn. A contact with a spare pin is
  free, and its line has no zone. `ferrule.grid.lists` lays the list out.
- Under any other part that moves parts, such as the poles of an overload
  (`BuiltDevice.moves`), one line for each place where a part that it moves
  is drawn. The line is a small contact, NO or NC as the row draws the
  contact, and the zone. With `Style.contact_images` "off", a coil has
  these lines too, and no list.
- Under a part that another part moves, such as a contact, one line for
  each place where the part that moves it is drawn.
- Under the window of a sensor, such as a current transformer, one line for
  each place where an output of the sensor is drawn, such as its
  secondary. Under the output, one line for each place where wires pass
  through the window.
- After the name at an arrow to or from another sheet, or another page of the same
  sheet, on the same line,
  the zone of each text that shares a pin with it (`ferrule.grid.uses`).
- After the name at an arrow from an output of a device with no figure, such
  as X1 of a transformer, the zone of each place where another sheet or page draws a
  name or a symbol of the output. At each of those places, the zone of the
  arrow.
- Beside the arrow under a rail that a page break splits, and after the
  rail's name on the next page, the zone of the arrow at the other side of
  the break.
- Under a box of a device drawn as a block, a small box and the zone of
  the part's first pin on the figure of the device, for each page whose
  rows draw that part (`XRef.figure`). The other figures of the device
  draw the part for the sake of other rows, so no reference names them.
  A part that prints one of the lines above prints no such line. A list
  counts only when one of its contacts is in use, so a coil whose contacts
  are all free prints this line.
- At each terminal of a figure, the zone of the first row on the
  figure's own page that draws the pin, or else of the first row in the
  package that draws it. When no row draws the pin, the zone of the first text
  at the end of a line that stands for it, such as "PS1 - / 6". After each such
  text, the zone of the terminal on the figure of the same page, or else on the
  first figure that draws it.

Each reference is worked out from where the pages placed what it names,
so it cannot go stale, and it names a place where the thing is drawn. A
part that is wired but that no row draws, such as a contact that `.pin()`
wires, reads "(not drawn)". A part whose every pin is spare, such as a
contact that no row uses, has no line under the part that moves it. Only
the list of a coil has a line for it.

This module places nothing. `ferrule.grid.page` tells it where each part
and each arrow is drawn. Before `ferrule.grid.page` places a page, it asks
how many lines and references to leave room for, counted from what the
rows name. So no position on a page depends on the text of a reference.
A list of references that has no room on its line takes more lines
(`ferrule.fonts.narrowest`).
"""

from __future__ import annotations

import math
from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import TYPE_CHECKING, Literal, assert_never

from ferrule import fonts
from ferrule.built import BuiltProject
from ferrule.style import STYLE, Style, Type

if TYPE_CHECKING:
    from ferrule.ids import NodeId

NOT_DRAWN = "(not drawn)"
SPARE = "spare"

# A part of a device, as (tag, part), such as ("C1", "coil").
Key = tuple[str, str]

Side = Literal["to", "from"]
"""The side of an arrow: "to" where a point leaves the sheet, "from" where it comes in."""


@dataclass(frozen=True)
class Spot:
    """A place on sheet `sheet`, at (x, y). `sheet` is the number as it prints, such as "4.1".

    `line` is the y of the grid line that a reference by line names. It is
    None when that line is the one at `y`.
    """

    sheet: str
    x: float
    y: float
    line: float | None = None


@dataclass(frozen=True)
class XRef:
    """One line of references under a part.

    `contact` is "no" or "nc" for the small contact that a line under a
    coil starts with, and None for a line with no contact. `figure` is True
    for the line under a part of a device drawn as a block. The line starts
    with a small box, and its zones say where the figures of the device
    draw the part's first pin.
    """

    text: str
    contact: Literal["no", "nc"] | None = None
    figure: bool = False


@dataclass(frozen=True)
class End:
    """The name at one arrow of a point that continues elsewhere.

    `points` holds what the two ends share: each pin of `Glyph.cites`, or the
    points of the lines of a name at a page cut. `spot` is where the first arrow is drawn, or
    None while the page has not placed it.

    `pair` is None for the arrow of a point that continues on another
    sheet. For an arrow on a rail where a page break splits a block, it
    names the break: the page before it, such as "4.1".
    An end matches only the ends on the other side with the same `pair`,
    so a rail such as 24vdc that two breaks split cites each break on its
    own.

    `also` names a second break that a rail under an arrow answers to, or
    is None. It is set on a rail that starts under the arrow of a name on
    the first page after a break that its block's rail goes on past. That
    arrow then answers both the arrows of the name and the arrow down on
    the page before.

    `name` is the `as` name that the end prints, or None. Two rows can end at
    one pin and have an `as` name each. Each name then answers its own arrow.
    """

    side: Side
    points: frozenset[NodeId]
    spot: Spot | None = None
    pair: str | None = None
    also: str | None = None
    name: str | None = None

    @property
    def pairs(self) -> frozenset[str | None]:
        """The breaks that the end answers to: `pair`, and `also` when it is set."""
        return frozenset((self.pair,) if self.also is None else (self.pair, self.also))


def zone(x: float, y: float, style: Style = STYLE) -> tuple[str, int]:
    """Return the zone row letter and column number at (x, y), such as ("E", 2)."""
    m = style.margin
    col_w = (style.page_width - 2 * m) / style.zone_columns
    row_h = (style.page_height - 2 * m) / len(style.zone_rows)
    col = min(max(int((x - m) // col_w), 0), style.zone_columns - 1)
    row = min(max(int((y - m) // row_h), 0), len(style.zone_rows) - 1)
    return style.zone_rows[row], col + 1


def reference(sheet: int | str, x: float, y: float, style: Style = STYLE) -> str:
    """Return the sheet-row-column reference of (x, y) on *sheet*, such as "8-E-2".

    *sheet* is the sheet's number as it prints, such as 8 or "4.1".
    """
    row, col = zone(x, y, style)
    return f"{sheet}-{row}-{col}"


def line(y: float, style: Style = STYLE) -> int:
    """Return the number of the grid line nearest *y*. Line 1 is the first grid line inside the frame."""
    unit = style.grid
    first = math.ceil(round((style.margin + style.zone_band) / unit, 9))
    return round(y / unit) - first + 1


def line_y(number: int, style: Style = STYLE) -> float:
    """Return the y of grid line *number*, the inverse of `line()`."""
    unit = style.grid
    first = math.ceil(round((style.margin + style.zone_band) / unit, 9))
    return (number + first - 1) * unit


def line_of(spot: Spot, style: Style = STYLE) -> int:
    """Return the number of the line that a reference by line to *spot* names."""
    return line(spot.y if spot.line is None else spot.line, style)


def line_number(sheet: str, number: int, style: Style = STYLE) -> str:
    """Return what the border prints at line *number* of page *sheet*, such as "06" or "806".

    When `Style.border` is "hundreds", the number of the line starts with the
    number of the page. Line 6 is "806" on sheet 8 and "8.106" on page 8.1.
    The last two digits are always the line, so no two lines share a number.
    A line past 99 has no such number. It prints "8-100", also in a reference.
    The last line of a normal page is 93.
    """
    if style.border != "hundreds":
        return f"{number:02d}"
    return f"{sheet}{number:02d}" if number < 100 else f"{sheet}-{number}"


def cite(spot: Spot, style: Style = STYLE, seen: set[Spot] | None = None) -> str:
    """Return the reference to *spot* as the sheet prints it, such as "(8-E-2)", "(8-06)" or "(806)".

    When *seen* is a set, the function adds *spot* to it. `ferrule.grid.page`
    reads that set to learn which lines of each page a reference names.
    """
    if seen is not None:
        seen.add(spot)
    match style.border:
        case "zones":
            return f"({reference(spot.sheet, spot.x, spot.y, style)})"
        case "both" | "lines":
            return f"({spot.sheet}-{line_number(spot.sheet, line_of(spot, style), style)})"
        case "hundreds":
            return f"({line_number(spot.sheet, line_of(spot, style), style)})"
    assert_never(style.border)


class Moves:
    """Which part of each device moves which others, from `BuiltDevice.moves`.

    The window of a sensor counts as the part that moves each output of the
    sensor, because the current through the window decides what the output does.
    """

    def __init__(self, built: BuiltProject) -> None:
        # The parts that each part moves, by the part that moves them.
        self.moved: dict[Key, tuple[str, ...]] = {}
        # The part that moves each part that one moves, by the moved part.
        self.operator: dict[Key, str] = {}
        # The outputs of sensors that are no contacts, so a reference to one shows no contact.
        self.plain: set[Key] = set()
        # Each moved part whose every pin is spare (`BuiltProject.spares`).
        self.spare: set[Key] = set()
        # A part prints a pin of its own tag without the tag, and a pin of another tag in full.
        spares = {str(pin) for pin in built.spares}
        for device in built.devices:
            for mover, moved in device.moves.items():
                self.moved[device.tag, mover] = moved
                for part in moved:
                    self.operator[device.tag, part] = mover
            outputs = {
                (device.tag, part.name): part.contact
                for part in device.parts
                if part.role in ("Source", "Through")
                and (device.tag, part.name) not in self.operator
            }
            for window in (part.name for part in device.parts if part.role == "Window"):
                self.moved[device.tag, window] = tuple(name for _, name in outputs)
                self.operator |= dict.fromkeys(outputs, window)
                self.plain |= {key for key, contact in outputs.items() if not contact}
            for part in device.parts:
                if (device.tag, part.name) in self.operator and all(
                    pin in spares or f"{device.tag}:{pin}" in spares for pin in part.pins
                ):
                    self.spare.add((device.tag, part.name))

    def marked(self, key: Key) -> bool:
        """Say whether a line of references under part *key* starts with a small contact."""
        return any((key[0], part) not in self.plain for part in self.moved.get(key, ()))

    def lines(self, key: Key, named: Mapping[Key, Sequence[bool]]) -> int:
        """Return how many lines of references part *key* prints at most.

        *named* holds, for each part, whether each place where a row names
        it is NC. The sheets draw a part at most at those places.
        """
        if key in self.moved:
            return sum(
                max(0 if (key[0], part) in self.spare else 1, len(named.get((key[0], part), ())))
                for part in self.moved[key]
            )
        operator = self.operator.get(key)
        if operator is not None:
            return max(1, len(named.get((key[0], operator), ())))
        return 0

    def undrawn(self, key: Key, named: Mapping[Key, Sequence[bool]]) -> bool:
        """Say whether a line of references of part *key* reads "(not drawn)", with *named* as for `lines()`."""
        if key in self.moved:
            parts = [part for part in self.moved[key] if (key[0], part) not in self.spare]
        else:
            parts = [self.operator[key]] if key in self.operator else []
        return any(not named.get((key[0], part)) for part in parts)

    def refs(
        self,
        key: Key,
        drawn: Mapping[Key, Sequence[tuple[Spot, bool]]],
        named: Mapping[Key, Sequence[bool]],
        style: Style = STYLE,
        seen: set[Spot] | None = None,
    ) -> tuple[XRef, ...]:
        """Return the lines of references under part *key*. *seen* is as for `cite()`.

        *drawn* holds, for each part, each place where a sheet draws it and
        whether it is drawn NC there, in the order of the sheets. Under a
        part that moves others, each part that it moves gets a line for
        each place that *named* lists, or one line when no row names it. A
        place that no sheet draws reads "(not drawn)". A part whose every
        pin is spare has no line. A part that is wired, by
        `.pin()` for one, and that no row names reads "(not drawn)" too.
        """
        device = key[0]
        if key in self.moved:
            out: list[XRef] = []
            for part in self.moved[key]:
                places = drawn.get((device, part), ())
                rows = named.get((device, part), ())
                if not places and not rows:
                    # No row says whether the part is NO or NC, so the line has no contact.
                    if (device, part) not in self.spare:
                        out.append(XRef(NOT_DRAWN))
                    continue
                marks = (None, None) if (device, part) in self.plain else ("no", "nc")
                out += [XRef(cite(spot, style, seen), marks[nc]) for spot, nc in places]
                missing = Counter(rows) - Counter(nc for _, nc in places)
                out += [XRef(NOT_DRAWN, marks[nc]) for nc in sorted(missing.elements())]
            return tuple(out)
        operator = self.operator.get(key)
        if operator is None:
            return ()
        places = drawn.get((device, operator), ())
        out = [XRef(cite(spot, style, seen)) for spot, _ in places]
        missing = max(len(named.get((device, operator), ())), 1) - len(places)
        return tuple(out + [XRef(NOT_DRAWN)] * missing)


def matches(end: End, other: End) -> bool:
    """Say whether *other* is at the other end of *end*.

    The two have different sides, and share a point and a break. When both
    print an `as` name, it is the same one.
    """
    return (
        other.side != end.side
        and bool(other.points & end.points)
        and bool(other.pairs & end.pairs)
        and (end.name == other.name or None in (end.name, other.name))
    )


def expected(end: End, ends: Iterable[End]) -> int:
    """Return how many names at arrows on the other side of *end*'s points the rows make."""
    return sum(1 for other in ends if matches(end, other))


def arrow_text(
    end: End,
    drawn: Iterable[End],
    named: int,
    style: Style = STYLE,
    seen: set[Spot] | None = None,
) -> str | None:
    """Return the references after the name at an arrow, or None when it prints none.

    *seen* is as for `cite()`.

    *drawn* holds the names at arrows that the sheets draw, and *named* is
    how many names at arrows on the other side the rows make. Each name on
    the other side that shares a point with *end* gives its zone, in the
    order of the sheets. When fewer are drawn than the rows make, "(not
    drawn)" follows them. A name whose point continues nowhere prints none.
    """
    cites: list[str] = []
    found = 0
    for other in drawn:
        if not matches(end, other) or other.spot is None:
            continue
        found += 1
        text = cite(other.spot, style, seen)
        if text not in cites:
            cites.append(text)
    if found < named:
        cites.append(NOT_DRAWN)
    return " ".join(cites) if cites else None


def widest(sheets: Iterable[str], style: Style = STYLE) -> float:
    """Return the width of the widest reference to any zone or any line of *sheets*.

    *sheets* holds the number of each sheet as it prints, such as "4.1".
    The width counts the forms by zone and by line, whatever
    `Style.border` says, so that no place on a sheet depends on the
    form. The form by hundreds is never wider than the form by line.
    """
    return fonts.text_width(widest_text(sheets, style), "xref", style)


def widest_text(sheets: Iterable[str], style: Style = STYLE) -> str:
    """Return the widest reference to any zone or any line of *sheets*, in either form."""
    # The width of a text is the sum of the widths of its characters. So the widest reference
    # by zone joins the widest sheet number, zone row and zone column. The widest reference by
    # line joins the widest sheet number and line number. Only those two need measuring.
    labels = sorted(set(sheets)) or ["0"]
    widest_labels = _widest_text(labels, style)
    rows = _widest_text(list(style.zone_rows), style)
    columns = _widest_text([str(n) for n in range(1, style.zone_columns + 1)], style)
    numbers = _widest_line(line(style.page_height, style), style)
    zones = [f"({s}-{r}-{c})" for s in widest_labels for r in rows for c in columns]
    lines = [f"({s}-{n})" for s in widest_labels for n in numbers]
    return max((*zones, *lines), key=lambda text: fonts.text_width(text, "xref", style))


def _widest_text(texts: list[str], style: Style) -> tuple[str, ...]:
    """Return the widest text of *texts* alone in a tuple, or an empty tuple if there is none."""
    if not texts:
        return ()
    return (max(texts, key=lambda text: fonts.text_width(text, "xref", style)),)


# The widest line number, for each number of lines on a page and each font of a reference.
# `package()` measures it three times in each pass of the cut, over about a hundred lines.
_WIDEST_LINE: dict[tuple[int, Type], tuple[str, ...]] = {}


def _widest_line(last: int, style: Style) -> tuple[str, ...]:
    """Return the widest line number below *last* alone in a tuple, or an empty tuple if none."""
    key = (last, style.types["xref"])
    if key not in _WIDEST_LINE:
        _WIDEST_LINE[key] = _widest_text([f"{n:02d}" for n in range(1, last)], style)
    return _WIDEST_LINE[key]


def stand_in(count: int, widest: str, style: Style = STYLE) -> str:
    """Return a text that is as wide as any list of *count* references, where one may read "(not drawn)".

    *widest* is the widest reference to a place (`widest_text`). The stand-in takes at least as
    many lines as the list does when both break at one width (`ferrule.fonts.wrapped`).
    """
    one = max(widest, NOT_DRAWN, key=lambda text: fonts.text_width(text, "xref", style))
    return " ".join([widest] * (count - 1) + [one])
