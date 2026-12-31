"""Find the wires that stay live when the main switch is off.

NFPA 79 reserves colors for them. This module opens the main switches and follows the
wires from each `Rail.supply()`. What a supply still reaches is live, and it has an
outside color. What no supply reaches is dead, and it has its ordinary color. All other
contacts count as closed. The walk goes on through a device: the output of a
transformer, a power supply or a drive is live when its input is.

The drawing says which switch is a main one, with `main=True` on it. The build never
picks one, because two panels with the same wiring can have different main switches.

- The main feed is what comes in on the line side of a main switch, also through a
  transformer. Its wires keep their ordinary color. What comes in on the load side has
  an outside color, such as a generator or a contact that bypasses the switch.
- The wire of a neutral is outside when every load behind it is live.
- With no main switch, only a supply from another panel is outside, with everything
  that it reaches (`ferrule.another_panel`).
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Mapping, Set
from dataclasses import dataclass, field

from ferrule.another_panel import Answers, Supply
from ferrule.between import wires_between
from ferrule.circuit import Circuit, Pole, PoleKey, poles_of, same_pins
from ferrule.model import Model
from ferrule.parts import Contact
from ferrule.project import DeviceRec
from ferrule.volts import hosted, pins_of


@dataclass(frozen=True)
class Outside:
    """The wires that stay live when the main switch is off.

    `wires` has the answer for each wire, by its index in `Model.wires`. It is None
    when the build can't tell. `opened` has the poles of the main switches, and `live`
    has the points that a supply reaches with those poles open.
    """

    wires: Mapping[int, bool | None] = field(default_factory=dict)
    opened: Set[PoleKey] = frozenset()
    live: Set[int] = frozenset()


@dataclass(frozen=True)
class _Load:
    """A part that draws current or reads a signal, with the nodes of its wired pins.

    `lines` are the pins that aren't Return pins. `outputs` are the points of the
    device's outputs that are live as long as this part is.
    """

    rec: DeviceRec
    pins: frozenset[int]
    lines: frozenset[int]
    outputs: frozenset[int]


@dataclass(frozen=True)
class _Walk:
    """Where the supplies still are when the main switches are open.

    `live` has the supplies at each live point, by the point's index. `reached` has the
    rails and the outputs that reach each point, by their nodes, also the dead outputs.
    `grounded` has the points of earth, the neutrals and the grounded outputs. The walk
    doesn't go on from them, because they only take current back.
    """

    model: Model
    loads: tuple[_Load, ...]
    grounded: Set[int]
    reached: Mapping[int, frozenset[int]]
    live: dict[int, set[Supply]] = field(default_factory=dict)

    def at(self, node: int) -> set[Supply]:
        """Return the supplies at *node*, or none when it is grounded or has no wire."""
        point = self.model.point_of.get(node, -1)
        return set() if point in self.grounded else self.live.get(point, set())

    def feeding(self, load: _Load) -> set[Supply]:
        """Return the supplies that keep *load* live. A dead load has none.

        A load on two or more points needs two of them to be live or grounded.
        """
        point_of = self.model.point_of
        points = {point_of[pin] for pin in load.pins}
        back = {p: {p, *(point_of[n] for n in self.reached.get(p, ()))} for p in points}
        fed = [p for p in points if p in self.live or back[p] & self.grounded]
        if len(fed) < min(2, len(points)):
            return set()
        return {supply for pin in load.lines for supply in self.at(pin)}


def outside(model: Model, answers: Answers) -> Outside:
    """Return which wires of *model* stay live when the main switch is off.

    *answers* says which supplies are from another panel. It counts only when the
    drawing has no main switch with a wire.
    """
    main = _main_poles(model)
    poles = main.values()
    if not poles and all(answer is False for answer in answers.values()):
        return Outside()
    opened = same_pins(main)
    walk = _walk(model, opened)
    col, point_of = model.collected, model.point_of

    def answer(supplies: Iterable[Supply]) -> bool | None:
        """Say whether what *supplies* reach is outside, or None when the build can't tell."""
        each = {bool(poles) or answers.get(supply) for supply in supplies}
        return True if True in each else None if None in each else False

    def owner(source: int) -> Supply | int:
        """Return the `Rail.supply()` of *source*, or the id of its device."""
        node = col.nodes[source]
        return id(node.device) if node.rail is None else node.rail.supply_names

    ends = _main_feed(walk, poles)
    on_way = {owner(n) for n in ends}
    # A main switch can open one side of an ungrounded supply, such as X1 of X1 and X2. The other
    # side then takes current back, as a neutral does.
    line_side = {line for line, _ in poles}
    switched = {n for n, to in ends.items() if not to.isdisjoint(line_side)}
    owners, starts = {owner(n) for n in switched}, {point_of[n] for n in switched}
    returns: set[int] = set()
    for n in set[int]().union(*walk.reached.values()):
        rail = col.nodes[n].rail
        two_sides = rail is None or (rail.voltage is not None and not rail.voltage.ac)
        if point_of[n] in walk.grounded or (
            two_sides and owner(n) in owners and point_of[n] not in starts
        ):
            returns.add(n)

    found: dict[int, bool | None] = {}
    # The loads decide about the wires of these returns, below.
    decided = {n for n in returns if owner(n) in on_way}
    for index, wire in enumerate(model.wires):
        nodes = walk.reached.get(wire.point, frozenset()) - decided
        found[index] = answer({s for n in nodes for s in walk.live.get(point_of[n], ())})
    for source in ends.keys() - returns:
        found |= dict.fromkeys(wires_between(model, source, ends[source], opened), False)

    # The loads that are outside, those that can be, and the others. The main switch and the
    # devices on the way to it count as others.
    pins: dict[bool | None, set[int]] = {True: set(), None: set(), False: set()}
    pins[False] |= {pin for pole in poles for pin in pole if pin in point_of}
    for load in walk.loads:
        fed = walk.feeding(load)
        # A load with no line on it says nothing, such as the common of PLC inputs on the neutral.
        on = {point_of[pin] for pin in load.pins}
        if fed or any(returns.isdisjoint(walk.reached.get(point, ())) for point in on):
            pins[id(load.rec) not in on_way and answer(fed)] |= load.pins
    for kind, each in pins.items():
        for source in returns:
            behind = {pin for pin in each if source in walk.reached.get(point_of[pin], ())}
            found |= dict.fromkeys(wires_between(model, source, behind, opened), kind)
    return Outside(found, opened, walk.live.keys())


