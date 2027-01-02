"""Hold what `ferrule.connect.collect()` finds in a recorded project, as plain data.

`Collected` lists the nodes and the connections between them. A node is a
device pin, a rail, a terminal or bank of a strip, a core of a cable, or the
name of a labeled supply output. A connection joins two nodes and says what
asked for it: a row, a `.pin()`, a supplied link, mounting, a jumper that a
device type declares, pins that a type joins inside the device, or a bar
across the terminals of a strip.

The collector fills these classes, except `Collected.grounds` and
`Collected.groundable`, which the resolver fills in. The steps that resolve
and check a drawing read them. `JOINING` says how the resolver treats each
kind of connection.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass, field
from functools import cached_property
from typing import Literal

from ferrule.declare import Rail
from ferrule.details import Detail, LineValues, Value
from ferrule.findings import Finding, Where
from ferrule.grammar import Or
from ferrule.ids import NodeId
from ferrule.parts import Jumper
from ferrule.project import DeviceRec, Element, Ground, PinDecl, Point, PowerBlock, SheetBlock

NodeKind = Literal["pin", "rail", "supply", "terminal"]


Kind = Literal[
    "row", "or", "ret", "supply", "pin", "feed", "link", "mount", "jumper", "join", "bar"
]


JOINING: dict[Kind, Literal["tie", "drawn", "judged"]] = {
    "mount": "tie",
    "jumper": "tie",
    "bar": "tie",
    "row": "drawn",
    "or": "drawn",
    "supply": "drawn",
    "pin": "judged",
    "feed": "judged",
    "link": "judged",
    "join": "judged",
    "ret": "judged",
}
"""How the resolver treats each kind of connection.

- `"tie"`: a device, its mounting or a bar joins two nodes. The connection stands.
- `"drawn"`: the rows join two nodes. The connection stands, unless it is a row
  that brings a circuit to the line side of a part or to a terminal
  (`Connection.line`). The resolver judges those rows.
- `"judged"`: the connection stands only if a step of the resolver keeps it.
"""


DRAWN: frozenset[Kind] = frozenset(kind for kind, how in JOINING.items() if how != "judged")
"""The kinds of connection that the drawing makes itself, as opposed to a `.pin()`."""


@dataclass(frozen=True, eq=False)
class Node:
    """A place where a connection can end.

    `kind` is `"pin"` for a device pin, `"rail"` for a Rail, `"supply"` for the
    name of a labeled supply output, such as 24vdc on PWS1:+, and `"terminal"`
    for a terminal or a bank of a strip, such as TB4:9 or TB2:P, and for a
    core of a cable, such as CBL3:BN. `id` says what the node is, and `text`
    is how the wire list writes it. `shown` is how a finding writes it. The two
    differ for a plug pin in a socket whose screws have other numbers
    (`DeviceRec.screw_id`). `source` is True for a rail and for
    a pin of a Source part. `minus` is True for a pin of a Source part
    declared with `minus=True`. A supply node is not a source itself, because the
    pin it names is one. `supply_of` is that pin's node. `where` is the
    rail's declaration, or the first place in the files that names the supply.

    `location` is the name of the location of a pin's device, of a terminal's strip, of the
    `Location` block that declares a rail, or of the device whose output a supply names. It is
    empty for a core, which runs from one end of its cable to the other, and for a rail outside
    every block. `Ends.location()` (ends.py) looks at the Source pins of such a rail.

    `index` is the node's place in `Collected.nodes`. The pins come first,
    by device tag and then in the order of the device type's pins. The rails
    follow by name, then the terminals of the strips and the cores of the
    cables by tag. The order of the declarations changes none of these
    places. The collector makes a supply node while it reads the rows, so
    the supply nodes come after all the others.
    """

    index: int
    kind: NodeKind
    id: NodeId
    device: DeviceRec | None = None
    pin: str | None = None
    rail: Rail | None = None
    source: bool = False
    minus: bool = False
    supply_of: int | None = None
    where: Where | None = None
    location: str = ""

    @cached_property
    def text(self) -> str:
        return str(self.id)

    @property
    def shown(self) -> str:
        """The text that a finding prints. `text` is the id, which can be a relay's pin over a screw."""
        if self.device is None or self.pin is None:
            return self.text
        return self.device.pin_text(self.pin)

    @property
    def key(self) -> tuple[int, int, str]:
        """A sort key that does not depend on the order of the rows or the declarations.

        A supply node sorts just after the pin that it names.
        """
        if self.supply_of is not None:
            return (self.supply_of, 1, self.text)
        return (self.index, 0, self.text)


