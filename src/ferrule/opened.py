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

currents.py works out the current of a fuse, a breaker and every other pole
with a rating in amps. The rest of this text is about the outputs of a
group, and about the motors on a contactor or an overload.

The walk in capacity.py goes one way, from the load side of a pole.
`current_of()` and `Carried.sums` change its result in two ways:

- They leave out a load that the walk reaches and the part never carries.
- They add the returning loads. A returning load goes off when the part
  opens, and the walk does not reach it. In most drawings, its current
  returns through the part.

A load that the walk reaches stays, also when it has a second path. A load
that the walk does not reach, and that only may return through the part, is
not counted.

The build adds up returning loads only when it is sure that their currents
add up. Otherwise it takes the largest sum:

- Loads that one hot line feeds add up. Loads of two lines do not, because
  their currents partly cancel in a neutral.
- DC loads whose supplies share one minus add up in the minus.
- A load with an end that may be on two sources, by different contacts,
  adds only to the loads on the same points. Another load may never be on
  together with it. The load
  counts nothing when the build can't tell that it is ever on.
- A load on two or more lines and the neutral counts nothing in the
  neutral. An output of a device, such as a center tap, may be a neutral.
- Returning loads never add to the loads that the walk reaches.

Two loads on the two throws of one changeover contact never add up
(`currents.most_at_once()`).
"""

from __future__ import annotations

from collections.abc import Collection, Hashable, Iterable
from dataclasses import dataclass
from typing import Literal

from ferrule.capacity import Current, Reach, carried, current_pins, left_out, reach
from ferrule.model import Model
from ferrule.parts import Through
from ferrule.phasors import Places, potentials
from ferrule.project import DeviceRec, name_order
from ferrule.view import Circuit
from ferrule.volts import LoadVolts, pins_of, spread, voltages

Pole = tuple[DeviceRec, str, int]
"""One pole of a Through part: the device, the part's name, and the pole's place.

The place counts through the part's `poles`, and then through its `nc`.
"""


@dataclass(frozen=True)
class Source:
    """The rails and supply outputs on one point, or on points that a device joins inside.

    They have one potential. `supplies` names the supplies that they belong
    to: the rails of a `Rail.supply()`, or the index of the device whose
    outputs have a stated voltage. It is None when one of them belongs to no
    supply that the build knows, such as an earth rail.

    `kind` is "line" when each of them is an AC line of a `Rail.supply()`,
    and "minus" when each is the minus output of a DC supply. It is None for
    any other source, such as a neutral or the output of a transformer.
    """

    number: int
    supplies: frozenset[tuple[str, ...] | int] | None
    kind: Literal["line", "minus"] | None = None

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

    `fed` holds the loads that the walk feeds, without those in `passed`.
    `back` holds the returning loads of `off`, in tuples of loads whose
    currents surely add up. It leaves out a load when the build can't tell
    how much of its current returns.
    """

    off: tuple[LoadVolts, ...]
    unsure: tuple[LoadVolts, ...]
    dead: tuple[LoadVolts, ...]
    passed: tuple[LoadVolts, ...]
    returns: bool
    fed: tuple[LoadVolts, ...] = ()
    back: tuple[tuple[LoadVolts, ...], ...] = ()

    @property
    def sums(self) -> tuple[tuple[LoadVolts, ...], ...]:
        """The loads to add up: `fed`, and each tuple of `back`. Two of these sums never add up."""
        return (self.fed, *self.back)

    @property
    def plain(self) -> bool:
        """Whether the walk counts exactly the loads that the poles carry, each on its feed."""
        return not (self.returns or self.unsure or self.dead or self.passed)


