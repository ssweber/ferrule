"""Collect every connection that a recorded project asks for, as plain data.

`collect(project)` is the build's first pass. It walks mounting, the rows
sheet by sheet, the `.pin()` declarations and the cables, and returns the
nodes and the connections between them. A node is a device pin, a rail, a
terminal or bank of a strip, a core of a cable, or the name of a labeled
supply output. A connection joins two nodes and says what asked for it: a
row, a `.pin()`, a supplied link, mounting, a jumper that a device type
declares, pins that a type joins inside the device, or a bar across the
terminals of a strip.

Everything that one kind of device does comes from its type's declarations:
faces (`Attach`), jumpers (`Jumper`) and joined pins (`Joins`). The pass
reads them the same way for every type. `ferrule.mount` says which face of
a mounted device takes which face of another.

Collecting joins nothing and decides nothing about points. The order of the
rows changes only the order of the list, which numbering and findings use.
The pass reports the mistakes it finds while it turns rows into
connections: a mounted device that fits no free face or fits in more than
one way, a face that takes two devices, a plug that no device takes, a
part of a block that a row names on the block and not on its host, a row that
brings the wrong number of lines or numbers to a part, a number on the part
that ends a row, a `power()` on a part that no row feeds, and a jumpered
`.pin()` that the device's links can't join.
"""

from __future__ import annotations

import json
import math
from collections import Counter
from collections.abc import Callable, Iterable, Sequence
from dataclasses import dataclass, field, replace
from functools import cached_property
from itertools import groupby, zip_longest
from typing import Any, Literal

from ferrule.declare import Rail
from ferrule.details import Detail, Details, LineValues, Value
from ferrule.device import contact_names, meant_load
from ferrule.findings import Finding, Frame, Level, Where, count, finding, site
from ferrule.grammar import And, Or, code_of, elements
from ferrule.hints import Code, Hint, Words, code_list, spread
from ferrule.ids import (
    BankId,
    CoreId,
    NodeId,
    RailId,
    SupplyId,
    TerminalId,
)
from ferrule.mount import pair
from ferrule.parts import (
    Jumper,
    Load,
    Part,
    Pin,
    Source,
    Terminal,
    Through,
    lone_returns,
    pins_named,
    split_face,
)
from ferrule.project import (
    DeviceRec,
    Element,
    Endpoint,
    Ground,
    Lines,
    PinDecl,
    Point,
    PowerBlock,
    RecordedProject,
    SheetBlock,
    Switched,
    Windows,
    WireBlock,
    colon_finding,
    is_supply,
    lines_code,
    misplaced_detail,
    name_order,
    py_name,
)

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
    is how the wire list writes it. `source` is True for a rail and for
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
    one load share a Return pin, each line lists it. A part that
    the pass could not resolve has no entry.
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
    connect to earth. Each is None until the resolver has worked it out.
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


def collect(project: RecordedProject) -> Collected:
    """Return every node and connection that *project* asks for, in source order."""
    return _Collector(project).run()


# A line is the node that current is on, or None after a part that the pass
# could not resolve.
_Line = int | None


class _Mark(int):
    """A node with a mark that a line keeps until it lands.

    `named` is the place of the `as` name that the line comes from, or
    None. `_connect` sets `Connection.a_as` and `b_as` from it. `windows`
    lists the windows that the line has passed through since it left a pin
    or a terminal. They go to `Connection.windows`.
    """

    named: Place | None = None
    windows: tuple[Element, ...] = ()


class _Screw(_Mark):
    """The node of a screw that a `power()`, a `ret=` or a `.pin()` names.

    A line keeps this mark until it lands, so that `_connect` can set
    `Connection.screw`.
    """


class _Bank(_Mark):
    """The node of a bank that a row, a `power()`, a `ret=` or a `.pin()` names whole.

    `element` is what names it, such as `TB1.P`. A line keeps this mark
    until it lands, and every wire made from the line records the element
    in `Connection.a_by` or `b_by`. The build picks a terminal of the bank
    for each wire.
    """

    element: Element

    def __new__(cls, node: int, element: Element) -> _Bank:
        made = super().__new__(cls, node)
        made.element = element
        return made


def _marked(line: int) -> _Mark:
    """Return a copy of *line* that keeps its marks and can take more of them."""
    match line:
        case _Bank():
            made: _Mark = _Bank(line, line.element)
        case _Screw():
            made = _Screw(line)
        case _:
            made = _Mark(line)
    made.named, made.windows = _as(line), _passed(line)
    return made


def _named(line: _Line, place: Place) -> _Line:
    """Return *line* with the mark of the `as` name at *place*, and its other marks."""
    if line is None:
        return None
    made = _marked(line)
    made.named = place
    return made


def _passed(line: _Line) -> tuple[Element, ...]:
    """Return the windows that *line* has passed through since it left a pin or a terminal."""
    return line.windows if isinstance(line, _Mark) else ()


def _as(line: _Line) -> Place | None:
    """Return the place of the `as` name that *line* comes from, or None."""
    return line.named if isinstance(line, _Mark) else None


def _by(line: _Line) -> Element | None:
    """Return the element that names the whole bank that *line* is on, or None."""
    return line.element if isinstance(line, _Bank) else None


# For each line of a row, the ends that the branches of an `Or` leave on it.
_Ends = list[list[_Line]]
_Item = PowerBlock | WireBlock | Endpoint


