"""The I/O list: each input and output channel of each PLC or I/O module, with what it is wired to."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import TYPE_CHECKING

from ferrule.built import (
    BuiltDevice,
    BuiltEnd,
    BuiltItem,
    BuiltPart,
    BuiltPartRef,
    BuiltPower,
    BuiltProject,
    BuiltRow,
    part_refs,
)
from ferrule.ends import Ends, end_order
from ferrule.ids import PinId
from ferrule.project import name_order, part_name
from ferrule.tables import csv_text

if TYPE_CHECKING:
    from ferrule.ids import NodeId

COLUMNS = (
    "Module",
    "Channel",
    "Address",
    "Name",
    "Terminal",
    "Wire",
    "Device",
    "Description",
)

Row = tuple[str, str, str, str, str, str, str, str]


@dataclass(frozen=True)
class Channel:
    """One I/O channel of a module: the module, the channel's part, and its terminals.

    `pins` are the part's pins without the common pins of a group that
    holds it.
    """

    device: BuiltDevice
    part: BuiltPart
    pins: tuple[str, ...]

    @property
    def ids(self) -> list[PinId]:
        """The id of each of the channel's terminals."""
        return [PinId(self.device.tag, pin) for pin in self.pins]

    @property
    def text(self) -> str:
        """The channel as a row names it, such as `PLC1.x[1]`."""
        return part_name(self.device.tag, self.part.name)


@dataclass(frozen=True)
class Use:
    """A place in the drawing file that names a channel, and the `comment()` of its row.

    `written` is the text that names the channel there, such as `PLC.x[1]`,
    or None when the recorder could not read it. `comment` is the text of
    the `comment()` that describes the end that names the channel. When
    that end has none, it is the comment of the row or `power()` block
    whose body holds the end. For a channel that a `wire(...)` or
    `power(...)` names, it is the comment of that block. It is None when
    there is no such comment.
    """

    file: str
    line: int
    written: str | None
    comment: str | None


def channels(built: BuiltProject) -> list[Channel]:
    """Return each I/O channel of *built*.

    An I/O module is a device with an Input part or a `Group`, such as a
    CLICK, and each `PlcModule` (`BuiltDevice.module`), such as a card that
    has only analog outputs. Its channels are its Input parts, such as
    `x[1]`, and its Through and Source parts, which are its outputs, such as
    `y[1]`. They are its outputs whether a group holds them or not. The
    modules come in the order of their tags, and the channels of a module in
    the order of their names.
    """
    found = []
    for device in sorted(built.devices, key=lambda d: name_order(d.tag)):
        groups = [g for g in built.groups if g.device == device.tag]
        reads = any(part.role == "Input" for part in device.parts)
        if not (groups or reads or device.module):
            continue
        commons = {part: g.common_pins for g in groups for part in g.parts}
        found += [
            Channel(
                device, part, tuple(p for p in part.pins if p not in commons.get(part.name, ()))
            )
            for part in sorted(device.parts, key=lambda p: name_order(p.name))
            if part.role in _CHANNELS
        ]
    return found


# The roles of the parts of an I/O module that are its channels. A Through part is an output
# that switches a line, such as y[1] of a CLICK. A Source part is an output that drives one,
# such as an analog output.
_CHANNELS = ("Input", "Through", "Source")


def uses(built: BuiltProject) -> dict[tuple[str, str], list[Use]]:
    """Return the places that name each part of *built*, by its device's tag and the part's name.

    The places of one part are sorted by file and line. So the first place
    is the one nearest the top of the first file. Moving a row can change
    which place comes first.
    """
    found: dict[tuple[str, str], list[Use]] = {}

    def add(items: Iterable[BuiltItem], file: str, line: int, comment: str | None) -> None:
        for item in items:
            for ref in part_refs(item):
                if isinstance(ref, BuiltPartRef) and ref.part is not None:
                    use = Use(file, line, ref.written, comment)
                    found.setdefault((ref.device, ref.part), []).append(use)

    def visit(body: Iterable[BuiltPower | BuiltRow | BuiltEnd], outer: str | None) -> None:
        for block in body:
            match block:
                case BuiltPower():
                    add(block.sources, block.file, block.line, block.comment)
                    visit(block.body, block.comment)
                case BuiltRow():
                    add(block.items, block.file, block.line, block.comment)
                    visit(block.body, block.comment)
                case BuiltEnd():
                    add([block.item], block.file, block.line, block.comment or outer)

    for sheet in built.sheets:
        visit(sheet.blocks, None)
    for places in found.values():
        places.sort(key=lambda use: (use.file, use.line))
    return found


def io_list(built: BuiltProject) -> list[Row]:
    """Return a row for each I/O channel of *built*, in the order of `channels()`.

    A row holds the module's tag, the channel's name, its address, its
    name, its terminals, the wire number on each terminal, the devices
    that the wires reach through terminals and cores (`Ends.beyond()`) and
    their descriptions. In a `chain()` the list follows the rows, so an
    output names the device of each row. A wire on the terminal that a ZIPLink cable ties
    to a channel's pin counts as a wire on the pin (`Ends.asked()`). Several
    terminals, wires or devices have ", "
    between them. A channel whose terminals are all spares has "spare" for
    its device.

    The address is the one that the module's type states for the channel
    with `address=`, as the type writes it, or blank. The name is the
    channel's nickname in the nickname file (`ferrule.nicknames`). A
    channel with no nickname
    takes the first `comment()` among the rows that name it, in the order
    of `uses()`. With no comment, it takes the descriptions of the devices
    that it reaches.
    """
    ends = Ends(built)
    spares = set(built.spares)
    names: dict[NodeId | None, str] = {p.id: p.name or "" for p in built.points}
    places = uses(built)
    rows: list[Row] = []
    for channel in channels(built):
        device, part, pins = channel.device, channel.part, channel.pins
        own = {end for pin in channel.ids for end in (pin, *ends.tied(pin))}
        wires = list(dict.fromkeys(names.get(device.points.get(pin), "") for pin in pins))
        reached = sorted(
            {
                far
                for pin in channel.ids
                for end, wire in ends.asked(pin)
                for far in ends.beyond(end, wire, by_rows=True)
                if far not in own
            },
            key=end_order,
        )
        tags, texts = ends.described(reached)
        if not reached and all(pin in spares for pin in channel.ids):
            tags = "spare"
        address = part.address or ""
        comment = next(
            (u.comment for u in places.get((device.tag, part.name), []) if u.comment), None
        )
        name = built.channel_names.get(device.tag, {}).get(part.name) or comment or texts
        rows.append(
            (
                device.tag,
                part.name,
                address,
                name,
                ", ".join(pins),
                ", ".join(w for w in wires if w),
                tags,
                texts,
            )
        )
    return rows


def io_list_csv(built: BuiltProject) -> str:
    """Return the I/O list of *built* as CSV text with a header row.

    When the build found errors or is a draft, a row of one cell comes before the
    header and says so (`tables.csv_text`).
    """
    return csv_text(built, COLUMNS, io_list(built))
