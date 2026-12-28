"""Work out what a trip of an overload stops, and which contactors stay closed.

`checks.devices.unguarded` reads the result for `guard-not-in-series`. These
contacts are open after a trip:

- The NC contacts that the heaters move. All of them open at once.
- The NO contacts and the poles that a coil holds closed, when every way from
  a source to the coil passes an open contact. That can take the power from
  the next coil. A coil that its own aux contact still feeds stays on.
- The contacts and the outputs of a device that has inputs, when an input or
  its supply loses power, or when a trip contact that closes feeds an input.
  Examples are a safety relay, a soft starter and a timer with a start input.
  A type that states its `channels` is held by those inputs alone: a trip
  contact at the reset of a safety relay stops nothing. Another type can't say
  which of its inputs is a reset, so each of them counts.
- The outputs of every module of a PLC, when an input of one of them reads the
  trip. The input can read it through a relay that the trip turns off or on.
  The build can't read the program, so it assumes that the program turns the
  outputs off.

The build doesn't follow two other ways to stop a contactor, so a drawing
with one of them gets the warning. One is an NO trip contact that turns on a
relay, with an NC contact of the relay ahead of the coil. The other is a trip
contact ahead of the power supply that feeds the coil.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Set

from ferrule.feeders import Side
from ferrule.movers import coil_of, throw_of, trips
from ferrule.opened import paths_in
from ferrule.parts import Input, Load, Source
from ferrule.project import DeviceRec
from ferrule.resolve import Model
from ferrule.view import Circuit
from ferrule.view import Side as Key

Coil = tuple[DeviceRec, str]
"""A device, and the name of its coil, or of the part or the pin that a guard names."""


class Trips:
    """The coils, the contacts and the motor circuits of a model, for the trips of its overloads."""

    def __init__(self, model: Model) -> None:
        self.model = model
        self.circuit = Circuit.of(model)
        devices = model.project.devices
        self.sides = {key: Side(devices[key[0]], *key[1:]) for _, _, key, _ in self.circuit.edges}
        live = self.circuit.reached()

        def needs(rec: DeviceRec, names: Iterable[str]) -> set[int]:
            # A part with no power in the drawing may get it from somewhere else, so it doesn't count.
            points = [self.points(rec, name) for name in names]
            return {point for each in points if each <= live for point in each}

        read = {
            rec: needs(rec, {n for each in rec.channels for n in each} or _names(rec, Input))
            for rec in devices
        }
        shared = {point for rec in devices if rec.module for point in read[rec]}
        # The device of each contact, and the points of the coil and of the inputs that hold it.
        self.held: dict[Key, tuple[DeviceRec, set[int], set[int]]] = {}
        for key, side in self.sides.items():
            host, coil = side.rec.named_on or side.rec, coil_of(side.rec, side.name)
            inputs = shared if host.module else read[host]
            if coil is not None:
                self.held[key] = host, needs(coil[0], [coil[1]]), inputs
            elif inputs and (host.module or not side.closed):
                self.held[key] = host, needs(host, _names(host, Load)), inputs
        loads = [self.points(rec, name) for rec in devices for name in _names(rec, Load)]
        self.loads = set[int]().union(*loads) - {-1}
        # A trip can stop a drive through one of its inputs, and the build can't tell. So no way to
        # a motor starts at the three-phase output of a drive.
        outputs = [(rec, name) for rec in devices for name in _names(rec, Source)]
        drives = [self.points(*x) for x in outputs if len(x[0].parts[x[1]].pin_names) > 2]
        self.supplies = self.circuit.sources.difference(*drives)

    def points(self, rec: DeviceRec, name: str) -> set[int]:
        """Return the points of part *name* of *rec*. A pin on no point has the number -1."""
        pins = [self.model.collected.pin(rec, pin) for pin in rec.parts[name].pin_names]
        return {self.model.point_of.get(pin, -1) for pin in pins}

    def opened(self, rec: DeviceRec, name: str, nc: bool) -> set[Key]:
        """Return each contact that is open after the guard *name* of *rec* trips.

        *nc* says whether the guard is the NC side.
        """
        mover = throw_of(rec, name, nc)[0]
        own = [key for key, side in self.sides.items() if side.rec is rec]
        moved = [key for key in own if throw_of(rec, *key[1:])[0] == mover]
        opened = {key for key in moved if key[2] == nc}
        closed = {*moved} - opened
        trip = self._behind(closed)
        # The contacts of a relay that the trip turns on tell a PLC about it too.
        closed |= {key for key, (_, coil, _) in self.held.items() if coil & trip} - opened
        while True:
            on = self.circuit.reached(opened)
            # The contacts of a contactor tell a PLC that it is off, and not that the overload has
            # tripped.
            signals = self.circuit.reached({key for key in opened if not self._of_contactor(key)})
            fed = self._behind({key for key in closed if not self._of_contactor(key)})
            off = {
                key
                for key, (host, coil, inputs) in self.held.items()
                if not coil <= on
                or not inputs <= (signals if host.module else on)
                or inputs & (fed if host.module else trip)
            }
            if off <= opened | closed:
                return opened
            closed |= {key for key in off - opened if key[2]}
            opened |= off - closed

    def _behind(self, contacts: Set[Key]) -> set[int]:
        """Return the points that *contacts* can feed."""
        behind = paths_in(self.model).behind
        poles = [frozenset((a, b)) for a, b, key, _ in self.circuit.edges if key in contacts]
        return {point for pole in poles for point in behind.get(pole, ())}

    def _of_contactor(self, key: Key) -> bool:
        rec = self.sides[key].rec
        return (rec.named_on or rec).contactor

    def left_on(self, rec: DeviceRec, opened: Set[Key], own: Coil | None) -> set[Coil]:
        """Return the coil of each contactor that still feeds a load through the overload *rec*.

        *opened* holds the contacts that the trip opens. *own* is the part that
        the overload guards, if it still has power. It is in the result too,
        unless the trip cuts every way through the heaters.
        """
        left = self.coils_on(rec, opened)
        if left is None and self.coils_on(rec) is not None:
            return set()
        left = left or set()
        return left if own is None or own[0] in {host for host, _ in left} else {*left, own}

    def coils_on(self, rec: DeviceRec, opened: Set[Key] = frozenset()) -> set[Coil] | None:
        """Return the coil of each contactor on the ways through the heaters of *rec*, or None for no way.

        A way leads from a supply to a load, past no part in *opened*. It
        passes a contactor from its line side to its load side, and a part that
        stays closed either way round. It passes no soft starter, because the
        build can't tell what stops one. A coil with no power is left out.
        """
        ahead: dict[int, set[int]] = {}
        heaters: list[tuple[int, int]] = []
        mains: list[tuple[int, int, Coil]] = []
        on = self.circuit.reached(opened)
        for a, b, key, _ in self.circuit.edges:
            side = self.sides[key]
            if side.rec is rec and side.carries and trips(rec, side.name):
                heaters.append((a, b))
            elif key not in opened and (side.closed or side.contactor):
                ahead.setdefault(a, set()).add(b)
                if side.closed:
                    ahead.setdefault(b, set()).add(a)
                elif (coil := coil_of(side.rec, side.name)) and self.points(*coil[:2]) <= on:
                    mains.append((a, b, coil[:2]))
        fed = _reach(ahead, self.supplies)
        ways = [(line, _reach(ahead, [load])) for line, load in heaters if line in fed]
        ways = [(line, after) for line, after in ways if after & self.loads]
        found: set[Coil] = set()
        for a, b, coil in mains:
            onto = _reach(ahead, [b])
            if any(a in fed and x in onto or a in after and onto & self.loads for x, after in ways):
                found.add(coil)
        return found if ways else None


def _names(rec: DeviceRec, role: type[Input | Load | Source]) -> list[str]:
    return [name for name, part in rec.parts.items() if isinstance(part, role)]


def _reach(links: Mapping[int, Set[int]], starts: Iterable[int]) -> set[int]:
    """Return *starts* and every point that *links* lead to from them."""
    found = set(starts)
    walk = [*found]
    for at in walk:
        more = links.get(at, frozenset()) - found
        found |= more
        walk += more
    return found
