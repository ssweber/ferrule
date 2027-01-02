"""Work out the current through one pole of a Through part, or one line of an output.

`pole_current()` serves every pole that a rating in amps covers, such as that
of a fuse or a soft starter. `line_currents()` does the same for the lines of
an output, such as a drive's. Each pole and each line gets two currents. The
*most* current is an upper limit. The *sure* current flows in one state of the
contacts that the build checks, so it is an error over the rating. When only
the *most* current is over the rating, the finding is a warning. So no
overload in any state of the contacts goes without a finding. An error needs a
sure overload. A warning may stand where an error would be right.

Fuses, breakers, the heaters of an overload, disconnects, and parts that only
pass current, such as reactors, count as closed (`feeders.Side.closed`). Poles
of a contactor or a soft starter, contacts and outputs may be open or closed.
When closed parts alone would short a supply, those parts may be open too. So
with two supplies on one bus, each behind its own main breaker, one of the two
breakers is open. With two main breakers on one supply, the build counts both
as closed.

The contacts that one coil, lever or button moves change together, also when
they are on blocks that are mounted on the device. Two of them are closed
together only when one position of the mover closes both. The docstring of
movers.py lists what moves each kind of contact, and the kinds whose contacts
count as separate.

The *most* current counts each load behind the pole once, in full. It is
lower for four reasons only:

- No path needs a state of the contacts that is a short. Two lines on one
  place are a short when the build knows a voltage between them. So are two
  AC lines of different supplies, and two outputs of one device. Two DC
  supplies may be in parallel. The star and the delta contactor of a motor
  together are a short, also when either of two contactors can feed the bus
  ahead of them (`Net.can()`).
- A load counts nothing when its other leads are on its own place, or on the
  source that feeds the pole. It counts nothing either when they have a
  source only in other states of the contacts. A load with one wired lead
  counts, because it returns on a path that the drawing doesn't show, such as
  its frame.
- Loads that are not in phase add up as phasors (phasors.py). A load that
  contacts can put on several lines takes the way that gives the most.
- Loads that need two positions of one mover never add up. The sum is the
  largest that one position gives (`positions()`).

Some sums are still too high, and their finding is a warning. Two loads both
count when only the contacts of two devices together keep them apart, such as
a lamp behind K1 or K2 and a lamp behind the NC contacts of both. The build
puts loads in one group when a mover can keep them apart, and adds up each
group by itself (`positions()`). When the movers of a group have more than
`POSITIONS` positions, all loads of the group count. In a group whose loads are
all in phase, only the position with the most amps counts. When the other groups
together have more than `POSITIONS` positions, all loads count. Seven relays
that each switch between two loads out of phase with each other are enough, and
so are four selectors with three positions.
A motor that two contactors can put on one line may count as in phase with a
load on two lines. The sum of the two is then up to 3.6% too high.

The draw of a motor is the current of a line. In delta, two windings share
each line, so a winding carries 1/√3 of it. A pole that feeds one winding
counts that current, and a pole that feeds two counts the whole draw, once.
The build does this only when two things hold:

- The part class pairs the two ends of each of the three windings (`Load`).
- Some state of the contacts puts the windings in delta (`Net.in_delta()`).

In any other case, such as a star or a delta with a wrong phase, a pole
counts the whole draw. A star at the start draws less than the delta, so
the current of the delta is the upper limit there too. The current of a
winding is 30° off that of the line, so it adds up with the other loads as a
phasor. The build adds it in full when contacts can put the other end of the
winding on two lines at the same time.

The poles of the star contactor are the exception. They carry current only in
star, so each one counts a third of the motor's current (`STAR`).

When no source reaches a pole, as with a fuse in a star point, its current
flows through the loads on both sides, so the smaller of the two sums counts.
The build assumes one power factor for all loads. It assumes that no load
draws more than it states, and it finds no direction through another load. A
pole between two rails or supply outputs counts nothing.

The *sure* current is that of loads that need the same contacts closed and
are in phase. The build closes every fuse, and the contacts on a path to the
loads. When the main breakers of two supplies are on one bus, it closes only
that of the supply that feeds the pole. It tries up to 64 sets of contacts
for each load. Nothing may be shorted. No second path may lead to the loads
from the source, or on DC from another supply, not even past an open contact.
So a fuse beside another fuse, or beside a contact, has no sure current. A
path that can't close while the pole feeds the load is no second path. So the
fuse on one side of a changeover contact has a sure current. It has none when
the contact leads past the fuse to one lead of a load with three or more,
while the fuse feeds another lead. The build knows only the contacts that every way back
from the load needs. When a contact moves the way back to another supply, a
true error can become a warning.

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

Contactors, relays and switches that hang together around a pole are its
block. The build tries each state of a block, and it drops the states that
short a supply (`Block`). It tries none in a block with more than `STATES`
states, which is more than 14 contactors. A contactor on a branch that ends
at its motor doesn't count, because it can short nothing.

Past that limit, the build drops a path only when the contacts that all
paths to a point need are a short (`Net.walk()`). It counts the whole motor
for a winding in delta and for a star contactor. So the current can be too
high, and the limit makes none too low. No current of a motor that may be in
delta is sure there.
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
from dataclasses import dataclass, field, replace
from functools import cached_property, reduce
from itertools import chain, combinations, permutations, product
from operator import and_, or_
from typing import Literal

from ferrule.circuit import Circuit, PoleKey
from ferrule.model import Model
from ferrule.movers import throw_of
from ferrule.opened import Source, by_name, paths_in
from ferrule.parts import Load
from ferrule.parts import Source as Output
from ferrule.phasors import Share, Sum, Way, angle, direction, largest, most, plain, rank
from ferrule.project import DeviceRec, name_order
from ferrule.volts import LoadVolts, pins_of, voltages

Doubt = Literal[
    "no supply", "other supply", "unknown angles", "angles", "voltages", "together", "contacts"
]
"""Why a current is unsure.

- "no supply": the build finds no supply across a load.
- "other supply": a load can also get its current another way.
- "unknown angles": the build can't tell the angles between the currents.
- "angles": the loads are not in phase.
- "voltages": the leads of a load may carry different currents.
- "together": the loads may not be on at the same time, or other loads may
  take some of the current away.
- "contacts": a motor may be in delta, and the block around it has more than
  `STATES` states, so the build counts the whole motor.
