"""Say where the outputs of each device that a row draws go, such as X1 and X2 of a transformer.

A row ends at the primary of a transformer, and the rows that use X1 and X2
start somewhere else. A device with a figure, such as a power supply, says
there where its outputs go. When it is a transformer, its symbol still draws
a bare lead with the name of each output. The symbol of any other device
says itself where the outputs go.
The composer draws a line from each output that a wire lands on, and the
line ends at the name of the output's point:

- At an arrow, when another sheet draws a name or a symbol of the output.
  The arrow cites each of them, and each of them cites the arrow, as the two
  arrows of an `as` name do.
- At the name alone, when no other sheet draws one. The name of a row that
  goes on at another place of its sheet has no arrow either.

`Outlets` finds the sheets that draw a name or a symbol of an output. Such a
sheet has a wire of the output, and one of these is true:

- A block starts from the output or returns to it.
- A load has a Return pin that a `.pin()` puts on the output, with or without
  contacts before it.

Two other uses don't count, because the page prints no reference there. When
the other sheets use the output only in these ways, its name has no arrow:

- A sensor in a `wire()` header can have a Return pin on the output. The page
  draws the pin as a stub.
- A `.pin()` can put a pin of a device with a figure on the output, such as L of
  a power supply. The figure prints "T1-X1" and the name of the point. The
  figures are placed only after the sheets are cut to pages.

An output with no wire keeps its lead, with no line and no name after it.

Most wires of an output are drawn whole on another sheet, so the sheet of the
symbol is not in `BuiltWire.sheets`. The line at the symbol shows where such a
wire starts. `Outlet.wires` lists these wires. The composer puts them on the
line, and the check of each page asks for them there (`ferrule.grid.nets`).

A device can have several primaries, and its rows can draw each of them. The
build doesn't say which primary feeds which output. So the first primary that
the sheets draw has every output, and the others have none.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import dataclass

from ferrule.built import (
    BuiltEnd,
    BuiltItem,
    BuiltPartRef,
    BuiltPinAt,
    BuiltPower,
    BuiltProject,
    BuiltRow,
    BuiltWire,
    OddReturn,
    odd_returns,
    part_refs,
)
from ferrule.ids import NodeId, PinId, RailId, SupplyId, WireId

_Body = BuiltPower | BuiltRow | BuiltEnd


@dataclass(frozen=True)
class Outlet:
    """An output at the symbol of its device.

    `at` is its pin and its point. `name` is the name of the point, or None
    when no wire lands on the output. `away` is True when another sheet draws a
    name or a symbol of the output. `rails` lists each rail and each supply name
    that a wire from the output ends at, such as the name 24vac-A that the
    drawing gives to the output. `wires` lists each wire with an end at the
    output that the sheet of the symbol doesn't draw whole (`BuiltWire.sheets`).
    A `.pin()` that grounds the output is in neither of the two, because the
    earth rail is another point and the line doesn't show the ground. The wire
    of a ground row is in `wires` (`ferrule.grid.grounds`).
    """

    at: BuiltPinAt
    name: str | None
    away: bool
    rails: tuple[RailId | SupplyId, ...]
    wires: tuple[WireId, ...]


class Outlets:
    """The outputs of each device of a built project that a row draws.

    A device with a figure is here only when it is a transformer. Its outputs
    have no point here, so they get no name, no arrow and no wire.
    """

    def __init__(self, built: BuiltProject) -> None:
        names = {point.id: point.name or str(point.id) for point in built.points}
        wired = {wire.point for wire in built.wires}
        # The wires of each pin, by the pin and the point of the wire.
        ending: dict[tuple[NodeId, NodeId | None], list[BuiltWire]] = {}
        for wire in built.wires:
            for end in {wire.start, wire.end, *(wire.drawn or ())}:
                ending.setdefault((end, wire.point), []).append(wire)
        odd: Mapping[NodeId, OddReturn] = {**odd_returns(built)}
        primaries: set[tuple[str, str | None]] = set()
        outputs: dict[str, list[BuiltPinAt]] = {}
        for device in built.devices:
            figured = device.drawn_as == "block"
            own = [part for part in device.parts if part.role == "Transform"]
            if figured and all(part.symbol != "transformer" for part in own):
                continue
            primaries |= {(device.tag, part.name) for part in own}
            outputs[device.tag] = [
                BuiltPinAt(PinId(device.tag, pin), None if figured else device.points.get(pin))
                for part in device.parts
                if part.role == "Source"
                for pin in part.pins
            ]
        # The sheet and the part of the first primary that the sheets draw, by the device.
        self.first: dict[str, tuple[int, str | None]] = {}
        # Each pin that a sheet names, and each pin that a load of the sheet returns by, with the
        # sheet. A load returns by its Return pins and by the contacts of an odd return.
        named: set[tuple[NodeId, int]] = set()
        returning: set[tuple[NodeId, int]] = set()
        for sheet in built.sheets:
            for item in _items(sheet.blocks):
                match item:
                    case BuiltEnd():
                        heads: tuple[BuiltItem | None, ...] = (item.item,)
                    case BuiltRow():
                        heads = item.items
                    case BuiltPower():
                        heads = (*item.sources, item.ret)
                for ref in (ref for head in heads if head is not None for ref in part_refs(head)):
                    named |= {(at.pin, sheet.number) for line in ref.pins for at in line}
                    if isinstance(item, BuiltEnd) and item.kind == "load":
                        returns = {at.pin for line in ref.pins for at in line[1:]}
                        for pin in returns & odd.keys():
                            contacts = (line for c in odd[pin].contacts for line in c.pins)
                            returns |= {at.pin for line in contacts for at in line}
                        returning |= {(pin, sheet.number) for pin in returns}
                        if isinstance(ref, BuiltPartRef) and (ref.device, ref.part) in primaries:
                            self.first.setdefault(ref.device, (sheet.number, ref.part))
        # Any other Return pin, such as the one of a sensor in a `wire()` header, is a stub.
        stubbed = {PinId(device.tag, pin) for device in built.devices for pin in device.returns}
        # The sheets that draw a name or a symbol of each output.
        used: dict[NodeId, set[int]] = {}
        for wire in built.wires:
            ends = wire.drawn or (wire.start, wire.end)
            for end, far in (ends, ends[::-1]):
                used.setdefault(end, set()).update(
                    n
                    for n in wire.sheets
                    if (far, n) in returning or ((end, n) in named and far not in stubbed)
                )
        # The sheets other than the one of the symbol that draw each output.
        self.used = {
            at.pin: used.get(at.pin, set()) - {self.first[tag][0]}
            for tag in self.first
            for at in outputs[tag]
            if at.point is not None
        }
        self.outlets: dict[str, tuple[Outlet, ...]] = {}
        for tag, (number, _) in self.first.items():
            found: list[Outlet] = []
            for at in outputs[tag]:
                wires = ending.get((at.pin, at.point), ())
                rails = {
                    end
                    for wire in wires
                    for end in (wire.start, wire.end)
                    if isinstance(end, RailId | SupplyId)
                }
                found.append(
                    Outlet(
                        at,
                        names.get(at.point) if at.point is not None and at.point in wired else None,
                        bool(self.used.get(at.pin)),
                        tuple(sorted(rails)),
                        tuple(sorted(wire.id for wire in wires if number not in wire.sheets)),
                    )
                )
            self.outlets[tag] = tuple(found)
        # Every wire of `Outlet.wires`.
        self.leaving = {
            wire for found in self.outlets.values() for outlet in found for wire in outlet.wires
        }

    def of(self, sheet: int, item: BuiltItem) -> tuple[Outlet, ...]:
        """Return the outputs at the symbol of *item*, where a row of sheet number *sheet* ends."""
        if not isinstance(item, BuiltPartRef):
            return ()
        drawn = self.first.get(item.device) == (sheet, item.part)
        return self.outlets[item.device] if drawn else ()

    def elsewhere(self, sheet: int, pin: NodeId) -> bool:
        """Say whether sheet number *sheet* draws a name or a symbol of *pin*, an output at a symbol of another sheet."""
        return sheet in self.used.get(pin, ())


def _items(items: Sequence[_Body]) -> Iterator[_Body]:
    """Yield each block, row and end in *items*, at any depth, in the order of the drawing file."""
    for item in items:
        yield item
        if not isinstance(item, BuiltEnd):
            yield from _items(item.body)
