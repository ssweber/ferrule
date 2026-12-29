"""Draw a cable with each of its cores, for a sheet whose `show=` lists it.

`cable()` lays out one cable from the build, and `ferrule.shown.laid` places it on pages. The
drawing is for a person who has the cable in hand. It looks as the cable does on the schematic
pages. One oval stands across the cores, each with its marking and its color
(`ferrule.symbols.capsule`, `ferrule.labels.Labels.cores`).

The tag stands over the oval. Under it are the description, the number of cores with their size,
the maker with the part number, and the location that grounds the shield. The oval of a shielded
cable is dashed.

Each core is a line, in the order of the cable:

- The far ends stand at each side, at an open circle, under the name of the location there. The
  first location of `ends=` is on the left. `ferrule.cableends` finds the side of a far end. Where
  nothing in the drawing settles it, the name says "(side not known)". A far end in a third
  location prints that location after its name.
- Several far ends at one side meet at a dot, one under the other.
- The wire number stands over the left half, because the wires on a core have one number. Where a
  core bonds two grounds, each half has the name of its own.
- A side with no wire ends just past the oval and says "no wire". It says "(side not known)" too
  when the wires of the core do.
- A spare core is a short line through the oval that ends "spare", with the note of its
  `.spare(..., note=)`.
- DRAWN AT has a reference to each place where the pages draw the core, as it has in the table of a
  strip.

A link between two ports, such as an Ethernet patch, is one line between the ports, with no oval
and no DRAWN AT, because the pages draw no wire for it. The location of each port stands over it.
"""

from __future__ import annotations

import functools
from collections.abc import Iterable, Iterator, Mapping
from dataclasses import astuple, dataclass, replace
from typing import TypeAlias

from ferrule import fonts
from ferrule.built import BuiltCable, RowWay
from ferrule.cableends import CableEnds
from ferrule.ends import Ends, end_order, other_end
from ferrule.frame import page_title
from ferrule.ids import CoreId, NodeId
from ferrule.labels import ON_FIGURES, CoreTexts
from ferrule.rows import LEADING, ROW, cell
from ferrule.scene import Anchor, Circle, Font, Group, Line, Shape, Text
from ferrule.shown import cited
from ferrule.style import STYLE, Style
from ferrule.symbols import capsule

# These lengths count grid units: from one line to the next, from the top of a row to its line,
# the least line between a circle and the oval, from a circle to the dot where several far ends
# meet, from one line of the head to the next, from the last line of the head to the names of the
# locations, and the paper before DRAWN AT.
_PITCH = 2.5
_UP = 1.5
_HALF = 7
_FORK = 1.5
_LEAD = 1.4
_TITLE = 0.6
_APART = 2.5
# The least width of the text in DRAWN AT, as wide as that of the table of a strip.
_CITED = 7.4
_UNKNOWN = "side not known"


_Far: TypeAlias = tuple[str, str]
"""A far end of a core: its name with its notes, and the number of its wire."""


@dataclass(frozen=True)
class _Row:
    """One core, or the one line of a link.

    `left` and `right` hold the names of the far ends at each side, and `bare` is what a side with
    none says. `numbers` holds the wire number over each half. `spare` is what a spare core says,
    and None for any other. `tall` is the height of the row in points.
    """

    left: tuple[str, ...]
    right: tuple[str, ...]
    numbers: tuple[str, str]
    spare: str | None
    drawn: tuple[str, ...]
    tall: float
    bare: str = "no wire"


@dataclass(frozen=True)
class _Places:
    """How far each thing of a drawing stands from the middle of the oval, in points.

    `head` is half the width of the head. `left` and `right` are the places of the circles, and
    `start` and `end` those of the outer ends of the names there. `drawn` is the place of DRAWN AT,
    and `last` the right end of the drawing.
    """

    head: float = 0.0
    left: float = 0.0
    right: float = 0.0
    start: float = 0.0
    end: float = 0.0
    drawn: float = 0.0
    last: float = 0.0

    def both(self, other: _Places) -> _Places:
        """Return the places that have room for both drawings."""
        pairs = zip(astuple(self), astuple(other), strict=True)
        return _Places(*(max(pair) for pair in pairs))


