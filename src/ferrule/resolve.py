"""Resolve the collected connections into points, bonds, wires and names.

`resolve()` is the build's second pass. It reads the complete list that
`collect()` returned, so nothing it decides depends on the order of rows,
sheets or declarations. Only derived numbers, new terminal picks and the
chains of step 10 that the lock does not hold follow source order, and a
finding's line can depend on it. Before the first step, screws.py moves
each wire from a named screw to the screw's true start. Only step 7 puts
the wires back on their screws. The steps:

1. Meetings. A row that lands on the line side of a part, or on a terminal,
   brings a circuit there. These rows are judged before they are joined.
   When two different circuits reach the same line-side pins, none of these
   rows lands on those pins, and the model lists the rows in `meets`, for a
   check to report. For rows that end on a load, an input or a terminal,
   and for the branches of an `Or`, feeders.py says which may not meet.
   `feed()` rows from different contactors may meet, and a soft starter
   counts as a contactor here. Those rows stand, and the model lists the
   elements that they end on in `shared`. A terminal starts no circuit of its
   own. Terminals that a comb or a row joins are judged as one place, and the
   one circuit that reaches the place goes on from it. Rows from different
   contactors may meet at such a place too. When the rows of a place that
   stands lead back to one wire, by different paths through parts, the model
   lists them in `paths_meet`, unless every row that reaches the place is a
   branch of one `Or`. A jumper row between two terminals does not reach the place.
   When rows that stand join two such outputs while some contacts are
   closed, the model lists them in `outputs_meet`.
2. Bonds. A connection between an earth rail and a Source part's pin, as
   in `PWS1.pin("-", PE)`, bonds that supply output to earth. So does the
   last wire of a row that grounds a supply output or a neutral, as in
   `with power(X2), wire(TB2[22]): feed(PE)`, and of a row between two
   earth rails. A bond joins no points.
3. Conflicts. A pin is contested when a `.pin()` claims it and its claims
   name more than one place. The drawing (rows, mounting and device
   jumpers) and the `.pin()`s that claim no contested pin decide where it
   goes. Pins that mounting or a device jumper ties together are judged as
   one pin. A `.pin()` that disagrees with the drawing is left out. When
   only `.pin()`s claim a pin and they disagree, all of them are left out
   and the pin is on no point. A tie of two minus outputs that no other
   `.pin()` places is no claim (`_without_ties`).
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
   group from the start (`_UnionFind`), so every step sees them as one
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
   supplied links are not wires. Neither is a row or `.pin()` that mounting or a
   supplied link already makes, or a repeat of a wire. A row can name two
   terminals of one bank. The wire between them is a wire, although it
   joins no points. Two wires can join the same two ends, where one names a
   terminal of a bank and the other names only the bank. Then the second
   one is a repeat.
8. Names: a rail or supply name, else the first number written in the rows,
   else the lock's number, else the next free number in source order.
9. Terminals: a terminal for each wire on a bank that names no terminal of
   the bank. It is the lock's or a new one (terminals.py).
10. Chains: when a device screw has more wires than it accepts, the wires
    run from device to device instead, in the order that the lock holds,
    or else in source order (chain.py). When several devices of one
    location feed one screw in another, jumpers join them in their own
    location, in the order that the lock holds, or else in name order. This
    step changes only the ends of wires, so it comes after the names and
    the terminals.

The result is a Model, which the checks read. Resolution reports nothing.
"""

from __future__ import annotations

from collections import Counter, deque
from collections.abc import Callable, Container, Iterable, Iterator, Mapping, Set
from dataclasses import dataclass, field, replace
from functools import cached_property
from itertools import islice
from typing import TYPE_CHECKING, Any, Literal

from ferrule.chain import Chain, Stale, chain
from ferrule.connect import (
    DRAWN,
    JOINING,
    Collected,
    Connection,
    Label,
    Node,
    Ret,
    Run,
    groups,
    run_connections,
)
from ferrule.feeders import Feeders, Joint, Parallel, Past, Side
from ferrule.findings import Where
from ferrule.ids import NodeId, PinId, keyable
from ferrule.lock import Lock, counted
from ferrule.parts import Contact, is_contact_set
from ferrule.places import Ends, wire_places
from ferrule.project import DeviceRec, Element, PinDecl, Point, RecordedProject, SpareDecl
from ferrule.screws import Screws, UnfedScrew, without_screws
from ferrule.terminals import Picks, pick

if TYPE_CHECKING:
    from ferrule.capacity import GroupCurrents
    from ferrule.checks.series import Ways
    from ferrule.currents import Net
    from ferrule.motors import MotorLoad
    from ferrule.opened import Paths
    from ferrule.protection import Protection
    from ferrule.totals import SupplyTotal
    from ferrule.view import Resistors
    from ferrule.volts import Voltages
    from ferrule.wire_details import Reach

Origin = Literal["rail", "inline", "lock", "derived"]
# The connections that a device makes between its own pins, or between its pins and a host's.
_TIES = ("mount", "jumper", "join")
# A finding lists this many paths at most for each part that feeds the place.
_PATHS = 4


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
    """A `.pin()` that disagrees with something else about a pin.

    The build left the `.pin()` out, unless `cause` is `"ret"`.

    `kind` is the finding it becomes. `other` names the point that the pin
    stays on, or the point of the `.pin()` that disagrees with it. `cause`
    says what put the pin there: `"row"`, `"mount"`, `"jumper"`, `"supply"`
    or `"pin"`, with `cause_where` for a `.pin()`. `"cut"` marks a
    pin that its jumpered run no longer reaches. `"ret"` marks a pin that the
    `.pin()` keeps, when the `ret=` at `cause_where` names the point `other`.
    `asked` is then the pin that the `ret=` puts there. `at` is the node or
    the named point that has the name `other`, when a hint writes it as code.
    For `"symmetric-fed"`, `row` is the row that lands on the side the
    `.pin()` feeds.

    `.pin()`s that disagree with each other can name different pins that a
    jumper or mounting ties. `named` holds each of the tied pins that `decl`
    names. `tied` is the lowest of the tied pins, so the conflicts of one
    mistake have one `tied`.
    """

    kind: Literal["pin-two-points", "linked-apart", "symmetric-fed"]
    pin: int
    decl: PinDecl
    other: str
    cause: str
    cause_where: Where | None = None
    row: Connection | None = None
    asked: int | None = None
    at: Node | Point | None = None
    named: tuple[int, ...] = ()
    tied: int | None = None


@dataclass(frozen=True)
class OtherStart:
    """A circuit that reaches a line side without a line-side row.

    `circuit` is the circuit's number, as in `Meet`. `node` is a start of the
    circuit, and `pins` are the pins that it brings the circuit to.
    """

    circuit: int
    node: int
    pins: frozenset[int]