"""

Throw = tuple[int, frozenset[int]]
"""The number of a mover, and the positions of it that close a pole (`movers.throw_of()`)."""

Throws = frozenset[Throw]
"""A state of some movers: each has one of the positions in its set. No mover is in it twice."""

WINDING = 1 / math.sqrt(3)
"""The current of a winding in delta, as a share of the current of a line.

The overload in the delta circuit is set to "motor rated current In x 0.58":
ABB Control, catalog 1SBC009500R1002, page 2/9.
"""

STAR = 1 / 3
"""The current of the star contactor of a star-delta starter, as a share of the motor's current.

It is the current of a start in star against that of a start in delta: "current
inrush is reduced to a third of direct starting current". The same page calls
star-delta starting "ideal for machines with no-load starting and little
inertia". The source is the catalog 1SBC009500R1002 of ABB Control, page 1/5.
The table on page 2/9 lists the star contactors A 9, A 12 and A 26 for motors
of 22 A, 30 A and 50 A.
"""

TRIES = 64
"""How many sets of contacts the build tries, at most, to turn on one load."""

STATES = 2**14
"""How many states of one block the build tries, at most (`Net.block()`).

That is 14 contactors, or 8 relays that each have an NO and an NC contact in
the block. The time doubles with each contactor more. A star-delta starter
counts two of them, the star and the delta contactor.
"""

POSITIONS = 2**6
"""The most positions of the contacts that the build tries, for one group of loads and for all groups together.

