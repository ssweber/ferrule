"""Say where the outputs of each device that a row draws go, such as X1 and X2 of a transformer.

A row ends at the primary of a transformer, and the rows that use X1 and X2
start somewhere else. A device with a figure, such as a power supply, says
there where its outputs go. When it is a transformer, its symbol still draws
a bare lead with the name of each output. The symbol of any other device
says itself where the outputs go.
The composer draws a line from each output that a wire lands on, and the
line ends at the name of the output's point:

- At an arrow, when another sheet draws a name or a symbol of the output
  (`ferrule.grid.uses`).
  The arrow cites each of them, and each of them cites the arrow, as the two
  arrows of an `as` name do.
- At the name alone, when no other sheet draws one. The name of a row that
  goes on at another place of its sheet has no arrow either.

A `.pin()` can also put a pin of a device with a figure on the output, such as L
of a power supply. The figure prints "T1-X1" at the pin. The output then has an
arrow too. The arrow cites the terminal of the pin on the figure, and the
terminal cites the arrow, as with an arrow such as "R3-A1".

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

from dataclasses import dataclass

from ferrule.built import (
    BuiltItem,
    BuiltPartRef,
    BuiltPinAt,
    BuiltProject,
    BuiltWire,
)
from ferrule.grid.uses import Uses
from ferrule.ids import NodeId, PinId, RailId, SupplyId, WireId


@dataclass(frozen=True)
class Outlet:
    """An output at the symbol of its device.

    `at` is its pin and its point. `name` is the name of the point, or None
    when no wire lands on the output. `away` is True when another sheet draws a
    name or a symbol of the output (`Uses.texts`). `figured` lists each pin of a
    figure that a `.pin()` alone puts on the output, when no row has an arrow to
    the pin (`ferrule.grid.boxed`). `rails` lists each rail and
    each supply name that a wire from the output ends at, such as the name
    24vac-A that the drawing gives to the output. `wires` lists each wire with an
    end at the output that the sheet of the symbol doesn't draw whole
    (`BuiltWire.sheets`).
    A `.pin()` that grounds the output is in neither of the two, because the
    earth rail is another point and the line doesn't show the ground. The wire
    of a ground row is in `wires` (`ferrule.grid.grounds`).
    """

    at: BuiltPinAt
    name: str | None
    away: bool
    figured: tuple[PinId, ...]
    rails: tuple[RailId | SupplyId, ...]
    wires: tuple[WireId, ...]


class Outlets:
    """The outputs of each device of a built project that a row draws.

    A device with a figure is here only when it is a transformer. Its outputs
    have no point here, so they get no name, no arrow and no wire.
    """

    def __init__(self, built: BuiltProject, uses: Uses) -> None:
        names = {point.id: point.name or str(built.screw(point.id)) for point in built.points}
        wired = {wire.point for wire in built.wires}
        blocks = {device.tag for device in built.devices if device.drawn_as == "block"}
        # The wires of each pin, by the pin and the point of the wire.
        ending: dict[tuple[NodeId, NodeId | None], list[BuiltWire]] = {}
        for wire in built.wires:
            for end in {wire.start, wire.end, *(wire.drawn or ())}:
                ending.setdefault((end, wire.point), []).append(wire)
        self.symbols = uses.symbols
        outputs: dict[str, list[BuiltPinAt]] = {}
        for device in built.devices:
            figured = device.tag in blocks
            own = [part for part in device.parts if part.role == "Transform"]
            if device.tag not in uses.symbols or (
                figured and all(part.symbol != "transformer" for part in own)
            ):
                continue
            outputs[device.tag] = [
                BuiltPinAt(PinId(device.tag, pin), None if figured else device.points.get(pin))
                for part in device.parts
                if part.role == "Source"
                for pin in part.pins
            ]
        self.outlets: dict[str, tuple[Outlet, ...]] = {}
        for tag, ats in outputs.items():
            number, _ = self.symbols[tag]
            found: list[Outlet] = []
            for at in ats:
                wires = ending.get((at.pin, at.point), ())
                rails = {
                    end
                    for wire in wires
                    for end in (wire.start, wire.end)
                    if isinstance(end, RailId | SupplyId)
                }
                # A wire with a sheet has an arrow in a row already (`ferrule.grid.boxed`).
                figures = {
                    end
                    for wire in wires
                    if not wire.sheets
                    for end in (wire.drawn or (wire.start, wire.end))
                    if isinstance(end, PinId) and end.tag in blocks and end not in uses.drawn
                }
                found.append(
                    Outlet(
                        at,
                        names.get(at.point) if at.point is not None and at.point in wired else None,
                        at.pin in uses.texts,
                        tuple(sorted(figures)),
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
        drawn = self.symbols.get(item.device) == (sheet, item.part)
        return self.outlets.get(item.device, ()) if drawn else ()
