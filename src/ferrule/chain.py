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
terminals. It changes only where wires start. The points, the wire numbers,
the lock and the terminal picks are the same as without it.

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
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from ferrule.connect import Node
    from ferrule.resolve import Model, ModelWire

MOVABLE = frozenset({"row", "or", "pin", "ret"})
"""The kinds of connection whose wire the chain may move."""


@dataclass
class _Group:
    """The screws of one group, and its free wires with their far ends."""

    nodes: set[int]
    ends: list[tuple[ModelWire, int]]


@dataclass(frozen=True)
class Chain:
    """A chain that the build made from the full screw `hub` (decisions #112).

    `path` lists the screws that the chain runs through after `hub`, in
    order. `first` is the first wire that the chain moved. The `chained`
    finding points at its row.
    """

    hub: int
    path: tuple[int, ...]
    first: ModelWire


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


def chain(model: Model) -> None:
    """Chain the wires of each full screw in *model* that a chain can fix, in place.

    Each chain is added to `model.chains`, in the order of the full screws.
    """
    nodes = model.collected.nodes
    screws = _screws(model)
    on: dict[int, list[ModelWire]] = {}
    for wire in model.wires:
        for end in (wire.connection.a, wire.connection.b):
            if end in screws:
                on.setdefault(end, []).append(wire)
    full = sorted((n for n in on if len(on[n]) > screws[n]), key=lambda n: nodes[n].key)
    plans = [plan for hub in full if (plan := _plan(hub, nodes, on, screws)) is not None]
    # A screw on two chains could get a wire from each.
    shared = Counter(n for plan in plans for n in plan.seen)
    moved: dict[int, ModelWire] = {}
    for plan in plans:
        if all(shared[n] == 1 for n in plan.seen):
            wires = _moves(plan)
            moved |= wires
            path = [] if plan.start == plan.hub else [plan.start]
            for _, run in plan.links:
                path += run
            first = next(w for w, _ in plan.links if w.connection is not wires[id(w)].connection)
            model.chains.append(Chain(plan.hub, tuple(path), wires[id(first)]))
    if moved:
        model.wires = [moved.get(id(wire), wire) for wire in model.wires]


def _screws(model: Model) -> dict[int, float]:
    """Return each device screw of *model*, with how many wires it accepts."""
    screws: dict[int, float] = {}
    for node in model.collected.nodes:
        rec, name = node.device, node.pin
        if node.kind != "pin" or rec is None or name is None or rec.plugged(name):
            continue
        screws[node.index] = rec.pins[name].accepts
    return screws


def _plan(
    hub: int, nodes: list[Node], on: dict[int, list[ModelWire]], screws: dict[int, float]
) -> _Plan | None:
    """Return the chain for the full screw *hub*, or None if no chain on its list fits.

    It builds one chain for each start, in the order the rules give, and
    counts the wires on each screw that the chain touches. It returns the
    first chain that keeps every screw within its limit. It rejects no
    chain before it counts.
    """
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

    def room(screw: int) -> bool:
        return len(on[screw]) + 1 <= screws[screw]

    runs: dict[int, list[int]] = {}
    for group in groups:
        # The chain enters a group at the first device by name whose exit has
        # room, or else at the first device by name. Neither depends on the
        # order of the rows.
        group.ends.sort(key=lambda end: nodes[end[1]].text)
        walks = [_walk(far, group.nodes, on, moving) for _, far in group.ends]
        entry = next((i for i, run in enumerate(walks) if room(run[-1])), 0)
        group.ends.insert(0, group.ends.pop(entry))
        runs[id(group)] = walks[entry]

    def no_room(group: _Group) -> bool:
        return not room(runs[id(group)][-1])

    # A group that ends at a screw with no room for one more wire goes last.
    # sorted() keeps the order of the rows for the other groups.
    ordered = sorted(groups, key=no_room)
    links = [(g.ends[0][0], runs[id(g)]) for g in ordered]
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
    seen = reached
    for start in starts:
        plan = _Plan(hub, start, links, seen)
        if _fits(plan, on, screws):
            return plan
    return None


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
        moved[id(wire)] = replace(wire, connection=c, chain=plan.hub, drawn=wire.connection)
        at = run[-1]
    return moved
