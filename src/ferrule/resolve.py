"""Resolve the collected connections into points, bonds, wires and names.

`resolve()` is the build's second pass. It reads the complete list that
`collect()` returned, so nothing it decides depends on the order of rows,
sheets or declarations. Only derived numbers, new terminal picks and the
wires of a `chain()` follow source order, and a finding's line can depend on it. Before the first step, screws.py moves
each wire from a named screw to the screw's true start. Only step 7 puts
the wires back on their screws. The steps:

1. Meetings. A row that lands on the line side of a part, or on a terminal,
   brings a circuit there. These rows are judged before they are joined, and
   the rows that would join two different circuits are left out
   (meetings.py). Rows, and branches of an `Or`, that feeders.py refuses
   are left out too.
2. Bonds. A connection between an earth rail and a Source part's pin, as
   in `PWS1.pin("-", PE)`, bonds that supply output to earth. So does a
   `.pin()` on a ground terminal, as in `PWS1.pin("-", TB1.PE)`, and the
   last wire of a row that grounds a supply output or a neutral, as in
   `with power(X2), wire(TB2[22]): feed(PE)`, and of a row between two
   earth rails. A bond joins no points.
3. Conflicts. A pin is contested when a `.pin()` claims it and its claims
   name more than one place. The drawing (rows, mounting and device
   jumpers) and the `.pin()`s that claim no contested pin decide where it
   goes. Pins that mounting or a device jumper ties together are judged as
   one pin. A `.pin()` that disagrees with the drawing is left out. When
   only `.pin()`s claim a pin and they disagree, all of them are left out
   and the pin is on no point. A `.pin()` that ties two minus outputs is no
   claim, unless another `.pin()` puts one of them elsewhere (`_without_ties`).
4. Joins. Before any step runs, the resolver closes every tie once:
   mounting, a device's jumper and a `Joins`. Pins that ties connect,
   directly or through other pins, make one group, and each group with a
   `Joins` in it is judged as one pin. So two `Joins` that
   share a pin act as one `Joins` of all their pins. A group's pins are one
   point once something else connects one of them. When other connections
   put them on two points that a row, a `.pin()` or a source places, the
   group's joins are left out and the model lists it in `apart`, for a
   check to report. Source pins that `Joins` put in one group, such as the
   two + screws of a supply, are one source. Every step puts them in one
   group from the start (`UnionFind`), so every step sees them as one
   point. Only the wire list keeps each wire on the screw that its row
   names. A plus pin and a minus pin are never one source.
5. Returns. The steps above read no `ret=`, and no `ret=` removes a
   connection that they kept. Each group of tied pins is judged as one
   pin. The wire that a `ret=` asks for lands only on a Return pin that
   nothing else places. A `.pin()` that names another point stays, and a
   conflict reports it. When the `ret=`s name different points, or the pin
   is tied to another source, no wire lands on the pin, and the model lists
   it in `ret_apart`. Two `ret=` that name two pins of one group of step 4
   name one point. The name that a `ret=` writes on a
   supply output stays on the output's wires, whether or not the `ret=`
   lands.
6. Points: the groups of nodes that the remaining connections join.
7. Wires: one for each remaining connection. The rows' wires come first, in
   source order. The wires of `ret=` come next, in the order of their rows.
   The wires of the declarations come last. Mounting, joins, combs and
   supplied links are not wires. Neither is a row or `.pin()` that mounting
   already makes, or a repeat of a wire. Some rows into a pin that a `.pin()`
   feeds add no wire either. A row or `.pin()` into a pin that a supplied link
   feeds adds no wire when it starts at the run's own feed (`_fed_rows`). A
   row can name two terminals of one bank. The wire between them is a wire,
   although it joins no points. Two wires can join the same two ends, where
   one names a terminal of a bank and the other names only the bank. Then the
   second one is a repeat. A later row of a `chain()` asks for a wire
   from the screw where the row before it lands.
8. Names: a rail or supply name, else the first number written in the rows,
   else the lock's number, else the next free number in source order
   (numbering.py).
9. Terminals: a terminal for each wire on a bank that names no terminal of
   the bank. It is the lock's or a new one (terminals.py).
10. Jumpers: when several devices of one location feed one screw in another,
    jumpers join them in their own location (jumpers.py). This step changes
    only the ends of wires, so it comes after the names and the terminals.
11. Lock: the lines that the lock has when it fits these wires (`lock.settle()`).

The result is a Model, which the checks read. Resolution reports nothing.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Container, Iterable, Mapping
from dataclasses import dataclass, replace
from functools import cached_property
from typing import Any

from ferrule.bonds import is_bond
from ferrule.collected import DRAWN, Collected, Connection, Node, Ret, Run
from ferrule.connect import run_connections
from ferrule.feeders import may_share
from ferrule.findings import Where
from ferrule.groups import UnionFind, name_at, point_at
from ferrule.ids import NodeId
from ferrule.jumpers import join
from ferrule.lock import Lock, locked_wires, settle
from ferrule.meetings import Meetings, meetings
from ferrule.model import (
    Apart,
    Bond,
    Conflict,
    Model,
    ModelLink,
    ModelPoint,
    ModelWire,
    RetApart,
)
from ferrule.numbering import name_points
from ferrule.parts import is_contact_set
from ferrule.places import wire_places
from ferrule.project import DeviceRec, Element, PinDecl, Point, RecordedProject, Switched
from ferrule.screws import Screws, without_screws
from ferrule.terminals import pick

# The connections that a device makes between its own pins, or between its pins and a host's.
_TIES = ("mount", "jumper", "join")


@dataclass(frozen=True, eq=False)
class Claim:
    """A connection that puts *pin* on the point of *far*.

    `rank` is 0 for a connection that the drawing makes and 1 for a `.pin()`.
    When a `.pin()` disagrees with the drawing, the drawing wins.
    """

    pin: int
    far: int
    connection: Connection
    rank: int


@dataclass(frozen=True, eq=False)
class _Group:
    """Pins that ties connect, with at least one `Joins` among the ties (`_closed`).

    `nodes` are the pins, lowest first. `joins` are the connections of the
    `Joins` among them.
    """

    nodes: tuple[int, ...]
    joins: tuple[Connection, ...]


def resolve(project: RecordedProject, collected: Collected, lock: Lock) -> Model:
    """Return the resolved model of *collected*, naming points from *lock*."""
    return _Resolver(project, without_screws(collected), lock).run()


class _Resolver:
    def __init__(self, project: RecordedProject, screws: Screws, lock: Lock) -> None:
        collected = screws.plain
        self.project = project
        self.screws = screws
        self.col = collected
        self.lock = lock
        self.nodes = collected.nodes
        self.runs = {id(run.decl): run for run in collected.runs}
        self.conflicts: list[Conflict] = []
        self.apart: list[Apart] = []
        self.ret_apart: list[RetApart] = []
        self.landed: dict[int, int] = {}
        self.crowded: list[tuple[int, tuple[int, ...]]] = []
        self.idle_leads: set[int] = set()
        self.leads: set[int] = set()
        self.lead_at: dict[int, int] = {}
        self.seat: dict[int, int] = {}
        # What `_meet` finds. The steps after it read no connection that it leaves out.
        self.met = Meetings(collected.connections)
        self.fed_twice: list[tuple[int, Connection, Connection]] = []
        self.chain_starts: list[tuple[Connection, Connection, int | None]] = []
        self.chained_past: set[int] = set()
        self.names: set[int] = set()
        self.lost: dict[int, set[str]] = {}
        self.unresolved = set(collected.unresolved)
        self.claims: dict[int, list[Claim]] = {}
        self.tied: dict[int, list[int]] = {}
        self.links: dict[int, Connection] = {}
        # Many supplies have two + screws that are joined inside, so the two are one source.
        # AutomationDirect's drawing of the PSP24-060S shows two screws for each output.
        self.joined = _same_sources(collected)
        # The ids that two rails, or two supply outputs, share, such as two `Rail.earth("PE")`
        # (`_point_id`). A rail and a supply output with one name have two ids.
        named = Counter(n.id for n in self.nodes if n.kind in ("rail", "supply"))
        self.named_twice = {made for made, count in named.items() if count > 1}
        # Every tie is closed here, once, before any step judges a pin or a ret=.
        self.closed = UnionFind(self.joined, [c for c in collected.connections if c.kind in _TIES])
        self.groups = _closed(collected, self.closed)

    def run(self) -> Model:
        col = self.col
        self._meet()
        # A join decides nothing about where a pin goes, so it is no claim and no evidence.
        galvanic = [c for c in self.met.kept if not is_bond(col, c) and c.kind != "join"]
        self.tied = _tied([c for c in galvanic if self._ties(c)], self.joined)
        self.claims = self._without_ties(self._claims(galvanic))
        self._resolve_conflicts(galvanic)
        standing = self._standing()
        standing, groups = self._joins(standing)
        standing = self._land(standing, groups)
        standing = self._stand_joins(standing, groups)
        standing = self._keep_names(standing)
        uf = UnionFind(self.joined, [c for c in standing if not is_bond(col, c)])
        drawn = self._chained(self._drawn(standing, uf), uf)
        self.links = self._links_of_ors(drawn)
        wires_by_root, wire_list, wire_of = self._wires(drawn, uf)
        bonded = {uf.find(n) for c in standing if is_bond(col, c) for n in (c.a, c.b)}
        points, point_of = self._points(uf, wires_by_root, bonded)
        wires = [
            ModelWire(c, point_of[self._wire_node(c)], drawn=drawn_as) for c, drawn_as in wire_list
        ]
        bonds = self._bonds(standing, points, point_of)
        connected = {c.a for c in drawn} | {c.b for c in drawn} | col.ports
        connected = {n for n in connected if self.nodes[n].kind == "pin"}
        wired = {n for c in drawn if c.kind != "join" for n in (c.a, c.b)} | col.ports
        wired = {n for n in wired if self.nodes[n].kind == "pin"}
        spared = {
            col.pin(decl.device, name): decl
            for decl in reversed(self.project.spare_decls)
            for name in decl.pins
        }
        idle = self._idle_contacts(standing)
        open_sides = self._open_sides(standing, spared)
        hosts, spare = self._mounted_alone(standing, spared, idle, open_sides)
        connected -= hosts
        # A lead that no wire lands on is wired only by its mount, such as the second of two
        # parallel leads on a bank that a sensor's plug also sits on.
        wired -= hosts | spare | self.idle_leads
        # Without the jumpers that types add, mounting can leave more pins alone, such as
        # the pins under an overload whose single-phase jumper is its only wire.
        _, spare_alone = self._mounted_alone(
            [c for c in standing if c.kind != "jumper"], spared, idle, open_sides
        )
        reached = {n for c in drawn if c.kind not in ("join", "jumper") for n in (c.a, c.b)}
        drawn_to = wired & (reached | col.ports) - spare_alone
        model = Model(
            project=self.project,
            collected=col,
            lock=self.lock,
            connections=standing,
            conflicts=self.conflicts,
            points=points,
            point_of=point_of,
            bonds=bonds,
            wires=wires,
            links=self._links(standing),
            connected=connected,
            wired=wired,
            drawn_to=drawn_to,
            unresolved=self.unresolved,
            spared=spared,
        )
        model.joined = self.joined
        model.apart = self.apart
        model.ret_apart = self.ret_apart
        model.meets = self.met.meets
        model.paths_meet = self.met.paths_meet
        model.outputs_meet = self.met.outputs_meet
        model.supplies_meet = self.met.supplies_meet
        model.shared = self.met.shared
        model.unfed = self.screws.unfed
        model.wire_of = wire_of
        model.fed_twice = self.fed_twice
        model.chain_starts = self.chain_starts
        model.chained_past = self.chained_past
        model.lead_of, model.crowded = self.landed, self.crowded
        entries, wires = locked_wires(model)
        name_points(model, entries)
        model.spares = _spares(model, idle | self.idle_leads | open_sides)
        pick(model, wires)
        join(model)
        settle(model)
        model.places = wire_places(model)
        return model

    def _meet(self) -> None:
        """Judge the rows that bring a circuit to one place (meetings.py)."""
        groups = [group.nodes for group in self.groups]
        self.met = meetings(self.project, self.col, self.joined, groups)
        self.unresolved |= self.met.covered

    # ── conflicts ───────────────────────────────────────────────────────

    def _claims(self, galvanic: list[Connection]) -> dict[int, list[Claim]]:
        """Return the claims on each pin, keyed by the pin that stands for its point.

        Mounting or a device's jumper ties pins into one point and places it
        nowhere. A claim on any of those pins is a claim on that point, so
        their claims are judged together, under the lowest of the pins. A pin
        that `as` names is on that named point, so the row that names it
        claims it there.
        """
        claims: dict[int, list[Claim]] = {}

        def add(claim: Claim) -> None:
            key = self.tied[claim.pin][0] if claim.pin in self.tied else claim.pin
            claims.setdefault(key, []).append(claim)

        for point, node in self.col.bound:
            if self.nodes[node].kind == "pin":
                named = Connection("row", node, node, point.where, None, -1)
                add(Claim(node, node, named, 0))
        for c in galvanic:
            if self._ties(c):
                continue
            if c.kind in DRAWN:
                for pin, far in ((c.a, c.b), (c.b, c.a)):
                    if self.nodes[pin].kind == "pin":
                        add(Claim(pin, far, c, 0))
                continue
            decl = c.decl
            assert decl is not None
            run = self.runs.get(id(decl))
            target = run.target if run is not None else c.a
            ends = (c.a, c.b) if c.kind == "link" else (c.b,)
            for pin in ends:
                add(Claim(pin, target, c, 1))
        return claims

    def _ties(self, c: Connection) -> bool:
        """Say whether *c* ties two pins into one point and places that point nowhere.

        Mounting and a bar do, and so does a device's jumper. A jumper to a Source pin
        places the point on that source. A jumper that a row's line runs
        through places it on that row.
        """
        if c.kind != "jumper":
            return c.kind in ("mount", "bar")
        return not (
            self.nodes[c.a].source
            or self.nodes[c.b].source
            or frozenset((c.a, c.b)) in self.col.crossed
        )

    def _without_ties(self, claims: dict[int, list[Claim]]) -> dict[int, list[Claim]]:
        """Return *claims* without each `.pin()` that ties a minus output to another one.

        The `.pin()` is on a minus output, or on a pin that is tied to one.
        The rows and the `ret=`s wire the place that it names to minus
        outputs only (`may_share`). Such a tie places none of the outputs. It
        stays a claim when a `.pin()` that is no tie places one of them,
        because that place may be live.
        """
        rows = [c for c in self.met.kept if c.decl is None and not is_bond(self.col, c)]
        uf = UnionFind(self.joined, [*rows, *(ret.connection for ret in self.col.rets)])
        for n in self.nodes:
            if n.supply_of is not None:
                uf.union(n.index, n.supply_of)
        on: dict[int, list[Node]] = {}
        for n in self.nodes:
            if n.source:
                on.setdefault(uf.find(n.index), []).append(n)
        ties, others = [], []
        for c in (c for found in claims.values() for c in found if c.rank):
            own = [self.nodes[n] for n in self.tied.get(c.pin, [c.pin]) if self.nodes[n].minus]
            far = on.get(uf.find(c.far), [])
            if own:
                (ties if far and may_share([*own, *far]) else others).append(c)
        for c in ties:
            uf.union(c.pin, c.far)
        placed = {uf.find(c.pin) for c in others}
        out = {id(c) for c in ties if uf.find(c.pin) not in placed}
        return {pin: [c for c in found if id(c) not in out] for pin, found in claims.items()}

    def _resolve_conflicts(self, galvanic: list[Connection]) -> None:
        """Leave out each `.pin()` claim that disagrees with the drawing or with another `.pin()`.

        A pin is contested when a `.pin()` claims it and its claims name more
        than one place. Each contested pin is judged by the drawing and by the
        `.pin()`s that claim no contested pin, so two wrong `.pin()`s can't
        vouch for each other. A pin whose claims then agree is no longer
        contested, which can bring its `.pin()`s back as evidence for the
        others. This repeats until no pin changes.
        """
        claims = self.claims
        contested = {
            pin
            for pin, found in claims.items()
            if any(c.rank for c in found) and len({c.far for c in found}) > 1
        }
        while True:
            groups = {pin: self._groups(pin, claims[pin], contested, galvanic) for pin in contested}
            agreed = {pin for pin, (found, _) in groups.items() if len(found) < 2}
            if not agreed:
                break
            contested -= agreed
        for pin in sorted(contested, key=lambda n: self.nodes[n].key):
            found, uf = groups[pin]
            drawn = {root for root, group in found.items() if any(c.rank == 0 for c in group)}
            self._lose(pin, found, drawn, uf)

    def _groups(
        self, pin: int, claims: list[Claim], contested: set[int], galvanic: list[Connection]
    ) -> tuple[dict[int, list[Claim]], UnionFind]:
        """Return the claims on *pin* grouped by the point that the evidence puts their far end on.

        The evidence is every connection that touches neither *pin* nor a pin
        that is tied to it, and does not come from a `.pin()` that claims a
        contested pin.
        """
        barred = {
            id(c.connection.decl) for other in contested for c in self.claims[other] if c.rank
        }
        group = set(self.tied.get(pin, [pin]))
        uf = UnionFind(
            self.joined,
            [
                c
                for c in galvanic
                if c.a not in group and c.b not in group and id(c.decl) not in barred
            ],
        )
        found: dict[int, list[Claim]] = {}
        for claim in claims:
            found.setdefault(uf.find(claim.far), []).append(claim)
        return found, uf

    def _lose(
        self, pin: int, groups: dict[int, list[Claim]], winners: set[int], uf: UnionFind
    ) -> None:
        """Leave out the `.pin()` claims on *pin* outside the *winners* groups, and report them.

        *pin* stands for each pin that is tied to it (`_claims`). The
        winners are the groups that the drawing puts the pin in. With
        none, every `.pin()` on the pin disagrees with another, and none is
        kept.
        """
        kept = [c for root in winners for c in groups[root]]
        losing = [c for root, group in groups.items() if root not in winners for c in group]
        decls: dict[int, Claim] = {}
        for claim in losing:
            assert claim.connection.decl is not None
            decls.setdefault(id(claim.connection.decl), claim)
        if not decls:
            return
        for claim in losing:
            assert claim.connection.decl is not None
            name = self.nodes[claim.pin].pin or ""
            self.lost.setdefault(id(claim.connection.decl), set()).add(name)
        self.unresolved.update(self.tied.get(pin, [pin]))
        ordered = sorted(decls.values(), key=lambda c: _place(c.connection.where))
        if not winners:
            # Each .pin() is reported against another one that disagrees with it.
            for claim in ordered:
                root = uf.find(claim.far)
                other = next(c for c in ordered if uf.find(c.far) != root)
                decl = claim.connection.decl
                named = tuple(sorted({c.pin for c in losing if c.connection.decl is decl}))
                at = self._describe(uf, [other])
                self._conflict(claim, at, "pin", other.connection.where, named, pin)
            return
        # A row that lands on the fed side is to blame only when no .pin() agrees with it.
        alone = all(c.rank == 0 for c in kept)
        fed_rows = [c.connection for c in kept if c.connection.fed and alone]
        for row in {id(r.element): r for r in fed_rows}.values():
            decl = ordered[0].connection.decl
            assert decl is not None
            self.conflicts.append(
                Conflict(
                    "symmetric-fed", ordered[0].pin, decl, self.text(ordered[0].far), "row", row=row
                )
            )
        cause = _cause(kept)
        for claim in ordered:
            decl = claim.connection.decl
            assert decl is not None
            if fed_rows and not decl.jumpered:
                continue
            other = self._describe(uf, kept, claim.pin)
            self._conflict(claim, other, cause[0], cause[1])

    def _conflict(
        self,
        claim: Claim,
        at: Node | Point,
        cause: str,
        where: Where | None,
        named: tuple[int, ...] = (),
        tied: int | None = None,
    ) -> None:
        decl = claim.connection.decl
        assert decl is not None
        kind = "linked-apart" if id(decl) in self.runs else "pin-two-points"
        self.conflicts.append(
            Conflict(
                *(kind, claim.pin, decl, name_at(at), cause),
                cause_where=where,
                at=at,
                named=named,
                tied=tied,
            )
        )

    def _describe(self, uf: UnionFind, claims: list[Claim], pin: int | None = None) -> Node | Point:
        """Return what names the point that *claims* put a pin on.

        That is a rail or a supply output, else a point that `as` named, else
        its first pin other than *pin*. A row between two pins that mounting
        or a jumper ties puts each on the other's point.
        """
        fars = [c.far for c in claims]
        return point_at(self.col, uf, fars, [n for n in fars if n != pin] or fars)

    def text(self, node: int) -> str:
        return self.nodes[node].text

    def _standing(self) -> list[Connection]:
        """Return the connections without the lost claims."""
        standing: list[Connection] = []
        for c in self.met.kept:
            decl = c.decl
            if decl is None or id(decl) not in self.lost:
                standing.append(c)
            elif c.kind == "pin" and self.nodes[c.b].pin not in self.lost[id(decl)]:
                standing.append(c)
        for run in self.col.runs:
            if lost := self.lost.get(id(run.decl), set()):
                rebuilt = run_connections(self.col, run, [p for p in run.pins if p not in lost])
                standing += rebuilt
                self._cut(run, rebuilt, lost)
        standing.sort(key=lambda c: c.order)
        return standing

    def _cut(self, run: Run, rebuilt: list[Connection], lost: set[str]) -> None:
        """Report each pin of *run* that the jumper no longer reaches from its feed."""
        reached = _reach(
            {c.b for c in rebuilt if c.kind == "feed"}, [c for c in rebuilt if c.kind == "link"]
        )
        rec = run.decl.device
        gone = ", ".join(
            self.text(self.col.pin(rec, name)) for name in sorted(lost, key=run.group.index)
        )
        for name in run.pins:
            node = self.col.pin(rec, name)
            if name not in lost and node not in reached:
                self.conflicts.append(Conflict("linked-apart", node, run.decl, gone, "cut"))

    def _joins(self, standing: list[Connection]) -> tuple[list[Connection], list[_Group]]:
        """Return the connections without joins, and the groups whose joins are not apart.

        Each group of tied pins (`_closed`) is judged once, as one pin. When
        the other connections put its pins on two firm points or more, the
        group is apart. Its joins then stand nowhere, and one finding reports
        it. The joins of every other group stand once something reaches one
        of its pins (`_stand_joins`). A `ret=` wire can reach one.
        """
        others = [c for c in standing if c.kind != "join"]
        points = [c for c in others if not is_bond(self.col, c)]
        uf = UnionFind(self.joined, points)
        # A cable joins a port's pins to no point, so only a connection puts a pin on one.
        reached = {n for c in points for n in (c.a, c.b)}
        firm = self._firm(points, uf)
        # The pins that a finding names: those that something other than a tie puts on a point.
        placed = {n for c in points if c.kind not in _TIES for n in (c.a, c.b)}
        together: list[_Group] = []
        for group in self.groups:
            on = [n for n in group.nodes if n in reached and uf.find(n) in firm]
            if len({uf.find(n) for n in on}) < 2:
                together.append(group)
                continue
            # Ties are closed, so each firm point holds a pin of the group that one of these places.
            self._part(group, [n for n in on if n in placed or self.nodes[n].source])
        self.apart.sort(key=lambda apart: [self._pin_key(n) for n in apart.nodes])
        return others, together

    def _stand_joins(self, standing: list[Connection], groups: list[_Group]) -> list[Connection]:
        """Return *standing* with the joins of each group in *groups* that a connection reaches.

        A group that no connection reaches gets no joins, because they would
        make a point that nothing uses. `_land` lands no `ret=` wire that puts
        a group on a second firm point, so every group in *groups* stands.
        """
        reached = {n for c in standing if not is_bond(self.col, c) for n in (c.a, c.b)}
        joins = [c for group in groups if reached.intersection(group.nodes) for c in group.joins]
        return sorted([*standing, *joins], key=lambda c: c.order)

    def _keep_names(self, standing: list[Connection]) -> list[Connection]:
        """Return the connections with each supply name that a `ret=` writes but does not wire.

        Such a name numbers the point of its output and adds no wire. An
        output that nothing connects has no wire to number.
        """
        have = {frozenset((c.a, c.b)) for c in standing if c.kind == "supply"}
        reached = {n for c in standing for n in (c.a, c.b)}
        for ret in self.col.rets:
            c = ret.supply
            if c is None or c.a not in reached or frozenset((c.a, c.b)) in have:
                continue
            have.add(frozenset((c.a, c.b)))
            self.names.add(id(c))
            standing.append(c)
        standing.sort(key=lambda c: c.order)
        return standing

    def _part(self, group: _Group, on: list[int]) -> None:
        """Note that the pins of *group* are apart, which one finding reports.

        *on* are the pins of the group that a row, a `.pin()` or a source puts
        on a point.
        """
        devices = {id(self.nodes[n].device): self.nodes[n].device for n in group.nodes}
        inside = next(iter(devices.values())) if len(devices) == 1 else None
        self.apart.append(Apart(inside, tuple(sorted(on, key=self._pin_key))))
        self.unresolved.update(group.nodes)

    def _pin_key(self, node: int) -> tuple[str, int]:
        """Return the device tag of the pin *node*, and its place in the type's list of pins."""
        rec, pin = self.nodes[node].device, self.nodes[node].pin
        assert rec is not None and pin is not None
        return rec.tag, list(rec.pins).index(pin)

    def _mounted_alone(
        self,
        standing: list[Connection],
        spared: Container[int],
        idle: set[int],
        open_sides: set[int],
    ) -> tuple[set[int], set[int]]:
        """Return two sets of pins that mounting joins and that reach no circuit.

        The first set holds the host pins that need a wire. The second holds
        the pins that are spare.

        Mounting and a `Joins` tie pins into groups. A group reaches a circuit
        when a wire, a `.pin()` or a port is on one of its pins. It also
        reaches one when a mounted device in it has a Source pin there, or
        when a pole of the device leads from the group past the device's
        hosts (`_leads_past_hosts`) to a pin that reaches a circuit or that
        gets a finding of its own. An overload or a cordset leads past its
        host. A mounted load, such as an LED module across a coil, is a load
        beside the host's part, so it never connects the host's pin.
        The build reports the host's pins, and not the
        pins of the devices mounted on it.

        The pins are spare when `.spare()` names one of them, when a device
        type declares one spare, when one is in *open_sides*
        (`_open_sides`), or when one is a connector
        pin with nothing plugged into it (`Collected.empty`), or a flying
        lead of a pre-made cable that no wire lands on (`_wires`). Mounting
        and the `Joins` of a mounted device carry this to the other pins,
        even when that device is also a host.
        The `Joins` of a device that is mounted nowhere does not. So a mounted
        device changes no finding of a host whose `Joins` has no wire. The
        pins are spare too when a mounted device's pole leads from them past
        its hosts to a spare pin. So an overload whose outputs are spare
        leaves its host's load side open on purpose.

        The pins of *idle*, the contact sets that nothing uses
        (`_idle_contacts`), are spare too, with the sockets under them. They
        never make a pin of another part spare. A group with a pin of
        another part in it keeps the findings of that part.

        A missing wire past a pole is reported once. When a pole leads from
        a group to another group that reports its own pins, the first group
        reports none. When the poles lead round in a ring, every group of
        the ring reports its pins.
        """
        col = self.col
        inside = ("mount", "join")
        uf = UnionFind(self.joined, [c for c in standing if c.kind in inside])
        mounts = [c for c in standing if c.kind == "mount"]
        mounted_ids = {id(self.nodes[c.b].device) for c in mounts}
        mounted = UnionFind(
            self.joined,
            [
                c
                for c in standing
                if c.kind == "mount"
                or (c.kind == "join" and id(self.nodes[c.a].device) in mounted_ids)
            ],
        )
        wired = {uf.find(n) for c in standing if c.kind not in inside for n in (c.a, c.b)}
        wired |= {uf.find(n) for n in col.ports}
        declared = {
            n.index
            for n in self.nodes
            if n.index in spared or n.index in open_sides or self._spare_pin(n.index)
        }
        declared |= self.idle_leads
        # A separate terminal that `.spare()` marks is a spare for the pins mounted on it, such
        # as the CPU pin that a ZIPLink cable ties to a module's terminal.
        declared |= {
            col.pin(strip._rec, part)
            for strip in self.project.strips
            for part in strip._spares
            if part in strip._rec.separate
        }
        touched = {n for c in standing for n in (c.a, c.b)} | col.ports
        open_pins = {
            n.index
            for n in self.nodes
            if n.kind == "pin" and n.index not in touched and n.index not in declared | idle
        }
        sources, leads = self._leads_past_hosts(uf, mounts)
        reached = _spread(uf, wired | sources, [(uf.find(a), b) for a, b in leads], open_pins)
        settled = _spread(
            mounted,
            {mounted.find(n) for n in declared},
            [(mounted.find(a), b) for a, b in leads],
            set(),
        )
        groups = {uf.find(n) for c in mounts for n in (c.a, c.b)} - reached
        alone = {n.index for n in self.nodes if uf.find(n.index) in groups}
        in_use = {mounted.find(n) for n in self._part_pins - idle}
        settled |= {mounted.find(n) for n in idle} - in_use
        spare = {n for n in alone if mounted.find(n) in settled}
        plugged = {(uf.find(c.b), id(self.nodes[c.b].device)) for c in mounts}
        need = {n for n in alone - spare if (uf.find(n), id(self.nodes[n].device)) not in plugged}
        # A group whose only socket is a strip's terminal, as under a ZIPLink cable, has no host
        # pin. The pin at the top of its stack, such as the CPU's C1, needs the wire then. A
        # lead that a sensor's plug sits on is no host either. The sensor's pin reports the
        # missing wire, as it does in a strip box (`_leads`).
        devices = {
            uf.find(c.b)
            for c in mounts
            if (d := self.nodes[c.b].device) is not None and not d.premade
        }
        hosted = {
            uf.find(n)
            for n in need
            if self.nodes[n].kind == "pin" and not (n in self.leads and uf.find(n) in devices)
        }
        sockets = {c.a for c in mounts}
        need |= {
            n
            for n in alone - spare
            if uf.find(n) not in hosted and self.nodes[n].kind == "pin" and n not in sockets
        }
        # A lead under a sensor's unwired pin is the same missing wire, so only the sensor's
        # pin reports it.
        others = {uf.find(n) for n in need if n not in self.leads}
        need -= {n for n in self.leads if uf.find(n) in others}
        reporting = {uf.find(n) for n in need}
        onward = [
            (uf.find(a), b)
            for a, b in leads
            if uf.find(b) in reporting and uf.find(a) in reporting and uf.find(a) != uf.find(b)
        ]
        ends = reporting - {group for group, _ in onward}
        covered = _spread(uf, ends, onward, set()) - ends
        hosts = {n for n in need if uf.find(n) not in covered}
        return hosts, spare

    def _leads_past_hosts(
        self, uf: UnionFind, mounts: list[Connection]
    ) -> tuple[set[int], list[tuple[int, int]]]:
        """Return where the mounted devices of *mounts* lead past their hosts.

        The first item holds the groups of *uf* where a mounted device has a
        Source pin. The second lists each pole of a mounted device both ways
        round, as a pair of its pins. A pair is listed only when its second
        pin is in no group of the pins of the device's hosts. A mounted load
        leads nowhere, because it is a load beside the host's part.
        """
        col, nodes = self.col, self.nodes
        # A host may be a strip, such as a ZIPLink module, whose terminals have no device.
        strips = {
            col.pin(strip._rec, name): strip._rec
            for strip in self.project.strips
            for name in strip._rec.pins
        }
        plugs: dict[int, DeviceRec] = {}
        hosts: dict[int, set[int]] = {}
        for c in mounts:
            plug, host = nodes[c.b].device, nodes[c.a].device or strips.get(c.a)
            assert plug is not None and host is not None
            plugs[id(plug)] = plug
            hosts.setdefault(id(plug), set()).update(uf.find(col.pin(host, n)) for n in host.pins)
        sources: set[int] = set()
        leads: list[tuple[int, int]] = []
        for key, rec in plugs.items():
            sources |= {
                uf.find(n) for n in (col.pin(rec, name) for name in rec.pins) if nodes[n].source
            }
            for a, b in col.poles:
                if nodes[a].device is rec:
                    leads += [
                        (near, far)
                        for near, far in ((a, b), (b, a))
                        if uf.find(far) not in hosts[key]
                    ]
        return sources, leads

    def _idle_contacts(self, standing: list[Connection]) -> set[int]:
        """Return the pins of each contact set that nothing uses, which need no `.spare()`.

        Nothing uses a contact set when no row names it, and no wire, no
        `.pin()` and no port is on a pin of its own, or on what that pin is
        mounted on. A pin of its own is in no other part, such as a coil's
        common. A common that only such contact sets share counts as their
        own. A contact set with a wire on one pin is in use, so the build
        still reports its other pins. The output of a PLC or of a sensor is
        no contact set (`is_contact_set`).

        Mounting can join a pin of a contact set to a pin of another part,
        such as the coil under a block. That part still needs its wire, and
        the contact set carries it. So the contact set is in use too.

        A device with nothing hooked up has no idle contact set
        (`_hooked_up`). The build reports the device or its pins.
        """
        col = self.col
        uf = UnionFind(self.joined, [c for c in standing if c.kind == "mount"])
        wired = {n for c in standing if c.kind not in ("mount", "join") for n in (c.a, c.b)}
        wired |= col.ports | {
            col.pin(decl.device, name) for decl in self.project.pin_decls for name in decl.pins
        }
        ends = wired | self.unresolved
        taken = {uf.find(n) for n in ends}
        rows = (*col.uses, *col.starts, *col.failed_starts, *col.endpoints)
        left_out = self.project.left_out
        apart = {col.pin(rec, name) for rec, name in left_out.apart}
        apart -= {col.pin(rec, name) for rec, name in left_out.pins} | wired
        hooked_up = self._hooked_up(ends - apart, rows, uf)
        named = {(id(el.device), el.part) for el in rows}
        own: dict[tuple[int, str], set[int]] = {}
        for rec in self.project.devices:
            if id(rec.named_on or rec) not in hooked_up:
                continue
            sets = {
                name
                for name, part in rec.parts.items()
                if is_contact_set(part) and (id(rec), name) not in named
            }
            others = {
                pin
                for name, part in rec.parts.items()
                if name not in sets
                for pin in part.pin_names
            }
            for name in sets:
                pins = {col.pin(rec, p) for p in rec.parts[name].pin_names if p not in others}
                if not any(uf.find(n) in taken for n in pins):
                    own[id(rec), name] = pins
        while True:
            idle = {n for pins in own.values() for n in pins}
            needed = {uf.find(n) for n in self._part_pins - idle}
            kept = {key: p for key, p in own.items() if not any(uf.find(n) in needed for n in p)}
            if len(kept) == len(own):
                return idle
            own = kept

    def _open_sides(self, standing: list[Connection], spared: Container[int]) -> set[int]:
        """Return the pins of each side of a contact that needs no wire, because the other side is in use.

        A side is in use when a wire, a `.pin()` or a port is on a pin of its
        own, or on what that pin is mounted on or joined to. Then all its
        pins need a wire. A common that both sides share is no pin of their
        own, and neither is a pin that the device joins to the other side.
        When neither side has a wire on such a pin, the side that a row
        names is in use. When nothing is on a contact of a selector switch,
        `.spare("hand")` covers its other side too, because the declaration
        doesn't list that side. On any other contact, `.spare()` on one side
        says that the other one is in use, so its open pins stay a finding.
        """
        col = self.col
        uf = UnionFind(self.joined, [c for c in standing if c.kind in _TIES])
        wired = {uf.find(n) for c in standing if c.kind not in _TIES for n in (c.a, c.b)}
        wired |= {uf.find(n) for n in col.ports}
        feeds = {id(el) for el in col.feeds}
        rows = [el for el in (*col.uses, *col.starts) if id(el) not in feeds]
        named = {(id(el.device), el.part, el.nc) for el in rows}
        fed = {(id(el.device), el.part, el.nc) for el in col.feeds}
        found: set[int] = set()
        for rec in self.project.devices:
            for pair in rec.contact_pairs():
                pins = [{col.pin(rec, name) for name in half.pins} for half in pair]
                roots = [{uf.find(n) for n in side} for side in pins]
                own = [
                    {n for n in side if uf.find(n) not in other}
                    for side, other in zip(pins, reversed(roots), strict=True)
                ]
                names = [(id(rec), half.part, half.nc) for half in pair]
                turned = pair[0].part != pair[1].part
                bare = turned and not any(uf.find(n) in wired for n in pins[0] | pins[1])
                # `power()` says which side of a changeover contact is used, and `feed()` can
                # name either one, because it lands on the common.
                for used in (
                    [any(uf.find(n) in wired for n in side) for side in own],
                    [name in named for name in names],
                    [name in fed for name in names],
                    [bare and all(n in spared for n in side) for side in pins],
                ):
                    if any(used):
                        found.update(*(side for side, on in zip(own, used, strict=True) if not on))
                        break
        return found

    def _hooked_up(self, ends: set[int], rows: Iterable[Element], uf: UnionFind) -> set[int]:
        """Return the ids of the devices that a row names or that a wire reaches.

        *ends* are the pins with a wire, a `.pin()` or a port, and *uf* holds
        the pins that mounting joins. A block whose parts rows name on a host
        counts as that host. A wire on a screw that has no part, such as a
        socket's, reaches the device plugged into it. A wire on a contactor's
        pole does not reach the overload mounted on the contactor.
        """
        carried = {uf.find(n) for n in ends - self._part_pins}
        reached = {
            n.device
            for n in self.nodes
            if n.kind == "pin" and (n.index in ends or uf.find(n.index) in carried)
        }
        reached |= {el.device for el in rows}
        return {id(rec.named_on or rec) for rec in reached if rec is not None}

    @cached_property
    def _part_pins(self) -> set[int]:
        """The nodes of the pins that a part of a device has."""
        return {
            self.col.pin(rec, pin)
            for rec in self.project.devices
            for part in rec.parts.values()
            for pin in part.pin_names
        }

    def _spare_pin(self, node: int) -> bool:
        """Say whether the pin *node* is spare by its type, or is a connector pin with nothing in it."""
        if node in self.col.empty:
            return True
        rec, pin = self.nodes[node].device, self.nodes[node].pin
        return rec is not None and pin is not None and rec.pins[pin].spare

    def _firm(self, connections: list[Connection], uf: UnionFind) -> set[int]:
        """Return the points of *uf* that a row, a `.pin()`, a Source jumper or a crossed jumper is on."""
        return {
            uf.find(c.a)
            for c in connections
            if c.kind != "join"
            and (not self._ties(c) or self.nodes[c.a].source or self.nodes[c.b].source)
        }

    # ── ret= ────────────────────────────────────────────────────────────

    def _land(self, base: list[Connection], groups: list[_Group]) -> list[Connection]:
        """Return *base* with the `ret=` wires that land.

        *base* is final: no `ret=` removes a connection from it. Pins that
        mounting, jumpers or joins tie together are judged as one pin. A wire
        lands only on tied pins that nothing in *base* places, and only one
        wire lands on them. The point that `ret=` names is a rail, a Source
        pin or a pin that `as` names. If it is on the tied pins already, no
        wire lands. A wire can therefore join no two points. The order in
        which groups are judged changes nothing.

        *groups* are the groups of tied pins that are not apart. The joins of
        each one that *base* reaches stand, whatever `ret=` does. The joins of
        the others stand once a `ret=` wire reaches them. So two `ret=` that
        name two pins of one such group name one point. A `ret-two-points`
        or `pin-two-points` finding names that point.

        A pin can be a Return and a Source. It is judged as a Return when a
        row lands on it or a `.pin()` puts it on a point, and otherwise as a
        Source.
        """
        col = self.col
        points = [c for c in base if not is_bond(col, c)]
        reached = {n for c in points for n in (c.a, c.b)}
        joins = [c for group in groups if reached.intersection(group.nodes) for c in group.joins]
        uf = UnionFind(self.joined, [*points, *joins])
        same = UnionFind(self.joined, [*points, *(c for group in groups for c in group.joins)])
        drawn, pinned = self._placings(base)
        # Findings cover these pins before any ret= is judged.
        covered = self.unresolved | {conflict.pin for conflict in self.conflicts}
        ties = self.closed
        asked: dict[int, list[Ret]] = {}
        for ret in col.rets:
            asked.setdefault(ties.find(ret.connection.b), []).append(ret)
        tied_pins: dict[int, list[int]] = {root: [] for root in asked}
        for node in self.nodes:
            if ties.find(node.index) in tied_pins:
                tied_pins[ties.find(node.index)].append(node.index)

        landed: dict[int, Connection] = {}
        for root in sorted(tied_pins, key=lambda r: min(self.nodes[n].key for n in tied_pins[r])):
            tied, rets = tied_pins[root], asked[root]
            if covered.intersection(tied):
                self._cover(tied, rets)
                continue
            own = [
                n
                for n in tied
                if not self.nodes[n].source or (self._return(n) and (n in drawn or n in pinned))
            ]
            at = {id(ret): uf.find(self._ret_pin(ret)) for ret in rets}
            placed = {uf.find(n) for n in own if n in drawn or n in pinned}
            # A pin that is already on the point needs no wire.
            left = [
                ret
                for ret in rets
                if uf.find(ret.connection.b) != at[id(ret)] and placed != {at[id(ret)]}
            ]
            if left:
                if drawn.intersection(own):
                    # A row places the pins, as with a return that a row switches.
                    continue
                targets = {at[id(ret)] for ret in left}
                source = self._tied_source(tied, own, uf, targets)
                if source is None and pinned.keys() & set(own):
                    self._ret_pins(left, own, pinned, same)
                    self._cover(tied, rets)
                    continue
                if source is not None or len({same.find(t) for t in targets}) > 1:
                    self._ret_conflict(left, same, source)
                    self._cover(tied, rets)
                    continue
                first = min(left, key=self._ret_key)
                for c in (first.supply, first.connection):
                    if c is not None:
                        landed[id(c)] = c
        return base + list(landed.values())

    def _return(self, node: int) -> bool:
        """Say whether the pin *node* is a Return pin."""
        rec, pin = self.nodes[node].device, self.nodes[node].pin
        return rec is not None and pin is not None and rec.pins[pin].function == "Return"

    def _placings(self, base: list[Connection]) -> tuple[set[int], dict[int, list[PinDecl]]]:
        """Return the nodes that rows place, and the other pins that `.pin()`s place.

        A `.pin()` to a point that `as` names is a return switched in a row, so
        it counts as a row. So does a jumper or mounting that
        a row's line runs through.
        """
        drawn = {n for c in base if c.kind in ("row", "or") for n in (c.a, c.b)}
        drawn |= {node for _, node in self.col.bound}
        drawn.update(*self.col.crossed)
        # A row that starts at a Source pin does not place it. A row that lands on it does.
        landed = {c.b for c in base if c.kind in ("row", "or")}
        drawn = {n for n in drawn if not self.nodes[n].source or n in landed}
        pinned: dict[int, list[PinDecl]] = {}
        for c in base:
            if c.decl is None:
                continue
            for pin in (c.a, c.b) if c.kind == "link" else (c.b,):
                if isinstance(c.decl.target, Point):
                    drawn.add(pin)
                else:
                    pinned.setdefault(pin, []).append(c.decl)
        return drawn, pinned

    def _tied_source(
        self, tied: list[int], own: list[int], uf: UnionFind, targets: set[int]
    ) -> int | None:
        """Return a Source pin among the *tied* pins that some target disagrees with, or None.

        The *own* pins are no sources here. A source that one of them is
        already on counts before a source that only a join would connect.
        """
        sources = [n for n in tied if self.nodes[n].source and n not in own]
        near = {uf.find(n) for n in own}
        sources = [n for n in sources if uf.find(n) in near] or sources
        if not sources or targets <= {uf.find(n) for n in sources}:
            return None
        return min(sources, key=lambda n: self.nodes[n].key)

    def _ret_pins(
        self, rets: list[Ret], own: list[int], pinned: dict[int, list[PinDecl]], uf: UnionFind
    ) -> None:
        """Report each `.pin()` on the *own* pins that names another point than *rets* do."""
        decls: dict[int, tuple[PinDecl, int]] = {}
        for pin in sorted(own, key=lambda n: self.nodes[n].key):
            for decl in pinned.get(pin, []):
                decls.setdefault(id(decl), (decl, pin))
        for at, asked in self._by_point(rets, uf).items():
            name = self._ret_name(asked, uf)
            where = min((ret.connection.where for ret in asked), key=_spot)
            pins = sorted({r.connection.b for r in asked}, key=lambda n: self.nodes[n].key)
            for decl, pin in decls.values():
                if uf.find(pin) != at:
                    kind = "linked-apart" if id(decl) in self.runs else "pin-two-points"
                    on = pin if pin in pins else pins[0]
                    self.conflicts.append(
                        Conflict(kind, pin, decl, name, "ret", cause_where=where, asked=on)
                    )

    def _ret_conflict(self, rets: list[Ret], uf: UnionFind, source: int | None) -> None:
        """Note that no wire lands, because *rets* disagree with each other or with *source*."""
        names = [self._ret_name(asked, uf) for asked in self._by_point(rets, uf).values()]
        self.ret_apart.append(
            RetApart(
                pin=min((ret.connection.b for ret in rets), key=lambda n: self.nodes[n].key),
                connections=tuple(ret.connection for ret in rets),
                points=tuple(sorted(names)),
                source=source,
            )
        )

    def _cover(self, tied: list[int], rets: list[Ret]) -> None:
        """Mark the *tied* pins and the points of *rets* as covered by a finding."""
        self.unresolved.update(tied)
        self.unresolved.update(self._ret_pin(ret) for ret in rets)

    def _by_point(self, rets: list[Ret], uf: UnionFind) -> dict[int, list[Ret]]:
        """Return *rets* grouped by the point that they name."""
        found: dict[int, list[Ret]] = {}
        for ret in sorted(rets, key=self._ret_key):
            found.setdefault(uf.find(self._ret_pin(ret)), []).append(ret)
        return found

    def _ret_pin(self, ret: Ret) -> int:
        """Return the node that *ret* names, which is the output pin for a labeled supply."""
        supply_of = self.nodes[ret.connection.a].supply_of
        return ret.connection.a if supply_of is None else supply_of

    def _ret_key(self, ret: Ret) -> tuple[Any, ...]:
        """Return a sort key that does not depend on the order of the rows."""
        c = ret.connection
        row = c.element.where if c.element is not None else c.where
        return self.nodes[c.b].key, self.nodes[c.a].key, _spot(row)

    def _ret_name(self, rets: list[Ret], uf: UnionFind) -> str:
        """Return the name of the one point that *rets* name."""
        nodes = [n for r in rets for n in (r.connection.a, self._ret_pin(r))]
        return name_at(point_at(self.col, uf, nodes))

    # ── wires and points ────────────────────────────────────────────────

    def _drawn(self, standing: list[Connection], uf: UnionFind) -> list[Connection]:
        """Return *standing* with each wire from a named screw back on its screw.

        A wire that closes a loop of screws says nothing about points, so the
        earlier steps did not see it. This step adds it. The `ret=` that feeds
        such a loop can look like a repeat of another wire. This step adds that
        `ret=` wire as well. If a mistake has put a screw on another point than
        its wire, the wire is left out.
        """
        screws = self.screws
        drawn: list[Connection] = []
        for c in standing:
            screw = screws.starts.get(c.order) if c.kind != "link" else None
            if screw is None:
                drawn.append(c)
            elif uf.find(screw) == uf.find(c.a):
                drawn.append(replace(c, a=screw, screw=True))
        landed = {c.b for c in standing if c.kind == "ret"}
        added = list(screws.loops)
        for pins, rets in screws.rets:
            if not pins & landed:
                ret = min(rets, key=self._ret_key)
                added.append(ret.connection)
                self.names.discard(id(ret.supply))
        drawn += [c for c in added if uf.find(c.a) == uf.find(c.b)]
        drawn.sort(key=lambda c: c.order)
        return drawn

    def _chained(self, drawn: list[Connection], uf: UnionFind) -> list[Connection]:
        """Return *drawn* with each later row of a `chain()` started at its own screw.

        The first row of a chain gets its wire from the start of the block, and each later row
        from the first screw of the row before. The branches of an `Or` that starts a row
        count as rows here. A chain of one row joins no screws, so its row loses the mark. The
        steps after this one see only the wire that each row asks for.
        """
        found: dict[int, Connection] = {}
        last: dict[tuple[int, int], Connection] = {}
        rows = Counter(c.chain[:2] for c in drawn if c.chain is not None)
        for c in sorted(drawn, key=lambda c: (c.chain or (), c.order)):
            if c.chain is None:
                continue
            if rows[c.chain[:2]] == 1:
                found[id(c)] = replace(c, chain=None)
                continue
            at, wire = last.get(c.chain[:2]), c
            if at is not None and at.b == c.b:
                # Both rows land on one screw, so they share the wire.
                same = {"a_by": at.a_by, "a_as": at.a_as, "screw": at.screw, "first": at.first}
                wire = replace(c, a=at.a, windows=at.windows, **same)
            elif at is not None:
                begin = {"a_by": at.b_by, "a_as": None, "screw": False, "windows": ()}
                wire = replace(c, a=at.b, first=at.first or at, **begin)
            found[id(c)] = wire
            # The end of a bond is on another point, so no wire of this line starts there.
            if uf.find(c.a) == uf.find(c.b):
                last[c.chain[:2]] = wire
        return [found.get(id(c), c) for c in drawn]

    def _links_of_ors(self, drawn: list[Connection]) -> dict[int, Connection]:
        """Return the wire that each connection between the branches of an `Or` asks for, by its `id()`.

        The rows join each end to the screw that the line leaves from. The wire goes to the end
        before instead, so no screw gets more than two wires of the `Or`. Connections that
        a finding left out are not in *drawn*, and the wire goes past their ends.
        """
        found: dict[int, Connection] = {}
        # The end that the next wire goes to, by the `Or` and the end that the rows join it to.
        last: dict[tuple[int | None, int], int] = {}
        for c in drawn:
            if c.kind == "or" and c.b not in self.col.terminals:
                found[id(c)] = replace(c, b=last.get((c.row_or, c.b), c.b))
                last[c.row_or, c.b] = last.get((c.row_or, c.a), c.a)
        return found

    def _wires(
        self, standing: list[Connection], uf: UnionFind
    ) -> tuple[
        dict[int, int], list[tuple[Connection, Connection | None]], list[tuple[Connection, int]]
    ]:
        """Return each point root's first wire index, the wires in source order, and `wire_of`.

        Each wire comes with the connection that the rows draw, or None when
        that is the wire itself. The two differ for a wire between the
        branches of an `Or` (`_links_of_ors`). They also differ when an end of
        the connection is a mounted plug pin. A plug pin carries no wire, so the wire lands on
        the socket pin under it. When the flying lead of a pre-made cable
        plugs in at the same place, the wire lands on that lead instead
        (`_leads`). So does a wire that a row lands on the place itself, such
        as on the bank `BOX1.P` or the terminal `BOX1["3.4"]`, because the
        lead is the only conductor there. A second wire on that lead is then
        `screw-full`. `wire_of` lists each
        connection that draws a wire, with the wire's index. A connection
        that repeats a wire's ends draws that wire. A row that adds no wire
        (`_fed_rows`) draws the wire of the `.pin()` when that wire starts at
        a terminal or a core and ends on the pin of the row.

        `self.chain_starts` gets each row of a `chain()`, with the connection that its
        chain starts with and the index of that wire (`_fed_rows`).
        """
        # The socket pin under each mounted plug pin.
        seat: dict[int, int] = {}
        for c in standing:
            if c.kind == "mount":
                seat.setdefault(c.b, c.a)
        self._leads(standing)
        repeats, served, begins = self._fed_rows(standing, uf)
        found: list[tuple[Connection, _Ends]] = []
        seen: set[tuple[bool, _Ends]] = set()
        names: dict[tuple[int, str], int] = {}
        # Each connection that may draw a wire, with its key.
        keyed: list[tuple[Connection, tuple[bool, _Ends]]] = []
        landed: dict[int, Connection] = {}
        for c in standing:
            if c.kind in ("link", "mount", "join", "bar") or id(c) in self.names:
                continue
            if id(c) in repeats:
                continue
            wire = _seated(self.links.get(id(c), c), self._land_on)
            landed[id(c)] = wire
            # Two outputs on one point may have one supply name. It is one end of a wire.
            ends = frozenset(names.setdefault(self._end(n, uf), n) for n in (wire.a, wire.b))
            key = (c.kind == "jumper", ends)
            # Mounting makes a connection that landing moved onto one pin already.
            if len(ends) == 1:
                continue
            keyed.append((c, key))
            if key in seen:
                continue
            seen.add(key)
            found.append((c, ends))
        reached = {n for wire in landed.values() for n in (wire.a, wire.b)}
        self.idle_leads = self._idle_leads(seat) - reached
        # The wires between each two places, by the ends that they name.
        bar = self.col.bar
        between: dict[tuple[bool, _Ends], list[_Ends]] = {}
        for c, ends in found:
            nodes = frozenset(map(bar, ends))
            between.setdefault((c.kind == "jumper", nodes), []).append(ends)
        wires: list[tuple[Connection, Connection | None]] = []
        first: dict[int, int] = {}
        by_key: dict[tuple[bool, _Ends], int] = {}
        by_nodes: dict[tuple[bool, _Ends], int] = {}
        for c, ends in found:
            nodes = frozenset(map(bar, ends))
            if _names_less(self.col, ends, between[c.kind == "jumper", nodes]):
                continue
            wire = landed[id(c)]
            first.setdefault(uf.find(self._wire_node(wire)), len(wires))
            by_key[c.kind == "jumper", ends] = len(wires)
            by_nodes.setdefault((c.kind == "jumper", nodes), len(wires))
            wires.append((wire, None if wire is c else c))
        # A connection that names its ends less exactly than the wire does, such as a whole
        # bank against one terminal, draws the first wire between the same nodes.
        wire_of: list[tuple[Connection, int]] = []
        for c, key in keyed:
            index = by_key.get(key)
            if index is None:
                index = by_nodes.get((key[0], frozenset(map(bar, key[1]))))
            if index is not None:
                wire_of.append((c, index))
        drawn = {id(c): index for c, index in wire_of}
        for row, by in served:
            if self.nodes[by.a].kind == "terminal" and id(by) in drawn:
                wire_of.append((replace(row, a=by.a, chain=None), drawn[id(by)]))
        self.chain_starts = [(row, by, drawn.get(id(by))) for row, by in begins]
        return first, wires, wire_of

    def _fed_rows(
        self, standing: list[Connection], uf: UnionFind
    ) -> tuple[set[int], list[tuple[Connection, Connection]], list[tuple[Connection, Connection]]]:
        """Return the ids of the rows and `.pin()`s that add no wire at a pin that a `.pin()` feeds.

        The first list has each of these rows whose pin also has the wire of the
        `.pin()`, with the connection of that `.pin()`.

        The second list has each row of a `chain()`, with the connection that feeds the
        first row of the chain. That is the first row itself, or the `.pin()` when the row
        adds no wire. If no row of the chain lands where the wire of that `.pin()` ends, it is
        the first row itself. The line of every row of the chain starts where that connection
        does.

        A row through a part, or one that ends on a `load()` or a `sense()`,
        names the part, and the build finds the pin, such as V1 of a PLC output
        or A1 of a coil. When a `.pin()` feeds that pin from TB1, the row adds
        no wire in two cases:

        - It starts at the name of a rail or of a supply output.
        - Its `power()` starts at a whole bank, and that bank feeds the pin
          through the `.pin()`s from pin to pin, as from TB1 to K1:13 to K2:13.

        In both, the pin must still be joined to the start of the row when all
        such rows are left out. So no connection is lost. A row through a
        sensor and a `feed()` that ends on a contact keep their wires. So does
        a row into a pin that an ordinary `.pin()` jumpers, when another row
        starts at the other end of that jumper, such as at `power(K1["13"])`.

        The supplied links of a jumpered `.pin()` feed a pin as an ordinary
        `.pin()` does, from the place where the run's own feed wire starts. That
        wire ends on another pin, so no row can share it. A row or `.pin()` adds
        no wire when it starts at that place, at a pin of the run itself, or at
        a pin of the run that feeds it. A row through a sensor always has a wire
        of its own, because a link passes through no sensor.

        `self.fed_twice` gets the pin of each other row into such a pin, with
        the row and the `.pin()`, unless the two start at one place and share a
        wire. The contacts of an odd return, such as `And(PLC1.y[1], M)`, count
        as a row there.
        """
        col, nodes, bar, land = self.col, self.nodes, self.col.bar, self._land_on
        runs = self._link_fed(standing)
        loops = self._loop_feeds(standing, runs, uf)
        linked = UnionFind({}, [c for c in standing if c.kind == "link"]).find

        def same(c: Connection, p: Connection) -> bool:
            return col.same_place(land(c.a), land(p.a)) or self._end(c.a, uf) == self._end(p.a, uf)

        def repeat(c: Connection) -> bool:
            at, pin = linked(land(c.a)), land(c.b)
            for p in runs.get(pin, []):
                if at == linked(land(p.a)) or same(c, p):
                    fed.setdefault(id(c), p)
            return at == linked(pin) or id(c) in fed

        pins: dict[int, list[Connection]] = {}
        rows = []
        repeats: set[int] = set()
        # The `.pin()` that feeds the pin of each row that adds no wire.
        fed: dict[int, Connection] = {}
        for c in standing:
            asks_wire = c.kind in ("row", "pin") and land(c.a) != land(c.b) and id(c) not in loops
            if asks_wire and not c.windows and repeat(c):
                repeats.add(id(c))
            elif is_bond(col, c):
                continue
            elif c.decl is None or isinstance(c.decl.target, Switched):
                if asks_wire:
                    rows.append(c)
            elif c.kind != "link":
                pins.setdefault(land(c.b), []).append(c)
        chained = [c for c in standing if c.chain is not None]
        standing = [c for c in standing if not is_bond(col, c)]
        asks: list[tuple[Connection, Connection]] = []
        shared: set[int] = set()
        for c in rows:
            pin = land(c.b)
            by = pins.get(pin, [])
            if any(same(c, p) for p in by):
                shared.add(pin)
            elif by := by + runs.get(pin, []):
                first = min(
                    by,
                    key=lambda p: (nodes[p.a].kind != "terminal", nodes[p.a].key, nodes[p.b].key),
                )
                asks.append((c, first))
        ending = {id(el) for el in col.feeds}
        maybe = {
            id(c)
            for c, _ in asks
            if c.kind == "row" and not c.windows and id(c.element) not in ending
        }
        rest = [c for c in standing if id(c) not in maybe]
        whole = UnionFind(self.joined, rest)
        tied = UnionFind({}, [c for c in rest if c.kind in _TIES or c.decl and self._between(c)])
        tapped = {(bar(c.a), tied.find(c.b)) for c in rest}
        taps = {id(el) for el, _ in col.taps}
        served: list[tuple[Connection, Connection]] = []
        for c, by in asks:
            named = nodes[c.a].kind in ("rail", "supply")
            named |= id(c.a_by) in taps and (bar(c.a), tied.find(c.b)) in tapped
            # Another row already draws the wire of the jumper. Without a wire of its own, the line of
            # this row would be a page fault.
            named &= nodes[by.a].kind == "terminal" or land(c.b) not in shared
            ends_here = land(by.b) == land(c.b)
            if not (id(c) in maybe and named and whole.find(c.a) == whole.find(c.b)):
                self.fed_twice.append((by.b if ends_here else land(c.b), c, by))
                continue
            repeats.add(id(c))
            fed[id(c)] = by
            if ends_here:
                served.append((c, by))
        # A chain starts with the `.pin()` only when one of its rows lands on the pin where that
        # wire ends. Otherwise no row draws the wire, and the line runs from the start of the block.
        ends = {(id(c.first or c), land(c.b)) for c in chained}
        begins = []
        for c in chained:
            first = c.first or c
            by = fed.get(id(first), first)
            begins.append((c, by if (id(first), land(by.b)) in ends else first))
        # A supplied link can already join a row of a `chain()` to the row before. If a `.pin()`
        # also feeds that pin from the start of the chain, the page draws the wire of the
        # `.pin()` for the row.
        links = [(c, by) for c, by in begins if c.first and by.decl and id(c) in repeats]
        served += [(c, by) for c, by in links if land(c.b) == land(by.b)]
        self.chained_past = {
            id(p) for c, by in begins for p in pins.get(land(c.b), ()) if p is not by
        }
        return repeats, served, begins

    def _between(self, c: Connection) -> bool:
        """Say whether *c* joins two device pins, and neither is a source."""
        return all(self.nodes[n].kind == "pin" and not self.nodes[n].source for n in (c.a, c.b))

    def _loop_feeds(
        self, standing: list[Connection], runs: Mapping[int, list[Connection]], uf: UnionFind
    ) -> set[int]:
        """Return the ids of the rows and `.pin()`s that are the only feed of a jumpered run.

        The links of a run bring the circuit only if the run's own feed wire
        does. In a loop of runs, that wire leads back to the run. The first row
        or `.pin()` that joins the loop to something else then feeds it, so its
        pin has one feed.
        """
        nodes = self.nodes
        joining = [c for c in standing if not is_bond(self.col, c)]
        found = [c for c in joining if c.kind in ("row", "pin") and self._land_on(c.b) in runs]
        asked = {id(c) for c in found}
        piece = UnionFind(self.joined, [c for c in joining if id(c) not in asked])
        names: dict[tuple[int, str], int] = {}
        for n in {n for c in standing for n in (c.a, c.b)}:
            piece.union(n, names.setdefault(self._end(n, uf), n))
        feeds: set[int] = set()
        # A wire from a terminal of a bank sorts before a wire from the bank's bar, because the
        # collector makes a bank's terminal nodes before its bar.
        for c in sorted(found, key=lambda c: (nodes[c.b].key, nodes[c.a].key)):
            if piece.find(c.a) != piece.find(c.b):
                piece.union(c.a, c.b)
                feeds.add(id(c))
        return feeds

    def _leads(self, standing: list[Connection]) -> None:
        """Find the flying leads of the pre-made cables that plug into a host.

        A flying lead is a plug pin of a pre-made cable that no other face
        of the cable lists, such as a lead of a home run whose far end is
        loose in the panel. A pin of a cable with a plug at each end, such as
        a cable between a card and a module, is in two faces, so it is no
        flying lead. The faces of the cable decide it, and the order of the
        mounts doesn't. Its place is the socket pin that it plugs into,
        or the bar of that pin's bank (`Collected.bar`).

        `self.lead_at` maps each place with leads of one cable to a lead.
        Every end of a wire at that place lands on the lead (`_land_on`).
        That holds for a sensor's BN on a port of a field box, and for a row
        that names the bank `BOX1.P` or the terminal `BOX1["3.4"]`. Two
        leads of one cable at one place, such as BU and BU2 of a home run
        on the 0 V bank, are parallel conductors. The wire lands on the
        first in the cable's pin order, and the other is spare until a wire
        names it. A place with leads of two cables gets none, because the
        build would have to guess which cable a wire takes. It goes in
        `self.crowded`, for the check `cable-crowded`. `self.leads` holds
        every lead.

        A loose end of a pre-made cable with no plug face, such as a core
        of a `FieldBox`, is a lead too (`DeviceRec.loose`). Its place is the
        pin itself. In such a box the plug pins of two sensors can sit on one
        core, and they land on it as they would on a flying lead.

        `self.landed` maps each plug pin to the lead, when the place under
        the plug pin has a lead and the plug pin is no lead.
        `Model.lead_of` is `self.landed`. A lead that no wire lands on goes
        in `self.idle_leads` (`_wires`).
        """
        found: dict[int, list[int]] = {}
        seat: dict[int, int] = {}
        for c in standing:
            if c.kind != "mount":
                continue
            seat.setdefault(c.b, c.a)
            node = self.nodes[c.b]
            rec, pin = node.device, node.pin
            if rec is None or pin is None or not rec.premade:
                continue
            # A pin that a second face lists is a core between two places, never loose.
            if sum(pin in face.pins for face in rec.attach.values()) > 1:
                continue
            found.setdefault(self.col.bar(c.a), []).append(c.b)
        self.seat = seat
        self.leads = {lead for there in found.values() for lead in there}
        self.lead_at = {}
        self.crowded = []
        for place, there in found.items():
            cables = {id(self.nodes[lead].device) for lead in there}
            if len(cables) > 1:
                self.crowded.append((place, tuple(sorted(set(there)))))
                continue
            # The leads of one cable at one place are parallel conductors. A wire there lands on
            # the first of them in the cable's pin order, which the file's order can't change.
            self.lead_at[place] = min(there, key=self._pin_order)
        self.crowded.sort()
        # A pre-made cable with no plug face, such as a box whose cable is molded on, is loose
        # at its far end. The place of each of its leads is the pin itself. A screw of the box is
        # no lead, so a wire lands on it as on the pin of any device.
        for rec in self.project.devices:
            if rec.premade and not any(f.plug for f in rec.attach.values()):
                for name in rec.loose:
                    core = self.col.pin(rec, name)
                    self.leads.add(core)
                    self.lead_at.setdefault(self.col.bar(core), core)
        self.landed = {
            plug: lead
            for plug in seat
            if (lead := self.lead_at.get(self.col.bar(_down(plug, seat)))) is not None
            and plug not in self.leads
        }

    def _idle_leads(self, seat: Mapping[int, int]) -> set[int]:
        """Return the cores that no plug sits on, which are spare when no wire reaches them either.

        A core is a lead (`_leads`): a flying lead, or a loose end of a
        pre-made cable with no plug face, such as a core of a `FieldBox`. A
        core with a plug on it is left out, so an unwired pin of the plug,
        such as a sensor's output, is still `unconnected-pin`.
        The second of two parallel leads is in, because no wire lands on it
        unless a wire names it.
        """
        bar = self.col.bar
        # The places that a plug other than a lead sits on.
        taken = {bar(_down(plug, seat)) for plug in seat if plug not in self.leads}
        # A wire to the place of parallel leads lands on the first of them, so the others are
        # spare until a wire names them, whatever plug sits there.
        crowded = {lead for _, there in self.crowded for lead in there}
        parallel = self.leads - set(self.lead_at.values()) - crowded
        return parallel | {n for n in self.leads if bar(_down(n, seat)) not in taken}

    def _pin_order(self, n: int) -> int:
        """Return where pin node *n* stands in the pins of its device, as the class declares them."""
        node = self.nodes[n]
        assert node.device is not None and node.pin is not None
        return list(node.device.pins).index(node.pin)

    def _land_on(self, node: int) -> int:
        """Return the node that a wire to *node* lands on.

        A mounted plug pin lands on the socket pin at the bottom of its
        stack (`_down`). An end whose place has a lead lands on that lead
        (`_leads`), whether it is a plug pin, a terminal or a bank. An end
        that is a lead itself, such as the second of two parallel leads,
        stays on it.
        """
        if node in self.leads:
            return node
        under = _down(node, self.seat)
        lead = self.lead_at.get(self.col.bar(under))
        return under if lead is None else lead

    def _end(self, n: int, uf: UnionFind) -> tuple[int, str]:
        """Return a key that is the same for two nodes that are one end of a wire.

        Supply names with one text on one point are one end.
        """
        node = self.nodes[n]
        return (uf.find(n), node.text) if node.kind == "supply" else (n, "")

    def _wire_node(self, c: Connection) -> int:
        """Return the end of *c* whose point names the wire: the earth end of a bond.

        In the connection of a `.pin()`, `c.a` is the rail or the terminal. In a bond
        between two earth rails, the named end is the rail that the row ends on.
        """
        if is_bond(self.col, c) and c.b in self.col.earth:
            return c.b
        return c.a

    def _link_fed(self, standing: list[Connection]) -> dict[int, list[Connection]]:
        """Return each pin that a supplied link reaches from its run's feed pin, with the feed wires.

        A pin has two feed wires when two runs meet there.
        """
        fed: dict[int, list[Connection]] = {}
        for run in self.col.runs:
            links = [c for c in standing if c.kind == "link" and c.decl is run.decl]
            for feed in standing:
                if feed.kind == "feed" and feed.decl is run.decl:
                    for pin in _reach({feed.b}, links) - {feed.b}:
                        fed.setdefault(self._land_on(pin), []).append(feed)
        return fed

    def _points(
        self, uf: UnionFind, first_wire: dict[int, int], bonded: set[int]
    ) -> tuple[list[ModelPoint], dict[int, int]]:
        """Return the points, and the point of each node on one.

        A point is a group of two or more nodes, or one node that carries a
        number, a bond or a wire. When a bank's only wire runs between two of
        its terminals, the bank's bar is then such a node. Points come in
        the order of their first wire. The joined screws of one supply
        output are not a point when nothing else is on them, because nothing
        uses them.
        """
        col = self.col
        members: dict[int, list[int]] = {}
        for node in self.nodes:
            # A point lists a bank by its bar and leaves the bank's terminals out.
            if node.index not in col.bars:
                members.setdefault(uf.find(node.index), []).append(node.index)
        labeled = {uf.find(label.node) for label in col.labels}
        alone = labeled | bonded | first_wire.keys()

        def unused_output(nodes: list[int]) -> bool:
            return len({self.joined.get(n) for n in nodes}) == 1 and nodes[0] in self.joined

        roots = [
            r
            for r, nodes in members.items()
            if (len(nodes) > 1 and not unused_output(nodes)) or r in alone
        ]
        least = {r: min(self.nodes[n].key for n in members[r]) for r in roots}
        # A point with no wire comes after every point that has one.
        roots.sort(key=lambda r: (r not in first_wire, first_wire.get(r, 0), least[r]))
        names: dict[int, list[str]] = {}
        for point, node in col.bound:
            if point.name:
                names.setdefault(uf.find(node), []).append(point.name)
        points: list[ModelPoint] = []
        point_of: dict[int, int] = {}
        for index, root in enumerate(roots):
            nodes = tuple(sorted(members[root], key=lambda n: self.nodes[n].key))
            for n in nodes:
                point_of[n] = index
            point_of |= {n: index for n, bar in col.bars.items() if bar in nodes}
            points.append(
                ModelPoint(
                    index=index,
                    id=self._point_id(nodes),
                    nodes=nodes,
                    sources=self._sources(nodes),
                    rails=tuple(n for n in nodes if self.nodes[n].kind in ("rail", "supply")),
                    numbers=tuple(
                        sorted(
                            (x for x in col.labels if uf.find(x.node) == root),
                            key=lambda x: (x.where.file, x.where.line, x.order),
                        )
                    ),
                    first_wire=first_wire.get(root),
                    as_names=tuple(sorted(set(names.get(root, [])))),
                )
            )
        return points, point_of

    def _point_id(self, nodes: tuple[int, ...]) -> NodeId:
        """Return the id of the point that holds *nodes*, which are sorted by key.

        The id is the first Source pin. A point with none takes its first rail
        or supply output whose id no other rail or supply output has, then its
        first pin, then its first terminal or core, then its first node.
        Two rails declared with one name are two points, so
        neither name is an id. A rail and a supply output with one name have
        two ids of two kinds, so each name can still be an id.
        """
        found = [self.nodes[n] for n in nodes]
        for wanted in (
            lambda node: node.kind == "pin" and node.source,
            lambda node: node.kind in ("rail", "supply") and node.id not in self.named_twice,
            lambda node: node.kind == "pin",
            lambda node: node.kind == "terminal",
        ):
            for node in found:
                if wanted(node):
                    return node.id
        return found[0].id

    def _sources(self, nodes: tuple[int, ...]) -> tuple[int, ...]:
        """Return the rails and Source pins among *nodes*, with one pin for each joined group.

        Source pins that a device joins inside are one source. The pin kept
        for them is one that a supply name labels, if there is one.
        """
        labeled = {self.nodes[n].supply_of for n in nodes}
        found: dict[int, int] = {}
        for n in sorted(nodes, key=lambda n: (n not in labeled, self.nodes[n].key)):
            if self.nodes[n].source:
                found.setdefault(self.joined.get(n, n), n)
        return tuple(sorted(found.values(), key=lambda n: self.nodes[n].key))

    def _bonds(
        self, standing: list[Connection], points: list[ModelPoint], point_of: dict[int, int]
    ) -> list[Bond]:
        """Return each bond in *standing*, one for each two points that bonds connect."""
        bonds: dict[tuple[int, int], Bond] = {}
        earth = self.col.earth
        for c in standing:
            if not is_bond(self.col, c):
                continue
            earth_node, other = (c.b, c.a) if c.b in earth else (c.a, c.b)
            pe, po = point_of.get(earth_node), point_of.get(other)
            if pe is None or po is None or pe == po:
                continue
            if earth_node not in earth:
                # The wire lands on a ground terminal. The bond names the rail behind it.
                earth_node = points[pe].sources[0]
            bonds.setdefault((po, pe), Bond(pe, po, earth_node, other, c))
        return list(bonds.values())

    def _links(self, standing: list[Connection]) -> list[ModelLink]:
        col = self.col
        fitted = {
            (id(c.decl.device), frozenset((self.nodes[c.a].pin, self.nodes[c.b].pin)))
            for c in standing
            if c.kind == "link" and c.decl is not None
        }
        covers: dict[tuple[int, str], PinDecl] = {}
        for run in col.runs:
            for name in run.pins:
                covers[(id(run.decl.device), name)] = run.decl
        links: list[ModelLink] = []
        for rec in self.project.devices:
            for group in rec.links:
                for a, b in zip(group, group[1:], strict=False):
                    decl = covers.get((id(rec), a)) or covers.get((id(rec), b))
                    on = (id(rec), frozenset((a, b))) in fitted
                    gone = self.lost.get(id(decl), set()) if decl is not None else set()
                    links.append(ModelLink(rec.tag, (a, b), on, decl, bool({a, b} & gone)))
        return links


