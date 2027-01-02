"""Find the texts of each sheet that stand for a place on another sheet.

A page can name a pin that another page draws. A block starts from it
(`power(LS1["14"])`) or returns to it, a load returns to it, or a `.pin()` puts
the Return pin of a sensor on it. The page then prints a text or a symbol for
the pin, such as "LS1 14 / 2". A block, a `ret=` or a branch of an `Or` can also
name the `as` name of a row of another sheet. It then stands for the pin where
that row ends.

`Uses` finds these texts from the build alone, so the composer and the check
of `ferrule.grid.nets` read the same facts. Each such text cites the arrow of
its pin, on the sheet that draws the pin, and the arrow cites the text. The two
glyphs share the pin (`Glyph.cites`). A point can run over several sheets, and
each pin of it then has its own arrow. The arrow is one of these:

- The arrow at the output of a transformer or of another device whose symbol
  draws its outputs (`ferrule.grid.outlets`).
- The end of a row whose `as` name is on the point of the pin
  (`Uses.arrows`). The sheet can have several such rows. The one that ends at
  the pin comes first, and then one whose name another sheet uses, because it is
  an arrow already.
- An arrow that `ferrule.grid.boxed` adds, when the sheet has no such name
  (`Uses.bare`). Each row has an arrow of its own.

A sheet can take several pages, and a cut can part a pin from a text that
stands for it. `ferrule.grid.page` then marks the pin on the sheet
(`CrossedSheet`), and composes the sheet again. The pin gets its arrow, and the
text cites it, as if the text stood on another sheet.

A pin that a figure draws needs no arrow. The text cites the figure, and
`ferrule.grid.refs.line_ends` finds it. A pin on the point of a rail needs none
either, because each page names the rail.
"""

from __future__ import annotations

from collections.abc import Container, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, fields
from typing import TypeAlias

from ferrule.built import (
    BuiltEnd,
    BuiltPartRef,
    BuiltPinAt,
    BuiltPointRef,
    BuiltPower,
    BuiltProject,
    BuiltRow,
    BuiltSheet,
    OddReturn,
    drawn_cords,
    odd_returns,
    part_refs,
    point_refs,
)
from ferrule.ids import NodeId, PinId

Crossed: TypeAlias = "frozenset[NodeId | BuiltPointRef]"
"""The pins and the `as` names of a sheet that a text on another page of the sheet stands for."""

Body = BuiltPower | BuiltRow | BuiltEnd


@dataclass(frozen=True)
class PinArrow(BuiltPointRef):
    """The name of a row whose line goes on to *pin*, a pin of a device that no row draws."""

    pin: PinId = field(kw_only=True)


@dataclass(frozen=True)
class RowArrow(BuiltPointRef):
    """The arrow that `ferrule.grid.boxed` adds at a pin of a row. No page ends between the row and the arrow."""


@dataclass(frozen=True)
class CrossedSheet(BuiltSheet):
    """A sheet of several pages, where a name on one page stands for a pin that a row draws on another.

    `crossed` holds these pins. It also holds an `as` name when its row ends on one page and a line
    starts at the name on another.
    """

    crossed: Crossed = frozenset()

    @classmethod
    def of(cls, sheet: BuiltSheet, crossed: Crossed) -> CrossedSheet:
        """Return *sheet* with the pins and the names *crossed*."""
        had = {each.name: getattr(sheet, each.name) for each in fields(BuiltSheet)}
        return cls(**had, crossed=crossed)