@dataclass(frozen=True)
class Drawn:
    """The drawing of one cable, not placed yet.

    `heads` holds the lines of text under the tag, and `sides` the name of the location at each
    side. `note` is what the drawing prints when it has no rows.
    """

    cable: BuiltCable
    heads: tuple[str, ...]
    sides: tuple[str, str]
    rows: tuple[_Row, ...]
    cores: CoreTexts
    style: Style
    note: str = ""
    places: _Places = _Places()

    @property
    def width(self) -> float:
        """The width of the drawing, in points."""
        return self._middle + max(self.places.last, self.places.head)

    @property
    def _middle(self) -> float:
        """The x of the middle of the oval. The head may reach further left than the far ends do."""
        return max(self.places.start, self.places.head)

    @property
    def _oval(self) -> float:
        """How far the oval reaches to each side of its middle. A link has none."""
        return 0.0 if self.cable.link else self.cores.half + self.style.sizes.capsule_room

    @property
    def _gap(self) -> float:
        """How far a name stands from the middle of its circle."""
        return self.style.label_gap + self.style.sizes.terminal_radius

    @property
    def _head(self) -> float:
        return (len(self.heads) * _LEAD + _TITLE + ROW) * self.style.grid

    def placed(self) -> Drawn:
        """Return the drawing with the places that its texts need."""
        style, unit = self.style, self.style.grid

        def wide(texts: Iterable[str], role: Font) -> float:
            return max((fonts.text_width(text, role, style) for text in texts), default=0.0)

        # A part on a later page has the longer tag.
        tag = wide([page_title(self.cable.tag, True)], "tag")
        head = max(tag, wide(self.heads, "description"), wide([self.note], "note"))
        half = max(
            wide((n for r in self.rows for n in r.numbers), "number") + 2 * unit, _HALF * unit
        )

        def side(caption: str, names: list[tuple[str, ...]]) -> tuple[float, float]:
            """Return the place of the circles at one side, and of the outer ends of the texts there."""
            fork = any(len(each) > 1 for each in names)
            at = self._oval + half + _FORK * unit * fork
            texts = wide((name for each in names for name in each), "rail")
            end = at + self._gap + max(texts, wide([caption] if names else (), "caption"))
            bare = (
                r.bare for r, each in zip(self.rows, names, strict=True) if not each and not r.spare
            )
            tail = self._oval + style.sizes.spare_tail + style.label_gap
            return at, max(end, tail + wide(bare, "pin"))

        left, start = side(self.sides[0], [r.left for r in self.rows])
        right, end = side(self.sides[1], [r.right for r in self.rows])
        drawn = end + _APART * unit
        refs = wide((line for r in self.rows for line in r.drawn), "xref")
        spare = wide((r.spare for r in self.rows if r.spare), "pin")
        last = max(
            drawn + max(refs, _CITED * unit) if refs else end,
            self._oval + style.sizes.spare_tail + style.label_gap + spare,
        )
        return replace(self, places=_Places(head / 2, left, right, start, end, drawn, last))

    def tall(self, start: int, stop: int) -> float:
        """Return the height of the rows from *start* up to *stop*, with the head."""
        return self._head + sum(row.tall for row in self.rows[start:stop])

    def part(self, x: float, y: float, start: int, stop: int) -> Group:
        """Return the rows from *start* up to *stop* with the head and an oval of their own, from (x, y) on."""
        style, unit = self.style, self.style.grid
        cx = x + self._middle
        shapes: list[Shape] = [
            Text(cx, y, page_title(self.cable.tag, start > 0), "tag", "middle"),
            *(
                Text(cx, y + n * _LEAD * unit, line, "description", "middle")
                for n, line in enumerate(self.heads, 1)
            ),
        ]
        top = y + self._head - ROW * unit

        def said(at: float, line: str, anchor: Anchor, role: Font = "caption") -> list[Text]:
            return cell(at, top, (line,), role, style, anchor) if line else []

        data = (("cable", self.cable.tag),)
        if not self.rows:
            shapes += said(cx, self.note, "middle", "note")
            return Group(("cable",), tuple(shapes), data)
        drawn = cx + self.places.drawn
        shapes += said(cx - self.places.left - self._gap, self.sides[0], "end")
        shapes += said(cx + self.places.right + self._gap, self.sides[1], "start")
        if any(row.drawn for row in self.rows):
            shapes += said(drawn, "DRAWN AT", "start")
        y += self._head
        lines: list[float] = []
        for n in range(start, stop):
            row, line = self.rows[n], y + _UP * unit
            lines.append(line)
            shapes += self._row(cx, line, row)
            if not self.cable.link:
                shapes.append(self.cores.text(n, cx, line))
            size = style.types["xref"].size
            shapes += [
                Text(drawn, line + size / 3 + k * LEADING * size, text, "xref")
                for k, text in enumerate(row.drawn)
            ]
            y += row.tall
        if not self.cable.link:
            dashed = self.cable.shield is not None
            shapes += capsule(cx, lines, self.cores, dashed, style, start)
        return Group(("cable",), tuple(shapes), data)

    def _row(self, cx: float, y: float, row: _Row) -> list[Shape]:
        """Return the line of *row* at *y* through the middle *cx* of the oval, with its far ends and its number."""
        style, unit = self.style, self.style.grid
        tail = self._oval + style.sizes.spare_tail
        # Nothing stands at the end of a line with no far end, so the line stops short there.
        free = tail - style.free_end
        if row.spare is not None:
            spare = _beside(cx + tail, y, 1, row.spare, "pin", style)
            return [Line(cx - free, y, cx + free, y, "line"), spare]
        sides = ((-1, row.left, self.places.left), (1, row.right, self.places.right))
        shapes: list[Shape] = []
        ends: list[float] = []
        for way, names, reach in sides:
            if names:
                shapes += self._side(cx, y, way, names, reach)
                ends.append(reach - style.sizes.terminal_radius)
            else:
                shapes.append(_beside(cx + way * tail, y, way, row.bare, "pin", style))
                ends.append(free)
        shapes.append(Line(cx - ends[0], y, cx + ends[1], y, "line"))
        for number, (way, names, reach) in zip(row.numbers, sides, strict=True):
            if number:
                # Clear of the dot of a fork.
                reach -= _FORK * unit if len(names) > 1 else style.sizes.terminal_radius
                middle = cx + way * (self._oval + reach) / 2
                shapes.append(ON_FIGURES.number(middle, y, number, style))
        return shapes

    def _side(
        self, cx: float, y: float, way: int, names: tuple[str, ...], reach: float
    ) -> list[Shape]:
        """Return the circle and the name of each far end at one side.

        The first one is on the line at *y*. The others stand under it, and their lines meet it at
        a dot.
        """
        style = self.style
        r, pitch = style.sizes.terminal_radius, _PITCH * style.grid
        x, meet = cx + way * reach, cx + way * (reach - _FORK * style.grid)
        shapes: list[Shape] = []
        for n, name in enumerate(names):
            at = y + n * pitch
            shapes += [Circle(x, at, r), _beside(x + way * r, at, way, name, "rail", style)]
            if n:
                shapes.append(Line(x - way * r, at, meet, at, "line"))
            if n < len(names) - 1:
                shapes.append(Circle(meet, at, style.dot, "line", True))
        if len(names) > 1:
            shapes.append(Line(meet, y, meet, y + (len(names) - 1) * pitch, "line"))
        return shapes