_Ends = frozenset[int]


def _seated(c: Connection, land: Callable[[int], int]) -> Connection:
    """Return *c* with each end moved to the node that *land* says its wire lands on.

    A mounted plug pin moves to the socket pin under it, and an end at a
    place with one flying lead moves to that lead (`_Resolver._land_on`).
    Return *c* itself when no end moves.
    """
    a, b = land(c.a), land(c.b)
    if (a, b) == (c.a, c.b):
        return c
    return replace(c, a=a, b=b)


def _down(node: int, seat: Mapping[int, int]) -> int:
    """Return the socket pin at the bottom of the stack under *node*, or *node* when it is no plug pin."""
    seen = {node}
    while node in seat and seat[node] not in seen:
        node = seat[node]
        seen.add(node)
    return node


def _names_less(col: Collected, ends: _Ends, others: list[_Ends]) -> bool:
    """Return True if one of *others* names a terminal of a bank where *ends* names only the bank.

    All of *others* join the same two places. A wire that names less than
    another is a repeat of it.
    """
    return any(ends != other and ends <= other | set(map(col.bar, other)) for other in others)


def _reach(start: set[int], links: list[Connection]) -> set[int]:
    """Return the nodes that *links* reach from *start*, *start* included."""
    reached = set(start)
    grew = True
    while grew:
        grew = False
        for c in links:
            if (c.a in reached) != (c.b in reached):
                reached |= {c.a, c.b}
                grew = True
    return reached