class Uses:
    """The texts of the sheets of a built project that stand for a pin of another sheet.

    A text on another page of the same sheet counts too, for each pin and each
    name of `CrossedSheet.crossed`. `crossed` holds them by the number of the sheet.

    `texts` holds, for each such pin, the sheets that print a text for it.
    `drawn` holds each pin that a row draws, with the first row that does so on
    each sheet. `begun` holds each pin that a block starts at, with the sheet.
    `symbols` holds, for each device with outputs, the sheet and the
    part of the first primary that a row draws.
    """

    def __init__(self, built: BuiltProject) -> None:
        odd: Mapping[NodeId, OddReturn] = {**odd_returns(built)}
        self.crossed: dict[int, Crossed] = {
            sheet.number: sheet.crossed for sheet in built.sheets if isinstance(sheet, CrossedSheet)
        }
        self.drawn: dict[NodeId, dict[int, _Place]] = {}
        self.begun: set[tuple[NodeId, int]] = set()
        self.symbols: dict[str, tuple[int, str | None]] = {}
        primaries = {
            (d.tag, part.name)
            for d in built.devices
            for part in d.parts
            if part.role == "Transform"
        }
        # The pins at the end of the row of each `as` name, the sheet of the row, and the other
        # sheets that name it.
        self.ends: dict[BuiltPointRef, tuple[NodeId, ...]] = {}
        homes: dict[BuiltPointRef, int] = {}
        users: dict[BuiltPointRef, set[int]] = {}
        # The pins that each sheet names, and the pins that its loads return by. Then the sheets
        # that draw a part of each device.
        named: set[tuple[NodeId, int]] = set()
        returning: set[tuple[NodeId, int]] = set()
        # A wire to a pin of a card on a terminal module ends at the terminal.
        lands = {pin: cords.lands for pin, cords in drawn_cords(built).items()}
        parts: dict[str, set[int]] = {}
        for number, item, row, ends in (
            (sheet.number, *each) for sheet in built.sheets for each in _items(sheet.blocks)
        ):
            starts = isinstance(item, BuiltPower)
            if isinstance(item, BuiltPower):
                heads = (*item.sources, item.ret)
            elif isinstance(item, BuiltRow):
                heads = item.items
                for name in item.points:
                    if name.name and not isinstance(name, PinArrow):
                        # A part before another one in an `And` ends at another point.
                        own = tuple(at.pin for at in ends if at.point in name.points)
                        self.ends[name] = own or name.points
                        homes[name] = number
            else:
                heads = (item.item,)
            heads = [head for head in heads if head is not None]
            for name in (name for head in heads for name in point_refs(head)):
                users.setdefault(name, set()).add(number)
            refs = [ref for head in heads for ref in part_refs(head)]
            named |= {(at.pin, number) for ref in refs for line in ref.pins for at in line}
            if starts:
                self.begun |= {(at.pin, number) for ref in refs for line in ref.pins for at in line}
            for ref in refs if not starts else ():
                parts.setdefault(ref.device, set()).add(number)
            for ref in [*refs] if isinstance(item, BuiltEnd) and item.kind == "load" else ():
                if (ref.device, ref.part) in primaries:
                    self.symbols.setdefault(ref.device, (number, ref.part))
                for at in (at for line in ref.pins for at in line[1:]):
                    # The line of an odd return goes on from its contacts, and not from the pin.
                    contacts = odd[at.pin].contacts if at.pin in odd else ()
                    pins = [each.pin for c in contacts for line in c.pins for each in line]
                    pins = pins or [at.pin]
                    returning |= {
                        (end, number) for pin in pins for end in (pin, lands.get(pin, pin))
                    }
                    refs += contacts
            for ref in refs:
                for line in ref.pins if isinstance(ref, BuiltPartRef) else ():
                    for at in line if len(line) > 1 or not starts else ():
                        place = _Place(row, at, (id(row), ref.device, at is line[0]))
                        self.drawn.setdefault(at.pin, {}).setdefault(number, place)
        self.users = {
            n: on if n in self.own(homes[n]) else on - {homes[n]}
            for n, on in users.items()
            if n in homes
        }
        # The pins that each `as` name with an arrow stands for on its sheet.
        self.arrows = {name: self.ends[name] for name, on in self.users.items() if on}
        self.texts: dict[NodeId, set[int]] = {}
        rails = {point.id for point in built.points if point.rails}
        points: dict[NodeId, NodeId] = {}
        away_on = _naming(built, named, returning, parts)
        for device in built.devices:
            outputs = {pin for part in device.parts if part.role == "Source" for pin in part.pins}
            for name, point in device.points.items() if device.drawn_as != "block" else ():
                pin = PinId(device.tag, name)
                on = set(self.drawn.get(pin, ()))
                if name in outputs:
                    on = {self.symbols[device.tag][0]} if device.tag in self.symbols else set()
                elif point is not None and point not in rails:
                    points[pin] = point
                else:
                    continue
                away = away_on.get(pin, set()) - {n for n in on if pin not in self.own(n)}
                if point is not None and on and away:
                    self.texts[pin] = away
        # The first place of each point that needs an arrow on a sheet with no `as` name for it.
        lone: dict[tuple[int, NodeId], _Place] = {}
        for pin in (pin for pin in self.drawn if pin in self.texts and pin in points):
            number, place = next(iter(self.drawn[pin].items()))
            found = [n for n, on in homes.items() if on == number and points[pin] in n.points]
            if found:
                name = max(found, key=lambda n: (pin in self.ends[n], n in self.arrows))
                own = self.arrows.get(name, ())
                self.arrows[name] = own if pin in own else (*own, pin)
            else:
                lone.setdefault((number, points[pin]), place)
        # The places of each arrow to add. The poles of one device in a row share an arrow of
        # several lines, as an `as` name on a row of several lines does.
        together: dict[tuple[int, str | None, bool], list[_Place]] = {}
        for place in lone.values():
            together.setdefault(place.side, []).append(place)
        self.bare = [(each[0].row, tuple(p.at for p in each)) for each in together.values()]

    def own(self, sheet: int) -> Crossed:
        """Return the pins and the `as` names of sheet number *sheet* that texts on other pages of it stand for."""
        return self.crossed.get(sheet, frozenset())

    def cites(self, sheet: int, *stands: NodeId | BuiltPointRef) -> tuple[NodeId, ...]:
        """Return each pin of another sheet or page that a text of sheet number *sheet* for *stands* cites."""
        found: list[NodeId] = []
        for each in stands:
            if isinstance(each, BuiltPointRef):
                found += self.ends[each] if sheet in self.users.get(each, ()) else ()
            elif sheet in self.texts.get(each, ()):
                found.append(each)
        return tuple(dict.fromkeys(found))

    def on(self, sheet: int) -> set[NodeId]:
        """Return each pin of another sheet or page that the texts of sheet number *sheet* cite."""
        return set(self.cites(sheet, *self.texts, *self.users))

    def elsewhere(self, sheet: int) -> set[NodeId]:
        """Return each pin of `on()` that a block of sheet number *sheet* starts at and no row of it draws.

        The symbol at the start of the block stands for the pin on the other
        sheet, and so does a name of the pin's point.
        """
        return {
            pin
            for pin in self.on(sheet)
            if (pin, sheet) in self.begun and sheet not in self.drawn.get(pin, ())
        }


