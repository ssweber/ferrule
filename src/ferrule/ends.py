"""Say what each end of a wire of the built project is, where it is, and what lies beyond it.

An end of a `BuiltWire` is one of four kinds:

- a pin of a device, such as LS1:2;
- a terminal of a strip, such as TB4:1, or a bank with no terminal left
  for the wire, such as TB2:P;
- a core of a cable, such as CBL3:BN;
- a name, such as 24vdc or PE.

The lists of the package read the ends through `Ends`. It reads only the
built project.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal, assert_never

from ferrule.built import BuiltCable, BuiltDevice, BuiltProject, BuiltStrip, BuiltWire, row_refs
from ferrule.ids import (
    BankId,
    CoreId,
    NodeId,
    PinId,
    RailId,
    SupplyId,
    TerminalId,
)
from ferrule.project import name_order

Kind = Literal["pin", "terminal", "core", "name"]


@dataclass(frozen=True)
class End:
    """One end of a wire, read from its id.

    `tag` is the tag of the device, the strip or the cable, and None for a
    name. `rest` is the pin, the terminal's marking, the bank or the core.
    It is "" for a strip with no terminal left, and for a name.
    """

    node: NodeId
    kind: Kind
    tag: str | None
    rest: str


class Ends:
    """The ends of the wires of one built project, with the devices, strips and cables they name."""

    def __init__(self, built: BuiltProject) -> None:
        self.built = built
        self.devices: dict[str, BuiltDevice] = {d.tag: d for d in built.devices}
        self.strips: dict[str, BuiltStrip] = {s.tag: s for s in built.strips}
        self.cables: dict[str, BuiltCable] = {c.tag: c for c in built.cables}
        self._at: dict[NodeId, list[BuiltWire]] = {}
        # Each wire with the two ends that the rows draw.
        drawn: list[tuple[NodeId, NodeId, BuiltWire]] = []
        for wire in built.wires:
            for node in {wire.start, wire.end}:
                self._at.setdefault(node, []).append(wire)
            if not wire.chain:
                start, end = (wire.drawn if wire.joined else None) or (wire.start, wire.end)
                drawn.append((start, end, wire))
        # Several rows can ask for one wire of a `chain()`, so each row says where its line starts.
        # The loop above lists the wire of a `.pin()` that feeds the first row.
        wires = {wire.id: wire for wire in built.wires}
        for sheet in built.sheets:
            for at in (at for ref, _ in row_refs(sheet, {}) for line in ref.pins for at in line):
                if at.start is not None and at.wire is not None and wires[at.wire].chain:
                    drawn.append((at.start, at.pin, wires[at.wire]))
        sources = {
            PinId(d.tag, pin)
            for d in built.devices
            for part in d.parts
            if part.role == "Source"
            for pin in part.pins
        }
        # The Source pins that each name of a point stands for, such as PWS1:+ for 24vdc.
        self._sources: dict[NodeId, list[PinId]] = {}
        for point in built.points:
            on = sorted(
                (pin for pin in point.pins if isinstance(pin, PinId) and pin in sources),
                key=end_order,
            )
            for rail in point.rails:
                self._sources[rail] = on
        # The location of each rail that a Location block declares.
        self._mounted = {r.name: r.location for r in built.rails if r.location is not None}
        # The cores of the pre-made cables, such as the leads of a cordset, as the wire list
        # prints them.
        self.leads: set[NodeId] = {
            PinId(d.tag, d.seated.get(name, name))
            for d in _every(built.devices)
            for name in d.cores
        }
        # The names of the relays that each pin of a module belongs to, such as R5 for R5-8:5.
        self._relays: dict[PinId, set[str]] = {}
        for d in built.devices:
            for part in d.parts:
                for pin in part.pins if part.relay is not None else ():
                    self._relays.setdefault(PinId(d.tag, pin), set()).add(part.relay or "")
        # The ends that mounting joins to each end with no wire, such as ZL1:P1-2 to ZL1:12.
        self.ties: dict[NodeId, list[NodeId]] = {}
        for a, b in built.ties:
            self.ties.setdefault(a, []).append(b)
            self.ties.setdefault(b, []).append(a)
        # Each wire of `drawn` with the end that it runs to from a node, by that node.
        self._asked: dict[NodeId, list[tuple[NodeId, BuiltWire]]] = {}
        for a, b, wire in drawn:
            start, end = self._landing(a), self._landing(b)
            self._asked.setdefault(start, []).append((end, wire))
            self._asked.setdefault(end, []).append((start, wire))

    def _landing(self, node: NodeId) -> NodeId:
        """Return the end where the wires of *node* land.

        A row of a `chain()` names the card's pin PLC1:X1. When the card is on a
        ZIPLink module, the wire lands on the module's terminal ZL1:12.
        """
        return node if node in self._at else next(filter(self._at.get, self.tied(node)), node)

    def end(self, node: NodeId) -> End:
        """Return what the end *node* is."""
        match node:
            case PinId(tag, pin):
                return End(node, "pin", tag, pin)
            case TerminalId(tag, rest) | BankId(tag, rest):
                return End(node, "terminal", tag, rest)
            case CoreId(tag, core):
                return End(node, "core", tag, core)
            case RailId() | SupplyId():
                return End(node, "name", None, "")
            case _:
                assert_never(node)

    def wires_at(self, node: NodeId) -> list[BuiltWire]:
        """Return each wire with an end *node*, in the order of `built.wires`."""
        return self._at.get(node, [])

    def tied(self, node: NodeId) -> list[NodeId]:
        """Return the ends that a pre-made cable joins to *node*, in the order that they are met.

        The walk crosses each mount tie from *node*, and passes on through
        the pins of a pre-made cable. So PLC1:X1 is tied to ZL1:12 through
        the ZIPLink cable's pin ZL1:P1-2. The list leaves out *node* and the
        cable's pins. A tie with no pre-made cable on the way, such as an
        overload's pin on its contactor's, is not followed.
        """
        found: list[NodeId] = []
        for _, far in self.spans(node):
            if far not in found:
                found.append(far)
        return found

    def spans(self, node: NodeId) -> list[tuple[tuple[NodeId, ...], NodeId]]:
        """Return each run of mount ties from *node* through pre-made cable pins to another end.

        Each run is the cable pins on the way, from *node* on, and the end
        that it reaches, which is not such a pin. A run with no cable pin
        on the way is left out.
        """
        found: list[tuple[tuple[NodeId, ...], NodeId]] = []
        seen = {node}
        todo: list[tuple[NodeId, tuple[NodeId, ...]]] = [
            (n, ()) for n in reversed(self.ties.get(node, []))
        ]
        while todo:
            here, via = todo.pop()
            if here in seen:
                continue
            seen.add(here)
            if here not in self.leads:
                if via:
                    found.append((via, here))
                continue
            todo += [(n, (*via, here)) for n in reversed(self.ties.get(here, []))]
        return found

    def asked(self, node: NodeId) -> list[tuple[NodeId, BuiltWire]]:
        """Return each wire that the drawing asks for at *node*, with the wire's other end.

        A wire at an end that a pre-made cable ties to *node* counts too. A
        wire to the ZIPLink module's terminal ZL1:12 is at PLC1:X1, so the
        I/O list finds the device that the channel reads.

        A wire into a row of a `chain()` can start at the device of the row before it. So can a
        wire of devices that the build joins with jumpers (`ferrule.jumpers`). The wire counts here
        at the two ends that the rows draw. So when two switches feed PLC1:X1 and a jumper joins
        them, the I/O list still finds both.
        """
        return [pair for end in [node, *self.tied(node)] for pair in self._asked.get(end, [])]

    def location(self, node: NodeId) -> str | None:
        """Return the name of the location of the end *node*, or None when it has none.

        A pin is where its device is, and a terminal where its strip is. A
        rail that a `Location` block declares is in that location, where its
        bar is mounted. Any other name is in the location of the device
        whose Source pin it stands for, such as PWS1 for 24vdc. PWS1:+ is on
        the point of 24vdc. When its Source pins are on devices in two
        locations, the name has no location. A rail that is declared outside
        every block and has no Source pin, such as an incoming line or a
        neutral, has none either, because the lists never guess where a rail
        is. A core has no location, because it runs from one end of its
        cable to the other.
        """
        match node:
            case PinId(tag):
                return self.devices[tag].location
            case TerminalId(tag) | BankId(tag):
                return self.strips[tag].location
            case CoreId():
                return None
            case RailId(name) | SupplyId(name):
                return self._mounted.get(name) or self._supplied(node)
            case _:
                assert_never(node)

    def _supplied(self, name: NodeId) -> str | None:
        found = {self.devices[pin.tag].location for pin in self.sources(name)}
        return found.pop() if len(found) == 1 else None

    def sources(self, name: NodeId) -> list[PinId]:
        """Return the Source pins that the name *name* stands for, sorted by name."""
        return self._sources.get(name, [])

    def beyond(self, node: NodeId, wire: BuiltWire | None, *, by_rows: bool = False) -> list[PinId]:
        """Return the device pins that the end *node* of *wire* reaches, sorted by name.

        A pin reaches itself. A terminal or a core passes a wire on. So it
        reaches the pins that the other wires on it reach, through any
        further terminals and cores. A terminal passes a wire on through a
        pre-made cable that is mounted on it too, such as a ZIPLink cable
        to PLC1:X1 (`tied()`). A name reaches the Source pins that it
        stands for, such as PWS1:+ for 24vdc, and a rail with none reaches
        no pin. With no *wire*, the walk starts at *node* and may leave it
        on any wire.

        With *by_rows*, the walk follows the lines that the rows draw
        (`asked()`), not the wires. From a terminal ahead of a `chain()`, it
        reaches the device of each row. From a terminal in a later row, it
        reaches the place where the chain starts, and not the device of the
        row before.
        """
        found: set[PinId] = set()
        seen: set[NodeId] = set()
        todo = [(node, None if wire is None else wire.id)]
        while todo:
            here, came = todo.pop()
            if here in seen:
                continue
            seen.add(here)
            match here:
                case PinId():
                    found.add(here)
                case TerminalId() | BankId() | CoreId():
                    wired = [(other_end(w, here), w) for w in self.wires_at(here)]
                    lines = self._asked.get(here, []) if by_rows else wired
                    todo += [(far, w.id) for far, w in lines if w.id != came]
                    todo += [(far, None) for far in self.tied(here)]
                case RailId() | SupplyId():
                    found.update(self.sources(here))
                case _:
                    assert_never(here)
        return sorted(found, key=end_order)

    def described(self, pins: Iterable[PinId]) -> tuple[str, str]:
        """Return the tags of the devices of *pins*, and their descriptions.

        Each is one text, in the order of *pins*, with ", " between two
        devices. A device with no description adds nothing to the second. A
        pin of a relay that has a name in its module gives that name, as the
        page does. A pin that several relays share gives the module's tag.
        """
        found = list(pins)
        names = dict.fromkeys(self._relay(pin) or pin.tag for pin in found)
        tags = dict.fromkeys(pin.tag for pin in found)
        texts = [d for tag in tags if (d := self.devices[tag].description)]
        return ", ".join(names), ", ".join(texts)

    def _relay(self, pin: PinId) -> str | None:
        """Return the name of the one relay that has *pin*, or None."""
        names = self._relays.get(pin, set())
        return next(iter(names)) if len(names) == 1 else None


def _every(devices: Iterable[BuiltDevice]) -> Iterable[BuiltDevice]:
    """Yield *devices* and the devices that take a tag from each, such as a sensor's cordset."""
    for device in devices:
        yield device
        yield from _every(device.fitted)


def other_end(wire: BuiltWire, end: NodeId) -> NodeId:
    """Return the end of *wire* that is not *end*."""
    return wire.end if wire.start == end else wire.start


def end_order(node: NodeId) -> tuple[list[int | str], str]:
    """Return the sort key of *node*: `name_order()` of its text."""
    return name_order(str(node))
