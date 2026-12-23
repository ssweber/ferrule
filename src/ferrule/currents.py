"""Work out the current through one pole of a Through part, or one line of an output.

`pole_current()` serves every pole that a rating in amps covers, such as that
of a fuse or a soft starter. `line_currents()` does the same for the lines of
an output, such as a drive's. Each pole and each line gets two currents. The
*most* current is an upper limit. The *sure* current flows in one state of the
contacts that the build checks, so it is an error over the rating.

Fuses, breakers, the heaters of an overload, disconnects and reactors count
as closed. Poles of a contactor or a soft starter, contacts and outputs may
be open or closed. When closed parts alone would short a supply, those parts
may be open too. So with two supplies on one bus, each behind its own main
breaker, one of the two breakers is open. With two main breakers on one
supply, the build counts both as closed.

The contacts that one coil, lever or button moves change together, also when
they are on blocks that are mounted on the device. Two of them are closed
together only when one position of the mover closes both. The docstring of
movers.py lists what moves each kind of contact, and the kinds whose contacts
count as separate.

The *most* current counts each load behind the pole once, in full. It is
lower for three reasons only:

- No path needs a state of the contacts that is a short. Two lines on one
  place are a short when the build knows a voltage between them. So are two
  AC lines of different supplies, and two outputs of one device. Two DC
  supplies may be in parallel.
- A load counts nothing when its other leads are on its own place, or on the
  source that feeds the pole. It counts nothing either when they have a
  source only in other states of the contacts. A load with one wired lead
  counts, because it returns on a path that the drawing doesn't show, such as
  its frame.
- Loads that are not in phase add up as phasors (phasors.py). A load that
  contacts can put on several lines takes the way that gives the most.

The build finds a state of the contacts for each load alone, so some sums are
too high, and their finding is a warning. The loads on the two throws of one
contact both count, although they are never on together. So do two loads that
need two positions of one selector switch, and two loads that are each on
only while a contact beside the other one is open. A motor that two
contactors can put on one line may count as in phase with a load on two
lines. The sum of the two is then up to 3.6% too high. A starter inside the
delta of a motor counts the motor's nameplate current, and not that of one
winding. That is 73% too high, because the current of a winding is the
nameplate current divided by √3. A motor of 15 A puts 8.7 A through such a
starter, and the build warns when the starter is rated 10 A.

When no source reaches a pole, as with a fuse in a star point, its current
flows through the loads on both sides, so the smaller of the two sums counts.
The build assumes one power factor for all loads. It assumes that no load
draws more than it states, and it finds no direction through another load. A
pole between two rails or supply outputs counts nothing.

The *sure* current is that of loads that need the same contacts closed and
are in phase. The build closes every fuse, and the contacts on a path to the
loads. When the main breakers of two supplies are on one bus, it closes only
that of the supply that feeds the pole. It tries up to 64 sets of contacts
for each load. Nothing may be shorted. No second path may lead from the
source to the loads, not even past an open contact. So a fuse beside another
fuse, or beside a contact, has no sure current.

In a neutral, the loads of another line may take some of the current away.
The build counts them as on, unless a contact, a fuse or a breaker that the
first loads don't need can turn them off.

A contact that the loads don't need counts as open, except in a changeover.
That is a coil, lever or button that closes a wired contact in each of its
positions, such as a relay with an NO and an NC contact. The coil of a timer
has a third position, while the delay runs (movers.py). The build puts each
changeover that the loads don't need in the first position in which the
current still flows and nothing is shorted. When there is no such position,
the current is not sure. The build places the changeovers one after the
other, by device name. It never goes back to one, so a true error can become
a warning.

The build doesn't know that a coil with current moves its own contacts. A
relay whose NC contact feeds its own coil never rests in one position. The
build still gives an error for the loads on that contact.

A load that states no current that the build can use counts nothing.
"""

from __future__ import annotations

import math
from collections import deque
from collections.abc import (
    Callable,
    Collection,
    Hashable,
    Iterable,
    Iterator,
    Mapping,
    Sequence,
    Set,
)
from copy import copy
from dataclasses import dataclass, replace
from functools import cached_property, reduce
from itertools import product
from typing import Literal

from ferrule.movers import throw_of
from ferrule.opened import Pole, Source, by_name, paths_in
from ferrule.parts import Contact, Load, Through
from ferrule.parts import Source as Output
from ferrule.phasors import Share, Sum, Way, angle, direction, largest, most, plain, rank
from ferrule.project import DeviceRec, name_order
from ferrule.resolve import Model
from ferrule.volts import LoadVolts, pins_of, voltages