@dataclass(frozen=True)
class _Place:
    """Where a row draws a pin. `side` is the same for the pins on one side of a device in one row."""

    row: BuiltPower | BuiltRow
    at: BuiltPinAt
    side: tuple[int, str | None, bool]


def _items(
    items: Sequence[Body],
    row: BuiltPower | BuiltRow | None = None,
    ends: tuple[BuiltPinAt, ...] = (),
) -> Iterator[tuple[Body, BuiltPower | BuiltRow, tuple[BuiltPinAt, ...]]]:
    """Yield each block, row and end in *items*, at any depth, in the order of the drawing file.

    With each come its block or row, which is the one around it for an end, and the last pin of
    each part that ends the header of that block or row. A row with nothing in its header goes on
    from *ends*, the pins of the item around it.
    """
    for item in items:
        if isinstance(item, BuiltEnd):
            assert row is not None
            yield item, row, ends
            continue
        heads = item.items[-1:] if isinstance(item, BuiltRow) else item.sources
        refs = [ref for head in heads for ref in part_refs(head)]
        last = tuple(line[-1] for ref in refs for line in ref.pins if line)
        own = last or (ends if isinstance(item, BuiltRow) else ())
        yield item, item, own
        yield from _items(item.body, item, own)


def _naming(
    built: BuiltProject,
    named: Container[tuple[NodeId, int]],
    returning: Container[tuple[NodeId, int]],
    parts: Mapping[str, set[int]],
) -> dict[NodeId, set[int]]:
    """Return the sheets that name each pin where they draw a wire to it, by the pin.

    *named* holds each pin that a sheet names, and *returning* each pin that a load of
    the sheet returns by: its Return pins and the contacts of an odd return. *parts* holds the
    sheets that draw a part of each device.

    A sheet names a pin in one of these ways:

    - A block starts from the pin or returns to it, or a header names it.
    - A load has a Return pin that a `.pin()` puts on the pin, with or without
      contacts before it.
    - A `.pin()` puts any other Return pin on the pin, such as the one of a
      sensor in a header. The page draws it as a stub.
    - The sheet draws a free pin of a ZIPLink cable, and a `.pin()` joins the two
      (`BuiltFreePins`).
    """
    stubs = {
        PinId(device.tag, pin): parts.get(device.tag, set())
        for device in built.devices
        if device.drawn_as != "block"
        for pin in device.returns
    }
    found: dict[NodeId, set[int]] = {}
    for wire in built.wires:
        ends = wire.drawn or (wire.start, wire.end)
        for end, far in (ends, ends[::-1]):
            on = found.setdefault(end, set())
            on |= {n for n in wire.sheets if (far, n) in returning or (end, n) in named}
            # The stub of the device draws a wire that a `.pin()` asks for, or a `ret=` of the sheet.
            short = {n for n in stubs.get(far, ()) if (far, n) not in named}
            on |= short if wire.sheet is None else short & {*wire.sheets}
    ends_of = {wire.id: wire.drawn or (wire.start, wire.end) for wire in built.wires}
    for cable in built.free_pins:
        for end in (end for pin in cable.pins for wire in pin.alone for end in ends_of[wire]):
            found.setdefault(end, set()).add(cable.sheet)
    return found