class _Collector:
    def __init__(self, project: RecordedProject) -> None:
        self.project = project
        self.out = Collected()
        self.sheet: SheetBlock | None = None
        # `place` is the row, the `ret=` or the `.pin()` being read. `bound_at` maps the id
        # of each `as` name to the place of the block that names it.
        self.place: Place | None = None
        self.bound_at: dict[int, Place] = {}
        self.order = 0
        self.lines: dict[int, list[_Line]] = {}
        self.supplies: dict[tuple[int, str], int] = {}
        # Each call that names a supply output with a colon, with the name (`_supply_name`).
        self.colons: set[tuple[Where, str]] = set()
        self.pending: list[tuple[_Item, list[_Line], SheetBlock | None]] = []
        # `unlisted` lists the added jumpers whose wire no row has listed yet.
        # `jumpered` maps each end of an added jumper to its other ends.
        # `optional` lists the jumpers that each unset option would add.
        self.unlisted: list[AddedJumper] = []
        # `listed` pairs each added jumper that a row lists with the jumper's connection.
        self.listed: list[tuple[AddedJumper, Connection]] = []
        self.jumpered: dict[int, list[int]] = {}
        self.optional: dict[tuple[int, str], list[AddedJumper]] = {}
        self.mounted: dict[int, list[int]] = {}
        # `seated` pairs each plug with the socket that its pins sit in.
        self.seated: list[tuple[DeviceRec, DeviceRec]] = []
        # `above` maps each endpoint to the power blocks around it, innermost
        # first. `loads` lists the rows that end on a load(), with their sheets.
        self.above: dict[int, tuple[PowerBlock, ...]] = {}
        self.loads: list[tuple[Endpoint, Element, Part, SheetBlock | None]] = []
        # `passes` lists each part in a `wire()` header whose device has Return pins that
        # no part holds, such as BU of a 3-wire sensor, with the block and the sheet. Those
        # pins land on the block's ret=. `header` is the `wire()` block
        # whose header is being read.
        self.passes: list[tuple[WireBlock, Element, SheetBlock | None]] = []
        self.header: WireBlock | None = None
        # For each Load that a `no-default` hint names (`_mean`): its input pins, and all of its
        # pins that the finding covers.
        self.meant: list[tuple[set[int], set[int]]] = []
        # `runs` maps each place in a header to it and the places written beside it.
        self.runs: dict[int, list[Element]] = {}
        # `row_or` is the number of the outermost `Or` being read, or None outside an `Or`.
        # `or_count` is the last number given to an `Or`.
        self.row_or: int | None = None
        self.or_count = 0
        # `kept` maps the id of an `Or` to the branches whose ends it joins. A branch
        # that is reported as `bypassed` or dropped after `line-count` is not among them.
        self.kept: dict[int, list[Any]] = {}
        # `fed` holds the line-side nodes that a feed() lands on. When a feed() has
        # a mistake, it also holds every node that the author may have meant.
        # `unfed` lists the parts that a power() names and no feed() lands on.
        self.fed: set[int] = set()
        self.unfed: list[Element] = []
        self.pole_out: dict[int, int | None] = {}
        self.pole_links: list[tuple[int, int]] = []
        # `crossings` maps the node where a line lands on a part to the poles that the line
        # runs through, each as the node it enters by and the node it leaves by (`_exit`).
        self.crossings: dict[int, list[tuple[int, int]]] = {}
        out = self.out
        # The nodes, and the connections that declarations make, follow these orders, which
        # the order of the declarations does not change.
        self.devices = sorted(project.devices, key=DeviceRec.order)
        self.strips = sorted(
            project.strips, key=lambda strip: (name_order(strip._rec.tag), strip.location.name)
        )
        self.cables = sorted(project.cables, key=lambda cable: name_order(cable._rec.tag))
        for rec in self.devices:
            sources = {
                n for part in rec.parts.values() if part.role == "Source" for n in part.pin_names
            }
            minus = {
                n
                for part in rec.parts.values()
                if isinstance(part, Source) and part.minus
                for n in part.pin_names
            }
            for name in rec.pins:
                node = self._node(
                    "pin",
                    rec.pin_id(name),
                    device=rec,
                    pin=name,
                    source=name in sources,
                    minus=name in minus,
                    location=rec.location_name,
                )
                out.pins[(id(rec), name)] = node
        self.rails: dict[int, int] = {}
        for rail in sorted(project.rails, key=lambda rail: name_order(rail.name)):
            self.rails[id(rail)] = self._node(
                "rail",
                RailId(rail.name),
                rail=rail,
                source=True,
                where=rail.where,
                location=rail.location.name if rail.location is not None else "",
            )
            if rail.is_earth:
                out.earth.add(self.rails[id(rail)])
        for strip in self.strips:
            rec = strip._rec
            # The strip lists the terminals of a bank before its bar, so a terminal's node
            # sorts before the bar's node.
            terminals = {n: part for n, part in rec.parts.items() if isinstance(part, Terminal)}
            for name, part in terminals.items():
                made = BankId if part.bank else TerminalId
                node = self._node(
                    "terminal", made(rec.tag, part.pins[0].text), location=rec.location_name
                )
                out.pins[(id(rec), name)] = node
                out.terminals.add(node)
            out.bars |= {
                out.pin(rec, name): out.pin(rec, part.in_bank)
                for name, part in terminals.items()
                if part.in_bank is not None
            }
            out.limits |= {out.pin(rec, name): wires for name, wires in strip._wires.items()}
        for rec in (cable._rec for cable in self.cables):
            for name, core in rec.pins.items():
                node = self._node("terminal", CoreId(rec.tag, core.text))
                out.pins[(id(rec), name)] = node
                out.terminals.add(node)
                out.limits[node] = math.inf
        for decl in project.pin_decls:
            out.effective[id(decl)] = effective_pins(project, decl)
        for rec in self.devices:
            for part in rec.parts.values():
                if isinstance(part, Through):
                    for a, b in part.poles:
                        node = out.pin(rec, a.name)
                        # A pin that starts two poles, such as a form C common, leads nowhere certain.
                        known = node in self.pole_out
                        self.pole_out[node] = None if known else out.pin(rec, b.name)
                        self.pole_links.append((node, out.pin(rec, b.name)))
        # A `.pin()` on a socket pin declares the plug pin in it too. So the side of a
        # relay's contact that a base's `.pin()` feeds is the fed side.
        self.declared = self._with_plugs(
            (id(decl.device), name)
            for decl in project.pin_decls
            if decl.target is not None
            for name in out.effective[id(decl)]
        )
        self.spared = self._with_plugs(
            (id(decl.device), name) for decl in project.spare_decls for name in decl.pins
        )
        for rec in self.devices:
            for part in rec.parts.values():
                if isinstance(part, Through):
                    poles = [*self._poles(rec, part, False), *self._poles(rec, part, True)]
                    out.poles += [(out.pin(rec, a.name), out.pin(rec, b.name)) for a, b in poles]

    def _with_plugs(self, pins: Iterable[tuple[int, str]]) -> set[tuple[int, str]]:
        """Return *pins* and each plug pin that sits in one of them, as device id and pin name."""
        named = set(pins)
        return named | {
            (id(rec), name)
            for rec in self.devices
            for name, (socket, pin) in rec.seats.items()
            if (id(socket), pin) in named
        }

    def run(self) -> Collected:
        project = self.project
        self._mount()
        for strip in self.strips:
            rec = strip._rec
            for a, b in strip._combs:
                self._connect("bar", self.out.pin(rec, a), self.out.pin(rec, b), rec.where)
            for name, part in rec.parts.items():
                if isinstance(part, Terminal) and part.in_bank is not None:
                    bar, node = self.out.pin(rec, part.in_bank), self.out.pin(rec, name)
                    self._connect("bar", bar, node, rec.where)
        for sheet in project.sheets:
            self._find_powers(sheet.body, ())
        hidden = [*project.left_out.pins, *project.left_out.apart]
        # A wire to a pin of a relay lands on the screw of its socket, so that one is hidden too.
        named = [*project.covered, *project.left_out.named]
        covered = {self.out.pin(rec, name) for rec, name in hidden}
        covered |= self._with_mounted(self.out.pin(rec, name) for rec, name in named)
        self.fed |= covered
        for sheet in project.sheets:
            self.sheet = sheet
            self._body(sheet.body, [])
        self._drain()
        self._report_unfed()
        self._returns()
        self.sheet = None
        self.place = None
        for added in self.unlisted:
            # No row uses the jumpered parts, so the jumper is listed with the
            # declaration of the device whose option adds it.
            self._connect("jumper", added.a, added.b, (added.owner or added.device).where)
        self.unlisted = []
        for decl in project.pin_decls:
            self.place = Place("pin", None, decl.where, decl)
            self._declaration(decl)
        self.place = None
        for cable in self.cables:
            for end in cable.ends or ():
                part = self._part(end) if isinstance(end, Element) else None
                if isinstance(end, Element) and part is not None:
                    self.out.used.add(id(end.device))
                    for name in part.pin_names:
                        self.out.ports.add(self.out.pin(end.device, name))
        for rec in self.devices:
            for group in rec.joins:
                for a, b in zip(group, group[1:], strict=False):
                    self._connect("join", self.out.pin(rec, a), self.out.pin(rec, b), rec.where)
        self.out.unresolved |= covered
        wired = {n for c in self.out.connections if c.kind != "mount" for n in (c.a, c.b)}
        for ins, pins in self.meant:
            # A load that another row connects is not the one that the mistake left open.
            if not ins & wired:
                self.out.unresolved |= pins
        # The end of the wire of a point that only a left-out statement uses connects
        # nothing that the build can tell.
        for point in project.left_out.points:
            self._unresolved(self.lines.get(id(point), []))
        left_out = project.left_out
        named = [*project.named, *left_out.devices, *left_out.entries]
        self.out.used.update(id(rec) for rec in named)
        # Rows name a block's parts on the bottom of its stack, so using one device of a
        # stack uses every device of it.
        used = {id(rec.named_on or rec) for rec in project.devices if id(rec) in self.out.used}
        self.out.used.update(id(rec) for rec in project.devices if id(rec.named_on or rec) in used)
        # A row that names a relay lands on the screws of its socket, so a plug in use puts
        # the socket that its pins sit in to use too, under a tag of its own as well.
        for plug, socket in self.seated:
            if id(plug) in self.out.used:
                self.out.used.add(id(socket))
        return self.out

    def _with_mounted(self, nodes: Iterable[int]) -> set[int]:
        """Return *nodes* with each pin that mounting joins to one of them."""
        found: set[int] = set()
        todo = [*nodes]
        while todo:
            node = todo.pop()
            if node not in found:
                found.add(node)
                todo += self.mounted.get(node, ())
        return found

    # ── nodes and connections ───────────────────────────────────────────

    def _path(self, el: Element, paths: list[tuple[int, ...]]) -> None:
        """Record the nodes of each line of *el*, and that the place being read names them."""
        self.out.paths[id(el)] = paths
        # A `ret=` draws a name of its point, and no pin.
        if self.place is not None and self.place.kind == "row":
            for node in {node for path in paths for node in path}:
                self.out.drawn.setdefault(node, set()).add(self.place)
                # A plug pin that prints as the socket pin under it draws that screw too.
                for screw in self._screws_under(node):
                    self.out.drawn.setdefault(screw, set()).add(self.place)

    def _screws_under(self, node: int) -> list[int]:
        """Return the socket pins under the plug pin *node* that have its id, from the top down."""
        found: list[int] = []
        made = self.out.nodes[node]
        rec, name = made.device, made.pin
        while rec is not None and name is not None and (seat := rec.seats.get(name)) is not None:
            socket, pin = seat
            under = self.out.pins.get((id(socket), pin))
            if under is None or self.out.nodes[under].id != made.id or under in found:
                break
            found.append(under)
            rec, name = socket, pin
        return found

    def _node(self, kind: NodeKind, made: NodeId, **fields: Any) -> int:
        index = len(self.out.nodes)
        self.out.nodes.append(Node(index, kind, made, **fields))
        return index

    def _supply_name(self, el: Element, text: str) -> None:
        """Warn when *text*, the name that *el* gives a supply output, has a colon.

        The warning is added once for each call that writes the name. The
        check runs here, where the verb of the row is known. A bare supply
        name, such as `PS("W:1")`, names an output only where it means the
        device's Source part for that verb. The hint's example names only
        the part, such as `.pos("R2A1")`. It leaves out the device, because
        the file may keep the device in a variable whose name is not its tag.
        """
        at = el.labels_at or el.where
        if ":" not in text or (at, text) in self.colons:
            return
        self.colons.add((at, text))
        fixed = json.dumps(text.replace(":", ""), ensure_ascii=False)
        part = el.via.rpartition(".")[2] if el.via is not None else el.part
        named = part is not None and part.isidentifier()
        example = Code((el.via_device or el.device).code, f".{part}({fixed})") if named else fixed
        found = colon_finding(text, at, json.dumps(text, ensure_ascii=False), example)
        if found is not None:
            self.out.findings.append(found)

    def _supply(self, pin: int, text: str, where: Where) -> int:
        """Return the supply node that names the output *pin* as *text*."""
        key = (pin, text)
        if key not in self.supplies:
            self.supplies[key] = self._node(
                "supply",
                SupplyId(text),
                supply_of=pin,
                where=where,
                location=self.out.nodes[pin].location,
            )
        node = self.out.nodes[self.supplies[key]]
        if node.where is None or (where.file, where.line) < (node.where.file, node.where.line):
            # The first place in the files, so that the order of the rows does not matter.
            self.out.nodes[node.index] = replace(node, where=where)
        return self.supplies[key]

    def _connect(
        self,
        kind: Kind,
        a: int,
        b: int,
        where: Where,
        decl: PinDecl | None = None,
        fed: bool = False,
        element: Element | None = None,
        line: bool = False,
        joins: Or | None = None,
        ground: Ground | None = None,
    ) -> None:
        # A connection between a terminal of a bank and the bank's bar asks for no wire, because
        # the bar joins them already. A wire between two terminals of one bank stays.
        if a == b or (kind != "bar" and self.out.same_place(a, b)):
            return
        self.order += 1
        screw = isinstance(a, _Screw)
        # A jumper that a type declares is the device's, wherever a row lists it.
        place = None if kind in ("jumper", "bar", "mount", "join") else self.place
        made = Connection(
            kind,
            int(a),
            int(b),
            where,
            self.sheet,
            self.order,
            decl,
            fed,
            element,
            line,
            screw,
            row_or=self.row_or,
            a_by=_by(a),
            b_by=_by(b),
            joins=joins,
            ground=ground,
            place=place,
            a_as=_as(a),
            b_as=_as(b),
            windows=(*_passed(a), *_passed(b)),
        )
        self.out.connections.append(made)

    def _report(
        self,
        code: str,
        *sites: Frame | Where,
        hint: Words,
        problem: str = "",
        level: Level = "error",
    ) -> None:
        self.out.findings.append(finding(code, *sites, hint=hint, problem=problem, level=level))

    def _unresolved(self, nodes: Sequence[_Line]) -> None:
        """Mark *nodes*, and each screw that mounting joins to them, as covered by a finding."""
        self.out.unresolved |= self._with_mounted(n for n in nodes if n is not None)

    # ── mounting and jumpers ────────────────────────────────────────────

    def _mount(self) -> None:
        """Join the pins of each pair of faces that `.mount()` makes, and find the types' jumpers.

        `ferrule.mount.pair` pairs the faces of every call, as the recorder
        did, and reports the mistakes. A device that a mistake drops joins
        none of its pins, so the mistake is its only finding.
        """
        out = self.out
        mounting = pair(self.project.mounts)
        out.findings += mounting.findings
        for found in mounting.pairs:
            plug = found.plug
            out.fits.add(id(plug))
            joined = found.pins()
            if (joined or not plug.pins) and id(plug) not in mounting.beside:
                # A device with no pins leaves nothing to check.
                out.used.add(id(plug))
            if joined:
                self.seated.append((plug, found.socket))
            for socket_pin, plug_pin in joined:
                a, b = out.pin(found.socket, socket_pin), out.pin(plug, plug_pin)
                self._connect("mount", a, b, plug.where)
                self.mounted.setdefault(a, []).append(b)
                self.mounted.setdefault(b, []).append(a)
            socket = found.socket.attach[found.socket_face]
            numbers = socket.numbers, plug.attach[found.plug_face].numbers
            if None not in numbers or found.by_label:
                # A pin of the socket with nothing plugged into it carries nothing.
                taken = {pin for pin, _ in joined}
                out.empty.update(
                    out.pin(found.socket, pin) for pin in socket.pins if pin not in taken
                )
        for rec in mounting.dropped:
            # The mistake's finding covers the device and its pins.
            out.unmounted.add(id(rec))
            out.used.add(id(rec))
            out.unresolved.update(out.pin(rec, name) for name in rec.pins)
        for rec in self.devices:
            for name, jumper in rec.jumpers.items():
                self._jumper(rec, name, jumper)

    def _gone(self, rec: DeviceRec) -> bool:
        """Say whether *rec* is a block that the build dropped, so that rows reach none of its pins.

        Hosts name the parts of a block that is mounted on them, even when
        the build drops it. A device that is not a block keeps its own name
        in rows.
        """
        return rec.parts_on_host and self.out.dropped(rec)

    def _jumper(self, rec: DeviceRec, name: str, jumper: Jumper) -> None:
        """Note *jumper* of *rec*: added, waiting for its option, or impossible here.

        An end such as `top:5L3` names a pin of the device mounted on the
        face `top`. An empty face, such as the face of an overload on its own
        base, adds no jumper. A jumper that an option adds reads the option
        on the device on the face of its first such end, or on the one host
        of *rec* when no end names a face. A device whose type has no such
        option has it off.
        """
        out = self.out
        faces = [face for face, _ in (split_face(end, rec.attach) for end in jumper.ends) if face]
        owner = rec.partner(faces[0]) if faces else rec.host
        if faces and owner is None:
            return
        if jumper.when is not None and (owner is None or jumper.when not in owner.options):
            return
        on = jumper.when is None or bool(owner and owner.options.get(jumper.when))
        ends: list[int] = []
        for end in jumper.ends:
            face, key = split_face(end, rec.attach)
            device = rec if face is None else rec.partner(face)
            if device is None:
                return
            if face is not None:
                # The mounted type names the pin of the other type. A stand-in changes only its
                # labels, so the pin that its `labels` renamed is the same screw.
                key = device.relabeled.get(key, key)
            named = pins_named(device.parts, device.pins, key)
            if len(named) != 1:
                if on and face is not None:
                    self._misfit_end(rec, name, face, device, key, len(named))
                return
            ends.append(out.pin(device, named[0]))
        added = AddedJumper(rec, name, jumper, ends[0], ends[1], owner)
        if not on and owner is not None and jumper.when is not None:
            self.optional.setdefault((id(owner), jumper.when), []).append(added)
            return
        out.jumpers.append(added)
        self.unlisted.append(added)
        self.jumpered.setdefault(added.a, []).append(added.b)
        self.jumpered.setdefault(added.b, []).append(added.a)

    def _misfit_end(
        self, rec: DeviceRec, name: str, face: str, device: DeviceRec, key: str, count: int
    ) -> None:
        """Report a jumper end of *rec* that names no pin, or several, of *device* on *face*."""
        at = rec.faces[face].request.site
        if not count:
            self._report(
                "mount-misfit",
                at(f"{device.tag} has no pin {key} for the jumper of {rec.tag}"),
                hint=f"mount {rec.tag} on a device with a pin {key}",
            )
        else:
            self._report(
                "mount-misfit",
                at(
                    f"{key} names {count} pins of {device.tag}, and the jumper of {rec.tag} lands on one"
                ),
                hint=f"name one pin of {device.tag} in {rec.type}.{name}",
            )

    # ── rows ────────────────────────────────────────────────────────────

    def _body(self, items: Sequence[_Item], lines: list[_Line]) -> None:
        for item in items:
            if self._ready(item):
                self._item(item, lines)
            else:
                # A named point that this block uses is bound by a block
                # further on. Collect this one once the point is known.
                self.pending.append((item, lines, self.sheet))

    def _drain(self) -> None:
        while self.pending:
            ready = [p for p in self.pending if self._ready(p[0])]
            batch = ready[:1] or self.pending[:1]
            for entry in batch:
                self.pending.remove(entry)
                item, lines, self.sheet = entry
                self._item(item, lines)

    def _ready(self, item: _Item) -> bool:
        """Say whether every named point that *item* starts from is already bound."""
        if isinstance(item, PowerBlock):
            return all(id(s) in self.lines for s in item.sources if isinstance(s, Point))
        if isinstance(item, WireBlock):
            return all(id(p) in self.lines for p in _header_points(item.header))
        return True

    def _item(self, item: _Item, lines: list[_Line]) -> None:
        self.place = Place("row", self.sheet, item.where)
        if isinstance(item, PowerBlock):
            beside = item.earth_beside
            begins = [[None] if s in beside else self._source(s) for s in item.sources]
            if beside:
                # The finding about the rail is the one about these pins too.
                for el in elements(item):
                    self._unresolved([self.out.pin(el.device, name) for name in el.device.earths])
            self.out.begins[id(item)] = begins
            starts = [line for lines in begins for line in lines]
            if item.ret_at is not None and len(starts) > 1:
                self._report(
                    "ret-lines",
                    site(item.ret_at, f"power() starts {len(starts)} lines, and ret= needs one"),
                    hint="remove ret=, and connect each return with .pin(Return, point)",
                )
            self._body(item.body, starts)
        elif isinstance(item, WireBlock):
            self.header = item
            out = self._series(item.header, lines)
            self.header = None
            self._bind(item, out)
            self._body(item.body, out)
        else:
            self._endpoint(item, lines)

    def _source(self, source: Rail | Point | Element | Lines) -> list[_Line]:
        if isinstance(source, Lines):
            starts = [line for el in source.places for line in self._source_element(el)]
            twice = "" if source.reported else self._twice(source)
            if twice:
                hint = "name a different core, terminal or bank for each line, one that a row feeds"
                if any(el.screw is not None for el in source.places):
                    hint = "name a different place for each line, one that something connects"
                self._report("line-count", site(source.where, twice), hint=hint)
            return [None] * len(starts) if twice or source.reported else starts
        if isinstance(source, Rail):
            return [self.rails[id(source)]]
        if isinstance(source, Point):
            lines = self.lines.get(id(source))
            at = self.bound_at.get(id(source))
            if not lines or at is None:
                return [None]
            return [_named(line, at) for line in lines]
        return self._source_element(source)

    def _part(self, el: Element) -> Part | None:
        """Return the part that *el* names, or None.

        Report a part of a block that the row names on any device other than
        the one at the bottom of the block's stack. The recorder can't tell,
        because a declaration after the row can fit the device. Return None for a
        part of a block that the build dropped, so that the row connects
        nothing to it.
        """
        rec = el.device
        if el.via_device is not None:
            # A row that names a block's part on a device uses that device too.
            self.out.used.add(id(el.via_device))
        if el.part is None or self._gone(rec):
            return None
        used = el.via_device or rec
        on = rec.named_on
        if on is not None and used is not on and el.part in rec.named_as:
            self._report(
                "unknown-part",
                site(el.where, f"{used.tag} adds its parts to {on.tag}"),
                hint=Hint("write ", Code("~" if el.nc else "", rec.part_code(el.part))),
            )
        return rec.parts.get(el.part)

    def _source_element(self, el: Element) -> list[_Line]:
        """Return the lines that start from a part, and record its labels.

        A Source part starts a line from each of its pins. A Through part that
        a row feeds starts its lines from its load side.
        """
        rec = el.device
        self.out.used.add(id(rec))
        part = self._part(el)
        if el.screw is not None:
            node = self.out.pin(rec, el.screw)
            if self._gone(rec):
                # The listing finding covers the pins of a block that the build dropped.
                return [None]
            self.out.screws.append((el, node))
            self._path(el, [(node,)])
            return [_Screw(node)]
        if isinstance(part, Through):
            return self._start(el, part)
        if isinstance(part, Terminal):
            node = self._place(el, part)
            self.out.taps.append((el, node))
            self._path(el, [(node,)])
            return [node]
        if part is None or part.role != "Source":
            self.out.failed_starts.append(el)
            return [None]
        pins = part.pin_names
        on = [self.out.pin(rec, name) for name in pins]
        self._path(el, [(node,) for node in on])
        supply = is_supply(rec)
        labels = el.labels if self._label_count(el, len(pins)) else ()
        lines: list[_Line] = []
        for i, node in enumerate(on):
            label = labels[i] if labels else None
            if supply and label:
                # The supply output feeds its supply node. Rows wire from that node.
                self._supply_name(el, label)
                named = self._supply(node, label, el.where)
                self._connect("supply", node, named, el.where)
                lines.append(named)
                continue
            if label:
                self._label(node, label, el.where)
            lines.append(node)
        names = tuple(self.out.nodes[node].text for node in on)
        self._detail(el.details, lines, [SupplyLine(name, names) for name in names if supply])
        return lines

    def _start(self, el: Element, part: Through) -> list[_Line]:
        """Return the lines that leave the load side of a part that `power()` names.

        They are the lines that leave the part when a `wire()` header names it.
        """
        rec = el.device
        poles = self._sides(el, part)
        if not poles:
            self.out.failed_starts.append(el)
            return [None]
        routes, _ = self._routes(rec, poles, self.jumpered)
        if not all(self.out.pin(rec, poles[i][0].name) in self.fed for i, _ in routes):
            self.unfed.append(el)
            self.out.failed_starts.append(el)
            return self._fail(el, part, [], len(routes))
        self.out.starts.append(el)
        self._pass(el, poles, routes)
        ends: list[_Line] = [end for _, end in routes]
        self._label_ends(el, ends)
        return ends

    def _pass(
        self, el: Element, poles: Sequence[tuple[Pin, Pin]], routes: Sequence[tuple[int, int]]
    ) -> None:
        """Record where each line of *el* enters the part and where it leaves, and its poles."""
        paths: list[tuple[int, ...]] = []
        for i, end in routes:
            start = self.out.pin(el.device, poles[i][0].name)
            self.out.passes.append((el, start, end))
            steps = self.crossings.get(start) or [(start, end)]
            self.out.steps.extend(self.crossings.get(start, ()))
            path = [node for step in steps for node in step]
            if path[-1] != end:
                # A jumper that stops at a pin of no pole leaves the line on that pin.
                path.append(end)
            paths.append(tuple(path))
        self._path(el, paths)

    def _sides(self, el: Element, part: Through) -> list[tuple[Pin, Pin]]:
        """Return the poles that a row through *el* uses, each with its line side first.

        A row uses each pole of the side except the ones with both pins in
        `.spare()`. When every pole is spare, the row and the `.spare()`
        contradict each other. The row then uses them all, and
        `spare-connected` reports their pins.
        """
        rec = el.device
        every = self._poles(rec, part, el.nc)
        used = [
            pole for pole in every if any((id(rec), pin.name) not in self.spared for pin in pole)
        ]
        return used or every

    def _poles(self, rec: DeviceRec, part: Through, nc: bool) -> list[tuple[Pin, Pin]]:
        """Return the poles of one side of *part*, each with its line side first."""
        poles = list(part.nc if nc else part.poles)
        return [self._fed_side(rec, pole) for pole in poles] if part.symmetric else poles

    def _find_fed(self, el: Element) -> None:
        """Note the nodes that a `feed()` on *el* lands on.

        A feed that names no Through part, or a side that the part lacks, has
        a finding of its own. The author may mean any Through part of the device,
        so the pins of each one count as fed and as unresolved. When *el* names
        one relay of a module, only its parts count. The mistake is then
        reported once.
        """
        rec = el.device
        part = rec.parts.get(el.part) if el.part is not None else None
        if isinstance(part, Through):
            poles = self._sides(el, part)
            if poles:
                routes, _ = self._routes(rec, poles, self.jumpered)
                self.fed.update(self.out.pin(rec, poles[i][0].name) for i, _ in routes)
                return
        meant = [(rec, name) for name in rec.parts] + list(rec.names.values())
        if el.relay is not None:
            meant = [rec.names.get(name, (rec, name)) for name in el.relay.parts]
        for owner, name in meant:
            part = owner.parts[name]
            if isinstance(part, Through):
                pins = {self.out.pin(owner, pin) for pin in part.pin_names}
                self.fed |= pins
                self.out.unresolved |= pins

    def _report_unfed(self) -> None:
        """Report each part that a `power()` starts from and no `feed()` lands on.

        This runs once every row is collected, because the hint depends on the
        other rows that name the part, or the part that it is mounted on.
        """
        fed: dict[int, Element] = {}
        feeds = {id(el) for el in self.out.feeds}
        for el, _, end in self.out.passes:
            if id(el) in feeds:
                fed.setdefault(end, el)
        passed = {(id(el.device), el.part, el.nc) for el in self.out.uses}
        unfed = Counter((id(el.device), el.part, el.nc) for el in self.unfed)
        for el in self.unfed:
            text = side_text(el)
            side = side_code(el.device, el.part or "", el.nc)
            part = el.device.parts.get(el.part or "")
            poles = self._sides(el, part) if isinstance(part, Through) else []
            lines = [self.out.pin(el.device, a.name) for a, _ in poles]
            hosts = [fed[n] for pin in lines for n in self.mounted.get(pin, ()) if n in fed]
            if (id(el.device), el.part, el.nc) in passed:
                hint = Hint(
                    "end the wire header at ",
                    side,
                    ", name that point with `as NAME`, and start from power(NAME)",
                )
            elif hosts:
                host = side_code(hosts[0].device, hosts[0].part or "", hosts[0].nc)
                through = Code("with power(", host, "), wire(", side, ")")
                hint = Hint(
                    "start from ", host, ", and pass through ", side, ": ", Code(through, ": ...")
                )
                if unfed[(id(el.device), el.part, el.nc)] > 1:
                    hint = Hint(
                        "pass through ",
                        side,
                        " in one row and name its end: ",
                        Code(through, " as NAME: ..."),
                        ", and start each row from power(NAME)",
                    )
            else:
                hint = Hint(
                    "end a row on it with ",
                    Code("feed(", side, ")"),
                    ", or put it in a wire() header: ",
                    Code("with wire(", side, "): ..."),
                )
            self._report("not-fed", site(el.where, f"no feed() ends on {text}"), hint=hint)

    def _label_ends(self, el: Element, ends: Sequence[_Line]) -> None:
        """Record the numbers and the details written on *el*, for each line that leaves it."""
        self._detail(el.details, ends)
        if el.labels and self._label_count(el, len(ends)):
            for node, label in zip(ends, el.labels, strict=True):
                if node is not None:
                    self._label(node, label, el.where)

    def _detail(
        self, details: Details, lines: Sequence[_Line], supply: Sequence[SupplyLine] = ()
    ) -> None:
        """Record what *details* state for *lines*, one value for all or one for each line.

        *supply* has each of *lines* when they are the lines of a supply output.
        """
        for name, stated in details.stated:
            values = self._counted(stated, len(lines))
            for node, value, line in zip_longest(lines, values, supply):
                if node is not None and value is not None:
                    self.out.detailed.append(Detailed(int(node), name, value, stated, line))

    def _counted(self, stated: LineValues, lines: int, hint: str = "") -> tuple[Value | None, ...]:
        """Return the value of each of *lines* lines, or no values after a finding with *hint*.

        Only `color=` can state several values, so the finding is about colors.
        """
        colors = stated.of(lines)
        if colors is None:
            self._report(
                "color-count",
                site(
                    stated.where,
                    f"{count(len(stated.values), 'color')} for {count(lines, 'line')}",
                    "color=",
                ),
                hint=hint
                or "state one color for every line, or one for each line, separated by commas",
                level="warning",
            )
        return colors or ()

    def _label(self, node: int, text: str, where: Where) -> None:
        self.order += 1
        self.out.labels.append(Label(node, text, where, self.order))

    def _series(self, items: Sequence[Any], lines: list[_Line]) -> list[_Line]:
        self._note_runs(items)
        for item in items:
            if isinstance(item, Windows):
                lines = self._windows(item, lines)
            elif isinstance(item, Element):
                lines = self._through(item, lines)
            elif isinstance(item, Lines):
                lines = self._lines(item, lines)
            elif isinstance(item, Or):
                lines = self._or(item, lines)
            elif isinstance(item, And):
                lines = self._series(item.items, lines)
            elif isinstance(item, Rail | Point):
                lines = self._source(item)
        return lines

    def _windows(self, group: Windows, lines: list[_Line]) -> list[_Line]:
        """Pass each of *lines* through its window in *group*, and return the lines with those marks.

        The wires land on nothing here, so the pass makes no node and no connection.
        """
        fits = group.bare or len(group.entries) == len(lines)
        if lines and not fits and not _any_dead(lines):
            takes, brings = _count(len(group.entries), "line"), _count(len(lines), "line")
            label = f"has an entry for {takes}, and the row brings {brings}"
            self._report(
                "line-count",
                site(group.where, label),
                hint="write a sensor for each line, or ... for a line that goes straight on",
            )
        self.out.used |= {id(el.device) for el in group.sensors}
        self.out.windows += group.sensors
        passed: list[_Line] = []
        for k, line in enumerate(lines):
            el = group.at(k) if fits else None
            if el is not None and line is not None and self._part(el) is not None:
                line = _marked(line)
                line.windows += (el,)
            passed.append(line)
        return passed

    def _note_runs(self, items: Sequence[Any]) -> None:
        """Note each run of single places in *items*, such as `TB1[1], TB1[2]`."""

        def single(item: Any) -> bool:
            if not isinstance(item, Element):
                return False
            rec = item.device
            part = rec.parts.get(item.part or "")
            return isinstance(part, Terminal)

        for found, run in groupby(items, key=single):
            places = list(run) if found else []
            for el in places:
                self.runs.setdefault(id(el), places)

    def _or(self, item: Or, lines: list[_Line]) -> list[_Line]:
        # Every connection made inside an outermost `Or` gets that `Or`'s number. That
        # includes the `Or`'s own join wires and the connections of any `Or` inside it.
        outermost = self.row_or is None
        if outermost:
            self.or_count += 1
            self.row_or = self.or_count
        ends = self._branches(item, lines)
        if ends:
            lines = self._meet(item, ends)
            self.out.meets[id(item)] = [None if line is None else int(line) for line in lines]
            for i, node in enumerate(self.out.meets[id(item)]):
                self._tell(item, i, node)
        if outermost:
            self.row_or = None
        return lines

    def _branches(self, item: Or, lines: list[_Line]) -> _Ends:
        """Return the ends of the branches of *item*, which `_meet` joins.

        A branch that holds terminals only bypasses the others. So does a
        branch that ends on the place that it starts from. Such a branch is
        reported, and its wires are left out.
        """
        out = self.out
        branches: list[_Ends] = []
        written: list[Any] = []
        bypasses: list[tuple[Element, _Ends, bool]] = []
        bypassing: list[Any] = []
        wires: list[Connection] = []
        for k, branch in enumerate(item.branches):
            start, landed = len(out.connections), len(out.lands)
            passed = len(out.passes)
            ends = self._ends(branch, lines)
            out.branch_ends[id(item), k] = [
                [None if end is None else out.bar(int(end)) for end in at] for at in ends
            ]
            if (
                len(out.lands) > landed
                and not _any_dead(lines)
                and len(ends) == len(lines)
                and all(
                    self._behind(end, line, start) == line
                    for line, at in zip(lines, ends, strict=True)
                    for end in at
                )
            ):
                bypasses.append((out.lands[-1][0], ends, len(out.passes) > passed))
                bypassing.append(branch)
                wires += out.connections[start:]
            else:
                branches.append(ends)
                written.append(branch)
        if not branches:
            # Every branch is of this kind, so there is no other branch to bypass.
            return self._gather(item, [ends for _, ends, _ in bypasses], bypassing)
        out.connections = [c for c in out.connections if c not in wires]
        wired = {n for c in out.connections for n in (c.a, c.b)}
        # What the branch leads to is not known. Its start keeps its other findings.
        self._unresolved([c.b for c in wires] + [c.a for c in wires if c.a not in wired])
        for el, _, part in bypasses:
            fix = "add the contact that the branch needs"
            if part:
                fix = "end the branch on another place than the one that it starts from"
            self._report(
                "bypassed",
                site(el.where, "this branch bypasses the other branches of the Or"),
                hint=f"{fix}, or remove the branch",
            )
        return self._gather(item, branches, written)

    def _gather(self, item: Or, branches: list[_Ends], written: list[Any]) -> _Ends:
        """Return the ends of all *branches* on each line.

        *written* lists the branch that the row writes for each of
        *branches*. `kept` records those whose ends are returned.
        """
        if not branches:
            return []
        first, *others = branches
        gathered = [list(at) for at in first]
        kept = self.kept[id(item)] = [written[0]]
        for other, branch in zip(others, written[1:], strict=True):
            if len(other) != len(first) and not _any_dead(*first, *other):
                self._report(
                    "line-count",
                    site(item.where, f"branches end on {len(first)} and {len(other)} lines"),
                    hint="give every branch the same number of lines",
                )
                continue
            kept.append(branch)
            for at, more in zip(gathered, other, strict=False):
                at += more
        return gathered

    def _tell(self, item: Or, line: int, node: int | None) -> None:
        """Record *node* as the place where *line* leaves each `Or` that left its ends to *item*.

        An `Or` that ends a branch of *item* leaves the ends of a line to
        *item* when they are separate terminals (`apart`). *item* joined the
        ends of the branches that it kept, so only an `Or` in such a branch
        learns the node. An `Or` in a branch that *item* left out keeps None.
        """
        for branch in self.kept.get(id(item), ()):
            while isinstance(branch, And) and branch.items:
                branch = branch.items[-1]
            if isinstance(branch, Or) and line in self.out.apart.get(id(branch), ()):
                # `apart` holds only lines that the `Or` has an entry for in `meets`.
                self.out.meets[id(branch)][line] = node
                self._tell(branch, line, node)

    def _ends(self, item: Any, lines: list[_Line]) -> _Ends:
        """Return the ends of one branch of an `Or`.

        An `Or` at the end of the branch meets at the same place as the `Or`
        around it. If all its ends on a line are separate terminals, they are
        returned one by one, because the outer `Or` may have an end with more
        room.
        """
        if isinstance(item, And) and item.items:
            self._note_runs(item.items)
            return self._ends(item.items[-1], self._series(item.items[:-1], lines))
        if isinstance(item, Or):
            ends = self._branches(item, lines)
            if not ends:
                return [[line] for line in lines]
            apart = [all(self._rank(end)[0] == 2 for end in at) for at in ends]
            met = iter(
                self._meet(item, [at for at, kept in zip(ends, apart, strict=True) if not kept])
            )
            ends = [at if kept else [next(met)] for at, kept in zip(ends, apart, strict=True)]
            self.out.meets[id(item)] = [
                None if kept or at[0] is None else int(at[0])
                for at, kept in zip(ends, apart, strict=True)
            ]
            self.out.apart[id(item)] = {i for i, kept in enumerate(apart) if kept}
            for i, node in enumerate(self.out.meets[id(item)]):
                if not apart[i]:
                    self._tell(item, i, node)
            return ends
        return [[line] for line in self._series([item], lines)]

    def _behind(self, node: _Line, line: _Line, start: int) -> _Line:
        """Return the node that feeds the terminals at the end of a branch, or *node* itself.

        The branch made the connections from *start* on, and *line* fed it.
        """
        for c in reversed(self.out.connections[start:]):
            if node == line:
                break
            if c.kind == "row" and c.b == node and node in self.out.terminals:
                node = c.a
        return node

    def _rank(self, node: _Line) -> tuple[int, float, str, int]:
        """Return a sort key: parts first, then banks, then terminals from the highest limit to the lowest.

        On one bank, the terminals that the rows name come first, from left to right.
        """
        out = self.out
        if node is None:
            return (3, 0, "", 0)
        kind = 2 if node in out.limits else 1 if node in out.terminals else 0
        return (kind, -out.limits.get(node, 0), out.nodes[out.bar(node)].text, int(node))

    def _meet(self, item: Or, ends: _Ends) -> list[_Line]:
        """Join the *ends* of the branches of *item* on each line. Return where each line leaves.

        Each end is joined to the one that the line leaves from. When only
        separate terminals meet, they are joined in a chain instead, so that
        the terminal with the fewest wires to spare gets one wire. Two ends on
        different terminals of one bank are one point already. Only the first
        of them gets a wire.
        """
        leaves: list[_Line] = []
        chains: list[list[tuple[_Line, _Line]]] = []
        for at in ends:
            if any(end in self.out.terminals for end in at):
                # The first branch that names each bank whole, by the bank's node.
                whole: dict[int, _Line] = {}
                for e in at:
                    if isinstance(e, _Bank):
                        whole.setdefault(e, e)
                at = sorted(at, key=self._rank)
                bar = self.out.bar
                seen: dict[int, int] = {}
                at = [e for e in at if e is None or seen.setdefault(bar(e), e) == e]
                # A branch's own wire stays on the bank terminal it names. The wires that
                # join the branches and leave the `Or` go to the bank, so the build picks.
                # They keep the mark of the first branch that names the bank whole.
                at = [e if e is None or bar(e) == e else whole.get(bar(e), bar(e)) for e in at]
            first = to = at[0]
            chain = []
            for other in at[1:]:
                chain.append((to, other))
                if self._rank(first)[0] == 2:
                    to = other
            leaves.append(first)
            if first is not None:
                self.out.leaving.setdefault(id(item), set()).add(int(first))
            chains.append(chain)
        # The wires to one branch come before the wires to the next one.
        for pairs in zip_longest(*chains):
            for wire in pairs:
                if wire is None:
                    continue
                a, b = wire
                if a is None or b is None:
                    self._unresolved((a, b))
                else:
                    self._connect("or", b, a, item.where, joins=item)
        return leaves

    def _lines(self, group: Lines, lines: list[_Line], *, ends_row: bool = False) -> list[_Line]:
        """Land each of *lines* on its own place of *group*, and return the lines that leave."""
        out = self.out
        places = group.places
        twice = "" if group.reported else self._twice(group)
        wrong = len(lines) != len(places) and not _any_dead(lines)
        if not group.reported and (twice or wrong):
            brings = _count(len(lines), "line")
            takes = f"takes {_count(len(places), 'line')}, and the row brings {len(lines)}"
            label = twice or (takes if places else f"names no place, and the row brings {brings}")
            self._miscount(group.where, label, places, len(lines), grouped=True)
        if group.reported or twice or wrong:
            self._unresolved(lines)
            for el in places:
                out.used.add(id(el.device))
                self._fail(el, self._part(el), [], 0)
            return [None] * len(lines)
        if len(lines) != len(places):
            lines = [None] * len(places)
        return [
            end
            for el, line in zip(places, lines, strict=True)
            for end in self._through(el, [line], ends_row=ends_row)
        ]

    def _twice(self, group: Lines) -> str:
        """Return what is wrong when *group* names one place twice, or an empty string."""
        counts = Counter((id(el.device), el.bank_or_part, el.screw) for el in group.places)
        for el in group.places:
            key = (id(el.device), el.bank_or_part, el.screw)
            if counts[key] > 1:
                same = [
                    o.text for o in group.places if (id(o.device), o.bank_or_part, o.screw) == key
                ]
                texts = list(dict.fromkeys(same))
                if len(texts) > 1:
                    # Terminals of one bank are one point.
                    return f"names {_and(texts)} for {len(same)} lines, and they are on one bank"
                return f"names {el.text} for more than one line"
        return ""

    def _miscount(
        self,
        where: Where,
        label: str,
        places: Sequence[Element],
        count: int,
        *,
        grouped: bool = False,
    ) -> None:
        """Report *places* that do not fit a row of *count* lines.

        The hint names only places that the row writes. *grouped* says that
        the row writes them as one item.
        """
        if count == 0:
            # The power() has no starting point, which is reported.
            return
        # Terminals of one bank are one place, written as the row first names it.
        first: dict[tuple[int, str], Element] = {}
        for el in places:
            if el.part is not None:
                first.setdefault((id(el.device), el.bank_or_part or el.part), el)
        named = [(el.device, el.device.spot(el.part or ""), el.code) for el in first.values()]
        more = count - len(named)
        if named and not more:
            lead = "write " if grouped else "put the places in parentheses: "
            hint = Hint(lead, lines_code(named, [el.written for el in first.values()]))
        elif not named:
            grouping = " in parentheses" if count > 1 else ""
            hint = Hint(
                f"the row has {_count(count, 'line')}, and this names no place. "
                f"Name {count}{grouping}"
            )
        else:
            these = "this is" if len(named) == 1 else "these are"
            change = f"Add {more}" if more > 0 else f"Remove {-more}"
            if not grouped:
                every = "both" if count == 2 else f"all {count}"
                rest = every if more > 0 else f"the other {count}"
                change += f", and put {rest} in parentheses"
            hint = Hint(
                f"the row has {_count(count, 'line')}, and {these} {_count(len(named), 'place')}: ",
                spread([code for _, _, code in named]),
                f". {change}",
            )
        self._report("line-count", site(where, label), hint=hint)

    def _through(self, el: Element, lines: list[_Line], *, ends_row: bool = False) -> list[_Line]:
        """Land *lines* on the inputs of a Through part and return its outputs.

        A part in a `wire()` header passes the lines on, with the numbers
        written on it. A part in a `feed()` ends the row, and its numbers are
        left out, because a finding reports them.
        """
        rec = el.device
        out = self.out
        out.used.add(id(rec))
        part = self._part(el)
        if isinstance(part, Terminal):
            return self._terminal(el, part, lines, ends_row)
        if not isinstance(part, Through):
            return self._fail(el, part, lines, len(lines))
        poles = self._sides(el, part)
        if not poles:
            return self._fail(el, part, lines, len(lines))
        out.uses.append(el)
        if ends_row:
            out.feeds.append(el)
        routes, via = self._routes(rec, poles, self.jumpered)
        takes = len(routes)
        # A row that needs the spare poles too keeps its lines after this part, so the next part
        # has no finding of its own.
        spare = len(self._poles(rec, part, el.nc)) - len(poles)
        after = max(takes, min(len(lines), takes + spare))
        if len(lines) != takes and not _any_dead(lines):
            self._line_count(el, part, takes, len(lines), via, poles)
            return self._fail(el, part, lines, after)
        for line, (i, _) in zip(lines, routes, strict=False):
            into = poles[i][0].name
            node = out.pin(rec, into)
            if line is None:
                out.unresolved.add(node)
            else:
                fed = part.symmetric and (id(rec), into) in self.declared
                self._connect("row", line, node, el.where, fed=fed, element=el, line=True)
        self._list_jumpers(rec, part, el.where)
        self._pass(el, poles, routes)
        ends: list[_Line] = [end for _, end in routes]
        if _any_dead(lines):
            self._unresolved(ends)
            return [None for _ in range(after)]
        if not ends_row:
            self._label_ends(el, ends)
            if self.header is not None and not any(p.function == "Return" for p in part.pins):
                if lone_returns(rec.parts, rec.pins):
                    self.passes.append((self.header, el, self.sheet))
        return ends

    def _terminal(
        self, el: Element, part: Terminal, lines: list[_Line], ends_row: bool
    ) -> list[_Line]:
        """Land one line on a terminal, bank or core, and return the line that leaves it."""
        out = self.out
        node = self._place(el, part)
        out.lands.append((el, node, "feed" if ends_row else "wire"))
        self._path(el, [(node,)])
        if len(lines) != 1 and not _any_dead(lines):
            label = f"takes 1 line, and the row brings {len(lines)}"
            self._miscount(el.where, label, self.runs.get(id(el), [el]), len(lines))
            return self._fail(el, part, lines, len(lines))
        if _any_dead(lines):
            out.unresolved.add(node)
            if len(lines) > 1:
                return [None] * len(lines)
        elif lines[0] is not None:
            outside = lines[0] not in out.terminals
            self._connect("row", lines[0], node, el.where, element=el, line=outside)
        return [node]

    def _place(self, el: Element, part: Terminal) -> int:
        """Return the node of *part*: a terminal, or the bar of a bank that *el* names whole."""
        node = self.out.pin(el.device, part.pin_names[0])
        return _Bank(node, el) if part.bank else node

    def _routes(
        self, rec: DeviceRec, poles: Sequence[tuple[Pin, Pin]], jumpered: dict[int, list[int]]
    ) -> tuple[list[tuple[int, int]], list[AddedJumper]]:
        """Return the lines that *poles* take, and the added jumpers that link their inputs.

        Jumpers, mounting and the poles of every device link pins. The inputs
        of *poles* that these links connect take one line between them. The
        line lands on the first of those inputs. Each line is the index of
        that input's pole, and the node where the line leaves the part.
        """
        out = self.out
        ins = [out.pin(rec, a.name) for a, _ in poles]
        own = {out.pin(rec, a.name): out.pin(rec, b.name) for a, b in poles}
        links = [
            *self.pole_links,
            *own.items(),
            *((a, b) for a, ends in jumpered.items() for b in ends),
            *((a, b) for a, ends in self.mounted.items() for b in ends),
        ]
        group = groups(links)
        started: set[int] = set()
        routes: list[tuple[int, int]] = []
        for index, start in enumerate(ins):
            if group(start) in started:
                continue
            started.add(group(start))
            routes.append((index, self._exit(start, own, jumpered)))
        used = [
            j for j in self.out.jumpers if j.b in jumpered.get(j.a, ()) and group(j.a) in started
        ]
        return routes, used

    def _exit(self, start: int, own: dict[int, int], jumpered: dict[int, list[int]]) -> int:
        """Return the output where a line that lands on *start* leaves the part.

        The line runs through the pole of *start*. From an output that a jumper
        or mounting joins to another pin, it runs on through the pole of that
        pin. It leaves at an output of the part that no jumper joins, or where
        the path stops. `crossings` keeps each pole that the line runs through,
        for `_pass`.
        """
        outs = set(own.values())
        seen = {start}
        node = own[start]
        steps = [(start, node)]
        if jumpered is self.jumpered:
            self.crossings[start] = steps
        while not (node in outs and node not in jumpered):
            if node in jumpered:
                nxt: int | None = jumpered[node][0]
            else:
                nxt = next(iter(self.mounted.get(node, ())), None)
            if nxt is None or nxt in seen:
                break
            seen.add(nxt)
            after = own.get(nxt) if nxt in own else self.pole_out.get(nxt)
            if after is None:
                # A jumper between two outputs of the part leaves the line where it is.
                node = node if nxt in outs else nxt
                break
            if jumpered is self.jumpered:
                # `_option_for` follows jumpers that the build does not add.
                self.out.crossed.add(frozenset((node, nxt)))
            steps.append((nxt, after))
            node = after
        return node

    def _list_jumpers(self, rec: DeviceRec, part: Part, where: Where) -> None:
        """List the jumpers on *part*'s pins with the row at *where*.

        A jumper is listed once. When several rows name its pins, it is
        listed with the row that comes first in the file, so that its place
        does not depend on the order of the rows.
        """
        pins = {self.out.pin(rec, name) for name in part.pin_names}
        for added in [j for j in self.unlisted if j.a in pins or j.b in pins]:
            self.unlisted.remove(added)
            before = len(self.out.connections)
            self._connect("jumper", added.a, added.b, where)
            if len(self.out.connections) > before:
                self.listed.append((added, self.out.connections[-1]))
        for i, (added, made) in enumerate(self.listed):
            if added.a not in pins and added.b not in pins:
                continue
            if (where.file, where.line) < (made.where.file, made.where.line):
                moved = replace(made, where=where, sheet=self.sheet)
                self.out.connections[self.out.connections.index(made)] = moved
                self.listed[i] = (added, moved)

    def _fed_side(self, rec: DeviceRec, pole: tuple[Any, Any]) -> tuple[Any, Any]:
        """Return the pole with its fed side first: the side that a `.pin()` connects."""
        a, b = pole
        if (id(rec), b.name) in self.declared and (id(rec), a.name) not in self.declared:
            return (b, a)
        return pole

    def _endpoint(self, ep: Endpoint, lines: list[_Line]) -> None:
        el = ep.element
        if isinstance(el, Lines):
            self._lines(el, lines, ends_row=True)
            return
        if isinstance(el, Ground):
            rail = self.rails[id(el.rail)]
            if lines == [rail]:
                self._report(
                    "ground-itself",
                    site(el.where, f"the row starts from {el.rail.name} and ends on it"),
                    hint="end the row on the earth pin of a device or on a terminal. To ground a "
                    "supply, start the row from the line to ground",
                )
            self._land_one(el.where, "an earth rail", lines, rail, ground=el)
            return
        if el.part is None and el.doubt is None and el.screw is None:
            self._mean(ep, el, lines)
        rec = el.device
        if ep.verb == "feed" and el.earth is not None:
            self.out.used.add(id(rec))
            node = self.out.pin(rec, el.earth)
            if not self._gone(rec):
                self._path(el, [(node,)])
                self._land_one(el.where, "an earth pin", lines, node, element=el)
            return
        if ep.verb == "feed":
            self._label_endpoint(
                el,
                "write the number on the last part of the wire header; for the wire that "
                "leaves the part, write it in power()",
            )
            self._through(el, lines, ends_row=True)
            return
        self.out.used.add(id(rec))
        part = self._part(el)
        roles = ("Load", "Transform") if ep.verb == "load" else ("Input",)
        if part is None or part.role not in roles:
            self._fail(el, part, lines, 0)
            return
        ins = part.ins if isinstance(part, Load) else part.pin_names
        self._label_endpoint(
            el, "move the number to the last part of the wire header, or to the source in power()"
        )
        paths: list[tuple[int, ...]] = [(self.out.pin(rec, name),) for name in ins]
        if isinstance(part, Load):
            # Each input's line lists the Return pins, even a pin that the inputs share.
            returns = tuple(self.out.pin(rec, name) for name in part.returns)
            paths = [path + returns for path in paths]
        # The page draws the part with its pins, even when the row brings another number of lines.
        self._path(el, paths)
        if len(lines) != len(ins) and not _any_dead(lines):
            self._line_count(el, part, len(ins), len(lines))
            self._fail(el, part, lines, 0)
            return
        self.out.endpoints.append(el)
        for line, name in zip(lines, ins, strict=False):
            node = self.out.pin(rec, name)
            if line is None:
                self.out.unresolved.add(node)
            else:
                self._connect("row", line, node, el.where, element=el)
        if isinstance(part, Load):
            self.loads.append((ep, el, part, self.sheet))

    def _land_one(
        self,
        where: Where,
        what: str,
        lines: list[_Line],
        node: int,
        *,
        element: Element | None = None,
        ground: Ground | None = None,
    ) -> None:
        """Land the one line of a row on *node*, *what* the row ends on. Report any other number of lines."""
        if len(lines) != 1 and not _any_dead(lines):
            self._report(
                "line-count",
                site(where, f"{what} takes 1 line, and the row brings {len(lines)}"),
                hint="give the ground line a row of its own, which starts from one line",
            )
        elif len(lines) == 1 and lines[0] is not None:
            self._connect("row", lines[0], node, where, element=element, ground=ground)
            return
        self._unresolved([*lines, node])

    def _label_endpoint(self, el: Element, hint: str) -> None:
        """Report a wire number or a detail on *el*, which ends its row."""
        if el.labels:
            label = "wire number on the part that ends the row"
            self._report("label-endpoint", site(el.where, label), hint=hint)
            return
        on = "the part that ends the row"
        for name, stated in el.details.stated:
            self.out.findings.append(misplaced_detail(name, on, stated.where))

    def _find_powers(self, items: Sequence[_Item], above: tuple[PowerBlock, ...]) -> None:
        """Note the power blocks around each endpoint in *items*, and the nodes that rows feed.

        The power blocks are listed innermost first.
        """
        for item in items:
            if isinstance(item, PowerBlock):
                self._find_powers(item.body, (item, *above))
            elif isinstance(item, WireBlock):
                self.above[id(item)] = above
                self._find_powers(item.body, above)
            else:
                self.above[id(item)] = above
                ends = item.element
                if item.verb == "feed" and not isinstance(ends, Ground):
                    for el in ends.places if isinstance(ends, Lines) else [ends]:
                        if el.earth is None:
                            self._find_fed(el)

    def _ret_block(self, item: Endpoint | WireBlock) -> PowerBlock | None:
        """Return the power block whose ret= applies to *item*, or None."""
        return self.out.ret_block(self.above.get(id(item), ()))

    def _returns(self) -> None:
        """List the wire that each `ret=` asks for, to each Return pin of the loads under it.

        This runs once every row is collected, because `ret=` can name a point
        that a later row binds. The resolver decides which wires land.
        """
        out = self.out
        targets: dict[int, tuple[_Line, Connection | None]] = {}
        wanted: list[tuple[Endpoint | WireBlock, Element, tuple[str, ...], SheetBlock | None]] = [
            (ep, el, tuple(p.name for p in part.pins if p.function == "Return"), sheet)
            for ep, el, part, sheet in self.loads
        ]
        # A part that a row passes through brings the Return pins that no part of its
        # device holds. When rows under two ret= points pass parts of one
        # device, the resolver reports ret-two-points, as it does for a load.
        wanted += [
            (block_of, el, lone_returns(el.device.parts, el.device.pins), sheet)
            for block_of, el, sheet in self.passes
        ]
        for ep, el, names, sheet in wanted:
            block = self._ret_block(ep)
            if block is None:
                continue
            nodes = [out.pin(el.device, name) for name in names]
            if not nodes:
                continue
            self.sheet = sheet
            self.place = Place("ret", sheet, block.ret_at or block.where)
            if id(block) not in targets:
                targets[id(block)] = self._ret_target(block)
            target, supply = targets[id(block)]
            for node in nodes:
                if target is None:
                    # A finding already says why the block has no return rail.
                    out.unresolved.add(node)
                elif target != node:
                    self.order += 1
                    where = block.ret_at or block.where
                    wire = Connection(
                        "ret",
                        int(target),
                        node,
                        where,
                        sheet,
                        self.order,
                        element=el,
                        screw=isinstance(target, _Screw),
                        a_by=_by(target),
                        place=self.place,
                        a_as=_as(target),
                    )
                    out.rets.append(Ret(wire, supply))

    def _ret_target(self, block: PowerBlock) -> tuple[_Line, Connection | None]:
        """Return the line of *block*'s `ret=` point, and the connection that names its supply.

        The line is None after a finding says why the block has no such point.
        """
        out = self.out
        if block.ret is None or len(self.out.begun(block)) != 1:
            return None, None
        before = len(out.connections)
        lines = self._source(block.ret)
        # The supply's name is a wire of its own, so it waits for the ret= wire.
        named, out.connections[before:] = out.connections[before:], []
        if len(lines) != 1:
            self._report(
                "line-count",
                site(block.ret_at or block.where, f"{len(lines)} lines, and ret= accepts one"),
                hint="give ret= one line: a rail, a supply output or a point named with `as`",
            )
            return None, None
        return lines[0], named[0] if named else None

    def _fail(self, el: Element, part: Part | None, lines: list[_Line], count: int) -> list[_Line]:
        """Mark the nodes around a part that could not be resolved, and return *count* dead lines."""
        self._unresolved(lines)
        if part is not None:
            self._unresolved([self.out.pin(el.device, name) for name in part.pin_names])
        return [None for _ in range(count)]

    def _mean(self, ep: Endpoint, el: Element, lines: list[_Line]) -> None:
        """Note the Load that the hint of `no-default` names for *el*, such as the coil in `feed(C1)`.

        Its pins have no finding beside that one. They keep theirs when the
        load takes another number of lines, and so does a Return pin when the
        row has no `ret=`. A row that means the contact hides the open pins of
        the coil too, until the row names the contact.
        """
        load = meant_load(el.device, el.relay)
        if load is None:
            return
        owner, _, part = load
        if len(part.ins) != len(lines) and not _any_dead(lines):
            return
        returned = self._ret_block(ep) is not None
        pins = [p.name for p in part.pins if returned or p.function != "Return"]
        ins, each = ({self.out.pin(owner, n) for n in names} for names in (part.ins, pins))
        self.meant.append((self._with_mounted(ins), self._with_mounted(each)))

    def _bind(self, block: WireBlock, out: list[_Line]) -> None:
        points = block.points
        if not points:
            return
        for point in points:
            self.bound_at[id(point)] = Place("as", self.sheet, block.where)
        if len(points) == 1:
            self.lines[id(points[0])] = out
            self.out.bound += [(points[0], n) for n in out if n is not None]
            return
        if len(points) != len(out) and not _any_dead(out):
            names = ", ".join(p.name or "_" for p in points)
            self._report(
                "line-count",
                site(
                    block.where, f"ends on {len(out)} lines, and `as ({names})` names {len(points)}"
                ),
                hint="name one point per line, or name the whole end with `as NAME`",
            )
        for point in points:
            line = out[point.line] if point.line < len(out) else None
            self.lines[id(point)] = [line]
            if line is not None:
                self.out.bound.append((point, line))

    def _line_count(
        self,
        el: Element,
        part: Part,
        takes: int,
        given: int,
        via: Sequence[AddedJumper] = (),
        poles: Sequence[tuple[Pin, Pin]] = (),
    ) -> None:
        rec = el.device
        name = py_name(rec.tag)
        lines = _count(takes, "line")
        what = _count(takes, "pole") if isinstance(part, Through) else lines
        label = f"takes {what}, and the row brings {_count(given, 'line')}"
        hint: Words = f"start the row from {lines}, or use a part of {name} that takes {given}"
        # The name of a contactor means its poles, and the row can mean one of its contacts.
        fit = contact_names(rec, el.nc, given) if isinstance(part, Through) else None
        contacts = "" if fit is None else Hint(f", or name a contact that takes {given}: ", fit)
        if contacts:
            hint = Hint(f"start the row from {lines}", contacts)
        options = [j.jumper.when for j in via if j.jumper.when is not None]
        option = self._option_for(rec, poles, given)
        if options:
            label = f"takes {lines} with {options[0]}=True, and the row brings {given}"
            hint = f"start the row from {lines}, or remove {options[0]}=True"
        elif via:
            label = f"takes {lines} through its jumpers, and the row brings {given}"
            hint = f"start the row from {lines}"
        elif option is not None:
            load = option.replace("_", "-")
            hint = Hint(
                f"start the row from {lines}, or, for a {load} load, declare ",
                Code(f'{rec.type}("{rec.tag}", ..., {option}=True)'),
                contacts,
            )
        elif isinstance(part, Through):
            every = self._poles(rec, part, el.nc)
            if len(poles) < len(every):
                rest = f"the row brings {_count(given, 'line')}"
                label = f"takes {what}, because .spare() names the others, and {rest}"
            if given <= len(every) > 1 and not contacts:
                hint = (
                    f"start the row from {lines}, or make .spare() name both pins "
                    "of each pole that the row does not use, and no other pole"
                )
        self._report("line-count", site(el.where, label), hint=hint)

    def _option_for(
        self, rec: DeviceRec, poles: Sequence[tuple[Pin, Pin]], given: int
    ) -> str | None:
        """Return an option of *rec* whose jumpers would make *poles* take *given* lines."""
        for (owner, option), added in self.optional.items():
            if owner != id(rec) or not poles:
                continue
            jumpered = {node: list(ends) for node, ends in self.jumpered.items()}
            for j in added:
                jumpered.setdefault(j.a, []).append(j.b)
                jumpered.setdefault(j.b, []).append(j.a)
            if len(self._routes(rec, poles, jumpered)[0]) == given:
                return option
        return None

    def _label_count(self, el: Element, lines: int) -> bool:
        if not el.labels or len(el.labels) == lines:
            return True
        self._report(
            "label-count",
            site(el.where, f"{len(el.labels)} wire numbers for {lines} lines"),
            hint="write one number per line that leaves the part, separated by commas",
        )
        return False

    # ── .pin() ──────────────────────────────────────────────────────────

    def _declaration(self, decl: PinDecl) -> None:
        rec = decl.device
        out = self.out
        out.used.add(id(rec))
        if decl.target is None:
            return
        if self._gone(rec):
            # The listing finding covers the pins of a block that the build dropped.
            out.unresolved.update(out.pin(rec, name) for name in out.effective[id(decl)])
            return
        if isinstance(decl.target, Element):
            out.used.add(id(decl.target.device))
        names = out.effective[id(decl)]
        if not names:
            return
        if decl.details.color is not None:
            fix = "state one color. For two colors, write two .pin() calls"
            self._counted(decl.details.color, 1, fix)
        if isinstance(decl.target, Switched):
            self._switched(decl, decl.target, names)
            return
        lines = self._source(decl.target)
        if len(lines) != 1:
            self._report(
                "line-count",
                site(decl.target_at or decl.where, f"{len(lines)} lines, and .pin() takes one"),
                hint="name each line with `as (A, B, C)` and pin to one of them",
            )
            return
        target = lines[0]
        if target is None:
            out.unresolved.update(out.pin(rec, name) for name in names)
            return
        itself = [name for name in names if out.pin(rec, name) == target]
        if itself and isinstance(target, _Screw):
            self._report(
                "pin-target",
                site(decl.target_at or decl.where, f"pins {out.nodes[target].text} to itself"),
                hint="name another point for this pin, or leave it out of the pins in this .pin()",
            )
            out.unresolved.update(out.pin(rec, name) for name in names)
            return
        run = self._link_run(decl, names, target) if decl.jumpered else None
        if run is None:
            for name in names:
                self._connect("pin", target, out.pin(rec, name), decl.where, decl=decl)
            return
        out.runs.append(run)
        for connection in run_connections(out, run, run.pins):
            self.order = max(self.order, connection.order)
            out.connections.append(connection)

    def _switched(self, decl: PinDecl, target: Switched, names: tuple[str, ...]) -> None:
        """Connect an odd return: from the pin through the contacts, then to the point.

        The contacts take one line, as in a `wire()` header, and the wire
        from the last contact to the point is the .pin()'s own.
        """
        rec = decl.device
        out = self.out
        problem: tuple[str, Where | None, str, Words] | None = None
        if len(names) == 1 and names[0] in rec.earths:
            # The And runs from the pin to the rail, and a row runs from the rail to the pin.
            path = code_list([code_of(item) for item in reversed(target.items)])
            row = Code("with power(", code_of(target.end), "), wire(", path, "): feed(")
            problem = (
                "pin-target",
                decl.target_at or decl.where,
                "a ground line through other places, and .pin() names one point",
                Hint("write the ground line as a row: ", Code(row, rec.earth_code(names[0]), ")")),
            )
        elif decl.jumpered:
            problem = (
                "pin-target",
                decl.where,
                "jumpered=True on a switched return",
                "remove jumpered=True. Contacts in .pin() switch one pin, with no jumper",
            )
        elif len(names) != 1:
            problem = (
                "line-count",
                decl.what_at,
                f"{len(names)} pins, and contacts in .pin() switch one",
                "switch one pin with each .pin(), and pin the others to their point",
            )
        elif (pin := rec.pins.get(names[0])) is None or pin.function != "Return":
            problem = (
                "pin-target",
                decl.what_at,
                f"{rec.tag}:{names[0]} is not a Return pin, and contacts in .pin() switch a return",
                "write the contacts in a row to switch any other pin, "
                "such as with wire(~K1): load(LT1)",
            )
        if problem is not None:
            code, at, message, hint = problem
            self._report(code, site(at or decl.where, message), hint=hint)
            out.unresolved.update(out.pin(rec, name) for name in names)
            return
        if isinstance(target.end, Element):
            out.used.add(id(target.end.device))
        ends = self._series(target.items, [out.pin(rec, names[0])])
        lines = self._source(target.end)
        if len(ends) != 1 or len(lines) != 1:
            self._report(
                "line-count",
                site(decl.target_at or decl.where, "contacts or a point of several lines"),
                hint="switch the pin through contacts of one line to a point of one line",
            )
            self._unresolved(ends)
            return
        end, point = ends[0], lines[0]
        if end is None or point is None:
            self._unresolved([end])
            return
        self._connect("pin", point, end, decl.where, decl=decl)

    def _link_run(self, decl: PinDecl, names: tuple[str, ...], target: int) -> Run | None:
        """Return the run of a `jumpered=True` declaration, or None if no supplied link fits it."""
        rec = decl.device
        pins = list(dict.fromkeys(names))
        if not rec.links:
            self._report(
                "jumper-span",
                site(decl.where, f"{rec.type} comes with no jumpers", "jumpered="),
                hint="remove jumpered=True, so that each pin gets its own wire",
            )
            return None
        what = decl.what_at or decl.where
        group = next((g for g in rec.links if set(pins) <= set(g)), None)
        if group is None:
            groups = ", ".join("-".join(g) for g in rec.links)
            self._report(
                "jumper-span",
                site(what, f"no supplied jumper links {', '.join(pins)}"),
                hint=f"name pins that one jumper links ({groups}), and wire the others with "
                "their own .pin()",
            )
            return None
        order = sorted(pins, key=group.index)
        spots = [group.index(p) for p in order]
        missing = [group[i] for i in range(spots[0], spots[-1] + 1) if group[i] not in pins]
        if missing:
            self._report(
                "jumper-span",
                site(
                    what,
                    f"jumpers can't link {order[0]} to {order[-1]} without {', '.join(missing)}",
                ),
                hint=f"add {', '.join(missing)} to the pins, or wire the pins with their own .pin()",
            )
            return None
        self.order += 1
        screw = isinstance(target, _Screw)
        return Run(
            decl,
            int(target),
            pins[0],
            tuple(order),
            tuple(group),
            self.order,
            screw,
            _by(target),
            _as(target),
        )


