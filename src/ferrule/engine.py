"""Work out what has power while every contact stands somewhere, and where one move ends.

`Engine.rest()` returns the situation at the start (`circuit.At`): each device as the page
draws it, with the supplies on. To move a device, change the position of its mover
(`mover_of()`) and call `Engine.settle()`. `Engine.wait()` lets the timers finish.

Power moves the contacts of a coil, the speed switch of a motor, and the contacts of a soft
starter and of a safety relay. Everything else stands where the caller put it. That includes
the outputs of a PLC and of a drive, because the drawing has neither the program nor the
parameters. A device with no power has dead outputs all the same.

A load is on when each lead that it needs has a voltage to another of its leads. A lead has the
sources that reach it through closed contacts. Where none does, it has the sources behind the
other loads that meet there, in two cases:

- No contact can ever feed the place, as between two heaters in series.
- The loads lead to three lines of one supply, as in a motor that a contactor joins in star.

So a lamp with a broken neutral is off, and so is a motor that has lost a line. When the drawing
doesn't state a voltage, the engine takes it that there is one.

The answers have these limits:

- A load is on or off. The engine never says how much voltage it gets.
- A resistor beside a contact feeds nothing, also while the contact is open. So a motor that starts
  through resistors is off until the contacts beside them close. A contactor that holds in through
  a resistor beside its own NC contact never comes to rest, and `settle()` raises an error.
- A capacitor passes DC as a wire does.
- Loads that are in series only while a contact is open are off. One example is a heater from L1
  to a terminal, a second one from there to L2, and a contact from L1 to the terminal.
- Separate loads that a contactor joins in star are off when their supply has a neutral and a
  contact can also feed the star point, as in a star-delta starter. The windings of one motor are
  on.
- Two live supplies count as separate when only a fuse or a contact joins their minuses. So a load
  from the plus of one to the minus of the other is off. When a wire joins the minuses, it is on.

The checks use `running.Running`, which shares `settled()` with this module. They leave most
contacts free and let each delay finish at once. For them, a load has power when any source
reaches each of its leads.
"""

from __future__ import annotations

from collections.abc import Hashable, Iterable, Mapping, Set
from dataclasses import dataclass
from itertools import combinations
from typing import NamedTuple

from ferrule.circuit import At, Circuit, poles_of
from ferrule.collected import Node
from ferrule.feeders import Side
from ferrule.model import Model
from ferrule.movers import Steps, coil_of, steps_of, throw_of
from ferrule.opened import Source, paths_in, supplied
from ferrule.parts import Contact, Input, Load, Through, Transform
from ferrule.parts import Source as Output
from ferrule.project import DeviceRec
from ferrule.running import OFF, ON, Ask, followed, names, settled
from ferrule.volts import commons_of, has_lines, hosted, pins_of, points_of

Winding = tuple[DeviceRec, str, int]
"""A load with two leads, or one winding: the device, the part, and the place in `Load.pairs`."""


@dataclass(frozen=True)
class Driven:
    """A mover that power moves, and the loads and inputs that must all be on to turn it on.

    While it is off, each of `resets` must be on too. Only a safety relay has them. `supply` has
    the loads of a device with inputs, such as a timer with a start input. Without its supply it
    can't time, so its contacts drop at once.
    """

    tag: str
    mover: Hashable
    needs: list[Ask]
    resets: list[Ask]
    supply: list[Ask]
    steps: Steps


class Power(NamedTuple):
    """The sources that reach each point in one situation, and the points that closed poles join."""

    sources: Mapping[int, frozenset[Source]]
    joins: Mapping[int, Set[int]]


