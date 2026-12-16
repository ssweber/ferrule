"""The I/O list: each input and output channel of each PLC or I/O module, with what it is wired to."""

from __future__ import annotations

from ferrule.built import BuiltDevice, BuiltProject, BuiltWire
from ferrule.ends import Ends, other_end
from ferrule.project import name_order
from ferrule.tables import csv_text

COLUMNS = ("Module", "Channel", "Terminal", "Wire", "Device", "Description")

Row = tuple[str, str, str, str, str, str]


def io_list(built: BuiltProject) -> list[Row]:
    """Return a row for each I/O channel of *built*.

    An I/O module is a device with an Input part or a `Group`, such as a
    CLICK. Its channels are its Input parts, such as `x[1]`, and its
    Through and Source parts, which are its outputs, such as `y[1]`. They
    are its outputs whether a group holds them or not. The terminals of a
    channel are its pins, without the common pins of a group that holds
    it. The modules come in the order of their tags, and the channels of a
    module in the order of their names.

    A row holds the module's tag, the channel's name, its terminals, the
    wire number on each terminal, the devices that the wires reach through
    terminals and cores (`Ends.beyond()`) and their descriptions. Several
    terminals, wires or devices have ", " between them. A channel whose
    terminals are all spares has "spare" for its device.
    """
    ends = Ends(built)
    spares = set(built.spares)
    names = {p.id: p.name or "" for p in built.points}
    rows: list[Row] = []
    for device in sorted(built.devices, key=lambda d: name_order(d.tag)):
        for part, pins in sorted(_channels(built, device).items(), key=lambda c: name_order(c[0])):
            ids = [f"{device.tag}:{pin}" for pin in pins]
            wires = list(dict.fromkeys(names.get(device.points.get(pin) or "", "") for pin in pins))
            reached = sorted(
                {
                    far
                    for pin in ids
                    for wire in ends.wires_at(pin)
                    for far in _reached(ends, pin, wire)
                },
                key=name_order,
            )
            tags, texts = ends.described(reached)
            if not reached and all(pin in spares for pin in ids):
                tags = "spare"
            rows.append(
                (device.tag, part, ", ".join(pins), ", ".join(w for w in wires if w), tags, texts)
            )
    return rows


def _channels(built: BuiltProject, device: BuiltDevice) -> dict[str, tuple[str, ...]]:
    """Return the terminals of each I/O channel of *device*, by the channel's name."""
    groups = [g for g in built.groups if g.device == device.tag]
    if not groups and all(part.role != "Input" for part in device.parts):
        return {}
    commons = {part: g.common_pins for g in groups for part in g.parts}
    return {
        part.name: tuple(p for p in part.pins if p not in commons.get(part.name, ()))
        for part in device.parts
        if part.role in _CHANNELS
    }


# The roles of the parts of an I/O module that are its channels. A Through part is an output
# that switches a line, such as y[1] of a CLICK. A Source part is an output that drives one,
# such as an analog output.
_CHANNELS = ("Input", "Through", "Source")


def _reached(ends: Ends, pin: str, wire: BuiltWire) -> list[str]:
    """Return the device pins that *wire* reaches from *pin*, leaving out *pin* itself."""
    return [p for p in ends.beyond(other_end(wire, pin), wire) if p != pin]


def io_list_csv(built: BuiltProject) -> str:
    """Return the I/O list of *built* as CSV text with a header row.

    When the build found errors, a row of one cell comes before the header.
    It says that the list is not clean and counts the errors.
    """
    return csv_text(built, COLUMNS, io_list(built))
