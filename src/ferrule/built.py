"""The built project: plain data that every output reads.

`ferrule.build()` returns a BuiltProject. It holds strings, numbers, ids
(`ferrule.ids`), lists, dicts and the pictures of the sheets only, so nothing
downstream needs the recorder. Each end of a wire, each pin of a point and each pin that a row
uses is a `NodeId`. Wires, bonds and devices refer to a point by its `id`,
a `NodeId` too. A wire's `id` is a `WireId`. `as_dict()` returns
JSON-ready data, with each id as its text: a pin prints as `TAG:PIN`, such
as LS1:2, and a rail prints its name, such as 24vdc or L1.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field, fields, is_dataclass
from decimal import Decimal
from typing import TYPE_CHECKING, Any, Literal, TypeAlias

from ferrule.colors import color_of_marking
from ferrule.findings import Finding, Frame, Where, count
from ferrule.ids import BankId, CoreId, NodeId, PinId, RailId, SupplyId, TerminalId, WireId
from ferrule.layouts import Layout
from ferrule.pictures import Picture

if TYPE_CHECKING:
    from ferrule.positions import Turn
    from ferrule.project import Side
    from ferrule.quantities import Delay, Quantity, Unusable, Value, Voltage


@dataclass(frozen=True)
class BuiltPoint:
    """One circuit point: a set of pins and terminals that are connected.

    `id` names the point in this build. It is the id of one of the point's
    nodes: its first Source pin, else its first rail or supply output whose
    id no other rail or supply output has, else its first pin, terminal,
    bank or core. It does not change when rows are reordered.

    `name` is the point's wire number or rail name. It is None when the point
    has no wire, such as the point that mounting an overload on its contactor
    makes.
    `origin` says where the name came from:

    - `"rail"`: a Rail, or a supply output labeled with its name.
    - `"inline"`: a number written in a row, such as `PB1("1")`.
    - `"lock"`: a line of the drawing's lock.
    - `"derived"`: a number that this build gave the point.

    `pins` lists the device pins on the point, and then its terminals, banks
    and cores, such as TB4:9, TB2:P and CBL3:BN.
    `rails` lists the ids of the rails and supplies on the point. A bond to earth
    leaves the two points apart, so it adds no name.
    `as_names` lists the names that `with wire(...) as NAME` gave the point.

    `supplies` lists the rails and supplies whose stated voltage reaches the
    point. The voltage reaches it through wires, terminals and the poles of
    contacts (volts.py). A supply is listed by its tag, such as PWS1.
    `volts` is the voltage that they all state: a rail's voltage, or the
    voltage between a supply's two outputs. So the 0 V side of a 24 V DC
    supply shows 24 VDC too. `volts` is None when the list is empty, or when
    the rails and supplies on it state different voltages.

    `protection` lists the tag of each device whose protective part, such
    as a fuse, protects the point, sorted by tag. The
    list is empty when no protective part does.
    """

    id: NodeId
    name: str | None
    origin: Literal["rail", "inline", "lock", "derived"] | None
    pins: tuple[NodeId, ...]
    rails: tuple[RailId | SupplyId, ...]
    wired: bool
    as_names: tuple[str, ...] = ()
    supplies: tuple[str, ...] = ()
    volts: Voltage | None = None
    protection: tuple[str, ...] = ()


RowWay: TypeAlias = Literal["lands", "leaves"]
"""How a row draws a wire at a core of a cable: it lands on the core, or it goes on from there."""


@dataclass(frozen=True)
class BuiltPlace:
    """A place in the drawing file that puts an end of a wire on a sheet.

    `kind` is `"row"` for a `power()` call, a `wire()` header or an end,
    `"ret"` for a block's `ret=`, `"pin"` for a `.pin()`, and `"as"` for the
    `wire()` block whose `as` names the point that the end comes from.
    `sheet` is the number of the sheet that holds the place. A `.pin()` is
    on no sheet, so it is None there. `file` and `line` point at the place.
    """

    kind: Literal["row", "ret", "pin", "as"]
    sheet: int | None
    file: str
    line: int


def place_order(place: BuiltPlace) -> tuple[bool, int, str, int, str]:
    """Return the key that sorts places: by sheet, a `.pin()` last, then by file, line and kind."""
    return (place.sheet is None, place.sheet or 0, place.file, place.line, place.kind)


@dataclass(frozen=True)
class BuiltWire:
    """One conductor, from one end to the other, with the number of its point.

    An end is a pin, a rail's name, a terminal such as TB4:9, or a cable core
    such as CBL3:BN. When no terminal is left for the wire, the end is the
    strip, such as TB4, or the bank, such as TB2:P.
    `kind` is `"wire"` for a wire that a row, a `ret=` or a `.pin()` asks for,
    `"jumper"` for a wire that a device's options add, such as the
    single-phase jumper, and `"bar"` for a jumper bar between two
    terminals of a bank. The build derives the bars from the terminals
    that the wires use: they chain the terminals of each bank that wires
    end at, in the strip's order, as TB:1 to TB:2 and TB:2 to TB:3. A bar
    has no number, no sheet and no line in the lock, the wire list leaves it out,
    and its file and line are the strip's. The bars come
    after every other wire. `point` is the id of the point whose name the wire
    carries. A wire that bonds a source to earth carries the earth point's
    name. `point` is None only for a bar whose terminals are on no point.
    That can happen when two banks of a strip repeat a marking, because a
    `TerminalId` holds the strip and the marking but not the bank. So a
    wire that ends on one bank's terminal also marks the other bank's
    terminal with that marking as used.
    `file` and `line` point at the row, the `ret=` or the declaration that
    asks for the wire. When rows or `ret=` points ask for it, they
    point at the one with the smallest file and line among them. Otherwise
    they point at the declaration with the smallest file and line. The
    order of the rows does not change them. `sheet` is the number of the
    sheet that holds that row or `ret=`, as `BuiltSheet.number` gives it.
    It is None when only a declaration asks for the wire.

    `chain` is True on each wire that a row in a `chain()` of two or more rows
    asks for.

    `drawn` holds the start and the end of the wire as the rows draw it, when they
    are not its own. The rows join each branch of an `Or` to the first one. When the
    build joins it to the branch before it instead, `drawn` has the ends that the
    rows draw.

    A mounted plug pin carries no wire. A wire that a row draws to one ends at the
    socket pin that holds it, and `drawn` holds the ends as the row draws them. A pin whose
    wire runs through a pre-made cable is the exception, such as a CLICK
    card's X1 in a ZIPLink cable. The page draws the cable up to where the
    wire lands. So `drawn` holds the wire's own end, which is the
    module's terminal (`BuiltDevice.cords`). The lead of a
    cordset is not drawn apart from its sensor. So `drawn` holds the
    sensor's pin PX1:BK for a wire that ends at the lead CB:BK of a cordset
    with a tag of its own. `drawn` is None on every other wire. It is None too
    when the plug pin prints as the socket pin under it, as a relay's pin
    in a base does, because the row then draws the wire's
    own ends.

    `places` holds, for each end, the places in the file that put that end
    on a sheet, sorted. The ends are `drawn` on a wire that
    has them, and `start` and `end` on any other wire. A row, a `power()`
    or a `ret=` puts both ends of its wire on its own place. A `.pin()`
    puts both ends of its wire on its own place, which is on no sheet, and
    on the place of each row that names one of its pins on a line of a part,
    as a load names its Return pins. The far end of a `.pin()`, such as a
    contact of an odd return, puts nothing there. A jumper that a type
    declares is on the places of the rows that name its pins. An end that
    comes from an `as` name is on the place of the block whose `as` names it
    too. A bar is on the places of the wires' ends at the terminal that it
    runs into, at both of its ends.

    `sheets` lists the numbers of the sheets of those places, sorted: the
    sheets that draw the wire. An earth pin, a Return pin that no part
    holds and a pin of a block that only its figure draws are on no row,
    so a wire that only a `.pin()` asks for to such a pin is on no sheet.
    A page can still draw such a wire at a free pin of a ZIPLink cable
    (`BuiltFreePin.alone`).

    `ways` says how the rows draw the wire at its `start` and at its `end`, for
    an end that is a core of a cable. In `power(P), wire(W1[1]): load(H1)`, the
    row lands on W1:1 and then leaves it. So the wire from P has "lands" at
    the core, and the wire to H1 has "leaves". The wire of a `ret=` leaves the
    core that the `ret=` names. The join of an `Or` leaves each core that it
    joins, because the row goes on from every branch. A `.pin()` is no row, so
    a core has None on a wire that only a `.pin()` asks for. It has None too
    when one row lands on it and another leaves it by the same wire. An end
    that is no core always has None.

    `color` is the color of the wire, such as "ORG" or "WHT/BLU"
    (wire_colors.py), or None when the build can't tell it. `gauge` is the
    size that `gauge=` states for the wire, such as "14 AWG", and
    `wire_kind` is the kind that `kind=` states, such as "HIGH TEMP"
    (wire_details.py). Each is None when the drawing states none. The gauge
    of a wire that is a core of a cable is the size that the cable's class
    states. Where cores of two sizes meet, it has both, such as
    "18 AWG, 16 AWG". `mark` holds the words that a page prints beside a
    slash across the wire, such as "ORG", "14 AWG" and "HIGH TEMP". It has
    only what a row or a `.pin()` states, and nothing that a supply states
    for its whole circuit or that a cable states for its cores.

    `id` names the wire in this build. It is a `WireId`, and no two wires
    of a build print the same id. The id prints like this:

    - It is the two ends joined by ">", such as "OL1:96>C1:A1". The ends
      are `drawn` on a wire that has them, and `start` and `end` on any other
      wire.
    - The ends are in the direction that the rows and declarations draw the
      wire. When two of them draw it in opposite directions, such as
      `R1.pin(Return, R2["A2"])` and `R2.pin(Return, R1["A2"])`, the ends
      are in sorted order instead.
    - When two wires have the same ends, such as a jumper beside a wire,
      each one after the first gets "#2", "#3" and so on. Wires come before
      jumpers. Then a wire comes first when the first line in the file
      that asks for it comes first.

    Reordering the rows or the declarations does not change an id, with
    two exceptions. An end that is a new terminal pick can move to another
    terminal. Two wires with the same ends that the same lines ask for can
    swap their "#n".
    """

    number: str | None
    start: NodeId
    end: NodeId
    kind: Literal["wire", "jumper", "bar"]
    sheet: int | None
    file: str
    line: int
    point: NodeId | None
    chain: bool = False
    drawn: tuple[NodeId, NodeId] | None = None
    id: WireId = field(kw_only=True)
    places: tuple[tuple[BuiltPlace, ...], tuple[BuiltPlace, ...]] = ((), ())
    ways: tuple[RowWay | None, RowWay | None] = (None, None)
    color: str | None = None
    gauge: str | None = None
    wire_kind: str | None = None
    mark: tuple[str, ...] = ()

    @property
    def sheets(self) -> tuple[int, ...]:
        """The numbers of the sheets that draw the wire: those of its `places`, sorted."""
        return tuple(sorted({p.sheet for end in self.places for p in end if p.sheet is not None}))


@dataclass(frozen=True)
class BuiltBond:
    """A connection that bonds a source's point to the earth point, without joining them.

    The source can be another earth rail.

    `point` and `earth` are point ids.
    """

    point: NodeId
    earth: NodeId


@dataclass(frozen=True)
class BuiltInterlock:
    """A mechanical interlock that is mounted on two devices or more.

    It keeps the devices with the tags `hosts` from closing together. `name`
    is how a message names the interlock (`DeviceRec.called`), and `where` is its
    declaration.
    """

    name: str
    hosts: tuple[str, ...]
    where: Where


@dataclass(frozen=True)
class BuiltLink:
    """A jumper link supplied with a device, between two adjacent pins.

    `fitted` is False when the build leaves the link out because the two pins
    are not jumpered together, such as RS4N-DE 15 and 16 when 16 is on
    another point.
    """

    device: str
    pins: tuple[str, str]
    fitted: bool


@dataclass(frozen=True)
class BuiltTerminal:
    """A terminal that the build picked for one wire on a bank.

    `strip` is the strip's tag. `number` is the terminal's number, or the marking
    that the strip gives it. `key` is the bank and the other end of the wire, such as
    "TB2:P LS1:13". `origin` is `"lock"` when the lock has the wire on this terminal, and
    `"derived"` when it does not. A bank terminal with two wires is listed twice, and
    terminals of one bank may have the same `number`.
    """

    strip: str
    number: int | str
    key: str
    origin: Literal["lock", "derived"]


@dataclass(frozen=True)
class BuiltPart:
    """One part of a device: its name in the type, its role, its pins and its symbol.

    A contact that has the position of a contact of a mounted block has its
    numbers in its name, such as "aux[83..84]", as rows name it.

    `symbol` is the `symbol=` that the device type writes on the part, such
    as "coil" or "plc_input". A part whose type writes none has the default
    of its role, such as "path" for a Through part. It is always a name
    that every symbol set lists (`ferrule.symbols.NAMES`). The build turns
    any other name into `BOX`, and reports it (`symbol-unknown`).

    `color` is the color that `color=` states for a lamp, as the drawing
    writes it, such as "green". It is None for a lamp with no `color=` and
    for any other part.

    `address` is the PLC address that the device type states for the part
    with `address=`, as the type writes it, or None. A CLICK CPU states
    "X001" for its `x[1]`.

    `contact` is True for a contact set, such as a relay's. It is False for
    an output that switches with no contact, such as a sensor's or a PLC's.

    `delay` is the delay of a contact that a timer moves. It is None for any
    other part.

    `turn` holds the positions of a selector switch and the ones that close
    the contact. It is None for any other part.

    `relay` is the name that `relays=` gives the relay with this part, such
    as "R5" on the module R5-8. The page prints it as the tag of the part.
    It is None for any other part.

    `poles` holds the two pins of each pole of a Through part, in the order
    that current flows, such as M1:1L1 and M1:2T1. On a contact, they are the
    poles of its normally open side, and `nc` holds those of its normally
    closed side. Both hold the ids that the wires, the rows and
    `BuiltProject.spares` use, and both are empty for a part of any other
    role.

    `shown_as` is the tag and the part of the symbol that draws the part, when
    the tag is not the device's. A mounted block keeps its own tag when one of
    its labels or pin names is already in use on its host. The sheets then
    draw part "aux[6]" of M1 as ("AUX1", "aux[6]"). It is None for any other part.
    """

    name: str
    role: str
    pins: tuple[str, ...]
    symbol: str
    address: str | None = None
    contact: bool = False
    delay: Delay | None = None
    turn: Turn | None = None
    relay: str | None = None
    poles: tuple[tuple[PinId, PinId], ...] = ()
    nc: tuple[tuple[PinId, PinId], ...] = ()
    shown_as: tuple[str, str] | None = None
    color: str | None = None


@dataclass(frozen=True)
class BuiltRailRef:
    """A rail that a row or a `.pin()` names, such as `PE`."""

    name: str
    kind: Literal["rail"] = field(default="rail", init=False)


@dataclass(frozen=True)
class BuiltPointRef:
    """A point that `with wire(...) as NAME` names.

    `name` is the name that `as` gives it, or None when the target is not a
    plain name. `points` lists the ids in `BuiltProject.points` of the
    points that the name stands for. `as NAME` on a wire of three lines
    stands for three points. The list is empty when the name reaches no
    point. A finding reports that.

    `row` is the number of the row that has the name. A file can use one
    name for several rows, as Python allows, and they can be on one point.
    The numbers then say which row a reference means. They follow the order
    of the file, so test them only for equality. The composer also sorts by
    them, to choose between equal ways through two rows with one name on the
    same points. A name of a row and each reference to it are equal values.
    """

    name: str | None
    points: tuple[NodeId, ...]
    row: int
    kind: Literal["point"] = field(default="point", init=False)


@dataclass(frozen=True)
class BuiltPinAt:
    """A pin that a row uses, and the id of the point that it is on.

    `pin` is the id of the end, such as `PinId("OL1", "95")`, which prints
    as the wire list writes it. A bank that a row
    names whole is a `BuiltBankRef`, whose pin is the terminal that its
    cell draws (see there).
    `point` is None when the pin is on no point.

    `wire` is the id of the wire that the row draws to the pin, from the
    item before it. On a Return pin of a load, it is the wire that `ret=`
    asks for. On a supply output that `power()` labels, such as
    `PWS1.pos("24vdc")`, it is the wire from the output to its name. It is
    None when the row draws no such wire, such as at a pin that a supplied
    link already reaches.

    `start` is set where a row of a `chain()` of two or more rows comes in. It is the place
    where the block starts, such as SS1:2. When only a `.pin()` feeds the first row, and its wire
    ends at a row of the chain, it is the place where that wire starts, such as TB1:1. The page
    draws each row as a branch of one line from there. The wire of a later row starts at a screw
    of the row before it, such as R1:A1.
    """

    pin: NodeId
    point: NodeId | None
    wire: WireId | None = None
    start: NodeId | None = None


@dataclass(frozen=True)
class BuiltPartRef:
    """A device, a strip or a cable, or one of its parts, as a row names it.

    - `device` is the tag. It names a device in `BuiltProject.devices`, a
      strip in `BuiltProject.strips` or a cable in `BuiltProject.cables`.
    - `part` is the part's name in the device's type, such as "trip". On a
      strip it is the part of a terminal, such as "[3]", or the name of the
      bank of a terminal that the row names, such as `TB1.B2`. A bank that
      the row names whole is a `BuiltBankRef`.
      On a cable it is a core, such as "[2]" or "BN". `part` is None when
      the row names a screw. It is also None when the row names a bare
      device that has no default part. A finding reports that.
      For the part of a block mounted on M1, `device` is "M1" and `part` is
      the name that rows use on M1, such as "aux[2]".
    - `text` is the name that the row uses, such as `OL1.trip.nc`, or
      `M1.aux[2]` for the part of a block that is mounted on M1.
    - `written` is the text in the source, such as `DC_24V` for
      `PWS1.pos("24vdc")`. It is None when the recorder can't read the
      source.
    - `nc` is True when the row writes `.nc`. `mark` is the side as the row
      writes it: ".nc", ".no" or nothing.
    - `labels` are the wire numbers or supply names that the row writes on
      the part, one for each line.
    - `screw` is the pin that the row names in brackets, such as "X1" for
      `L1["X1"]`, or the pin that `M1.earth` means. Otherwise it is None.
    - `terminal` is the terminal of a bank that the row names, such as
      `X1:1.1`, or None.
    - `pins` has one entry for each line of the part. Each entry lists the
      pins that the line uses, in the order that current flows, with their
      points.
      - A Through part in a `wire()` header, or one that a `power()` starts
        from, lists the line pin and then the load pin of each pole that
        the line runs through. `OL1.trip.nc` gives
        `((OL1:95, point), (OL1:96, point))` for its one line.
      - A load or an input that a row ends on lists the pin of each input.
        On a load, the line of each input then lists all the load's Return
        pins, such as `C1:A1` and then `C1:A2`. A latching coil with inputs
        A1 and B1 and a shared Return pin A2 lists A2 on both lines. The
        wire list still lists each wire to A2 once.
      - A source, a screw, a terminal or a core lists its one pin on each
        line.
      - A part that a `.pin()` names lists its pins as it would at the
        start of a `power()`. A part that can't start a line, such as a
        coil, is reported, and the entry's target is None.
      `pins` is empty when the build could not resolve the part. A finding
      reports that.
    """

    device: str
    part: str | None
    text: str
    written: str | None
    nc: bool
    labels: tuple[str, ...]
    screw: str | None = None
    terminal: str | None = None
    pins: tuple[tuple[BuiltPinAt, ...], ...] = ()
    mark: str = ""
    kind: Literal["part"] = field(default="part", init=False)


@dataclass(frozen=True)
class BuiltPick:
    """One wire that starts or ends at a bank named whole, with the terminal that the build picked for it.

    `terminal` is the id of the wire's end at the bank: a `TerminalId`,
    such as TB1:3, or the bank's `BankId`, such as TB1:P, when the wire got
    no terminal because the bank was full. `wire` is the wire's id.
    """

    terminal: TerminalId | BankId
    wire: WireId


@dataclass(frozen=True)
class BuiltBankRef:
    """A bank of a strip that a row, a `power()`, a `ret=` or a `.pin()` names whole, such as `TB1.P`.

    `device` is the strip's tag and `part` the bank's name. `text` is the
    name of the bank, such as `TB1.P`, also when the row writes `TB1["6.."]`.
    `written` and `labels` are as on a `BuiltPartRef`.

    `picks` lists each wire that starts or ends at the name, with the
    terminal that the build picked for it, in the order of
    `BuiltProject.wires`. A terminal that two wires share is in two picks.
    The wires include every wire that leaves the bank through the row's
    `as` point. When one bank ends two branches of an `Or`, the first of
    those branches lists the wire that leaves the `Or`. A bank that no wire
    starts or ends at has no picks.

    `pins` has one entry for its one line, as on a terminal: the pin that
    the line draws the bank at. That is the terminal of the first pick. When
    there is none, it is the terminal that the row's wire lands on, or the
    bank, such as `"TB1:P"`. Its `wire` is the wire that the row draws to
    that terminal from the item before it, or None.
    `pins` is empty when the build could not resolve the bank.
    """

    device: str
    part: str
    text: str
    written: str | None
    labels: tuple[str, ...]
    pins: tuple[tuple[BuiltPinAt, ...], ...] = ()
    picks: tuple[BuiltPick, ...] = ()
    kind: Literal["bank"] = field(default="bank", init=False)


BuiltRef: TypeAlias = BuiltPartRef | BuiltBankRef
"""A part, a terminal, a core or a screw that a row names, or a bank that it names whole."""


@dataclass(frozen=True)
class BuiltGround:
    """The earth rail that a row ends on, as in `feed(PE)`.

    `name` is the rail's name. `pins` has one entry for the row's one line,
    as on a terminal. Its pin is the rail, and its `wire` is the wire that
    lands on the rail. Its `point` is the point of the line. When the row
    grounds a supply, that is the point of the supply and not of the rail
    (`BuiltBond`). `pins` is empty when the build landed no wire on the rail.
    A finding reports that.
    """

    name: str
    pins: tuple[tuple[BuiltPinAt, ...], ...] = ()
    kind: Literal["ground"] = field(default="ground", init=False)


@dataclass(frozen=True)
class BuiltLines:
    """Places that a row names in parentheses, one for each line, such as `(TB1[1], TB1[2])`."""

    places: tuple[BuiltRef, ...]
    kind: Literal["lines"] = field(default="lines", init=False)


@dataclass(frozen=True)
class BuiltBranches:
    """An `Or` or an `And` in a wire header.

    `kind` is "or" for parallel branches and "and" for contacts in series.
    `items` lists the branches of an `Or`, or the items of an `And`, in the
    order that the row writes them.

    On an `Or`, `joins` and `leaves` have an entry for each line. The line
    leaves the `Or` from the end of one branch. A wire joins the end of
    each other branch to that end.

    - `joins[line][branch]` is the id of the wire that joins the end of
      that branch on that line, or None. It is None on the branch that the
      line leaves from. It is None when the branch ends on a node that an
      earlier branch ends on too. It is None when the branch is an `Or`
      whose ends on that line are separate terminals, because a wire joins
      each of them. That `Or` lists those wires. The wire can belong to the
      `Or` around this one, when this `Or` ends a branch of it.
    - `leaves[line]` is the index of the branch that the line leaves from.
      The wire from that end to the next part is named on the next part's
      pin (`BuiltPinAt.wire`). It is None when the `Or` around this one
      joins that end, so that `joins` already names its wire. It is None
      too when the line has no such end.

    `points` has an entry for each line of an `Or` too. `points[line]` is
    the id of the point that the line is on where it leaves the `Or`, or
    None. A renderer draws the join of the line on that point. A branch
    whose end on the line is on another point is not joined there, and a
    finding says why. The entry is None when the build joins no end on the
    line. When this `Or` ends a branch of the `Or` around it, and its ends
    on the line are separate terminals, the entry is the point where the
    `Or` around it joins them. It is None when the `Or` around it leaves
    the branch out, as it does after `bypassed` or `line-count`.

    All three are empty on an `And`, and on an `Or` that the build could
    not resolve.
    """

    kind: Literal["or", "and"]
    items: tuple[BuiltItem, ...]
    joins: tuple[tuple[WireId | None, ...], ...] = ()
    leaves: tuple[int | None, ...] = ()
    points: tuple[NodeId | None, ...] = ()


@dataclass(frozen=True)
class BuiltWindow:
    """The window of a sensor that lines of a row pass through, such as that of a current transformer.

    The wires are not cut there, so it has no pins. `device` and `part` name
    the sensor and its Window part. `line` is the number of the one line that
    passes, as in `(CT1, ..., ...)`, or None when every line of the row does.
    `wires` has the id of each wire that passes through the window at this
    place. In a chain, that is only the wire to the first row.
    """

    device: str
    part: str | None
    wires: tuple[WireId, ...]
    line: int | None = None
    kind: Literal["window"] = field(default="window", init=False)


BuiltItem: TypeAlias = (
    BuiltRailRef
    | BuiltPointRef
    | BuiltPartRef
    | BuiltBankRef
    | BuiltGround
    | BuiltLines
    | BuiltBranches
    | BuiltWindow
)


@dataclass(frozen=True)
class BuiltEnd:
    """`load(...)`, `sense(...)` or `feed(...)`: where a row ends.

    `kind` is the verb. `item` is the part, the places or the earth rail
    that the row ends on. `comment` is the text of the `comment()` that
    describes the row, or None.
    """

    kind: Literal["load", "sense", "feed"]
    item: BuiltRef | BuiltLines | BuiltGround
    comment: str | None
    file: str
    line: int


@dataclass(frozen=True)
class BuiltRow:
    """`with wire(...)`: the parts that current passes through, in order, and what they feed.

    `items` is the wire header, in the order that the row writes it. `body`
    lists the blocks and the ends inside the wire, in source order.
    `points` lists the points that `as` names, one for each name in the
    target, in order. `pinned` lists each pin that a `.pin()` puts on one
    of those points, such as `K1:A2`, when the pin's device is not drawn
    as a block. A renderer draws those pins in this row.
    It draws the pins of a block with the
    block.
    """

    items: tuple[BuiltItem, ...]
    body: tuple[BuiltPower | BuiltRow | BuiltEnd, ...]
    points: tuple[BuiltPointRef, ...]
    pinned: tuple[PinId, ...]
    comment: str | None
    file: str
    line: int
    kind: Literal["wire"] = field(default="wire", init=False)


@dataclass(frozen=True)
class BuiltPower:
    """`with power(...)`: where a circuit starts, and what it feeds.

    `sources` lists what the block starts from, in the order that the call
    writes them. `ret` is what `ret=` names, or None without `ret=`. It is
    None too when the value is not a point. A finding reports that. `body`
    lists the blocks and the ends inside the block, in source order.
    """

    sources: tuple[BuiltItem, ...]
    ret: BuiltRailRef | BuiltPointRef | BuiltRef | None
    body: tuple[BuiltPower | BuiltRow | BuiltEnd, ...]
    comment: str | None
    file: str
    line: int
    kind: Literal["power"] = field(default="power", init=False)


@dataclass(frozen=True)
class BuiltSheet:
    """One `with Sheet(...)` block and the power blocks on it, in source order.

    `number` is the sheet's number. `origin` is "stated" when `number=`
    gives it. Otherwise it is "derived". The build gives each sheet
    without `number=` one more than the sheet before it, in source order.
    If the first sheet has no `number=`, it is sheet 2, because sheet 1 is
    the drawing index. No two sheets have one number: when the file gives two
    sheets the same one, the build gives one of them a free number, with the
    origin "derived".
    `title` is None when the title is not text. A finding reports that.
    `show` lists the tags of the strips, cables and devices that `show=` places on
    the sheet. `marks` holds the tag and the place of each device in it.
    `pictures` holds the picture files and the layouts of `show=`, in its order.
    """

    number: int
    origin: Literal["stated", "derived"]
    title: str | None
    show: tuple[str, ...]
    blocks: tuple[BuiltPower, ...]
    file: str
    line: int
    marks: tuple[tuple[str, Frame], ...] = ()
    pictures: tuple[Picture | Layout, ...] = ()


@dataclass(frozen=True)
class BuiltPin:
    """One `.pin(what, point)` entry of a device.

    `what` is the first argument as the declaration writes it, such as
    "Return" or "1..4". `pins` are the device's pins that the entry
    connects. A screw label that another `.pin()` puts elsewhere is left
    out. `target` is the point that the entry names. It is None when the
    entry names something that is not a point. A finding reports that.
    It is an "and" `BuiltBranches` for an odd return, such as
    `.pin("X2", And(K1.nc, DC_0V))`: the contacts, then the point after them.
    `jumpered` is True for `jumpered=True`.
    """

    what: str
    pins: tuple[str, ...]
    target: BuiltRailRef | BuiltPointRef | BuiltRef | BuiltBranches | None
    jumpered: bool
    file: str
    line: int


@dataclass(frozen=True)
class BuiltNote:
    """The `note=` of a `.spare()` and the spare conductors that have it.

    `text` is the note, such as "cut". `tag` is the tag of the thing that
    prints it: the cable W4 for a core, or the sensor PX1 for a lead of its
    cordset or its pigtail. A cordset on no device has its own tag here.
    `cores` lists the markings of the conductors, in the order of their
    cable. No wire of the build ends at any of them. `file` and `line` are
    the place of the first `.spare()` call that gives the note.
    """

    tag: str
    text: str
    cores: tuple[str, ...]
    file: str
    line: int

    @property
    def printed(self) -> str:
        """The line that the page prints, such as "RD, WH cut"."""
        return f"{', '.join(self.cores)} {self.text}"


@dataclass(frozen=True)
class BuiltCable:
    """One declared cable.

    `description` is None when the declaration gives none, or gives one
    that is not text. A finding reports the second case. `link` is False
    for a cable between two locations, and True for a link between two
    ports. `ends` holds the names of the two locations, or the two ports
    written as `TAG.part`, such as `PLC1.ethernet`. It is None when `ends=`
    names neither. A finding reports that. `places` holds the name of the location at each
    end. That of a port is the location of its device, or None. `cores` lists the markings of
    the cores in order. A link has no cores. `shield` is the name of the
    location where the shield's drain is grounded, or None. It is None too
    when `shield=` is not one of the cable's locations. A finding reports
    that. `part`, `maker` and `catalog` are the part facts that the cable's
    class states, or None. `gauge` is the size that the class states for the
    cores, such as "18 AWG", or None. `colors` maps the marking of a core to its
    color, as the drawing or the class writes it. A core with no stated color
    is not in it.
    """

    tag: str
    description: str | None
    link: bool
    ends: tuple[str, str] | None
    places: tuple[str | None, str | None]
    cores: tuple[str, ...]
    shield: str | None
    file: str
    line: int
    part: str | None = None
    maker: str | None = None
    catalog: str | None = None
    gauge: str | None = None
    colors: Mapping[str, str] = field(default_factory=dict)

    def printed(self, core: str) -> tuple[str, ...]:
        """Return the words that a page prints at *core*: its marking, and then its color.

        A core whose marking is its color, such as GNYE, prints it once.
        """
        color = self.colors.get(core)
        if color is None or color_of_marking(core) is not None:
            return (core,)
        return core, color


@dataclass(frozen=True)
class BuiltTerminalPart:
    """What the part class of a strip's terminals states about them.

    `part`, `maker` and `catalog` are the part's facts. `generic` is
    the generic type, such as "Terminals". `part_class` is the class's
    module and qualified name. `wires`, `levels`, `kind` and `amps` are the
    ratings that the class states, or None. `jumpers` lists each jumper bar
    that fits the terminal as its number of poles and its part number, from
    the shortest. `colors` lists each color that the class states with its
    order number. No check reads `kind` or `amps` yet.
    """

    part: str
    maker: str | None
    catalog: str | None
    generic: str
    part_class: str
    wires: int | None
    levels: int | None
    kind: Literal["plain", "fuse", "disconnect", "ground"] | None
    amps: float | None
    jumpers: tuple[tuple[int, str], ...]
    colors: tuple[tuple[str, str], ...] = ()


@dataclass(frozen=True)
class BuiltStripTerminal:
    """One terminal of a strip.

    `marking` is the text on the terminal, such as "9", "GND" or "5.3". `part` is
    how a row's `BuiltPartRef` names the terminal: "[9]" or "GND" for a
    separate terminal, or the bank's name for a terminal of a bank. `bank`
    is that bank's name, or None for a separate terminal. `point` is the id
    of the point that the terminal is on. It is None when nothing connects
    the terminal. `terminal_part` is what the part
    class of its group states, or None when the group has no part.
    `position` is the number of its block on the strip, from 1 at the left.
    `level` is its level on the block, from 1 at the bottom.
    `color` is the color that the drawing writes for the block, or None.
    `order` is the order number of the block in that color, or None when the
    group has no part.
    """

    marking: str
    part: str
    bank: str | None
    point: NodeId | None
    terminal_part: BuiltTerminalPart | None = None
    position: int = 1
    level: int = 1
    color: str | None = None
    order: str | None = None


@dataclass(frozen=True)
class BuiltBar:
    """A jumper bar that the BOM orders for a bank.

    `bank` is the bank's name. `part` is the bar's part number, and `poles`
    its number of poles. `joins` is the number of terminals that it joins,
    which is less than `poles` when the bar is cut to fit.
    """

    bank: str
    part: str
    poles: int
    joins: int


@dataclass(frozen=True)
class BuiltStrip:
    """One declared terminal strip, with its terminals from left to right.

    `location` is the name of the location that the strip is mounted in.
    `terminals` lists every terminal, separate or in a bank, in the order
    of the strip's groups. A strip declared with no groups has none. `combs`
    lists each pair of banks that a comb joins, by their names. `part`,
    `maker` and `catalog` are the part facts that the strip's class states,
    such as a ZIPLink module's, or None. `bars` lists the
    jumper bars of each bank whose terminals' part lists bars. They cover
    the whole bank, in the sizes that the part lists (`ferrule.bars`).
    `stops` is the place of each end stop, as the number of blocks to its
    left: one at each end, and one after each group that states
    `stop_after=True`. It is empty for a strip with no groups, and
    for a part that you buy whole.
    """

    tag: str
    location: str
    terminals: tuple[BuiltStripTerminal, ...]
    combs: tuple[tuple[str, str], ...]
    file: str
    line: int
    part: str | None = None
    maker: str | None = None
    catalog: str | None = None
    bars: tuple[BuiltBar, ...] = ()
    stops: tuple[int, ...] = ()


@dataclass(frozen=True)
class BuiltCord:
    """One pre-made cable that the wire of a pin runs through, such as a cordset.

    `tag` is the tag of the device that the cable is mounted on: LS1 for
    a cordset on the sensor LS1, and ZL1 for a ZIPLink cable on the
    module ZL1. A ZIPLink cable prints it over its capsule. `type`
    is the cable's class, such as "M12Cord". `description` is the
    description that the declaration gives, or else the cable's part
    number, or None. `core` is the name of the cable's pin that the wire
    runs through, such as "BK" for a cordset's lead or "P1-2" for a
    ZIPLink cable's pin, and `pin` is that pin's id. A pin of an extension
    has the name of the lead that it leads to, such as "BK" for its pin 4 on
    a cordset. `cores` lists the
    name of each pin of the cable, in the order of its class, and
    `spares` lists the pins that lead to a place where no wire of the
    build ends. `plug` is True when the cable's own molded plug meets the
    next piece outward, such as an extension's plug in the receptacle of
    a bulkhead.
    """

    tag: str
    type: str
    description: str | None
    core: str
    pin: NodeId
    cores: tuple[str, ...]
    spares: tuple[str, ...]
    plug: bool


@dataclass(frozen=True)
class BuiltFreePin:
    """A pin of a ZIPLink cable that no row draws, and what the build ties it to.

    `core` is the cable's pin, such as ZL1:P1-5. `terminal` is the module
    terminal and `card` the card's pin that `BuiltProject.ties` ties it
    to, or None where it is tied to none. The module is the strip or the
    device that the cable's wires land in (`BuiltCords.lands`), so its
    terminal can be the pin of a device, such as ZL1:T15. An untagged
    cable in a device takes the device's tag, so its core is the module's
    pin and `terminal` is None. `point` is the id of the built point that
    the core is on, or None when the build left it on no point.

    `wires` holds the wires that a page draws to the terminal, or to the
    core when `terminal` is None. A page names their
    point beside it. `alone` holds those of them whose end there
    no row draws, such as the one that `PLC1.pin("C1", N1)` asks for. Only
    the free pin draws these. A row draws each of the others on a sheet of
    `BuiltWire.sheets`.
    """

    core: PinId
    terminal: TerminalId | PinId | None
    card: PinId | None
    point: NodeId | None = None
    wires: tuple[WireId, ...] = ()
    alone: tuple[WireId, ...] = ()


@dataclass(frozen=True)
class BuiltFreePins:
    """The free pins of one ZIPLink cable that one sheet draws.

    `tag` and `type` name the cable, as `BuiltCord` does. `sheet` is the
    number of the sheet whose rows draw the nearest pin of the cable, in
    the order of `BuiltCord.cores`. So a cable with rows on several sheets
    can have one `BuiltFreePins` for each sheet.

    The sheet that draws a free pin is not the same fact as the sheets whose
    rows draw a wire at its terminal (`BuiltWire.sheets`). One can hold
    without the other.
    """

    tag: str
    type: str
    sheet: int
    pins: tuple[BuiltFreePin, ...]


@dataclass(frozen=True)
class BuiltSpareCores:
    """The spare cores of one cable that have no note, and the sheet that draws them.

    `tag` is the tag of the cable. No wire of the build ends at any of
    `cores`. `shown` is True when a `show=` lists the cable. `sheet` is
    then the lowest number of a sheet with that `show=`, and only the drawings of
    the cable have the cores. Otherwise `sheet` is the first sheet whose
    rows draw a core of the cable, and the cores stand by those rows.
    """

    tag: str
    sheet: int
    shown: bool
    cores: tuple[str, ...]


@dataclass(frozen=True)
class BuiltCords:
    """The pre-made cables between a pin of a device and the place where a wire to the pin lands.

    `cords` lists the cables from the pin outward. `lands` is the id of
    the place where a wire to the pin ends: a terminal of a ZIPLink
    module, or the lead of the last cordset. A cordset's lead has the tag
    of the sensor, such as LS1:BK, or a tag of its own, such as CB:BK.
    `flying` is True when the last cable plugs into nothing, so its pins
    are the ends of the chain, as the leads of a cordset are. It is False
    when a strip or another device takes the last cable.
    """

    cords: tuple[BuiltCord, ...]
    lands: NodeId
    flying: bool

    @property
    def cored(self) -> bool:
        """Whether a page draws the cables as cores.

        It does when the last cable plugs into a strip or another device by
        a plug that is not molded, as a ZIPLink cable plugs into its module.
        The flying leads of a cordset plug into nothing, so the page draws
        no core for them. Nor does it for an extension whose molded plug
        goes into a field box (`BuiltCord.plug`). The molded connector
        leaves no doubt which pin is which, so the page draws chevrons at
        the device's pin and the box's pin on its line instead (`chained_cords`).
        """
        return not self.flying and not self.cords[-1].plug

    @property
    def lead(self) -> str | None:
        """The name that a page prints at the device's pin, such as "BK", or None for a pin that prints its own.

        A pin whose cables end in flying leads prints the lead of the last
        cable. A pin whose cables plug into a device or a strip prints its
        own name.
        """
        return self.cords[-1].core if self.flying else None


@dataclass(frozen=True)
class BuiltDevice:
    """One declared device, its parts, and the point that each pin is on.

    `parts` lists the device's own parts under their type keys, then each
    part of a block mounted on it under the name that rows use on the device,
    such as "aux[2]". The
    block lists that part under its own name too. A pin of such a part has
    the name that it is shown with under the device's tag, such as "53".

    `points` maps each pin name to the id of its point, or to None for a pin
    that no connection reaches. An optional earth pin that no connection
    reaches is not in it. `hosts` are the tags of the devices whose
    sockets take this one's plugs, in the order of its faces. In a stack,
    that is the block below, not the device at the bottom. A device whose
    mounting has a mistake has none. `host` is the tag of the only device
    that holds this one, or None.

    `part`, `maker` and `catalog` are the part number, the maker and the
    part's short description that the device's class states, or None where
    it states none. `type` is the class that the declaration names, such as
    "C0_04THM". `generic` is the name of the first class in the MRO of the
    device's class whose `part` is None, such as "PlcModule" for a
    `C0_04THM`. It equals `type` when the device has no part number.

    `values` lists each draw, rating and voltage that the drawing or
    the device type states, each with the file and line that states it.
    Every number in them is a float above 0.

    `description` is None when the declaration gives none, or gives one
    that is not text. A finding reports the second case.

    `drawn_as` is "block" when the type draws the device as one box with
    every terminal, and None otherwise.

    `sides` maps "north", "south", "east" and "west" to the names of the
    terminals on that face of the block's figure, in their order along the
    face. It holds only the faces with a terminal, and it is empty for a
    type that states no side lists.

    `leads` maps each pin name to the color of its factory lead, from
    `leads=`. The color is None when `leads=` gives one that is not text.
    A finding reports that. `pinned` lists the device's `.pin()` entries,
    in the order of their declarations.

    `numbers` maps each pin on the device's connector to its pin number,
    such as "BK" to "4" on a sensor with `connector=M12_4`. Its keys are
    the names that the page prints, so a sensor's pin is keyed by the lead
    of the cordset that it sits on. The style setting `Style.labels.leads` reads
    it.

    `seated` maps each pin that sits in a socket under the device's tag to
    the name that the page prints for it, such as a sensor's BU to the lead
    of its cordset. A pin that is in no such socket is left out.

    `plugs` maps each pin that meets a molded plug at the device to the
    number of molded plugs that its lead meets, under the name that the
    page prints. A sensor's lead on a cordset counts 1, and on an
    extension in a bulkhead's receptacle 2 (`BuiltCord.plug`). A plug
    counts when its face is of kind "connector", so a CLICK card in a
    ZIPLink cable counts none. The page draws a chevron at the pin for
    each.

    `cords` maps each pin whose wire runs through a pre-made cable, such
    as a cordset or a ZIPLink cable, to those cables and to the place
    where the wire lands, under the name that the page prints. A pin with
    no such cable is left out. The page draws a core of each cable on the
    line of the pin only when the cables plug into a strip or another
    device, as a ZIPLink cable does (`BuiltCords.cored`).

    `lands` maps each plug pin whose wire lands on the flying lead of a
    pre-made cable to that lead, under the name that the page prints. A
    sensor's BN in a field box maps to the BN lead of the box's home run.
    The sensors in the other ports of the box map to the same lead, so a
    page draws that one wire at each of them.

    `moves` maps each part that moves others, such as "coil", to the parts
    that it moves, such as ("poles", "aux"), from the type's `moves`. It
    lists only the parts that the device has. A part that a block adds to a
    family that the type lists is moved too, so a contactor's coil moves the
    contact of its aux block. It is empty on a device
    whose type does not say which part moves which.

    `returns` lists the Return pins that no part of the device holds, and
    the Return pin of a Load whose other pins are all Supply pins, such as
    BU of a 3-wire sensor. A row through one of its parts lands them on the
    row's `ret=`, and the sheet draws them as a stub.

    `declared_at` is the line of its declaration.

    `fitted` lists the devices declared with no tag that take this
    device's tag, such as the four relays in an RS4N-DE.
    Each has this device's tag, and `BuiltProject.devices` leaves them
    out. `included_with` is the tag of the device whose part class mounts
    this one in its own `__post_init__`, or None. The BOM lists such a
    device as included with that one, with no quantity to order.

    `settings` maps each option that the declaration chooses among several
    values, such as a sensor's `switching`, to the chosen value as text. An
    option that the part class fixes to one value is not listed. No sheet
    prints the settings yet.

    `tagged` is False for a device declared with no tag that takes none,
    such as a module that fits no face. Its `tag` is then the name of its
    type in angle brackets, and the BOM counts it under no tag.

    `module` is True for a PLC CPU or a module that plugs into one: its type
    declares an option with `Host()`, as each `PlcModule` does.

    `premade` is True for a pre-made cable, such as a cordset. `cores` lists
    the pins that are cores of that cable, so a screw of a field box is not
    in it. It is empty for any other device. `gauge` is the size that the
    class of the cable states for the cores, or None.
    """

    tag: str
    type: str
    description: str | None
    part: str | None
    maker: str | None
    catalog: str | None
    generic: str
    location: str
    host: str | None
    hosts: tuple[str, ...]
    parts: tuple[BuiltPart, ...]
    points: dict[str, NodeId | None]
    values: tuple[Value, ...] = ()
    drawn_as: Literal["block"] | None = None
    leads: dict[str, str | None] = field(default_factory=dict)
    pinned: tuple[BuiltPin, ...] = ()
    numbers: dict[str, str] = field(default_factory=dict)
    seated: dict[str, str] = field(default_factory=dict)
    plugs: dict[str, int] = field(default_factory=dict)
    cords: dict[str, BuiltCords] = field(default_factory=dict)
    lands: dict[str, NodeId] = field(default_factory=dict)
    moves: dict[str, tuple[str, ...]] = field(default_factory=dict)
    sides: dict[Side, tuple[str, ...]] = field(default_factory=dict)
    returns: tuple[str, ...] = ()
    declared_at: Where | None = None
    fitted: tuple[BuiltDevice, ...] = ()
    included_with: str | None = None
    settings: dict[str, str] = field(default_factory=dict)
    tagged: bool = True
    module: bool = False
    premade: bool = False
    cores: tuple[str, ...] = ()
    gauge: str | None = None


@dataclass(frozen=True)
class BuiltRail:
    """One rail, the voltage that its declaration gives, and the line that declares it.

    `voltage` is the voltage between two lines. It is None when the
    declaration gives none. `to_neutral` is the voltage from the line to the
    neutral, which only a long form such as "480y/277vac" gives. `neutral` is
    True for the rail that `neutral=` of `Rail.supply()` names. `supply`
    names the rails that the same `Rail.supply()` declares, lines first and
    then the neutral. It is empty for an earth rail. `location` is the
    name of the location whose block declares the rail, where its bar is
    mounted, or None for a rail declared outside every block.
    """

    name: str
    earth: bool
    voltage: Voltage | None
    file: str
    line: int
    neutral: bool = False
    to_neutral: Voltage | None = None
    supply: tuple[str, ...] = ()
    location: str | None = None


@dataclass(frozen=True)
class BuiltLoad:
    """A part that draws current, the voltage across it, and the current it draws.

    The list holds every Load part, such as a coil. It also holds every
    other part that has a voltage or a draw from the drawing, its type or
    its part class, such as a sensor's path. `device` is the tag and `part` the part's name.

    `points` maps each pin that the voltage is measured on to the id of its
    point, or to None when the pin is on no point. A part with no Return pin
    of its own, such as a sensor's path, also has the device's Return pins
    that no other part has.

    `volts` is None when the build can't tell the voltage across the part,
    and `supplies` is then empty. Otherwise `supplies` lists the rails and
    supplies that the voltage comes from. `draw` is the part's first stated
    draw, such as `VA(sealed=12)` or the `Watts(0.2)` that `RS4N_DE` states
    for each coil. It is None when none is stated. `amps` is the current
    that the draw gives:

    - watts ÷ volts on DC. On AC, the watts of a resistive load, such as a
      heater, count as VA;
    - VA ÷ volts on AC, and VA ÷ (volts × √3) when lines feed three or more
      of the part's points;
    - the amps that the part states, such as `ma=` or
      `fla=`. These need no voltage.

    A load that states the nameplate voltage of its system, such as 230 V
    on a 240 V system, has its watts or VA divided by 230. `volts` is still
    the 240 V across it (`ferrule.volts.loads`).

    `amps` is None only when the part has no draw. When the build can't
    turn the draw into amps, `amps` is an `Unusable` with the reason, such
    as "watts on AC give no current, so state VA or amps".

    The list also holds each draw that a device takes through its host's
    bus, such as an expansion module's logic power. `part` is then the name
    of the `Bus`, and `bus` names the host's part that carries the power,
    such as "PLC1.logic". `points` is empty, and `volts` and `supplies` are
    those of the host's part. When the declaration names no host that fits,
    `bus` is an `Unusable` with the reason, such as "cpu= names no declared
    device". `bus` is None for every other entry.
    """

    device: str
    part: str
    points: dict[str, NodeId | None]
    volts: Voltage | None
    supplies: tuple[str, ...]
    draw: Quantity | None
    amps: float | Unusable | None
    bus: str | Unusable | None = None


@dataclass(frozen=True)
class BuiltLimit:
    """The most current that each output or each common of a group may carry, and its source.

    `source` is the file and line of the `Group` that writes the
    `per_point=` or `per_common=`, in the device type or its part class.
    """

    amps: float
    source: str


@dataclass(frozen=True)
class BuiltCurrent:
    """The current through one output of a group, through the group's common, or through a pole.

    `part` is the output's part name, such as "y[1]". It is None for the
    common. For a pole of a protective part, it is the pin on the pole's
    load side, such as "2" on a fuse. `counted` lists the loads whose current is in `amps`, and
    `uncounted` the loads that state no current the build can use. A
    counted load is written "TAG.part", such as "SV1.coil". An uncounted
    load also gives the reason, such as "SV1.coil: states no draw" or
    "SV2.coil: the build can't tell the voltage". After those loads,
    `uncounted` lists each pole that no row passes on a point that the
    output reaches, such as "FU1.poles: no row passes it". The build does
    not cross such a pole, so the loads behind it are missing from `amps`.
    It also lists each load with a known current or draw that the output
    reaches and does not count, with the reason: "SW1.path: no pin to
    count its draw through" or "SV2.coil: only its Return is on this
    point".

    For an output and a common, `counted` holds the loads that the walk
    reaches, or else loads whose current returns through the output,
    whichever sum is larger. `counted` leaves out a load that the output
    never carries. The text of a load that only another sum counts ends with
    "the build can't tell how much of its current adds to this sum". The text
    of a load that is never on together with all the counted ones ends with "no
    position of the contacts turns it on together with all the loads in this sum".

    For a pole, `amps` is the sum by phase of the loads in `counted`,
    whichever way their rows run. The only pole that `uncounted` lists is
    this one. It lists a load behind the pole that draws nothing through it,
    such as "H1.element: the build finds no supply across it".
    """

    part: str | None
    amps: float
    counted: tuple[str, ...]
    uncounted: tuple[str, ...]


@dataclass(frozen=True)
class BuiltGroup:
    """A `Group` of a device: parts that share a common and a current budget.

    `name` is the group's name in the device type, such as "outputs".
    `parts` are its part names, and `common_pins` the names of its common
    pins. `output` is True for a group of Through parts, and False for a
    group of Input parts.

    An output group has its ratings, `per_point` and `per_common`, each
    None when neither the type nor its part class gives it. A rating is None
    too when the build can't give it in amps. The build then reports a
    `rating-value` finding. `currents` has one
    entry for each output, in the order of `parts`, and `common` is the sum
    for the group. Loads that need two positions of one relay or switch never
    add up. An input group has no ratings and no currents.
    """

    device: str
    name: str
    parts: tuple[str, ...]
    common_pins: tuple[str, ...]
    output: bool
    per_point: BuiltLimit | None = None
    per_common: BuiltLimit | None = None
    currents: tuple[BuiltCurrent, ...] = ()
    common: BuiltCurrent | None = None


@dataclass(frozen=True)
class BuiltSupply:
    """The total load on one supply output pair, such as PWS1's + and -, and its rating.

    `device` is the supply's tag, and `parts` the two parts of the pair,
    such as ("pos", "neg") or ("x1", "x2"). `volts` is the voltage between
    them. `unit` is "A" on DC and "VA" on AC. Loads that are never on
    together don't add up, unless there are too many contacts to tell.

    `total` is in `unit`. It counts each load whose voltage comes from this
    pair alone. On DC, a load adds its current, and watts give W ÷ V. On
    AC, a load that states VA adds its sealed VA, and a load in amps adds
    its amps times `volts`. `counted` lists those loads, written
    "TAG.part", such as "PLC1.logic".

    `uncounted` lists the loads that are not in `total`, each with the
    reason, such as "HMI1.power: states no draw". It holds each load that
    the pair gives its voltage to and that adds nothing to `total`. It also
    holds each load on a point that the pair feeds when the build can't
    tell its source: a load that two sources feed at once, or a load whose
    voltage the build can't tell.

    `rating` is the most that the pair supplies, in `unit`, from a keyword
    such as `amps=` or `va=`. `source` is the file and line that state it.
    Both are None when nothing states a rating. Both are None too when the
    stated rating can't be given in `unit`, such as watts on AC. The build
    then reports a `rating-value` finding.
    """

    device: str
    parts: tuple[str, str]
    volts: Voltage
    unit: Literal["A", "VA"]
    total: float
    counted: tuple[str, ...]
    uncounted: tuple[str, ...]
    rating: float | None = None
    source: str | None = None


@dataclass(frozen=True)
class BuiltProtection:
    """A part that protects the wires after it, such as a fuse, with what it carries and allows.

    `device` is the device's tag, and `part` the part's name, such as
    "poles". `rating` is the part's rating in amps, and `source` the file and
    line that state it. Both are None when nothing states a rating. Both
    are None too when the rating can't be given in amps. The build then
    reports a `rating-value` finding.

    `poles` has the current through each pole, in the order that the type
    lists them. A load counts on each pole that may carry its current to it
    or back from it. The current is an upper limit. It may count two loads
    that only two devices together keep apart. The build adds the currents by
    phase when it knows the angles between them, and in full when it doesn't.
    In a neutral, the loads of one line may be on while the others are off.
    `points` lists the id of each point that the part protects, in the order
    of `BuiltProject.points`.

    `minimum` is 1.25 times the current of the pole that carries the most.
    It is None when no pole counts a load. `fuse_rating` and
    `breaker_rating` are the smallest ratings in NEC Table 240.6(A) at or
    above `minimum`. A breaker has no fuse-only rating, such as 3 A. Each
    is None when `minimum` is None or above the table.

    `gauge` is the thinnest copper wire in AWG, from 18 AWG up, that NEC
    240.4(D) allows under `rating`, such as "16". It is None when `rating`
    is None, and an `Unusable` with the reason when the rating is above
    what 240.4(D) covers.
    """

    device: str
    part: str
    rating: float | None
    source: str | None
    poles: tuple[BuiltCurrent, ...]
    points: tuple[NodeId, ...]
    minimum: float | None
    fuse_rating: float | None
    breaker_rating: float | None
    gauge: str | Unusable | None


@dataclass(frozen=True)
class BuiltMotor:
    """A motor, its full-load currents, and the contactors and overloads on it.

    A motor is a part that the device type's `hp=` describes as a size,
    such as the windings of `Motor`. `device` is the tag and `part` the
    part's name. `hp` is the horsepower that `hp=` states, or None. `volts`
    is the voltage that the drawing, the type or the part class states for the
    part. When none states one, `volts` is the voltage across the motor, or
    None. `phases` is 3 when the symbol that the part draws is "motor_3ph"
    and 1 when it is "motor_1ph". A type states that symbol. `phases` is None
    for any other symbol, such as the "motor" of a DC motor.

    `flc` is the full-load current in amps from NEC Table 430.250 for three
    phases, or Table 430.248 for one, by `hp` and the column that `volts`
    falls in. `source` cites the table's page. `flc` is None when the motor
    states no `hp=`. It is an `Unusable` with the reason when the tables
    don't cover the motor, such as "NEC Table 430.250 has no column for 400
    VAC". `source` is then None.

    `fla` is the nameplate full-load current in amps, from the motor's draw
    in amps, such as `fla=`, or None. `contactors` lists the tag of each
    contactor whose main poles carry the motor's current, and `overloads`
    the tag of each device whose `amps=` range protects it, both sorted with
    the numbers in order: C2 before C10.
    """

    device: str
    part: str
    hp: float | None
    volts: Voltage | None
    phases: Literal[1, 3] | None
    flc: float | Unusable | None
    source: str | None
    fla: float | None
    contactors: tuple[str, ...]
    overloads: tuple[str, ...]


@dataclass
class BuiltProject:
    """Everything the build derived from a recorded project and the lock.

    `channel_names` gives each I/O nickname by device tag and then part name
    (`ferrule.nicknames`). `nicknames` gives it by the spelling a row uses,
    such as "PLC1.x[1]", where that spelling names only one channel.
    Both are empty when the build read no nickname file.

    `ties` lists the pairs of ends that mounting joins with no wire: a
    socket's pin or terminal, then the pin of the plug in it. A pair whose
    two ends have one id, such as a relay's pin in its socket under one
    tag, is left out. So a ZIPLink gives the pairs ZL1:12 and ZL1:P1-2, and
    ZL1:P1-2 and PLC1:X1.

    `on_screws` maps each plug pin to the screw under it, in a socket whose
    screws have other numbers and a tag of their own, such as R1:A1 to
    R1-4:5 for a relay R1 in a module R1-4. The pages print the screw (`screw`).

    `interlocks` holds each mechanical interlock that is mounted on two devices
    or more.

    `notes` lists the notes of the spare conductors, with one entry for
    each text on each tag.

    `title_block` maps each title-block keyword that `Project(...)` states,
    such as "job", to its text, in the order of the fields of
    `ferrule.project.TitleBlock`.

    `declared_at` is the line of the `Project(...)` declaration, or None when
    the drawing has none. Then the package has no cover (`ferrule.cover`).

    `panels` holds the name of each location that is this panel: a location with
    both a supply and a device (`ferrule.another_panel.panels`). A page draws a box
    around the devices of every other location. When `panels` is empty, the drawing
    doesn't say which location is the panel, and no page has such a box.

    `fed_twice` lists the wire of each `.pin()` to a pin that a row feeds from
    another place. The page can draw only the wire of the row there.

    `highest_used` is the highest wire number of this build, or a higher one that
    the lock has. `write_lock()` records it.

    `draft_note` says what `ferrule lock` has yet to lock, and which command to run
    (`ferrule.lock.draft_note`). It is "" when the lock has all that the build
    picked. `draft` says whether there is such a note. Each page then says DRAFT.

    `lock_text` is the text of the lock that the build read, or "" when
    there was no lock. `write_lock()` compares the file with it. `lock_after`
    is the text of the lock that fits the build, or None when the build can't
    change the lock. `write_lock()` writes it when the build has no error.
    `lock_read` has the lines of the lock that the build read, and `lock_wires` the lines
    that fit the build: the two ends of each wire, with its number. `ferrule.lock_changes()`
    compares them. When a wire is still drawn and the lock can't hold it, neither has its line.
    None of these four is a result of the build, so `as_dict()` leaves them out. It has
    `draft` in place of `draft_note`.
    """

    project: str
    file: str | None
    title_block: dict[str, str] = field(default_factory=dict)
    declared_at: Where | None = None
    points: list[BuiltPoint] = field(default_factory=list)
    wires: list[BuiltWire] = field(default_factory=list)
    bonds: list[BuiltBond] = field(default_factory=list)
    links: list[BuiltLink] = field(default_factory=list)
    interlocks: list[BuiltInterlock] = field(default_factory=list)
    devices: list[BuiltDevice] = field(default_factory=list)
    rails: list[BuiltRail] = field(default_factory=list)
    loads: list[BuiltLoad] = field(default_factory=list)
    groups: list[BuiltGroup] = field(default_factory=list)
    supplies: list[BuiltSupply] = field(default_factory=list)
    protections: list[BuiltProtection] = field(default_factory=list)
    motors: list[BuiltMotor] = field(default_factory=list)
    spares: list[NodeId] = field(default_factory=list)
    notes: list[BuiltNote] = field(default_factory=list)
    terminals: list[BuiltTerminal] = field(default_factory=list)
    sheets: list[BuiltSheet] = field(default_factory=list)
    cables: list[BuiltCable] = field(default_factory=list)
    strips: list[BuiltStrip] = field(default_factory=list)
    nicknames: dict[str, str] = field(default_factory=dict)
    ties: list[tuple[NodeId, NodeId]] = field(default_factory=list)
    on_screws: dict[PinId, PinId] = field(default_factory=dict)
    free_pins: list[BuiltFreePins] = field(default_factory=list)
    spare_cores: list[BuiltSpareCores] = field(default_factory=list)
    findings: list[Finding] = field(default_factory=list)
    channel_names: dict[str, dict[str, str]] = field(default_factory=dict)
    panels: tuple[str, ...] = ()
    fed_twice: list[WireId] = field(default_factory=list)
    highest_used: int = 0
    draft_note: str = ""
    lock_text: str = field(default="", repr=False, compare=False)
    lock_after: str | None = field(default=None, repr=False, compare=False)
    lock_read: dict[str, str] = field(default_factory=dict, repr=False, compare=False)
    lock_wires: dict[str, str] = field(default_factory=dict, repr=False, compare=False)

    @property
    def errors(self) -> list[Finding]:
        """The findings at level error."""
        return [f for f in self.findings if f.level == "error"]

    @property
    def warnings(self) -> list[Finding]:
        """The findings at level warning."""
        return [f for f in self.findings if f.level == "warning"]

    @property
    def not_clean_note(self) -> str:
        """The note at the top of each file that a build with errors writes, or "" for a clean build.

        Each file that `ferrule build` writes from a build with errors
        carries this note, so that nobody mistakes the file for a clean one.
        """
        return not_clean(self.findings)

    @property
    def draft(self) -> bool:
        """Whether an edit can still change a number or a terminal that the build picked."""
        return bool(self.draft_note)

    def screw(self, end: NodeId) -> NodeId:
        """Return the id that the pages print for the pin *end*: the screw that `on_screws` has for it, or *end*."""
        return self.on_screws.get(end, end) if isinstance(end, PinId) else end

    def point(self, name: str) -> BuiltPoint:
        """Return the point called *name*."""
        for point in self.points:
            if point.name == name:
                return point
        raise KeyError(name)

    def as_dict(self) -> dict[str, Any]:
        """Return the built project as JSON-ready data, with each id as its text."""
        own = {"findings", "draft_note", "lock_text", "lock_after", "lock_read", "lock_wires"}
        data = {f.name: _plain(getattr(self, f.name)) for f in fields(self) if f.name not in own}
        data["draft"] = self.draft
        data["findings"] = [finding_dict(f) for f in self.findings]
        return data


def _plain(value: Any) -> Any:
    """Return *value* as `dataclasses.asdict` would, but with each id as its text.

    An id (`ferrule.ids`) becomes its text. A picture becomes its name, its
    kind and its size in pixels, without the bytes of its file. A layout becomes
    its name, its kind and its size in mm. A decimal becomes a
    float, as volts and amps are. Any other dataclass becomes a dict of its
    fields. A list, a tuple or a dict is copied with each value made plain,
    and keeps its type.
    """
    if isinstance(value, NodeId | WireId):
        return str(value)
    if isinstance(value, Decimal):
        return float(value)
    if isinstance(value, Picture | Layout):
        return value.as_dict()
    if is_dataclass(value) and not isinstance(value, type):
        return {f.name: _plain(getattr(value, f.name)) for f in fields(value)}
    if isinstance(value, tuple) and hasattr(value, "_fields"):
        # A NamedTuple takes its fields one by one, as `asdict` passes them.
        return type(value)(*(_plain(each) for each in value))
    if isinstance(value, list | tuple):
        return type(value)(_plain(each) for each in value)
    if isinstance(value, dict):
        return {_plain(key): _plain(each) for key, each in value.items()}
    return value


BOX = "box"
"""The symbol of a part whose `symbol=` no symbol set lists. Every set lists it."""


@dataclass(frozen=True)
class OddReturn:
    """The odd return of one Return pin, as in `LT1.pin("X2", And(K1.nc, DC_0V))`.

    `items` holds what the pin writes before the point, in order.
    `contacts` holds the part references in `items`, in the same order.
    `after` is the point that the last contact leads to.
    """

    items: tuple[BuiltItem, ...]
    contacts: tuple[BuiltRef, ...]
    after: BuiltItem


def drawn_cords(built: BuiltProject) -> dict[NodeId, BuiltCords]:
    """Return the pre-made cables that a page draws as cores, by the pin of the device, such as PLC1:X1.

    A page draws the cables of a pin as cores only when they plug into a
    strip or another device by a plug that is not molded, as a ZIPLink
    cable plugs into its module (`BuiltCords.cored`). A cordset ends in
    leads, whether it has a tag of its own or not, and an extension into a
    field box ends in a molded plug. The molded connector leaves no doubt
    which pin is which, so the page draws chevrons at the device's pin
    (`BuiltDevice.plugs`), with no core. Sam ruled this on 2026-12-18:
    "on cordsets, they are connected via a molded connector, so there's
    no ambiguity".
    """
    return {
        PinId(d.tag, name): cords
        for d in built.devices
        for name, cords in d.cords.items()
        if cords.cored
    }


def shared_pins(built: BuiltProject) -> frozenset[NodeId]:
    """Return each pin that several parts of a block device have, such as V1 of a PLC card."""
    blocks = [device for device in built.devices if device.drawn_as == "block"]
    uses = Counter((d.tag, pin) for d in blocks for part in d.parts for pin in {*part.pins})
    return frozenset(PinId(tag, pin) for (tag, pin), count in uses.items() if count > 1)


def chained_cords(built: BuiltProject) -> dict[NodeId, BuiltCords]:
    """Return the pre-made cables that stand on the line of a device's pin, by the pin, such as PX1:BN.

    These are the cables of `drawn_cords`, and each extension whose molded
    plug goes into a field box. The page draws no core of the extension,
    but it draws the pin of the box that the plug goes into, such as
    BX:24V, on the pin's line, and the wire ends there
    (`BuiltCords.lands`). A cordset ends in leads, so nothing of it
    stands on the line. Nor does anything stand on the line of a pin whose
    wire lands on the flying lead of a home run (`BuiltDevice.lands`): the
    page draws that wire at the pin, as it does for a sensor with no
    extension.
    """
    return {
        PinId(d.tag, name): cords
        for d in built.devices
        for name, cords in d.cords.items()
        if not cords.flying and name not in d.lands
    }


def cutting(items: Sequence[BuiltItem]) -> tuple[BuiltItem, ...]:
    """Return *items* of a header or a branch without the windows of sensors, which cut no wire."""
    return tuple(item for item in items if not isinstance(item, BuiltWindow))


def windows_of(sheet: BuiltSheet) -> list[tuple[BuiltRow, BuiltWindow]]:
    """Return each window that a header of *sheet* names, with its row."""

    def walk(item: object, row: BuiltRow | None) -> list[tuple[BuiltRow, BuiltWindow]]:
        if isinstance(item, BuiltWindow) and row is not None:
            return [(row, item)]
        row = item if isinstance(item, BuiltRow) else row
        inside = (*getattr(item, "items", ()), *getattr(item, "body", ()))
        return [pair for each in inside for pair in walk(each, row)]

    return [pair for block in sheet.blocks for pair in walk(block, None)]


def row_refs(sheet: BuiltSheet, switched: Mapping[PinId, OddReturn]) -> list[tuple[BuiltRef, bool]]:
    """Return each part that a row of *sheet* draws, and whether a block starts from it.

    The parts are the ones in the headers, in the loads, senses and feeds,
    and in the odd returns of the loads (*switched*, from `odd_returns`).
    """
    found: list[tuple[BuiltRef, bool]] = []

    def walk(item: BuiltPower | BuiltRow | BuiltEnd) -> None:
        if isinstance(item, BuiltPower):
            found.extend((ref, True) for source in item.sources for ref in part_refs(source))
        else:
            heads = (item.item,) if isinstance(item, BuiltEnd) else item.items
            refs = [ref for head in heads for ref in part_refs(head)]
            if isinstance(item, BuiltEnd) and item.kind == "load":
                ends = {line[-1].pin for ref in refs for line in ref.pins if len(line) > 1}
                refs += [ref for pin in ends if (ret := switched.get(pin)) for ref in ret.contacts]
            found.extend((ref, False) for ref in refs)
        for each in () if isinstance(item, BuiltEnd) else item.body:
            walk(each)

    for block in sheet.blocks:
        walk(block)
    return found


def row_lines(built: BuiltProject, sheet: BuiltSheet) -> list[tuple[BuiltPinAt, ...]]:
    """Return the pins of each line of each part that a row of *sheet* draws, as `BuiltRef.pins` holds them.

    A block that starts from a part gives the pin that its line leaves,
    when the line runs through the part.
    """
    found: list[tuple[BuiltPinAt, ...]] = []
    for ref, starts in row_refs(sheet, odd_returns(built)):
        if starts:
            found.extend(line[-1:] for line in ref.pins if len(line) > 1)
        else:
            found.extend(line for line in ref.pins if line)
    return found


def row_pins(built: BuiltProject, sheet: BuiltSheet) -> frozenset[NodeId]:
    """Return each pin that a row of *sheet* draws: the pins where a line enters or leaves a part that it names."""
    return frozenset(at.pin for line in row_lines(built, sheet) for at in (line[0], line[-1]))


def first_sheets(built: BuiltProject) -> dict[str, int]:
    """Return the number of the first sheet whose rows draw a part of each device or a core of each cable, by the tag.

    That sheet draws what a page draws once for the whole device or cable:
    the spare cores of a field cable that no `show=` lists, the notes of a
    field cable, and the note of a cordset's spare leads. A core that a
    block starts from is left out, because the page draws it as the block's
    heading and not as a core that spares can stand under.
    """
    switched = odd_returns(built)
    first: dict[str, int] = {}
    for sheet in built.sheets:
        for ref, starts in row_refs(sheet, switched):
            core = any(isinstance(at.pin, CoreId) for line in ref.pins for at in line)
            if ref.device is not None and not (starts and core):
                first[ref.device] = min(first.get(ref.device, sheet.number), sheet.number)
    return first


def drawing_sheets(built: BuiltProject) -> dict[WireId, frozenset[int]]:
    """Return the numbers of the sheets that must draw each wire of *built* whole, by the wire's id.

    The sheet that draws a free pin of a ZIPLink cable draws the wires
    that only the free pin draws (`BuiltFreePin.alone`), and no other
    sheet does. Such a wire can have a sheet of its own in
    `BuiltWire.sheets`, when its far end comes from an `as` name there.
    The sheets whose rows draw it are the ones that draw any other wire.
    """
    alone: dict[WireId, set[int]] = {}
    for cable in built.free_pins:
        for pin in cable.pins:
            for wire in pin.alone:
                alone.setdefault(wire, set()).add(cable.sheet)
    return {wire.id: frozenset(alone.get(wire.id, wire.sheets)) for wire in built.wires}


def odd_returns(built: BuiltProject) -> dict[PinId, OddReturn]:
    """Return the odd return of each Return pin of *built* that has one, by the pin, such as LT1:X2.

    Every reader of the return side of a load takes the contacts from
    here: the sheet, the grid and its check.
    """
    found: dict[PinId, OddReturn] = {}
    for device in built.devices:
        for entry in device.pinned:
            if not isinstance(entry.target, BuiltBranches):
                continue
            *items, after = entry.target.items
            contacts = tuple(ref for item in items for ref in part_refs(item))
            for pin in entry.pins:
                found[PinId(device.tag, pin)] = OddReturn(tuple(items), contacts, after)
    return found


def bonded_outputs(built: BuiltProject) -> set[NodeId]:
    """Return the point of each supply output or neutral that is bonded to earth.

    A bond between two earth rails is not one of them.
    """
    earths = {rail.name for rail in built.rails if rail.earth}
    on_earth = {p.id for p in built.points for rail in p.rails if rail.name in earths}
    return {bond.point for bond in built.bonds} - on_earth


def earth_ends(built: BuiltProject) -> dict[str, list[tuple[BuiltPin, BuiltPinAt]]]:
    """Return each `.pin()` entry that the stub of an earth pin draws and where the stub ends, by the tag.

    The stub ends at the earth rail that the entry names. It ends at a pin when
    the entry names a pin on an earth rail that the figure of a block draws.
    An entry that bonds an output to earth, such as `.pin("X2", PE)` on a
    transformer, has no stub, because it doesn't ground the case.
    """
    bonded = bonded_outputs(built)
    earths = {rail.name for rail in built.rails if rail.earth}
    points = {rail.name: p.id for p in reversed(built.points) for rail in p.rails}
    grounded = {points[name] for name in earths if name in points}
    blocks = {device.tag for device in built.devices if device.drawn_as == "block"}
    found: dict[str, list[tuple[BuiltPin, BuiltPinAt]]] = {}
    for device in built.devices:
        for entry in device.pinned:
            if any(device.points.get(pin) in bonded for pin in entry.pins):
                continue
            match entry.target:
                case BuiltRailRef(name) if name in earths:
                    end = BuiltPinAt(RailId(name), points.get(name))
                case BuiltPartRef(device=tag, pins=((at,),)) if tag in blocks:
                    end = at
                case _:
                    continue
            if isinstance(end.pin, RailId) or end.point in grounded:
                found.setdefault(device.tag, []).append((entry, end))
    return found


def source_pins(built: BuiltProject) -> set[PinId]:
    """Return each pin of a Source part, such as X1 and X2 of a transformer."""
    return {
        PinId(device.tag, pin)
        for device in built.devices
        for part in device.parts
        if part.role == "Source"
        for pin in part.pins
    }


def part_refs(item: BuiltItem) -> list[BuiltRef]:
    """Return each part reference in *item*, at any depth."""
    match item:
        case BuiltPartRef() | BuiltBankRef():
            return [item]
        case BuiltLines():
            return list(item.places)
        case BuiltBranches():
            return [ref for each in item.items for ref in part_refs(each)]
        case _:
            return []


def point_refs(item: BuiltItem) -> list[BuiltPointRef]:
    """Return each reference to an `as` name in *item*, at any depth."""
    match item:
        case BuiltPointRef():
            return [item]
        case BuiltBranches():
            return [ref for each in item.items for ref in point_refs(each)]
        case _:
            return []


def finding_dict(finding: Finding) -> dict[str, Any]:
    """Return *finding* as JSON-ready data: its code, level, problem, hint and frames.

    Each frame has its `file`, `line` and `col`, the source `lines`, the
    `caret` as `[line index, 0-based column, length]` or None, and the caret
    `label`. A column of 0 means the column is not known.
    """
    return {
        "code": finding.code,
        "level": finding.level,
        "problem": finding.problem,
        "hint": finding.hint,
        "frames": [
            {
                "file": frame.where.file,
                "line": frame.where.line,
                "col": frame.where.col,
                "lines": list(frame.lines),
                "caret": list(frame.caret) if frame.caret is not None else None,
                "label": frame.label,
            }
            for frame in finding.frames
        ],
    }


def not_clean(findings: Iterable[Finding]) -> str:
    """Return the note for a file that *findings* may make wrong, or "" when none is an error."""
    if not (errors := sum(f.level == "error" for f in findings)):
        return ""
    return f"NOT CLEAN: the build found {count(errors, 'error')}. This output may be wrong."


def margin_note(built: BuiltProject, findings: Iterable[Finding]) -> str:
    """Return what each page of *built* says above its border: that it is not clean, or DRAFT, or "".

    *findings* are those of the build and of its pages.
    """
    return not_clean(findings) or ("DRAFT" if built.draft else "")