class Engine:
    """The movers of a model, and what has power for each place that they stand in."""

    def __init__(self, model: Model) -> None:
        self.model, self.circuit = model, Circuit.of(model)
        self.start: dict[Hashable, frozenset[int]] = {}
        self.driven: list[Driven] = []
        # Where each output stands while its device is dead, with the mover of the device.
        self.dead: dict[Hashable, tuple[Hashable, frozenset[int]]] = {}
        # The loads with two leads, by the point of a lead, each with the point of its other lead.
        self.ways: dict[int, list[tuple[Winding, int]]] = {}
        # The movers that must be on for a source to be live, by the point of the source.
        self.feeds = {
            (point.index, self._feeding(model.collected.nodes[node]))
            for point in model.points
            for node in point.sources
        }
        self.fed, self.lines = self._power({}).sources.keys(), _lines(model)
        self.poled = {end for pole in self.circuit.poles for end in pole.ends}
        moved: dict[Hashable, tuple[Side, list[Ask]]] = {}
        for rec in model.project.devices:
            host = rec.named_on or rec
            for name, part in rec.parts.items():
                if _switched(rec, name):
                    self.start[mover_of(rec, name)] = OFF
                for i, pair in enumerate(part.pairs if isinstance(part, Load) else ()):
                    nodes = [model.collected.pin(rec, pin.name) for pin in pair]
                    if model.point_of.keys() >= {*nodes}:
                        a, b = map(model.point_of.__getitem__, nodes)
                        self.ways.setdefault(a, []).append(((rec, name, i), b))
                        self.ways.setdefault(b, []).append(((rec, name, i), a))
            for side in (key.side for key in poles_of(rec, rec.parts, nc=True)):
                mover = mover_of(rec, side.name)
                self.start[mover] = _drawn(side)
                if coil := coil_of(rec, side.name, motors=True):
                    moved[mover] = side, [coil[:2]]
                elif _passes(side):
                    continue
                elif host.soft_starter or host.channels:
                    moved[mover] = side, [(host, load) for load in names(host, Load)]
                elif host.module or side.of_plc or side.kind == "solid-state" or is_drive(host):
                    # A dead transistor is open, also when it is drawn closed.
                    self.dead[mover] = _live(host), OFF if side.kind == "contact" else frozenset()
        for mover, (side, loads) in moved.items():
            host, relay = side.rec.named_on or side.rec, side.rec.relay_of(side.name)
            inputs = [(host, name) for name in followed(host)]
            resets = [(host, name) for name in names(host, Input) if host.channels]
            resets = [x for x in resets if x not in inputs]
            tag, steps = relay.text if relay else host.tag, steps_of(side.rec, side.name)
            self._drive(tag, mover, steps, [*loads, *inputs], resets, loads if inputs else [])
        outputs = {x for _, needs in self.feeds for x in needs} | {x for x, _ in self.dead.values()}
        for rec in model.project.devices:
            if rec.named_on is None and _live(rec) in outputs:
                needs = [(rec, name) for name in names(rec, Transform) or names(rec, Load)]
                needs += filter(None, map(hosted, rec.bus.values()))
                self._drive(rec.tag, _live(rec), Steps(), needs, [], [])

    def _drive(self, tag: str, mover: Hashable, steps: Steps, *asks: Iterable[Ask]) -> None:
        """Add a mover that power moves. *asks* are its needs, its resets and its supply.

        A part that nothing in the drawing feeds doesn't count. With only such parts, a supply is
        live for good, and the contacts of a coil stand where the caller puts them.
        """
        needs, resets, supply = ([x for x in each if self._is_fed(x)] for each in asks)
        if needs:
            self.start.setdefault(mover, OFF)
            self.driven.append(Driven(tag, mover, needs, resets, supply, steps))

    def _is_fed(self, ask: Ask) -> bool:
        """Say whether the drawing feeds *ask*: a source can reach it, and not only at its return."""
        rec, name = ask
        leads = tuple(pin.name for pin in rec.parts[name].pins if pin.function != "Return")
        return self.on(ask, {}) or not self.fed.isdisjoint(points_of(self.model, rec, leads))

    def rest(self) -> At:
        """Return the situation at the start, once the supplies are on and the coils have moved."""
        return self.settle(self.start)

    def settle(self, at: At) -> At:
        """Return the situation *at* after power has moved every coil, and no time has passed.

        All of them move at the same moment, from where they stood before. It raises
        `running.Unsettled` when they never come to rest.
        """

        def step(at: At) -> At:
            power, after = self._power(at), dict(at)

            def on(asks: Iterable[Ask]) -> bool:
                return all(self._on(ask, power) for ask in asks)

            for x in self.driven:
                (place,) = at[x.mover]
                holds = on(x.needs) and (None in x.steps.states[place] or on(x.resets))
                then = frozenset({x.steps.follow(place, holds)})
                after[x.mover] = then if on(x.supply) else OFF
            return after

        return settled(at, step, lambda at: at, {x.mover: x.tag for x in self.driven})

    def wait(self, at: At) -> At:
        """Return the situation *at* after every timer has finished, also one that starts meanwhile.

        The timer with the least time left finishes first, because it can stop another one. The
        range of a dial counts as its longest time. It raises `running.Unsettled` when the
        timers start each other forever.
        """

        def step(state: tuple[At, Mapping]) -> tuple[At, Mapping]:
            at, left = state
            after = dict(self.settle(at))
            if after != at or not left:
                return after, {
                    (x.mover, timer): left.get((x.mover, timer), delay.seconds)
                    for x in self.driven
                    for timer, delay in x.steps.timing(*after[x.mover]).items()
                }
            first = min(left.values())
            for x in self.driven:
                done = {y for (mover, y), time in left.items() if (mover, time) == (x.mover, first)}
                after[x.mover] = frozenset({x.steps.finish(*at[x.mover], done)})
            return after, {key: time - first for key, time in left.items() if time > first}

        tags = {x.mover: x.tag for x in self.driven}
        return settled((at, {}), step, lambda state: state[0], tags)[0]

    def on(self, part: Ask, at: At) -> bool:
        """Say whether *part*, a load or an input, has power in the situation *at*."""
        return self._on(part, self._power(at))

    def _feeding(self, node: Node) -> tuple[Hashable, ...]:
        """Return the movers that must be on for *node*, a rail or an output, to be live."""
        rec = node.device
        if rec is None:
            return ()
        parts = [x for x in rec.parts if node.pin in rec.parts[x].pin_names and _switched(rec, x)]
        return _live(rec), *(mover_of(rec, name) for name in parts)

    def _power(self, at: At) -> Power:
        """Return what has power in the situation *at*. A mover that it leaves out stands anywhere."""
        dead = {x: off for x, (live, off) in self.dead.items() if at.get(live, ON) == OFF}
        at = {**at, **dead}
        live = {point for point, needs in self.feeds if all(at.get(x, ON) == ON for x in needs)}
        # A dead output is an ordinary point, so power can pass it.
        circuit = Circuit(self.circuit.poles, frozenset(live))
        starts = {x: y for x, y in paths_in(self.model).sources.items() if x in live}
        sources = circuit.flood(starts, lambda pole: pole.closed(at))
        return Power(sources, circuit.links(lambda pole: pole.closed(at)))

    def _on(self, ask: Ask, power: Power) -> bool:
        rec, name = ask
        part = rec.parts[name]
        if isinstance(part, Input):
            pin, *others = pins_of(rec, name)
            pairs = [(pin, common) for common in commons_of(rec, name) or others] or [(pin,)]
            return any(self._draws((rec, name, 0), pins, power) for pins in pairs)
        pairs = part.pairs if isinstance(part, Load) else ()
        leads = [tuple(pin.name for pin in pair) for pair in pairs]
        leads = leads or [part.pin_names if len(part.pins) > 1 else pins_of(rec, name)]
        return all(self._draws((rec, name, i), pins, power) for i, pins in enumerate(leads))

    def _draws(self, own: Winding, pins: tuple[str, ...], power: Power) -> bool:
        """Say whether each lead in *pins* that *own* needs has a voltage to another one.

        It needs no spare lead, and none that is joined only to other leads of its own, such
        as T4 and T7 of a motor with nine leads. For one pin with no common, a source is enough.
        """
        model = self.model
        nodes = {model.collected.pin(own[0], pin) for pin in pins} - model.spared.keys()
        ends = {model.point_of.get(node, -1) for node in nodes}
        for end in ends - self.poled - self.fed - {-1}:
            on = {node for node in model.points[end].nodes if model.collected.nodes[node].pin}
            if len(on) > 1 and on <= nodes:
                ends.remove(end)
        at = {end: power.sources.get(end) or self._behind(end, own, power) for end in ends}
        return bool(ends) and (all(at.values()) if len(pins) == 1 else supplied(ends, at) == ends)

    def _behind(self, end: int, own: Winding, power: Power) -> frozenset[Source]:
        """Return the sources behind the other loads that meet *own* at the dead point *end*.

        There are none where a contact can feed the point, unless the loads are in star.
        """
        walk = [end]
        for at in walk:
            walk += power.joins.get(at, set()) - {*walk}
        if end in self.fed and not self._star(walk, own, power):
            return frozenset()
        found: set[Source] = set()
        for at in walk:
            onto = {to for load, to in self.ways.get(at, ()) if load != own}
            found.update(*(power.sources.get(to, ()) for to in onto))
            onto -= self.fed
            walk += (onto | power.joins.get(at, set())) - {*walk}
        return frozenset(found)

    def _star(self, place: Iterable[int], own: Winding, power: Power) -> bool:
        """Say whether *own* is in star at the points *place*, by itself or with separate loads."""
        ways = [way for at in place for way in self.ways.get(at, ())]
        ends = [(load[:2] == own[:2], x) for load, to in ways for x in power.sources.get(to, ())]
        alone = {x for mine, x in ends if mine and x in self.lines}
        # Separate loads on a supply with a neutral can be on a neutral bar that nobody fed.
        apart = {x for _, x in ends if x in self.lines and not self.lines[x]}
        threes = (*combinations(alone, 3), *combinations(apart, 3))
        return any(all(a.across(b) for a, b in combinations(three, 2)) for three in threes)