@dataclass(frozen=True)
class Place:
    """A place in the drawing file that puts an end of a wire on a sheet.

    `kind` says what the place is:

    - `"row"`: a `power()` call, a `wire()` header or a `load()`, `sense()`
      or `feed()`, which `where` points at.
    - `"ret"`: a block's `ret=`.
    - `"pin"`: a `.pin()`, which `decl` holds. A declaration is on no sheet.
    - `"as"`: the `wire()` block whose `as` names the point that the end
      is on, when a row, a `ret=` or a `.pin()` starts from that name.

    `sheet` is the sheet that holds the place, or None for a `.pin()`.
    """

    kind: Literal["row", "ret", "pin", "as"]
    sheet: SheetBlock | None
    where: Where
    decl: PinDecl | None = None


@dataclass(frozen=True, eq=False)
class Connection:
    """Two nodes that something in the drawing file joins.

    `kind` says what asked for the connection:

    - `"row"`: a row lands a line on a pin.
    - `"or"`: an `Or` joins the end of one branch to the end of another.
    - `"ret"`: a block's `ret=` lands a Return pin of a part that a row in
      the block ends on. `where` is where `ret=` writes its point.
    - `"supply"`: a labeled supply output feeds its supply node.
    - `"pin"`: a `.pin()` connects a pin to its point.
    - `"feed"` and `"link"`: a `jumpered=True` declaration's feed wire, and a
      supplied link between two adjacent pins.
    - `"mount"`: fitting joins a pin of an attachment point to its host's.
    - `"jumper"`: a jumper that a device type declares (`Jumper`).
    - `"join"`: two pins that a device type lists in a `Joins`. The resolver
      decides whether it stands.
    - `"bar"`: the bar of a bank joins one terminal of it to the rest, or a comb
      joins the bars of two banks.

    A wire runs from `a` to `b`. `sheet` is the sheet of the row that asks
    for the connection, or None for a declaration. `order` is the position
    in source order. `decl` is the `.pin()` that asked for a pin, feed or
    link connection.
    `fed` is True for a row that lands on the fed side of a symmetric
    contact, when a `.pin()` chose that side. `element` is the part that a
    row lands on. `line` is True for a row that lands on the line side of a
    Through part, in a `wire()` header or in a `feed()`. It is also True for
    a row that lands on a terminal, unless the row comes from a terminal.
    `screw` is True when `a` is a screw that a `power()`, a `ret=` or a
    `.pin()` names, as in `L1["X1"]`. The wire then starts at the screw, and
    something else must connect the screw (screws.py). `row_or` is the number of the outermost
    `Or` that made the connection, or None if no `Or` made it. Each use of
    an `Or` gets its own number. `a_by` and `b_by` are the elements that
    name a whole bank at each end, such as `TB1.P`. The build picks a
    terminal of the bank for the wire. The built part for that element
    lists the terminal. They are None at an end that is not a bank named
    whole. `joins` is the `Or` whose branches an `"or"` connection joins.
    It is None on every other connection. `ground` is the `feed(PE)` that
    lands a row on an earth rail, and `b` is then the rail. `windows`
    lists the elements that name the windows that the wire passes through.
    `chain` is set when a row in a `chain()` starts with this connection. It has the
    number of the block, that of the line in the row, and the place of the row in the file.
    The collector leaves `a` at the start of the block. The resolver starts each later row at the
    screw of the row before, and `first` is then the connection of the first row.
    """

    kind: Kind
    a: int
    b: int
    where: Where
    sheet: SheetBlock | None
    order: int
    decl: PinDecl | None = None
    fed: bool = False
    element: Element | None = None
    line: bool = False
    screw: bool = False
    row_or: int | None = None
    a_by: Element | None = None
    b_by: Element | None = None
    joins: Or | None = None
    ground: Ground | None = None
    place: Place | None = None
    a_as: Place | None = None
    b_as: Place | None = None
    windows: tuple[Element, ...] = ()
    chain: tuple[int, int, int] | None = None
    first: Connection | None = None