@dataclass(frozen=True)
class Paths:
    """What `carried_by` and currents.py read of a model that is the same for every part.

    `sources` holds the source on each point that has one. `closed` holds
    the sources that reach each point with every pole closed. `behind` is
    what `_behind` returns. `loads` holds each load that draws through a pin
    of its own, with what `_ends` returns for it. `downstream` is what the
    walk reads. `places` holds the potential of each source in each supply
    that it belongs to.
    """

    sources: dict[int, frozenset[Source]]
    closed: dict[int, frozenset[Source]]
    behind: dict[frozenset[int], set[int]]
    loads: list[tuple[LoadVolts, set[int], set[int]]]
    downstream: Reach
    places: dict[Source, Places]


def by_name(loads: Iterable[LoadVolts]) -> tuple[LoadVolts, ...]:
    """Return each of *loads* once, by name with the numbers in order."""
    once = {id(x): x for x in loads}.values()
    return tuple(sorted(once, key=lambda x: name_order(x.text)))


def poles_of(rec: DeviceRec, names: Iterable[str], nc: bool = False) -> list[Pole]:
    """Return every pole of the parts *names* of *rec*, and with *nc* the poles of their NC side."""
    parts = [(name, part) for name in names if isinstance(part := rec.parts.get(name), Through)]
    return [(rec, n, i) for n, p in parts for i in range(len(p.poles) + nc * len(p.nc))]


def current_of(model: Model, name: str | None, poles: Collection[Pole], seen: set[int]) -> Current:
    """Return the current through *poles*, for the entry *name*, when the walk reaches *seen*.

    It is the largest of `Carried.sums`. The loads of the other sums are
    listed as not counted, and so is each returning load that is in none.
    """
    # currents.py imports the paths from this module.
    from ferrule.currents import most_at_once

    _, unseen = paths_in(model).downstream.fed(seen)
    found = carried_by(model, poles, seen)
    fed = {id(x) for x in found.fed}
    returning = {id(x): x for x in found.off if id(x) not in fed}
    each = []
    for loads in found.sums:
        shares = {x: x.amps if isinstance(x.amps, int | float) else 0.0 for x in loads}
        each.append((loads, carried(name, most_at_once(model, shares, poles), [])))
    loads, most = max(each, key=lambda x: x[1].amps)
    same, counted = {id(x) for x in loads}, {id(x) for x in most.counted}
    whole = carried(name, [*found.fed, *returning.values()], [])
    rest = [x for x in whole.counted if id(x) not in counted]
    left = [left_out(x, "apart" if id(x) in same else "not added") for x in rest]
    unseen = [x for x in unseen if id(x.load) not in returning]
    left = (*whole.left, *left, *unseen)
    return Current(name, most.amps, most.counted, left, returns=loads is not found.fed)


def carried_by(model: Model, poles: Collection[Pole], seen: set[int] | None = None) -> Carried:
    """Return the loads that *poles* carry and may carry, when all of them open together.

    *seen* holds the points that the walk reaches. Without it, the walk
    starts from the load side of each pole.
    """
    col = model.collected
    paths = paths_in(model)
    downstream = paths.downstream
    crossed: set[frozenset[int]] = set()
    starts: set[int] = set()
    may: set[int] = set()
    for rec, name, number in poles:
        part = rec.parts[name]
        assert isinstance(part, Through)
        x, y = (col.pin(rec, pin.name) for pin in (*part.poles, *part.nc)[number])
        crossed.add(frozenset((x, y)))
        a, b = model.point_of.get(x), model.point_of.get(y)
        starts |= load_side(downstream, a, b)
        if a is not None and b is not None:
            may |= paths.behind.get(frozenset((a, b)), set())
    seen = downstream.walk(starts) if seen is None else seen
    reached = {id(x) for p in seen for x in downstream.on.get(p, ())}
    closed, opened = paths.closed, spread(model, paths.sources, crossed)
    off: list[LoadVolts] = []
    unsure: list[LoadVolts] = []
    dead: list[LoadVolts] = []
    passed: list[LoadVolts] = []
    adding: dict[Hashable, list[LoadVolts]] = {}
    returns = False
    near = may | seen
    for load, ends, back in paths.loads:
        # A load that goes off is on a path through one of the poles, so an end of it is in `may`.
        if not ends & near:
            continue
        before = supplied(ends, closed)
        if before - supplied(ends, opened):
            off.append(load)
            fed = id(load) in reached
            returns = returns or not fed or any(closed.get(p) != opened.get(p) for p in back)
            key = None if fed else _adds_to(load, ends, closed, opened)
            if key is not None:
                adding.setdefault(key, []).append(load)
        else:
            (dead if not before else unsure if ends & may else passed).append(load)
    never = {id(x) for x in passed}
    # The order of the declarations must not decide which of two equal sums counts.
    sums = sorted(map(by_name, adding.values()), key=lambda loads: name_order(loads[0].text))
    return Carried(
        by_name(off),
        by_name(unsure),
        by_name(dead),
        by_name(passed),
        returns,
        by_name(x for x, *_ in paths.loads if id(x) in reached and id(x) not in never),
        tuple(sums),
    )


