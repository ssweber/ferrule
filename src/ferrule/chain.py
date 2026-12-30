"""Chain the wires of a device screw from device to device.

The build does this for two reasons: the screw is full, or devices of
another location meet at it.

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

Two contactors can feed one motor, with no overload after them:

    with power(L1, L2, L3), wire(F.poles):  load(M1)
    with power(L3, L2, L1), wire(R.poles):  load(M1)

The rows ask for a wire from each contactor to each screw of the motor. The
contactors are in the panel and the motor is in the field, so they meet in
the panel. A jumper joins them there, and one wire goes out:

    F:2T1 -> M1:T1
    R:2T1 -> F:2T1

The same holds for two contacts of relays that feed one lamp on the door.
Two float switches that feed one relay stay as the rows draw them, because
each switch on the machine has a cable of its own to the panel. A
`Location` does not say whether it is a panel. So the build joins the poles
that feed a motor, and the contacts that something in a panel moves, such
as a coil (`movers.moved_in_panel()`).

`chain()` runs after the build has named the points and picked the
terminals. It changes only where wires start. The points, the wire numbers
and the terminal picks are the same as without it.

The words used here:

- A *full screw* is a device pin with more wires than it accepts. A pin of
  a `Port` holds a plug, so it is never one. Rails, supply names, terminals
  and cable cores are not device screws.
- The *hub* of a chain is the screw whose wires the chain moves.
- A *named wire* is a wire that a row, a `ret=` or a `.pin()` asks for by
  naming a screw, as `power(SS1["2"])`, `ret=R1["A2"]` and
  `.pin("X2", L1["X2"])` do. It stays where the row puts it, even when
  another row asks for the same wire and names no screw.
- A *free wire* runs from the hub to another device screw, and is no named
  wire. A row, an `Or`, a `.pin()` or a `ret=` asks for it. Only free wires
  move.
- A *group* is the far end of a free wire, with every device screw that
  other wires join to it, screw to screw. If a row runs a wire from R1:A1 to
  R2:A1, the two screws are in one group.
- Free wires are in one *set* when they pass through the windows of the same
  sensors, such as current transformers, or when they all pass through none.
  A group has free wires of one set. When two sets reach the same screws,
  each set has a group of its own there.
- Devices *meet* at a hub when two or more groups of one other location
  feed it. Each of these groups feeds the hub from a contact that something
  in a panel moves, or from any pole when the hub is on a motor. Every
  group of that location is then in the *meeting*, with two exceptions. A
  group with free wires to two locations is in no meeting. Neither is a
  group whose free wire ends at a conductor of a maker, such as a factory
  lead, because that lead runs to the hub itself.

The rules:

- When devices meet at a screw, one chain passes the groups of the meeting,
  and every other wire of the screw stays. The groups go in name order. So
  the order of the rows does not change which device the wire to the other
  location starts at. When devices of two locations meet at one screw, the
  chain passes one location after the other.
- When a screw is full, and no devices meet at it or the chain of the
  meeting doesn't fit, one chain passes every group. The groups go in the
  order of their free wires, and those of a meeting go after them, in name
  order.
- In both chains, a group whose last screw has no room for one more wire
  goes last.
- The chain enters a group by the free wire to one of its devices. That
  wire starts where the chain left the group before. The chain leaves the
  group at the end of the wires that run on from that device, screw to
  screw. The build tries the devices in name order and takes the first
  whose exit has room for one more wire. If no exit has room, it takes the
  first device by name. In a meeting, the chain leaves the group before a
  wire that leads out of the location or to a lead.
- The chain goes through the rows' own wires in a group, so the group's
  other free wires stay on the hub. The chain never draws a second
  wire beside a row's wire.
- The chain starts at the hub. If that doesn't fit and the hub is full, a
  chain that passes every group starts at the far end of a named wire from
  the hub, the last one in the wire list first. A named wire whose far end
  is joined to a group is no start, and neither is one through a window.
- The chain passes each set by itself, because a link between two sets would
  change the current that a sensor measures. The first wire of every set
  starts where the chain starts. Each other wire starts where the chain left
  the group before it in its set. If the hub has more than one set, the wires
  to a group that is alone in its set stay.
- The walk stops at a wire through a window. A link from beyond it would
  send the current of the next group through the sensor.
- So the build has a short, fixed list of chains to try: the one of the
  meeting, and then one for each start. For each, it counts the wires on
  every screw that the chain touches. It keeps the first chain that leaves
  every screw within its limit. If none does, the wires stay as the rows
  draw them, and `screw-full` warns about a full screw. The build tries no
  other chain, so a chain that would fit some other way may not be made.
  There are no partial chains.
- If two full screws share a screw on their chains, the wires of both stay
  as the rows draw them. If a hub that is not full shares a screw with a
  full one, its wires stay.
- The chains of other hubs that are not full may share a screw, such as that
  of a contact that feeds two lamps. Shared screws link hubs into sets. The
  build judges each set as a whole. It makes all the chains of the set, and
  then counts the wires on every screw. If a screw is over its limit, or if
  two of the chains move the same wire, the wires of all these hubs stay as
  the rows draw them. So the order in which the build looks at the hubs
  changes nothing.

In a chain that passes every group, the device that a wire starts at can
depend on the order of the rows. In the chain of a meeting, it does not.
Whether a screw gets a chain never depends on that order. Neither do the
groups, where the chain enters and leaves each one, and the counts.

The lock can fix the order of a chain. `write_lock()` writes each chain as
an entry: the hub, then the screws that the chain passes after it, in
order. When the lock has an entry for a hub, the build follows the entry
instead of the rules above, if these hold:

- The entry lists every group of the meeting once, or every group of a full
  screw once. For each group, it lists the far end of one free wire and
  then the screws that the wires run on to from that end. The groups may
  come in any order, and the entry may enter a group at any of its devices.
- If the chain starts at the far end of a named wire, that screw comes
  first.
- The chain fits, by the same count as above.
- The hub gets a chain by the rules above, or shares no screw with another
  hub.
- The chain fits together with the chains of the hubs that it shares a screw
  with. Otherwise the build follows the entry of none of these hubs.

Otherwise the build makes the chain by the rules above, as if the lock
had no entry. It adds the reason to `Model.stale_chains`, and the
`lock-chain` check reports it. An entry whose screw is no hub gets a
reason too. `ferrule lock` writes the chain that the build made in place of
such an entry, or deletes the entry when the screw has no chain.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, TypeAlias

from ferrule.groups import groups
from ferrule.ids import lock_key
from ferrule.movers import moved_in_panel
from ferrule.parts import Contact, Through
from ferrule.project import name_order

if TYPE_CHECKING:
    from ferrule.collected import Node
    from ferrule.ids import PinId
    from ferrule.model import Model, ModelWire

NO_MATCH = "nothing in the drawing matches this entry"
"""Why the build can't follow an entry whose screw has no wire in the drawing."""