@dataclass(frozen=True)
class Label:
    """A wire number written on a part, on the node of the line that leaves it."""

    node: int
    text: str
    where: Where
    order: int


@dataclass(frozen=True)
class SupplyLine:
    """One line of a supply: a rail of a `Rail.supply()`, or a pin of a supply output.

    `supply` names every line of the supply, so it is the same on two lines
    of one supply. `neutral` is True when the last of them is a neutral.
    """

    name: str
    supply: tuple[str, ...]
    neutral: bool = False


@dataclass(frozen=True)
class Detailed:
    """A detail that a row states for the point of a node, such as a color or a size.

    `written` is the keyword that states it. `line` is the pin of a supply
    output, where the detail goes on past contacts and fuses. It is None on
    a contact or another part that a line leaves. `wire_details.py` decides
    which wires the detail then covers.
    """

    node: int
    detail: Detail
    value: Value
    written: LineValues
    line: SupplyLine | None


@dataclass(frozen=True, eq=False)
class Run:
    """The pins of a `jumpered=True` declaration that its supplied links join.

    `pins` are in link order. `feed` is the pin the feed wire lands on: the
    pin written first. `group` is the device's link group that holds them.
    `screw` is True when `target` is a screw that the declaration names.
    `by` is the element that names a whole bank as the target, or None.
    `named` is the place of the `as` name that the target is, or None.
    """

    decl: PinDecl
    target: int
    feed: str
    pins: tuple[str, ...]
    group: tuple[str, ...]
    order: int
    screw: bool = False
    by: Element | None = None
    named: Place | None = None


@dataclass(frozen=True, eq=False)
class AddedJumper:
    """A jumper that a device type declares, with the nodes of its two ends.

    `device` declares it, and `name` is its attribute on the type. `owner`
    is the device whose option `when` reads, the host of `device`.
    """

    device: DeviceRec
    name: str
    jumper: Jumper
    a: int
    b: int
    owner: DeviceRec | None


@dataclass(frozen=True, eq=False)
class Ret:
    """A wire that a block's `ret=` asks for, from its point to a Return pin.

    `connection` runs from the point to the pin. `supply` is the connection
    that names the supply output, when `ret=` names a labeled one. The build
    adds neither until the resolver has decided that the wire lands.
    """

    connection: Connection
    supply: Connection | None = None


