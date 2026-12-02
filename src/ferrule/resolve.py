"""Resolve the collected connections into points, bonds, wires and names.

`resolve()` is the build's second pass. It reads the complete list that
`collect()` returned, so nothing it decides depends on the order of rows,
sheets or declarations. Only derived numbers follow source order, and a
finding's line can depend on it. The steps:

1. Bonds. A connection between an earth rail and a Source part's pin, as
   in `PWS1.pin("-", PE)`, bonds that supply output to earth. A bond joins
   no points.
2. Conflicts. A pin is contested when a `.pin()` claims it and its claims
   name more than one place. The drawing (rows, mounting and device
   jumpers) and the `.pin()`s that claim no contested pin decide where it
   goes. A `.pin()` that disagrees with the drawing is left out. When only
   `.pin()`s claim a pin and they disagree, all of them are left out and the
   pin is on no point.
3. Joins. Pins that a device type joins inside the device are one point
   once something else connects one of them. When other connections put
   two of them on different points, the join is left out and the model
   lists it in `apart`, for a check to report.
4. Points: the groups of nodes that the remaining connections join.
5. Wires: one for each remaining connection, in source order. Mounting,
   joins and supplied links are not wires, and neither is a row or
   `.pin()` that mounting or a supplied link already makes, or a repeat of
   a wire.
6. Names: a rail or supply name, else the first number written in the rows,
   else the lock's number, else the next free number in source order.

The result is a Model, which the checks read. Resolution reports nothing.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from typing import Literal

from ferrule.connect import DRAWN, Collected, Connection, Label, Run, run_connections
from ferrule.findings import Where
from ferrule.lock import Lock
from ferrule.parts import Contact
from ferrule.project import DeviceRec, PinDecl, RecordedProject, UnusedDecl

Origin = Literal["rail", "inline", "lock", "derived"]
_DIGITS = "0123456789"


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
class Conflict:
    """A `.pin()` that the build left out, because it puts a pin on another point.

    `kind` is the finding it becomes. `other` names the point that the pin
    stays on, or the point of the `.pin()` that disagrees with it. `cause`
    says what put the pin there: `"row"`, `"mount"`, `"jumper"`, `"supply"`
    or `"pin"`, with `cause_where` and `by` for a `.pin()`. `"cut"` marks a
    pin that its jumpered run no longer reaches. For `"symmetric-fed"`, `row` is the
    row that lands on the side the `.pin()` feeds.
    """

    kind: Literal["pin-two-points", "linked-apart", "symmetric-fed"]
    pin: int
    decl: PinDecl
    other: str
    cause: str
    cause_where: Where | None = None
    row: Connection | None = None
    by: PinDecl | None = None


@dataclass(eq=False)
class ModelPoint:
    """One circuit point of the resolved model.

    `nodes` are sorted so that they do not depend on the order of the rows.
    `sources` are its rails and Source pins. `rails` are its rail and supply
    nodes. `numbers` are the wire numbers written on it, in the order they appear in the files.
    `hits` are the lock entries keyed by a pin on it, by line in the lock,
    for a point with a wire. `first_wire` is the index of its first wire.
    `as_names` are the names that `as` gave a line on it.
    """

    index: int
    id: str
    nodes: tuple[int, ...]
    sources: tuple[int, ...]
    rails: tuple[int, ...]
    numbers: tuple[Label, ...]
    hits: tuple[tuple[str, str], ...]
    first_wire: int | None
    as_names: tuple[str, ...]
    name: str | None = None
    origin: Origin | None = None
    where: Where | None = None
    anchor: str | None = None

    @property
    def wired(self) -> bool:
        return self.first_wire is not None


@dataclass(frozen=True)
class Bond:
    """A connection that bonds the source *other_node* to the earth rail *earth_node*."""

    earth: int
    other: int
    earth_node: int
    other_node: int
    connection: Connection


@dataclass(frozen=True)
class ModelWire:
    """A connection that is a wire, and the point whose name it carries."""

    connection: Connection
    point: int


@dataclass(frozen=True)
class ModelLink:
    """A supplied link between two adjacent pins of a device, and the `.pin()` that covers it.

    `lost` is True when the build took one of the two pins out of that
    `.pin()`, which a finding already reports.
    """

    device: str
    pins: tuple[str, str]
    fitted: bool
    decl: PinDecl | None
    lost: bool = False


@dataclass(frozen=True, eq=False)
class Apart:
    """A group of pins that *device* joins inside, which other connections put on different points.

    `pins` are the pins of the group that something else connects, in the
    order that the type lists them.
    """

    device: DeviceRec
    pins: tuple[str, ...]


@dataclass
class Model:
    """The resolved model: what every check reads, and what the built project is made from.

    `connections` are the connections that stand after conflicts, in source
    order. `point_of` maps each node on a point to the point's index.
    `connected` holds the pin nodes that a standing connection or a cable
    reaches, and `wired` the ones that a standing connection other than a
    join reaches, or a cable. `unresolved` holds pin nodes that a finding already covers.
    `lock_nodes` maps each lock key to its pin node, or None when no such
    pin is declared. `unused` maps each pin node that `.unused()` names to
    its declaration. `spares` lists the pins left unconnected on purpose.
    `apart` lists the joined pin groups that other connections put on
    different points.
    """

    project: RecordedProject
    collected: Collected
    lock: Lock
    connections: list[Connection]
    conflicts: list[Conflict]
    points: list[ModelPoint]
    point_of: dict[int, int]
    bonds: list[Bond]
    wires: list[ModelWire]
    links: list[ModelLink]
    connected: set[int]
    wired: set[int]
    unresolved: set[int]
    lock_nodes: dict[str, int | None]
    unused: dict[int, UnusedDecl]
    spares: list[str] = field(default_factory=list)
    apart: list[Apart] = field(default_factory=list)

    def text(self, node: int) -> str:
        """Return how the wire list writes *node*."""
        return self.collected.nodes[node].text

    def galvanic(self) -> list[Connection]:
        """Return the standing connections that join points, which is every one but a bond."""
        return [c for c in self.connections if not is_bond(self.collected, c)]

    def path(self, a: int, b: int) -> list[Connection]:
        """Return the connections on a shortest path from node *a* to node *b*."""
        links: dict[int, list[tuple[int, Connection]]] = {}
        for c in self.galvanic():
            links.setdefault(c.a, []).append((c.b, c))
            links.setdefault(c.b, []).append((c.a, c))
        came: dict[int, tuple[int, Connection] | None] = {a: None}
        queue = deque([a])
        while queue:
            node = queue.popleft()
            if node == b:
                break
            for nxt, c in links.get(node, []):
                if nxt not in came:
                    came[nxt] = (node, c)
                    queue.append(nxt)
        steps: list[Connection] = []
        node = b
        while came.get(node) is not None:
            prev, c = came[node]  # ty: ignore[not-iterable]
            steps.append(c)
            node = prev
        return steps


def is_bond(collected: Collected, c: Connection) -> bool:
    """Say whether *c* bonds a supply to earth: one end is the earth rail, the other a Source pin.

    Only a supply's own pin is bonded, as in `PWS1.pin("-", PE)`. A rail or
    any other pin that a connection joins to the earth rail is on its point.
    """

    def supply_pin(index: int) -> bool:
        node = collected.nodes[index]
        return node.kind == "pin" and node.source

    return (c.a in collected.earth and supply_pin(c.b)) or (
        c.b in collected.earth and supply_pin(c.a)
    )


def resolve(project: RecordedProject, collected: Collected, lock: Lock) -> Model:
    """Return the resolved model of *collected*, naming points from *lock*."""
    return _Resolver(project, collected, lock).run()


class _UnionFind:
    def __init__(self, size: int) -> None:
        self.parent = list(range(size))

    def find(self, node: int) -> int:
        while self.parent[node] != node:
            self.parent[node] = self.parent[self.parent[node]]
            node = self.parent[node]
        return node

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)


class _Resolver:
    def __init__(self, project: RecordedProject, collected: Collected, lock: Lock) -> None:
        self.project = project
        self.col = collected
        self.lock = lock
        self.nodes = collected.nodes
        self.runs = {id(run.decl): run for run in collected.runs}
        self.conflicts: list[Conflict] = []
        self.lost: dict[int, set[str]] = {}
        self.unresolved = set(collected.unresolved)
        self.claims: dict[int, list[Claim]] = {}
        self.mounted: dict[int, list[int]] = {}

    def run(self) -> Model:
        col = self.col
        # A join decides nothing about where a pin goes, so it is no claim and no evidence.
        galvanic = [c for c in col.connections if not is_bond(col, c) and c.kind != "join"]
        self.mounted = _mounted(galvanic)
        self.claims = self._claims(galvanic)
        self._resolve_conflicts(galvanic)
        standing, run_pins = self._standing()
        standing, apart = self._joins(standing)
        uf = _UnionFind(len(self.nodes))
        for c in standing:
            if not is_bond(col, c):
                uf.union(c.a, c.b)
        wires_by_root, wire_list = self._wires(standing, run_pins, uf)
        bonded = {uf.find(n) for c in standing if is_bond(col, c) for n in (c.a, c.b)}
        points, point_of = self._points(uf, wires_by_root, bonded)
        wires = [ModelWire(c, point_of[self._wire_node(c)]) for c in wire_list]
        bonds = self._bonds(standing, point_of)
        connected = {c.a for c in standing} | {c.b for c in standing} | col.ports
        connected = {n for n in connected if self.nodes[n].kind == "pin"}
        wired = {n for c in standing if c.kind != "join" for n in (c.a, c.b)} | col.ports
        wired = {n for n in wired if self.nodes[n].kind == "pin"}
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
            unresolved=self.unresolved,
            lock_nodes={key: self._lock_node(key) for key in self.lock.numbers},
            unused={
                col.pin(decl.device, name): decl
                for decl in reversed(self.project.unused_decls)
                for name in decl.pins
            },
        )
        model.apart = apart
        _name_points(model)
        model.spares = _spares(model)
        return model

    # ── conflicts ───────────────────────────────────────────────────────

    def _claims(self, galvanic: list[Connection]) -> dict[int, list[Claim]]:
        """Return the claims on each pin, keyed by the pin that stands for its point.

        Mounting joins pins into one point and places it nowhere. A claim on
        any of those pins is a claim on that point, so their claims are judged
        together, under the lowest of the pins. A pin that `as` names is on
        that named point, so the row that names it claims it there.
        """
        claims: dict[int, list[Claim]] = {}

        def add(claim: Claim) -> None:
            key = self.mounted[claim.pin][0] if claim.pin in self.mounted else claim.pin
            claims.setdefault(key, []).append(claim)

        for point, node in self.col.bound:
            if self.nodes[node].kind == "pin":
                named = Connection("row", node, node, point.where, None, -1)
                add(Claim(node, node, named, 0))
        for c in galvanic:
            if c.kind == "mount":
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
    ) -> tuple[dict[int, list[Claim]], _UnionFind]:
        """Return the claims on *pin* grouped by the point that the evidence puts their far end on.

        The evidence is every connection that touches neither *pin* nor a pin
        that mounting joins to it, and does not come from a `.pin()` that
        claims a contested pin.
        """
        barred = {
            id(c.connection.decl) for other in contested for c in self.claims[other] if c.rank
        }
        group = set(self.mounted.get(pin, [pin]))
        uf = _UnionFind(len(self.nodes))
        for c in galvanic:
            if c.a not in group and c.b not in group and id(c.decl) not in barred:
                uf.union(c.a, c.b)
        found: dict[int, list[Claim]] = {}
        for claim in claims:
            found.setdefault(uf.find(claim.far), []).append(claim)
        return found, uf

    def _lose(
        self, pin: int, groups: dict[int, list[Claim]], winners: set[int], uf: _UnionFind
    ) -> None:
        """Leave out the `.pin()` claims on *pin* outside the *winners* groups, and report them.

        The winners are the groups that the drawing puts the pin in. With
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
        self.unresolved.update(self.mounted.get(pin, [pin]))
        ordered = sorted(decls.values(), key=lambda c: _place(c.connection.where))
        if not winners:
            # Each .pin() is reported against another one that disagrees with it.
            for claim in ordered:
                root = uf.find(claim.far)
                other = next(c for c in ordered if uf.find(c.far) != root)
                self._conflict(claim.pin, claim, self._describe(uf, [other]), "pin", other)
            return
        # A row that lands on the fed side is to blame only when no .pin() agrees with it.
        alone = all(c.rank == 0 for c in kept)
        fed_rows = [c.connection for c in kept if c.connection.fed and alone]
        for row in {id(r.where): r for r in fed_rows}.values():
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
            self._conflict(claim.pin, claim, other, cause[0], cause[1])

    def _conflict(
        self, pin: int, claim: Claim, other: str, cause: str, by: Claim | Where | None
    ) -> None:
        decl = claim.connection.decl
        assert decl is not None
        kind = "linked-apart" if id(decl) in self.runs else "pin-two-points"
        where = by.connection.where if isinstance(by, Claim) else by
        other_decl = by.connection.decl if isinstance(by, Claim) else None
        self.conflicts.append(
            Conflict(kind, pin, decl, other, cause, cause_where=where, by=other_decl)
        )

    def _describe(self, uf: _UnionFind, claims: list[Claim], pin: int | None = None) -> str:
        """Return the name of the point that *claims* put a pin on.

        That is a rail's or supply's name, else a name that `as` gave it, else
        its first pin other than *pin*. A row between two pins that mounting
        joins puts each on the other's point.
        """
        roots = {uf.find(c.far) for c in claims}
        named = [
            n for n in self.nodes if n.kind in ("rail", "supply") and uf.find(n.index) in roots
        ]
        if named:
            return min(named, key=lambda n: (n.kind != "rail", n.key)).text
        names = sorted(
            point.name for point, node in self.col.bound if point.name and uf.find(node) in roots
        )
        if names:
            return names[0]
        fars = [self.nodes[c.far] for c in claims if c.far != pin] or [
            self.nodes[c.far] for c in claims
        ]
        return min(fars, key=lambda n: n.key).text

    def text(self, node: int) -> str:
        return self.nodes[node].text

    def _standing(self) -> tuple[list[Connection], dict[int, tuple[str, ...]]]:
        """Return the connections without the lost claims, and the pins each run still links."""
        standing: list[Connection] = []
        for c in self.col.connections:
            decl = c.decl
            if decl is None or id(decl) not in self.lost:
                standing.append(c)
            elif c.kind == "pin" and self.nodes[c.b].pin not in self.lost[id(decl)]:
                standing.append(c)
        run_pins: dict[int, tuple[str, ...]] = {}
        for run in self.col.runs:
            lost = self.lost.get(id(run.decl), set())
            run_pins[id(run.decl)] = tuple(p for p in run.pins if p not in lost)
            if lost:
                rebuilt = run_connections(self.col, run, run_pins[id(run.decl)])
                standing += rebuilt
                self._cut(run, rebuilt, lost)
        standing.sort(key=lambda c: c.order)
        return standing, run_pins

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

    def _joins(self, standing: list[Connection]) -> tuple[list[Connection], list[Apart]]:
        """Return the connections with the joins that stand, and the joined groups that are apart.

        A group's joins stand when the other connections put the pins of the
        group that they reach on one point. With none reached, the joins
        would make a point that nothing uses. With two points, the pins are
        on no point together: the group is apart, and a finding reports it.
        """
        others = [c for c in standing if c.kind != "join" and not is_bond(self.col, c)]
        uf = _UnionFind(len(self.nodes))
        for c in others:
            uf.union(c.a, c.b)
        # A cable joins a port's pins to no point, so only a connection puts a pin on one.
        reached = {c.a for c in others} | {c.b for c in others}
        apart: list[Apart] = []
        dropped: set[int] = set()
        for rec in self.project.devices:
            for group in rec.joins:
                nodes = [self.col.pin(rec, name) for name in group]
                on = [n for n in nodes if n in reached]
                if len({uf.find(n) for n in on}) == 1:
                    continue
                dropped.update(nodes)
                if on:
                    apart.append(Apart(rec, tuple(self.nodes[n].pin or "" for n in on)))
                    self.unresolved.update(nodes)
        kept = [c for c in standing if c.kind != "join" or c.a not in dropped]
        return kept, apart

    # ── wires and points ────────────────────────────────────────────────

    def _wires(
        self, standing: list[Connection], run_pins: dict[int, tuple[str, ...]], uf: _UnionFind
    ) -> tuple[dict[int, int], list[Connection]]:
        """Return each point root's first wire index and the wires, in source order."""
        mounted = {frozenset((c.a, c.b)) for c in standing if c.kind == "mount"}
        fed = self._link_fed(standing, run_pins)
        wires: list[Connection] = []
        seen: set[tuple[bool, frozenset[int]]] = set()
        first: dict[int, int] = {}
        for c in standing:
            if c.kind in ("link", "mount", "join"):
                continue
            if c.kind in ("row", "pin") and (frozenset((c.a, c.b)) in mounted or c.b in fed):
                # Mounting or a supplied link already makes this connection.
                continue
            key = (c.kind == "jumper", frozenset((c.a, c.b)))
            if key in seen:
                continue
            seen.add(key)
            first.setdefault(uf.find(self._wire_node(c)), len(wires))
            wires.append(c)
        return first, wires

    def _wire_node(self, c: Connection) -> int:
        """Return the end of *c* whose point names the wire: the earth end of a bond."""
        if is_bond(self.col, c) and c.b in self.col.earth and c.a not in self.col.earth:
            return c.b
        return c.a

    def _link_fed(
        self, standing: list[Connection], run_pins: dict[int, tuple[str, ...]]
    ) -> set[int]:
        """Return the pins that a supplied link reaches from its run's feed pin."""
        fed: set[int] = set()
        for run in self.col.runs:
            links = [c for c in standing if c.kind == "link" and c.decl is run.decl]
            feeds = {c.b for c in standing if c.kind == "feed" and c.decl is run.decl}
            fed |= _reach(feeds, links) - feeds
        return fed

    def _points(
        self, uf: _UnionFind, first_wire: dict[int, int], bonded: set[int]
    ) -> tuple[list[ModelPoint], dict[int, int]]:
        """Return the points, and the point of each node on one.

        A point is a group of two or more nodes, or one node that carries a
        number or a bond. Points come in the order of their first wire.
        """
        col = self.col
        members: dict[int, list[int]] = {}
        for node in self.nodes:
            members.setdefault(uf.find(node.index), []).append(node.index)
        labelled = {uf.find(label.node) for label in col.labels}
        roots = [r for r, nodes in members.items() if len(nodes) > 1 or r in labelled | bonded]
        least = {r: min(self.nodes[n].key for n in members[r]) for r in roots}
        roots.sort(key=lambda r: (first_wire.get(r, len(col.connections)), least[r]))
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
            wired = root in first_wire
            pins = [self.nodes[n] for n in nodes if self.nodes[n].kind == "pin"]
            hits = [
                (key, number)
                for key, number in self.lock.numbers.items()
                if wired and self._lock_node(key) in nodes
            ]
            points.append(
                ModelPoint(
                    index=index,
                    id=(pins[0] if pins else self.nodes[nodes[0]]).text,
                    nodes=nodes,
                    sources=tuple(n for n in nodes if self.nodes[n].source),
                    rails=tuple(n for n in nodes if self.nodes[n].kind in ("rail", "supply")),
                    numbers=tuple(
                        sorted(
                            (x for x in col.labels if uf.find(x.node) == root),
                            key=lambda x: (x.where.file, x.where.line, x.order),
                        )
                    ),
                    hits=tuple(sorted(hits, key=lambda h: self.lock.lines.get(h[0], 0))),
                    first_wire=first_wire.get(root),
                    as_names=tuple(sorted(set(names.get(root, [])))),
                )
            )
        return points, point_of

    def _bonds(self, standing: list[Connection], point_of: dict[int, int]) -> list[Bond]:
        bonds: dict[tuple[int, int], Bond] = {}
        earth = self.col.earth
        for c in standing:
            if not is_bond(self.col, c):
                continue
            earth_node, other = (c.a, c.b) if c.a in earth else (c.b, c.a)
            pe, po = point_of.get(earth_node), point_of.get(other)
            if pe is None or po is None or pe == po:
                continue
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

    def _lock_node(self, key: str) -> int | None:
        tag, _, name = key.rpartition(":")
        rec = next((d for d in self.project.devices if d.tag == tag), None)
        if rec is None or name not in rec.pins:
            return None
        return self.col.pin(rec, name)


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