MOVABLE = frozenset({"row", "or", "pin", "ret"})
"""The kinds of connection whose wire the chain may move."""

Windows: TypeAlias = frozenset[tuple[int, str | None]]
"""The windows that a wire passes through, each as the `id()` of its device and the name of the part."""


@dataclass
class _Group:
    """The screws of one group, and its free wires with their far ends.

    `ends` is in the order of the far ends' names. `walks` holds, for each
    end, the screws that the wires run on to from it (`_walk`). `windows`
    holds the windows that each of the free wires passes through.
    """

    nodes: set[int]
    ends: list[tuple[ModelWire, int]]
    windows: Windows
    walks: list[list[int]] = field(default_factory=list)


@dataclass(frozen=True)
class Chain:
    """A chain that the build made from the screw `hub`.

    `runs` lists the screws that the chain runs through after `hub`, in
    order, with a tuple for each set of wires. `first` is the first wire
    that the chain moved. The `chained` finding points at its row. `locked`
    is True when the chain follows an entry of the lock. `feeder` is set when
    the chain passes only a meeting. It is the screw of a device that feeds
    `hub`: the last one in name order.
    """

    hub: int
    runs: tuple[tuple[int, ...], ...]
    first: ModelWire
    locked: bool = False
    feeder: int | None = None

    @property
    def path(self) -> tuple[int, ...]:
        """The screws of every run, one run after another."""
        return sum(self.runs, ())


@dataclass
class _Plan:
    """The chain for one hub.

    `route` is the route that it takes. `start` is the screw that the first
    link starts at. `links` lists the wires of the chain in their order.
    Each wire comes with the screws that the chain passes in its group, from
    the wire's far end to the screw that the next link of its set starts at.
    `seen` holds every screw that the chain may pass.
    """

    hub: int
    route: _Route
    start: int
    links: list[tuple[ModelWire, list[int]]]
    seen: set[int]

    def windows(self, wire: ModelWire) -> Windows:
        """Return the windows that *wire*, the wire of a link, passes through."""
        return next(g.windows for g in self.route.groups if any(w is wire for w, _ in g.ends))