def _beside(x: float, y: float, way: int, text: str, role: Font, style: Style) -> Text:
    """Return *text* past the end of a line at (*x*, *y*), on the left when *way* is -1."""
    anchor: Anchor = "end" if way < 0 else "start"
    return Text(x + way * style.label_gap, y + style.types[role].size / 3, text, role, anchor)


def cable(
    cable: BuiltCable,
    ends: Ends,
    at: CableEnds,
    drawn: Mapping[NodeId, str],
    style: Style = STYLE,
) -> Drawn:
    """Return the drawing of *cable*.

    *at* says which end of the cable each wire is at. *drawn* holds the references to the places
    where the pages draw each core.
    """
    n = len(cable.cores)
    count = f"{n} core{'s' if n > 1 else ''}" if n else None
    heads = (
        cable.description,
        ", ".join(each for each in (count, cable.gauge) if each),
        " ".join(each for each in (cable.maker, cable.part) if each),
        cable.shield and f"shield grounded at {cable.shield}",
    )
    found = Drawn(
        cable,
        tuple(each for each in heads if each),
        (cable.places[0] or "", cable.places[1] or ""),
        (),
        ON_FIGURES.cores([cable.printed(core) for core in cable.cores], style),
        style,
    )
    if cable.link and cable.ends is not None:
        left, right = cable.ends
        row = _Row((left,), (right,), ("", ""), None, (), _PITCH * style.grid)
        found = replace(found, rows=(row,))
    elif cable.cores:
        found = replace(found, rows=tuple(_rows(cable, ends, at, drawn, style)))
    else:
        found = replace(found, note="no cores declared")
    return found.placed()