def mover_of(rec: DeviceRec, name: str) -> Hashable:
    """Return the mover of part *name* of *rec*: contacts, poles, or an output that a test turns on."""
    if isinstance(rec.parts[name], Through):
        return throw_of(rec, name, nc=False)[0]
    return id(rec), "part", name


def _lines(model: Model) -> dict[Source, bool]:
    """Return each source that can be a line of a star, and whether its supply has a neutral.

    It is a rail, or one pin of an output with three lines. It needs no voltage.
    """
    found, neutrals = {}, {rail.supply_names for rail in model.project.rails if rail.neutral}
    for index, sources in paths_in(model).sources.items():
        if all(_is_line(model.collected.nodes[node]) for node in model.points[index].sources):
            found |= {x: not neutrals.isdisjoint(x.supplies or ()) for x in sources}
    return found


def _is_line(node: Node) -> bool:
    parts = node.device.parts.values() if node.device else ()
    three = any(has_lines(part) and node.pin in part.pin_names for part in parts)
    return node.rail is not None or three


def _live(rec: DeviceRec) -> Hashable:
    """Return the mover that is on while *rec* has the power that its outputs need."""
    return id(rec.named_on or rec), "live"


def is_drive(rec: DeviceRec) -> bool:
    """Say whether *rec* is a drive: it takes power, and has one output with three lines."""
    return bool(names(rec, Transform)) and any(map(has_lines, rec.parts.values()))