@dataclass
class _Route:
    """The groups that a chain passes, in the order that the rules give.

    `starts` lists the screws that the chain may start at, in the order that
    the build tries them. `feeder` is set when the groups are only those of
    a meeting (`Chain.feeder`).
    """

    groups: list[_Group]
    starts: list[int]
    feeder: int | None = None


@dataclass
class _Options:
    """What every chain from `hub` may use.

    `routes` are in the order that the build tries them. `seen` holds every
    screw that a chain may pass.
    """

    hub: int
    routes: list[_Route]
    seen: set[int]


@dataclass(frozen=True)
class Stale:
    """Why the build could not follow a chain entry of the lock.

    `label` says why, in a few words. `shares` is the other hub when the
    chain would pass a screw of that hub's chain. It is None for any other
    reason. `hub` is the full screw or the hub that the entry names. It is
    None when the entry names neither.
    """

    label: str
    shares: int | None = None
    hub: int | None = None


def chain(model: Model) -> None:
    """Chain the wires of each full screw and of each meeting in *model*, where a chain fits.

    It changes *model* in place. Each chain is added to `model.chains`, in
    the order of the hubs. Each chain entry of the lock that the build could
    not follow is added to `model.stale_chains`, with the reason.
    """
    nodes = model.collected.nodes
    screws = _screws(model)
    on: dict[int, list[ModelWire]] = {}
    for wire in model.wires:
        for end in (wire.connection.a, wire.connection.b):
            if end in screws:
                on.setdefault(end, []).append(wire)
    full = {n for n in on if len(on[n]) > screws[n]}
    locked = model.lock.chains
    ordered = sorted(on, key=lambda n: nodes[n].key)
    known = _known(model)
    options = {hub: o for hub in ordered if (o := _options(hub, nodes, on, screws, known))}
    hubs = [n for n in ordered if n in full or n in options]
    names = {n: lock_key(model.pin_id(n)) for n in on}
    # A stale entry changes no chain: `_made()` then takes the chain of the rules. So the build
    # after `ferrule lock`, which has no stale entries, makes the same chains.
    followed = {hub: locked[names[hub]] for hub in hubs if names[hub] in locked}
    made, entries, dropped = _made(hubs, followed, options, full, names, on, screws)
    stale = {names[hub]: why for hub, why in dropped.items()}
    moved: dict[int, ModelWire] = {}
    for hub in hubs:
        if hub not in made:
            continue
        plan = made[hub]
        wires = _moves(plan)
        moved |= wires
        runs: dict[Windows, tuple[int, ...]] = {}
        before = () if plan.start == plan.hub else (plan.start,)
        for wire, run in plan.links:
            passed = plan.windows(wire)
            runs[passed] = (*runs.get(passed, () if runs else before), *run)
        first = next(w for w, _ in plan.links if w.connection is not wires[id(w)].connection)
        model.chains.append(
            Chain(
                plan.hub,
                tuple(runs.values()),
                wires[id(first)],
                locked=plan is entries.get(plan.hub),
                feeder=plan.route.feeder,
            )
        )
    if moved:
        model.wires = [moved.get(id(wire), wire) for wire in model.wires]
    wired = {*names.values()}
    for key in sorted(locked.keys() - {names[hub] for hub in hubs}):
        if key in wired:
            stale[key] = Stale("the screw has room for its wires, so no wire moves")
        else:
            stale[key] = Stale(NO_MATCH)
    model.stale_chains = stale


