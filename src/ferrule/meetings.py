"""Judge the rows that bring a circuit to one place, before the resolver joins them.

This is the first step of the resolver (resolve.py). A row that lands on the
line side of a part, or on a terminal, brings a circuit there. `meetings()`
leaves out the rows that would join two different circuits, and returns a
`Meetings`. The next steps start from the connections in `Meetings.kept`.

When two different circuits reach the same line-side pins, none of these
rows lands on those pins, and `meets` lists the rows, for a check to report.
For rows that end on a load, an input or a terminal, and for the branches of
an `Or`, feeders.py says which may not meet.

`feed()` rows from different contactors may meet, and a soft starter counts
as a contactor here. Those rows stand, and `shared` lists the elements that
they end on.

A terminal starts no circuit of its own. Terminals that a comb or a row joins
are judged as one place, and the one circuit that reaches the place goes on
from it. Rows from different contactors may meet at such a place too. When
the rows of a place that stands lead back to one wire, by different paths
through parts, `paths_meet` lists them, unless every row that reaches the
place is a branch of one `Or`. A jumper row between two terminals does not
reach the place. When rows that stand join two solid-state outputs while some
contacts are closed, `outputs_meet` lists them.
"""

from __future__ import annotations

from collections.abc import Iterator, Mapping, Sequence, Set
from dataclasses import dataclass, field
from itertools import islice

from ferrule.bonds import is_bond
from ferrule.collected import DRAWN, JOINING, Collected, Connection
from ferrule.feeders import Feeders, Parallel
from ferrule.groups import UnionFind, name_at, point_at
from ferrule.model import Meet, OtherStart, OutputsMeet, PathsMeet, Way
from ferrule.project import RecordedProject

# A finding lists this many paths at most for each part that feeds the place.
_PATHS = 4


@dataclass(eq=False)
class Meetings:
    """The connections that stand after `meetings()` judged the rows, and the lists for the checks.

    `kept` are the connections without the rows of `meets`, in source order.
    `covered` holds the pins that lose a connection with those rows. A
    finding reports the rows, so the pins need no other finding. `Model`
    explains the other lists.
    """

    kept: list[Connection]
    covered: set[int] = field(default_factory=set)
    meets: list[Meet] = field(default_factory=list)
    paths_meet: list[PathsMeet] = field(default_factory=list)
    outputs_meet: list[OutputsMeet] = field(default_factory=list)
    supplies_meet: dict[Meet, set[int]] = field(default_factory=dict)
    shared: set[int] = field(default_factory=set)


def meetings(
    project: RecordedProject,
    col: Collected,
    joined: Mapping[int, int],
    groups: Sequence[Sequence[int]],
) -> Meetings:
    """Return which rows of *col* stand, and what they bring together.

    *joined* maps each Source pin that a device joins inside to the first pin
    of its group. *groups* are the groups of pins that mounting, jumpers and
    `Joins` tie together, with a `Joins` in each.
    """
    return _Judge(project, col, joined, groups).run()


