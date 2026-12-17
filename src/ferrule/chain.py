"""Chain the wires of a full device screw from device to device (decisions #112).

A drawing often branches one screw out to several devices:

    with wire(SS1):
        load(R1)
        load(R2)
        load(R3)

The rows ask for three wires on SS1:2, and the screw accepts two. So
`chain()` starts each wire after the first at the device before it, in the
order of the wire list:

    SS1:2 -> R1:A1
    R1:A1 -> R2:A1
    R2:A1 -> R3:A1

`chain()` runs after the build has named the points and picked the
terminals. It changes only where wires start. The points, the wire numbers
and the terminal picks are the same as without it.

The words used here:

- A *full screw* is a device pin with more wires than it accepts. A pin of
  a `Port` holds a plug, so it is never one. Rails, supply names, terminals
  and cable cores are not device screws.
- A *free wire* runs from the full screw to another device screw. A row, an
  `Or`, a `.pin()` or a `ret=` asks for it without naming a screw. Only free
  wires move.
- A *named wire* is a wire whose row names a screw, as `power(SS1["2"])`,
  `ret=R1["A2"]` and `.pin("X2", L1["X2"])` do. It stays where the row puts
  it.
- A *group* is the far end of a free wire, with every device screw that
  other wires join to it, screw to screw. If a row runs a wire from R1:A1 to
  R2:A1, the two screws are in one group.

The rules:

- One chain passes every group. The groups go in the order of their free
  wires, except that a group whose last screw has no room for one more
  wire goes last.
- The chain enters a group by the free wire to one of its devices. That
  wire starts where the chain left the group before. The chain leaves the
  group at the end of the wires that run on from that device, screw to
  screw. The build tries the devices in name order and takes the first
  whose exit has room for one more wire. If no exit has room, it takes the
  first device by name.
- The chain goes through the rows' own wires in a group, so the group's
  other free wires stay on the full screw. The chain never draws a second
  wire beside a row's wire.
- The chain starts at the full screw. If that doesn't fit, it starts at the
  far end of a named wire from the full screw, the last one in the wire
  list first. A named wire whose far end is joined to a group is no start.
- So the build has a short, fixed list of chains to try: one for each
  start. For each, it counts the wires on every screw that the chain
  touches. It keeps the first chain that leaves every screw within its
  limit. If none does, the wires stay as the rows draw them, and
  `screw-full` warns. The build tries no other chain, so a chain that
  would fit some other way may not be made. There are no partial chains.
- If two full screws share a screw on their chains, the wires of both stay
  as the rows draw them. So the order in which the build looks at the full
  screws changes nothing.

The device that a wire starts at depends on the order of the rows. Whether
a screw gets a chain does not: the groups, where the chain enters and
leaves each one, and the counts don't depend on that order.

The lock can fix the order of a chain (decisions #177). `write_lock()`
writes each chain as an entry: the full screw, then the screws that the
chain passes after it, in order. When the lock has an entry for a full
screw, the build follows the entry instead of the rules above, if these
hold:

- The entry lists every group once. For each group, it lists the far end
  of one free wire and then the screws that the wires run on to from that
  end. The groups may come in any order, and the entry may enter a group
  at any of its devices.
- If the chain starts at the far end of a named wire, that screw comes
  first.
- The chain fits, by the same count as above.
- No screw that the chain may pass is on the chain of another full screw.

Otherwise the build makes the chain by the rules above, as if the lock
had no entry. It adds the reason to `Model.stale_chains`, and the
`lock-chain` check reports it. An entry whose screw is not full gets a
reason too.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ferrule.connect import Node
    from ferrule.ids import PinId
    from ferrule.resolve import Model, ModelWire

MOVABLE = frozenset({"row", "or", "pin", "ret"})
"""The kinds of connection whose wire the chain may move."""


@dataclass
class _Group:
    """The screws of one group, and its free wires with their far ends.

    `ends` is in the order of the far ends' names. `walks` holds, for each
    end, the screws that the wires run on to from it (`_walk`).
    """

    nodes: set[int]
    ends: list[tuple[ModelWire, int]]
    walks: list[list[int]] = field(default_factory=list)


@dataclass(frozen=True)
class Chain:
    """A chain that the build made from the full screw `hub` (decisions #112).

    `path` lists the screws that the chain runs through after `hub`, in
    order. `first` is the first wire that the chain moved. The `chained`
    finding points at its row. `locked` is True when the chain follows an
    entry of the lock (#177).
    """

    hub: int
    path: tuple[int, ...]
    first: ModelWire
    locked: bool = False


@dataclass
class _Plan:
    """The chain for one full screw.

    `start` is the screw that the first link starts at. `links` lists the
    wires of the chain in their order. Each wire comes with the screws that
    the chain passes in its group, from the wire's far end to the screw
    that the next link starts at. `seen` holds every screw that the chain
    may pass.
    """

    hub: int
    start: int
    links: list[tuple[ModelWire, list[int]]]
    seen: set[int]


@dataclass
class _Options:
    """What every chain from the full screw `hub` may use.

    `groups` are in the order of their first free wire in the wire list.
    `starts` lists the screws that a chain may start at, in the order that
    the build tries them. `seen` holds every screw that a chain may pass.
    """

    hub: int
    groups: list[_Group]
    starts: list[int]
    seen: set[int]


@dataclass(frozen=True)
class Stale:
    """Why the build could not follow a chain entry of the lock (decisions #177).

    `label` says why, in a few words. `shares` is the other full screw when
    the chain would pass a screw of that screw's chain. It is None for any
    other reason. `hub` is the full screw that the entry names. It is None
    when the entry names no full screw.
    """

    label: str
    shares: int | None = None
    hub: int | None = None


def chain(model: Model) -> None:
    """Chain the wires of each full screw in *model* that a chain can fix, in place.

    Each chain is added to `model.chains`, in the order of the full screws.
    Each chain entry of the lock that the build could not follow is added
    to `model.stale_chains`, with the reason.
    """
    nodes = model.collected.nodes
    screws = _screws(model)
    on: dict[int, list[ModelWire]] = {}
    for wire in model.wires:
        for end in (wire.connection.a, wire.connection.b):
            if end in screws:
                on.setdefault(end, []).append(wire)
    full = sorted((n for n in on if len(on[n]) > screws[n]), key=lambda n: nodes[n].key)
    locked = model.lock.chains
    stale: dict[PinId, Stale] = {}
    options = {hub: found for hub in full if (found := _options(hub, nodes, on, screws))}
    plans: list[_Plan] = []
    followed: set[int] = set()
    for hub in full:
        key = model.pin_id(hub)
        entry = locked.get(key)
        plan = None if hub not in options else _plan(options[hub], on, screws)
        if entry is not None and hub not in options:
            stale[key] = Stale("no wire from this screw to a device can move", hub=hub)
        elif entry is not None:
            found = _follow(options[hub], entry, nodes, on, screws)
            other = _sharer(hub, {n: o.seen for n, o in options.items()})
            if isinstance(found, str):
                stale[key] = Stale(found, hub=hub)
            elif plan is None and other is not None:
                # The rules make no chain here, so the screws of this one would count
                # against the other full screw's chain. That chain must stay as it is
                # without the entry.
                stale[key] = Stale("the chain shares a screw with another chain", other, hub)
            else:
                plan = found
                followed.add(hub)
        if plan is not None:
            plans.append(plan)
    # A screw on two chains could get a wire from each. A followed chain passes the
    # same screws as the chain that the rules make, so the entry changes no count.
    shared = Counter(n for plan in plans for n in plan.seen)
    moved: dict[int, ModelWire] = {}
    for plan in plans:
        if not all(shared[n] == 1 for n in plan.seen):
            if plan.hub in followed:
                other = _sharer(plan.hub, {p.hub: p.seen for p in plans})
                stale[model.pin_id(plan.hub)] = Stale(
                    "the chain shares a screw with another chain", other, plan.hub
                )
            continue
        wires = _moves(plan)
        moved |= wires
        path = [] if plan.start == plan.hub else [plan.start]
        for _, run in plan.links:
            path += run
        first = next(w for w, _ in plan.links if w.connection is not wires[id(w)].connection)
        model.chains.append(Chain(plan.hub, tuple(path), wires[id(first)], plan.hub in followed))
    if moved:
        model.wires = [moved.get(id(wire), wire) for wire in model.wires]
    hubs = {model.pin_id(n) for n in full}
    wired = {model.pin_id(n) for n in on}
    for key in sorted(locked.keys() - hubs):
        if key in wired:
            stale[key] = Stale("the screw has room for its wires, so no wire moves")
        else:
            stale[key] = Stale("nothing in the drawing matches this entry")
    model.stale_chains = stale


def _sharer(hub: int, seen: dict[int, set[int]]) -> int | None:
    """Return the first other full screw in *seen* whose screws meet those of *hub*."""
    return next((n for n, other in seen.items() if n != hub and other & seen[hub]), None)


def _screws(model: Model) -> dict[int, float]:
    """Return each device screw of *model*, with how many wires it accepts."""
    screws: dict[int, float] = {}
    for node in model.collected.nodes:
        rec, name = node.device, node.pin
        if node.kind != "pin" or rec is None or name is None or rec.plugged(name):
            continue
        screws[node.index] = rec.pins[name].accepts
    return screws


def _options(
    hub: int, nodes: list[Node], on: dict[int, list[ModelWire]], screws: dict[int, float]
) -> _Options | None:
    """Return the groups and the starts of the chains from *hub*, or None if no wire may move."""
    free: list[tuple[ModelWire, int]] = []
    named: list[int] = []
    for wire in on[hub]:
        c = wire.connection
        far = c.b if c.a == hub else c.a
        if far not in screws or far == hub:
            continue
        if c.kind in MOVABLE and not c.screw:
            free.append((wire, far))
        elif c.screw:
            named.append(far)
    if not free:
        return None
    moving = {id(wire) for wire, _ in free}
    groups: list[_Group] = []
    for wire, far in free:
        group = next((g for g in groups if far in g.nodes), None)
        if group is None:
            group = _Group(_joined(far, hub, on, screws, moving), [])
            groups.append(group)
        group.ends.append((wire, far))
    for group in groups:
        group.ends.sort(key=lambda end: nodes[end[1]].text)
        group.walks = [_walk(far, group.nodes, on, moving) for _, far in group.ends]
    seen = {hub}.union(*(g.nodes for g in groups))
    # The chain starts at the hub, or at the far end of a named wire, the last
    # one first. A start joined to a group would draw a second wire beside a
    # row's own wire, so it is no start.
    starts = [hub]
    reached = set(seen)
    for far in reversed(named):
        joined = _joined(far, hub, on, screws, moving)
        if not joined & seen:
            starts.append(far)
            reached |= joined
    # Every start counts in seen, so the check for shared screws doesn't
    # depend on which start passes.
    return _Options(hub, groups, starts, reached)


def _plan(
    options: _Options, on: dict[int, list[ModelWire]], screws: dict[int, float]
) -> _Plan | None:
    """Return the chain that the rules give for *options*, or None if no chain on its list fits.

    It builds one chain for each start, in the order the rules give, and
    counts the wires on each screw that the chain touches. It returns the
    first chain that keeps every screw within its limit. It rejects no
    chain before it counts.
    """

    def room(screw: int) -> bool:
        return len(on[screw]) + 1 <= screws[screw]

    links: list[tuple[ModelWire, list[int]]] = []
    for group in options.groups:
        # The chain enters a group at the first device by name whose exit has
        # room, or else at the first device by name. Neither depends on the
        # order of the rows.
        entry = next((i for i, run in enumerate(group.walks) if room(run[-1])), 0)
        links.append((group.ends[entry][0], group.walks[entry]))
    # A group that ends at a screw with no room for one more wire goes last.
    # sorted() keeps the order of the rows for the other groups.
    links.sort(key=lambda link: not room(link[1][-1]))
    for start in options.starts:
        plan = _Plan(options.hub, start, links, options.seen)
        if _fits(plan, on, screws):
            return plan
    return None


def _follow(
    options: _Options,
    entry: tuple[PinId, ...],
    nodes: list[Node],
    on: dict[int, list[ModelWire]],
    screws: dict[int, float],
) -> _Plan | str:
    """Return the chain that the lock's *entry* lists, or the reason the build can't follow it."""
    for start in options.starts:
        rest = list(entry)
        if start != options.hub:
            if rest[:1] != [nodes[start].id]:
                continue
            rest = rest[1:]
        links = _match(rest, options.groups, nodes)
        if links is None:
            continue
        plan = _Plan(options.hub, start, links, options.seen)
        return plan if _fits(plan, on, screws) else "the chain no longer fits the screws"
    return "the entry does not list the devices of the chain"


def _match(
    screws: list[PinId], groups: list[_Group], nodes: list[Node]
) -> list[tuple[ModelWire, list[int]]] | None:
    """Return the links that pass every group in the order that *screws* lists them.

    Return None when *screws* is not the walks of one end of each group, one
    after another.
    """
    links: list[tuple[ModelWire, list[int]]] = []
    left = list(groups)
    at = 0
    while left:
        hit = next(
            (
                (group, wire, walk)
                for group in left
                for (wire, _), walk in zip(group.ends, group.walks, strict=True)
                if [nodes[n].id for n in walk] == screws[at : at + len(walk)]
            ),
            None,
        )
        if hit is None:
            return None
        group, wire, walk = hit
        left = [g for g in left if g is not group]
        links.append((wire, walk))
        at += len(walk)
    return links if at == len(screws) else None


def _fits(plan: _Plan, on: dict[int, list[ModelWire]], screws: dict[int, float]) -> bool:
    """Say whether every screw that *plan* touches is within its limit once the wires move."""
    moved = _moves(plan)
    touched = {plan.hub, plan.start}
    for wire in moved.values():
        touched |= {wire.connection.a, wire.connection.b}
    wires = {id(wire): wire for node in touched for wire in on.get(node, [])}
    wires |= moved
    count = Counter(
        end for wire in wires.values() for end in (wire.connection.a, wire.connection.b)
    )
    return all(count[node] <= screws[node] for node in touched)


def _joined(
    start: int,
    hub: int,
    on: dict[int, list[ModelWire]],
    screws: dict[int, float],
    moving: set[int],
) -> set[int]:
    """Return the screws that wires join to *start*, screw to screw, without the free wires or *hub*."""
    found = {start}
    todo = [start]
    while todo:
        node = todo.pop()
        for wire in on.get(node, []):
            if id(wire) in moving:
                continue
            for far in (wire.connection.a, wire.connection.b):
                if far in screws and far != hub and far not in found:
                    found.add(far)
                    todo.append(far)
    return found


def _walk(
    start: int, nodes: set[int], on: dict[int, list[ModelWire]], moving: set[int]
) -> list[int]:
    """Return the screws of *nodes* that wires pass from *start*, while there is one way on.

    It follows each wire that the chain does not move, from screw to screw.
    """
    run = [start]
    while True:
        ways = {
            far
            for wire in on.get(run[-1], [])
            if id(wire) not in moving
            for far in (wire.connection.a, wire.connection.b)
            if far in nodes and far not in run
        }
        if len(ways) != 1:
            return run
        run += ways


def _moves(plan: _Plan) -> dict[int, ModelWire]:
    """Return the wires of *plan* with their new ends, by the id of the wire that each replaces."""
    moved: dict[int, ModelWire] = {}
    at = plan.start
    for wire, run in plan.links:
        c = wire.connection
        if at != plan.hub:
            c = replace(c, a=at) if c.a == plan.hub else replace(c, b=at)
        moved[id(wire)] = replace(
            wire, connection=c, chain=plan.hub, drawn=wire.drawn or wire.connection
        )
        at = run[-1]
    return moved
