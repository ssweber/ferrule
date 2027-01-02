"""Say which contacts each coil moves, for the contact list that a page draws by the coil.

`BuiltDevice.moves` names the parts that a coil moves, and `BuiltPart` holds
the pins of each pole of a part. `Coils` turns the two into one `Moved` for
each contact:

- A contactor's main poles are three contacts, one for each pole.
- A changeover contact is two contacts that share the common pin: the
  normally open side and then the normally closed one. A row can use
  either, so the list shows which of the two is free.
- The contacts of a block that is mounted on the device are contacts of the
  device, under the names and the pins that the rows print. A block keeps its
  own tag, as in "AUX1:53", when one of its labels or pin names is already in
  use on the device. If such a block has a coil too, both coils can list one
  contact.

A coil is a part that draws a coil (`COILS`). An overload, a motor and the
control input of a solid state relay move contacts too, and they have no
list. `ferrule.xref.Moves` gives them references under the part.

A contact is free when at least one of its pins is spare
(`BuiltProject.spares`), because it then connects nothing. Its other pin can
have a wire. One example is the common pin of a changeover contact whose other
side is in use.

This module knows no page and no style. `ferrule.grid.refs` asks it which
entries a coil has, and `ferrule.grid.page` where the rows draw each contact.
"""

from __future__ import annotations

from collections.abc import Collection, Mapping
from dataclasses import dataclass

from ferrule.built import BuiltPart, BuiltProject
from ferrule.ids import NodeId, PinId

COILS = frozenset({"coil", "on_delay_coil", "off_delay_coil"})
"""The symbols of a part that is a coil."""

PinPair = tuple[PinId, PinId]


@dataclass(frozen=True)
class Moved:
    """One contact that a coil moves.

    `part` is the name of the part on the device, such as "poles" or
    "aux[5]". `pole` holds the pin on each side. `symbol` is the symbol of
    the part, and `nc` says whether this side of the contact is closed at
    rest. `free` says whether one of the pins is spare. `pins` holds the
    text of the pin on each side, as the rows print it beside a symbol of the
    device (`BuiltProject.on_screws`).
    """

    device: str
    part: str
    pole: PinPair
    symbol: str
    nc: bool
    free: bool
    pins: tuple[str, str]


class Coils:
    """The contacts that each coil of a built project moves."""

    def __init__(self, built: BuiltProject) -> None:
        spares = frozenset(built.spares)
        moved: dict[tuple[str, str], tuple[Moved, ...]] = {}
        # The contacts of each part, by the tag and the part of the symbol that draws them.
        shown: dict[tuple[str, str], list[Moved]] = {}
        for device in built.devices:
            parts = {part.name: part for part in device.parts}
            for mover, names in device.moves.items():
                if mover not in parts or parts[mover].symbol not in COILS:
                    continue
                held: list[Moved] = []
                for name in names:
                    contacts = _contacts(built, device.tag, parts[name], spares)
                    held += contacts
                    key = parts[name].shown_as or (device.tag, name)
                    shown.setdefault(key, []).extend(contacts)
                if held:
                    moved[device.tag, mover] = tuple(held)
        self.moved: Mapping[tuple[str, str], tuple[Moved, ...]] = moved
        self._shown = shown

    def listed(self, device: str, part: str | None) -> tuple[Moved, ...]:
        """Return the contacts that part *part* of *device* moves as a coil, in the order of its parts."""
        return () if part is None else self.moved.get((device, part), ())

    def drawn(
        self, device: str, part: str | None, nc: bool, pins: Collection[NodeId]
    ) -> list[Moved]:
        """Return the contact that a line of a symbol draws, once for each coil that lists it.

        The list is empty when no coil moves a contact there.

        *device* and *part* are the tag and the part of the symbol. *part* is
        None for a symbol that draws a pin and no part. Such a symbol draws no
        contact, even when a contact has that pin.

        *nc* says whether the symbol is drawn normally closed, and *pins*
        holds the pins that the line draws. A line whose wire another row
        draws has only one of the two pins, so *nc* tells the two sides of
        a changeover contact apart.
        """
        if part is None or not pins:
            return []
        held = [each for each in self._shown.get((device, part), ()) if each.nc == nc]
        pole = next((each.pole for each in held if set(pins) <= {*each.pole}), None)
        return [each for each in held if each.pole == pole]


def _contacts(
    built: BuiltProject, device: str, part: BuiltPart, spares: frozenset[NodeId]
) -> list[Moved]:
    """Return each contact of *part*, with the closed side of a changeover contact after its open side.

    *spares* holds every spare pin of the build.
    """

    screws = built.on_screws

    def one(pole: PinPair, nc: bool) -> Moved:
        first, last = (screws.get(p, p).pin if p.tag == device else str(p) for p in pole)
        free = not spares.isdisjoint(pole)
        return Moved(device, part.name, pole, part.symbol, nc, free, (first, last))

    left = list(part.nc)
    found: list[Moved] = []
    for pole in part.poles:
        found.append(one(pole, False))
        for other in [each for each in left if not set(each).isdisjoint(pole)]:
            left.remove(other)
            found.append(one(other, True))
    return found + [one(pole, True) for pole in left]