def _switched(rec: DeviceRec, name: str) -> bool:
    """Say whether part *name* is a source that a program or a drive turns on, so it is off at rest."""
    part = rec.parts[name]
    channel = rec.module and (part.address is not None or "signal" in part.stated)
    return isinstance(part, Output) and (channel or has_lines(part) and is_drive(rec))


def _passes(side: Side) -> bool:
    """Say whether *side* conducts at rest, as a fuse, a resistor or a loop transmitter does."""
    module = (side.rec.named_on or side.rec).module
    passing = not module and (side.closed or side.signals)
    return side.carries or side.part.resists or passing


def _drawn(side: Side) -> frozenset[int]:
    """Return the position in which the page draws *side*, with no power and nobody at the panel."""
    if isinstance(side.part, Contact):
        if side.part.turn:
            return frozenset({side.part.turn.drawn})
        # Only the symbol says that the machine holds a switch at rest, or that an overload trips it.
        symbol, coil = side.rec.symbol_of(side.name), coil_of(side.rec, side.name)
        on = has_handle(side.rec) and not coil and symbol != "overload_contact"
        return ON if on or symbol == "limit_switch_held" else OFF
    return ON if _passes(side) else OFF


def has_handle(rec: DeviceRec) -> bool:
    """Say whether *rec* is a breaker or a disconnect. Its handle is on at rest, with its aux contacts."""
    host = rec.named_on or rec
    breaks = any(isinstance(x, Through) and x.protects == "breaker" for x in host.parts.values())
    return breaks or host.main is not None
