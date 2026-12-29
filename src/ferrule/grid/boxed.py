"""Give a figure to each wired device that no row draws, and an arrow to each line that goes on to another place.

`boxed(built)` returns the build that `ferrule.grid.page` draws. A device is
one of these when a `.pin()` alone asks for one of its wires and no row draws
it (`_undrawn`). It is a block there, so it gets a figure (`ferrule.figures`).
A device that its type draws as a block, such as a power supply with a row at
its output, keeps all its pins. Any other device has only the pins where a
wire ends, on one face of a small box.

Sensors on one field box can share a lead of its cable, such as the 24 V lead.
The build then has one wire for the lead, and it names the pin of only one
sensor. The box of each sensor has its own pin for that wire
(`BuiltDevice.lands`).

A wire that only a `.pin()` asks for, from such a device to a row, ends at an
arrow that names the pin, such as "R3-A1". The build gets a block for each
arrow. It starts at the far end of the wire and holds only the name of the
arrow, and the composer draws it as any other block that starts at a pin. The
block goes with the first row that names the far end. It stands last in that
row when the row ends at the pin and feeds loads, and else after the row.
Sometimes no row names the far end, because the wire leaves a ZIPLink module or
another terminal of the bank. The block then stands after the first row on the
same point.

A pin that a row draws can also need an arrow, because a text of another sheet
stands for the pin, such as "LS1-14". When no `as` name of the sheet has the
point of the pin, the build gets a block for the arrow in the same way
(`_with_arrows`). The name of the arrow is the number of the point. A text on
another page of the same sheet needs the arrow too (`with_crossed`). Only the
cut shows which texts those are, so `ferrule.grid.page` calls it after a cut.

`boxed()` decides once whether the figures print a wire of these devices or an
arrow has to draw it. It puts the wire on the sheet of its arrow, or on no
sheet when it has none. The check of a sheet (`ferrule.grid.nets`) then asks
only for the wires of its arrows, and `undrawn_ends()` asks for each arrow.

The figure stands on the sheet whose `show=` lists the device, or else on the
first page with an arrow to it or with the number of its output
(`ferrule.figures`). A supply whose outputs only have names of rails goes on
the first sheet with a row at one of them. Any other device goes on the last
sheet that has rows.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence
from dataclasses import replace
from itertools import permutations
from typing import Any

from ferrule.built import (
    BuiltEnd,
    BuiltPartRef,
    BuiltPinAt,
    BuiltPointRef,
    BuiltPower,
    BuiltProject,
    BuiltRow,
    BuiltWire,
    odd_returns,
    row_refs,
    windows_of,
)
from ferrule.grid.outlets import Outlets
from ferrule.grid.screws import dashed, pins
from ferrule.grid.started import started
from ferrule.grid.uses import Crossed, CrossedSheet, PinArrow, RowArrow, Uses
from ferrule.ids import NodeId, PinId, WireId, tag_of

_Body = BuiltPower | BuiltRow | BuiltEnd
_Row = tuple[BuiltPower | BuiltRow, set[NodeId | None], set[NodeId]]
"""A block or a row, the points that it names, and the pins that it and the rows in it name."""


def boxed(built: BuiltProject) -> tuple[BuiltProject, dict[NodeId, str], dict[WireId, bool]]:
    """Return *built* with a figure for each wired device that no row draws, and what draws its wires.

    The second value holds the text at the stub of each pin of a figure that a
    `.pin()` joins to a pin or a terminal, such as "LS1-14 / 1". The number is
    that of the wire that lands there, so the text of an output that is grounded
    at a terminal is "TB1-1 / PE" (`_goes_to`). A rail that is not the pin's own
    point is a text too, such as "PE" at a grounded output. A
    power supply in a row has a figure too, and it gets the text of a grounded
    output in the same way. The third value holds each wire of these pins that
    no row draws. It is True when the figures print the wire: the name of a
    rail, the pin of another figure, or the pin of an output whose symbol has a
    line to the name of its point, such as X1 of a transformer
    (`ferrule.grid.outlets`). Otherwise an arrow has to draw it. A wire with no
    arrow keeps its `wire-not-drawn` info.
    """
    built = _with_arrows(started(built))
    free = _undrawn(built)
    owns = {PinId(d.tag, pin): point for d in built.devices for pin, point in d.points.items()}
    # The pins whose wire is one lead of a field box, by the lead.
    sharing: dict[NodeId, list[NodeId]] = {}
    for device in built.devices:
        for pin, lead in device.lands.items():
            sharing.setdefault(lead, []).append(PinId(device.tag, pin))
    shared: dict[NodeId, list[NodeId]] = {pin: pins for pins in sharing.values() for pin in pins}
    # Each pin of a device that no row draws where a wire ends, with the other end.
    ends = [
        (pin, far, wire, wire.point)
        for wire in built.wires
        for end, far in permutations(wire.drawn or (wire.start, wire.end))
        for pin in shared.get(end, [end])
        if isinstance(pin, PinId) and pin.tag in free and wire.point is not None
    ]
    alone = {pin.tag for pin, _, wire, _ in ends if wire.sheet is None}
    figured = alone | {d.tag for d in built.devices if d.drawn_as and d.sheet is not None}
    # A `.pin()` that grounds an output of a device in a row. Its wire is on the point of the
    # earth, and not on the output's, so the name of the output's point doesn't show it.
    grounded = [
        (pin, far, wire, wire.point)
        for wire in built.wires
        for pin, far in permutations(wire.drawn or (wire.start, wire.end))
        if isinstance(pin, PinId) and pin.tag in figured - alone and wire.point is not None
        if wire.sheet is None and owns.get(pin) not in (None, wire.point)
    ]
    leaving = Outlets(built, Uses(built)).leaving
    # What each pin goes to: the point of each wire, with the far pin, or None for a rail.
    goes: dict[NodeId, list[tuple[NodeId, NodeId | None]]] = {}
    printed: dict[WireId, bool] = {}
    if not (alone or grounded) or not built.sheets:
        return built, {}, printed
    names = {point.id: point.name or str(point.id) for point in built.points}
    rails = {point.id for point in built.points if point.rails}
    earths = {rail.name for rail in built.rails if rail.earth}
    grounds = {p.id for p in built.points if any(rail.name in earths for rail in p.rails)}
    rows = [(sheet.number, *row) for sheet in built.sheets for row in _rows(sheet.blocks)]
    rank = {pin: i for i, pin in enumerate(owns)}
    ends = [*(end for end in ends if end[0].tag in alone), *grounded]
    ends.sort(key=lambda end: (rank.get(end[0], len(rank)), end[0]))
    wires = {wire.id: wire for wire in built.wires}
    # The blocks of the arrows, by the `id()` of the row or the block, and True for those in it.
    arrows: dict[tuple[int, bool], list[BuiltPower]] = {}
    placed = {tag for sheet in built.sheets for tag in sheet.show}
    # The first sheet with a row that starts at a pin of each device.
    homes: dict[str, int] = {}
    boxes: dict[str, dict[str, NodeId | None]] = {}
    for pin, far, wire, point in ends:
        # The wire that grounds an output is on the point of the earth, and not on the output's.
        own = owns.get(pin) or point
        boxes.setdefault(pin.tag, {})[pin.pin] = own
        if wire.sheet is not None:
            homes.setdefault(pin.tag, wire.sheet)
            continue
        # The row on the point that names the far end, also in a row inside it, comes first.
        on = (row for row in rows if point in row[2])
        near = max(on, key=lambda row: far in row[3], default=None)
        tag = tag_of(far)
        by_figure = tag is None or point in rails or tag in (alone if near else figured)
        by_figure |= near is None and wire.id in leaving
        printed[wire.id] = by_figure
        sheet = None if near is None or by_figure else near[0]
        places = (tuple(replace(place, sheet=sheet) for place in end) for end in wire.places)
        wires[wire.id] = replace(wire, places=tuple(places))
        if tag is None and own == point:
            continue
        # The figure of a drive in a row names the pin too, because no row has the point. It
        # keeps its earth mark.
        both = near is None and tag and tag not in alone and point not in grounds
        goes.setdefault(pin, []).append((point, far if tag else None))
        if both:
            goes.setdefault(far, []).append((point, pin))
        if tag is None or near is None or by_figure:
            continue
        placed.add(pin.tag)
        name = PinArrow(dashed(pin), (point,), -len(printed), pin=pin)
        block = _arrow(name, (BuiltPinAt(far, point),), wire)
        arrows.setdefault(_beside(near[1], far), []).append(block)

    last = [sheet for sheet in built.sheets if sheet.blocks or sheet is built.sheets[0]][-1]
    left = [device.tag for device in built.devices if device.tag in alone - placed]
    new = replace(
        built,
        wires=list(wires.values()),
        devices=[
            replace(device, drawn_as="block", sides={}, points=boxes[device.tag])
            if device.tag in alone and device.drawn_as is None
            else device
            for device in built.devices
        ],
        sheets=[
            replace(
                sheet,
                blocks=_added(sheet.blocks, arrows),
                show=(
                    *sheet.show,
                    *(tag for tag in left if homes.get(tag, last.number) == sheet.number),
                ),
            )
            for sheet in built.sheets
        ],
    )
    return new, {end: _goes_to(wires, names) for end, wires in goes.items()}, printed


def _goes_to(wires: Sequence[tuple[NodeId, NodeId | None]], names: Mapping[NodeId, str]) -> str:
    """Return the text at the stub of a pin with *wires*: the point of each, and its far pin or None for a rail.

    The number of a wire follows the far pins that it lands on, as in
    "LS1-14, TB1-2 / 1". It is the number of the wire and not of the pin's own
    point. A wire that bonds an output to earth is on the point of the earth, so
    its marker reads PE. A rail stands alone, because its name is the number too.
    """
    by_point: dict[NodeId, list[NodeId]] = {}
    said: list[str] = []
    for point, far in wires:
        if far is None:
            said.append(names[point])
        else:
            by_point.setdefault(point, []).append(far)
    said += [
        f"{', '.join(dashed(far) for far in fars)} / {names[point]}"
        for point, fars in by_point.items()
    ]
    return ", ".join(said)


def _arrow(
    name: BuiltPointRef, ats: tuple[BuiltPinAt, ...], source: BuiltWire | BuiltPower | BuiltRow
) -> BuiltPower:
    """Return the block that starts from each pin of *ats* and ends at *name*, at the line of *source*."""
    pin, at = ats[0].pin, (source.file, source.line)
    lines = tuple((each,) for each in ats)
    ref = BuiltPartRef(tag_of(pin) or "", None, str(pin), None, False, (), pins=lines)
    return BuiltPower((ref,), None, (BuiltRow((), (), (name,), (), None, *at),), None, *at)


def _beside(row: BuiltPower | BuiltRow, pin: NodeId) -> tuple[int, bool]:
    """Return where the block of an arrow at *pin* goes: the `id()` of *row*, and True for a place in it.

    In the row that ends at the pin, the arrow hangs on the line that feeds its loads.
    """
    last = row.items[-1:] if isinstance(row, BuiltRow) and row.body else ()
    return id(row), [at.pin for each in last for at in pins(each)][-1:] == [pin]


def _added(
    items: Sequence[_Body], arrows: Mapping[tuple[int, bool], Sequence[BuiltPower]]
) -> tuple[Any, ...]:
    """Return *items* with the blocks of *arrows*, by the place of each (`_beside`)."""
    found: list[_Body] = []
    for item in items:
        inside, after = (arrows.get((id(item), body), ()) for body in (True, False))
        if not isinstance(item, BuiltEnd):
            item = replace(item, body=(*_added(item.body, arrows), *inside))
        found += [item, *after]
    return tuple(found)


def _with_arrows(built: BuiltProject) -> BuiltProject:
    """Return *built* with an arrow at each pin that another sheet names and no `as` name stands for (`Uses.bare`).

    The arrow is a row with an `as` name, as a user can write it. Its name is the number of
    the point.
    """
    names = {point.id: point.name or str(point.id) for point in built.points}
    arrows: dict[tuple[int, bool], list[BuiltPower]] = {}
    for k, (row, ats) in enumerate(Uses(built).bare):
        points = tuple(at.point for at in ats if at.point is not None)
        name = RowArrow(", ".join(names[point] for point in points), points, -1 - k)
        arrows.setdefault(_beside(row, ats[0].pin), []).append(_arrow(name, ats, row))
    return replace(
        built,
        sheets=[replace(each, blocks=_added(each.blocks, arrows)) for each in built.sheets],
    )


def with_crossed(built: BuiltProject, number: int, crossed: Crossed) -> BuiltProject:
    """Return *built* with an arrow at each pin and name of *crossed* on sheet *number* (`CrossedSheet`).

    The value is *built* itself when *crossed* is empty.
    """
    if not crossed:
        return built
    sheets = [
        CrossedSheet.of(sheet, crossed) if sheet.number == number else sheet
        for sheet in built.sheets
    ]
    return _with_arrows(started(replace(built, sheets=sheets)))


def _undrawn(built: BuiltProject) -> set[str]:
    """Return the tag of each device that no row draws.

    A block that starts at one pin, such as an output of a power supply,
    names the pin and doesn't draw the device. A row through the window of a
    current transformer draws it. A pre-made cable is no such
    device. Nor is what the cables of a drawn device plug into, because the
    line of the device draws both. A block with no sheet has a `block-sheet`
    warning, which asks the user to pick one.
    """
    drawn = {d.tag for d in built.devices if d.premade or (d.drawn_as and d.sheet is None)}
    switched = odd_returns(built)
    for sheet in built.sheets:
        drawn |= {window.device for _, window in windows_of(sheet)}
        for ref, starts in row_refs(sheet, switched):
            if not starts or any(len(line) > 1 for line in ref.pins):
                drawn.add(ref.device)
    for device in built.devices:
        if device.tag in drawn:
            drawn |= {str(tag_of(cords.lands)) for cords in device.cords.values()}
    return {device.tag for device in built.devices} - drawn


def _rows(items: Sequence[_Body]) -> Iterator[_Row]:
    """Yield each block and each row in *items*, at any depth, the outer one first."""
    for item in items:
        if not isinstance(item, BuiltEnd):
            heads = item.items if isinstance(item, BuiltRow) else item.sources
            ends = [each.item for each in item.body if isinstance(each, BuiltEnd)]
            own = [at for each in (*heads, *ends) for at in pins(each)]
            inside = list(_rows(item.body))
            named = {at.pin for at in own}.union(*(row[2] for row in inside))
            yield item, {at.point for at in own}, named
            yield from inside
