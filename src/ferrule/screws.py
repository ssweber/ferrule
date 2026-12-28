"""Rewrite the wires that start at a named screw, such as `power(L1["X1"])`.

`without_screws()` runs between `collect()` and the resolver. It finds the
true start of each named screw: the rail, the terminal or the pin that brings
the circuit to it. Then it lets every wire from the screw start there. The
result is the drawing as you would write it without screws, so the resolver
and the checks know nothing about screws. Only the wire list does. `Screws`
says where each wire really starts.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field, replace

from ferrule.collected import JOINING, Collected, Connection, Node, Ret
from ferrule.connect import groups
from ferrule.parts import Pin, Through
from ferrule.project import DeviceRec, Element

_Offer = tuple[int, bool]
"""A node that brings a circuit to a screw, and whether that node is a named screw itself."""


@dataclass(frozen=True, eq=False)
class UnfedScrew:
    """A screw that wires start from and that nothing else connects.

    `element` names the screw, and `node` is its pin. `ring` is True when the
    wires that start at it lead back to it. `backward` is the pole that has
    `node` as its line pin, when a rail or a supply feeds its load pin. A
    breaker with its supply on pin 2 has such a pole. A changeover contact
    has none, because its common is the line pin of two poles.
    `through_switch` is True when that supply comes only from the load side
    of another switch. `neutral` is the name of the neutral when nothing but
    a neutral comes to that load pin, and "" otherwise.
    """

    element: Element
    node: int
    ring: bool = False
    backward: tuple[Pin, Pin] | None = None
    through_switch: bool = False
    neutral: str = ""


@dataclass
class Screws:
    """The drawing without screws, and what the wire list needs to put them back.

    `plain` is the drawing without screws. `starts` maps the order of a wire
    in it to the screw where the wire really starts. `loops` lists the wires
    from a screw back to the pin that brings the circuit to it. `plain` leaves
    those wires out. `rets` lists the groups of tied pins that only a `ret=`
    brings a circuit to, each with the wires that can do it.
    `unfed` lists the screws that nothing connects.
    """

    plain: Collected
    starts: dict[int, int] = field(default_factory=dict)
    loops: list[Connection] = field(default_factory=list)
    rets: list[tuple[frozenset[int], list[Ret]]] = field(default_factory=list)
    unfed: list[UnfedScrew] = field(default_factory=list)


def without_screws(collected: Collected) -> Screws:
    """Return *collected* with each wire from a named screw moved to the screw's true start."""
    if collected.screws:
        return _Tracer(collected).run()
    return Screws(collected)