Doubt = Literal["no supply", "other supply", "unknown angles", "angles", "voltages", "together"]
"""Why a current is unsure.

- "no supply": the build finds no supply across a load.
- "other supply": a load can also get its current another way.
- "unknown angles": the build can't tell the angles between the currents.
- "angles": the loads are not in phase.
- "voltages": the leads of a load may carry different currents.
- "together": the loads may not be on at the same time, or other loads may
  take some of the current away.
"""

Side = tuple[int, frozenset[int]]
"""The number of a mover, and the positions of it that close a pole (movers.py)."""

Sides = frozenset[Side]
"""A state of some movers: each has one of the positions in its set. No mover is in it twice."""

TRIES = 64
"""How many sets of contacts the build tries, at most, to turn on one load."""


@dataclass(frozen=True)
class Carries:
    """What one pole, or one line of an output, may carry.

    `doubt` says why `most` is unsure, and `doubtful` lists the loads that
    make it so. `loads` lists every load whose current may pass here, and
    `idle` each load behind the pole that draws nothing through it. `shared`
    is True for a pole with another pole of its part between the same two
    points. The build can't tell how they share the current. `feeds` holds
    each source that may feed the pole or the line, and `top` is the one that
    gives `most`.

    The build works out `sure` and `doubt` when a check reads them, because
    they take much longer than `most`. A check needs them only when `most` is
    over a limit.
    """

    most: Sum = Sum()
    loads: tuple[LoadVolts, ...] = ()
    idle: tuple[LoadVolts, ...] = ()
    shared: bool = False
    feeds: tuple[_Feed, ...] = ()
    top: _Feed | None = None

    @cached_property
    def sure(self) -> Sum:
        """The largest current that surely flows."""
        return largest([Sum(), *(feed.sure() for feed in self.feeds)])

    @cached_property
    def _why(self) -> tuple[Doubt, tuple[LoadVolts, ...]]:
        return ("together", ()) if self.top is None else self.top.doubt(self.most)

    @property
    def doubt(self) -> Doubt:
        return self._why[0]

    @property
    def doubtful(self) -> tuple[LoadVolts, ...]:
        return self._why[1]


@dataclass(frozen=True, eq=False)
class Link:
    """One pole between two points.

    `closed` is True when it counts as closed, and `trips` when it belongs to
    a fuse or a breaker.
    """

    ends: tuple[int, int]
    side: Side
    closed: bool
    trips: bool


@dataclass(frozen=True, eq=False)
class Taker:
    """A load with the point of each wired lead. Two leads may be on one point.

    `amps` is None when the load states no current that the build can use.
    """

    load: LoadVolts
    amps: float | None
    leads: tuple[int, ...]


def _closed_by(need: Sides, side: Side) -> bool:
    """Say whether the poles of *side* are closed in every position that *need* leaves."""
    mover, spots = side
    return any(x == mover and left <= spots for x, left in need)


def _narrow(need: Sides, side: Side) -> Sides | None:
    """Return *need* with the poles of *side* closed too, or None when no position closes both."""
    mover, spots = side
    for each in need:
        if each[0] == mover:
            left = each[1] & spots
            return need - {each} | {(mover, left)} if left else None
    return need | {side}


def _either(a: Sides, b: Sides) -> Sides:
    """Return what surely holds when *a* or *b* does."""
    if a == b:
        return a
    of = dict(a)
    return Sides((mover, spots | of[mover]) for mover, spots in b if mover in of)


def _known(a: Source, b: Source) -> bool:
    """Say whether the build knows that there is a voltage between *a* and *b*."""
    return bool(a.across(b) and a.supplies and b.supplies)


class Places:
    """The points that are one when some poles are closed, and the sources on them.

    `short` is True when two sources on one place are a short. *apart* holds
    a set for each source. Two sources whose sets share an item are a short
    on one place.
    """

    def __init__(
        self, sources: Mapping[int, Set[Source]], apart: Mapping[Source, Set[Hashable]]
    ) -> None:
        self._sources, self._apart, self.short = sources, apart, False
        # The place of each point before `join()` adds links, and what the links change.
        self._first: Mapping[int, int] = {}
        self._up: dict[int, int] = {}
        self._on: dict[int, Set[Source]] = {}

    def join(self, links: Iterable[Link]) -> Places:
        """Return the places when *links* are closed too."""
        found = copy(self)
        found._up, found._on = dict(self._up), dict(self._on)
        for link in links:
            a, b = map(found.at, link.ends)
            if a != b:
                on = found.on(a)
                found.short |= any(found.bars(b, x) for x in on)
                found._up[a], found._on[b] = b, found.on(b) | on
        return found

    def packed(self, points: Iterable[int]) -> Places:
        """Return the same places of *points*, in a form that `join()` copies quickly."""
        found = Places({**self._sources, **self._on}, self._apart)
        found._first, found.short = {x: self.at(x) for x in points}, self.short
        return found

    def at(self, point: int) -> int:
        """Return the place of *point*, which is one of its points."""
        point = self._first.get(point, point)
        while point in self._up:
            point = self._up[point]
        return point

    def on(self, point: int) -> Set[Source]:
        """Return the sources on the place of *point*."""
        at = self.at(point)
        return self._on.get(at) or self._sources.get(at, frozenset())

    def bars(self, point: int, source: Source | None) -> bool:
        """Say whether *source* on *point* would be a short."""
        if source is None:
            return False
        own = self._apart.get(source, frozenset())
        return any(
            _known(source, x) or x != source and own & self._apart[x] for x in self.on(point)
        )


