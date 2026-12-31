"""Work out what a trip of an overload stops, and which contactors stay closed.

`checks.devices.unguarded` reads the result for `guard-not-in-series`.

A trip only takes power away. Before it, nothing is known: a fuse can be blown, a supply can be
dead, and somebody can press any button. So every contact counts as closed until the trip opens
it, and then it stays open. The check never reasons from the power that a part has. For example, a
relay that has to turn on to stop the motor gets a warning, because with a blown fuse it stays off.

The trip opens these contacts:

- The NC contacts of the overload.
- The contacts that close with power, on each device that has lost it: a relay, a contactor, a
  timer, a soft starter, a safety relay, and the speed switch of a motor. A device with inputs
  also needs those. The reset of a safety relay doesn't count (`engine.followed`).
- The outputs of a PLC, a sensor or a drive that has lost its supply. The output of a power supply
  that has lost its input is dead too. A device with several supplies keeps its outputs until it
  has lost all of them, because the drawing doesn't say which output needs which supply.
- The contacts of a drive, or of another device with inputs that the engine doesn't follow, when
  it loses an input, or when a trip contact that closes feeds an input.
- The outputs of every module of a PLC, when an input of one of them reads the trip. The input can
  read it through a relay that the trip turns off or on. But a contactor that drops or a motor
  that stops tells the PLC only that. The drawing doesn't have the program, so the check assumes
  that the program turns the outputs off.

The check looks at the end, after every delay. The speed switch of a motor that the trip stops opens
only once the motor has run down, and a large fan can take a minute for that.

In two cases a part can keep its power after the trip while the check takes it as off, so a warning
can be missing. One is a device that stores power, such as a DC UPS behind the trip contact. The
other is a power supply, a motor or a coil behind a contact that the trip opens, with a resistor or
another load beside that contact. The current through the resistor can be enough to keep it on.
"""

from __future__ import annotations

from collections.abc import Hashable, Iterable, Mapping, Set

from ferrule.circuit import At
from ferrule.engine import OFF, ON, Ask, Engine, dropped, followed, live_of, names
from ferrule.model import Model
from ferrule.movers import coil_of, throw_of, trips
from ferrule.opened import paths_in
from ferrule.parts import Load, Source
from ferrule.project import DeviceRec

Coil = tuple[DeviceRec, str]
"""A device, and the name of its coil, or of the part or the pin that a guard names."""


