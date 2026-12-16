"""Say what each end of a wire of the built project is, where it is, and what lies beyond it.

An end of a `BuiltWire` is one of four kinds:

- a pin of a device, such as LS1:2;
- a terminal of a strip, such as TB4:1, or a strip or a bank with no
  terminal left for the wire, such as TB4 or TB2:P;
- a core of a cable, such as CBL3:BN;
- a name, such as 24vdc or PE.

The lists of the package read the ends through `Ends`. It reads only the
built project.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from typing import Literal

from ferrule.built import BuiltCable, BuiltDevice, BuiltProject, BuiltStrip, BuiltWire
from ferrule.project import name_order

Kind = Literal["pin", "terminal", "core", "name"]


@dataclass(frozen=True)
class End:
    """One end of a wire, read from its text.

    `tag` is the tag of the device, the strip or the cable, and None for a
    name. `rest` is the text after the tag and the colon: the pin, the
    terminal's marking, the bank or the core. It is "" for a strip with no
    terminal left, and for a name.
    """

    text: str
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
        self._at: dict[str, list[BuiltWire]] = {}
        for wire in built.wires:
            for text in {wire.start, wire.end}:
                self._at.setdefault(text, []).append(wire)
        sources = {
            f"{d.tag}:{pin}"
            for d in built.devices
            for part in d.parts
            if part.role == "Source"
            for pin in part.pins
        }
        # The Source pins that each name of a point stands for, such as PWS1:+ for 24vdc.
        self._sources: dict[str, list[str]] = {}
        for point in built.points:
            on = sorted((pin for pin in point.pins if pin in sources), key=name_order)
            for name in (*point.rails, *([point.name] if point.name else [])):
                self._sources[name] = on
        # The location of each rail that a Location block declares.
        self._mounted = {r.name: r.location for r in built.rails if r.location is not None}

    def end(self, text: str) -> End:
        """Return what the end *text* is."""
        tag, colon, rest = text.partition(":")
        if colon and tag in self.devices:
            return End(text, "pin", tag, rest)
        if tag in self.strips:
            return End(text, "terminal", tag, rest)
        if colon and tag in self.cables:
            return End(text, "core", tag, rest)
        return End(text, "name", None, "")

    def wires_at(self, text: str) -> list[BuiltWire]:
        """Return each wire with an end *text*, in the order of `built.wires`."""
        return self._at.get(text, [])

    def location(self, text: str) -> str | None:
        """Return the name of the location of the end *text*, or None when it has none.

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
        end = self.end(text)
        match end.kind:
            case "pin":
                assert end.tag is not None
                return self.devices[end.tag].location
            case "terminal":
                assert end.tag is not None
                return self.strips[end.tag].location
            case "core":
                return None
            case "name":
                return self._mounted.get(text) or self._supplied(text)

    def _supplied(self, name: str) -> str | None:
        found = {self.devices[pin.partition(":")[0]].location for pin in self.sources(name)}
        return found.pop() if len(found) == 1 else None

    def sources(self, name: str) -> list[str]:
        """Return the Source pins that the name *name* stands for, sorted by name."""
        return self._sources.get(name, [])

    def beyond(self, text: str, wire: BuiltWire) -> list[str]:
        """Return the device pins that the end *text* of *wire* reaches, sorted by name.

        A pin reaches itself. A terminal or a core passes a wire on. So it
        reaches the pins that the other wires on it reach, through any
        further terminals and cores. A name reaches the Source pins that it
        stands for, such as PWS1:+ for 24vdc, and a rail with none reaches
        no pin.
        """
        found: set[str] = set()
        seen: set[str] = set()
        todo = [(text, wire.id)]
        while todo:
            here, came = todo.pop()
            if here in seen:
                continue
            seen.add(here)
            match self.end(here).kind:
                case "pin":
                    found.add(here)
                case "terminal" | "core":
                    todo += [
                        (other_end(w, here), w.id) for w in self.wires_at(here) if w.id != came
                    ]
                case "name":
                    found.update(self.sources(here))
        return sorted(found, key=name_order)

    def described(self, pins: Iterable[str]) -> tuple[str, str]:
        """Return the tags of the devices of *pins*, and their descriptions.

        Each is one text, in the order of *pins*, with ", " between two
        devices. A device with no description adds nothing to the second.
        """
        tags = list(dict.fromkeys(pin.partition(":")[0] for pin in pins))
        texts = [d for tag in tags if (d := self.devices[tag].description)]
        return ", ".join(tags), ", ".join(texts)


def other_end(wire: BuiltWire, end: str) -> str:
    """Return the end of *wire* that is not *end*."""
    return wire.end if wire.start == end else wire.start