class Net:
    """The poles, the sources and the loads of a model.

    `lines` holds the sources that are surely no middle of a supply, so the
    currents of two loads never cancel there. `counts` holds the number of
    positions of each mover that surely exist. `changeovers` lists each mover
    that closes a pole in every one of those.
    """

    def __init__(self, model: Model) -> None:
        paths, at, col = paths_in(model), model.point_of, model.collected
        self.sources, self.potentials = paths.sources, paths.places
        each = [(load, *(load.carrier or (load.rec, load.part))) for load, *_ in paths.loads]
        self.takers = [
            Taker(
                x,
                x.amps if isinstance(x.amps, int | float) else None,
                tuple(at[n] for p in pins_of(rec, part) if (n := col.pin(rec, p)) in at),
            )
            for x, rec, part in sorted(each, key=lambda x: name_order(x[0].text))
        ]
        self.takers_at: dict[int, set[Taker]] = {}
        for taker in self.takers:
            for lead in taker.leads:
                self.takers_at.setdefault(lead, set()).add(taker)
        self.lines = {
            source
            for point, on in self.sources.items()
            for source in on
            if source.kind == "minus"
            or all(_is_line(model, x) for x in model.points[point].sources)
        }
        self.links: dict[tuple[int, str, int], Link] = {}
        movers: dict[Hashable, int] = {}
        self.counts: dict[int, int] = {}
        # The first of two paths that a walk finds must not depend on the order of the file.
        for rec in sorted(model.project.devices, key=lambda x: name_order(x.tag)):
            for name, part in rec.parts.items():
                if isinstance(part, Through):
                    for i, pins in enumerate((*part.poles, *part.nc)):
                        a, b = (at.get(col.pin(rec, x.name)) for x in pins)
                        if a is not None and b is not None and a != b:
                            mover, spots, count = throw_of(rec, name, nc=i >= len(part.poles))
                            side = movers.setdefault(mover, len(movers)), spots
                            self.counts[side[0]] = count
                            trips = bool(part.protects)
                            link = Link((a, b), side, trips or _is_closed(rec, name), trips)
                            self.links[id(rec), name, i] = link
        # Two AC lines are a short, whatever their supplies are, and so are two outputs of one
        # device. The build needs to know no voltage for that.
        windings = {id(x.rec) for x in voltages(model).pairs.values() if x.voltage.ac}
        apart: dict[Source, set[int | str]] = {}
        for point, on in self.sources.items():
            devices = {id(x) for n in model.points[point].sources if (x := col.nodes[n].device)}
            for source in on:
                ac = source in self.lines and source.kind != "minus" or devices & windings
                apart.setdefault(source, set()).update(devices, {"AC"} if ac else ())
        self.start = Places(self.sources, apart)
        every = self.start.join(x for x in self.links.values() if x.closed)
        for key, link in self.links.items():
            if any(every.bars(link.ends[0], x) for x in every.on(link.ends[0])):
                self.links[key] = replace(link, closed=False)
        self.next: dict[int, list[tuple[int, Link]]] = {}
        # The open poles of each mover.
        self.open: dict[int, list[Link]] = {}
        for link in self.links.values():
            for a, b in (link.ends, link.ends[::-1]):
                self.next.setdefault(a, []).append((b, link))
            if not link.closed:
                self.open.setdefault(link.side[0], []).append(link)
        self.changeovers = [
            mover
            for mover, links in self.open.items()
            if {*range(self.counts[mover])} <= {spot for x in links for spot in x.side[1]}
        ]
        # The points of each branch with no source in it, and the next point on the way out. A walk
        # to a source can skip such a branch.
        self.out: dict[int, int] = {}
        beside = {at: {x for x, _ in each} for at, each in self.next.items()}
        queue = [x for x, each in beside.items() if len(each) == 1 and x not in self.sources]
        for at in queue:
            if beside[at]:
                (self.out[at],) = beside[at]
                left = beside[self.out[at]]
                left.discard(at)
                if len(left) == 1 and self.out[at] not in self.sources:
                    queue.append(self.out[at])
        closed = self.start.join(x for x in self.links.values() if x.closed)
        self._places = {Sides(): closed.packed(self.next)}

    def places(self, sides: Sides) -> Places:
        """Return the places when the poles of *sides* are closed too."""
        if sides not in self._places:
            self._places[sides] = self._places[Sides()].join(self.closed_by(sides))
        return self._places[sides]

    def closed_by(self, sides: Sides) -> Iterator[Link]:
        """Yield each open pole that *sides* closes."""
        for mover, left in sides:
            yield from (x for x in self.open.get(mover, ()) if left <= x.side[1])

    def has_source(self, point: int) -> bool:
        """Say whether *point* has a source in some state of the contacts."""
        return any(x in self.sources for x, *_ in self.walk([point], Sides()))

    def until(self, points: Collection[int | None]) -> Callable[[int, Places], bool]:
        """Return the *ends* of a walk that stops at *points* and at each source."""
        return lambda x, _: x in points or x in self.sources

    def walk(
        self,
        starts: Iterable[int],
        sides: Sides,
        source: Source | None = None,
        cut: Link | None = None,
        ends: Callable[[int, Places], bool] | None = None,
        banned: Set[Side] = frozenset(),
        goals: Set[int] | None = None,
    ) -> Iterator[tuple[int, Sides | None, Sides]]:
        """Yield each point that a path from *starts* reaches, those past the fewest contacts first.

        *sides* is the state at the start. A path crosses neither *cut* nor a
        pole of *banned*. It ends at the first point for which *ends* is
        True, or else at the first one with a source. A pole that a path
        crosses puts its mover in a position that closes the pole, so the
        path crosses no pole that is open then. No path needs a state that is
        a short, also with *source* on the path. With *goals*, a path goes into
        no branch that has neither a source nor one of these points.

        With each point come the state that one path needs, and what holds
        for every path so far. The walk yields a point again when a later
        path weakens the second state. The first one is None when no single
        path has shown the way.
        """
        found: dict[int, Sides] = {}
        queue: deque[tuple[int, Sides | None, Sides]] = deque((x, sides, sides) for x in starts)
        while queue:
            at, path, need = queue.popleft()
            places = self.places(need)
            if places.short or places.bars(at, source):
                continue
            if at in found:
                need = _either(found[at], need)
                if need == found[at]:
                    continue
            found[at] = need
            yield at, path, need
            if at in self.sources if ends is None else ends(at, self.places(need)):
                continue
            for other, link in self.next.get(at, ()):
                if link is cut or link.side in banned:
                    continue
                if goals is not None and self.out.get(other) == at and other not in goals:
                    continue
                near = link.closed or _closed_by(need, link.side)
                after = need if near else _narrow(need, link.side)
                if after is not None:
                    way = None if path is None else _narrow(path, link.side)
                    (queue.appendleft if near else queue.append)((other, way, after))