def _same_sources(col: Collected) -> dict[int, int]:
    """Return each Source pin that `Joins` put with another, mapped to the first of its group.

    Such pins are one source, such as the two + screws of a DIN-rail supply.
    The pins of a group are all plus or all minus, so a type that joins a
    plus pin to a minus pin makes no group of them. `Joins` that share a pin
    make one group, whether or not the shared pin is a Source pin.
    """
    joins = [c for c in col.connections if c.kind == "join"]
    uf = UnionFind({}, joins)
    groups: dict[tuple[int, bool], set[int]] = {}
    for n in {n for c in joins for n in (c.a, c.b)}:
        if col.nodes[n].source:
            groups.setdefault((uf.find(n), col.nodes[n].minus), set()).add(n)
    return {n: min(same) for same in groups.values() if len(same) > 1 for n in sorted(same)}


def _closed(col: Collected, ties: UnionFind) -> list[_Group]:
    """Return each group of pins that *ties* connect, with a `Joins` among its ties.

    *ties* holds every tie of *col*: mounting, a device's jumper and a
    `Joins`. Pins that ties connect through other pins are in one group too.
    The groups come in order of their lowest pin.
    """
    joins: dict[int, list[Connection]] = {}
    for c in col.connections:
        if c.kind == "join":
            joins.setdefault(ties.find(c.a), []).append(c)
    nodes: dict[int, list[int]] = {}
    for n in range(len(col.nodes)):
        if ties.find(n) in joins:
            nodes.setdefault(ties.find(n), []).append(n)
    return [_Group(tuple(nodes[root]), tuple(joins[root])) for root in sorted(joins)]


