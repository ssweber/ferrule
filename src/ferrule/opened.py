"""Find the loads that a part carries, and those that it may carry.

Every other pole and contact in the drawing counts as closed, as in
volts.py. No test here needs a direction.

A part carries each load that goes off when its poles open. Two pins of a
load have a supply when they reach two different sources, unless the build
knows that there is no voltage between the two (`Source.across`). A voltage
that the build can't tell counts as a voltage, so the test needs no
`volts=`. A load goes off when one of its pins loses its supply, so a
three-phase load goes off with one line. It goes off in the same way when
it loses its feed and when it loses its return.

A part may carry a load that stays on. A pole of the part is then on a path
from a pin of the load to a source, and the load has a second path. The
path ends at the first source that it meets, and visits no point twice. It
may need two contacts closed that never close together, such as those of a
reversing starter, because the build does not know which ones do.

The totals come from the walk in capacity.py, which goes one way, from the
load side of a pole. They hold for a part only when the walk reaches
exactly the loads that the part carries.

Only the notes on parts with no rating read this module
(checks/unrated.py). The checks of a stated rating do not.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable
from dataclasses import dataclass

from ferrule.capacity import Reach, current_pins, reach
from ferrule.parts import Through
from ferrule.project import DeviceRec, name_order
from ferrule.resolve import Model
from ferrule.view import Circuit
from ferrule.volts import LoadVolts, pins_of, spread, voltages

Pole = tuple[DeviceRec, str, int]
"""One pole of a Through part: the device, the part's name, and the pole's place in `poles`."""


@dataclass(frozen=True)
class Source:
    """The rails and supply outputs on one point, or on points that a device joins inside.

    They have one potential. `supplies` names the supplies that they belong
    to: the rails of a `Rail.supply()`, or the index of the device whose
    outputs have a stated voltage. It is None when one of them belongs to no
    supply that the build knows, such as an earth rail.
    """

    number: int
    supplies: frozenset[tuple[str, ...] | int] | None

    def across(self, other: Source) -> bool:
        """Say whether there may be a voltage between this source and *other*.

        There is none within one source, and none between two that share no
        supply.
        """
        if self.number == other.number:
            return False
        if self.supplies is None or other.supplies is None:
            return True
        return bool(self.supplies & other.supplies)


@dataclass(frozen=True)
class Carried:
    """The loads that some poles carry together, each tuple by name.

    `off` holds the loads that go off when the poles open. `unsure` holds
    the loads that the poles may carry and that keep a supply. `dead` holds
    the loads that the poles may carry, or that the walk reaches, and that
    have no supply with every pole closed. `passed` holds the loads that
    the walk reaches and the poles never carry. `returns` is True when
    current can return through the poles: a load that goes off loses its
    return, or the walk from the poles does not feed it.
    """

    off: tuple[LoadVolts, ...]
    unsure: tuple[LoadVolts, ...]
    dead: tuple[LoadVolts, ...]
    passed: tuple[LoadVolts, ...]
    returns: bool

    @property
    def plain(self) -> bool:
        """Whether the walk counts exactly the loads that the poles carry, each on its feed."""
        return not (self.returns or self.unsure or self.dead or self.passed)


@dataclass(frozen=True)
class Paths:
    """What `carried_by` reads of a model that is the same for every part.

    `sources` holds the source on each point that has one. `closed` holds
    the sources that reach each point with every pole closed. `behind` is
    what `_behind` returns.
    """

    sources: dict[int, frozenset[Source]]
    closed: dict[int, frozenset[Source]]
    behind: dict[frozenset[int], set[int]]


def by_name(loads: Iterable[LoadVolts]) -> tuple[LoadVolts, ...]:
    """Return each of *loads* once, by name with the numbers in order."""
    once = {id(x): x for x in loads}.values()
    return tuple(sorted(once, key=lambda x: name_order(x.text)))


def poles_of(rec: DeviceRec, names: Iterable[str]) -> list[Pole]:
    """Return every pole of the parts *names* of *rec*."""
    parts = [(name, rec.parts.get(name)) for name in names]
    return [(rec, n, i) for n, p in parts if isinstance(p, Through) for i in range(len(p.poles))]


def carried_by(model: Model, poles: Collection[Pole]) -> Carried:
    """Return the loads that *poles* carry and may carry, when all of them open together."""
    col = model.collected
    downstream = reach(model)
    crossed: set[frozenset[int]] = set()
    starts: set[int] = set()
    paths = _paths(model)
    may: set[int] = set()
    for rec, name, number in poles:
        part = rec.parts[name]
        assert isinstance(part, Through)
        x, y = (col.pin(rec, pin.name) for pin in part.poles[number])
        crossed.add(frozenset((x, y)))
        a, b = model.point_of.get(x), model.point_of.get(y)
        starts |= _load_side(downstream, a, b)
        if a is not None and b is not None:
            may |= paths.behind.get(frozenset((a, b)), set())
    seen = downstream.walk(starts)
    worked = voltages(model)
    closed, opened = paths.closed, spread(model, paths.sources, crossed)
    off: list[LoadVolts] = []
    unsure: list[LoadVolts] = []
    dead: list[LoadVolts] = []
    passed: list[LoadVolts] = []
    returns = False
    for load in worked.loads:
        # A part with no current pin, such as a two-wire switch, draws through no pin of its own.
        if load.carrier is None or not current_pins(*load.carrier):
            continue
        ends, back = _ends(model, *load.carrier)
        before = _supplied(ends, closed)
        if before - _supplied(ends, opened):
            off.append(load)
            fed = any(load is x for p in seen for x in downstream.on.get(p, ()))
            returns = returns or not fed or any(closed.get(p) != opened.get(p) for p in back)
        elif ends & (may | seen):
            (dead if not before else unsure if ends & may else passed).append(load)
    return Carried(by_name(off), by_name(unsure), by_name(dead), by_name(passed), returns)


def _paths(model: Model) -> Paths:
    """Return the sources of *model* and the paths to them.

    The first call works them out and keeps them on the model.
    """
    if model.paths is None:
        at = _sources(model)
        model.paths = Paths(at, spread(model, at), _behind(model))
    return model.paths


def _behind(model: Model) -> dict[frozenset[int], set[int]]:
    """Return the points that each pole may carry current to or from, by the two points of the pole.

    The pole is on a path from each of them to a source. The path ends at
    the first source that it meets, and visits no point twice.

    All sources count as one point, and a depth-first search starts there.
    It splits the drawing into blocks: two poles are in one block when a
    loop that visits no point twice goes through both. A path from a point
    to the sources can use every pole of each block that it has to cross,
    and no other pole. So the points of a pole are those that the search
    finds below the top of its block.
    """
    circuit = Circuit.of(model)
    top = -1
    links: dict[int, set[int]] = {top: set()}
    edges: dict[frozenset[int], tuple[int, int]] = {}
    for a, b, _ in circuit.edges:
        x, y = (top if p in circuit.sources else p for p in (a, b))
        if x != y:
            edges[frozenset((a, b))] = (x, y)
            links.setdefault(x, set()).add(y)
            links.setdefault(y, set()).add(x)
    # The points in the order that the search finds them, with each one's place in it.
    order = [top]
    place = {top: 0}
    # The earliest place that a pole leads to from the points below each one.
    low = {top: 0}
    above = {top: top}
    end: dict[int, int] = {}
    stack = [(top, iter(links[top]))]
    while stack:
        at, rest = stack[-1]
        for nxt in rest:
            if nxt not in place:
                place[nxt] = low[nxt] = len(order)
                order.append(nxt)
                above[nxt] = at
                stack.append((nxt, iter(links[nxt])))
                break
            low[at] = min(low[at], place[nxt])
        else:
            stack.pop()
            end[at] = len(order)
            low[above[at]] = min(low[above[at]], low[at])
    # The first point of the block of the pole that leads to each point from above.
    first: dict[int, int] = {}
    for at in order[1:]:
        first[at] = at if low[at] == place[above[at]] else first[above[at]]
    found: dict[frozenset[int], set[int]] = {}
    for pole, ends in edges.items():
        if ends[0] in place:
            head = first[max(ends, key=place.__getitem__)]
            found[pole] = set(order[place[head] : end[head]])
    return found


def _sources(model: Model) -> dict[int, frozenset[Source]]:
    """Return the source on each point that has one, by the point's index."""
    col = model.collected
    devices = {id(rec): index for index, rec in enumerate(model.project.devices)}
    outputs = {
        model.joined.get(node, node): devices[id(pair.rec)]
        for pair in voltages(model).pairs.values()
        for name in pair.parts
        for node in (col.pin(pair.rec, pin) for pin in pair.rec.parts[name].pin_names)
    }
    # Each source pin that a device joins to another puts their points in one group.
    groups: list[tuple[set[int], set[int]]] = []
    for point in model.points:
        if not point.sources:
            continue
        points, nodes = {point.index}, {model.joined.get(n, n) for n in point.sources}
        for group in [g for g in groups if g[1] & nodes]:
            groups.remove(group)
            points |= group[0]
            nodes |= group[1]
        groups.append((points, nodes))
    found: dict[int, frozenset[Source]] = {}
    for points, nodes in groups:
        supplies: set[tuple[str, ...] | int | None] = set()
        for node in nodes:
            rail = col.nodes[node].rail
            supplies.add(outputs.get(node) if rail is None else rail.supply_names or None)
        known = frozenset(x for x in supplies if x is not None)
        source = Source(min(points), known if None not in supplies else None)
        found |= dict.fromkeys(points, frozenset({source}))
    return found


def _load_side(downstream: Reach, a: int | None, b: int | None) -> set[int]:
    """Return the point on the load side of a pole between *a* and *b*, the side where a row leaves it."""
    if a is None or b is None:
        return set()
    if b in downstream.flow.after.get(a, ()):
        return {b}
    return {a} if a in downstream.flow.after.get(b, ()) else set()


def _ends(model: Model, rec: DeviceRec, part: str) -> tuple[set[int], set[int]]:
    """Return the points that *part* of *rec* is on, and those of its Return pins."""
    ends: set[int] = set()
    back: set[int] = set()
    for pin in pins_of(rec, part):
        point = model.point_of.get(model.collected.pin(rec, pin))
        if point is not None:
            ends.add(point)
            if rec.pins[pin].function == "Return":
                back.add(point)
    return ends, back


def _supplied(ends: set[int], at: dict[int, frozenset[Source]]) -> set[int]:
    """Return each point in *ends* with a supply to another one, when *at* holds the sources."""
    return {
        a
        for a in ends
        for b in ends - {a}
        if any(x.across(y) for x in at.get(a, ()) for y in at.get(b, ()))
    }