def _is_closed(rec: DeviceRec, name: str) -> bool:
    """Return whether the part *name* of *rec* stays closed in normal running.

    The caller handles fuses and breakers. A pole of a device with a load,
    such as a soft starter, is switched.
    """
    return not (
        isinstance(rec.parts[name], Contact)
        or rec.contactor
        or any(isinstance(x, Load) for x in rec.parts.values())
        or any(x.output and name in x.parts for x in rec.groups.values())
        or any(x.kind == "draw" and name in x.parts for x in rec.values)
    )


def _is_line(model: Model, number: int) -> bool:
    """Say whether a source is an AC line of a rail supply, or a pin of an output with three lines."""
    node = model.collected.nodes[number]
    if (rail := node.rail) is not None:
        dc = rail.voltage is not None and rail.voltage.dc
        return bool(rail.supply_names) and not rail.neutral and not dc
    parts = () if node.device is None else node.device.parts.values()
    return any(
        isinstance(x, Output) and len(x.pins) == 3 and node.pin in x.pin_names for x in parts
    )


def _needs(steps: Iterable[tuple[int, Sides | None, Sides]]) -> dict[int, Sides]:
    """Return the points of a walk, nearest first, each with what holds for every path to it."""
    return {at: need for at, _, need in steps}


def _first(
    steps: Iterable[tuple[int, Sides | None, Sides]], ends: Callable[[int], bool]
) -> Sides | None:
    """Return the state that the first path of a walk to a point of *ends* needs, or None."""
    return next((path for at, path, _ in steps if path is not None and ends(at)), None)


