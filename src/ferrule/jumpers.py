"""Join the devices of one location that feed one screw in another location.

Two contactors can feed one motor, with no overload after them:

    with power(L1, L2, L3), wire(F.poles):  load(M1)
    with power(L3, L2, L1), wire(R.poles):  load(M1)

The rows ask for a wire from each contactor to each screw of the motor. The
contactors are in the panel and the motor is in the field. So a jumper joins
the contactors in the panel, and one wire goes out:

    F:2T1 -> M1:T1
    R:2T1 -> F:2T1

The same holds for two contacts of relays that feed one lamp on the door.
Two float switches that feed one relay stay as the rows draw them, because
each switch on the machine has a cable of its own to the panel. A
`Location` does not say whether it is a panel. So the build joins the poles
that feed a motor, and the contacts that something in a panel moves, such
as a coil (`movers.moved_in_panel()`).

These are the only wires that the build moves by itself. The drawing says
with `chain()` where any other wire runs from screw to screw, and
the resolver starts those wires at their screws.

`join()` runs after the build has named the points and picked the
terminals. It changes only where wires start. The points, the wire numbers
and the terminal picks are the same as without it.

The words used here:

- The *hub* is the screw that the devices feed. A pin of a `Port` holds a
  plug, so it is no screw. Rails, supply names, terminals and cable cores
  are none either.
- A *free wire* runs from the hub to another device screw. A wire stays
  where the rows put it when a row, a `ret=` or a `.pin()` names its screw,
  as `power(K2["14"])` does, or when it is in a `chain()` of two or more rows. It is no free
  wire then, even when another row asks for the same wire and names no screw.
- A *group* is the far end of a free wire, with every device screw that
  other wires join to it, screw to screw. The free wires of a group pass
  through the windows of the same sensors, such as current transformers, or
  through none.

The rules:

- Devices *meet* at a hub when two or more groups of one other location
  feed it. Each of these groups feeds the hub from a contact that something
  in a panel moves, or from any pole when the hub is on a motor. The jumpers
  then join every group of that location, with two exceptions. A group with
  free wires to two locations is left out. So is a group whose free wire
  ends at a conductor of a maker, such as a factory lead, because that lead
  runs to the hub itself.
- The groups go in the order that the wires of the lock join them, from the hub on. The
  other groups come after them in the order of their names. So the order of the rows changes no
  jumper, and one more device of the location moves no locked wire. When devices of two
  locations meet at one hub, those of the first location come first. A group whose last screw has no room for one
  more wire goes last.
- A jumper enters a group by the free wire to one of its devices. The next
  one starts at the end of the wires that run on from that device, screw to
  screw. The build tries the devices in name order and takes the first whose
  end has room for one more wire, or else the first by name. The way stops
  before a wire that leads out of the location, or to a lead, or through a
  window. The other free wires of a group stay on the hub.
- Groups whose wires pass different windows get no jumper between them, because
  it would change the current that a sensor measures.
- The wires of a hub stay as the rows draw them when the jumpers would put more
  wires on a screw than it accepts. Jumpers of two hubs can share a screw,
  such as that of a contact that feeds two lamps. The build then counts
  the wires of all these hubs together, and the wires of all of them move or
  none does. So the order in which the build looks at the hubs changes nothing.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Set
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, TypeAlias

from ferrule.groups import groups
from ferrule.lock import locked_wires
from ferrule.movers import moved_in_panel
from ferrule.parts import Contact, Through
from ferrule.project import name_order

if TYPE_CHECKING:
    from ferrule.collected import Node
    from ferrule.model import Model, ModelWire

MOVABLE = frozenset({"row", "or", "pin", "ret"})
"""The kinds of connection whose wire can move."""

_Windows: TypeAlias = frozenset[tuple[int, str | None]]
"""The windows that a wire passes through, each as the `id()` of its device and the name of the part."""

_Link: TypeAlias = "tuple[ModelWire, list[int]]"
"""A wire that enters a group, with the screws from its far end to the one where the next wire starts."""


@dataclass(frozen=True)
class Jumpered:
    """The jumpers that join the devices that feed the screw `hub`.

    `runs` lists the screws that the wires run through after `hub`, in order, with
    a tuple for the wires through each set of windows. `first` is the first wire
    that moved. The `jumpered` finding points at its row. `feeder` is the screw of a
    device that feeds `hub`: the last one in name order.
    """

    hub: int
    runs: tuple[tuple[int, ...], ...]
    first: ModelWire
    feeder: int


@dataclass
class _Group:
    """The screws of one group, and its free wires with their far ends, which go through `windows`."""

    nodes: set[int]
    windows: _Windows
    ends: list[tuple[ModelWire, int]] = field(default_factory=list)


@dataclass
class _Plan:
    """The jumpers for one hub.

    `runs` has the wires in their order, with a list for each set of windows. `seen` holds
    every screw that they may pass, and `feeders` the screws that feed `hub`.
    """

    hub: int
    runs: list[list[_Link]]
    seen: set[int]
    feeders: list[int]

    def moves(self) -> dict[int, ModelWire]:
        """Return the wires with their new ends, by the `id()` of the wire that each replaces."""
        moved: dict[int, ModelWire] = {}
        for run in self.runs:
            at = self.hub
            for wire, passed in run:
                c = wire.connection
                if at != self.hub:
                    c = replace(c, windows=(), **{"a" if c.a == self.hub else "b": at})
                drawn = wire.drawn or wire.connection
                moved[id(wire)] = replace(wire, connection=c, joined=True, drawn=drawn)
                at = passed[-1]
        return moved


@dataclass
class _Wiring:
    """What the rules read about the wires and the screws.

    `on` lists the wires on each device screw, and `screws` how many each accepts.
    `fixed` holds the `id()` of each wire that is no free wire. `windows` maps the
    `id()` of each wire that passes through a window to all of its windows. `moved` holds
    the screws of the contacts that something in a panel moves. `poles` holds the screws
    of the other poles, and `motors` the screws of the motors. `locked` has the ends of each
    wire in the lock, with None for an end that is no screw. The pins of a relay in a socket
    are on the socket's screws.
    """

    nodes: list[Node]
    screws: dict[int, float]
    on: dict[int, list[ModelWire]]
    fixed: set[int]
    windows: dict[int, _Windows] = field(default_factory=dict)
    moved: set[int] = field(default_factory=set)
    poles: set[int] = field(default_factory=set)
    locked: set[frozenset[int | None]] = field(default_factory=set)
    motors: set[int] = field(default_factory=set)

    @classmethod
    def of(cls, model: Model) -> _Wiring:
        """Return what the rules read about *model*."""
        nodes = model.collected.nodes
        screws = {
            n.index: n.device.pins[n.pin].accepts
            for n in nodes
            if n.kind == "pin" and n.device and n.pin and not n.device.plugged(n.pin)
        }
        on: dict[int, list[ModelWire]] = {}
        for wire in model.wires:
            for end in {wire.connection.a, wire.connection.b} & screws.keys():
                on.setdefault(end, []).append(wire)
        # Several rows can ask for one wire.
        wires = [(c, model.wires[i]) for c, i in model.wire_of]
        found = cls(nodes, screws, on, {id(w) for c, w in wires if c.screw or c.chain is not None})
        named = {str(model.id(n)): n for n in screws}
        found.locked = {frozenset((named.get(a), named.get(b))) for a, b in locked_wires(model)[1]}
        for c, index in model.wire_of:
            if c.windows:
                wire = id(model.wires[index])
                passed = frozenset((id(el.device), el.part) for el in c.windows)
                found.windows[wire] = found.windows.get(wire, frozenset()) | passed
        at = {(id(n.device), n.pin): n.index for n in nodes if n.device is not None}
        for rec in {id(n.device): n.device for n in nodes if n.device is not None}.values():
            for name, part in rec.parts.items():
                if name in rec.motors:
                    held = found.motors
                elif not isinstance(part, Through):
                    continue
                elif moved_in_panel(rec, name):
                    held = found.moved
                elif not isinstance(part, Contact):
                    held = found.poles
                else:
                    continue
                for pin in part.pins:
                    owner, screw = rec.screw(pin.name)
                    if (node := at.get((id(owner), screw))) is not None:
                        held.add(node)
        return found

    def plan(self, hub: int) -> _Plan | None:
        """Return the jumpers for *hub*, or None when no devices meet there or a screw has no room."""
        nodes, home = self.nodes, self.nodes[hub].location
        free = [
            (wire, far)
            for wire in self.on[hub]
            if wire.connection.kind in MOVABLE and id(wire) not in self.fixed
            if (far := _far(wire, hub)) in self.screws and far != hub
        ]
        if not home or len(free) < 2:
            return None
        moving = {id(wire) for wire, _ in free}
        found: list[_Group] = []
        for wire, far in free:
            passed = self.windows.get(id(wire), frozenset())
            group = next((g for g in found if far in g.nodes and g.windows == passed), None)
            if group is None:
                group = _Group(self.joined(far, hub, moving), passed)
                found.append(group)
            group.ends.append((wire, far))
        away: dict[str, list[_Group]] = {}
        for group in found:
            places = {nodes[far].location for _, far in group.ends}
            if len(places) == 1 and not any(self.lead(far) for _, far in group.ends):
                group.ends.sort(key=lambda end: name_order(nodes[end[1]].text))
                away.setdefault(places.pop(), []).append(group)
        feeding = self.moved | self.poles if hub in self.motors else self.moved
        runs: dict[_Windows, list[_Link]] = {}
        seen, feeders = {hub}, []
        for place, there in sorted(away.items()):
            feeds = [
                [far for wire, far in group.ends if wire.connection.b == hub and far in feeding]
                for group in there
            ]
            if place in ("", home) or sum(map(bool, feeds)) < 2:
                continue
            there.sort(key=lambda g: name_order(nodes[g.ends[0][1]].text))
            passed = {hub}
            while there:
                group = next((g for g in there if self.follows(passed, g)), there[0])
                there.remove(group)
                passed |= group.nodes
                near = {n for n in group.nodes if nodes[n].location == place and not self.lead(n)}
                barred = moving | self.windows.keys()
                links = [(wire, self.way(far, near, barred)) for wire, far in group.ends]
                link = next((each for each in links if self.room(each)), links[0])
                runs.setdefault(group.windows, []).append(link)
                seen |= near
                feeders += [far for wire, far in group.ends if wire.connection.b == hub]
        kept = [sorted(run, key=lambda link: not self.room(link)) for run in runs.values()]
        plan = _Plan(hub, [run for run in kept if len(run) > 1], seen, feeders[-1:])
        return plan if plan.runs and self.fits([plan]) else None

    def lead(self, node: int) -> bool:
        """Say whether *node* is a conductor of a maker, such as a factory lead or a flying lead."""
        rec = self.nodes[node].device
        return rec is not None and self.nodes[node].pin in rec.conductors

    def follows(self, screws: Set[int], group: _Group) -> bool:
        """Say whether a wire of the lock joins one of *screws* to *group*."""
        return any(frozenset((a, b)) in self.locked for a in screws for _, b in group.ends)

    def room(self, link: _Link) -> bool:
        """Say whether the last screw of *link* has room for one more wire."""
        return len(self.on[link[1][-1]]) < self.screws[link[1][-1]]

    def joined(self, start: int, hub: int, moving: Set[int]) -> set[int]:
        """Return the screws that wires join to *start*, without *hub* and the wires in *moving*."""
        found = [start]
        for node in found:
            fars = [_far(wire, node) for wire in self.on[node] if id(wire) not in moving]
            found += {n for n in fars if n in self.screws and n != hub}.difference(found)
        return set(found)

    def way(self, start: int, near: Set[int], barred: Set[int]) -> list[int]:
        """Return the screws of *near* that wires pass from *start*, while there is one way on.

        It follows each wire that is not in *barred*, from screw to screw.
        """
        run = [start]
        while True:
            fars = {_far(wire, run[-1]) for wire in self.on[run[-1]] if id(wire) not in barred}
            ways = (fars & near).difference(run)
            if len(ways) != 1:
                return run
            run += ways

    def fits(self, plans: list[_Plan]) -> bool:
        """Say whether each screw has room once all the wires of *plans* move."""
        moved = {key: wire for plan in plans for key, wire in plan.moves().items()}
        if len(moved) < sum(len(run) for plan in plans for run in plan.runs):
            # Two of the plans move the same wire.
            return False
        touched = {plan.hub for plan in plans}
        touched |= {end for wire in moved.values() for end in _ends(wire)}
        wires = {id(wire): wire for node in touched for wire in self.on[node]} | moved
        count = Counter(end for wire in wires.values() for end in _ends(wire))
        return all(count[node] <= self.screws[node] for node in touched)


def join(model: Model) -> None:
    """Join the devices that meet at one screw of *model* with jumpers.

    It changes *model* in place. `model.jumpered` gets the jumpers of each hub, in the order of
    the hubs.
    """
    wiring = _Wiring.of(model)
    hubs = sorted(wiring.on, key=lambda n: wiring.nodes[n].key)
    plans = [plan for hub in hubs if (plan := wiring.plan(hub)) is not None]
    linked = groups([(plan.hub, node) for plan in plans for node in plan.seen])
    moved: dict[int, ModelWire] = {}
    for plan in plans:
        if not wiring.fits([p for p in plans if linked(p.hub) == linked(plan.hub)]):
            continue
        moves = plan.moves()
        moved |= moves
        wires = [wire for run in plan.runs for wire, _ in run]
        first = next(w for w in wires if moves[id(w)].connection is not w.connection)
        paths = tuple(tuple(node for _, way in run for node in way) for run in plan.runs)
        model.jumpered.append(Jumpered(plan.hub, paths, moves[id(first)], plan.feeders[-1]))
    model.wires = [moved.get(id(wire), wire) for wire in model.wires]


def _ends(wire: ModelWire) -> tuple[int, int]:
    """Return the two ends of *wire*."""
    return wire.connection.a, wire.connection.b


def _far(wire: ModelWire, node: int) -> int:
    """Return the end of *wire* that is not *node*."""
    a, b = _ends(wire)
    return b if a == node else a