@dataclass(frozen=True, eq=False)
class Meet:
    """Rows that the build left out, because they would join two circuits.

    `rows` are the rows that land on one line side, one terminal or one pin
    of a load. `numbers` has one number for each row, which says its circuit. `others` are the circuits that reach the
    line side some other way. `outputs` lists the solid-state outputs that
    the rows would wire in parallel for good. `decided` is True when
    `Feeders` refused the rows, and False for rows on a line side. `past`
    tells which of the rows is a wire past parts in series on another, or is
    None. The rows of an `Or` with no terminal are the wires that join its
    branches.
    """

    rows: tuple[Connection, ...]
    numbers: tuple[int, ...]
    others: tuple[OtherStart, ...]
    outputs: tuple[Side, ...] = ()
    decided: bool = False
    past: Past | None = None

    @property
    def ends(self) -> frozenset[int]:
        """The nodes at the two ends of each left-out row."""
        return frozenset(n for c in self.rows for n in (c.a, c.b))


@dataclass(frozen=True, eq=False)
class OutputsMeet:
    """Rows that stand, and that join solid-state outputs while some contacts are closed."""

    rows: tuple[Connection, ...]
    joints: tuple[Joint, ...]


@dataclass(frozen=True, eq=False)
class PathsMeet:
    """Rows that reach one place of terminals from one wire, by different paths.

    `name` names the wire, and `start` is a node on it. Each path lists its
    parts. `more` is True when some paths are left out. `outputs`
    is True when every path goes through a solid-state output, and a contact
    keeps two of the outputs apart.
    """

    rows: tuple[Connection, ...]
    name: str
    start: int
    paths: frozenset[tuple[_Way, ...]]
    more: bool
    outputs: bool

    @property
    def poles(self) -> set[int]:
        """The load pins of the main poles of one contactor, when every path passes one of them."""
        all_pass = set.intersection(*({way.contactor for way in path} for path in self.paths))
        return {way.to for path in self.paths for way in path if way.contactor in all_pass - {None}}

    @property
    def one_contact(self) -> bool:
        """True when the paths start at poles of one contactor, and nothing after them can open."""
        carried = all(way.carries for path in self.paths for way in path[1:])
        return carried and len({path[0].to for path in self.paths} & self.poles) == len(self.paths)


@dataclass(frozen=True)
class _Way:
    """How current can come to the node `to`.

    It comes through a part, or along a row or a `.pin()`, from the node
    `start`. `start` is None when it comes any other way, such as from a rail
    or through a contactor. `name` is the name of the part, or empty. `solid`
    is True for a transistor output, such as a sensor's. `contactor` is the
    `id()` of the contactor whose main pole the part is, or None. `carries`
    is True for a fuse, a breaker and the heaters of an overload.
    """

    to: int
    start: int | None = None
    name: str = ""
    solid: bool = False
    contactor: int | None = None
    carries: bool = False


@dataclass(eq=False)
class ModelPoint:
    """One circuit point of the resolved model.

    `nodes` are sorted so that they do not depend on the order of the rows.
    `sources` are its rails and Source pins. Source pins that a device joins
    inside are one source, so `sources` holds only one of them. `rails` are its rail and supply
    nodes. `numbers` are the wire numbers written on it, in the order they appear in the files.
    `hits` are the lock entries keyed by a pin on it, by line in the lock,
    for a point with a wire. `first_wire` is the index of its first wire.
    `as_names` are the names that `as` gave a line on it.
    """

    index: int
    id: NodeId
    nodes: tuple[int, ...]
    sources: tuple[int, ...]
    rails: tuple[int, ...]
    numbers: tuple[Label, ...]
    hits: tuple[tuple[PinId, str], ...]
    first_wire: int | None
    as_names: tuple[str, ...]
    name: str | None = None
    origin: Origin | None = None
    where: Where | None = None
    anchor: PinId | None = None

    @property
    def wired(self) -> bool:
        return self.first_wire is not None


@dataclass(frozen=True)
class Bond:
    """A connection that bonds the source *other_node* to the earth rail *earth_node*.

    In a `feed(PE)`, *other_node* can be a terminal or a core on the point of
    the source.
    """

    earth: int
    other: int
    earth_node: int
    other_node: int
    connection: Connection


@dataclass(frozen=True)
class ModelWire:
    """A connection that is a wire, and the point whose name it carries.

    On each wire of a chain (chain.py), `chain` is the chain's hub, and
    `drawn` is the connection as the rows draw it, from that screw. A wire
    that lands on a socket pin in place of the plug pin that the rows name
    has `drawn` too, with the plug pin. Both are None on
    every other wire.
    """

    connection: Connection
    point: int
    chain: int | None = None
    drawn: Connection | None = None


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
    """A group of tied pins with a `Joins`, which other connections put on different points.

    `nodes` are the pins of the group that a row, a `.pin()` or a source
    puts on a point. They come in order of device tag, and the pins of one
    device in the order that its type lists them. `inside` is the device
    when every pin of the group is a pin of that one device, and None when
    mounting or a jumper to a host ties the group across devices.
    """

    inside: DeviceRec | None
    nodes: tuple[int, ...]


@dataclass(frozen=True, eq=False)
class RetApart:
    """A Return pin that gets no `ret=` wire, because of two points that disagree.

    Either the `ret=`s name different points, or the pin is tied to another
    source. `connections` are the wires that `ret=` asks for, and `points`
    names their points, in order of name. `source` is the Source pin that
    mounting, a jumper or a `Joins` ties the pin to. It can be the pin itself.
    It is None when there is no such Source pin.
    """

    pin: int
    connections: tuple[Connection, ...]
    points: tuple[str, ...]
    source: int | None = None


@dataclass(frozen=True, eq=False)
class _Group:
    """Pins that ties connect, with at least one `Joins` among the ties (`_closed`).

    `nodes` are the pins, lowest first. `joins` are the connections of the
    `Joins` among them.
    """

    nodes: tuple[int, ...]
    joins: tuple[Connection, ...]