The time doubles with each relay of a group (`positions()`), and with each relay that switches
between two loads out of phase (`_Feed.most()`).
"""

OPEN = -1
"""The position of a mover in which all its poles in a block are open."""

Path = tuple[frozenset[int], int, "Link | None"]
"""The points where a path may start, the point where it ends, and a pole that it may not cross."""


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

    def apart(self, load: LoadVolts) -> bool:
        """Say whether *load* is never on together with all the loads of `most`, by the contacts."""
        feeds = [] if self.top is None else [self.top]
        groups = positions([load, *self.most.loads], feeds)
        # Only the contacts of its own group can keep *load* apart. In `groups`, *load* has index 0.
        own = next(x for x in groups if 0 in chain(*x))
        return not any(len(on) == len({*chain(*own)}) for on in own)

    @cached_property
    def alone(self) -> tuple[LoadVolts, ...]:
        """The loads of `loads` that have no second path to a supply while the pole carries current.

        The contacts of a second path may never close together with those
        that the pole needs. It is then no path, such as the one through the
        star contactor of a motor that runs in delta.
        """
        each = [(feed, x) for feed in self.feeds for x, ways in feed.takers.items() if ways]
        beside = {
            id(x.load)
            for feed, x in each
            if (x.whole or x) in feed.net.unsettled or feed._others(x)
        }
        return by_name(x.load for _, x in each if id(x.load) not in beside)


@dataclass(frozen=True, eq=False)
class Link:
    """One pole between two points.

    `closed` is True when it counts as closed, and `trips` when it belongs to
    a fuse or a breaker.
    """

    ends: tuple[int, int]
    throw: Throw
    closed: bool
    trips: bool


@dataclass(frozen=True, eq=False)
class Taker:
    """A load with the point of each wired lead. Two leads may be on one point.

    `amps` is None when the load states no current that the build can use.
    One winding of a motor in delta is a load of its own with two leads, and
    `whole` is then the motor.
    """

    load: LoadVolts
    amps: float | None
    leads: tuple[int, ...]
    whole: Taker | None = None


def _closed_by(need: Throws, throw: Throw) -> bool:
    """Say whether the poles of *throw* are closed in every position that *need* leaves."""
    mover, spots = throw
    return any(x == mover and left <= spots for x, left in need)


def narrow(need: Throws, throw: Throw) -> Throws | None:
    """Return *need* with the poles of *throw* closed too, or None when no position closes both."""
    mover, spots = throw
    for each in need:
        if each[0] == mover:
            left = each[1] & spots
            return need - {each} | {(mover, left)} if left else None
    return need | {throw}


def either(a: Throws, b: Throws) -> Throws:
    """Return what surely holds when *a* or *b* does."""
    if a == b:
        return a
    of = dict(a)
    return Throws((mover, spots | of[mover]) for mover, spots in b if mover in of)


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
        return source is not None and any(self.short_with(source, x) for x in self.on(point))

    def short_with(self, a: Source, b: Source) -> bool:
        """Say whether *a* and *b* on one place are a short."""
        return _known(a, b) or a != b and bool(self._apart.get(a, frozenset()) & self._apart[b])

    def one_supply(self, a: Source, b: Source) -> bool:
        """Say whether *a* and *b* are a short, and two sides of one supply or of one device."""
        return _known(a, b) or a != b and bool(self._apart[a] & self._apart[b] - {"AC"})


class Block:
    """Some poles of a net, and every state of their movers that shorts nothing.

    A state gives each mover one of the positions that close a pole, or none
    of them, and then all poles of the mover are open. An int holds a set of
    states, one bit for each state. So one `&` keeps the states of a set in
    which a pole is closed, for all of them at once.
    """

    def __init__(
        self, net: Net, links: Collection[Link], spots: Mapping[int, Set[int]], size: int
    ) -> None:
        self._net = net
        every, step = (1 << size) - 1, 1
        # The states in which each mover is in each of its positions.
        self._in: dict[int, dict[int, int]] = {}
        for mover, each in spots.items():
            turn = step * (len(each) + 1)
            first = every // ((1 << turn) - 1) * ((1 << step) - 1)
            self._in[mover] = {spot: first << i * step for i, spot in enumerate((OPEN, *each))}
            step = turn
        self._states = every
        self._closed = {x: every if x.closed else self._closing(x.throw) for x in links}
        self._found: dict[tuple[frozenset[int], Link | None], Mapping[int, int]] = {}
        ends = {at for x in links for at in x.ends if at in net.sources}
        for source, on in net.points_on.items():
            if not ends.isdisjoint(on):
                reached = self._spread(on, None, through=True)
                for at in ends - on:
                    if any(net.start.short_with(source, x) for x in net.sources[at]):
                        every &= ~reached.get(at, 0)
        self._states = every

    def _closing(self, throw: Throw) -> int:
        """Return the states in which the mover of *throw* is in one of its positions."""
        mover, spots = throw
        if (each := self._in.get(mover)) is None:
            return self._states
        # In a position that closes no pole of the block, the poles of the mover here are open.
        return reduce(or_, (each.get(x, each[OPEN]) for x in spots))

    def closing(self, state: Throws) -> int:
        """Return the states of the block that agree with *state*."""
        return reduce(and_, map(self._closing, state), self._states)

    def reach(self, starts: frozenset[int], cut: Link | None = None) -> Mapping[int, int]:
        """Return each point that a path from *starts* reaches, and the states in which one does.

        No path crosses *cut*, and each path ends at the first source.
        """
        cut = cut if cut in self._closed else None
        if (starts, cut) not in self._found:
            self._found[starts, cut] = self._spread(starts, cut)
        return self._found[starts, cut]

    def _spread(self, starts: Set[int], cut: Link | None, through: bool = False) -> dict[int, int]:
        """Do the work of `reach()`. With *through*, a path goes on past a source."""
        found = dict.fromkeys(starts, self._states)
        queue = deque(starts)
        while queue:
            at = queue.popleft()
            if at in self._net.sources and at not in starts and not through:
                continue
            for other, link in self._net.next.get(at, ()):
                if link in self._closed and link is not cut:
                    before = found.get(other, 0)
                    after = before | found[at] & self._closed[link]
                    if after != before:
                        found[other] = after
                        queue.append(other)
        return found


class Net:
    """The poles, the sources and the loads of a model.

    `lines` holds the sources that are surely no middle of a supply, so the
    currents of two loads never cancel there. `counts` holds the number of
    positions of each mover that surely exist. `changeovers` lists each mover
    that closes a pole in every one of those. `windings` holds the three
    windings of each load that the contacts can put in delta. `unsettled`
    holds each load that pairs its windings and has more than `STATES` states
    around it, so the build doesn't know whether contacts can.
    """

    def __init__(self, model: Model) -> None:
        paths, at, col = paths_in(model), model.point_of, model.collected
        self.sources, self.potentials = paths.sources, paths.places
        self.points_on: dict[Source, set[int]] = {}
        for point, on in self.sources.items():
            for source in on:
                self.points_on.setdefault(source, set()).add(point)
        each = [(load, *(load.carrier or (load.rec, load.part))) for load, *_ in paths.loads]
        self.takers = [
            Taker(
                x,
                x.amps if isinstance(x.amps, int | float) else None,
                tuple(at[n] for p in pins_of(rec, part) if (n := col.pin(rec, p)) in at),
            )
            for x, rec, part in sorted(each, key=lambda x: name_order(x[0].text))
        ]
        # The points of the two ends of each winding, for each load that pairs them.
        pairs: dict[Taker, list[tuple[int | None, int | None]]] = {}
        for taker in self.takers:
            rec, part = taker.load.rec, taker.load.rec.parts.get(taker.load.part)
            if taker.load.bus is None and isinstance(part, Load) and part.windings:
                pairs[taker] = [
                    (at.get(col.pin(rec, a.name)), at.get(col.pin(rec, b.name)))
                    for a, b in part.windings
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
        self.links: dict[PoleKey, Link] = {}
        movers: dict[Hashable, int] = {}
        self.counts: dict[int, int] = {}
        # The first of two paths that a walk finds must not depend on the order of the file.
        for pole in sorted(Circuit.of(model).poles, key=lambda x: name_order(x.rec.tag)):
            mover, spots, count = throw_of(pole.rec, pole.key.name, pole.key.nc)
            throw = movers.setdefault(mover, len(movers)), spots
            self.counts[throw[0]] = count
            trips = bool(pole.part.protects)
            closed = trips or pole.key.side.closed or pole.part.resists
            self.links[pole.key] = Link(pole.ends, throw, closed, trips)
        # Two AC lines are a short, whatever their supplies are, and so are two outputs of one
        # device. The build needs to know no voltage for that.
        windings = {id(x.rec) for x in voltages(model).pairs.values() if x.voltage.ac}
        apart: dict[Source, set[int | str]] = {}
        for point, on in self.sources.items():
            # The secondary of a current transformer is not a supply, and it closes through a
            # low impedance, such as the heaters of an overload. Nothing powers such a device
            # but the wire through its window.
            devices = {
                id(x)
                for n in model.points[point].sources
                if (x := col.nodes[n].device)
                if {part.role for part in x.parts.values()} != {"Window", "Source"}
            }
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
                self.open.setdefault(link.throw[0], []).append(link)
        self.changeovers = [
            mover
            for mover, links in self.open.items()
            if {*range(self.counts[mover])} <= {spot for x in links for spot in x.throw[1]}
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
        self._places = {Throws(): closed.packed(self.next)}
        # The only pole on the way out of each point of such a branch, and how many poles lead out.
        self._last: dict[int, Link] = {}
        self._depth: dict[int, int] = {}
        for at, to in reversed(self.out.items()):
            self._depth[at] = self._depth.get(to, 0) + 1
            poles = [link for other, link in self.next[at] if other == to]
            if len(poles) == 1:
                self._last[at] = poles[0]
        # The poles that hang together at each point, without those of such a branch. At a source,
        # it holds only the poles that lead straight to another source.
        self._near = {
            at: frozenset(link for other, link in self.next.get(at, ()) if other in self.sources)
            for at in self.sources
        }
        for start in self.next:
            if start not in self.out and start not in self._near:
                points, links = [start], dict[Link, None]()
                for at in points:
                    for other, link in ((x, y) for x, y in self.next[at] if x not in self.out):
                        links[link] = None
                        if other not in self.sources and other not in points:
                            points.append(other)
                self._near.update(dict.fromkeys(points, frozenset(links)))
        self._blocks: dict[frozenset[Link], Block | None] = {}
        self._block_of: dict[frozenset[int], Block | None] = {}
        # An order of the points that is the same in each order of the file.
        self._rank = {point: i for i, point in enumerate(self.next)}
        self.windings: dict[Taker, tuple[Taker, ...]] = {}
        self.unsettled: set[Taker] = set()
        self._deltas: dict[Taker, set[frozenset[Source]]] = {}
        for taker, each in pairs.items():
            ends = [(a, b) for a, b in each if a is not None and b is not None]
            if len(ends) == len(each) == 3:
                if (lines := self.in_delta(ends)) is None:
                    self.unsettled.add(taker)
                elif lines:
                    self._deltas[taker] = lines
                    self.windings[taker] = tuple(_winding(taker, two, WINDING) for two in ends)
        self._found_feeds: dict[Link, tuple[list[_Feed], list[_Feed]]] = {}
        self._stars: dict[Throws, dict[Taker, Taker]] = {}

    def in_delta(self, windings: Sequence[tuple[int, int]]) -> set[frozenset[Source]] | None:
        """Return each set of three lines on which some state of the contacts puts *windings* in delta.

        Each of the three windings is the points of its start and its end. In
        delta, the starts are on the three lines of one AC supply. The ends
        are on the same three lines, and no winding has both ends on one
        line. The state shorts nothing. The result is None when `block()`
        returns None.
        """
        return self.on_lines([end for ends in zip(*windings, strict=True) for end in ends])

    def on_lines(
        self, points: Sequence[int], state: Throws = frozenset()
    ) -> set[frozenset[Source]] | None:
        """Return each set of three lines of one AC supply that contacts can put *points* on.

        *state* is closed too. The first three points are the starts of three
        windings, each on a line of its own. Three more points are the ends,
        as `in_delta()` says. The result is None when `block()` returns None.
        """
        lines = frozenset(self.sources)
        if (reduced := self._outward(state, [(lines, x, None) for x in points])) is None:
            return set()
        state, paths = reduced
        points = [at for _, at, _ in paths]
        if (block := self.block(points)) is None:
            return None
        # The states in which each source is on each of the points.
        on = {
            source: [block.reach(frozenset(at)).get(x, 0) for x in points]
            for source, at in self.points_on.items()
        }
        ac = [x for x in on if x in self.lines and x.kind != "minus" and any(on[x])]
        found: set[frozenset[Source]] = set()
        for three in combinations(ac, 3):
            if all(a.across(b) for a, b in combinations(three, 2)):
                for a, b, c in permutations(three):
                    for ends in ((b, c, a), (c, a, b)):
                        states = block.closing(state)
                        for i, line in zip(range(len(points)), (a, b, c, *ends), strict=False):
                            others = (each[i] for x, each in on.items() if x != line)
                            states &= on[line][i] & ~reduce(or_, others, 0)
                        if states:
                            found.add(frozenset(three))
        return found

    def block(self, points: Iterable[int]) -> Block | None:
        """Return the block of *points*, or None when it has more than `STATES` states.

        It holds the poles that hang together at any of *points*. A source
        ends it, because a path ends there too. A branch that ends with no
        source can short nothing, so the block holds only the poles that lead
        out of it from *points*.
        """
        if (key := frozenset(points)) in self._block_of:
            return self._block_of[key]
        links = frozenset[Link]().union(*(self._near.get(self._root(x), ()) for x in key))
        for at in key:
            while at in self.out:
                links |= {link for other, link in self.next[at] if other == self.out[at]}
                at = self.out[at]
        if links not in self._blocks:
            spots: dict[int, set[int]] = {}
            for link in links:
                if not link.closed:
                    spots.setdefault(link.throw[0], set()).update(link.throw[1])
            size = math.prod(len(x) + 1 for x in spots.values())
            self._blocks[links] = Block(self, links, spots, size) if size <= STATES else None
        self._block_of[key] = self._blocks[links]
        return self._block_of[key]

    def _root(self, point: int) -> int:
        """Return the point where the branch of *point* starts, or *point* itself when it is in none."""
        while point in self.out:
            point = self.out[point]
        return point

    def _outward(self, state: Throws, paths: Iterable[Path]) -> tuple[Throws, list[Path]] | None:
        """Return *state* and *paths* without the poles that each path must cross in a branch.

        One pole alone may lead out of a point in a branch with no source. A
        path to that point closes it, so the pole goes into *state*, and the
        path ends at the next point. Each feeder of a bus then asks about the
        same block, that of the bus. The result is None when a path crosses
        its `cut`, or when a mover can't close all these poles at once.
        """
        found = []
        for starts, at, cut in paths:
            while at not in starts:
                far = max(starts, key=lambda x: self._depth.get(x, 0))
                inner = at if self._depth.get(at, 0) >= self._depth.get(far, 0) else far
                link = self._last.get(inner)
                if link is None or inner != at and len(starts) > 1:
                    break
                closed = state if link.closed else narrow(state, link.throw)
                if link is cut or closed is None:
                    return None
                state = closed
                if inner == at:
                    at = self.out[at]
                else:
                    starts = frozenset({self.out[inner]})
            found.append((starts, at, cut))
        return state, found

    def can(self, state: Throws, paths: Sequence[Path], *via: int) -> bool:
        """Say whether the contacts can make each of *paths* at once, with *state* closed too.

        They must short nothing. *via* holds points on the paths. A path from
        one source to another needs one, because its ends don't tell in which
        block it is. The answer is True when `block()` returns None. A current
        may then be too high, and this makes none too low.
        """
        if (reduced := self._outward(state, paths)) is None:
            return False
        state, paths = reduced
        points = [x for starts, at, _ in paths for x in (at, *starts)]
        block = self.block([*map(self._root, via), *points])
        if block is None:
            return True
        reached = (block.reach(starts, cut).get(at, 0) for starts, at, cut in paths)
        return reduce(and_, reached, block.closing(state)) != 0

    def feeds_of(self, link: Link) -> tuple[list[_Feed], list[_Feed]]:
        """Return what `_find_feeds()` returns for *link*. The net keeps it for the next call."""
        if link not in self._found_feeds:
            self._found_feeds[link] = _find_feeds(self, link)
        return self._found_feeds[link]

    def order_of(self, point: int) -> int:
        """Return the place of *point* in an order that does not depend on the order of the file."""
        return self._rank.get(point, len(self._rank))

    def by_rank(self, sources: Iterable[Source]) -> list[Source]:
        """Return *sources* in the order of their points."""
        return sorted(sources, key=lambda x: (min(map(self.order_of, self.points_on[x])), x.number))

    def stars(self, throws: Throws) -> dict[Taker, Taker]:
        """Return each motor whose star contactor closes *throws*, with the winding that it carries.

        Closing it joins the ends of the three windings, or the starts, while
        the lines feed the other side of each winding. Other contacts must be
        able to put the motor in delta on the same lines. The share `STAR` is
        that of the current in delta, so it is wrong for a star on another
        supply.
        """
        if throws not in self._stars:
            self._stars[throws] = {
                taker: _winding(taker, each[0].leads, STAR)
                for taker, each in self.windings.items()
                if self._in_star(taker, throws)
            }
        return self._stars[throws]

    def _in_star(self, taker: Taker, throws: Throws) -> bool:
        before, after = self.places(Throws()), self.places(throws)
        starts, ends = zip(*(x.leads for x in self.windings[taker]), strict=True)
        for star, fed in ((starts, ends), (ends, starts)):
            joined = len({after.at(x) for x in star}) == 1 < len({before.at(x) for x in star})
            if joined and not after.on(star[0]):
                lines = self.on_lines(fed, throws)
                return bool(lines) and lines <= self._deltas[taker]
        return False

    def places(self, throws: Throws) -> Places:
        """Return the places when the poles of *throws* are closed too."""
        if throws not in self._places:
            self._places[throws] = self._places[Throws()].join(self.closed_by(throws))
        return self._places[throws]

    def closed_by(self, throws: Throws) -> Iterator[Link]:
        """Yield each open pole that *throws* closes."""
        for mover, left in throws:
            yield from (x for x in self.open.get(mover, ()) if left <= x.throw[1])

    def has_source(self, point: int) -> bool:
        """Say whether *point* has a source in some state of the contacts."""
        return any(x in self.sources for x, *_ in self.walk([point], Throws(), goals=frozenset()))

    def until(self, points: Collection[int | None]) -> Callable[[int, Places], bool]:
        """Return the *ends* of a walk that stops at *points* and at each source."""
        return lambda x, _: x in points or x in self.sources

    def walk(
        self,
        starts: Iterable[int],
        throws: Throws,
        source: Source | None = None,
        cut: Link | None = None,
        ends: Callable[[int, Places], bool] | None = None,
        banned: Set[Throw] = frozenset(),
        goals: Set[int] | None = None,
        ties: Sequence[Path] = (),
    ) -> Iterator[tuple[int, Throws | None, Throws]]:
        """Yield each point that a path from *starts* reaches, those past the fewest contacts first.

        *throws* is the state at the start. A path crosses neither *cut* nor a
        pole of *banned*. It ends at the first point for which *ends* is
        True, or else at the first one with a source. A pole that a path
        crosses puts its mover in a position that closes the pole, so the
        path crosses no pole that is open then. No path needs a state that is
        a short, also with *source* on the path. With *goals*, a path goes into
        no branch that has neither a source nor one of these points.

        What holds for every path to a point leaves out the contacts that only
        some of them close. So the walk also needs one state in which a path
        reaches the point, each path of *ties* is there and nothing is
        shorted (`can()`).

        With each point come the state that one path needs, and what holds
        for every path so far. The walk yields a point again when a later
        path weakens the second state. The first one is None when no single
        path has shown the way.
        """
        found: dict[int, Throws] = {}
        starts = [*starts]
        begin = frozenset(starts)
        # A later point only adds poles to this block, so it stays None once it is None.
        tied = [x for each, at, _ in ties for x in (at, *each)]
        wide = self.block(map(self._root, [*starts, *tied])) is None
        # With each point comes the one before it on the path.
        queue = deque[tuple[int, int, Throws | None, Throws]](
            (x, x, throws, throws) for x in starts
        )
        while queue:
            at, before, path, need = queue.popleft()
            places = self.places(need)
            if places.short or places.bars(at, source):
                continue
            if at in found:
                need = either(found[at], need)
                if need == found[at]:
                    continue
            if not wide and not self.can(need, [*ties, (begin, at, cut)], before):
                continue
            found[at] = need
            yield at, path, need
            if at in self.sources if ends is None else ends(at, self.places(need)):
                continue
            if at in self.sources:
                # The walk goes on past a point of the line that it is for, and `reach()` doesn't.
                begin |= {at}
            for other, link in self.next.get(at, ()):
                if link is cut or link.throw in banned:
                    continue
                if goals is not None and self.out.get(other) == at and other not in goals:
                    continue
                near = link.closed or _closed_by(need, link.throw)
                after = need if near else narrow(need, link.throw)
                if after is not None:
                    way = None if path is None else narrow(path, link.throw)
                    (queue.appendleft if near else queue.append)((other, at, way, after))


def _winding(taker: Taker, leads: tuple[int, ...], share: float) -> Taker:
    """Return the load that counts for a winding of the motor *taker*, with *share* of its current."""
    load, amps = taker.load, taker.amps
    if amps is not None:
        amps *= share
        load = replace(load, amps=amps, winding=True)
    return Taker(load, amps, leads, taker)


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


def _needs(steps: Iterable[tuple[int, Throws | None, Throws]]) -> dict[int, Throws]:
    """Return the points of a walk, nearest first, each with what holds for every path to it."""
    return {at: need for at, _, need in steps}


def _first(
    steps: Iterable[tuple[int, Throws | None, Throws]], ends: Callable[[int], bool]
) -> Throws | None:
    """Return the state that the first path of a walk to a point of *ends* needs, or None."""
    return next((path for at, path, _ in steps if path is not None and ends(at)), None)


@dataclass(eq=False)
class _Feed:
    """A source that feeds the loads behind one pole, or behind one line of an output.

    `starts` holds the far side of the pole, or the points of the line. `near`
    is the other side of the pole. The poles of `throws` are closed while
    current flows. A line has no `pole` and no `near`. `needs` holds what
    surely holds while a load is on, by its `_key()`. `_ways()` fills it, so
    it is complete only after `takers` was read.
    """

    net: Net
    source: Source
    starts: Sequence[int]
    throws: Throws
    pole: Link | None = None
    near: int | None = None
    needs: dict[tuple[int, str], Throws] = field(default_factory=dict)

    @cached_property
    def past(self) -> dict[int, Throws]:
        """The points that a path from `starts` reaches, as `_needs()` returns them."""
        net, throws = self.net, self.throws
        return _needs(
            net.walk(self.starts, throws, self.source, self.pole, self._ends, ties=self._ties)
        )

    @cached_property
    def _ties(self) -> tuple[Path, ...]:
        """The path that each state must have too: from the source to the near side of the pole.

        `throws` leaves out the contacts that only some of the paths to the
        source close, such as those of two contactors that feed one bus.
        """
        if self.near is None or not self.throws or self.source not in self.net.points_on:
            return ()
        return ((frozenset(self.net.points_on[self.source]), self.near, self.pole),)

    def _ends(self, point: int, _: Places | None = None) -> bool:
        """Say whether a path past the pole ends at *point*: at `near`, or at a source."""
        return point not in self.starts and (point == self.near or point in self.net.sources)

    @cached_property
    def _counted(self) -> dict[Taker, tuple[Taker, set[frozenset[Source]]]]:
        """Each load with a lead behind the pole, what counts for it, and what `_ways()` returns for that.

        When the pole feeds one winding of a load in delta, that winding
        counts. The other end of the winding must have a source while the
        pole carries current. A pole of the star contactor of a motor carries
        the current of one winding too, that in star. Otherwise the load
        itself counts.
        """
        behind = {x for x in self.past if not self._ends(x)}
        here = {x for point in behind for x in self.net.takers_at.get(point, ())}
        stars: dict[Taker, Taker] = {}
        if self.pole is not None:
            # A pole may feed a star contactor only in some contact states.
            # In that case the pole itself still has a source in another state,
            # so checking only its own throw misses the star share. Look for a
            # star contactor on the reached branch and count its motor winding.
            star_links = [self.pole]
            star_links += [
                link
                for link in self.net.links.values()
                if link is not self.pole and set(link.ends) <= set(self.past)
            ]
            for link in star_links:
                stars.update(self.net.stars(Throws({link.throw})))
        found = {}
        for taker in self.net.takers:
            if taker in here and taker in stars:
                found[taker] = stars[taker], self._ways(taker, behind)
            elif taker in here:
                fed = [x for x in self.net.windings.get(taker, ()) if behind.intersection(x.leads)]
                ways = self._ways(fed[0], behind) if len(fed) == 1 else set()
                found[taker] = (fed[0], ways) if any(ways) else (taker, self._ways(taker, behind))
        return found

    @cached_property
    def takers(self) -> dict[Taker, set[frozenset[Source]]]:
        """What counts for each load with a lead behind the pole, and what `_ways()` returns for it."""
        return dict(self._counted.values())

    def _reach(self, taker: Taker, leads: Iterable[int], fed: int | None = None) -> set[int]:
        """Return the points where a second path to one of *leads*, past the pole, may start.

        *leads* are some of those of *taker*. The contacts let the load be on
        at the same time (`needs`). At a lead behind the pole, they also let
        the pole feed that lead, or lead *fed* in its place.
        """
        found: set[int] = set()
        for lead in (x for x in leads if x in self._beside):
            need, ties = self.throws, self._ties
            if (by := lead if fed is None else fed) in self.past:
                need, ties = self.past[by], (*ties, (frozenset(self.starts), by, self.pole))
            for throw in self.needs.get(_key(taker.load), ()):
                need = narrow(need, throw) or need
            steps = self.net.walk([lead], need, self.source, self.pole, self._ends, ties=ties)
            found |= {x for x, *_ in steps if self._ends(x)}
        return found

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
        return self._reach(taker, (x for x in taker.leads if x in self.past))

    def _bypassed(self, taker: Taker) -> bool:
        """Say whether a second path takes some of the current of *taker*.

        An error needs every ampere of it to go through this pole. So the
        current of such a load is never sure, not even when the second path
        has an open contact. A path from the same source counts at each lead.
        At a lead behind the pole, a path from another source counts on DC,
        because two DC supplies may be in parallel. It counts also when that
        supply has a minus of its own, which contacts may join to this one.
        A supply that is not known as DC counts as AC. For a line of an
        output, a path from another source always counts.
        """
        if self.pole is None or self._on_dc({taker: self.takers[taker]}):
            if self._others(taker):
                return True
        ends = self._reach(taker, taker.leads)
        if len(taker.leads) > 2:
            # The pole can feed one lead while the source reaches another one past the pole. With
            # two leads, the load is then off.
            behind = {x for x in taker.leads if x in self.past}
            ends |= {x for fed in behind for x in self._reach(taker, behind - {fed}, fed)}
        return any(x == self.near or self.source in self.net.sources[x] for x in ends)

    def _on_dc(self, on: Mapping[Taker, set[frozenset[Source]]]) -> bool:
        """Say whether the loads of *on*, each with what `_ways()` returns for it, are on DC.

        A supply with a minus output is DC, also when it states no voltage.
        """
        volts = [x.voltage for taker in on for x in taker.load.each]
        ends = {self.source, *(x for ways in on.values() for way in ways for x in way)}
        return any(x.kind == "minus" for x in ends) or bool(volts) and all(x.dc for x in volts)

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
            self.needs[_key(taker.load)] = self.past[taker.leads[0]]
            return {self._on(taker, ())}
        found: set[frozenset[Source]] = set()
        needs: list[Throws] = []
        for lead in (x for x in dict.fromkeys(taker.leads) if x in behind):
            need = self.past[lead]
            places = self.net.places(need)
            others = {places.at(x): x for x in taker.leads}
            own = {*others}
            del others[places.at(lead)]
            ways, draws, back = {frozenset[Source]()}, False, list[Throws]()
            for other in others.values():
                if (sure := self._surely(other, places)) == {self.source}:
                    continue
                ties = (*self._ties, (frozenset(self.starts), lead, self.pole))
                steps = self.net.walk(
                    [other], need, ends=lambda x, at: bool(self._surely(x, at)), ties=ties
                )
                past = _needs(steps)
                on = {x: self._surely(x, self.net.places(each)) for x, each in past.items()}
                sources = {x for each in on.values() for x in each}
                # The current can also return through a load that leads on to another place.
                for at, each in past.items():
                    beside = (x for y in self.net.takers_at.get(at, ()) for x in y.leads if x != at)
                    if on[at] - {self.source} or not on[at] and {*map(places.at, beside)} - own:
                        back.append(each)
                more = {way | {x} for way in ways for x in self._on(taker, sources)}
                ways = more if more and sure else ways | more
                # A lead draws nothing when contacts join it only to the source itself. It draws
                # nothing either when it has a source only with other contacts closed.
                near = {x for at in on if not on[at] for x in self.net.takers_at.get(at, ())}
                idle = sources <= {self.source} and near == {taker.whole or taker}
                draws |= not (idle and (sources or self.net.has_source(other)))
            found |= ways if draws else set()
            needs += (back or [need]) if draws else []
        if needs:
            self.needs[_key(taker.load)] = reduce(either, needs)
        return found

    def _way(self, taker: Taker, on: frozenset[Source]) -> Way | None:
        """Return the direction of the current of *taker* with its other leads on *on*, or None.

        A winding of a motor is None unless its other end is on one source.
        """
        if not on or len(on) > 1 and (taker.whole or len(taker.leads) == 1):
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
        groups = positions([x.load for x in shares], [self])
        # A sum reads only the amps and these ways of a share. So when all loads of a group have the
        # same ways, its position with the most amps gives the most, whatever the other groups do.
        ways = [frozenset((angle(at), supply) for at, supply in x.ways) for x in shares]
        groups = [
            each if len({ways[x] for x in chain(*each)}) > 1 else [heaviest(shares, each)]
            for each in groups
        ]
        if math.prod(map(len, groups)) > POSITIONS:
            return most(shares)
        return largest(most([shares[x] for x in chain(*on)]) for on in product(*groups))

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

    def _closing(self, taker: Taker, banned: Set[Throw]) -> tuple[Throws, frozenset[Source]] | None:
        """Return the state that turns *taker* on past few contacts, and its other sources.

        The path goes from the source to the pole, on to the load, and from
        there to another source. It crosses no pole of *banned*. A load with
        three leads is on when two of them have a source.
        """
        net, throws = self.net, Throws()
        if self.pole is not None and self.near is not None:
            own = Throws(x for x in self.throws if x[0] == self.pole.throw[0])
            ends = net.until(self.starts)
            steps = net.walk([self.near], own, self.source, self.pole, ends, banned, self._goals)
            front = _first(steps, lambda x: self.source in net.sources.get(x, ()))
            if front is None:
                return None
            throws = front
        ends = net.until([*self.starts, self.near])
        steps = net.walk(taker.leads, throws, self.source, self.pole, ends, banned, self._goals)
        if (behind := _first(steps, lambda x: x in self.starts)) is None:
            return None
        places = net.places(behind)
        away = [x for x in taker.leads if self.source not in places.on(x)]
        steps = net.walk(away, behind, None, self.pole, None, banned, self._goals)
        back = _first(steps, lambda x: bool(self._on(taker, net.sources.get(x, ()))))
        throws = behind if back is None else back
        places = net.places(throws)
        return throws, self._on(taker, {y for x in away for y in places.on(x)})

    def _closings(self, taker: Taker) -> Iterator[tuple[Throws, frozenset[Source]]]:
        """Yield the ways to turn *taker* on, as `_closing()` returns them.

        Each contact of a way that is found is banned in turn, to find the
        ways without it. So the names of the devices decide nothing until the
        build reaches `TRIES`. After that they decide which ways it finds, and
        an error can become a warning. The order of the file decides nothing.
        """
        tries = [frozenset[Throw]()]
        for banned in tries:
            if (found := self._closing(taker, banned)) is not None:
                yield found
                # The order is the same in each build, so that `TRIES` keeps the same sets.
                state = sorted(found[0] - self.throws, key=lambda x: x[0])
                contacts = dict.fromkeys(
                    link.throw for each in state for link in self.net.closed_by(Throws({each}))
                )
                more = [banned | {x} for x in contacts]
                tries += [x for x in more if x not in tries and len(tries) < TRIES]

    def sure(self) -> Sum:
        """Return the largest current that surely flows. No motor of `Net.unsettled` counts in it."""
        if self.pole is not None and not self.throws:
            # The part of the pole shorts a supply whenever it closes.
            return Sum()
        groups: dict[Hashable, dict[Taker, tuple[Share, Throws]]] = {}
        for taker, ways in self.takers.items():
            if taker in self.net.unsettled or not any(ways) or taker.amps is None:
                continue
            if self._bypassed(taker):
                continue
            for throws, on in self._closings(taker):
                if not self._whole(taker, on):
                    continue
                # A contact of a selector switch that closes in two positions is on in each one. No
                # sure current rests on a position that may not exist.
                counts = self.net.counts
                sure = ([(x, frozenset({i})) for i in left if i < counts[x]] for x, left in throws)
                for spots in product(*sure):
                    key = (
                        frozenset(x for x in spots if x[0] in self.net.open),
                        self._phase(taker, on),
                    )
                    share = Share(taker.load, taker.amps)
                    groups.setdefault(key, {})[taker] = share, Throws(spots)
        tries = [*groups.values(), *({x: y} for each in groups.values() for x, y in each.items())]
        sums = [(plain([x for x, _ in each.values()]), each) for each in tries]
        for total, each in sorted(sums, key=lambda x: rank(x[0])):
            needs = Throws().union(*(throws for _, throws in each.values()))
            if self._settles(needs, each.keys(), total.amps):
                return total
        return Sum()

    def _settles(self, needs: Throws, group: Set[Taker], amps: float) -> bool:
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

    def _flows(self, needs: Throws, group: Set[Taker], amps: float) -> bool:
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
        closed = [x for x in closed if x.closed or _closed_by(needs, x.throw)]
        rest = net.start.join(closed)
        few = net.start.join(x for x in closed if not x.trips or _closed_by(needs, x.throw))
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
        for load in self.net.takers:
            taker, _ = self._counted.get(load, (load, None))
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
        on = self.net.places(Throws()).on(point)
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
        if motors := [x.load for x in self.net.unsettled if any(x.load is y for y in total.loads)]:
            return "contacts", by_name(motors)
        on = {x: ways for x, ways in self.takers.items() if any(x.load is y for y in total.loads)}
        if lost := [x.load for x, ways in on.items() if not any(ways)]:
            return "no supply", by_name(lost)
        if other := [x.load for x in on if self._others(x)]:
            return "other supply", by_name(other)
        if total.angles == "known":
            return "angles", total.loads
        if total.angles == "unknown":
            # A current on DC has no angle, and the sum is the plain one there too.
            return "together" if self._on_dc(on) else "unknown angles", total.loads
        many = any(len(way) > 1 for ways in on.values() for way in ways)
        line = self.source in self.net.lines and not any(x.mixed for x in total.loads)
        return "voltages" if len(on) == 1 and many and not line else "together", total.loads


def _key(load: LoadVolts) -> tuple[int, str]:
    """Return a key that is the same for a motor and for one winding of it."""
    return id(load.rec), load.part


def positions(loads: Sequence[LoadVolts], feeds: Iterable[_Feed]) -> list[list[list[int]]]:
    """Return which of *loads* are on in each position of the contacts when *feeds* feed them.

    The result names each load by its index in *loads*. The loads come in groups, and no mover
    keeps a load apart from a load of another group. So the time grows with the number of groups
    and does not double with each relay.

    A load is off in a position only when each way to turn it on needs
    another position of one mover. So the result never leaves out a load that
    is on. A group with more than `POSITIONS` positions has one, with all its loads on.
    """
    needs: dict[tuple[int, str], Throws] = {}
    for feed in feeds if len(loads) > 1 else ():
        for key in (_key(x.load) for x, ways in feed.takers.items() if ways):
            needs[key] = either(needs.get(key, feed.needs[key]), feed.needs[key])
    each = [needs.get(_key(x), Throws()) for x in loads]
    spots: dict[int, list[frozenset[int]]] = {}
    for mover, left in chain(*each):
        spots.setdefault(mover, []).append(left)
    apart = {x: {*chain(*spots[x])} for x in spots if not frozenset.intersection(*spots[x])}
    groups: list[tuple[set[int], list[int]]] = []
    for load, need in enumerate(each):
        movers, here = {x for x, _ in need if x in apart}, [load]
        for group in [x for x in groups if movers & x[0]]:
            groups.remove(group)
            movers, here = movers | group[0], [*group[1], *here]
        groups.append((movers, here))
    found = []
    for movers, here in groups:
        each_of = [sorted(apart[x]) for x in sorted(movers)]
        if math.prod(map(len, each_of)) > POSITIONS:
            found.append([here])
            continue
        states = [dict(zip(sorted(movers), x, strict=True)) for x in product(*each_of)]
        found.append(
            [[x for x in here if all(at.get(m, min(y)) in y for m, y in each[x])] for at in states]
        )
    return found


def heaviest(shares: Sequence[Share], group: Iterable[list[int]]) -> list[int]:
    """Return the position of *group* whose *shares* add up to the most amps, as a plain sum."""
    return min(group, key=lambda on: rank(plain([shares[x] for x in on])))


def most_at_once(
    model: Model, shares: Mapping[LoadVolts, float], poles: Iterable[PoleKey] = (), point: int = -1
) -> list[LoadVolts]:
    """Return the loads of *shares* with the largest sum in one position of the contacts.

    The *poles* carry the loads, or the source on *point* feeds them.
    """
    net = net_in(model)
    links = [net.links.get(pole) for pole in poles]
    feeds = [feed for link in links if link is not None for feed in net.feeds_of(link)[0]]
    feeds += [_Feed(net, x, [*net.points_on[x]], Throws()) for x in net.sources.get(point, ())]
    each = [Share(load, amps) for load, amps in shares.items()]
    on = {x for group in positions([*shares], feeds) for x in heaviest(each, group)}
    return [x.load for n, x in enumerate(each) if n in on]


def pole_current(model: Model, pole: PoleKey) -> Carries:
    """Return what *pole* may carry."""
    net = net_in(model)
    link = net.links.get(pole)
    if link is None:
        return Carries()
    same = [x for key, x in net.links.items() if key[:2] == pole[:2]]
    shared = sum({*x.ends} == {*link.ends} for x in same) > 1
    feeds, sides = net.feeds_of(link)
    fed = replace(_carries(feeds), shared=shared)
    if fed.most.amps or len(sides) < 2:
        return fed
    # No source reaches the pole, so no current is sure.
    each = [replace(_carries([x]), shared=shared, feeds=()) for x in sides]
    least = min(each, key=lambda x: x.most.amps or math.inf)
    # The build tried no states around a motor of `unsettled`. So the path from a source to its star
    # contactor may be a short, and the contactor then carries a current that no source feeds. A pole
    # with nothing on one side that states a current is no such contactor.
    motors = [x.load for x in net.unsettled] if all(x.most.amps for x in each) else []
    # A source can reach a pole in the delta state while the pole carries a
    # winding in the star state. Keep the star winding share instead of
    # discarding it merely because the source feed exists in another state.
    star = any(x.winding for x in least.loads)
    return least if not feeds or star or any(x is y for x in least.loads for y in motors) else fed


def feeds_one_winding(model: Model, poles: Iterable[PoleKey], rec: DeviceRec, part: str) -> bool:
    """Say whether each of *poles* that feeds the motor *part* of *rec* feeds one winding of it in delta."""
    net = net_in(model)
    motor = next((x for x in net.windings if x.load.rec is rec and x.load.part == part), None)
    if motor is None:
        return False
    links = [net.links.get(pole) for pole in poles]
    each = [
        taker
        for link in links
        if link is not None
        for feed in net.feeds_of(link)[0]
        for taker, ways in feed.takers.items()
        if ways and motor in (taker, taker.whole)
    ]
    return bool(each) and motor not in each


def joins_star(model: Model, poles: Iterable[PoleKey], rec: DeviceRec, part: str) -> bool:
    """Say whether *poles* are those of the star contactor of the motor *part* of *rec* (`Net.stars()`)."""
    net = net_in(model)
    links = [net.links.get(pole) for pole in poles]
    throws = Throws(x.throw for x in links if x is not None)
    return len(throws) == 1 and any(
        x.load.rec is rec and x.load.part == part for x in net.stars(throws)
    )


def unsettled(model: Model, rec: DeviceRec, part: str) -> bool:
    """Say whether the motor *part* of *rec* may be in delta, but the build did not work it out."""
    return any(x.load.rec is rec and x.load.part == part for x in net_in(model).unsettled)


def _find_feeds(net: Net, link: Link) -> tuple[list[_Feed], list[_Feed]]:
    """Return a feed for each source that may feed the pole *link*, and one with no source for each side."""
    own = Throws() if net.places(Throws({link.throw})).short else Throws({link.throw})
    feeds, sides = [], []
    # A feed with no source, for a pole such as a fuse in a star point.
    nothing = Source(-1, frozenset())
    for near, far in (link.ends, link.ends[::-1]):
        if far in net.sources:
            continue
        ends = net.until([far])
        # Only a source counts here, so no path goes into a branch without one.
        reached = _needs(net.walk([near], own, None, link, ends, goals=frozenset()))
        for source in net.by_rank({x for at in reached for x in net.sources.get(at, ())}):
            front = _needs(net.walk([near], own, source, link, ends, goals=frozenset()))
            if each := [need for x, need in front.items() if source in net.sources.get(x, ())]:
                feeds.append(_Feed(net, source, [far], reduce(either, each), link, near))
        sides.append(_Feed(net, nothing, [far], own, link, near))
    return feeds, sides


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
            points.sort(key=net.order_of)
            yield _carries([_Feed(net, line, points, Throws())])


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
    # One feed may count a winding of a motor and another the whole motor, so name each part once.
    once: dict[tuple[int, str], LoadVolts] = {}
    for x in (*best.loads, *sorted(loads, key=lambda x: x.winding)):
        once.setdefault(_key(x), x)
    idle = [x for x in idle if _key(x) not in once]
    return Carries(best, by_name(once.values()), by_name(idle), False, tuple(feeds), top)


def net_in(model: Model) -> Net:
    """Return the net of *model*. The first call works it out and keeps it on the model."""
    if model.net is None:
        model.net = Net(model)
    return model.net