def _main_poles(model: Model) -> dict[PoleKey, tuple[int, int]]:
    """Return the pins of each pole of the switches that say `main=True`, by their nodes.

    The pin on the line side comes first, because the part class writes it first
    (`Through`). One handle opens every pole of a switch, so the poles are those of all
    its parts. An auxiliary contact is not one of them. Neither is a pole with no wire,
    so a switch that no row uses yet changes no color.
    """
    pin = model.collected.pin
    poles = {
        key: (pin(rec, line.name), pin(rec, load.name))
        for rec in model.project.devices
        if rec.main
        for key in poles_of(rec, rec.parts)
        if not isinstance(key.part, Contact)
        for line, load in (key.pins,)
    }
    return {k: nodes for k, nodes in poles.items() if not model.point_of.keys().isdisjoint(nodes)}


def _main_feed(walk: _Walk, poles: Collection[tuple[int, int]]) -> dict[int, set[int]]:
    """Return the pins that the main feed goes to from each rail or output, by its node.

    They are the pins of a main switch, or of a device on the way to one.
    """
    ends: dict[int, set[int]] = {}
    todo = [line for line, _ in poles]
    for pin in todo:
        reached = walk.reached.get(walk.model.point_of.get(pin, -1), ())
        for source in (n for n in reached if walk.at(n)):
            if source not in ends:
                rec = walk.model.collected.nodes[source].device
                fed = [load.pins for load in walk.loads if load.outputs and load.rec is rec]
                todo += [n for pins in fed for n in pins]
            ends.setdefault(source, set()).add(pin)
    return ends


def _walk(model: Model, opened: Set[PoleKey]) -> _Walk:
    """Follow the supplies of *model* with the poles in *opened* open."""
    earth, loads, circuit = model.collected.earth, _loads(model), Circuit.of(model)

    def closed(pole: Pole) -> bool:
        return pole.key not in opened

    links = circuit.links(closed)
    grounded = {bond.other for bond in model.bonds}
    sources: dict[int, frozenset[int]] = {}
    new: set[tuple[int, Supply]] = set()
    for point in (p for p in model.points if p.sources):
        # Earth feeds nothing.
        sources[point.index] = frozenset(n for n in point.sources if n not in earth)
        rails = [r for n in point.sources if (r := model.collected.nodes[n].rail) is not None]
        if any(rail.is_earth or rail.neutral for rail in rails):
            grounded.add(point.index)
        new |= {(point.index, rail.supply_names) for rail in rails if not rail.is_earth}
    walk = _Walk(model, loads, grounded, circuit.flood(sources, closed))
    while new:
        for point, supply in new:
            walk.live.setdefault(point, set()).add(supply)
        on = {(to, s) for at, s in new if at not in grounded for to in links.get(at, ())}
        on |= {(to, s) for load in loads for to in load.outputs for s in walk.feeding(load)}
        new = {(to, supply) for to, supply in on if supply not in walk.live.get(to, ())}
    return walk


def _loads(model: Model) -> tuple[_Load, ...]:
    """Return each part of *model* that draws current or reads a signal.

    The Supply and Return pins of a device that no part has are one load. A module
    can also take its power through the bus of its host, from the pins of the host.
    """
    col, point_of = model.collected, model.point_of
    outputs: dict[int, set[int]] = {}
    for n, node in enumerate(col.nodes):
        if node.source and node.device is not None and n in point_of:
            outputs.setdefault(id(node.device), set()).add(point_of[n])
    found: list[_Load] = []

    def add(rec: DeviceRec, names: Iterable[str], powers: bool, host: DeviceRec) -> None:
        wired = {name: n for name in names if (n := col.pin(host, name)) in point_of}
        lines = (n for name, n in wired.items() if host.pins[name].function != "Return")
        out = outputs.get(id(rec), ()) if powers else ()
        found.append(_Load(rec, frozenset(wired.values()), frozenset(lines), frozenset(out)))

    for rec in model.project.devices:
        held: set[str] = set()
        for name, part in rec.parts.items():
            if part.role in ("Load", "Transform", "Input", "Reference"):
                pins = pins_of(rec, name)
                held.update(pins)
                supplied = any(pin.function == "Supply" for pin in part.pins)
                add(rec, pins, supplied or part.role in ("Load", "Transform"), rec)
        own = [name for name, pin in rec.pins.items() if pin.function in ("Supply", "Return")]
        add(rec, [name for name in own if name not in held], True, rec)
        for host in filter(None, map(hosted, rec.bus.values())):
            add(rec, host[0].parts[host[1]].pin_names, True, host[0])
    return tuple(load for load in found if load.pins)