class _Tracer:
    def __init__(self, col: Collected) -> None:
        self.col = col
        ties = [(c.a, c.b) for c in col.connections if JOINING[c.kind] == "tie"]
        joins = [(c.a, c.b) for c in col.connections if c.kind in ("join", "link")]
        # A body is the pins that mounting or a jumper ties together. A `Joins` or the
        # links of a jumpered run add more pins to it, and the pins are then one whole.
        self.body = groups(ties)
        self.whole = groups([*ties, *joins])
        self.bodies: dict[int, list[int]] = {}
        self.wholes: dict[int, list[int]] = {}
        for node in col.nodes:
            self.bodies.setdefault(self.body(node.index), []).append(node.index)
            self.wholes.setdefault(self.whole(node.index), []).append(node.index)
        rows = [c for c in col.connections if c.kind in ("row", "or")]
        # The pins where a circuit starts. First, the ends of the parts that rows pass or feed.
        lands = {c.b for c in rows if c.line}
        self.own = {end for _, _, end in col.passes} | {b for a, b in col.poles if a in lands}
        # The points that `as` names, and the other starts of rows.
        self.own |= {node for _, node in col.bound}.union(*col.crossed)
        self.own |= {c.a for c in rows if not c.screw}
        self.own -= col.terminals
        # Sources, the ends of cables, and the pins that a finding covers.
        self.own |= {n.index for n in col.nodes if n.source} | col.ports | col.unresolved
        # The terminals that a circuit may come to from a screw.
        self.places = {c.b for c in rows if c.screw} & col.terminals
        links = [(c.a, c.b) for c in col.connections if {c.a, c.b} <= col.terminals]
        joined = groups(links)
        reached = {joined(n) for n in self.places}
        self.places = {n for n in col.terminals - self.own if joined(n) in reached}
        # What brings a circuit to each pin.
        self.rows: dict[int, list[_Offer]] = {}
        self.pins: dict[int, list[_Offer]] = {}
        self.asked: dict[int, list[Ret]] = {}
        for c in rows:
            self.rows.setdefault(c.b, []).append((c.a, c.screw))
        for c in col.connections:
            if c.kind == "pin":
                self.pins.setdefault(c.b, []).append((c.a, c.screw))
        for run in col.runs:
            for name in run.pins:
                pin = col.pin(run.decl.device, name)
                self.pins.setdefault(pin, []).append((run.target, run.screw))
        for ret in col.rets:
            self.asked.setdefault(self.whole(ret.connection.b), []).append(ret)
        # The true start of each body.
        self.start: dict[int, int] = {}
        self.dead: set[int] = set()
        # The offer of the `ret=`, for each whole that only a `ret=` brings a circuit to.
        self.by_ret: dict[int, _Offer] = {}
        self.unfed: list[UnfedScrew] = []

    def run(self) -> Screws:
        col = self.col
        self._trace()
        out = Screws(col, unfed=self.unfed)
        connections: list[Connection] = []
        for c in col.connections:
            start = self._start(c.a) if c.screw else c.a
            if start != c.a and self.body(start) == self.body(c.b):
                out.loops.append(c)
                continue
            connections.append(self._moved(c, out))
        kept: list[Ret] = []
        feeds: dict[int, list[Ret]] = {}
        for ret in col.rets:
            c = ret.connection
            feeder = self._offer(ret) == self.by_ret.get(self.whole(c.b))
            if feeder:
                feeds.setdefault(self.whole(c.b), []).append(ret)
            # Skip a `ret=` that names a screw when something else brings the same circuit
            # to the pin. If it stayed, the resolver could choose it over the wire that
            # feeds the ring.
            if feeder or not c.screw or self._start(c.a) != self.start.get(self.body(c.b)):
                kept.append(replace(ret, connection=self._moved(c, out)))
        out.rets = [(frozenset(self.wholes[at]), rets) for at, rets in feeds.items()]
        dead = {node for _, node in col.screws if self.body(node) in self.dead}
        started = self._started()
        out.plain = replace(
            col,
            connections=connections,
            runs=[
                replace(run, target=self._start(run.target)) if run.screw else run
                for run in col.runs
            ],
            rets=kept,
            starts=[*col.starts, *(el for el, _, _ in started)],
            passes=[*col.passes, *started],
            steps=[*col.steps, *((a, load) for _, a, load in started)],
            unresolved=col.unresolved | dead,
            screws=[],
            grounds=None,
        )
        return out

    def _start(self, node: int) -> int:
        """Return the true start of *node*, or *node* itself if nothing brings a circuit to it."""
        return self.start.get(self.body(node), node)

    def _moved(self, c: Connection, out: Screws) -> Connection:
        """Return *c* from its true start, and note in *out* where it really starts."""
        start = self._start(c.a) if c.screw else c.a
        if start == c.a:
            return c
        out.starts[c.order] = c.a
        line = c.line and not {start, c.b} <= self.col.terminals
        return replace(c, a=start, line=line, screw=False)

    def _offer(self, ret: Ret) -> _Offer:
        """Return the node that *ret* names: the output pin of a labeled supply."""
        c = ret.connection
        supply_of = self.col.nodes[c.a].supply_of
        return (c.a if supply_of is None else supply_of, c.screw)

    # ── true starts ─────────────────────────────────────────────────────

    def _trace(self) -> None:
        """Find the true start of every named screw.

        The tracer judges a body after it has judged everything that could
        bring a circuit to it. Bodies that wait for each other are a ring. In a
        ring, what the bodies bring to each other counts only if something
        else brings a circuit to one of them. All bodies that are ready are
        judged by the same results, so their order changes nothing.
        """
        col = self.col
        todo = {self.body(node) for _, node in col.screws}
        todo |= {self.body(ret.connection.b) for ret in col.rets if ret.connection.screw}
        todo |= {self.body(node) for node in self.places}
        offers = {at: self._offers(at) for at in todo}
        while todo:
            found = {at: self._judge(offers[at]) for at in todo}
            ready = {at for at in todo if not found[at][0]}
            if not ready:
                ready = self._rings({at: found[at][0] for at in todo}, found)
            for at in ready:
                _, level, best = found[at]
                if best is None:
                    self.dead.add(at)
                    if not any(offers[at]):
                        self._report({n for n in self.wholes[self.whole(at)]}, ring=False)
                    continue
                self.start[at] = self._start(best[0]) if best[1] else best[0]
                if level == len(offers[at]) - 1:
                    self.by_ret[self.whole(at)] = best
            todo -= ready

    def _offers(self, at: int) -> list[list[_Offer]]:
        """Return what can bring a circuit to the body *at*, what counts most first.

        The body's own pins come before the pins that the device joins to
        it. A `ret=` comes last, because its wire lands only on pins that
        nothing else places.
        """
        mine = self.bodies[at]
        mates = [n for n in self.wholes[self.whole(at)] if n not in mine]
        levels: list[list[_Offer]] = []
        for pins in (mine, mates):
            levels.append([(n, False) for n in pins if n in self.own])
            for wires in (self.rows, self.pins):
                levels.append([offer for n in pins for offer in wires.get(n, ())])
        levels.append([self._offer(ret) for ret in self.asked.get(self.whole(at), ())])
        return [
            [(n, s) for n, s in level if n in self.own or self.whole(n) != self.whole(at)]
            for level in levels
        ]

    def _judge(self, offers: list[list[_Offer]]) -> tuple[set[int], int, _Offer | None]:
        """Return the bodies that *offers* wait for, and the best offer so far with its level."""
        nodes = self.col.nodes
        waits: set[int] = set()
        for level, some in enumerate(offers):
            traced = {n: self.body(n) for n, screw in some if screw or n in self.places}
            good = [o for o in some if o[0] not in traced or traced[o[0]] in self.start]
            if good:
                return (
                    waits,
                    level,
                    min(
                        good,
                        key=lambda o: (
                            nodes[self._start(o[0]) if o[1] else o[0]].key,
                            o[1],
                            nodes[o[0]].key,
                        ),
                    ),
                )
            waits |= set(traced.values()) - self.dead
        return waits, len(offers), None

    def _rings(
        self, waits: dict[int, set[int]], found: dict[int, tuple[set[int], int, _Offer | None]]
    ) -> set[int]:
        """Return the bodies to judge, when each body that is left waits for another one.

        Judge only the rings that wait for nothing outside. In each one, judge
        the bodies that have the best offer from outside. A ring with no such
        offer is dead.
        """
        after = {at: _follow(waits, at) for at in waits}
        ready: set[int] = set()
        for at in waits:
            ring = after[at]
            if at not in ring or any(at not in after[other] for other in ring):
                continue
            best = min(found[other][1] for other in ring)
            ready |= {other for other in ring if found[other][1] == best}
            if all(found[other][2] is None for other in ring) and at == min(ring):
                self._report({n for other in ring for n in self.bodies[other]}, ring=True)
        return ready

    def _report(self, pins: set[int], *, ring: bool) -> None:
        """List the first of the named screws among *pins* as a screw that nothing connects."""
        named = [(el, node) for el, node in self.col.screws if node in pins]
        have = {screw.node for screw in self.unfed}
        if named and not have & {node for _, node in named}:
            nodes = self.col.nodes
            el, node = min(named, key=lambda s: (_spot(s[0]), nodes[s[1]].key))
            pole = self._reversed(el.device, node)
            load = None if pole is None else self.col.pin(el.device, pole[1].name)
            certain = load is None or bool(self._feeds(load, certain=True))
            feeds = [] if load is None else self._feeds(load)
            rails = [n.rail for n in feeds if n.rail is not None and n.rail.neutral]
            only = bool(rails) and len(rails) == len(feeds)
            neutral = " and ".join(rail.name for rail in rails) if only else ""
            self.unfed.append(UnfedScrew(el, node, ring, pole, not certain, neutral))

    def _reversed(self, rec: DeviceRec, node: int) -> tuple[Pin, Pin] | None:
        """Return the pole of *rec* that starts at *node*, when its load side is the one that is fed."""
        poles = [
            (line, load)
            for part in rec.parts.values()
            if isinstance(part, Through) and not part.symmetric
            for line, load in (*part.poles, *part.nc)
            if self.col.pin(rec, line.name) == node
        ]
        # The common of a changeover contact starts two poles.
        if len(poles) == 1 and self._feeds(self.col.pin(rec, poles[0][1].name)):
            return poles[0]
        return None

    def _feeds(self, node: int, *, certain: bool = False) -> list[Node]:
        """Return each rail that is no earth rail, and each supply, that brings a circuit to *node*.

        The circuit may come through other switches, and through each one from
        either side. So the second of two breakers has its supply on the load
        side when the first one is the wrong way round too. The common of a
        changeover contact starts two poles, and a circuit that comes to one
        of them never goes on through the other. With *certain*, leave out a
        circuit that comes from the load side of a switch.
        """
        col = self.col
        after: dict[int, set[int]] = {}
        starts = [(pin, n) for by in (self.rows, self.pins) for pin in by for n, _ in by[pin]]
        lines = Counter(line for line, _ in col.poles)
        through = [(line, load) for line, load in col.poles if lines[line] == 1]
        if not certain:
            through += [(load, line) for line, load in col.poles]
            through += [(end, a) for _, a, end in col.passes]
        for b, a in [*starts, *through]:
            after.setdefault(self.whole(b), set()).add(self.whole(a))
        at = self.whole(node)
        reached = {at, *_follow(after, at)}
        return [
            n
            for n in col.nodes
            if (n if n.supply_of is None else col.nodes[n.supply_of]).source
            and n.index not in col.earth
            and self.whole(n.index) in reached
        ]

    # ── fed parts ───────────────────────────────────────────────────────

    def _started(self) -> list[tuple[Element, int, int]]:
        """Return the fed parts that named screws start from, with the two ends of the pole.

        `power(FU1["2"])` starts from the fuse, as `power(FU1)` does. So does a
        screw that is joined to 2 in the fuse, or on a part mounted on it.
        """
        col = self.col
        feeds = {id(el) for el in col.feeds}
        fed = [(el, a, end) for el, a, end in col.passes if id(el) in feeds]
        found: list[tuple[Element, int, int]] = []
        for el, node in col.screws:
            at = self.body(self._start(node))
            for feed, a, end in fed:
                part = feed.device.parts.get(feed.part or "")
                ends = [end, *(b for line, b in col.poles if line == a)]
                load = next((b for b in ends if self.body(b) == at), None)
                if not isinstance(part, Through) or load is None:
                    continue
                nc = feed.nc if load == end or not part.nc else not feed.nc
                found.append((replace(feed, nc=nc, where=el.where, written=el.written), a, load))
                break
        return found


def _spot(el: Element) -> tuple[str, int, int]:
    return (el.where.file, el.where.line, el.where.col)


def _follow(after: dict[int, set[int]], start: int) -> set[int]:
    """Return what *after* leads to from *start*. It has *start* only if a ring leads back to it."""
    seen: set[int] = set()
    queue = [start]
    for node in queue:
        more = after.get(node, set()) - seen
        seen |= more
        queue += more
    return seen