def _adds_to(
    load: LoadVolts,
    ends: set[int],
    closed: dict[int, frozenset[Source]],
    opened: dict[int, frozenset[Source]],
) -> Hashable | None:
    """Return a key that is equal for the returning loads whose currents surely add up.

    Return None when the build can't tell how much of the current of *load*
    returns. *ends* holds the points of the load. *closed* and *opened* hold
    the sources of each point before and after the poles open.
    """
    lost = frozenset(
        s for e in ends for s in closed.get(e, frozenset()) - opened.get(e, frozenset())
    )
    left = frozenset(s for e in ends for s in opened.get(e, ()))
    if lost & left or len(ends) > 2 and len(left) > 1 and not all(s.kind for s in lost):
        return None
    # Each of these loads has one source on each end, so the build takes them as on together.
    if all(len(closed.get(e, ())) < 2 for e in ends):
        if all(s.kind == "minus" for s in lost):
            return lost
        if len(left) < 2:
            return lost, left
        return frozenset(ends)
    # The load is surely on in some state when one end has a source only through the poles,
    # and another end has one past them. Loads on the same points are on together.
    sure = left and any(e in closed and e not in opened for e in ends)
    return frozenset(ends) if sure else None


def paths_in(model: Model) -> Paths:
    """Return the sources of *model* and the paths to them.

    The first call works them out and keeps them on the model.
    """
    if model.paths is None:
        at = _sources(model)
        # A part with no current pin, such as a two-wire switch, draws through no pin of its own.
        loads = [
            (load, *_ends(model, *load.carrier))
            for load in voltages(model).loads
            if load.carrier is not None and current_pins(*load.carrier)
        ]
        model.paths = Paths(
            at, spread(model, at), _behind(model), loads, reach(model), _places(model, at)
        )
    return model.paths


def _places(model: Model, sources: dict[int, frozenset[Source]]) -> dict[Source, Places]:
    """Return the potential of each source in each supply that it belongs to."""
    places = potentials(model)
    found: dict[Source, Places] = {}
    for point, on in sources.items():
        for source in on:
            for node in model.points[point].sources:
                found.setdefault(source, {}).update(places.get(model.joined.get(node, node), {}))
    return found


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
    for a, b, *_ in circuit.edges:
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
        rails = [col.nodes[node].rail for node in nodes]
        kind: Literal["line", "minus"] | None = None
        if all(col.nodes[node].minus for node in nodes):
            kind = "minus"
        elif all(r is not None and not r.neutral and r.voltage and not r.voltage.dc for r in rails):
            kind = "line"
        source = Source(min(points), known if None not in supplies else None, kind)
        found |= dict.fromkeys(points, frozenset({source}))
    return found


def load_side(downstream: Reach, a: int | None, b: int | None) -> set[int]:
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


def supplied(ends: set[int], at: dict[int, frozenset[Source]]) -> set[int]:
    """Return each point in *ends* with a supply to another one, when *at* holds the sources."""
    return {
        a
        for a in ends
        for b in ends - {a}
        if any(x.across(y) for x in at.get(a, ()) for y in at.get(b, ()))
    }