@dataclass(eq=False)
class _Feed:
    """A source that feeds the loads behind one pole, or behind one line of an output.

    `starts` holds the far side of the pole, or the points of the line. `near`
    is the other side of the pole. The poles of `sides` are closed while
    current flows. A line has no `pole` and no `near`.
    """

    net: Net
    source: Source
    starts: Sequence[int]
    sides: Sides
    pole: Link | None = None
    near: int | None = None

    @cached_property
    def past(self) -> dict[int, Sides]:
        """The points that a path from `starts` reaches, as `_needs()` returns them."""
        steps = self.net.walk(self.starts, self.sides, self.source, self.pole, self._ends)
        return _needs(steps)

    def _ends(self, point: int, _: Places | None = None) -> bool:
        """Say whether a path past the pole ends at *point*: at `near`, or at a source."""
        return point not in self.starts and (point == self.near or point in self.net.sources)

    @cached_property
    def takers(self) -> dict[Taker, set[frozenset[Source]]]:
        """Each load with a lead behind the pole, and what `_ways()` returns for it."""
        behind = {x for x in self.past if not self._ends(x)}
        here = {x for point in behind for x in self.net.takers_at.get(point, ())}
        return {x: self._ways(x, behind) for x in self.net.takers if x in here}

    def _reach(self, leads: Iterable[int]) -> set[int]:
        """Return the points where a second path to one of *leads*, past the pole, may start."""
        near = [x for x in leads if x in self._beside]
        steps = self.net.walk(near, self.sides, self.source, self.pole, self._ends)
        return {x for x, *_ in steps if self._ends(x)}

    @cached_property
    def _beside(self) -> set[int]:
        """The points that a second path may reach in some state. Most drawings have few of them.

        It saves a walk through every row for each load.
        """
        found = {x for x in (self.near, *self.net.sources) if x is not None and self._ends(x)}
        queue = [*found]
        while queue:
            for other, link in self.net.next.get(queue.pop(), ()):
                if link is not self.pole and other not in found:
                    found.add(other)
                    queue.append(other)
        return found

    def _others(self, taker: Taker) -> set[int]:
        """Return the points where a second path to the leads of *taker* behind the pole may start."""
        return self._reach(x for x in taker.leads if x in self.past)

    def _bypassed(self, taker: Taker) -> bool:
        """Say whether a second path takes some of the current of *taker*.

        An error needs every ampere of it to go through this pole. So the
        current of such a load is never sure, not even when the second path
        has an open contact. For a pole, only a path from the same source
        counts, and it counts at each lead. For a line of an output, a path
        from any source does, at a lead that the line reaches.
        """
        if self.pole is None:
            return bool(self._others(taker))
        ends = self._reach(taker.leads)
        return any(x == self.near or self.source in self.net.sources[x] for x in ends)

    def _surely(self, point: int, places: Places) -> Set[Source]:
        """Return the sources that are surely on *point* while the pole carries current."""
        same = places.at(point) == places.at(self.starts[0]) or self.source in places.on(point)
        return {self.source} if same else places.on(point)

    def _on(self, taker: Taker, sources: Iterable[Source]) -> frozenset[Source]:
        """Return those of *sources* that *taker* can draw current to. One lead draws to the whole supply."""
        if len(taker.leads) == 1:
            sources = {x for on in self.net.sources.values() for x in on if _known(self.source, x)}
        return frozenset(x for x in sources if self.source.across(x))

    def _ways(self, taker: Taker, behind: set[int]) -> set[frozenset[Source]]:
        """Return each set of sources that the other leads can be on while one lead is on this one.

        A set is empty when no other lead has a source. The result is empty
        when the load draws nothing through the pole.
        """
        if len(taker.leads) == 1:
            return {self._on(taker, ())}
        found: set[frozenset[Source]] = set()
        for lead in behind.intersection(taker.leads):
            need = self.past[lead]
            places = self.net.places(need)
            others = {places.at(x): x for x in taker.leads}
            del others[places.at(lead)]
            ways, draws = {frozenset[Source]()}, False
            for other in others.values():
                if (sure := self._surely(other, places)) == {self.source}:
                    continue
                past = _needs(
                    self.net.walk([other], need, ends=lambda x, at: bool(self._surely(x, at)))
                )
                on = {x: self._surely(x, self.net.places(each)) for x, each in past.items()}
                sources = {x for each in on.values() for x in each}
                more = {way | {x} for way in ways for x in self._on(taker, sources)}
                ways = more if more and sure else ways | more
                # A lead draws nothing when contacts join it only to the source itself. It draws
                # nothing either when it has a source only with other contacts closed.
                near = {x for at in on if not on[at] for x in self.net.takers_at.get(at, ())}
                idle = sources <= {self.source} and near == {taker}
                draws |= not (idle and (sources or self.net.has_source(other)))
            found |= ways if draws else set()
        return found

    def _way(self, taker: Taker, on: frozenset[Source]) -> Way | None:
        """Return the direction of the current of *taker* with its other leads on *on*, or None."""
        if not on or len(taker.leads) == 1 and len(on) > 1:
            return None
        places = self.net.potentials
        return direction(places.get(self.source, {}), [places.get(x, {}) for x in on])

    def most(self) -> Sum:
        """Return the largest current, with each load in every direction that it can have."""
        shares = []
        for taker, each in self.takers.items():
            if each and taker.amps is not None:
                ways = {self._way(taker, on) for on in each if on}
                known = frozenset(x for x in ways if x and None not in ways)
                shares.append(Share(taker.load, taker.amps, known))
        return most(shares)

    def _phase(self, taker: Taker, on: frozenset[Source]) -> Hashable:
        """Return a key that is equal for loads whose currents are in phase."""
        if self.source.kind == "minus":
            return "minus"
        if way := self._way(taker, on):
            return way[1], angle(way[0])
        return on if len(taker.leads) > 1 else id(taker)

    def _whole(self, taker: Taker, on: frozenset[Source]) -> bool:
        """Say whether the build knows that *taker* draws all of its amps from this source.

        *on* holds the sources of its other leads. The build can't tell how a
        load on several of them divides its current between its leads, unless
        this source is a line or `_way()` returns a direction.
        """
        line = self.source in self.net.lines and not taker.load.mixed
        several = len(on) > 1 and len(taker.leads) > 1
        return bool(on) and (not several or line or self._way(taker, on) is not None)

    @cached_property
    def _goals(self) -> set[int]:
        """The two sides of the pole, and each point on the way out of the branches that they are in."""
        found = {x for x in (*self.starts, self.near) if x is not None}
        for x in [*found]:
            while (x := self.net.out.get(x, x)) not in found:
                found.add(x)
        return found

    def _closing(self, taker: Taker, banned: Set[Side]) -> tuple[Sides, frozenset[Source]] | None:
        """Return the state that turns *taker* on past few contacts, and its other sources.

        The path goes from the source to the pole, on to the load, and from
        there to another source. It crosses no pole of *banned*. A load with
        three leads is on when two of them have a source.
        """
        net, sides = self.net, Sides()
        if self.pole is not None and self.near is not None:
            own = Sides(x for x in self.sides if x[0] == self.pole.side[0])
            ends = net.until(self.starts)
            steps = net.walk([self.near], own, self.source, self.pole, ends, banned, self._goals)
            front = _first(steps, lambda x: self.source in net.sources.get(x, ()))
            if front is None:
                return None
            sides = front
        ends = net.until([*self.starts, self.near])
        steps = net.walk(taker.leads, sides, self.source, self.pole, ends, banned, self._goals)
        if (behind := _first(steps, lambda x: x in self.starts)) is None:
            return None
        places = net.places(behind)
        away = [x for x in taker.leads if self.source not in places.on(x)]
        steps = net.walk(away, behind, None, self.pole, None, banned, self._goals)
        back = _first(steps, lambda x: bool(self._on(taker, net.sources.get(x, ()))))
        sides = behind if back is None else back
        places = net.places(sides)
        return sides, self._on(taker, {y for x in away for y in places.on(x)})

    def _closings(self, taker: Taker) -> Iterator[tuple[Sides, frozenset[Source]]]:
        """Yield the ways to turn *taker* on, as `_closing()` returns them.

        Each contact of a way that is found is banned in turn, to find the
        ways without it. So the names of the devices decide nothing until the
        build reaches `TRIES`. After that they decide which ways it finds, and
        an error can become a warning. The order of the file decides nothing.
        """
        tries = [frozenset[Side]()]
        for banned in tries:
            if (found := self._closing(taker, banned)) is not None:
                yield found
                # The order is the same in each build, so that `TRIES` keeps the same sets.
                state = sorted(found[0] - self.sides, key=lambda x: x[0])
                contacts = dict.fromkeys(
                    link.side for each in state for link in self.net.closed_by(Sides({each}))
                )
                more = [banned | {x} for x in contacts]
                tries += [x for x in more if x not in tries and len(tries) < TRIES]

    def sure(self) -> Sum:
        """Return the largest current that surely flows."""
        if self.pole is not None and not self.sides:
            # The part of the pole shorts a supply whenever it closes.
            return Sum()
        groups: dict[Hashable, dict[Taker, tuple[Share, Sides]]] = {}
        for taker, ways in self.takers.items():
            if not any(ways) or taker.amps is None or self._bypassed(taker):
                continue
            for sides, on in self._closings(taker):
                if not self._whole(taker, on):
                    continue
                # A contact of a selector switch that closes in two positions is on in each one. No
                # sure current rests on a position that may not exist.
                counts = self.net.counts
                sure = ([(x, frozenset({i})) for i in left if i < counts[x]] for x, left in sides)
                for spots in product(*sure):
                    key = (
                        frozenset(x for x in spots if x[0] in self.net.open),
                        self._phase(taker, on),
                    )
                    share = Share(taker.load, taker.amps)
                    groups.setdefault(key, {})[taker] = share, Sides(spots)
        tries = [*groups.values(), *({x: y} for each in groups.values() for x, y in each.items())]
        sums = [(plain([x for x, _ in each.values()]), each) for each in tries]
        for total, each in sorted(sums, key=lambda x: rank(x[0])):
            needs = Sides().union(*(sides for _, sides in each.values()))
            if self._settles(needs, each.keys(), total.amps):
                return total
        return Sum()

    def _settles(self, needs: Sides, group: Set[Taker], amps: float) -> bool:
        """Say whether `_flows()` is true in *needs*, and with each changeover in a position too."""
        if not self._flows(needs, group, amps):
            return False
        placed = {mover for mover, _ in needs}
        for mover in self.net.changeovers:
            if mover not in placed:
                spots = range(self.net.counts[mover])
                tries = (needs | {(mover, frozenset({i}))} for i in spots)
                found = next((x for x in tries if self._flows(x, group, amps)), None)
                if found is None:
                    return False
                needs = found
        return True

    def _flows(self, needs: Sides, group: Set[Taker], amps: float) -> bool:
        """Say whether the pole carries the *amps* of *group* or more in the state *needs*.

        Every fuse is closed too, except the main breaker of another supply
        when the two breakers would short the supplies. A load that is not in
        the group may be off when it has a fuse or a breaker that the group
        doesn't need.
        """
        net, start = self.net, self.starts[0]
        # A fuse that shorts a supply counts as open elsewhere, but no error rests on that.
        trips = [x for x in net.links.values() if x.trips and not x.closed]
        trips = [x for x in trips if not any(map(self._foreign, x.ends))]
        if net.places(needs).short or net.places(needs).join(trips).bars(start, self.source):
            return False
        closed = [x for x in net.links.values() if x is not self.pole]
        closed = [x for x in closed if x.closed or _closed_by(needs, x.side)]
        rest = net.start.join(closed)
        few = net.start.join(x for x in closed if not x.trips or _closed_by(needs, x.side))
        far = rest.at(start)
        if self.near is not None and (
            self.source not in rest.on(self.near) or rest.on(far) or rest.at(self.near) == far
        ):
            return False
        phases, ways = set(), []
        # A changeover can put another lead of a load of the group on a source, so check each again.
        own = {taker: self._gets(taker, rest) - {self.source} for taker in group}
        if not all(self._whole(x, on) for x, on in own.items()):
            return False
        if len({self._phase(x, on) for x, on in own.items()}) > 1:
            return False
        for taker in self.net.takers:
            sources = self._gets(taker, rest)
            on = sources - {self.source}
            # A second lead on the source, past the pole, takes an unknown part of the current.
            divided = self.source in sources
            if not on or not self._gets(taker, few) - {self.source}:
                continue
            if taker.amps is not None:
                phases.add(self._phase(taker, on))
                way = None if divided else self._way(taker, on)
                ways.append((taker.amps, way or (complex("nan"), None)))
        one = len({supply for _, (_, supply) in ways}) == 1
        total = abs(sum(x * way for x, (way, _) in ways))
        return len(phases) == 1 or self.source in self.net.lines or one and total > amps - 1e-6

    def _foreign(self, point: int) -> bool:
        """Say whether a source of another supply is on *point* with only closed poles between."""
        on = self.net.places(Sides()).on(point)
        return any(x != self.source and not x.across(self.source) for x in on)

    def _gets(self, taker: Taker, rest: Places) -> frozenset[Source]:
        """Return the sources that *taker* is on past the pole, when *rest* are the places.

        There are none when it has no lead behind the pole.
        """
        far, line = rest.at(self.starts[0]), self.pole is None
        away = [x for x in taker.leads if rest.at(x) != far]
        away = [x for x in away if self.source not in rest.on(x)] if line else away
        if len(away) == len(taker.leads):
            return frozenset()
        sources = {y for x in away for y in rest.on(x)}
        return self._on(taker, sources) | sources & {self.source}

    def doubt(self, total: Sum) -> tuple[Doubt, tuple[LoadVolts, ...]]:
        """Return why *total* is unsure, and the loads that make it so."""
        on = {x: ways for x, ways in self.takers.items() if any(x.load is y for y in total.loads)}
        if lost := [x.load for x, ways in on.items() if not any(ways)]:
            return "no supply", by_name(lost)
        if other := [x.load for x in on if self._others(x)]:
            return "other supply", by_name(other)
        if total.angles == "known":
            return "angles", total.loads
        if total.angles == "unknown":
            # A current on DC has no angle, and the sum is the plain one there too. A supply with a
            # minus output is DC, also when it states no voltage.
            volts = [x.voltage for load in total.loads for x in load.each]
            ends = {self.source, *(x for ways in on.values() for way in ways for x in way)}
            dc = any(x.kind == "minus" for x in ends) or bool(volts) and all(x.dc for x in volts)
            return "together" if dc else "unknown angles", total.loads
        many = any(len(way) > 1 for ways in on.values() for way in ways)
        line = self.source in self.net.lines and not any(x.mixed for x in total.loads)
        return "voltages" if len(on) == 1 and many and not line else "together", total.loads