def aligned(drawn: Iterable[Drawn]) -> list[Drawn]:
    """Return *drawn* with the ovals, the far ends and DRAWN AT of each in line with those of the others."""
    found = list(drawn)
    places = functools.reduce(_Places.both, (each.places for each in found), _Places())
    return [replace(each, places=places) for each in found]


def too_wide(each: Drawn) -> Drawn:
    """Return *each* with no rows. It prints the tag and a note that the cable is too wide for the page."""
    return replace(each, rows=(), heads=(), sides=("", ""), note="too wide for this page").placed()


def _rows(
    cable: BuiltCable, ends: Ends, at: CableEnds, drawn: Mapping[NodeId, str], style: Style
) -> Iterator[_Row]:
    """Yield the row of each core of *cable*."""
    unit = style.grid
    notes = {
        core: note.text for note in ends.built.notes if note.tag == cable.tag for core in note.cores
    }
    for core in cable.cores:
        node = CoreId(cable.tag, core)
        wires = ends.wires_at(node)
        (left, right), bare = _sides(cable, node, ends, at)
        spare = f"spare, {notes[core]}" if core in notes else "spare"
        refs = drawn.get(node, "")
        lines = cited(refs, _CITED * unit, style) if refs else ()
        # The first line of the references and the first far end are on the line of the core.
        more = max(len(left), len(right), 1) - 1
        text = (len(lines) - 1) * LEADING * style.types["xref"].size
        yield _Row(
            tuple(name for name, _ in left),
            tuple(name for name, _ in right),
            _numbers(left, right),
            None if wires else spare,
            lines,
            _PITCH * unit + max(more * _PITCH * unit, text),
            bare,
        )


def _numbers(left: list[_Far], right: list[_Far]) -> tuple[str, str]:
    """Return the wire number over each half. The left half has it alone when both have the same one."""
    one, two = (" ".join(dict.fromkeys(n for _, n in side if n)) for side in (left, right))
    return one, "" if one == two else two


def _sides(
    cable: BuiltCable, core: CoreId, ends: Ends, at: CableEnds
) -> tuple[tuple[list[_Far], list[_Far]], str]:
    """Return the far ends of *core* at the left and at the right, and what a side with none says."""
    places = cable.ends or ()
    sides: tuple[list[_Far], list[_Far]] = ([], [])
    rest: list[tuple[_Far, RowWay | None]] = []
    # The sides where the wires of each way stand.
    held: dict[RowWay | None, set[int]] = {}
    for wire in sorted(ends.wires_at(core), key=lambda w: end_order(other_end(w, core))):
        far = other_end(wire, core)
        own, place = ends.location(far), at.get((core, wire.id))
        way = wire.ways[0 if wire.start == core else 1]
        notes = [own] if own is not None and own not in places else []
        if place is not None:
            side = places.index(place)
            sides[side].append((_noted(str(far), notes), wire.number or ""))
            held.setdefault(way, set()).add(side)
            continue
        # A cable with no two locations has no side to name.
        notes += [_UNKNOWN] if len(set(places)) > 1 else []
        rest.append(((_noted(str(far), notes), wire.number or ""), way))
    for named, way in rest:
        # Wires that a row draws the same way at the core stand together. Any other takes a side
        # that is empty.
        alike = held.get(way, set()) if way else set()
        if len(alike) == 1:
            side = next(iter(alike))
        elif bool(sides[0]) != bool(sides[1]):
            side = 1 if sides[0] else 0
        else:
            side = 0 if way == "lands" else 1
        sides[side].append(named)
        held.setdefault(way, set()).add(side)
    unknown = rest and len(set(places)) > 1
    return sides, _noted("no wire", [_UNKNOWN] if unknown else [])


def _noted(text: str, notes: list[str]) -> str:
    """Return *text* with *notes* in brackets after it."""
    return f"{text} ({', '.join(notes)})" if notes else text