def _made(
    hubs: list[int],
    locked: dict[int, tuple[PinId, ...]],
    options: dict[int, _Options],
    full: set[int],
    names: dict[int, PinId],
    on: dict[int, list[ModelWire]],
    screws: dict[int, float],
) -> tuple[dict[int, _Plan], dict[int, _Plan], dict[int, Stale]]:
    """Return the chain of each hub that gets one, and what became of the entries *locked*.

    *locked* has the entry of the lock for a hub, if there is one. *names* has the
    name of each screw in the lock. The second result has the chain that each entry
    lists, for the entries that fit on their own. The third has the reason for each
    entry that the build can't follow.
    """
    stale: dict[int, Stale] = {}
    plans: dict[int, _Plan] = {}
    entries: dict[int, _Plan] = {}
    for hub in hubs:
        entry = locked.get(hub)
        plan = None if hub not in options else _plan(options[hub], on, screws)
        if entry is not None and hub not in options:
            stale[hub] = Stale("no wire from this screw to a device can move", hub=hub)
        elif entry is not None:
            found = _follow(options[hub], entry, names, on, screws)
            other = _sharer(hub, {n: o.seen for n, o in options.items()})
            if isinstance(found, str):
                stale[hub] = Stale(found, hub=hub)
            elif plan is None and other is not None:
                # The rules make no chain here, so the screws of this one would count
                # against the other hub's chain. That chain must stay as it is without
                # the entry.
                stale[hub] = Stale("the chain shares a screw with another chain", other, hub)
            else:
                entries[hub] = found
                plan = plan or found
        if plan is not None:
            plans[hub] = plan
    # A full screw needs its chain, so a hub that is not full gives way to it. A followed chain
    # passes the same screws as the chain that the rules make, so the entry changes nothing here.
    needed = Counter(n for hub, plan in plans.items() if hub in full for n in plan.seen)
    clear = {
        hub: plan
        for hub, plan in plans.items()
        if all(needed[n] == (hub in full) for n in plan.seen)
    }
    made: dict[int, _Plan] = {}
    for hubs_together in _sharing(clear):
        rules = [plans[hub] for hub in hubs_together]
        if not _fits(rules, on, screws):
            continue
        # The orders of the lock may not fit together, although each one fits on its own.
        orders = [entries.get(hub, plans[hub]) for hub in hubs_together]
        if not _fits(orders, on, screws):
            for hub in entries.keys() & set(hubs_together):
                stale[hub] = Stale("the chain no longer fits the screws", hub=hub)
            orders = rules
        made |= zip(hubs_together, orders, strict=True)
    for hub in entries.keys() - made.keys():
        rivals = {n: p.seen for n, p in plans.items() if n in full or hub not in full}
        why = "the chain shares a screw with another chain"
        stale[hub] = Stale(why, _sharer(hub, rivals), hub)
    return made, entries, stale


def _sharer(hub: int, seen: dict[int, set[int]]) -> int | None:
    """Return the first other hub in *seen* that has a screw of *hub* among its own screws."""
    return next((n for n, other in seen.items() if n != hub and other & seen[hub]), None)


def _sharing(plans: dict[int, _Plan]) -> list[list[int]]:
    """Return the hubs of *plans* in lists.

    Hubs that share a screw, directly or through other hubs, are in one list.
    """
    linked = groups([(hub, n) for hub, plan in plans.items() for n in plan.seen])
    found: dict[int, list[int]] = {}
    for hub in plans:
        found.setdefault(linked(hub), []).append(hub)
    return list(found.values())


def _screws(model: Model) -> dict[int, float]:
    """Return each device screw of *model*, with how many wires it accepts."""
    screws: dict[int, float] = {}
    for node in model.collected.nodes:
        rec, name = node.device, node.pin
        if node.kind != "pin" or rec is None or name is None or rec.plugged(name):
            continue
        screws[node.index] = rec.pins[name].accepts
    return screws


@dataclass(frozen=True)
class _Known:
    """What the rules read about the wires and the screws.

    `named` holds the `id()` of each named wire. `moved` holds the screws of
    the contacts that something in a panel moves. `poles` holds the screws
    of the other poles, and `motors` the screws of the motors. The pins of a
    relay in a socket are on the socket's screws. `windows` maps the `id()` of
    each wire that passes through a window to all of its windows.
    """

    named: set[int]
    moved: set[int] = field(default_factory=set)
    poles: set[int] = field(default_factory=set)
    motors: set[int] = field(default_factory=set)
    windows: dict[int, Windows] = field(default_factory=dict)