def pole_current(model: Model, pole: Pole) -> Carries:
    """Return what *pole* may carry."""
    rec, name, number = pole
    net = net_in(model)
    link = net.links.get((id(rec), name, number))
    if link is None:
        return Carries()
    own = Sides() if net.places(Sides({link.side})).short else Sides({link.side})
    feeds, sides = [], []
    # A feed with no source, for a pole such as a fuse in a star point.
    nothing = Source(-1, frozenset())
    for near, far in (link.ends, link.ends[::-1]):
        if far in net.sources:
            continue
        ends = net.until([far])
        reached = _needs(net.walk([near], own, None, link, ends))
        for source in sorted(
            {x for at in reached for x in net.sources.get(at, ())}, key=lambda x: x.number
        ):
            front = _needs(net.walk([near], own, source, link, ends))
            if each := [need for x, need in front.items() if source in net.sources.get(x, ())]:
                feeds.append(_Feed(net, source, [far], reduce(_either, each), link, near))
        sides.append(_Feed(net, nothing, [far], own, link, near))
    same = [x for key, x in net.links.items() if key[:2] == (id(rec), name)]
    shared = sum({*x.ends} == {*link.ends} for x in same) > 1
    if feeds or len(sides) < 2:
        return replace(_carries(feeds), shared=shared)
    least = min((_carries([x]) for x in sides), key=lambda x: x.most.amps or math.inf)
    # No source reaches the pole, so no current is sure.
    return replace(least, feeds=())