def run_connections(collected: Collected, run: Run, pins: Sequence[str]) -> list[Connection]:
    """Return the feed wire and the links that join *pins* of *run*.

    The feed lands on the run's feed pin, or on the first pin written in the
    declaration when the feed pin is not among *pins*. A link joins two pins
    only where they are next to each other in the device's link group.
    """
    decl = run.decl
    rec = decl.device
    if not pins:
        return []
    feed = run.feed if run.feed in pins else next(n for n in decl.pins if n in pins)
    where, order = decl.where, run.order
    to = collected.pin(rec, feed)
    out = [
        Connection(
            "feed",
            run.target,
            to,
            where,
            None,
            order,
            decl=decl,
            screw=run.screw,
            a_by=run.by,
            place=Place("pin", None, where, decl),
            a_as=run.named,
        )
    ]
    ordered = sorted(pins, key=run.group.index)
    for a, b in zip(ordered, ordered[1:], strict=False):
        if abs(run.group.index(a) - run.group.index(b)) == 1:
            na, nb = collected.pin(rec, a), collected.pin(rec, b)
            out.append(Connection("link", na, nb, where, None, order, decl=decl))
    return out


def effective_pins(project: RecordedProject, decl: PinDecl) -> tuple[str, ...]:
    """Return the pins that *decl* connects, without those that a label elsewhere overrides.

    Another declaration that names a pin by its label overrides *decl*'s pin
    function for that pin, if the function still reaches another pin. A label
    that takes every pin of the function overrides nothing.
    """
    labeled = {
        pin
        for other in project.pin_decls
        if other is not decl and other.device is decl.device
        for pin in other.pins
        if pin not in other.function_pins
    }
    if set(decl.function_pins) <= labeled:
        return decl.pins
    return tuple(n for n in decl.pins if n not in decl.function_pins or n not in labeled)