def _known(model: Model) -> _Known:
    """Return what the rules read about the wires and the screws of *model*."""
    # Several rows can ask for one wire. It is a named wire when one of them names a screw.
    known = _Known({id(model.wires[index]) for c, index in model.wire_of if c.screw})
    for c, index in model.wire_of:
        if c.windows:
            wire = id(model.wires[index])
            passed = frozenset((id(el.device), el.part) for el in c.windows)
            known.windows[wire] = known.windows.get(wire, frozenset()) | passed
    nodes = model.collected.nodes
    at = {(id(n.device), n.pin): n.index for n in nodes if n.device is not None}
    for rec in {id(n.device): n.device for n in nodes if n.device is not None}.values():
        for name, part in rec.parts.items():
            if name in rec.motors:
                screws = known.motors
            elif not isinstance(part, Through):
                continue
            elif moved_in_panel(rec, name):
                screws = known.moved
            elif not isinstance(part, Contact):
                screws = known.poles
            else:
                continue
            for pin in part.pins:
                owner, screw = rec.screw(pin.name)
                if (node := at.get((id(owner), screw))) is not None:
                    screws.add(node)
    return known


def _options(
    hub: int,
    nodes: list[Node],
    on: dict[int, list[ModelWire]],
    screws: dict[int, float],
    known: _Known,
) -> _Options | None:
    """Return the routes of the chains from *hub*, or None if no wire may move.

    A screw that is not full has a route only when devices meet at it.
    """
    free: list[tuple[ModelWire, int]] = []
    named: list[int] = []
    for wire in on[hub]:
        c = wire.connection
        far = c.b if c.a == hub else c.a
        if far not in screws or far == hub:
            continue
        if id(wire) in known.named:
            if id(wire) not in known.windows:
                named.append(far)
        elif c.kind in MOVABLE:
            free.append((wire, far))
    if not free:
        return None
    moving = {id(wire) for wire, _ in free}
    # The walk skips the free wires and the wires that pass a window.
    barred = moving | known.windows.keys()
    groups: list[_Group] = []
    for wire, far in free:
        passed = known.windows.get(id(wire), frozenset())
        group = next((g for g in groups if far in g.nodes and g.windows == passed), None)
        if group is None:
            group = _Group(_joined(far, hub, on, screws, moving), [], passed)
            groups.append(group)
        group.ends.append((wire, far))
    groups = _paired(groups)
    for group in groups:
        group.ends.sort(key=lambda end: name_order(nodes[end[1]].text))
        group.walks = [_walk(far, group.nodes, on, barred) for _, far in group.ends]
    meeting = _paired(
        _meeting(
            hub, groups, nodes, known.moved | known.poles if hub in known.motors else known.moved
        )
    )
    near = [_within(group, nodes, on, barred) for group in meeting]
    feeders = [far for group in meeting for wire, far in group.ends if _feeds(wire, hub)]
    routes = [_Route(near, [hub], feeders[-1])] if meeting else []
    if len(on[hub]) <= screws[hub]:
        if not meeting:
            return None
        return _Options(hub, routes, {hub}.union(*(g.nodes for g in near)))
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
    met = {id(group) for group in meeting}
    routes.append(_Route([g for g in groups if id(g) not in met] + meeting, starts))
    return _Options(hub, routes, reached)


def _paired(groups: list[_Group]) -> list[_Group]:
    """Return *groups* without each one that is alone in its set, unless they are all of one set."""
    sets = [group.windows for group in groups]
    return [g for g in groups if sets.count(g.windows) > 1 or len(set(sets)) == 1]


def _meeting(hub: int, groups: list[_Group], nodes: list[Node], moved: set[int]) -> list[_Group]:
    """Return the groups of *groups* that meet at *hub*, by location and then in name order.

    *moved* holds the screws of the poles and the contacts that can meet at *hub*.
    """
    home = nodes[hub].location
    if not home:
        return []
    away: dict[str, list[_Group]] = {}
    for group in groups:
        ends = [nodes[far] for _, far in group.ends]
        places = {end.location for end in ends}
        place = places.pop()
        if places or place in ("", home) or any(map(_is_lead, ends)):
            continue
        away.setdefault(place, []).append(group)
    found: list[_Group] = []
    for _, there in sorted(away.items()):
        if sum(any(_feeds(wire, hub) and far in moved for wire, far in g.ends) for g in there) > 1:
            found += sorted(there, key=lambda g: name_order(nodes[g.ends[0][1]].text))
    return found


def _feeds(wire: ModelWire, hub: int) -> bool:
    """Say whether *wire* brings current to *hub*. A wire runs from its `a` to its `b`."""
    return wire.connection.b == hub


