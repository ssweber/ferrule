"""Work out what a trip of an overload stops, and which contactors stay closed.

`checks.devices.unguarded` reads the result for `guard-not-in-series`. These
contacts are open after a trip:

- The NC contacts that the heaters move. All of them open at once.
- The NO contacts and the poles of a coil that loses power. That can take the
  power from the next coil. A coil that its own aux contact still feeds stays on.
- The NO contacts of a device with inputs, when its supply or an input loses
  power, or when a trip contact that closes feeds an input. Examples are a
  safety relay, a soft starter and a timer with a start input. The reset of a
  safety relay doesn't count (`Running.inputs`).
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

from ferrule.circuit import At
from ferrule.model import Model
from ferrule.movers import coil_of, throw_of, trips
from ferrule.opened import paths_in
from ferrule.parts import Load, Source
from ferrule.project import DeviceRec
from ferrule.running import ON, Running, dropped, names

Coil = tuple[DeviceRec, str]
"""A device, and the name of its coil, or of the part or the pin that a guard names."""


class Trips:
    """The coils, the contacts and the motor circuits of a model, for the trips of its overloads."""

    def __init__(self, model: Model) -> None:
        self.behind = paths_in(model).behind
        self.running = running = Running(model)
        self.circuit = running.circuit
        points, devices = running.points, model.project.devices
        self.sides = {pole.key: pole.key.side for pole in self.circuit.poles}
        movers = [(*x.throw, x.rec.named_on or x.rec, x.part) for x in self.circuit.poles]
        self.anywhere = {mover: frozenset(range(count)) for mover, _, count, *_ in movers}
        self.contactors = {mover for mover, *_, host, _ in movers if host.contactor}
        self.outputs = {mover: dropped(part) for mover, *_, host, part in movers if host.module}
        self.read = {point for part in running.plc_inputs for point in points(part)}
        self.loads = {at for x in devices for name in names(x, Load) for at in points((x, name))}
        # A trip can stop a drive through one of its inputs, and the build can't tell. So no way to
        # a motor starts at the three-phase output of a drive.
        drives = [(x, n) for x in devices for n in names(x, Source) if len(x.parts[n].pins) > 2]
        self.supplies = self.circuit.sources.difference(*map(points, drives))

    def after(self, rec: DeviceRec, name: str, nc: bool) -> At:
        """Return the situation after the guard *name* of *rec* trips, on its NC side when *nc*.

        Each contact counts as closed until a step opens it. So a coil that has lost its
        power never gets it back, and nothing is `Unsettled`.
        """
        tripped: At = {throw_of(rec, name, nc)[0]: ON if nc else dropped(rec.parts[name])}
        trip = self._behind(tripped)
        followers = self.running.followers
        fed = {y for x in followers for y in (*x.loads, *x.inputs) if self.running.points(y) & trip}
        stopped = {x.mover: x.off for x in followers if fed & {*x.inputs}}
        # The build doesn't follow a relay that the trip turns on, so its contacts may stand anywhere.
        turned = {x.mover: self.anywhere[x.mover] for x in followers if fed & {*x.loads}}
        at: At = {**stopped, **turned, **tripped}
        at = self.running.settle(at, at.keys())
        # A PLC that reads a contactor knows that it is off, and not that the overload has tripped.
        relays = {x: at[x] for x in at if x not in self.contactors}
        if self.read <= self.circuit.live(relays) and not self.read & self._behind(relays):
            return at
        at = {**self.outputs, **at}
        return self.running.settle(at, at.keys())

    def _behind(self, at: At) -> set[int]:
        """Return the points that the closed poles of the movers in *at* can feed."""
        poles = [frozenset(x.ends) for x in self.circuit.poles if x.throw[0] in at and x.closed(at)]
        return {point for ends in poles for point in self.behind.get(ends, ())}

    def left_on(self, rec: DeviceRec, at: At, own: Coil | None) -> set[Coil]:
        """Return the coil of each contactor that still feeds a load through the overload *rec*.

        *at* is the situation after the trip. *own* is the part that the
        overload guards, if it still has power. It is in the result too, unless
        the trip cuts every way through the heaters.
        """
        left = self.coils_on(rec, at)
        if left is None and self.coils_on(rec, {}) is not None:
            return set()
        left = left or set()
        return left if own is None or own[0] in {host for host, _ in left} else {*left, own}

    def coils_on(self, rec: DeviceRec, at: At) -> set[Coil] | None:
        """Return the coil of each contactor on the ways through the heaters of *rec*, or None for no way.

        A way leads from a supply to a load, past no part that is open in *at*.
        It passes a contactor from its line side to its load side, and a part
        that stays closed either way round. It passes no soft starter, because the
        build can't tell what stops one. A coil with no power is left out.
        """
        ahead: dict[int, set[int]] = {}
        heaters: list[tuple[int, int]] = []
        mains: list[tuple[int, int, Coil]] = []
        on = self.circuit.live(at)
        for pole in self.circuit.poles:
            (a, b), side = pole.ends, self.sides[pole.key]
            if side.rec is rec and side.carries and trips(rec, side.name):
                heaters.append((a, b))
            elif pole.closed(at) and (side.closed or side.contactor):
                ahead.setdefault(a, set()).add(b)
                if side.closed:
                    ahead.setdefault(b, set()).add(a)
                elif (coil := coil_of(side.rec, side.name)) and self.running.on(coil[:2], on):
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


def _reach(links: Mapping[int, Set[int]], starts: Iterable[int]) -> set[int]:
    """Return *starts* and every point that *links* lead to from them."""
    found = set(starts)
    walk = [*found]
    for at in walk:
        more = links.get(at, frozenset()) - found
        found |= more
        walk += more
    return found