@dataclass
class Model:
    """The resolved model: what every check reads, and what the built project is made from.

    `connections` are the connections that stand, in source order. `point_of`
    maps each node on a point to the point's index. `connected` holds the pin
    nodes that a standing connection or a cable reaches, and `wired` the ones
    that a standing connection other than a join reaches, or a cable. Both
    leave out a host's pin that mounting reaches and that still needs a wire.
    `wired` also leaves out such pins when they are spare (`_mounted_alone`).
    `drawn_to` holds the pins of `wired` that a connection other than a
    join or a type's jumper reaches, or a cable. A type adds its jumpers,
    such as the link of a transformer's tap, so the drawing can't remove
    one. `drawn_to` also leaves out the pins that mounting leaves spare when
    those jumpers are set aside, such as the poles of an overload whose
    single-phase jumper is their only wire.
    `unresolved` holds pin nodes that a finding already covers. `printed`
    maps the id of each pin to its node (`printed_pins`). `lock_nodes`
    maps the pin of each entry of the lock's `[numbers]` to its node, or
    None when the drawing has no such pin.
    `spared` maps each pin node that `.spare()` names to its declaration.
    `spares` lists the pins left unconnected on purpose. `apart` lists the
    joined pin groups that other connections put on different points.
    `ret_apart` lists the Return pins that get no `ret=` wire, because the
    `ret=`s name different points or the pin is tied to another source.
    `meets` lists the rows that would join two circuits. `paths_meet` lists
    the rows that stand, although they bring different points to a terminal,
    because the points lead back to one wire. `supplies_meet` has the rows that
    stand although parts can join two supplies there, with the sources. `shared`
    holds the ids of the elements that `feed()` rows from different contactors
    or soft starters end on. `unfed` lists the named screws that nothing else
    connects. `collected` is the drawing without screws (screws.py).
    `picks` are the terminals that the build picked. `joined` maps each
    Source pin that a device joins inside to the first pin of its group,
    such as the second + screw of a supply to the first. `chains` lists the
    chains that the build made (chain.py). `stale_chains`
    maps the screw of each chain entry of the lock that the build could
    not follow to the reason (`chain.Stale`). `wire_of` lists
    each connection that draws a wire, with the wire's index in `wires`. A
    connection that repeats the ends of a wire draws that wire. `lead_of`
    maps each mounted plug pin whose wire lands on the flying lead of a
    pre-made cable to that lead (`_Resolver._leads`), such as a sensor's BN
    in a field box to the BN lead of the box's home run. In a box whose
    cable is molded on, each plug pin maps to the pin of the cable that it
    sits on, which is a lead too. `crowded` lists
    each place where flying leads of two cables plug in, with its leads. `places`
    holds the places in the file that put the two ends of each wire on a
    sheet, in the order of `wires` (places.py).
    `voltages` holds the voltages that `volts.voltages()` works out the first
    time a check or the build asks for them. It is None until then.
    `currents` holds the groups and their currents that
    `capacity.group_currents()` works out, in the same way. `totals` holds
    the supply totals that `totals.supply_totals()` works out, in the same way.
    `protections` holds the protective parts that `protection.protections()`
    works out, in the same way. `reaches` holds the exceptions that
    `wire_details.reaches()` works out, in the same way. `motors` holds the motors that
    `motors.motors()` works out, in the same way. `paths` holds the sources,
    and the paths to them, that `opened.carried_by()` reads, in the same way.
    `net` holds the poles and the loads that currents.py reads, in the same way.
    `resistors` holds what `view.resistors()` decides, in the same way.
    `ways` holds the ways through loads that `checks.series` finds, in the same way.
    `highest_used` is the highest wire number so far, which the lock records.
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
    drawn_to: set[int]
    unresolved: set[int]
    printed: dict[PinId, int]
    lock_nodes: dict[PinId, int | None]
    spared: dict[int, SpareDecl]
    spares: list[NodeId] = field(default_factory=list)
    apart: list[Apart] = field(default_factory=list)
    ret_apart: list[RetApart] = field(default_factory=list)
    meets: list[Meet] = field(default_factory=list)
    paths_meet: list[PathsMeet] = field(default_factory=list)
    outputs_meet: list[OutputsMeet] = field(default_factory=list)
    supplies_meet: dict[Meet, set[int]] = field(default_factory=dict)
    shared: set[int] = field(default_factory=set)
    unfed: list[UnfedScrew] = field(default_factory=list)
    picks: Picks = field(default_factory=Picks)
    joined: dict[int, int] = field(default_factory=dict)
    chains: list[Chain] = field(default_factory=list)
    stale_chains: dict[PinId, Stale] = field(default_factory=dict)
    wire_of: list[tuple[Connection, int]] = field(default_factory=list)
    lead_of: dict[int, int] = field(default_factory=dict)
    crowded: list[tuple[int, tuple[int, ...]]] = field(default_factory=list)
    places: list[Ends] = field(default_factory=list)
    voltages: Voltages | None = None
    currents: list[GroupCurrents] | None = None
    totals: list[SupplyTotal] | None = None
    protections: list[Protection] | None = None
    reaches: list[Reach] | None = None
    motors: list[MotorLoad] | None = None
    paths: Paths | None = None
    net: Net | None = None
    resistors: Resistors | None = None
    ways: Ways | None = None
    highest_used: int = 0

    def one_source(self, a: int, b: int) -> bool:
        """Say whether *a* and *b* are Source pins that a device joins inside."""
        return a in self.joined and self.joined.get(b) == self.joined[a]

    def id(self, node: int) -> NodeId:
        """Return the id of *node*."""
        return self.collected.nodes[node].id

    def pin_id(self, node: int) -> PinId:
        """Return the id of the pin *node*. The collector gives each node of the kind "pin" a `PinId`."""
        match self.collected.nodes[node].id:
            case PinId() as found:
                return found
            case other:
                raise AssertionError(f"{other!r} is not a pin")

    def text(self, node: int) -> str:
        """Return how findings write *node*."""
        return str(self.id(node))

    def end_ids(self, wire: ModelWire) -> tuple[NodeId, NodeId]:
        """Return the ids of the start and the end of *wire*.

        An end on a bank is a terminal of the bank: the one that the drawing
        names, or the one that the build picked.
        """
        return self.end_id(wire, wire.connection.a), self.end_id(wire, wire.connection.b)

    def ends(self, wire: ModelWire) -> tuple[str, str]:
        """Return how the wire list writes the start and the end of *wire*."""
        start, end = self.end_ids(wire)
        return str(start), str(end)

    def end_id(self, wire: ModelWire, node: int) -> NodeId:
        """Return the id of the end of *wire* on *node*: in a bank, the terminal."""
        spot = self.picks.banks.get((wire, node))
        return spot.id if spot is not None else self.id(node)

    def end(self, wire: ModelWire, node: int) -> str:
        """Return how the wire list writes the end of *wire* on *node*: in a bank, the terminal."""
        return str(self.end_id(wire, node))

    def galvanic(self) -> list[Connection]:
        """Return the standing connections that join points, which is every one but a bond."""
        return [c for c in self.connections if not is_bond(self.collected, c)]

    def path(self, a: int, b: int) -> list[Connection]:
        """Return the connections on a shortest path from node *a* to node *b*, last first."""
        nodes = self.collected.nodes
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
            # The names of the nodes decide between two paths of one length.
            for nxt, c in sorted(links.get(node, []), key=lambda x: (nodes[x[0]].text, x[0])):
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
    """Say whether *c* bonds a supply or another earth rail to earth.

    That is a connection between the earth rail and a Source pin of a type
    that says `groundable = True`, as in `PWS1.pin("-", PE)`. A second minus
    screw that a `Joins` puts on the Source pin counts as that pin. It is
    also the wire of a `feed(PE)` whose other end is on a line that may be
    grounded, or on another earth rail (`_grounds`). Anything else that a
    connection joins to the earth rail is on its point.
    """
    if c.ground is not None:
        return c.order in _grounds(collected)
    outputs = _groundable_pins(collected)
    return (c.a in collected.earth and c.b in outputs) or (
        c.b in collected.earth and c.a in outputs
    )


def _groundable_pins(collected: Collected) -> frozenset[int]:
    """Return the Source pins that a panel may ground, and each pin that a `Joins` puts on one."""
    if collected.groundable is None:
        joined = groups([(c.a, c.b) for c in collected.connections if c.kind == "join"])
        outputs = {
            joined(node.index)
            for node in collected.nodes
            if node.kind == "pin" and node.source and groundable(node)
        }
        collected.groundable = frozenset(
            node.index for node in collected.nodes if joined(node.index) in outputs
        )
    return collected.groundable


def _grounds(collected: Collected) -> frozenset[int]:
    """Return the order of each `feed(PE)` connection that is a bond.

    The other end of such a wire is on a source that may be grounded
    (`groundable`) or on another earth rail, maybe through terminals, cores
    and earth pins. A `feed(PE)` from any other source is no bond, so the
    source and the rail are one point, and a check reports the short. A
    `feed(PE)` from a terminal that no supply reaches puts the terminal on
    the point of the rail.
    """
    if collected.grounds is None:
        nodes = collected.nodes
        ends = [c for c in collected.connections if c.ground is not None]
        place = groups(
            [
                (c.a, c.b)
                for c in collected.connections
                if c.ground is None and not is_bond(collected, c)
            ]
        )
        on: dict[int, list[Node]] = {}
        for node in nodes:
            if node.source:
                on.setdefault(place(node.index), []).append(node)
        collected.grounds = frozenset(
            c.order
            for c in ends
            if (sources := on.get(place(c.a)))
            and all(groundable(n) or n.index in collected.earth - {c.b} for n in sources)
        )
    return collected.grounds


def groundable(source: Node) -> bool:
    """Say whether a panel may ground *source*: a neutral, or an output of a type that says so.

    A neutral is also the 0 V of a DC supply.
    """
    if source.rail is not None:
        return source.rail.neutral
    return source.device is not None and source.device.groundable


def printed_pins(col: Collected) -> dict[PinId, int]:
    """Return each pin node of *col*, keyed by its id.

    A lock key names a pin as the wire list prints it, such as "LS3:C". If a
    block shows its pins under its host's tag, key them under that tag, such
    as "M1:53". A key under the block's own tag then names no pin. `_anchor`
    writes each key from this id, so the map reads a key back as the pin
    that it was written for. Two devices with one tag have pins with one id,
    and the first node keeps it.
    """
    pins: dict[PinId, int] = {}
    for node in col.nodes:
        if node.kind == "pin":
            assert isinstance(node.id, PinId), node.id
            pins.setdefault(node.id, node.index)
    return pins


def lock_miss(project: RecordedProject, key: PinId) -> tuple[str, str]:
    """Return why the drawing has no pin *key* of a lock entry, and how to fix the entry.

    The reason reads "LS9 has no pin 2", for example, and the fix is to key
    the entry by another pin of the same wire, which keeps the number. For
    the key "B1:14" of a block that shows its pins under PB1's tag, the fix
    is to rename the key to "PB1:14". That key can always be read back,
    because the pin of a key has no colon. For a key on a pin whose name has
    a colon, see `colon_miss`.
    """
    colon = colon_miss(project, key)
    if colon is not None:
        return colon
    tag, name = key.tag, key.pin
    rec = next((d for d in project.devices if d.tag == tag), None)
    other = (
        f"to keep the number, write another pin of its wire in place of {key} (and delete the "
        "entry that a later build saved for the wire)"
    )
    if rec is None:
        return f"no device {tag} is declared", other
    if name in rec.pins:
        printed = rec.pin_text(name)
        return f"the wire list writes {tag}'s pin {name} as {printed}", (
            f'rename the key to "{printed}"'
        )
    return f"{tag} has no pin {name}", other


def colon_miss(project: RecordedProject, key: PinId) -> tuple[str, str] | None:
    """Return why the lock key *key* misses a pin whose name has a colon, and how to fix it.

    The wire list prints the pin A:1 of R1 as R1:A:1, and the lock reads
    that text as the pin 1 of R1:A. The fix is to name the pin without a
    colon, and to key the entry by the new name. A key may name a block's
    pin under the block's own tag, such as B1:1:4 for the pin 1:4 of B1 on
    PB1, but the fix keys it by the host's tag, as the wire list prints it.
    Return None when no pin with a colon prints as the key.
    """
    text = str(key)
    for rec in project.devices:
        for pin in rec.pins:
            if ":" in pin and text in (rec.pin_text(pin), f"{rec.tag}:{pin}"):
                fixed = pin.replace(":", "")
                right = PinId(rec.pin_id(pin).tag, fixed)
                return (
                    f"the lock reads this key as the pin {key.pin} of {key.tag}, because "
                    f"{rec.tag}'s pin {pin} has a colon",
                    f'name the pin {pin} of {rec.type} without a colon, such as "{fixed}", and '
                    f'key the entry by "{right}"',
                )
    return None


def resolve(project: RecordedProject, collected: Collected, lock: Lock) -> Model:
    """Return the resolved model of *collected*, naming points from *lock*."""
    return _Resolver(project, without_screws(collected), lock).run()


class _UnionFind:
    """Groups of nodes.

    *joined* maps each Source pin that a device joins inside to the first pin
    of its group (`_same_sources`). Every new grouping starts with those pins
    together. The argument has no default, so no grouping can leave out the
    joined screws of a supply by mistake.
    """

    def __init__(self, size: int, joined: Mapping[int, int]) -> None:
        self.parent = list(range(size))
        for pin, first in joined.items():
            self.union(pin, first)

    def copy(self) -> _UnionFind:
        new = _UnionFind(0, {})
        new.parent = list(self.parent)
        return new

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
        self.meets: list[Meet] = []
        self.paths_meet: list[PathsMeet] = []
        self.outputs_meet: list[OutputsMeet] = []
        self.supplies_meet: dict[Meet, set[int]] = {}
        self.shared: set[int] = set()
        self.landed: dict[int, int] = {}
        self.crowded: list[tuple[int, tuple[int, ...]]] = []
        self.idle_leads: set[int] = set()
        self.leads: set[int] = set()
        self.lead_at: dict[int, int] = {}
        self.seat: dict[int, int] = {}
        # The connections that `_meet` keeps. The steps after it read no other.
        self.kept: list[Connection] = collected.connections
        self.names: set[int] = set()
        self.lost: dict[int, set[str]] = {}
        self.unresolved = set(collected.unresolved)
        self.claims: dict[int, list[Claim]] = {}
        self.tied: dict[int, list[int]] = {}
        # Many supplies have two + screws that are joined inside, so the two are one source.
        # AutomationDirect's drawing of the PSP24-060S shows two screws for each output.
        self.joined = _same_sources(collected)
        # The ids that two rails, or two supply outputs, share, such as two `Rail.earth("PE")`
        # (`_point_id`). A rail and a supply output with one name have two ids.
        named = Counter(n.id for n in self.nodes if n.kind in ("rail", "supply"))
        self.named_twice = {made for made, count in named.items() if count > 1}
        self.printed = printed_pins(collected)
        self.lock_nodes = {key: self.printed.get(key) for key in lock.numbers}
        # Every tie is closed here, once, before any step judges a pin or a ret=.
        self.closed = self._united([c for c in collected.connections if c.kind in _TIES])
        self.groups = _closed(collected, self.closed)

    def run(self) -> Model:
        col = self.col
        self._meet()
        # A join decides nothing about where a pin goes, so it is no claim and no evidence.
        galvanic = [c for c in self.kept if not is_bond(col, c) and c.kind != "join"]
        self.tied = _tied([c for c in galvanic if self._ties(c)], self.joined)
        self.claims = self._without_ties(self._claims(galvanic))
        self._resolve_conflicts(galvanic)
        standing, run_pins = self._standing()
        standing, groups = self._joins(standing)
        standing = self._land(standing, groups)
        standing = self._stand_joins(standing, groups)
        standing = self._keep_names(standing)
        uf = self._united([c for c in standing if not is_bond(col, c)])
        drawn = self._drawn(standing, uf)
        wires_by_root, wire_list, wire_of = self._wires(drawn, run_pins, uf)
        bonded = {uf.find(n) for c in standing if is_bond(col, c) for n in (c.a, c.b)}
        points, point_of = self._points(uf, wires_by_root, bonded)
        wires = [
            ModelWire(c, point_of[self._wire_node(c)], drawn=drawn_as) for c, drawn_as in wire_list
        ]
        bonds = self._bonds(standing, point_of)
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
        hosts, spare = self._mounted_alone(standing, spared, idle)
        connected -= hosts
        # A lead that no wire lands on is wired only by its mount, such as the second of two
        # parallel leads on a bank that a sensor's plug also sits on.
        wired -= hosts | spare | self.idle_leads
        # Without the jumpers that types add, mounting can leave more pins alone, such as
        # the pins under an overload whose single-phase jumper is its only wire.
        _, spare_alone = self._mounted_alone(
            [c for c in standing if c.kind != "jumper"], spared, idle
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
            printed=self.printed,
            lock_nodes=self.lock_nodes,
            spared=spared,
        )
        model.joined = self.joined
        model.apart = self.apart
        model.ret_apart = self.ret_apart
        model.meets = self.meets
        model.paths_meet = self.paths_meet
        model.outputs_meet = self.outputs_meet
        model.supplies_meet = self.supplies_meet
        model.shared = self.shared
        model.unfed = self.screws.unfed
        model.wire_of = wire_of
        model.lead_of, model.crowded = self.landed, self.crowded
        _name_points(model)
        model.spares = _spares(model, idle | self.idle_leads)
        pick(model)
        chain(model)
        model.places = wire_places(model)
        return model

    # ── meetings ────────────────────────────────────────────────────────

    def _meet(self) -> None:
        """Leave out the rows that would join two different circuits.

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
        body = self._united([c for c in drawn if JOINING[c.kind] == "tie"])
        self.feeders = Feeders(self.project, col)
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
                self.meets.append(Meet(tuple(ends), circuits, (), parallel.fixed, True, past))
            elif parallel.joints:
                self.outputs_meet.append(OutputsMeet(tuple(ends), parallel.joints))
        out = {id(c) for meet in self.meets for c in meet.rows}
        drawn = [c for c in drawn if id(c) not in out]
        rows = [c for c in drawn if c.line and c.b not in col.terminals]
        rest = [c for c in drawn if not c.line]
        point = self._united(rest)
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
                    self.shared |= {id(c.element) for c in landed}
                else:
                    self.meets.append(meet)
        self.shared -= {id(c.element) for meet in self.meets for c in meet.rows}
        self._supplies(body)
        if self.meets:
            self._leave_out({id(c) for meet in self.meets for c in meet.rows})

    def _supplies(self, body: _UnionFind) -> None:
        """Fill `supplies_meet` from `Feeders.supplies`, for each place where every row stands.

        The check `wrong-test-output` reports test outputs at an input of their own relay.
        """
        out = {self.feeders.place(c) for meet in self.meets for c in meet.rows}
        for at, (sources, starts) in sorted(self.feeders.supplies.items()):
            rec, pin = self.nodes[at].device, self.nodes[at].pin
            if rec is not None and all(self.nodes[n].device is rec for n in sources):
                inputs = {name for channel in rec.channels for name in channel}
                if pin in {rec.parts[name].pin_names[0] for name in inputs}:
                    continue
            if rows := [] if at in out else self.feeders.rows(at, starts):
                circuits = tuple(body.find(c.a) for c in rows)
                self.supplies_meet[Meet(tuple(rows), circuits, (), decided=True)] = sources

    def _terminals(
        self,
        drawn: list[Connection],
        rest: list[Connection],
        first: _UnionFind,
        ways: list[_Way],
    ) -> tuple[list[int], _UnionFind]:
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
        place = self._united(links)
        landed: dict[int, list[Connection]] = {}
        for c in drawn:
            if c.b in terminals:
                landed.setdefault(place.find(c.b), []).append(c)
        ors = [c for c in rest if self._or_at_terminal(c)]

        def join(circuit: _UnionFind, passed: Set[int], left: Set[int]) -> None:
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
                self.paths_meet.append(meet)
        for key, each in sorted(whole.items()):
            # The branches of the `Or` that end at a device.
            wires = [c for c in rest if c.kind == "or" and not self._or_at_terminal(c)]
            wires = [c for c in wires if self.feeders.place(c) == key]
            rows = (*(c for at in each for c in landed[at]), *wires)
            found = parallel[each[0]]
            out = [at for at in each if at in refused - soft]
            # Rows that are left out bring no outputs together, but the wires of the `Or` can.
            if found.joints and (wires or not out):
                self.outputs_meet.append(OutputsMeet(rows, found.joints))
            if found.fixed or out:
                if not found.fixed:
                    rows = (*(c for at in out for c in landed[at]), *wires)
                circuits = tuple(circuit.find(c.a) for c in rows)
                past = self.feeders.past_parts(rows)
                self.meets.append(Meet(rows, circuits, (), found.fixed, True, past))
        return sorted(c.b for at in landed.keys() - refused for c in landed[at]), circuit

    def _ways(self, rows: list[Connection]) -> list[_Way]:
        """Return every way that current can come to a node, apart from the rows on terminals.

        *rows* land on the line side of a part. A `.pin()` brings current to
        its pin from the point that it names. A way has a name when it comes
        through a part. A loop transmitter has neither a name nor a start,
        because no other row may meet its signal.
        """
        col = self.col
        ways = [_Way(n.index) for n in self.nodes if n.source or n.kind == "supply"]
        for a, b in col.poles:
            side = self.feeders.sides[frozenset((a, b))]
            solid = side.kind == "solid-state"
            way = _Way(b, a, side.text, solid, side.contactor, side.carries)
            ways.append(_Way(b) if side.signals else way)
        for c in col.connections:
            if JOINING[c.kind] == "judged":
                ways.append(_Way(c.b, c.a))
                if c.kind == "link":
                    ways.append(_Way(c.a, c.b))
        ways += [_Way(c.b, c.a) for c in rows]
        return sorted(ways, key=lambda w: (w.name, w.to, -1 if w.start is None else w.start))

    def _paths(
        self,
        rows: list[Connection],
        first: _UnionFind,
        joined: _UnionFind,
        ways: list[_Way],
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
        into: dict[int, dict[tuple[int | None, _Way | None], None]] = {}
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

        def back(node: int, path: tuple[_Way, ...], seen: Set[int]) -> Iterator[tuple[_Way, ...]]:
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
        paths: set[tuple[_Way, ...]] = set()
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
        name = self._point_name(joined, [wire], pins)
        nodes = [self.nodes[n] for n in pins or [wire]]
        begin = min(nodes, key=lambda n: (n.text != name, n.kind != "rail", n.key)).index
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
        self, rows: list[Connection], rest: list[Connection], point: _UnionFind, starts: set[int]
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
        self, rows: list[Connection], point: _UnionFind, body: _UnionFind, own: dict[int, int]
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
        self.kept = [c for c in self.col.connections if id(c) not in out]
        tied = self._united([c for c in self.kept if _inside(c)])
        ends = {n for meet in self.meets for n in meet.ends}
        lost = {tied.find(c.b) for meet in self.meets for c in meet.rows}
        self.unresolved.update(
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
        tied = self._united(inside)
        whole = self._united([*rest, *inside])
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
        self, rest: list[Connection], point: _UnionFind, starts: set[int]
    ) -> tuple[_UnionFind, dict[int, list[int]]]:
        """Return the circuits, and the starts that a `Joins` alone would bring to each pin.

        The circuits leave out the wires of an `Or` at a terminal. `_terminals` adds them.
        Starts in one group of tied pins (`_closed`) are one circuit, unless
        *rest* puts pins of the group on different points. A start that no
        connection reaches is on no point of its own, so a `Joins` would put
        it on the point of the other pins of its group.
        """
        col = self.col
        circuit = self._united([c for c in rest if not self._or_at_terminal(c)])
        drawn = {n for c in rest for n in (c.a, c.b)}
        reached = {n for c in col.connections if c.kind != "join" for n in (c.a, c.b)}
        inside: dict[int, list[int]] = {}
        for group in self.groups:
            joined = [n for n in group.nodes if n in starts]
            if len({point.find(n) for n in group.nodes if n in drawn}) < 2:
                for n in joined[1:]:
                    circuit.union(joined[0], n)
            for pin in group.nodes:
                inside.setdefault(pin, []).extend(n for n in joined if n not in reached)
        return circuit, inside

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
        """Return *claims* without each `.pin()` that ties a minus output to another that it names.

        Such a tie places neither output. It stays a claim when another
        `.pin()` places one of the tied outputs, because that place may be live.
        """

        def group(n: int) -> list[int]:
            named = self.nodes[n].supply_of
            return self.tied.get(n, [n]) if named is None else group(named)

        ties, others = [], []
        for c in (c for found in claims.values() for c in found if c.rank):
            minus = all(any(self.nodes[n].minus for n in group(end)) for end in (c.pin, c.far))
            (ties if minus else others).append(c)
        uf = _UnionFind(len(self.nodes), {})
        for c in ties:
            uf.union(group(c.pin)[0], group(c.far)[0])
        placed = {uf.find(group(c.pin)[0]) for c in others}
        out = {id(c) for c in ties if uf.find(group(c.pin)[0]) not in placed}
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
    ) -> tuple[dict[int, list[Claim]], _UnionFind]:
        """Return the claims on *pin* grouped by the point that the evidence puts their far end on.

        The evidence is every connection that touches neither *pin* nor a pin
        that is tied to it, and does not come from a `.pin()` that claims a
        contested pin.
        """
        barred = {
            id(c.connection.decl) for other in contested for c in self.claims[other] if c.rank
        }
        group = set(self.tied.get(pin, [pin]))
        uf = self._united(
            [
                c
                for c in galvanic
                if c.a not in group and c.b not in group and id(c.decl) not in barred
            ]
        )
        found: dict[int, list[Claim]] = {}
        for claim in claims:
            found.setdefault(uf.find(claim.far), []).append(claim)
        return found, uf

    def _lose(
        self, pin: int, groups: dict[int, list[Claim]], winners: set[int], uf: _UnionFind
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
                *(kind, claim.pin, decl, _name_at(at), cause),
                cause_where=where,
                at=at,
                named=named,
                tied=tied,
            )
        )

    def _describe(
        self, uf: _UnionFind, claims: list[Claim], pin: int | None = None
    ) -> Node | Point:
        """Return what names the point that *claims* put a pin on.

        That is a rail or a supply output, else a point that `as` named, else
        its first pin other than *pin*. A row between two pins that mounting
        or a jumper ties puts each on the other's point.
        """
        fars = [c.far for c in claims]
        return self._point_at(uf, fars, [n for n in fars if n != pin] or fars)

    def _point_name(self, uf: _UnionFind, nodes: list[int], pins: list[int] | None = None) -> str:
        """Return the name of the point of *nodes*, or the first of *pins* when it has none."""
        return _name_at(self._point_at(uf, nodes, pins))

    def _point_at(
        self, uf: _UnionFind, nodes: list[int], pins: list[int] | None = None
    ) -> Node | Point:
        """Return what names the point of *nodes*, or the first of *pins* when nothing does."""
        roots = {uf.find(n) for n in nodes}
        named = [
            n for n in self.nodes if n.kind in ("rail", "supply") and uf.find(n.index) in roots
        ]
        if named:
            return min(named, key=lambda n: (n.kind != "rail", n.key))
        points = [p for p, node in self.col.bound if p.name and uf.find(node) in roots]
        if points:
            return min(points, key=lambda p: p.name or "")
        return min((self.nodes[n] for n in pins or nodes), key=lambda n: n.key)

    def text(self, node: int) -> str:
        return self.nodes[node].text

    def _standing(self) -> tuple[list[Connection], dict[int, tuple[str, ...]]]:
        """Return the connections without the lost claims, and the pins each run still links."""
        standing: list[Connection] = []
        for c in self.kept:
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
        uf = self._united(points)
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

    def _united(self, connections: list[Connection]) -> _UnionFind:
        """Return the groups of nodes that *connections* join.

        The Source pins that a device joins inside are in one group too.
        """
        uf = _UnionFind(len(self.nodes), self.joined)
        for c in connections:
            uf.union(c.a, c.b)
        return uf

    def _mounted_alone(
        self, standing: list[Connection], spared: Container[int], idle: set[int]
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
        type declares one spare, when one is on the unused side of a
        changeover contact, or when one is a connector pin with nothing
        plugged into it (`Collected.empty`), or a flying lead of a pre-made
        cable that no wire lands on (`_wires`). Mounting and the `Joins` of a
        mounted device carry this to the other pins, even when that device
        is also a host.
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
        uf = self._united([c for c in standing if c.kind in inside])
        mounts = [c for c in standing if c.kind == "mount"]
        mounted_ids = {id(self.nodes[c.b].device) for c in mounts}
        mounted = self._united(
            [
                c
                for c in standing
                if c.kind == "mount"
                or (c.kind == "join" and id(self.nodes[c.a].device) in mounted_ids)
            ]
        )
        wired = {uf.find(n) for c in standing if c.kind not in inside for n in (c.a, c.b)}
        wired |= {uf.find(n) for n in col.ports}
        open_sides = _open_sides(self.project, col)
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
        self, uf: _UnionFind, mounts: list[Connection]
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
        uf = self._united([c for c in standing if c.kind == "mount"])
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

    def _hooked_up(self, ends: set[int], rows: Iterable[Element], uf: _UnionFind) -> set[int]:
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

    def _firm(self, connections: list[Connection], uf: _UnionFind) -> set[int]:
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
        uf = self._united([*points, *joins])
        same = self._united([*points, *(c for group in groups for c in group.joins)])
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
        self, tied: list[int], own: list[int], uf: _UnionFind, targets: set[int]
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
        self, rets: list[Ret], own: list[int], pinned: dict[int, list[PinDecl]], uf: _UnionFind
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

    def _ret_conflict(self, rets: list[Ret], uf: _UnionFind, source: int | None) -> None:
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

    def _by_point(self, rets: list[Ret], uf: _UnionFind) -> dict[int, list[Ret]]:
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

    def _ret_name(self, rets: list[Ret], uf: _UnionFind) -> str:
        """Return the name of the one point that *rets* name."""
        return self._point_name(uf, [n for r in rets for n in (r.connection.a, self._ret_pin(r))])

    # ── wires and points ────────────────────────────────────────────────

    def _drawn(self, standing: list[Connection], uf: _UnionFind) -> list[Connection]:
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

    def _wires(
        self, standing: list[Connection], run_pins: dict[int, tuple[str, ...]], uf: _UnionFind
    ) -> tuple[
        dict[int, int], list[tuple[Connection, Connection | None]], list[tuple[Connection, int]]
    ]:
        """Return each point root's first wire index, the wires in source order, and `wire_of`.

        Each wire comes with the connection that the rows draw, or None when
        that is the wire itself. They differ when an end of the connection is
        a mounted plug pin. A plug pin carries no wire, so the wire lands on
        the socket pin under it. When the flying lead of a pre-made cable
        plugs in at the same place, the wire lands on that lead instead
        (`_leads`). So does a wire that a row lands on the place itself, such
        as on the bank `BOX1.P` or the terminal `BOX1["3.4"]`, because the
        lead is the only conductor there. A second wire on that lead is then
        `screw-full`. `wire_of` lists each
        connection that draws a wire, with the wire's index. A connection
        that repeats a wire's ends draws that wire.
        """
        # The socket pin under each mounted plug pin.
        seat: dict[int, int] = {}
        for c in standing:
            if c.kind == "mount":
                seat.setdefault(c.b, c.a)
        self._leads(standing)
        repeats = self._repeats(standing, run_pins, uf, seat)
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
            wire = _seated(c, self._land_on)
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
        return first, wires, wire_of

    def _repeats(
        self,
        standing: list[Connection],
        run_pins: dict[int, tuple[str, ...]],
        uf: _UnionFind,
        seat: Mapping[int, int],
    ) -> set[int]:
        """Return the ids of the rows and `.pin()`s that the links of a jumpered run make already.

        The links bring the circuit only if the run's own feed wire does. In a
        loop, that wire leads back to the run. A row or `.pin()` is then the one
        wire that feeds the loop, and it is no repeat. A row that ends on a
        mounted plug pin ends on the socket pin under it (*seat*), such as a
        row to a relay's contact in a base whose links feed that screw.
        """
        fed = self._link_fed(standing, run_pins)
        found = {id(c): c for c in standing if c.kind in ("row", "pin") and _down(c.b, seat) in fed}
        names: dict[tuple[int, str], int] = {}
        piece = _UnionFind(len(self.nodes), self.joined)
        for c in standing:
            for n in (c.a, c.b):
                piece.union(n, names.setdefault(self._end(n, uf), n))
            if id(c) not in found and not is_bond(self.col, c):
                piece.union(c.a, c.b)

        # A wire from a terminal of a bank sorts before a wire from the bank's bar, because the
        # collector makes a bank's terminal nodes before its bar.
        for c in sorted(found.values(), key=lambda c: (self.nodes[c.b].key, self.nodes[c.a].key)):
            if piece.find(c.a) != piece.find(c.b) and not is_bond(self.col, c):
                piece.union(c.a, c.b)
                del found[id(c)]
        return set(found)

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

    def _end(self, n: int, uf: _UnionFind) -> tuple[int, str]:
        """Return a key that is the same for two nodes that are one end of a wire.

        Supply names with one text on one point are one end.
        """
        node = self.nodes[n]
        return (uf.find(n), node.text) if node.kind == "supply" else (n, "")

    def _wire_node(self, c: Connection) -> int:
        """Return the end of *c* whose point names the wire: the earth end of a bond.

        Between two earth rails, that is the rail that the row ends on.
        """
        if is_bond(self.col, c) and c.b in self.col.earth:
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
        keys: dict[int, list[PinId]] = {}
        rank: dict[PinId, tuple[int, int]] = {}
        for order, (key, node) in enumerate(self.lock_nodes.items()):
            rank[key] = (self.lock.lines.get(key, 0), order)
            if node is not None:
                keys.setdefault(node, []).append(key)
        points: list[ModelPoint] = []
        point_of: dict[int, int] = {}
        for index, root in enumerate(roots):
            nodes = tuple(sorted(members[root], key=lambda n: self.nodes[n].key))
            for n in nodes:
                point_of[n] = index
            point_of |= {n: index for n, bar in col.bars.items() if bar in nodes}
            wired = root in first_wire
            hits = [
                (key, self.lock.numbers[key])
                for n in (nodes if wired else ())
                for key in keys.get(n, ())
            ]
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
                    hits=tuple(sorted(hits, key=lambda h: rank[h[0]])),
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

    def _bonds(self, standing: list[Connection], point_of: dict[int, int]) -> list[Bond]:
        bonds: dict[tuple[int, int], Bond] = {}
        earth = self.col.earth
        for c in standing:
            if not is_bond(self.col, c):
                continue
            earth_node, other = (c.b, c.a) if c.b in earth else (c.a, c.b)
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
    uf = _UnionFind(len(col.nodes), {})
    for c in joins:
        uf.union(c.a, c.b)
    groups: dict[tuple[int, bool], set[int]] = {}
    for n in {n for c in joins for n in (c.a, c.b)}:
        if col.nodes[n].source:
            groups.setdefault((uf.find(n), col.nodes[n].minus), set()).add(n)
    return {n: min(same) for same in groups.values() if len(same) > 1 for n in sorted(same)}


def _closed(col: Collected, ties: _UnionFind) -> list[_Group]:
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


def _inside(c: Connection) -> bool:
    """Say whether a device or a strip makes *c* itself: mounting, a jumper, a `Joins` or a bar."""
    return c.kind in ("mount", "jumper", "join", "bar")


def _place(where: Where) -> tuple[str, int]:
    return (where.file, where.line)


def _spot(where: Where) -> tuple[str, int, int]:
    return (where.file, where.line, where.col)


def _tied(ties: list[Connection], joined: Mapping[int, int]) -> dict[int, list[int]]:
    """Return each pin that *ties* connect, mapped to its group of tied pins, lowest first.

    The *joined* Source pins are tied to each other too.
    """
    ends = [(c.a, c.b) for c in ties] + list(joined.items())
    uf = _UnionFind(max((max(pair) for pair in ends), default=-1) + 1, joined)
    for a, b in ends:
        uf.union(a, b)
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
            # A key that is on the point names a pin, and that pin prints as the key.
            node = model.lock_nodes[key]
            assert node is not None, key
            point.anchor = model.pin_id(node)
    # A number is never used again, and a gap is never filled. Otherwise one number could
    # stand on the markers of two wires in the history of one panel. The lock has the highest
    # number of the earlier builds, because a row or the lock may not have it any more.
    used = [label.text for label in model.collected.labels]
    used += list(model.lock.numbers.values())
    highest = max([model.lock.highest_used, *map(counted, used)])
    model.highest_used = highest
    # The page prints the name of a rail and of a supply output on its wires, as it prints a number.
    names = {node.text for node in nodes if node.kind in ("rail", "supply")}
    for point in model.points:
        if point.wired and point.name is None:
            highest += 1
            while str(highest) in names:
                highest += 1
            point.name, point.origin, point.where = str(highest), "derived", None
            point.anchor = _anchor(model, point)
            if point.anchor is not None:
                # The lock can't hold a number with no anchor, so each build derives it again.
                # If the lock counted it, the number would rise at each build.
                model.highest_used = highest


def _name_at(at: Node | Point) -> str:
    """Return how findings write *at*, a node or a point with a name."""
    return at.text if isinstance(at, Node) else at.name or ""


def _anchor(model: Model, point: ModelPoint) -> PinId | None:
    """Return the pin that keys the point's number in the lock.

    It is the pin end of the point's first wire. A wire between two terminals
    has no pin end, so the first wire that has one counts. A pin whose name
    has a colon is skipped, because the lock can't key an entry by it
    (`ids.keyable`). When no pin is left, the point has no anchor, and the
    lock holds no number for it.
    """
    for wire in model.wires if point.wired else []:
        for node in (wire.connection.a, wire.connection.b):
            on_point = model.point_of.get(node) == point.index
            if on_point and model.collected.nodes[node].kind == "pin":
                pin = model.pin_id(node)
                if keyable(pin):
                    return pin
    return None


def _spread(
    uf: _UnionFind, start: set[int], leads: list[tuple[int, int]], ends: set[int]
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


def _open_sides(project: RecordedProject, col: Collected) -> set[int]:
    """Return the pins of each changeover contact on the side that no row uses."""
    open_sides: set[int] = set()
    feeds = {id(el) for el in col.feeds}
    through = [el for el in col.uses if id(el) not in feeds]
    used_sides = {(id(el.device), el.part, el.nc) for el in [*through, *col.starts]}
    # A feed() lands on the common of a changeover contact, and power() says which
    # side is used. With no power() on the part, the side that feed() names counts.
    chosen = {(rec_id, part_name) for rec_id, part_name, _ in used_sides}
    used_sides |= {
        (id(el.device), el.part, el.nc)
        for el in col.feeds
        if (id(el.device), el.part) not in chosen
    }
    for rec_id, part_name, nc in used_sides:
        rec = next(d for d in project.devices if id(d) == rec_id)
        part = rec.parts.get(part_name or "")
        if isinstance(part, Contact) and part.poles and part.nc:
            used = {p.name for pole in (part.nc if nc else part.poles) for p in pole}
            other = {p.name for pole in (part.poles if nc else part.nc) for p in pole}
            open_sides.update(col.pin(rec, name) for name in other - used)
    return open_sides


def _spares(model: Model, idle: set[int]) -> list[NodeId]:
    """Return the ids of the pins left with no wire on purpose, in device and pin order.

    A pin that only a join inside its device connects is a spare, and so
    is each pin of *idle* (`_idle_contacts`).
    """
    col = model.collected
    other_sides = _open_sides(model.project, col) | idle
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
            if joined or node in model.spared or spare or node in other_sides:
                spares.append(model.id(node))
    return spares