class _Judge:
    def __init__(
        self,
        project: RecordedProject,
        col: Collected,
        joined: Mapping[int, int],
        groups: Sequence[Sequence[int]],
    ) -> None:
        self.col = col
        self.nodes = col.nodes
        self.joined = joined
        self.groups = groups
        self.feeders = Feeders(project, col)
        self.found = Meetings(col.connections)

    def run(self) -> Meetings:
        """Judge the rows place by place, and return which connections stand.

        The rows that end on one pin of a load or an input come first, and
        the branches of each `Or` that no terminal is on. They are left out
        when `Feeders.refuses` says so, or when they would wire two outputs
        of sensors or PLCs in parallel for good.

        The drawing without its line-side rows comes next. Starts that it
        puts on one point are one circuit. A `.pin()`, a `ret=` or a `Joins`
        joins nothing here, so a wrong one can't make two circuits look like
        one. Only the joined screws of one supply output are one point from
        the start. Each place where line-side rows land is then judged
        alone. When one circuit reaches it, its rows stand. When two or more
        reach it, none of its rows does, unless `_from_starters` allows
        them all.
        """
        col = self.col
        drawn = [c for c in col.connections if c.kind in DRAWN and not is_bond(col, c)]
        body = UnionFind(self.joined, [c for c in drawn if JOINING[c.kind] == "tie"])
        loads: dict[int, list[Connection]] = {}
        ors: dict[int, list[Connection]] = {}
        # `_terminals` judges an `Or` that has a branch on a terminal.
        landed = {self.feeders.place(c) for c in drawn if c.line and c.b in col.terminals}
        for c in drawn:
            if c.kind == "row" and not c.line and c.b not in col.terminals:
                loads.setdefault(body.find(c.b), []).append(c)
            elif c.kind == "or" and self.feeders.place(c) not in landed:
                ors.setdefault(self.feeders.place(c), []).append(c)
        for _, ends in [*sorted(loads.items()), *sorted(ors.items())]:
            parallel = self.feeders.parallel(ends)
            if parallel.fixed or self.feeders.refuses(ends, terminal=False):
                # Each row counts as a circuit of its own, unless two start at one place.
                circuits = tuple(body.find(c.a) for c in ends)
                past = self.feeders.past_parts(ends)
                self.found.meets.append(Meet(tuple(ends), circuits, (), parallel.fixed, True, past))
            elif parallel.joints:
                self.found.outputs_meet.append(OutputsMeet(tuple(ends), parallel.joints))
        out = {id(c) for meet in self.found.meets for c in meet.rows}
        drawn = [c for c in drawn if id(c) not in out]
        rows = [c for c in drawn if c.line and c.b not in col.terminals]
        rest = [c for c in drawn if not c.line]
        point = UnionFind(self.joined, rest)
        starts = self._starts(rest)
        circuit, inside = self._joined_starts(rest, point, starts)
        own = self._own_starts(rows, rest, point, starts)
        ways = self._ways(rows)
        landed_on, circuit = self._terminals([c for c in drawn if c.line], rest, circuit, ways)
        for n in landed_on:
            own.setdefault(point.find(n), n)
        for landed, pins in self._places(rows, point, body, own):
            start = own.get(point.find(landed[0].b))
            others = [] if start is None else [(start, pins)]
            joined = {n for pin in pins for n in inside.get(pin, ())} - pins
            others += [(n, frozenset({n})) for n in sorted(joined)]
            meet = Meet(
                tuple(landed),
                tuple(circuit.find(c.a) for c in landed),
                tuple(OtherStart(circuit.find(n), n, at) for n, at in others),
            )
            if len({*meet.numbers, *(other.circuit for other in meet.others)}) > 1:
                if self._from_starters(meet):
                    self.found.shared |= {id(c.element) for c in landed}
                else:
                    self.found.meets.append(meet)
        self.found.shared -= {id(c.element) for meet in self.found.meets for c in meet.rows}
        self._supplies(body)
        if self.found.meets:
            self._leave_out({id(c) for meet in self.found.meets for c in meet.rows})
        return self.found

    def _supplies(self, body: UnionFind) -> None:
        """Fill `supplies_meet` from `Feeders.supplies`, for each place where every row stands.

        The check `wrong-test-output` reports test outputs at an input of their own relay.
        """
        out = {self.feeders.place(c) for meet in self.found.meets for c in meet.rows}
        for at, (sources, starts) in sorted(self.feeders.supplies.items()):
            rec, pin = self.nodes[at].device, self.nodes[at].pin
            if rec is not None and all(self.nodes[n].device is rec for n in sources):
                inputs = {name for channel in rec.channels for name in channel}
                if pin in {rec.parts[name].pin_names[0] for name in inputs}:
                    continue
            if rows := [] if at in out else self.feeders.rows(at, starts):
                circuits = tuple(body.find(c.a) for c in rows)
                self.found.supplies_meet[Meet(tuple(rows), circuits, (), decided=True)] = sources

    def _terminals(
        self,
        drawn: list[Connection],
        rest: list[Connection],
        first: UnionFind,
        ways: list[Way],
    ) -> tuple[list[int], UnionFind]:
        """Judge the rows that bring a circuit to a terminal.

        Return the terminals that the rows which stand land on, and the
        circuits of *first* with those rows joined.

        Terminals that a comb or a row joins are one place. The rows of a
        place stand when they bring one circuit, when only contactors and soft
        starters feed the place (`Feeders.starters_meet`), or when
        `Feeders.refuses` finds nothing against them. A place that stands is
        joined to its rows. That can make two other rows one circuit, so this
        repeats until nothing changes. A place where parts can join two
        supplies stands too, but it makes no rows one circuit. The rows of
        every other place are left out. So are rows that wire two outputs in
        parallel for good.

        When the rows bring different circuits that lead back to one wire
        (`_paths`), the place goes into `paths_meet`, unless every row that
        reaches the place comes from one `Or` (`one_or`), or the paths are one
        contact (`PathsMeet.one_contact`). A place that joins two outputs
        while some contacts are closed goes into `outputs_meet` instead.

        A wire of an `Or` that touches a terminal joins two circuits only
        when the rows of that terminal's place are joined. Otherwise the
        wire could make two rows look like one circuit when only the place
        itself would connect them.
        """
        terminals = self.col.terminals
        # An `Or` that joins two terminals is a drawn parallel, so it does not make them
        # one place.
        links = [c for c in rest if c.kind != "or" and c.a in terminals and c.b in terminals]
        place = UnionFind(self.joined, links)
        landed: dict[int, list[Connection]] = {}
        for c in drawn:
            if c.b in terminals:
                landed.setdefault(place.find(c.b), []).append(c)
        ors = [c for c in rest if self._or_at_terminal(c)]

        def join(circuit: UnionFind, passed: Set[int], left: Set[int]) -> None:
            for at in passed:
                for c in landed[at]:
                    circuit.union(c.a, at)
            for c in ors:
                if not {place.find(n) for n in (c.a, c.b) if n in terminals} & left:
                    circuit.union(c.a, c.b)

        def one_or(at: int) -> bool:
            """Say whether every row that reaches the place comes from one `Or`.

            A row reaches the place when it lands on the place. A wire that
            joins the branches of an `Or` reaches the place when one of its
            ends is on the place. A wire of an `Or` that joins two terminals
            of the place also reaches it. A row outside any `Or` that only
            joins two terminals is a jumper row. It does not reach the place.
            A comb does not either.
            """
            rows = [
                *landed[at],
                *(c for c in links if c.row_or is not None and place.find(c.a) == at),
                *(c for c in ors if at in (place.find(c.a), place.find(c.b))),
            ]
            tops = {c.row_or for c in rows}
            return len(tops) == 1 and None not in tops

        # An `Or` can join two of the places, and its branches then meet once.
        whole: dict[int, list[int]] = {}
        for at, rows in landed.items():
            whole.setdefault(self.feeders.place(rows[0]), []).append(at)
        parallel: dict[int, Parallel] = {}
        for each in whole.values():
            found = self.feeders.parallel([c for at in each for c in landed[at]])
            parallel.update(dict.fromkeys(each, found))
        # Rows of one circuit can still meet another line on a branch of an `Or`.
        fixed = {
            at
            for at, rows in landed.items()
            if parallel[at].fixed or self.feeders.refuses(rows, terminal=False)
        }
        starters = {at for at in landed if self.feeders.starters_meet(landed[at][0].b)}
        wrong = {at for at, rows in landed.items() if self.feeders.refuses(rows, terminal=True)}
        soft = {at for at in landed if self.feeders.place(landed[at][0]) in self.feeders.supplies}
        soft -= fixed | wrong
        stand = landed.keys() - wrong - soft
        circuit, refused, met = first.copy(), set(landed), set[int]()
        while judged := refused - fixed:
            one = {at for at in judged if len({circuit.find(c.a) for c in landed[at]}) == 1}
            passed = one or judged & starters or judged & stand
            if not passed:
                break
            if not one and not judged & starters:
                met |= passed
            refused -= passed
            join(circuit, passed, refused)
        # The branches of one `Or` already say that they are one circuit, so they get no warning.
        # One place gets one finding, so `outputs_meet` takes the place of this list. When the
        # contacts between the outputs can never be closed together, there is nothing to warn of.
        for at in sorted(met):
            meet = self._paths(landed[at], first, circuit, ways, parallel[at])
            said = meet and (meet.outputs or one_or(at) or meet.one_contact)
            if meet and not (said or parallel[at].joints):
                self.found.paths_meet.append(meet)
        for key, each in sorted(whole.items()):
            # The branches of the `Or` that end at a device.
            wires = [c for c in rest if c.kind == "or" and not self._or_at_terminal(c)]
            wires = [c for c in wires if self.feeders.place(c) == key]
            rows = (*(c for at in each for c in landed[at]), *wires)
            found = parallel[each[0]]
            out = [at for at in each if at in refused - soft]
            # Rows that are left out bring no outputs together, but the wires of the `Or` can.
            if found.joints and (wires or not out):
                self.found.outputs_meet.append(OutputsMeet(rows, found.joints))
            if found.fixed or out:
                if not found.fixed:
                    rows = (*(c for at in out for c in landed[at]), *wires)
                circuits = tuple(circuit.find(c.a) for c in rows)
                past = self.feeders.past_parts(rows)
                self.found.meets.append(Meet(rows, circuits, (), found.fixed, True, past))
        return sorted(c.b for at in landed.keys() - refused for c in landed[at]), circuit

    def _ways(self, rows: list[Connection]) -> list[Way]:
        """Return every way that current can come to a node, apart from the rows on terminals.

        *rows* land on the line side of a part. A `.pin()` brings current to
        its pin from the point that it names. A way has a name when it comes
        through a part. A loop transmitter has neither a name nor a start,
        because no other row may meet its signal.
        """
        col = self.col
        ways = [Way(n.index) for n in self.nodes if n.source or n.kind == "supply"]
        for a, b in col.poles:
            side = self.feeders.sides[frozenset((a, b))]
            solid = side.kind == "solid-state"
            way = Way(b, a, side.text, solid, side.contactor, side.carries)
            ways.append(Way(b) if side.signals else way)
        for c in col.connections:
            if JOINING[c.kind] == "judged":
                ways.append(Way(c.b, c.a))
                if c.kind == "link":
                    ways.append(Way(c.a, c.b))
        ways += [Way(c.b, c.a) for c in rows]
        return sorted(ways, key=lambda w: (w.name, w.to, -1 if w.start is None else w.start))

    def _paths(
        self,
        rows: list[Connection],
        first: UnionFind,
        joined: UnionFind,
        ways: list[Way],
        parallel: Parallel,
    ) -> PathsMeet | None:
        """Return how *rows* lead back to one wire through parts, or None if they don't.

        *joined* are the points with the rows joined at their place. The trace
        starts at the place and follows every way back, to the nearest wire
        that all of them reach. It never goes through the place itself, so
        what the rows join there is no evidence. A way that leads back to the
        place is a contact that the rows short.
        """
        at = joined.find(rows[0].b)
        # Two rows that land on one pin from one point are one way.
        into: dict[int, dict[tuple[int | None, Way | None], None]] = {}
        for way in ways:
            start = None if way.start is None else joined.find(way.start)
            into.setdefault(joined.find(way.to), {})[start, way if way.name else None] = None
        ends = into.get(at, {})
        own = {first.find(way.to) for _, way in ends if way}
        if not all(way for _, way in ends) or not {first.find(c.a) for c in rows} <= own:
            return None

        def between(wire: int) -> set[int | None]:
            """Return the points from the place back to *wire*, or nothing if it fails."""
            seen: set[int | None] = {at}
            walk = [at]
            for node in walk:
                starts = {start for start, _ in into.get(node, {})}
                if not starts or starts & {None, at}:
                    return set()
                walk += [n for n in starts - seen if n is not None and n != wire]
                seen |= starts
            # Behind the wire, a way from the place would make a ring.
            behind = [wire]
            for node in behind:
                behind += {n for n, _ in into.get(node, {}) if n is not None} - {*behind}
            return seen if wire in seen and at not in behind else set()

        def back(node: int, path: tuple[Way, ...], seen: Set[int]) -> Iterator[tuple[Way, ...]]:
            if node == wire:
                yield path
                return
            for start, way in into[node]:
                if start is not None and start not in seen:
                    yield from back(start, (way, *path) if way else path, seen | {start})

        wires = {start for found in into.values() for start, _ in found if start is not None}
        near = {n: points for n in wires - {at} if (points := between(n))}
        if not near:
            return None
        wire = min(near, key=lambda n: len(near[n]))
        paths: set[tuple[Way, ...]] = set()
        more = False
        for start, way in ends:
            assert start is not None and way is not None
            some = list(islice(back(start, (way,), frozenset((at, start))), _PATHS + 1))
            if not some:
                return None
            more |= len(some) > _PATHS
            paths.update(some[:_PATHS])
        each = not more and all(any(way.solid for way in path) for path in paths)
        outputs = parallel.apart and each
        pins = [way.to for way in ways if joined.find(way.to) == wire]
        name = name_at(point_at(self.col, joined, [wire], pins))
        nodes = [self.nodes[n] for n in pins or [wire]]
        begin = min(nodes, key=lambda n: (n.shown != name, n.kind != "rail", n.key)).index
        return PathsMeet(tuple(rows), name, begin, frozenset(paths), more, outputs)

    def _or_at_terminal(self, c: Connection) -> bool:
        """Say whether *c* is a wire of an `Or` with an end on a terminal."""
        return c.kind == "or" and not self.col.terminals.isdisjoint((c.a, c.b))

    def _from_starters(self, meet: Meet) -> bool:
        """Say whether the rows of *meet* are `feed()` rows from several starters, and nothing else.

        A starter is a contactor or a soft starter. Every row lands on the
        same pin, and no two start at one point. The rows pass when they
        would pass at terminals (`Feeders.starters_meet`) on every pole of
        the part.

        That rule also looks past an overload that the rows feed, and refuses
        a contact there that could lead back to a line, such as the one of a
        push-to-test lamp. So rows pass as well when each starts at a main
        pole of another starter, and nothing else is on the load pins of that
        starter. The mounting of the part that the row feeds doesn't count.
        """
        col, rows = self.col, meet.rows
        feeds = {id(el) for el in col.feeds}
        if len({c.b for c in rows}) > 1 or not all(id(c.element) in feeds for c in rows):
            return False
        if any(other.circuit not in meet.numbers for other in meet.others):
            return False
        lines = {c.b for c in col.connections if c.line and c.element is rows[0].element}
        if len({*meet.numbers}) == len(rows) and all(map(self.feeders.starters_meet, lines)):
            return True
        fed = self.nodes[rows[0].b].device
        every = [*col.connections, *(ret.connection for ret in col.rets)]
        used: set[int] = set()
        for row in rows:
            starters = self.feeders.starters
            rec, pins = next((item for item in starters if row.a in item[1]), (None, set()))
            if rec is None:
                return False
            used.add(id(rec))
            for c in every:
                mount = c.kind == "mount" and fed in (self.nodes[n].device for n in (c.a, c.b))
                if pins & {c.a, c.b} and c.element is not row.element and not mount:
                    return False
        return len(used) == len(rows)

    def _own_starts(
        self, rows: list[Connection], rest: list[Connection], point: UnionFind, starts: set[int]
    ) -> dict[int, int]:
        """Return the first start on each point that has one, by the node that stands for the point.

        Poles in a ring can lead a row back to the pins that it lands on.
        That is the row's own circuit, so such a point has no start.
        """
        own: dict[int, int] = {}
        for n in sorted(starts, key=lambda n: self.nodes[n].key):
            own.setdefault(point.find(n), n)
        for at in {point.find(c.b) for c in rows} & set(own):
            pins = {n.index for n in self.nodes if point.find(n.index) == at}
            if not pins & self._starts(rest, pins):
                del own[at]
        return own

    def _places(
        self, rows: list[Connection], point: UnionFind, body: UnionFind, own: dict[int, int]
    ) -> list[tuple[list[Connection], frozenset[int]]]:
        """Return the line-side rows that land on each place, with the pins of the place.

        A place is the pins that mounting or a device's jumper ties together.
        A point that no circuit starts on is one place, whatever joins its
        pins.
        """
        places: dict[frozenset[int], list[Connection]] = {}
        for c in rows:
            same = body if point.find(c.b) in own else point
            at = same.find(c.b)
            pins = frozenset(n.index for n in self.nodes if same.find(n.index) == at)
            places.setdefault(pins, []).append(c)
        return [(landed, pins) for pins, landed in sorted(places.items(), key=lambda p: min(p[0]))]

    def _leave_out(self, out: set[int]) -> None:
        """Drop the rows in *out*, and mark the pins that lose a connection as covered."""
        self.found.kept = [c for c in self.col.connections if id(c) not in out]
        tied = UnionFind(self.joined, [c for c in self.found.kept if _inside(c)])
        ends = {n for meet in self.found.meets for n in meet.ends}
        lost = {tied.find(c.b) for meet in self.found.meets for c in meet.rows}
        self.found.covered.update(
            n.index
            for n in self.nodes
            if n.kind == "pin" and (n.index in ends or tied.find(n.index) in lost)
        )

    def _starts(self, rest: list[Connection], without: Set[int] = frozenset()) -> set[int]:
        """Return the nodes that a circuit starts at.

        They are the rails, the supply names, the Source pins, and the load
        pin of each pole whose line pin something reaches. A connection that
        no device makes itself reaches a pin. So does a start that is tied to
        the pin. A pole with both pins on one point separates no circuits, so
        no circuit starts at its load pin. The connections of the pins in
        *without* do not count.
        """
        col = self.col
        inside = [c for c in col.connections if _inside(c)]
        tied = UnionFind(self.joined, inside)
        whole = UnionFind(self.joined, [*rest, *inside])
        poles = [(a, b) for a, b in col.poles if whole.find(a) != whole.find(b)]
        starts = {n.index for n in self.nodes if n.source or n.kind == "supply"}
        reached = {n for c in col.connections if not _inside(c) for n in (c.a, c.b)}
        reached |= {ret.connection.b for ret in col.rets} | starts
        reached -= without
        live = {tied.find(n) for n in reached}
        grew = True
        while grew:
            grew = False
            for a, b in poles:
                if b not in starts and tied.find(a) in live:
                    starts.add(b)
                    live.add(tied.find(b))
                    grew = True
        return starts

    def _joined_starts(
        self, rest: list[Connection], point: UnionFind, starts: set[int]
    ) -> tuple[UnionFind, dict[int, list[int]]]:
        """Return the circuits, and the starts that a `Joins` alone would bring to each pin.

        The circuits leave out the wires of an `Or` at a terminal. `_terminals` adds them.
        Starts in one group of tied pins (`resolve._closed`) are one circuit, unless
        *rest* puts pins of the group on different points. A start that no
        connection reaches is on no point of its own, so a `Joins` would put
        it on the point of the other pins of its group.
        """
        col = self.col
        circuit = UnionFind(self.joined, [c for c in rest if not self._or_at_terminal(c)])
        drawn = {n for c in rest for n in (c.a, c.b)}
        reached = {n for c in col.connections if c.kind != "join" for n in (c.a, c.b)}
        inside: dict[int, list[int]] = {}
        for group in self.groups:
            joined = [n for n in group if n in starts]
            if len({point.find(n) for n in group if n in drawn}) < 2:
                for n in joined[1:]:
                    circuit.union(joined[0], n)
            for pin in group:
                inside.setdefault(pin, []).extend(n for n in joined if n not in reached)
        return circuit, inside


def _inside(c: Connection) -> bool:
    """Say whether a device or a strip makes *c* itself: mounting, a jumper, a `Joins` or a bar."""
    return c.kind in ("mount", "jumper", "join", "bar")