def side_text(el: Element) -> str:
    """Return the side of a Through part that *el* names, in a form that `feed()` accepts.

    Every element that names the side has the same text, so a finding says the
    same thing whichever row comes first.
    """
    return side_name(el.device, el.part or "", el.nc)


def side_name(rec: DeviceRec, part: str, nc: bool) -> str:
    """Return the text of one side of the Through part *part* of *rec*, as `side_text` writes it."""
    if len(rec.parts) == 1 and rec.named_on is None and len(rec.names) < 2:
        name = py_name(rec.tag)
    else:
        name = rec.part_text(part)
    return ("~" if nc else "") + name


def side_code(rec: DeviceRec, part: str, nc: bool) -> Code:
    """Return one side of the Through part *part* of *rec*, as `side_name` writes it, in code."""
    whole = len(rec.parts) == 1 and rec.named_on is None and len(rec.names) < 2
    return Code("~" if nc else "", rec.code if whole else rec.part_code(part))


def groups(links: Sequence[tuple[int, int]]) -> Callable[[int], int]:
    """Return a function that maps a node to the first node of the group that *links* join."""
    parent: dict[int, int] = {}

    def find(node: int) -> int:
        parent.setdefault(node, node)
        while parent[node] != node:
            parent[node] = parent[parent[node]]
            node = parent[node]
        return node

    for a, b in links:
        ra, rb = find(a), find(b)
        if ra != rb:
            parent[max(ra, rb)] = min(ra, rb)
    return find


def _count(n: int, word: str) -> str:
    return f"{n} {word}" if n == 1 else f"{n} {word}s"


def _and(items: Sequence[str]) -> str:
    """Return *items* joined as a list in a sentence: "A", "A and B", "A, B and C"."""
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} and {items[-1]}"


def _header_points(items: Sequence[Any]) -> list[Point]:
    found: list[Point] = []
    for item in items:
        if isinstance(item, Point):
            found.append(item)
        elif isinstance(item, Or):
            found += _header_points(item.branches)
        elif isinstance(item, And):
            found += _header_points(item.items)
    return found


def _any_dead(*groups: Sequence[_Line]) -> bool:
    return any(line is None for group in groups for line in group)
