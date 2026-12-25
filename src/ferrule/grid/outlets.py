"""Say where the outputs of each device that a row draws go, such as X1 and X2 of a transformer.

A row ends at the primary of a transformer, and the rows that use X1 and X2
start somewhere else. A device with a figure, such as a power supply, says
there where its outputs go. The symbol of any other device says it itself.
The composer draws a line from each output that a wire lands on, and the
line ends at the name of the output's point:

- At an arrow, when a block of another sheet starts from the output or
  returns to it. The arrow and the name on the other sheet cite each other,
  as the two arrows of an `as` name do.
- At the name alone, when only this sheet uses the output. The name of a
  row that goes on at another place of its sheet has no arrow either.

An output with no wire keeps its lead, with no line and no name after it.

A device can have several primaries, and its rows can draw each of them. The
build doesn't say which primary feeds which output. So the first primary that
the sheets draw has every output, and the others have none.
"""

from __future__ import annotations

from collections.abc import Iterator, Sequence
from dataclasses import dataclass

from ferrule.built import (
    BuiltEnd,
    BuiltItem,
    BuiltPartRef,
    BuiltPinAt,
    BuiltPower,
    BuiltProject,
    BuiltRow,
    part_refs,
)
from ferrule.ids import NodeId, PinId, RailId, SupplyId

_Body = BuiltPower | BuiltRow | BuiltEnd


@dataclass(frozen=True)
class Outlet:
    """An output at the symbol of its device.

    `at` is its pin and its point. `name` is the name of the point, or None
    when no wire lands on the output. `away` is True when a block of another
    sheet starts from the output or returns to it. `rails` lists each rail and
    each supply name that a wire from the output ends at, such as the name
    24vac-A that the drawing gives to the output.
    """

    at: BuiltPinAt
    name: str | None
    away: bool
    rails: tuple[RailId | SupplyId, ...]


class Outlets:
    """The outputs of each device of a built project that a row draws and that has no figure."""

    def __init__(self, built: BuiltProject) -> None:
        names = {point.id: point.name or str(point.id) for point in built.points}
        wired = {wire.point for wire in built.wires}
        # The rails and the supply names at the other ends of the wires of each pin.
        rails: dict[NodeId, set[RailId | SupplyId]] = {}
        for wire in built.wires:
            for end, far in ((wire.start, wire.end), (wire.end, wire.start)):
                if isinstance(far, RailId | SupplyId):
                    rails.setdefault(end, set()).add(far)
        primaries: set[tuple[str, str | None]] = set()
        outputs: dict[str, list[BuiltPinAt]] = {}
        for device in built.devices:
            if device.drawn_as == "block":
                continue
            primaries |= {(device.tag, p.name) for p in device.parts if p.role == "Transform"}
            outputs[device.tag] = [
                BuiltPinAt(PinId(device.tag, pin), device.points.get(pin))
                for part in device.parts
                if part.role == "Source"
                for pin in part.pins
            ]
        # The sheet and the part of the first primary that the sheets draw, by the device.
        self.first: dict[str, tuple[int, str | None]] = {}
        # The sheets with a block that starts from each pin or returns to it.
        used: dict[NodeId, set[int]] = {}
        for sheet in built.sheets:
            for item in _items(sheet.blocks):
                match item:
                    case BuiltEnd(item=BuiltPartRef(device=tag, part=part)):
                        if (tag, part) in primaries:
                            self.first.setdefault(tag, (sheet.number, part))
                    case BuiltPower():
                        heads = (*item.sources, *((item.ret,) if item.ret is not None else ()))
                        for ref in (ref for head in heads for ref in part_refs(head)):
                            for at in (at for line in ref.pins for at in line):
                                used.setdefault(at.pin, set()).add(sheet.number)
        self.outlets = {
            tag: tuple(
                Outlet(
                    at,
                    names.get(at.point) if at.point is not None and at.point in wired else None,
                    bool(used.get(at.pin, set()) - {self.first[tag][0]}),
                    tuple(sorted(rails.get(at.pin, ()))),
                )
                for at in outputs[tag]
            )
            for tag in self.first
        }

    def of(self, sheet: int, item: BuiltItem) -> tuple[Outlet, ...]:
        """Return the outputs at the symbol of *item*, where a row of sheet number *sheet* ends."""
        if not isinstance(item, BuiltPartRef):
            return ()
        drawn = self.first.get(item.device) == (sheet, item.part)
        return self.outlets[item.device] if drawn else ()

    def elsewhere(self, sheet: int, pin: NodeId | None) -> bool:
        """Say whether *pin* is an output at a symbol of another sheet than number *sheet*."""
        if not isinstance(pin, PinId) or pin.tag not in self.first:
            return False
        outputs = {outlet.at.pin for outlet in self.outlets[pin.tag]}
        return self.first[pin.tag][0] != sheet and pin in outputs


def _items(items: Sequence[_Body]) -> Iterator[_Body]:
    """Yield each block, row and end in *items*, at any depth, in the order of the drawing file."""
    for item in items:
        yield item
        if not isinstance(item, BuiltEnd):
            yield from _items(item.body)