def _place(where: Where) -> tuple[str, int]:
    return (where.file, where.line)


def _spot(where: Where) -> tuple[str, int, int]:
    return (where.file, where.line, where.col)


def _tied(ties: list[Connection], joined: Mapping[int, int]) -> dict[int, list[int]]:
    """Return each pin that *ties* connect, mapped to its group of tied pins, lowest first.

    The *joined* Source pins are tied to each other too.
    """
    ends = [(c.a, c.b) for c in ties] + list(joined.items())
    uf = UnionFind(joined, ties)
    groups: dict[int, list[int]] = {}
    for pair in ends:
        for node in pair:
            group = groups.setdefault(uf.find(node), [])
            if node not in group:
                group.append(node)
    out: dict[int, list[int]] = {}
    for group in groups.values():
        group.sort()
        for node in group:
            out[node] = group
    return out


def _cause(claims: list[Claim]) -> tuple[str, Where | None]:
    """Return what put a pin on its point, from the claims that stand, and where for a `.pin()`."""
    kinds = [c.connection.kind for c in claims]
    pairs = (("row", "row"), ("or", "row"), ("mount", "mount"), ("jumper", "jumper"))
    for kind, cause in (*pairs, ("supply", "supply")):
        if kind in kinds:
            return cause, None
    first = min(claims, key=lambda c: _place(c.connection.where))
    return "pin", first.connection.where