def line_currents(model: Model, rec: DeviceRec, name: str) -> Iterator[Carries]:
    """Yield what each line of the output *name* may supply.

    It leaves out a line that shares a point with another output pin or with
    a rail.
    """
    net = net_in(model)
    pins = [model.collected.pin(rec, pin) for pin in rec.parts[name].pin_names]
    own = {model.joined.get(n, n) for n in pins}
    lines = {x for n in pins if n in model.point_of for x in net.sources.get(model.point_of[n], ())}
    for line in sorted(lines, key=lambda x: x.number):
        points = [p for p, on in net.sources.items() if line in on]
        nodes = {model.joined.get(n, n) for p in points for n in model.points[p].sources}
        if len(nodes) == 1 and nodes <= own:
            yield _carries([_Feed(net, line, points, Sides())])


def _carries(feeds: Sequence[_Feed]) -> Carries:
    """Return the currents of a pole or a line that each of *feeds* may feed."""
    best, top = Sum(), None
    loads, idle = [], []
    for feed in feeds:
        loads += [x.load for x, ways in feed.takers.items() if ways]
        idle += [x.load for x, ways in feed.takers.items() if not ways]
        total = feed.most()
        if rank(total) < rank(best):
            best, top = total, feed
    idle = [x for x in idle if all(x is not y for y in loads)]
    return Carries(best, by_name(loads), by_name(idle), False, tuple(feeds), top)


def net_in(model: Model) -> Net:
    """Return the net of *model*. The first call works it out and keeps it on the model."""
    if model.net is None:
        model.net = Net(model)
    return model.net