class Trips:
    """What each mover of a model needs, and its motor circuits, for the trips of its overloads."""

    def __init__(self, model: Model) -> None:
        self.behind, self.engine = paths_in(model).behind, Engine(model)
        self.circuit, devices = self.engine.circuit, model.project.devices
        # `Pole.key.side` works the side out on each call, so keep it.
        self.sides = {pole.key: pole.key.side for pole in self.circuit.poles}
        # The supplies of each device, by the mover that the engine has for its outputs.
        self.supplied = {
            live_of(x): [(x, name) for name in names(x, Load)]
            for x in devices
            if x.named_on is None
        }
        asks = {x.mover: [*x.needs, *self.supplied.get(x.mover, ())] for x in self.engine.driven}
        # The points of the supplies of each device with inputs that the engine doesn't follow.
        self.drives: dict[Hashable, set[int]] = {}
        # Each output of a PLC, with the mover of its module and where the output stands when off.
        self.outputs: dict[Hashable, tuple[Hashable, frozenset[int]]] = {}
        # Where the contacts of each mover stand without power.
        self.off = {pole.throw[0]: dropped(pole.part) for pole in self.circuit.poles}
        # The movers that can tell a PLC of the trip.
        self.relays: set[Hashable] = set()
        for pole in self.circuit.poles:
            side, mover = self.sides[pole.key], pole.throw[0]
            host = side.rec.named_on or side.rec
            if not host.contactor and not host.motors:
                self.relays.add(mover)
            if host.module:
                if mover in self.engine.dead:
                    self.outputs[mover] = self.engine.dead[mover]
            elif mover not in asks and not side.closed and (inputs := followed(host)):
                loads = [(host, name) for name in names(host, Load)]
                self.drives[mover] = self._points(loads)
                asks[mover] = [*loads, *((host, name) for name in inputs)]
        # A part that nothing in the drawing feeds may get its power elsewhere, so it doesn't count.
        fed = self.engine.powered({x for each in asks.values() for x in each}, {})
        self.needs = {x: on for x, each in asks.items() if (on := fed.intersection(each))}
        read = [(x, name) for x in devices if x.module for name in followed(x)]
        self.read = self.engine.powered(read, {})
        self.loads = self._points((x, name) for x in devices for name in names(x, Load))
        # A trip can stop a drive through one of its inputs, and the build can't tell. So no way to
        # a motor starts at the three-phase output of a drive.
        drives = [(x, n) for x in devices for n in names(x, Source) if len(x.parts[n].pins) > 2]
        self.supplies = self.circuit.sources - self._points(drives)

    def after(self, rec: DeviceRec, name: str, nc: bool) -> At:
        """Return the situation after the guard *name* of *rec* trips, on its NC side when *nc*.

        It has the guard, and each mover that the trip turns off. Every other mover is free.
        """
        guard = throw_of(rec, name, nc)[0]
        trip: At = {guard: ON if nc else dropped(rec.parts[name])}
        fed = self._behind({guard}, trip)
        gains = {x for x, needs in self.needs.items() if self._points(needs) & fed}
        # A drive stops when the trip feeds an input of it, unless the trip feeds its supply too.
        stops = {
            x: self.off[x] for x, supply in self.drives.items() if x in gains and not supply & fed
        }
        # A PLC that reads a contactor knows that it is off, and not that the overload has tripped.
        # So the contactors stay free here, and so does what follows them.
        at = self._drop({**stops, **trip}, self.relays - gains)
        news = self._behind(at.keys() | gains & self.relays, at)
        if self.read - self.engine.powered(self.read, at) or self._points(self.read) & news:
            outputs = {x: off for x, (live, off) in self.outputs.items() if live not in gains}
            at = {**outputs, **at}
        return self._drop(at, self.needs.keys())

    def _drop(self, at: At, moving: Set[Hashable]) -> At:
        """Return *at* after each mover of *moving* that has surely lost its power is off.

        A coil drops when it loses one of its needs, and the outputs of a device when it has lost
        every supply. The other movers stay free, so each of their contacts still counts as closed.
        """
        while True:
            wait = {x: self.needs[x] for x in moving & self.needs.keys() - at.keys()}
            on = self.engine.powered({x for needs in wait.values() for x in needs}, at)
            stays = {x for x, y in wait.items() if (y & on if x in self.supplied else y <= on)}
            lost = {x: self.off.get(x, OFF) for x in wait.keys() - stays}
            if not lost:
                return at
            at = {**at, **lost}

    def _behind(self, movers: Set[Hashable], at: At) -> set[int]:
        """Return the points that the closed poles of *movers* can feed in the situation *at*."""
        poles = [pole for pole in self.circuit.poles if pole.throw[0] in movers and pole.closed(at)]
        return {point for x in poles for point in self.behind.get(frozenset(x.ends), ())}

    def _points(self, parts: Iterable[Ask]) -> set[int]:
        """Return the points of all *parts*."""
        return {point for part in parts for point in self.engine.points(part)}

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
        for pole in self.circuit.poles:
            (a, b), side = pole.ends, self.sides[pole.key]
            if side.rec is rec and side.carries and trips(rec, side.name):
                heaters.append((a, b))
            elif pole.closed(at) and (side.closed or side.contactor):
                ahead.setdefault(a, set()).add(b)
                if side.closed:
                    ahead.setdefault(b, set()).add(a)
                elif coil := coil_of(side.rec, side.name):
                    mains.append((a, b, coil[:2]))
        fed = _reach(ahead, self.supplies)
        ways = [(line, _reach(ahead, [load])) for line, load in heaters if line in fed]
        ways = [(line, after) for line, after in ways if after & self.loads]
        found: set[Coil] = set()
        for a, b, coil in mains:
            onto = _reach(ahead, [b])
            if any(a in fed and x in onto or a in after and onto & self.loads for x, after in ways):
                found.add(coil)
        return self.engine.powered(found, at) if ways else None


def _reach(links: Mapping[int, Set[int]], starts: Iterable[int]) -> set[int]:
    """Return *starts* and every point that *links* lead to from them."""
    found = set(starts)
    walk = [*found]
    for at in walk:
        more = links.get(at, frozenset()) - found
        found |= more
        walk += more
    return found