def _place(where: Where) -> tuple[str, int]:
    return (where.file, where.line)


def _mounted(galvanic: list[Connection]) -> dict[int, list[int]]:
    """Return each pin that mounting joins, mapped to its group of joined pins, lowest first."""
    uf = _UnionFind(max((max(c.a, c.b) for c in galvanic), default=-1) + 1)
    for c in galvanic:
        if c.kind == "mount":
            uf.union(c.a, c.b)
    groups: dict[int, list[int]] = {}
    for c in galvanic:
        if c.kind == "mount":
            for node in (c.a, c.b):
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


def _name_points(model: Model) -> None:
    """Name each point: rail, inline number, lock entry, then a derived number."""
    nodes = model.collected.nodes
    for point in model.points:
        rails = [nodes[n] for n in point.rails]
        if rails:
            first = min(rails, key=lambda n: (n.kind != "rail", n.key))
            point.name, point.origin, point.where = first.text, "rail", first.where
        elif point.numbers:
            label = point.numbers[0]
            point.name, point.origin, point.where = label.text, "inline", label.where
        elif point.hits:
            key, number = point.hits[0]
            point.name, point.origin, point.where = number, "lock", model.lock.where(key)
            point.anchor = key
    if model.project.numbering != "sequential":
        return
    used = [label.text for label in model.collected.labels]
    used += list(model.lock.numbers.values())
    nxt = 1 + max((int(n) for n in used if n and all(c in _DIGITS for c in n)), default=0)
    for point in model.points:
        if point.wired and point.name is None:
            point.name, point.origin, point.where = str(nxt), "derived", None
            point.anchor = _anchor(model, point)
            nxt += 1