# ── names ───────────────────────────────────────────────────────────────


def _spread(
    uf: UnionFind, start: set[int], leads: list[tuple[int, int]], ends: set[int]
) -> set[int]:
    """Return the groups of *start*, and each group that a lead takes to one of them.

    A lead is a group and a pin. A lead takes its group in when the pin is
    in a group already taken in, or is one of *ends*. The pass repeats until
    no lead takes in another group, so the order of *leads* changes nothing.
    """
    groups = set(start)
    grown = True
    while grown:
        grown = False
        for group, far in leads:
            if group not in groups and (uf.find(far) in groups or far in ends):
                groups.add(group)
                grown = True
    return groups


def _spares(model: Model, idle: set[int]) -> list[NodeId]:
    """Return the ids of the pins left with no wire on purpose, in device and pin order.

    A pin that only a join inside its device connects is a spare, and so
    is each pin of *idle*, the contacts and the sides that nothing uses.
    """
    col = model.collected
    declared = {id(d.device) for d in model.project.spare_decls}
    spares: list[NodeId] = []
    for rec in model.project.devices:
        if id(rec) not in col.used and id(rec) not in declared:
            continue
        for name, pin in rec.pins.items():
            node = col.pin(rec, name)
            if node in model.wired:
                continue
            joined = node in model.connected
            spare = pin.spare or node in col.empty
            if joined or node in model.spared or spare or node in idle:
                spares.append(model.id(node))
    return spares