def _within(
    group: _Group, nodes: list[Node], on: dict[int, list[ModelWire]], barred: set[int]
) -> _Group:
    """Return *group* with only its screws in the location of its ends, and without leads."""
    place = nodes[group.ends[0][1]].location
    inside = {n for n in group.nodes if nodes[n].location == place and not _is_lead(nodes[n])}
    walks = [_walk(far, inside, on, barred) for _, far in group.ends]
    return _Group(inside, group.ends, group.windows, walks)


def _is_lead(node: Node) -> bool:
    """Say whether *node* is a conductor of a maker, such as a factory lead or a flying lead."""
    return node.device is not None and node.pin in node.device.conductors


def _plan(
    options: _Options, on: dict[int, list[ModelWire]], screws: dict[int, float]
) -> _Plan | None:
    """Return the chain that the rules give for *options*, or None if no chain on its list fits.

    It builds one chain for each start of each route, in the order the rules
    give, and counts the wires on each screw that the chain touches. It
    returns the first chain that keeps every screw within its limit. It
    rejects no chain before it counts.
    """

    def room(screw: int) -> bool:
        return len(on[screw]) + 1 <= screws[screw]

    for route in options.routes:
        links: list[tuple[ModelWire, list[int]]] = []
        for group in route.groups:
            # The chain enters a group at the first device by name whose exit has
            # room, or else at the first device by name. Neither depends on the
            # order of the rows.
            entry = next((i for i, run in enumerate(group.walks) if room(run[-1])), 0)
            links.append((group.ends[entry][0], group.walks[entry]))
        # A group that ends at a screw with no room for one more wire goes last.
        # sort() keeps the order of the route for the other groups.
        links.sort(key=lambda link: not room(link[1][-1]))
        for start in route.starts:
            plan = _Plan(options.hub, route, start, links, options.seen)
            if _fits([plan], on, screws):
                return plan
    return None


def _follow(
    options: _Options,
    entry: tuple[PinId, ...],
    names: dict[int, PinId],
    on: dict[int, list[ModelWire]],
    screws: dict[int, float],
) -> _Plan | str:
    """Return the chain that the lock's *entry* lists, or the reason the build can't follow it.

    *names* has the name of each screw in the lock.
    """
    why = "the entry does not list the devices of the chain"
    for route, start in [(each, at) for each in options.routes for at in each.starts]:
        rest = list(entry)
        if start != options.hub:
            if rest[:1] != [names[start]]:
                continue
            rest = rest[1:]
        links = _match(rest, route.groups, names)
        if links is None:
            continue
        plan = _Plan(options.hub, route, start, links, options.seen)
        if _fits([plan], on, screws):
            return plan
        why = "the chain no longer fits the screws"
    return why


def _match(
    screws: list[PinId], groups: list[_Group], names: dict[int, PinId]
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
                if [names[n] for n in walk] == screws[at : at + len(walk)]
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


def _fits(plans: list[_Plan], on: dict[int, list[ModelWire]], screws: dict[int, float]) -> bool:
    """Say whether every screw that *plans* touch is within its limit once all their wires move.

    It is False when two of the plans move the same wire.
    """
    moved: dict[int, ModelWire] = {}
    touched: set[int] = set()
    for plan in plans:
        moves = _moves(plan)
        if moved.keys() & moves.keys():
            return False
        moved |= moves
        touched |= {plan.hub, plan.start}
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
    start: int, nodes: set[int], on: dict[int, list[ModelWire]], barred: set[int]
) -> list[int]:
    """Return the screws of *nodes* that wires pass from *start*, while there is one way on.

    It follows each wire that is not in *barred*, from screw to screw.
    """
    run = [start]
    while True:
        ways = {
            far
            for wire in on.get(run[-1], [])
            if id(wire) not in barred
            for far in (wire.connection.a, wire.connection.b)
            if far in nodes and far not in run
        }
        if len(ways) != 1:
            return run
        run += ways


def _moves(plan: _Plan) -> dict[int, ModelWire]:
    """Return the wires of *plan* with their new ends, by the id of the wire that each replaces."""
    moved: dict[int, ModelWire] = {}
    left: dict[Windows, int] = {}
    for wire, run in plan.links:
        c, passed = wire.connection, plan.windows(wire)
        at = left.get(passed, plan.start)
        if at != plan.hub:
            c = replace(c, a=at) if c.a == plan.hub else replace(c, b=at)
        moved[id(wire)] = replace(
            wire, connection=c, chain=plan.hub, drawn=wire.drawn or wire.connection
        )
        left[passed] = run[-1]
    return moved