def _anchor(model: Model, point: ModelPoint) -> str | None:
    """Return the pin end of the point's first wire, which keys its number in the lock."""
    if point.first_wire is None:
        return None
    c = model.wires[point.first_wire].connection
    for node in (c.a, c.b):
        if model.collected.nodes[node].kind == "pin" and model.point_of.get(node) == point.index:
            return model.text(node)
    return None


def _spares(model: Model) -> list[str]:
    """Return the pins left with no wire on purpose, in device and pin order.

    A pin that only a join inside its device connects is a spare.
    """
    col = model.collected
    other_sides: set[int] = set()
    used_sides = {(id(el.device), el.part, el.nc) for el in col.uses}
    for rec_id, part_name, nc in used_sides:
        rec = next(d for d in model.project.devices if id(d) == rec_id)
        part = rec.parts.get(part_name or "")
        if isinstance(part, Contact) and part.poles and part.nc:
            used = {p.name for pole in (part.nc if nc else part.poles) for p in pole}
            other = {p.name for pole in (part.poles if nc else part.nc) for p in pole}
            other_sides.update(col.pin(rec, name) for name in other - used)
    declared = {id(d.device) for d in model.project.unused_decls}
    spares: list[str] = []
    for rec in model.project.devices:
        if id(rec) not in col.used and id(rec) not in declared:
            continue
        for name, pin in rec.pins.items():
            node = col.pin(rec, name)
            if node in model.wired:
                continue
            joined = node in model.connected
            if joined or node in model.unused or pin.spare or node in other_sides:
                spares.append(model.text(node))
    return spares
