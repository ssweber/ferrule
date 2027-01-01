"""Hold what `ferrule.resolve.resolve()` works out from a drawing, as plain data.

`Model` lists the points, the bonds and the wires, and the rows that the
resolver left out. The resolver fills it. The checks read it, and
`ferrule.build` makes the built project from it. Some later steps store their
result in it too, such as `ferrule.volts` in `Model.voltages`.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass, field
from functools import cached_property
from typing import TYPE_CHECKING, Literal

from ferrule.bonds import is_bond
from ferrule.chain import Chain, Stale
from ferrule.collected import Collected, Connection, Label, Node
from ferrule.feeders import Feeders, Joint, Past, Side
from ferrule.findings import Where
from ferrule.ids import NodeId, PinId
from ferrule.lock import Lock
from ferrule.numbering import Claim
from ferrule.places import Ends
from ferrule.project import DeviceRec, PinDecl, Point, RecordedProject, SpareDecl
from ferrule.screws import UnfedScrew
from ferrule.terminals import Picks

if TYPE_CHECKING:
    from ferrule.capacity import GroupCurrents
    from ferrule.checks.series import Ways
    from ferrule.circuit import Circuit, Resistors
    from ferrule.currents import Net
    from ferrule.motors import MotorLoad
    from ferrule.opened import Paths
    from ferrule.protection import Protection
    from ferrule.totals import SupplyTotal
    from ferrule.volts import Voltages
    from ferrule.wire_details import Reach

Origin = Literal["rail", "inline", "lock", "derived"]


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
    paths: frozenset[tuple[Way, ...]]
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
class Way:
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
    `first_wire` is the index of its first wire.
    `as_names` are the names that `as` gave a line on it.
    `hits` are the numbers that the lock has for an end on it, and that no
    other point has, for a point with a wire. The first one comes first by
    the rules of `ferrule.numbering`. `locked` lists the ends in the entry
    that the lock has for the point after `ferrule lock`. It is empty when that
    lock has no number for it.
    """

    index: int
    id: NodeId
    nodes: tuple[int, ...]
    sources: tuple[int, ...]
    rails: tuple[int, ...]
    numbers: tuple[Label, ...]
    first_wire: int | None
    as_names: tuple[str, ...]
    name: str | None = None
    origin: Origin | None = None
    where: Where | None = None
    hits: tuple[str, ...] = ()
    locked: tuple[PinId, ...] = ()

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


@dataclass
class Model:
    """The resolved model: what every check reads, and what the built project is made from.

    `connections` are the connections that stand, in source order. `point_of`
    maps each node on a point to the point's index. `connected` holds the pin
    nodes that a standing connection or a cable reaches, and `wired` the ones
    that a standing connection other than a join reaches, or a cable. Both
    leave out a host's pin that mounting reaches and that still needs a wire.
    `wired` also leaves out such pins when they are spare (`resolve._Resolver._mounted_alone`).
    `drawn_to` holds the pins of `wired` that a connection other than a
    join or a type's jumper reaches, or a cable. A type adds its jumpers,
    such as the link of a transformer's tap, so the drawing can't remove
    one. `drawn_to` also leaves out the pins that mounting leaves spare when
    those jumpers are set aside, such as the poles of an overload whose
    single-phase jumper is their only wire.
    `unresolved` holds pin nodes that a finding already covers. `lock_nodes`
    maps each name that the lock can list to its node (`numbering.lock_nodes`).
    `spared` maps each pin node that `.spare()` names to its declaration.
    `spares` lists the pins left unconnected on purpose. `apart` lists the
    joined pin groups that other connections put on different points.
    `ret_apart` lists the Return pins that get no `ret=` wire, because the
    `ret=`s name different points or the pin is tied to another source.
    `meets` lists the rows that would join two circuits. `paths_meet` lists
    the rows that stand, although they bring different points to a terminal,
    because the points lead back to one wire. `supplies_meet` has the rows that
    stand although parts can join two supplies there, with the sources.
    `outputs_meet` lists the rows that stand and that join two solid-state
    outputs while some contacts are closed. `shared` holds the ids of the
    elements that `feed()` rows from different contactors or soft starters end
    on. `unfed` lists the named screws that nothing else
    connects. `collected` is the drawing without screws (screws.py).
    `picks` are the terminals that the build picked. `joined` maps each
    Source pin that a device joins inside to the first pin of its group,
    such as the second + screw of a supply to the first. `chains` lists the
    chains that the build made (chain.py). `stale_chains`
    maps the screw of each chain entry of the lock that the build could
    not follow to the reason (`chain.Stale`). `wire_of` lists
    each connection that draws a wire, with the wire's index in `wires`. A
    connection that repeats the ends of a wire draws that wire. `fed_twice`
    lists each pin that a row feeds from another place than a `.pin()` does,
    with the row and the connection of that `.pin()` (`resolve._Resolver._fed_rows`).
    When a supplied link feeds the pin, that connection is the feed wire of the
    run, and it ends on another pin. `lead_of`
    maps each mounted plug pin whose wire lands on the flying lead of a
    pre-made cable to that lead (`resolve._Resolver._leads`), such as a sensor's BN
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
    `circuit` holds the poles that `circuit.Circuit.of()` lists, in the same way, and
    `resistors` holds what `circuit.resistors()` decides.
    `ways` holds the ways through loads that `checks.series` finds, in the same way.
    `highest_used` is the highest wire number so far, which `ferrule lock` records.
    `numbers` and `removed` are what those tables of the lock have after
    `ferrule lock`. `claims` lists the ends that each entry of the lock has on each
    point, also when the point has another number. `unmatched` lists the
    numbers of the entries with one end that gave no point its number.
    `ferrule.numbering` fills all five.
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
    lock_nodes: dict[PinId, int]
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
    fed_twice: list[tuple[int, Connection, Connection]] = field(default_factory=list)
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
    circuit: Circuit | None = None
    resistors: Resistors | None = None
    ways: Ways | None = None
    highest_used: int = 0
    numbers: dict[str, tuple[PinId, ...]] = field(default_factory=dict)
    removed: dict[str, tuple[PinId, ...]] = field(default_factory=dict)
    claims: list[Claim] = field(default_factory=list)
    unmatched: list[str] = field(default_factory=list)

    @cached_property
    def feeders(self) -> Feeders:
        """The conductors and the poles of the drawing, followed against the current, for the checks."""
        return Feeders(self.project, self.collected)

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