@dataclass
class Collected:
    """Everything the first pass collected.

    `pins` maps a device and pin name to its node. `bound` lists each name
    that `as` gave a line, with the node of that line. `begins` maps the id of
    each `power()` block to a list for each of its sources. The list holds the
    node that each line of the source starts from, or None for a line that the
    pass could not resolve. `uses` lists the
    Through parts that a `wire()` header or a `feed()` names, in source order.
    `feeds` lists those that a `feed()` names. `starts` lists the fed parts
    that a `power()` starts from. `failed_starts` lists the parts that a
    `power()` names and can't start from, which have a finding. `passes`
    lists, for each part in `uses` and `starts`, the node where a line enters
    it and the node where that line leaves it. `steps` lists each pole that
    a line of a pass runs through, as the node where the line enters the pole
    and the node where it leaves it. A line that runs on through a jumper or
    mounting runs through several poles. `poles` lists the line pin and
    the load pin of each pole of every Through part, on its NO side and on its
    NC side. `endpoints` lists the parts that a `load()` or `sense()` ends a
    row on. `used` holds the ids of the devices that a row, a `.pin()`, a
    cable or mounting uses. `ports` holds the pin nodes that a cable joins.
    `unresolved` holds the pin nodes next to a part that the pass could not
    resolve, so that one mistake is not reported again as unconnected pins.
    `earth` holds the nodes of the rails that `Rail.earth()` declares.
    `effective` maps a declaration's id to the pins it connects once labels
    have overridden its pin functions. `jumpers` lists the jumpers that the
    build adds. `crossed` holds the pairs of pins where a row's line runs on
    through a jumper or mounting, from one pole to the next. The row whose
    line crosses the pair lands on neither pin. `rets` lists the wires that
    `ret=` asks for, which are not in `connections`. `fits` holds the ids of
    the devices whose plugs are in sockets, with no mistake in their
    mounting. `unmounted` holds the ids of the devices that a mistake in
    mounting drops. `empty` holds the socket pins of a connector whose
    number the plug in it lacks, such as the WH lead of a cordset on a
    3-wire sensor. They are spare.
    `terminals` holds the nodes of the terminals and banks of the strips, and
    of the cores of the cables. In the lists below, a terminal may also be a
    core, unless the text says otherwise.
    `lands` lists the terminals that a `feed()` or a `wire()` header names.
    `taps` lists those that a `power()`, a `ret=` or a `.pin()` starts from.
    `screws` lists the device screws that one of these starts from.
    `windows` lists each element that names the window of a sensor in a
    `wire()` header.
    `limits` maps the node of each separate terminal to the number of wires
    that it accepts. A core has no limit, which is
    written as infinity.
    `bars` maps the node of each terminal of a bank to the node of the bank's
    bar, such as TB2:P. A row that names the bank and no terminal lands on the
    bar, and the build picks the terminal.
    `paths` maps the id of each Element that a row, a `power()`, a `ret=`
    or a `.pin()` names to the nodes of the part that each of its lines
    uses, in the order that current flows. A line through a pole is the
    pole's line pin and then its load pin, and the same for each further
    pole that a jumper or mounting runs the line through. A line that ends
    on a load runs on to all the load's Return pins, so when two lines of
    one load share a Return pin, each line lists it. In a row of two lines,
    the Return pin of a load can be the end of the second line, and only that
    line then lists it (`Load.lands`). A part that the pass could not resolve
    has no entry.
    `detailed` lists what each `color=`, `gauge=` and `kind=` in a row states,
    on a part that a line leaves or on a supply output. The details of a rail
    are on the rail (`Rail.details`), and those of a `.pin()` on its `PinDecl`.
    `drawn` maps each node of those paths to the places on a sheet that
    name it: a `power()`, a `wire()` header or an end. A `ret=` draws a
    name of its point, and no pin, so it is not one of them.
    `branch_ends` maps the id of an `Or` and the index of one of its
    branches to the nodes where that branch ends, a list for each line. A
    line lists more than one node when the branch is an `Or` whose ends on
    that line are separate terminals, which the `Or` around it joins. A
    node is None on a line that the pass could not resolve.
    `leaving` maps the id of an `Or` to the nodes that its lines leave from.
    The wires that join the other ends of its branches end there.
    `meets` maps the id of an `Or` to the node that each of its lines leaves
    from, or None for a line that no end of a branch reaches. When the ends
    of a line are separate terminals that the `Or` around it joins, the node
    is the one where that `Or` joins them. It is None when that `Or` leaves
    the branch out. `apart` maps the id of an `Or` that ends a branch of
    another to the lines whose ends it does not join, because they are
    separate terminals. The `Or` around it joins them.
    `grounds` lists the `order` of each connection of a `feed(PE)` that bonds
    a supply to earth. `groundable` holds the output pins that a panel may
    connect to earth. `at_ground_terminals` lists the `order` of each
    `.pin()` that lands such an output on a ground terminal. Each is None
    until the resolver has worked it out.
    """

    nodes: list[Node] = field(default_factory=list)
    pins: dict[tuple[int, str], int] = field(default_factory=dict)
    connections: list[Connection] = field(default_factory=list)
    labels: list[Label] = field(default_factory=list)
    detailed: list[Detailed] = field(default_factory=list)
    runs: list[Run] = field(default_factory=list)
    bound: list[tuple[Point, int]] = field(default_factory=list)
    begins: dict[int, list[list[int | None]]] = field(default_factory=dict)
    uses: list[Element] = field(default_factory=list)
    feeds: list[Element] = field(default_factory=list)
    starts: list[Element] = field(default_factory=list)
    failed_starts: list[Element] = field(default_factory=list)
    passes: list[tuple[Element, int, int]] = field(default_factory=list)
    steps: list[tuple[int, int]] = field(default_factory=list)
    poles: list[tuple[int, int]] = field(default_factory=list)
    endpoints: list[Element] = field(default_factory=list)
    used: set[int] = field(default_factory=set)
    ports: set[int] = field(default_factory=set)
    unresolved: set[int] = field(default_factory=set)
    earth: set[int] = field(default_factory=set)
    effective: dict[int, tuple[str, ...]] = field(default_factory=dict)
    jumpers: list[AddedJumper] = field(default_factory=list)
    crossed: set[frozenset[int]] = field(default_factory=set)
    rets: list[Ret] = field(default_factory=list)
    fits: set[int] = field(default_factory=set)
    unmounted: set[int] = field(default_factory=set)
    empty: set[int] = field(default_factory=set)
    terminals: set[int] = field(default_factory=set)
    lands: list[tuple[Element, int, Literal["feed", "wire"]]] = field(default_factory=list)
    taps: list[tuple[Element, int]] = field(default_factory=list)
    screws: list[tuple[Element, int]] = field(default_factory=list)
    windows: list[Element] = field(default_factory=list)
    limits: dict[int, float] = field(default_factory=dict)
    bars: dict[int, int] = field(default_factory=dict)
    paths: dict[int, list[tuple[int, ...]]] = field(default_factory=dict)
    drawn: dict[int, set[Place]] = field(default_factory=dict)
    branch_ends: dict[tuple[int, int], list[list[int | None]]] = field(default_factory=dict)
    leaving: dict[int, set[int]] = field(default_factory=dict)
    meets: dict[int, list[int | None]] = field(default_factory=dict)
    apart: dict[int, set[int]] = field(default_factory=dict)
    grounds: frozenset[int] | None = None
    groundable: frozenset[int] | None = None
    at_ground_terminals: frozenset[int] | None = None
    findings: list[Finding] = field(default_factory=list)

    def begun(self, block: PowerBlock) -> list[int | None]:
        """Return the node that each line of *block* starts from, as `begins` holds them."""
        return [line for lines in self.begins[id(block)] for line in lines]

    def ret_block(self, blocks: Sequence[PowerBlock]) -> PowerBlock | None:
        """Return the block whose `ret=` applies inside *blocks*, innermost first, or None.

        That is the innermost block that writes `ret=`. A block that starts
        several lines does not inherit `ret=` from the blocks around it.
        """
        for block in blocks:
            if block.ret_at is not None:
                return block
            if len(self.begun(block)) != 1:
                return None
        return None

    def bar(self, node: int) -> int:
        """Return the bar of the bank that *node* is a terminal of, or *node* itself."""
        # The bar ties the terminals of a bank into one place. A step that asks what a wire
        # joins, or whether two wires repeat each other, reads each end through the bar.
        # A row may name the bank or one of its terminals. Without the bar, these steps would
        # count one bank as several places.
        return self.bars.get(node, node)

    def same_place(self, a: int, b: int) -> bool:
        """Say whether *a* and *b* can be one place: one node, or a terminal and its bank's bar."""
        return a == b or self.bars.get(a) == b or self.bars.get(b) == a

    def dropped(self, rec: DeviceRec) -> bool:
        """Say whether a mistake in mounting dropped *rec*, so that it joins none of its pins."""
        return id(rec) in self.unmounted

    def pin(self, rec: DeviceRec, name: str) -> int:
        """Return the node of pin *name* of *rec*."""
        return self.pins[(id(rec), name)]
