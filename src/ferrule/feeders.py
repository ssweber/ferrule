"""Say which rows may meet at one point, by the sources and the devices that feed each row.

The answer is the same wherever the rows meet: at a load, an input, a
terminal, a bank, a core of a cable, or the end of an `Or`
(`Feeders.refuses`). The branches of an `Or` count as rows.

- Two sides of one supply are an error when nothing on the way to them opens
  in normal running. These stay closed: wires, fuses, breakers, overloads,
  disconnects and parts that only pass current (`Side.closed`). When a
  contact is in the way, the rows stand. The check `short-when-closed` names
  the contacts that would short the supply.
- A wire past two or more parts in series is an error (`Past`). The check
  `bypassed` reports a wire past one part.
- Rows from one line of one supply stand.

Two outputs of sensors or PLCs are never wired in parallel.

- When no contact keeps the two outputs apart, the rows are an error.
- When a contact stands in series with one of them, before the output or
  after it, the rows stand. The check `outputs-both-on` names the contacts
  that would join the outputs, unless these can never be closed together.

The output of a solid-state relay counts as a contact.

Rows from two supplies stand when a part is on the way of one of them. The
check `supplies-meet` warns about them (`Feeders.supplies`). When wires alone
join the two supplies, the rows are an error at a terminal, a bank or a core.
At a load, the check `two-sources` reports the wires. The minus outputs of
two supplies may meet (`may_share`), and the check `shared-minus` notes it.

Two rules hold only at a terminal, a bank or a core:

- Two loop transmitters are an error.
- Rows from starters may meet when there are two or more, and nothing else
  that is wired there could feed the place. The starters may then come from
  two supplies. A starter is a contactor or a soft starter
  (`Side.starter`). The check `contactors-both-on` warns that the starters
  must not be on at the same time, unless one of them only bypasses a soft
  starter. An overload, a breaker or a fuse may stand between a starter and
  the terminal. The same holds at the line side of a part
  (`resolve._Resolver._from_starters`). Rows from one pole of a starter may
  meet too, such as the rows of two fuses after it. So may rows from several
  poles of one contactor on one line. The poles of a soft starter may not.

`Feeders` reads what the file asks for and not the points, because the
resolver asks it before it joins the rows of a place.
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Iterable, Sequence, Set
from dataclasses import dataclass, replace
from functools import cached_property
from heapq import heappop, heappush
from itertools import combinations, count, product
from typing import Literal

from ferrule.bonds import is_bond
from ferrule.collected import Collected, Connection, Node
from ferrule.connect import side_name
from ferrule.groups import groups
from ferrule.movers import coil_of, moved_in_panel, throw_of, trips
from ferrule.parts import Contact, Through
from ferrule.project import DeviceRec, RecordedProject, name_order

_WAYS = 64
"""The most ways to one node that a search follows. It takes the ones with the fewest contacts."""


@dataclass(frozen=True, eq=False)
class Side:
    """One side of a Through part: part *name* of *rec*, or its NC side when `nc`."""

    rec: DeviceRec
    name: str
    nc: bool

    @property
    def part(self) -> Through:
        """The part that the side belongs to."""
        part = self.rec.parts[self.name]
        assert isinstance(part, Through)
        return part

    @cached_property
    def text(self) -> str:
        """How findings write the side, such as `PLC1.y[1]`."""
        return side_name(self.rec, self.name, self.nc)

    @cached_property
    def of_plc(self) -> bool:
        """True for an output of a PLC, which is a pole in an output `Group`."""
        among = self.rec.groups.values()
        return any(group.output and self.name in group.parts for group in among)

    @cached_property
    def of_relay(self) -> bool:
        """True for a contact or an output that another part of the device moves, such as a coil.

        The type lists it in `moves`. No part moves the output of a sensor.
        """
        return isinstance(self.part, Contact) and moved_in_panel(self.rec, self.name)

    @cached_property
    def starter(self) -> int | None:
        """The `id()` of the contactor or the soft starter whose main poles these are, or None.

        The poles of a block are those of the device that names its parts. A
        breaker, fuses or heaters stay closed, so they are no poles of the
        starter that has them, or whose block has them. But when a starter
        has no other poles, the ones that protect the motor or trip a contact
        are its main poles.
        """
        host = self.rec.named_on or self.rec
        if self.part.contact or not (host.contactor or host.soft_starter):
            return None
        if _protects(self.rec, self.name):
            own = [n for n, p in host.parts.items() if isinstance(p, Through) and not p.contact]
            if self.rec is not host or not all(_protects(host, name) for name in own):
                return None
        return id(host)

    @property
    def contactor(self) -> int | None:
        """The `starter` when it is a contactor. The poles of a soft starter are solid-state."""
        return self.starter if self.kind == "contact" else None

    @cached_property
    def carries(self) -> bool:
        """True for a fuse, a breaker and the heaters of an overload."""
        return self.starter is None and _protects(self.rec, self.name)

    @cached_property
    def signals(self) -> bool:
        """True for a part that states an analog signal, such as a loop transmitter.

        The currents of two of them add up.
        """
        return any(v.kind == "signal" and self.name in v.parts for v in self.rec.values)

    @cached_property
    def closed(self) -> bool:
        """True for a part that conducts in normal running as a wire does.

        That is each part that `carries`, a disconnect, and each part that
        only passes current, such as the poles of a power meter or of a
        reactor. These parts are not closed: a contact, a pole of a starter,
        an output of a PLC, a sensor's output, a loop transmitter, a
        resistor, and any part that a coil moves.
        """
        if self.carries:
            return True
        senses = any(v.kind == "draw" and self.name in v.parts for v in self.rec.values)
        opens = self.part.contact or self.of_plc or self.signals or senses or self.part.resists
        return self.starter is None and not (opens or moved_in_panel(self.rec, self.name))

    @cached_property
    def by_hand(self) -> bool:
        """True for the poles of a disconnect, with or without fuses.

        It is a switch that can be the main one of the panel, so its type has
        the option `main: bool = Main()`. A breaker has the option too, but it
        doesn't count here.
        """
        return self.closed and self.rec.main is not None and self.part.protects != "breaker"

    @property
    def may_load(self) -> bool:
        """True for a part that only passes current. It can be a load, such as a surge arrester."""
        return self.closed and not self.carries and not self.by_hand

    @cached_property
    def kind(self) -> Literal["contact", "solid-state"] | None:
        """What kind of switch the side is, or None for a part that is neither kind.

        A relay output of a PLC says `symmetric=True`, as `PlcModule` asks.
        Any other output of a PLC is solid-state. The output of a solid-state
        relay is a contact, because its control input moves it.
        """
        if isinstance(self.part, Contact):
            return "solid-state" if self.part.solid_state and not self.of_relay else "contact"
        if self.of_plc:
            return "contact" if self.part.symmetric else "solid-state"
        contactor = (self.rec.named_on or self.rec).contactor
        return "contact" if contactor and self.starter else None


@dataclass(frozen=True)
class Joint:
    """Two solid-state outputs that a place joins while all of `contacts` are closed.

    `more` is True when other contacts join the outputs too. `mover` is the
    tag of the device when one device moves all of several contacts.
    """

    outputs: tuple[Side, ...]
    contacts: tuple[Side, ...]
    more: bool
    mover: str | None


@dataclass(frozen=True)
class Parallel:
    """The solid-state outputs that the rows of one place bring together.

    `fixed` lists the outputs of sensors and PLCs that the rows join for
    good. `apart` is True when a contact stands in series with one output of
    some other pair. `joints` lists the pairs whose contacts can be closed
    together.
    """

    fixed: tuple[Side, ...]
    apart: bool
    joints: tuple[Joint, ...]


@dataclass(frozen=True)
class Past:
    """A wire that leads past parts in series on another row.

    `start` is a node on the wire, and `parts` lists the parts from there to
    the place where the rows meet.
    """

    start: int
    parts: tuple[Side, ...]


@dataclass(frozen=True)
class _Feed:
    """A way that current can come to a node or a run, from the one that `start` names.

    It comes through a pole of `side`, or along a conductor when `side` is
    None. `forward` is False from the load side of a pole to its line side.
    `bit` stands for the pole when the pole is a contact, and else it is 0.
    """

    start: int
    side: Side | None = None
    forward: bool = True
    bit: int = 0

    @property
    def starter(self) -> int | None:
        """The `id()` of the contactor or the soft starter whose main pole this is, or None."""
        return self.side.starter if self.side else None


def _protects(rec: DeviceRec, name: str) -> bool:
    """Say whether part *name* of *rec* is a breaker, a fuse or the heaters of an overload."""
    part = rec.parts[name]
    return isinstance(part, Through) and (part.protects is not None or trips(rec, name))


def supply_of(source: Node) -> Hashable:
    """Return what is equal for two sources of one supply, such as two lines or a plus and a minus.

    The outputs of one device count as one supply. The test outputs of a
    safety relay don't, because its class says which of them belong together.
    """
    if source.rail is not None:
        return source.rail.supply_names or source.index
    if source.device is None or source.device.channels:
        return source.index
    return id(source.device)


def may_share(sources: Iterable[Node]) -> bool:
    """Say whether wires may join *sources* into one point.

    They may when all of them are minus outputs of DC supplies. The rows
    (`Feeders.refuses`), the `.pin()`s (`resolve._Resolver._without_ties`)
    and the checks all ask this function. Two screws that a `Joins` puts
    together, such as the two + screws of a supply, are two nodes and one
    source. Pass only one of them, or compare their supplies first.
    """
    found = [*sources]
    return len(found) < 2 or all(node.minus for node in found)


def interlocks(project: RecordedProject, col: Collected) -> list[DeviceRec]:
    """Return each device with `mech_interlock = True` that is mounted on two devices or more."""
    return [
        rec
        for rec in project.devices
        if rec.mech_interlock and len(rec.hosts) > 1 and id(rec) in col.fits
    ]


def _names(sides: Iterable[Side]) -> tuple[Side, ...]:
    """Return *sides* in the order of their names."""
    return tuple(sorted(sides, key=lambda side: name_order(side.text)))


class Feeders:
    """The conductors and the poles of a drawing, followed against the current.

    `sides` finds the side of a part by the two pins of a pole. `carried`
    lists the line pin and the load pin of each pole of an overload, a
    breaker or a fuse. `closed` lists the poles of each side that is `closed`,
    in the order of their names, each pole both ways round. `upstream` adds the
    main poles of the starters to `closed`, each from its load pin to its line
    pin. `starters` lists each contactor and soft starter with the load pins
    of its main poles.
    """

    def __init__(self, project: RecordedProject, col: Collected) -> None:
        self.sides: dict[frozenset[int], Side] = {}
        for rec in project.devices:
            for name, part in rec.parts.items():
                if isinstance(part, Through):
                    for nc, poles in ((False, part.poles), (True, part.nc)):
                        side = Side(rec, name, nc)
                        for a, b in poles:
                            pins = frozenset((col.pin(rec, a.name), col.pin(rec, b.name)))
                            self.sides[pins] = side
        poles = [(a, b, self.sides[frozenset((a, b))]) for a, b in col.poles]
        self.carried = [(a, b) for a, b, side in poles if side.carries]
        ordered = sorted(poles, key=lambda x: (name_order(x[2].text), x[:2]))
        closed = [x for x in ordered if x[2].closed]
        self.closed = [x for a, b, side in closed for x in ((a, b, side), (b, a, side))]
        self.upstream = [*self.closed, *((b, a, s) for a, b, s in ordered if s.starter is not None)]
        starters: dict[int, tuple[DeviceRec, set[int]]] = {}
        for _, b, side in poles:
            if side.starter is not None:
                host = side.rec.named_on or side.rec
                starters.setdefault(side.starter, (host, set()))[1].add(b)
        self.starters = list(starters.values())
        self._locked = [{id(host) for host in rec.hosts} for rec in interlocks(project, col)]
        self._read_conductors(col, poles)
        # The poles that can open between two runs, by the run that each way through them leads to.
        self._opens: dict[int, list[_Feed]] = {}
        for a, b, side in poles:
            if not (side.carries or side.part.resists):
                for start, end, forward in ((a, b, True), (b, a, False)):
                    feed = _Feed(self._run(start), side, forward, self._bit.get((a, b), 0))
                    self._opens.setdefault(self._run(end), []).append(feed)

    def _read_conductors(self, col: Collected, poles: list[tuple[int, int, Side]]) -> None:
        """Read what conducts at all times, and each way that current can come to a node."""
        ties: list[tuple[int, int]] = []
        rows: list[tuple[int, int]] = []
        pinned: list[tuple[int, int]] = []
        for c in col.connections:
            if c.kind in ("pin", "feed"):
                pinned.append((c.a, c.b))
            elif c.kind == "row" and not {c.a, c.b} <= col.terminals:
                rows.append((c.a, c.b))
            else:
                ties.append((c.a, c.b))
        sources = [n.index for n in col.nodes if n.source or n.kind == "supply"]
        self._nodes = col.nodes
        minus = {n.index for n in col.nodes if n.minus}
        rails = [(n.index, n.rail) for n in col.nodes if n.rail is not None]
        self._earths = {n for n, rail in rails if rail.is_earth}
        self._returns = minus | self._earths | {n for n, rail in rails if rail.neutral}
        # Pins that mounting, a jumper, a bar or an `Or` joins are one node, and so are
        # terminals that a row joins.
        self._node = groups(ties)
        self._bonds = {
            frozenset((self._node(c.a), self._node(c.b)))
            for c in col.connections
            if is_bond(col, c)
        }
        # The sources on each node, each with the supply that it belongs to.
        self._sources: dict[int, dict[int, Hashable]] = {}
        for n in sources:
            on = self._sources.setdefault(self._node(n), {})
            if col.nodes[n].source:
                on[n] = supply_of(col.nodes[n])
        # Where a row lands, the resolver keeps the row and not the `.pin()`.
        out = {b for _, b in col.poles} | {n.index for n in col.nodes if n.source}
        landed = {self._node(b) for _, b in rows}
        pinned = [(a, b) for a, b in pinned if b in out or self._node(b) not in landed]
        # A run is all the pins that conductors join, also through overloads, breakers and fuses.
        self._run = groups([*ties, *rows, *pinned, *self.carried])
        self._live = {self._run(n) for n in sources}
        # The poles of loads: a part that only passes current, such as a surge arrester, with one
        # side wired to a neutral, a minus or the earth. When that is the line side, a supply has to
        # reach the load side, because the part can also stand in the 0 V. A row to a terminal shows
        # the part in series, so the part is no load there. A resistor is here wherever it stands.
        self._wire = groups([*ties, *rows, *pinned])
        returns = {self._wire(n) for n in self._returns}
        series = {a for a, b in rows if b in col.terminals}
        self._loads = {
            _Feed(self._node(a), side)
            for a, b, side in poles
            if side.may_load and b not in series
            if self._wire(b) in returns or self._wire(a) in returns and self._run(b) in self._live
        } | {_Feed(self._node(a), side) for a, _, side in poles if side.part.resists}
        # A way back is a number with one bit for each contact on it. The names of the contacts
        # decide the order of the bits, so the order of the file does not.
        contacts = [pole for pole in poles if pole[2].kind == "contact"]
        contacts.sort(key=lambda p: (name_order(p[2].text), col.nodes[p[0]].key))
        self._contacts = [side for _, _, side in contacts]
        self._throws = [throw_of(side.rec, side.name, side.nc)[:2] for side in self._contacts]
        # The device of each contact that is closed only while the coil of the device has power.
        coils = [coil_of(side.rec, side.name) for side in self._contacts]
        self._pulled = [
            id(coil[0]) if coil and spots <= coil[2] else None
            for coil, (_, spots) in zip(coils, self._throws, strict=True)
        ]
        self._bit = {(a, b): 1 << i for i, (a, b, _) in enumerate(contacts)}
        self._into: dict[int, list[_Feed]] = {}
        # The nodes that a conductor leads to from each node.
        self._after: dict[int, list[int]] = {}
        # The last way of each branch of an `Or`, by the node where the branches meet.
        self._branches: dict[int, list[_Feed]] = {}
        ends = {n for c in col.connections if c.kind == "or" for n in (c.a, c.b)}
        for start, end in rows:
            if end in ends:
                self._branches.setdefault(self._node(end), []).append(_Feed(self._node(start)))
        # The current of a `.pin()` on an output runs to the point that it names.
        pinned = [(b, a) if b in out else (a, b) for a, b in pinned]
        for start, end in [*rows, *pinned]:
            self._add(end, _Feed(self._node(start)))
        for a, b, side in poles:
            feed = _Feed(self._node(a), side, bit=self._bit.get((a, b), 0))
            self._add(b, feed)
            if b in ends:
                self._branches.setdefault(self._node(b), []).append(feed)
        # The ways that run with the current. The others follow a wire or a part backward.
        self._onto = {at: [*dict.fromkeys(feeds)] for at, feeds in self._into.items()}
        self._wires = [c for c in col.connections if c.kind in ("row", "or", "pin", "feed")]
        self._wires += [replace(c, a=c.b, b=c.a) for c in self._wires if c.decl is not None]
        for end, start in pinned:
            self._add(end, _Feed(self._node(start)))
        for a, b, side in poles:
            bit = self._bit.get((a, b), 0)
            self._add(a, _Feed(self._node(b), side, forward=False, bit=bit))

    def _add(self, end: int, feed: _Feed) -> None:
        """Note that *feed* leads to *end*, unless both are one node."""
        if self._node(end) != feed.start:
            self._into.setdefault(self._node(end), []).append(feed)
            if feed.side is None:
                self._after.setdefault(feed.start, []).append(self._node(end))

    # ── contactors and soft starters ────────────────────────────────────

    def starters_meet(self, terminal: int) -> bool:
        """Say whether two or more starters, and nothing else, feed *terminal*.

        Each starter feeds it from one line. No starter feeds another one of
        them, because joining their load sides would then bypass it.
        """
        place = self._run(terminal)
        if place in self._live or self._fed_from_behind(place):
            return False
        lines: dict[int, set[int]] = {}
        for feed in self._opens.get(place, []):
            if feed.starter is not None and feed.forward:
                lines.setdefault(feed.starter, set()).add(feed.start)
        if len(lines) < 2 or any(len(each) > 1 for each in lines.values()):
            return False
        for starter, (line,) in lines.items():
            behind = self._reach(line)
            feeds = [feed for run in behind - self._live for feed in self._opens.get(run, [])]
            # The poles of one contactor may be in series (`single_phase=True`).
            others = lines.keys() - {starter}
            if place in behind or any(f.forward and f.starter in others for f in feeds):
                return False
        return True

    def _fed_from_behind(self, place: int) -> bool:
        """Say whether a line could feed *place* in another way than through starters that feed it.

        The search follows a starter both ways, with one exception. When a
        starter leads from *place* to a point, the search skips the other
        starters that feed the point. The two are a pair, such as a reversing
        pair, and `contactors-both-on` is the finding about them. The first
        round finds these points, and the second one follows the starters that
        feed any other point. The search skips a way whose contacts are never
        closed together.
        """
        paired = {place}
        for second in (False, True):
            walk = [place]
            needs = {place: 0}  # The contacts that are on every way to a point.
            for at in walk:
                for feed in self._opens.get(at, []):
                    if feed.starter is not None and feed.forward:
                        if at in paired or not second:
                            continue
                    elif feed.starter is not None and not second:
                        paired.add(feed.start)
                    if not self._can_close(way := needs[at] | feed.bit):
                        continue
                    if feed.start in self._live:
                        return True
                    if (less := way & needs.get(feed.start, -1)) != needs.get(feed.start):
                        needs[feed.start] = less
                        walk.append(feed.start)
        return False

    def bypasses(self, one: int, two: int) -> bool:
        """Say whether one of the starters *one* and *two* only bypasses a soft starter.

        The soft starter is the other one, or it stands on the way to the
        other one and to no other contactor. Both ways start from the same
        lines.
        """
        first, second = self._soft_starters(one), self._soft_starters(two)
        return bool(first - second) != bool(second - first) and self._same_lines(one, two)

    def _soft_starters(self, starter: int) -> set[int]:
        """Return the soft starters that current passes on the way to the load side of *starter*.

        One that feeds two contactors is left out. While it runs one motor, a
        bypass of the other motor would connect its output to the lines.
        """
        feeds = [(end, f) for end, each in self._opens.items() for f in each if f.forward]
        runs = {run for _, f in feeds if f.starter == starter for run in self._reach(f.start)}
        found = {starter}
        for soft in {f.starter for end, f in feeds if end in runs - self._live} - {None}:
            behind = {end for end, f in feeds if f.starter == soft}
            if len({f.starter for _, f in feeds if f.start in behind} - {None}) == 1:
                found.add(soft)
        return {id(rec) for rec, _ in self.starters if not rec.contactor} & found

    def _same_lines(self, one: int, two: int) -> bool:
        """Say whether the starters *one* and *two* feed each place that they share from one line.

        The two may start at one point, or a contactor may stand before one of
        them. When contactors can put a starter on either of two lines, the
        two starters must start at one point.
        """
        for feeds in self._opens.values():
            ahead = [
                {f.start for f in feeds if f.forward and f.starter == each} for each in (one, two)
            ]
            if all(ahead) and ahead[0] != ahead[1]:
                lines = {n for runs in ahead for run in runs for n in self._reach(run)}
                if len(lines & self._live) != 1:
                    return False
        return True

    def _reach(self, run: int) -> set[int]:
        """Return *run* and the runs that could feed it, up to the first live one on each way.

        The search goes from the load side of a starter to its line side only.
        """
        found = {run}
        walk = [run]
        for at in walk:
            for feed in [] if at in self._live else self._opens.get(at, []):
                if (feed.starter is None or feed.forward) and feed.start not in found:
                    found.add(feed.start)
                    walk.append(feed.start)
        return found

    # ── sources ─────────────────────────────────────────────────────────

    def refuses(self, rows: Sequence[Connection], terminal: bool) -> bool:
        """Say whether *rows* may not meet at the place they land on, whatever their contacts do.

        Two sides of one supply never meet when every part on the way to them
        is `closed` (`_shorts`). When a contact is in the way, the rows stand,
        and the check `short-when-closed` looks at the contact. A wire also
        never leads past two or more parts in series (`past_parts`).

        At a *terminal*, wires alone must not join two supplies. The rows also
        stay out when a supply reaches some of them only, or when no supply
        reaches them and they come from several points. When starters bring all
        the rows, `starters_meet` decides, unless they come from one pole of a
        starter, or from poles of a contactor on one line.
        """
        place, feeds = self._node(rows[0].b), self._landing(rows)
        if len(feeds) < 2:
            return False
        # A wire of an `Or` can put the start of a row on the place itself.
        feeds = [feed for feed in feeds if feed.start != place]
        others = [*self._beside(place), _Feed(place)] if terminal else []
        if self._shorts([*feeds, *others], place) or self.past_parts(rows):
            return True
        if not terminal or self.starters_meet(rows[0].b):
            return False
        ways = [self._back(feed, place) for feed in feeds]
        sides = [self._sides(way) for way in [*ways, *(self._back(x, place) for x in others)]]
        every = [{*x.values()} for i, x in enumerate(sides) if x or i < len(feeds)]
        if any(each != every[0] for each in every):
            wired = [self._back(x, place, lambda _: False) for x in [*feeds, *others]]
            on = self._sides(set().union(*wired))
            return not all(every) or len({*on.values()}) > 1 and not self._may_share(on)
        # Rows from one pole, such as two fuses after it, start at one point.
        poles = [self._starter_poles(feed, place) for feed in feeds]
        if all(poles) and not set.intersection(*poles):
            # The poles of one contactor close together, and would short two lines.
            lines = {n for on in sides[: len(ways)] for n in on}
            contactors = {pole.side.contactor for each in poles for pole in each if pole.side}
            return len(contactors) > 1 or None in contactors or len(lines) != 1
        # Rows that no source reaches must have a point in common that isn't fed from this place.
        common = set.intersection(*map(set, ways)) if ways else {place}
        return not every[0] and (not common or any(place in way for way in ways))

    @cached_property
    def supplies(self) -> dict[int, tuple[set[int], set[int]]]:
        """The places where parts can join two supplies.

        Each place has the sources, and the nodes that the ways from them
        start from. Two supplies can meet at a place when one way into it
        leads back to one of them and another way to the other, and all the
        contacts on the two ways can be closed together. They meet at an
        earlier place when every way back to both passes it. A source on the
        place itself is a way too. No way leads through a load (`_loads`), and
        nothing meets between two of a neutral, a minus and the earth when wires
        tie them. A part that lands where a wire brings the earth rail has the
        error `earth-rail-circuit`, so that pair is left out.

        The search follows the current. It misses a contact that carries
        current backward, from one load to the next.
        """
        found: dict[int, tuple[set[int], set[int]]] = {}
        contacts = (1 << len(self._contacts)) - 1
        for place, feeds in self._onto.items():
            if len(feeds) < 2 and place not in self._sources:
                continue
            wired = self._sides(self._wired([place])).keys()
            ways = [
                (place, {place: 0}),
                *((x.start, self._back(x, place, skip=self._loads)) for x in feeds),
            ]
            ends = [
                (start, n, supply, way)
                for start, back in ways
                for at, way in back.items()
                for n, supply in self._sources.get(at, {}).items()
            ]
            for (one, a, supply, way), (two, b, other, back) in combinations(ends, 2):
                apart = supply != other and not way & back & ~contacts
                tied = {a, b} <= wired
                if {a, b} <= self._returns:
                    tied = self._wire(a) == self._wire(b)
                earthed = not self._earths.isdisjoint({a, b} & wired)
                if apart and not tied and not earthed and self._can_close((way | back) & contacts):
                    sources, starts = found.setdefault(place, (set(), set()))
                    sources |= {a, b}
                    starts |= {one, two}
        # `contactors-both-on` looks at a place that only starters feed.
        return {at: meets for at, meets in found.items() if not self.starters_meet(at)}

    def _shorts(self, feeds: Iterable[_Feed], place: int) -> bool:
        """Say whether *feeds* bring two sides of one supply to *place* through `closed` parts."""
        near = [self._sides(self._back(feed, place, lambda side: side.closed)) for feed in feeds]
        near.append(self._sides([place]))
        for one, two in combinations(near, 2):
            for a, b in product(one.keys() - two.keys(), two.keys() - one.keys()):
                if one[a] == two[b] and not self._may_share({a, b}):
                    return True
        return False

    def _may_share(self, sources: Iterable[int]) -> bool:
        return may_share(self._nodes[n] for n in sources)

    def place(self, c: Connection) -> int:
        """Return the place that *c* lands on. The wires of an `Or` make its ends one place."""
        return self._node(c.b)

    def rows(self, place: int, starts: Iterable[int]) -> list[Connection]:
        """Return the wires inside *place* and the wires from *starts* to it.

        When there are none, return the wires that lead to the parts before it.
        """
        found: list[Connection] = []
        for at in (walk := [place]):
            wires = [c for c in self._wires if self._node(c.b) == at]
            if at != place:
                found += [replace(c, b=place, line=False) for c in wires]
            else:
                found = [c for c in wires if self._node(c.a) in {place, *starts}]
            if not found:
                walk += {feed.start for feed in self._onto.get(at, [])}.difference(walk)
        return found

    def _landing(self, rows: Sequence[Connection]) -> list[_Feed]:
        """Return each way into the place of *rows*: the rows, and the branches of an `Or` there."""
        branches = self._branches.get(self._node(rows[0].b), [])
        feeds = [_Feed(self._node(c.a)) for c in rows if c.kind != "or"]
        return [*dict.fromkeys([*feeds, *branches])]

    def _beside(self, place: int) -> list[_Feed]:
        """Return each way into *place*, and into what a wire joins to it on the load side.

        A wire that bonds *place* to earth joins no source to it.
        """
        on = [place]
        for at in on:
            after = [n for n in self._after.get(at, []) if frozenset((at, n)) not in self._bonds]
            on += [n for n in after if n not in on]
        found = [_Feed(at) for at in on if at != place and at in self._sources]
        into = [feed for at in on if at not in self._sources for feed in self._into.get(at, [])]
        return found + [feed for feed in into if feed.start not in on]

    def _back(
        self,
        into: _Feed,
        place: int,
        through: Callable[[Side], bool] | None = None,
        skip: Set[_Feed] = frozenset(),
    ) -> dict[int, int]:
        """Return the nodes that lead to *place* through *into*, up to the first source on each way.

        Each node has a bit for each contact and each node that is on every way
        from it. The nodes include *place* itself when a way leads back to it.
        The walk goes through a part from its load side only, and through the
        part of *into* from either side. It stops at a part that states a signal.
        With *through*, it goes only through the parts for which *through*
        returns True, from either side. It goes through no pole in *skip*.
        """
        found: dict[int, int] = {}
        todo = [(into, into.bit)]
        for feed, way in todo:
            if feed in skip:
                continue
            side = feed.side
            forward = feed.forward or feed is into
            if side and not (through(side) if through else forward and not side.signals):
                continue
            way |= 1 << (len(self._contacts) + feed.start)
            less = way & found.get(feed.start, -1)
            if less != found.get(feed.start):
                found[feed.start] = less
                if feed.start != place and feed.start not in self._sources:
                    todo += [(x, less | x.bit) for x in self._into.get(feed.start, [])]
        return found

    def past_parts(self, rows: Sequence[Connection]) -> Past | None:
        """Return the wire among *rows* that leads past two or more parts in series on another one.

        The result is None when there is no such wire, and also when the rows
        short a supply, because the finding is then about the short. The check
        `bypassed` reports a wire past one part.
        """
        place, feeds = self._node(rows[0].b), self._landing(rows)
        if self._shorts(feeds, place):
            return None
        wires = {*self._wired(feed.start for feed in feeds if feed.side is None)} - {place}
        found: list[Past] = []
        for feed in feeds:
            near = [feed.start]
            if feed.side is None:
                near = self._wired(near)
                near += [x.start for at in near for x in self._into.get(at, []) if x.side]
            if starts := self._back(feed, place).keys() & wires - {*self._wired(near)}:
                found.append(self._past(feed, place, starts))
        # The names decide between two rows, so the order of the file doesn't.
        return min(found, key=lambda past: [name_order(x.text) for x in past.parts], default=None)

    def _past(self, into: _Feed, place: int, starts: Set[int]) -> Past:
        """Return the wire from the nearest of *starts*, with the parts from there through *into*."""
        turn = count()
        todo: list[tuple[int, list[str], int, _Feed, tuple[Side, ...]]] = []

        def add(feed: _Feed, parts: tuple[Side, ...]) -> None:
            if feed.side is not None:
                parts = (feed.side, *parts)
            names = [side.text for side in parts]
            heappush(todo, (len(parts), names, next(turn), feed, parts))

        add(into, ())
        seen = {place}
        while True:
            *_, feed, parts = heappop(todo)
            if feed.start in starts:
                return Past(min(self._sources.get(feed.start) or [feed.start]), parts)
            if feed.start not in seen and feed.start not in self._sources:
                seen.add(feed.start)
                for behind in self._into.get(feed.start, []):
                    if behind.forward and not (behind.side and behind.side.signals):
                        add(behind, parts)

    def _wired(self, nodes: Iterable[int]) -> list[int]:
        """Return *nodes* and every node that a wire leads from to one of them."""
        found = [*nodes]
        for at in found:
            into = self._into.get(at, [])
            found += {x.start for x in into if x.side is None}.difference(found)
        return found

    def _starter_poles(self, feed: _Feed, place: int) -> set[_Feed]:
        """Return the main poles of starters with only `carries` parts between them and *place*.

        They are the ones that *feed* leads back to.
        """
        near = self._back(feed, place, lambda side: side.carries)
        poles = [feed, *(x for at in near for x in self._into.get(at, []))]
        return {x for x in poles if x.starter is not None and x.forward}

    def _sides(self, nodes: Iterable[int]) -> dict[int, Hashable]:
        """Return the sources on *nodes*, each with its supply."""
        return {n: supply for at in nodes for n, supply in self._sources.get(at, {}).items()}

    # ── solid-state outputs ─────────────────────────────────────────────

    def parallel(self, rows: Sequence[Connection]) -> Parallel:
        """Return the solid-state outputs that *rows* bring together at the place they land on.

        When an `Or` joins its branches at the place, each branch counts as a
        row. Two rows bring two outputs when each brings one that does not
        also feed the other row. The rows join the two for good when neither
        output has a contact in series that the other lacks.
        """
        place = self._node(rows[0].b)
        feeds = self._landing(rows)
        several = len(feeds) > 1 and len(self._solid(feeds)) > 1
        each = [self._outputs(feed, place) for feed in feeds] if several else []
        fixed: set[frozenset[Side]] = set()
        closing: dict[frozenset[Side], set[int]] = {}
        for (one, behind), (two, others) in combinations(each, 2):
            for a, b in product(one, two):
                if a in others or b in behind:
                    continue
                pair = frozenset((a, b))
                if not one[a].isdisjoint(two[b]):
                    fixed.add(pair)
                ways = closing.setdefault(pair, set())
                ways |= {x ^ y for x, y in product(one[a], two[b]) if self._can_close(x | y)}
        joints = [
            self._joint(_names(pair), ways)
            for pair, ways in closing.items()
            if ways and pair not in fixed
        ]
        joints.sort(key=lambda joint: [name_order(side.text) for side in joint.outputs])
        outputs = _names({side for pair in fixed for side in pair})
        return Parallel(outputs, bool(closing.keys() - fixed), tuple(joints))

    def _solid(self, feeds: Iterable[_Feed]) -> set[Side]:
        """Return each solid-state output on any way back from *feeds*.

        The search of `_outputs` takes longer. An `Or` that one output feeds doesn't need it.
        """
        todo, seen, found = [*feeds], set[int](), set[Side]()
        for feed in todo:
            if feed.side is not None and feed.side.kind == "solid-state":
                found.add(feed.side)
            if feed.start not in seen:
                seen.add(feed.start)
                todo += self._into.get(feed.start, [])
        return found

    def _joint(self, outputs: tuple[Side, ...], ways: set[int]) -> Joint:
        """Return the joint of *outputs*, with the contacts of the shortest of *ways*."""
        way = min(ways, key=lambda way: (way.bit_count(), way))
        on = self._bits(way)
        contacts = tuple(dict.fromkeys(self._contacts[i] for i in on))
        one_mover = len(contacts) > 1 and len({self._throws[i][0] for i in on}) == 1
        mover = contacts[0].rec.named_part(contacts[0].name)[0].tag if one_mover else None
        return Joint(outputs, contacts, any(other & way != way for other in ways), mover)

    def _bits(self, way: int) -> list[int]:
        """Return the index of each contact on *way*, lowest first."""
        return [i for i in range(way.bit_length()) if way >> i & 1]

    def _can_close(self, way: int) -> bool:
        """Say whether all the contacts on *way* can be closed together.

        Two contactors with a mechanical interlock never have both coils pulled in.
        """
        spots: dict[Hashable, frozenset[int]] = {}
        on = {self._pulled[i] for i in self._bits(way)}
        for i in self._bits(way):
            mover, closed = self._throws[i]
            spots[mover] = spots.get(mover, closed) & closed
            if not spots[mover]:
                return False
        return not any(len(on & hosts) > 1 for hosts in self._locked)

    def _outputs(self, into: _Feed, place: int) -> tuple[dict[Side, set[int]], set[Side]]:
        """Return the ways through *into* from each solid-state output, and every output behind it.

        *into* leads to *place*. The first part lists the outputs that come
        first on the way back. A way has a bit for each contact between the
        supply and *place*, both before the output and after it. The search
        for an output avoids *place*. It goes through contacts, fuses,
        breakers, contactors and overloads. It stops at any other part,
        because the build doesn't know what the part does. A diode after each
        output, for example, lets two outputs feed one coil. From an output,
        the search goes on to the supply through every part.

        The search takes the ways with the fewest contacts first. So a way
        that it follows to a node is never replaced by a shorter one.
        """
        met: dict[Side, set[int]] = {}
        fed: dict[Side, set[int]] = {}
        every: set[Side] = set()
        kept: dict[tuple[int, Side | None], list[int]] = {}
        # The count keeps the heap from comparing the nodes and the sides of equal ways.
        turn = count()
        todo: list[tuple[int, int, int, int, Side | None]] = [(0, 0, next(turn), -1, None)]
        while todo:
            _, way, _, node, output = heappop(todo)
            ways = kept.setdefault((node, output), [])
            if len(ways) == _WAYS or any(way & other == other for other in ways):
                continue
            ways.append(way)
            if node in self._sources:
                if output is not None:
                    fed.setdefault(output, set()).add(way)
                continue
            for feed in [into] if node < 0 else self._into.get(node, []):
                side, first = feed.side, output
                if output is None and feed.start == place:
                    continue
                if side is not None and side.kind == "solid-state":
                    if output is None:
                        first = side
                        met.setdefault(side, set()).add(way)
                    elif not feed.forward:
                        continue
                    every.add(side)
                elif side is not None and side.kind is None and not side.carries:
                    if output is None:
                        continue
                needs = way | feed.bit
                if needs == way or self._can_close(needs):
                    heappush(todo, (needs.bit_count(), needs, next(turn), feed.start, first))
        # With no supply drawn, no contact is known to stand before the output.
        return {side: fed.get(side) or ways for side, ways in met.items()}, every
