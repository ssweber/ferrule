"""Compose the grid of each ladder sheet from the built project.

`grid(built, sheet)` returns one `Grid` for the whole sheet. It breaks no
pages.

The composer reads a row's header as series-parallel boxes
(`ferrule.boxes`) and gives every box a rectangle of cells:

- A part takes one cell on each of its lines, in a symbol column.
- The items of a header or of an `And` stand side by side.
- The branches of an `Or` are stacked. Lanes left of them split each line,
  and lanes right of them join it on the point that the build states.
  When the branches start at several terminals of a jumper bar, the line
  splits before the terminals, and each branch passes its own
  (`ferrule.grid.branches`). A line from a rail splits in the lane that it
  has. A line that comes out of a part or of an `Or` takes a new lane.
- Rows that end at one place are one row, and their headers are the
  branches of an `Or` (`ferrule.grid.joined`). Such a branch can take the
  lines in another order, and join them in another order. The lines then
  cross in the lanes.
- The first item of a row's body goes on the row's own tracks. Each later
  item goes below, and its lines drop from lanes right of the header.
  Rows of a body that use different terminals of a jumper bar split before
  those terminals, as the branches of an `Or` do.
- The lines of one part stand close together, and the texts of two symbols
  under each other have no room there. So beside the lines of a part, a
  column holds one symbol of any kind. The next row or branch starts after
  the last line of the part (`_Composer._free`). The tracks between two such
  rows are empty lines of a box or a capsule that joins them
  (`_Composer._merged`).
- Every load, sense, feed and arrow stands in one column, `Grid.end`.
- What the line of a Return pin runs through stands right of the load, one
  column each: first the core of each pre-made cable under the pin and the
  terminal where the last one ends, then the contacts of an odd return. The
  right rails stand right of the longest such run of the sheet. Loads that
  share a Return pin on a cable join before its core, which stands once.
- The line of an output of a load, such as X1 of a transformer, runs past
  the right rails to the name of its point (`ferrule.grid.outlets`).

Columns come in groups: lanes for upright lines, then one column for
symbols. A split, a join or a drop takes the lanes of the next free group,
so an upright line never shares a column with a symbol.

The composer joins two places only by drawing a line between them, and it
draws that line only when the build has both places on one point (`_same`).
A line from a row or a block to a terminal also needs a wire or a jumper bar
between the two (`_meets`). Two terminals can be on one point through a wire
that another sheet draws, and then no line of this sheet joins them.
Each function returns where its lines end, and the caller hands that to
the next function. Whatever needs the whole page waits until every row is
composed: the column where the rows end, how far down each right rail
runs, and the earth and return stubs.

Each line sets the links of the cells that it runs over (`Grid.link`),
and a link set twice is set once. Once every link is set, the composer
says which wires of the build run along each link: each wire takes the
shortest way along the links of its point from one of its ends to the
other (`ferrule.grid.stamp`). No later step works them out again.

The composer notes the tracks of each block, row and end in `Grid.ranges`.
`ferrule.grid.cut` reads them to find the tracks that a page may end at.
The text of a `comment()` goes on the cell of the first symbol that its
block, row or end draws (`Cell.comments`). A first item in a body stands on
the track of the row around it, and its first symbol is further along.
A terminal that another item draws is no symbol of the item. So the comment
of a row that taps such a terminal stands by the row's next symbol, and the
comment of a block whose name the page leaves out stands by the first symbol
in its body. A bare name such as "TB-4" belongs to the row whose line starts
at it, and not to an item in the body that joins the line first. The comments
of joined rows stand by the branches that draw the rows (`Meeting.rows`).

A line starts at the screw that the build starts its wire at, and a page
draws that screw once. A block that starts at a bank draws the terminals
that its own rows pass, whatever else the page draws at them
(`Screws.homes`). These rules say which cell draws a pin:

- A header draws each pin that it names, with one exception. Several
  parts of a block device can take a line in at one pin, such as the
  outputs of a PLC at V1. Each wire of the build into such a pin is
  drawn once on the sheet, by the topmost row whose header brings it in
  (`BuiltPinAt.wire`). Each lower row that brings in the same wire
  draws no pin there and no line into it. A lower row that brings in
  another wire draws its own. The pages
  that the cut makes play no part in this.
- Several items can name one terminal or one core, as
  `wire(TB[2], LS1)` and `wire(TB[2], LS2)` under one `power(P)` do.
  `ferrule.grid.claims` says which of them draws it, and the composer
  never picks one itself (`_away`). Any other header, or branch of an
  `Or`, leaves the terminal out, and its line taps off the line just
  after that cell (`_from`, `_tap`). This holds for each terminal at
  the start of a series, such as TB[2] and TB[3] of
  `wire(TB[2], TB[3], LS1)`, and for a group of terminals. A header that
  names the terminal after another part starts its line at a name
  instead. A load, a sense or a feed whose terminals other items draw
  takes no track (`_quiet`). A block whose body draws nothing takes no
  track either.
- A line that starts at a pin that a header draws runs from the pin's
  cell, in a lane of its own beside it (`Pen.lane`).
  The header may stand above the line or below it. What the line feeds
  stands right of that cell.
- A load, a sense or a feed draws each pin that it names, where its line
  ends. The rows end in one column, so nothing can stand right of such a
  cell. When a row goes on from a terminal that only such an item draws,
  the row draws the terminal too (`_from`). A block that starts at such a
  pin starts at a name that gives the pin, such as "TB-1 / P". A line that
  starts at a pin of a contact of an odd return starts at a name too.
- A bank in a header can take a wire in at one terminal and send the
  next wire out from another. The build picks the two terminals
  (`BuiltBankRef.picks`). The cell of the bank draws the terminal that
  the wire comes in at. When the wire into the next part starts at
  another terminal of the same jumper bar, the line runs on to a cell of
  that terminal, and the next part stands after it (`_from`).
- The page draws a line only when something joins it (`_use`). A line
  that nothing joins leaves no trace.
- `Pen.astray` looks at the tapped lines of the finished walk. A tap that
  can't be read as a line from its pin starts at a name instead on the
  next walk (`_Composer.wrong`).
- When the line leaves the cell of its screw, or a rail whose name gives
  the screw, the line draws nothing more.
- The topmost line that starts at any other screw draws it, as a glyph of
  kind "derived". A lower line runs from that cell.

A block that starts at a pin follows the same rules. When no header and
no end draws the pin, the topmost block that starts at it draws the part,
as a glyph of kind "source". A block that starts at a bank starts at the
name of its rail, such as "TB / P", and each row passes its own terminal
(`_supply`). The page leaves out the name of a block when no line leaves
it and the page shows elsewhere what it gives. It also leaves out the
name of a rail, or the `as` name of a row of the sheet, when no row and no
end starts there (`_needless`).

A Return pin lands the same way as a block starts, on the far side of its
load.

The right rail of a block stands for the place that its `ret=` names.
When `ret=` names a terminal or a bank of a strip, that place is the
terminal, or the jumper bar that joins it to others. The rail then has the
name of the strip, such as "TB / N". A line from a Return pin joins such a
rail only when its wire lands at that place. The line passes the symbol of
the terminal that its wire lands on, so two wires at one terminal show it
twice.

The page prints the name of a right rail only when a line joins the rail.
A Return stub prints the terminal of a `ret=` that its wire lands on. So
the page still shows that terminal when no line joins the rail.

In a style with a foot rail, the loads of one block that return to one
place share one rail with one name (`_Composer._share`). In any other
style, each load with no rail on its point ends at a name of its own.

A ground row ends in the column of the loads too. A row that ends on an
earth pin, as with `feed(M1.earth)`, runs up to the pin when the symbol of
the device stands over the end of the row with nothing between them
(`_over`). Otherwise the row ends at the name of the pin. The earth pin of
a symbol takes one line. A tail of a `.pin()` has it before a row does, and
the first row has it before a later one. When the ground row is the next
row under its device, its last terminal or core on a strip or a cable of
the device's row stands in the column of that one (`_beside`). A row that
ends on a rail, as with `feed(PE)`, ends at an earth mark.

A row whose line runs up to the symbol above it belongs to the block of
that symbol, as the fourth line beside the three phases of a motor does.
So it starts at a name on its own track, close under the block, and its
range is inside the range of the block (`_Composer.risen`). Its tracks
follow those of the phases, so one capsule holds the cores of a cable
that the two rows share.

A header can stand below a line that starts at one of its pins, so one
walk over the sheet cannot know every cell. `grid()` walks the sheet
again until every such line starts at the cell that the walk put.

When the walk is done, `grid()` joins the parts of a block device on
rows that follow each other into one span. It then
joins the cores of a cable on rows that follow each other into one
capsule. Last, it copies to each glyph the molded
plugs that each of its pins meets (`Glyph.plugs`). None of these adds
or removes a line.
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Mapping, Sequence, Set
from dataclasses import dataclass, field, replace
from functools import partial
from itertools import count, groupby, islice, pairwise, product
from math import inf
from types import MappingProxyType
from typing import TYPE_CHECKING, Literal, TypeAlias, assert_never

from ferrule.boxes import Box, box, header
from ferrule.built import (
    BOX,
    BuiltBankRef,
    BuiltBranches,
    BuiltCable,
    BuiltCord,
    BuiltDevice,
    BuiltEnd,
    BuiltFreePin,
    BuiltGround,
    BuiltItem,
    BuiltLines,
    BuiltNote,
    BuiltPartRef,
    BuiltPinAt,
    BuiltPoint,
    BuiltPointRef,
    BuiltPower,
    BuiltProject,
    BuiltRailRef,
    BuiltRef,
    BuiltRow,
    BuiltSheet,
    BuiltWindow,
    bonded_outputs,
    chained_cords,
    cutting,
    drawn_cords,
    earth_ends,
    first_sheets,
    odd_returns,
    row_lines,
    source_pins,
)
from ferrule.grid.boxed import PinArrow
from ferrule.grid.branches import branched, opened, starts
from ferrule.grid.cells import (
    CAPSULES,
    NAME_KINDS,
    Cell,
    Glyph,
    GlyphKind,
    Grid,
    Link,
    PlugPin,
    Port,
    Range,
    Stub,
    Track,
    TrackKind,
    cells_of,
    renumbered,
)
from ferrule.grid.claims import Claims, claims
from ferrule.grid.grounds import on_their_lines
from ferrule.grid.joined import Meeting, branch_line, meeting_wires, rows_joined
from ferrule.grid.outlets import Outlet, Outlets
from ferrule.grid.pen import Column, Finished, Pen, Tap, before
from ferrule.grid.screws import Screws, StripEnd, pins
from ferrule.grid.stamp import stamp
from ferrule.grid.started import started
from ferrule.ids import (
    BankId,
    CoreId,
    NodeId,
    PinId,
    RailId,
    SupplyId,
    TerminalId,
    tag_of,
)

if TYPE_CHECKING:
    from ferrule.ids import WireId

_Body = BuiltPower | BuiltRow | BuiltEnd
_Ref = BuiltRailRef | BuiltPointRef | BuiltRef
# The key under which two blocks share a line: the name of a rail, or the id of the point of
# any other source.
_Shared: TypeAlias = "str | NodeId | None"
# The cell that draws a pin: its track, its column and the side that the pin is on.
_Where = tuple[int, int, Literal["W", "E"]]
# A name that a block starts at: the `id()` of the block, and which of its sources the name is.
_Head = tuple[int, object]
Carries = Callable[[str, int], frozenset[str]]
"""A function that says which stubs a symbol has a pin for.

It takes the name of the symbol and its number of lines. It returns a set
that holds "earth", "return", both or neither. `ferrule.symbols.stubs`
answers this for the symbol set of a style.
"""
_ANY = frozenset({"earth", "return"})
# What stands between a pin and where its wire lands: a core of a pre-made cable, or the
# terminal that the wire lands on.
_Piece: TypeAlias = "BuiltCord | StripEnd | PinId"
# A cable on a page: its tag, and the class of a pre-made cable or None for a field cable.
_Cable = tuple[str, str | None]

Spreads = Callable[[str], bool]
"""A function that says whether the symbol of a name can stand as one box over the rows of a span.

`ferrule.grid.symbol.spreads` answers this for the symbol set of a style,
from the entry of the symbol (`ferrule.symbols.Entry.spread`).
"""

Prints = Callable[[str], str]
"""A function that says where the symbol of a name prints the names of its pins.

It returns one of the values of `ferrule.drawing.Names`, such as "card" for
the box of a PLC card and "inside" for a plain box. `ferrule.grid.symbol.prints`
answers this for the symbol set of a style.
"""

Outputs = Callable[[str], int]
"""A function that says how many outputs the symbol of a name has a place for beside a `Return` pin.

`ferrule.grid.symbol.outputs` answers this for the symbol set of a style,
from the entry of the symbol (`ferrule.symbols.Entry.outputs`).
"""


def grids(built: BuiltProject, carries: Carries | None = None) -> list[Grid]:
    """Return the grid of each sheet of *built* that has power blocks."""
    return [grid(built, sheet, carries) for sheet in built.sheets if sheet.blocks]


def grid(
    built: BuiltProject,
    sheet: BuiltSheet,
    carries: Carries | None = None,
    spreads: Spreads | None = None,
    draw_spares: bool = True,
    one_return: bool = False,
    prints: Prints | None = None,
    apart: bool = False,
    outputs: Outputs | None = None,
) -> Grid:
    """Return the grid of *sheet*.

    Each glyph of a part has the symbol that the build gives the part
    (`BuiltPart.symbol`), which every symbol set lists. *prints* tells the
    box of a PLC card from a plain box. With it, each plain box of a card's
    device is drawn as the card (`_Composer._symbols`).

    *carries* says which stubs each symbol has a pin for. The composer
    hangs a stub only under a glyph whose symbol has the pin, and the
    glyph lists it in `Glyph.stubs`.

    Without *carries*, every part can have every stub. Such a grid is for
    the check of `ferrule.grid.nets` and for reading as text. It can hang
    a stub under a symbol that has no pin for it, and `ferrule.grid.place`
    raises `LookupError` for that stub. `ferrule.grid.sheet.placed`
    composes the grid that a page is drawn from, with the symbols of one
    style.

    *spreads* says which symbols can stand as one box over the rows of a
    span. Only their parts join a span. Without it,
    every part of a block device can join one. The grid knows no pages.
    The cut splits a span that a page ends in.

    *draw_spares* says whether the sheet draws the spare conductors that
    have no note: the spare cores of a field cable, and the line that lists
    the spare leads of a cordset. A note prints either way.

    *one_return* says whether a block draws its returns as one rail. The
    loads of a block that return to one place then share one line with one
    name. Without it, each load of a block with no rail on its point ends
    at a name of its own.

    *apart* says that no rows join where they end at one place
    (`ferrule.grid.joined`). The grid repeats it in `Grid.apart`.

    *outputs* says how many outputs each symbol has a place for beside a
    `Return` pin. Without it, no symbol has a place for one.

    A line that starts at a pin of a header runs from the cell of that
    pin, and the header may stand below the line. One walk over the
    sheet puts each cell where it meets it, so the walk does not know a
    cell further down. Each walk therefore reads where the walk before
    it put the cells, and the walks end when no cell that a line asked
    for has moved.

    A finished walk shows which rows of one card stand left of the others
    (`_Composer._short`). The next walk starts their headers further right.
    Each such round moves at least one row, and no row moves twice. So these
    rounds end.

    A finished walk also shows which rows belong to the block above them
    (`_Composer.risen`). The next walk draws those close under it.

    The cells keep moving when a header stands right of a line that
    starts at one of its own pins, since the line then pushes the header
    further right on each walk. Such a line starts at a name of the pin
    after as many walks as the sheet has pins in headers. Each such
    round can name as few as one pin, so the worst case is the square of
    that number of walks.

    A block or a header can start at the `as` name of a row that it
    stands in. Only the walk knows whether it goes on from the row's line
    or starts at the name. When it starts at the name, the next walk ends
    the row at the name too.
    """
    known: dict[Tap, _Where] = {}
    names: frozenset[Tap] = frozenset()
    ended: frozenset[BuiltPointRef] = frozenset()
    low: frozenset[tuple[int, Tap]] = frozenset()
    bare: frozenset[_Head] = frozenset()
    shifts: dict[int, int] = {}
    close: frozenset[int] = frozenset()
    built = started(built)
    built = rows_joined(built, sheet.number, apart)
    (sheet,) = (each for each in built.sheets if each.number == sheet.number)
    table = claims(built, sheet)
    built, sheet = _opened(on_their_lines(built), sheet, table)
    walks = 0
    while True:
        composer = _Composer(
            built,
            sheet,
            table,
            known,
            names,
            ended,
            low,
            bare,
            close,
            carries,
            spreads,
            draw_spares,
            one_return,
            prints,
            outputs,
            shifts,
        )
        found = composer.compose()
        moved = {pin for pin in composer.asked if known.get(pin) != composer.places.get(pin)}
        if composer.lacking:
            ended |= composer.lacking
            known = composer.places
            continue
        if not moved:
            # Every cell stands where the walk took it to be. So the lines are those of the page.
            if composer.short:
                shifts |= composer.short
                known = composer.places
                continue
            if not composer.low <= low:
                low |= composer.low
                continue
            wrong = composer.wrong
            if wrong:
                names |= wrong
                # A row that gives its tap up can start at a name that no line left before.
                bare = frozenset()
                continue
            # A name that the page leaves out keeps its lane, so the next walk moves no line.
            if not composer.unused <= bare:
                bare |= composer.unused
                continue
            if composer.risen <= close:
                return replace(found, apart=apart)
            # A row that belongs to the block above takes one track less, so the tracks move.
            close |= composer.risen
            known = composer.places
            continue
        walks += 1
        if walks > len(composer.places) + 1:
            names |= moved
            walks = 0
        known = composer.places


def _opened(
    built: BuiltProject, sheet: BuiltSheet, table: Claims
) -> tuple[BuiltProject, BuiltSheet]:
    """Return the build and *sheet* with each terminal in the row that uses it (`ferrule.grid.branches`)."""
    screws, cords = Screws(built), drawn_cords(built)

    def begun(pin: BuiltPinAt) -> set[NodeId]:
        far = screws.far(pin.wire, pin.pin)
        if far is None and pin.pin in cords:
            far = screws.far(pin.wire, cords[pin.pin].lands)
        return set() if far is None else {far}

    blocks = tuple(opened(block, screws, begun, table) for block in sheet.blocks)
    found = replace(sheet, blocks=blocks)
    sheets = tuple(found if each.number == sheet.number else each for each in built.sheets)
    return replace(built, sheets=sheets), found


def _same(a: NodeId | None, b: NodeId | None) -> bool:
    """Say whether the build has two places on one point. A place on no point joins nothing."""
    return a is not None and a == b


@dataclass(frozen=True)
class _At:
    """Where a line can be picked up.

    `point` is the line's point, and `track` and `column` are its cell.
    `lane` is the column that the line may run up or down in, or None.
    `straight` is True for a line that starts at the name of a block, or at
    a cell that the page already draws, until the line runs through a part
    or an `Or`. Such a line keeps its lane, and any other line takes a lane
    beside what it feeds.

    `pins` holds the ends of wires that the line touches: the pin of its
    cell, the pins of the branches that it joins, and what a name on the
    line lists, such as a rail. `names` holds the `as` names that stand on
    the line. A wire from any other end gets onto the line only through
    one of these names (`_Composer._route`). `bank` is the bank, such as
    TB:P, whose rail's name starts the line, or None.

    A line is on the page only once something joins it. `ink` holds what
    the page draws then. `root` is the cell of the part, or of the join,
    that the line leaves, when the line starts at one. `tap` names the tap
    that the line is, when it leaves the cell of a pin that another item
    draws. `name` is the name of a block that the line starts at.
    """

    point: NodeId | None
    track: int
    column: Column
    lane: Column | None = None
    straight: bool = False
    pins: frozenset[NodeId] = frozenset()
    bank: BankId | None = None
    names: frozenset[BuiltPointRef] = frozenset()
    root: tuple[int, Column] | None = None
    tap: Tap | None = None
    name: _Head | None = None
    ink: tuple[_Ink, ...] = ()

    @property
    def left(self) -> Column:
        """The column that the line comes from, for what stands on another track."""
        return self.column if self.lane is None else self.lane

    @property
    def open(self) -> bool:
        """Whether the line can split in its lane, because no join stands there.

        That is the lane of a rail or of a tap, or one that a split or a
        header gave the line. A line that comes out of a part has no lane.
        """
        return self.lane is not None and (self.straight or self.lane != self.column)


@dataclass(eq=False)
class _Ink:
    """A part of a line that the page draws when something joins the line (`_Composer._use`)."""

    draw: Callable[[], None]
    done: bool = False


@dataclass(frozen=True)
class _Touched:
    """What a line touches: the ends of wires (`pins`) and the `as` names on it."""

    pins: frozenset[NodeId] = frozenset()
    names: frozenset[BuiltPointRef] = frozenset()

    def __or__(self, other: _Touched) -> _Touched:
        return _Touched(self.pins | other.pins, self.names | other.names)


@dataclass(frozen=True)
class _Pin:
    """A pin that a block starts at, when a load, a sense or a feed of the sheet draws it."""

    pin: NodeId


@dataclass(frozen=True)
class _Ret:
    """The right rail of a block with `ret=`.

    `head` is the track of its name and `depth` picks its lane. `names`
    holds the screws that its name gives.

    `bar` is None when `ret=` names a rail, a point or a pin of a device.
    Then a line joins the rail when its wire ends at no screw, such as at
    a rail or a supply. When `ret=` names a terminal or a bank of a strip,
    `bar` holds the place of each of its terminals (`Screws.one`): the
    terminal, or the jumper bar that joins it to others. Only a wire that
    ends at one of those places ends at the rail. `strip` is the tag of the
    strip then, and None for a core of a cable.

    `output` is the pin of the supply output that `ret=` names, or None.
    `on` holds the `as` name that `ret=` names.
    """

    point: NodeId | None
    head: int
    depth: int
    names: frozenset[NodeId] = frozenset()
    bar: frozenset[NodeId] | None = None
    strip: str | None = None
    output: PinId | None = None
    on: frozenset[BuiltPointRef] = frozenset()


@dataclass(frozen=True)
class _Return:
    """The line from a Return pin that ends at a name and not at the right rail of its block.

    `track` and `column` are the cell that the line leaves. `text` is the
    name, and `screws` lists the screws that the name stands for.
    """

    track: int
    column: Column
    point: NodeId | None
    text: str
    screws: tuple[NodeId, ...]


@dataclass(frozen=True)
class _Ending:
    """A load, a sense or a feed, which waits for the column where the rows end."""

    item: BuiltRef | BuiltGround
    ats: tuple[_At | None, ...]
    track: int
    ret: _Ret | None
    load: bool
    # Each output that the symbol of the load draws, by the line of the symbol (`_led`).
    outlets: Mapping[int, Outlet] = field(default_factory=dict)


@dataclass(frozen=True)
class _Said:
    """The text of a `comment()`, with what the item under it draws.

    `depth` counts the blocks and rows around the item, and `index` is its
    place in `ranges`. `glyphs` holds the symbols that it draws at once,
    and `pending` its places in the list of ends that wait. `inked` holds
    its places in the list of names that wait for a line to leave them.
    """

    text: str
    depth: int
    index: int
    glyphs: range
    pending: range
    inked: range


@dataclass(frozen=True)
class _Going:
    """The arrows of one name, which wait for the column where the rows end."""

    name: BuiltPointRef
    ats: tuple[_At | None, ...]
    track: int


@dataclass(frozen=True)
class _Arrows:
    """The names of a row that a block outside the row starts from. The row ends at their arrows."""

    names: tuple[BuiltPointRef, ...]

    @property
    def lines(self) -> int:
        return sum(max(len(name.points), 1) for name in self.names)


@dataclass
class _Composer:
    built: BuiltProject
    sheet: BuiltSheet
    # The item that draws each terminal that the sheet names.
    claims: Claims
    # Where the walk before this one put the topmost header cell of each pin.
    known: dict[Tap, _Where] = field(default_factory=dict)
    # The pins of headers that a line cannot run from. A line starts at a name of such a pin.
    names: frozenset[Tap] = frozenset()
    # The `as` names that a row must end at, because a block or a header inside the row starts at
    # the name and not at the row's line. The walk before this one found them (`lacking`).
    ended: frozenset[BuiltPointRef] = frozenset()
    # The taps that run to an item which can't stand beside the header outside it (`_low`).
    lowered: frozenset[tuple[int, Tap]] = frozenset()
    # The names of blocks that no line leaves and that the page can do without (`_needless`).
    bare: frozenset[_Head] = frozenset()
    # The blocks that belong to the block above them, by their `id()` (`risen`).
    close: frozenset[int] = frozenset()
    # The stubs that each symbol has a pin for, or None when every part can have every stub.
    carries: Carries | None = None
    # Which symbols can stand as one box over the rows of a span, or None when every symbol can.
    spreads: Spreads | None = None
    # Whether the sheet draws the spare conductors that have no note (`Style.draw_spares`).
    draw_spares: bool = True
    # Whether the returns of a block share one rail (`Style.foot`).
    one_return: bool = False
    # Where each symbol prints the names of its pins, or None when the grid draws no PLC card.
    prints: Prints | None = None
    # How many outputs each symbol has a place for beside a `Return` pin, or None for none.
    output_places: Outputs | None = None
    # How many columns the header of each row moves right, by the `id()` of the row (`_short`).
    shifts: Mapping[int, int] = field(default_factory=dict)
    pen: Pen = field(default_factory=Pen)
    glyphs: list[Glyph] = field(default_factory=list)
    kinds: dict[int, TrackKind] = field(default_factory=dict)
    # The pins that a line looked up in `known`, and where this walk put each pin of a header.
    asked: set[Tap] = field(default_factory=set)
    places: dict[Tap, _Where] = field(default_factory=dict)
    # `apart` holds each `as` name that started a line of its own in this walk. `crossed` holds
    # the far end of each wire that a line does not touch, with the names on that line.
    # `unended` holds each `as` name that this walk did not print at the end of its row.
    # `shown` holds each `as` name that a header prints on the line of the name's row.
    apart: set[BuiltPointRef] = field(default_factory=set)
    crossed: set[tuple[NodeId, frozenset[BuiltPointRef]]] = field(default_factory=set)
    unended: set[BuiltPointRef] = field(default_factory=set)
    shown: set[BuiltPointRef] = field(default_factory=set)
    pending: list[_Ending | _Going] = field(default_factory=list)
    rets: list[tuple[_Ret, str]] = field(default_factory=list)
    # The right rails that a line from a Return pin runs into (`_land`).
    onto: set[_Ret] = field(default_factory=set)
    # The terminals and the cores that a `ret=` names, and each terminal that the build picks for
    # the wires of a bank that a `ret=` names.
    named_returns: set[NodeId] = field(default_factory=set)
    # The track of the terminal that the line of each return wire passes before the line of a
    # strip, by the wire and the column of the terminal.
    passed: dict[tuple[WireId | None, int], int] = field(default_factory=dict)
    # The cell of each terminal on the line of a strip. It stands for one return wire, so the line
    # of another wire never joins it.
    on_strip: set[tuple[int, int]] = field(default_factory=set)
    cursor: int = 0
    # The tracks of each block, row and end, and how many blocks and rows the walk is inside.
    ranges: list[Range] = field(default_factory=list)
    said: list[_Said] = field(default_factory=list)
    # The glyphs that `_ends` draws for each place in `pending`.
    drawn_at_end: dict[int, range] = field(default_factory=dict)
    # The glyph of each name that `_from` starts a line at, or None while nothing joins that line.
    # An item in the body can join it first, and the name still belongs to the row of the line.
    inked: list[int | None] = field(default_factory=list)
    level: int = 0
    # For each header around the item being composed: the first column right of it, and the
    # first track below it. No line from the left runs between the two (`_clear`).
    headers: list[tuple[int, int]] = field(default_factory=list)
    # The glyph of the part that each row with a header starts from, with the `id()` of the row and
    # the first column of the row.
    heads: dict[int, tuple[int, int]] = field(default_factory=dict)
    # Each pin of a device with a wire into it, and the track of the line that draws that wire
    # (`_brings`).
    brought: dict[tuple[NodeId, WireId | None], int] = field(default_factory=dict)
    # The cells that a line on the page leaves, and the line on the same point that each tap on the
    # page takes the place of. `joins` holds the pins of each line into a cell, with the cell.
    used: set[tuple[int, Column] | None] = field(default_factory=set)
    instead: dict[Tap, _At | None] = field(default_factory=dict)
    joins: list[tuple[frozenset[NodeId], tuple[int, Column]]] = field(default_factory=list)
    # The taps of the page that have to be names. The way of such a tap is not free
    # (`Pen.astray`), or the page needs the line that it takes the place of (`_misled`).
    wrong: set[Tap] = field(default_factory=set)
    # The taps of this walk that ran through the header beside their item.
    low: set[tuple[int, Tap]] = field(default_factory=set)
    # The names that the blocks and lines of this walk start at, with the source and what each gives.
    # `left` holds the names that a line leaves, and `unused` those that the page can do without
    # (`_needless`).
    started: dict[_Head, tuple[object, frozenset[NodeId]]] = field(default_factory=dict)
    left: set[_Head] = field(default_factory=set)
    unused: set[_Head] = field(default_factory=set)
    # The cell of each name that stands for a terminal, by the block and the terminal (`_home`), and
    # the `id()` of each part that such a name takes the place of (`_enter`).
    titled: dict[Tap, _Where] = field(default_factory=dict)
    replaced: set[int] = field(default_factory=set)
    # The blocks whose line runs up to the earth pin of the symbol above, by their `id()`.
    risen: set[int] = field(default_factory=set)
    # The row or the end that the walk is at, by its `id()`.
    item: int = 0
    # The tracks of the parts beside each `Or` of the header that the walk is at (`_free`).
    ahead: range = range(0)
    # The number of tracks of each `Or`, by the `id()` of its box, once the walk composed it.
    heights: dict[int, int] = field(default_factory=dict)
    # The cores of the pre-made cables that stand after the pin of their card (`_onto`).
    after: set[NodeId] = field(default_factory=set)
    # The devices whose outputs a load of this walk has drawn (`_led`).
    led: set[str] = field(default_factory=set)
    # The line of each output: its track, the column of the load and the column of the name (`_lead`).
    leads: list[tuple[int, int, int, Outlet]] = field(default_factory=list)

    def __post_init__(self) -> None:
        built = self.built
        self.screws = Screws(built)
        self.outlets = Outlets(built)
        # For each point that is a rail, by its id: the rails and supplies that have the point's
        # name (`_whole`).
        self.rail_ids: dict[NodeId, tuple[RailId | SupplyId, ...]] = {
            p.id: tuple(rail for rail in p.rails if rail.name == p.name)
            for p in built.points
            if p.origin == "rail" and p.name
        }
        # The wires of the other rows that meet at the end of a wire, by that wire.
        self.meet = meeting_wires(built, self.sheet)
        self.points: dict[NodeId, BuiltPoint] = {p.id: p for p in built.points}
        self.rails = self.screws.rails
        self.symbols = self._symbols()
        self.described = {d.tag: d.description for d in built.devices}
        self.parts = {d.tag: d.parts for d in built.devices}
        self.cables = self.screws.cables
        self.strips = self.screws.strips
        # The pre-made cables that the page draws as cores, between each pin and the terminal
        # where a wire to it lands, as of a ZIPLink.
        self.cords = drawn_cords(built)
        # The cables of each pin that stand on its line, with the place where the wire lands
        # (`_chain`). They hold the cables of `self.cords`, so the cores drawn follow that alone.
        self.chains = chained_cords(built) | self.cords
        self.looks = self._looks()
        # Each pin that a line of this sheet draws a wire into. Only that line has the pin's
        # cores, and not another line into the pin (`_pieces_in`).
        self.entered = {
            line[0].pin for line in row_lines(built, self.sheet) if line[0].wire is not None
        }
        # The sheet that draws what stands once for a whole device or cable, by the tag.
        self.first = first_sheets(built)
        # How many symbol columns each device keeps in front of each of its parts in a header,
        # the most that the pieces in front of a pin of it take. So its parts on rows that
        # follow each other stand in one column, and join one span.
        self.depth: dict[str, int] = {}
        for pin in self.chains:
            assert isinstance(pin, PinId)
            self.depth[pin.tag] = max(self.depth.get(pin.tag, 0), len(self._chain(pin)))
        self.blocks = {d.tag for d in built.devices if d.drawn_as == "block"}
        # The `Group` of each part and each common pin of a device, by the tag and the name.
        # A common pin that several Groups name belongs to each of them.
        self.group_of: dict[tuple[str, str | None], frozenset[str]] = {}
        for group in built.groups:
            for name in (*group.parts, *group.common_pins):
                key = (group.device, name)
                self.group_of[key] = self.group_of.get(key, frozenset()) | {
                    f"{group.device}.{group.name}"
                }
        self.outputs = source_pins(built)
        # The parts that move others or that another moves. They print references of their own.
        self.moving = {
            (d.tag, part) for d in built.devices for k, v in d.moves.items() for part in (k, *v)
        }
        # The line of each bank, such as TB:P, that a block outside the one being composed
        # draws, so that a block from the bank goes on from it through a block from another
        # bank between them.
        self.bank_lines: dict[BankId, _At] = {}
        # How many times the blocks of the project start from each `as` name, and the `as` names
        # that the `ret=` of a block names. A name is a `BuiltPointRef` here and below, and not its
        # text, because several rows can have one text.
        self.starts: dict[BuiltPointRef, int] = {}
        self.returned: set[BuiltPointRef] = set()
        # What the lines touch at the end of the row of each `as` name, on any sheet.
        self.rows: dict[BuiltPointRef, _Touched] = {}
        # What each line with a name on it touches, by the name: the end of the row of the name,
        # and each `Or` of this sheet that joins the name to other lines.
        self.touched: dict[BuiltPointRef, list[_Touched]] = {}
        # What the line from a pin touches when an `Or` of this sheet joins it to other lines.
        self.joined: dict[NodeId, _Touched] = {}
        for other in built.sheets:
            for block in other.blocks:
                for name in _started(block):
                    self.starts[name] = self.starts.get(name, 0) + 1
                self.returned.update(_returned(block))
                self._note_rows(block, _Touched())
                for row in _rows(block) if other is self.sheet else ():
                    for place in _joins(header(row.items, self.rails)):
                        line = self._leaving(place)
                        for name in line.names:
                            self.touched.setdefault(name, []).append(line)
                        for pin in line.pins:
                            self.joined[pin] = self.joined.get(pin, _Touched()) | line
        for name, line in self.rows.items():
            self.touched.setdefault(name, []).append(line)
        # The odd return of each Return pin that has one, by the pin.
        self.switched = odd_returns(built)
        # The pins that the loads, senses and feeds of the sheet draw, with the pins of the
        # contacts of their odd returns, and the pins that its headers draw.
        ends = [end for block in self.sheet.blocks for end in _ends(block)]
        self.ending = {pin.pin for end in ends for pin in pins(end.item)}
        self.ending |= {
            pin
            for end in ends
            if end.kind == "load"
            for ref in _parts(end.item)
            for line in ref.pins
            for contact in self._contacts(line)
            for pin in self._cell_pins(contact)
        }
        # The terminals where the line of a load, a sense or a feed ends at a symbol.
        self.landings = {
            claim.pin
            for spot, claim in self.claims.spots.items()
            if spot.role == "end" and claim.draws
        }
        # The block from a bank whose rail each item leaves (`Screws.homes`), and that of each
        # symbol of the page.
        self.homes = self.screws.homes(self.sheet.blocks)
        self.home_of: dict[tuple[int, int], int] = {}
        self.headed = {
            (home, pin)
            for block in self.sheet.blocks
            for row in _rows(block)
            for item in row.items
            for ref in _parts(item)
            for pin in self._cell_pins(ref)
            for home in (0, self.homes.get((id(row), self.screws.one(pin)), 0))
        }
        # The pins of block devices that the headers of several parts take a line in at.
        takers: dict[NodeId, set[str | None]] = {}
        for block in self.sheet.blocks:
            for row in _rows(block):
                for item in row.items:
                    for ref in _parts(item):
                        for line in ref.pins:
                            if self._through(ref, line):
                                takers.setdefault(line[0].pin, set()).add(ref.part)
        self.several = frozenset(pin for pin, parts in takers.items() if len(parts) > 1)
        # The loads, senses, feeds and blocks that draw nothing, by `id()` (`_quiet`).
        self.quiet: set[int] = set()
        for block in self.sheet.blocks:
            self._quiet(block)
        # The `as` names of the sheet's rows, and how many blocks of the sheet start from each.
        self.named = {
            name for block in self.sheet.blocks for row in _rows(block) for name in row.points
        }
        self.here: dict[BuiltPointRef, int] = {}
        for block in self.sheet.blocks:
            for name in _started(block):
                self.here[name] = self.here.get(name, 0) + 1
        lines = max((self._widest(block) for block in self.sheet.blocks), default=1)
        self.group = lines + 1

    @property
    def lacking(self) -> set[BuiltPointRef]:
        """The `as` names that start a line on the page and stand nowhere on the line of their row."""
        through = {name for far, names in self.crossed for name in self._route(far, names)}
        return (self.apart | through) & self.unended - self.shown

    def _note_rows(self, item: _Body, around: _Touched) -> None:
        """Note in `rows` what the lines touch at the end of each named row in *item*.

        *around* is what the lines into *item* touch. A row whose header the
        build emptied, because of an error in it, ends where those lines are.
        """
        match item:
            case BuiltEnd():
                return
            case BuiltPower():
                around = _Touched()
                for source in item.sources:
                    around |= self._leaving(box(source, self.rails))
            case BuiltRow():
                if item.items:
                    around = self._leaving(header(item.items, self.rails))
                self.rows |= {ref: around for ref in item.points if ref.name is not None}
        for each in item.body:
            self._note_rows(each, around)

    def _leaving(self, found: Box) -> _Touched:
        """Return what the lines touch where they leave *found*."""
        match found.kind:
            case "part" | "group":
                held: set[NodeId] = set()
                for ref in _parts(found.item) if found.item is not None else []:
                    for line in ref.pins:
                        pieces = self._pieces_out(line)
                        last = pieces[-1] if pieces else line[-1].pin if line else None
                        if last is not None:
                            held.add(last.pin if isinstance(last, BuiltCord) else last)
                return _Touched(frozenset(held))
            case "name" if isinstance(found.item, BuiltRailRef):
                return _Touched(frozenset({RailId(found.item.name)}))
            case "name":
                return _Touched(names=_names(found.item))
            case "series":
                inside = found.boxes[-1:]
            case "parallel":
                inside = found.boxes
        touched = _Touched()
        for place in inside:
            touched |= self._leaving(place)
        return touched

    def _route(self, far: NodeId, names: frozenset[BuiltPointRef]) -> set[BuiltPointRef]:
        """Return the names that a wire from *far* runs through to a line with *names* on it.

        It is the shortest way from name to name along lines that touch
        both (`touched`). The value is empty when no name leads to *far*.
        """
        # The loop adds the longer ways at the end, so it meets the shortest way first.
        ways: list[tuple[BuiltPointRef, ...]] = [(name,) for name in _sorted(names)]
        seen = set(names)
        for way in ways:
            for line in self.touched.get(way[-1], ()):
                if far in line.pins:
                    return set(way)
                ways += [(*way, name) for name in _sorted(line.names - seen)]
                seen |= line.names
        return set()

    def _groups(self, item: _Body) -> frozenset[str]:
        """Return each `Group` of a device whose parts *item* draws, at any depth, as "PLC1.inputs"."""
        return frozenset().union(
            *(
                self.group_of[ref.device, name]
                for ref in _drawn(item)
                for name in (ref.part, ref.screw if isinstance(ref, BuiltPartRef) else None)
                if (ref.device, name) in self.group_of
            )
        )

    # ── Columns ────────────────────────────────────────────────────────

    def _symbol_column(self, column: int) -> int:
        """Return the first symbol column at or right of *column*."""
        g = self.group
        return column + (g - 1 - column % g)

    def _lanes(self, column: int) -> int:
        """Return the first lane of the first group that starts at or right of *column*."""
        g = self.group
        return -(-column // g) * g

    # ── The sheet ──────────────────────────────────────────────────────

    def compose(self) -> Grid:
        top = 0
        shared: dict[_Shared, _At] = {}
        names: tuple[str, ...] = ()
        # Each block with one end, by the place of the end in `pending`.
        alone: dict[int, int] = {}
        for block in self.sheet.blocks:
            if id(block) in self.quiet:
                # The block draws nothing, so it takes no track (`_quiet`).
                continue
            # The rails run on past a block with no source (`ferrule.grid.started`).
            rails = _rail_names(block) if block.sources else names
            if rails is None or set(rails) != set(names):
                shared = {}
            names = rails or ()
            began, inside = self._drawn_yet(), len(self.ranges)
            start, top = self._power(block, (), top, self.group - 1, None, 0, shared)
            if len(self.pending) == began[1] + 1:
                alone[began[1]] = id(block)
            self._range(block, start, top, 0, began)
            if id(block) in self.close:
                # The row belongs to the block above, so a page keeps the two together.
                above = max(k for k, r in enumerate(self.ranges[:inside]) if r.depth == 0)
                self.ranges[above] = replace(self.ranges[above], stop=top)
                self.ranges[inside:] = [replace(r, depth=r.depth + 1) for r in self.ranges[inside:]]
        for home, pin in sorted(self.headed):
            cell = self._find(pin, home)
            if cell is not None:
                self.places[home, pin] = cell
        end = self._symbol_column(max(self.cursor, self.group - 1))
        # The pieces in front of a load, a sense or a feed stand left of the end column.
        end += self.group * max(
            (
                self._deep(self._lines(waiting), waiting.ats)
                for waiting in self.pending
                if isinstance(waiting, _Ending)
            ),
            default=0,
        )
        land, depth = self._ends(end)
        self.risen = {
            alone[k]
            for k, drew in self.drawn_at_end.items()
            if k in alone and any(self.glyphs[index].joins is not None for index in drew)
        }
        stubs = self._stubs()
        done = self.pen.finish(land + 2 + depth)
        self.wrong = self._misled() | self.pen.astray(done)
        self.unused = self._needless()
        cells, runs = stamp(
            self.built, done.cells, lambda index: self.glyphs[index].text, self.sheet.number
        )
        self._leave(done, cells, runs)
        cells = self._commented(cells)
        tracks = tuple(Track(self.kinds.get(t, "line")) for t in range(top))
        found = Grid(
            label=str(self.sheet.number),
            title=self.sheet.title or "",
            tracks=tracks,
            columns=len(done.numbers),
            cells=cells,
            glyphs=tuple(
                replace(g, column=done.column(g.column), outlets=self._outlets(g))
                for g in self.glyphs
            ),
            end=done.column(end),
            rail=done.column(land + 1),
            stubs=stubs,
            problems=done.problems,
            ranges=tuple(sorted(self.ranges, key=lambda each: (each.track, each.depth))),
            runs=runs,
        )
        self.short = self._short()
        return self._noted(self._plugged(self._cabled(self._spanned(found))))

    def _drawn_yet(self) -> tuple[int, int, int]:
        """Return how many glyphs, waiting ends and waiting names the sheet has."""
        return len(self.glyphs), len(self.pending), len(self.inked)

    def _range(
        self,
        item: _Body,
        start: int,
        stop: int,
        depth: int,
        began: tuple[int, int, int],
        branch: bool = False,
    ) -> None:
        """Note the tracks of *item*, and its comment with the glyphs that the item draws.

        *began* is what the sheet had before *item* (`_drawn_yet`). *branch*
        says that a branch of joined rows draws the item.
        """
        kind = "branch" if branch else _KINDS[item.kind]
        groups = frozenset() if branch else self._groups(item)
        self.ranges.append(Range(kind, start, stop, depth, item.file, item.line, groups))
        if item.comment is not None:
            drew = map(range, began, self._drawn_yet())
            self.said.append(_Said(item.comment, depth, len(self.ranges) - 1, *drew))

    def _commented(self, cells: dict[tuple[int, int], Cell]) -> dict[tuple[int, int], Cell]:
        """Return *cells* with each comment on the cell of the first symbol that its item draws.

        The first symbol is the leftmost one on the topmost track. Of the
        comments on one cell, the outermost comes first. The range of an
        item keeps the text when the comment has a cell.
        """
        first: dict[int, tuple[int, int]] = {}
        for at, cell in cells.items():
            if cell.glyph is not None:
                first[cell.glyph] = min(at, first.get(cell.glyph, at))
        found = dict(cells)
        named = {glyph for glyph in self.inked if glyph is not None}
        for said in sorted(self.said, key=lambda each: each.depth):
            ends = (self.drawn_at_end.get(k, ()) for k in said.pending)
            drew = {*said.glyphs, *(glyph for each in ends for glyph in each)} - named
            drew |= {
                glyph
                for glyph in self.inked[said.inked.start : said.inked.stop]
                if glyph is not None
            }
            at = min((first[glyph] for glyph in drew if glyph in first), default=None)
            if at is not None:
                self.ranges[said.index] = replace(self.ranges[said.index], comment=said.text)
                found[at] = replace(found[at], comments=(*found[at].comments, said.text))
        return found

    def _misled(self) -> set[Tap]:
        """Return the taps that take the place of a line which the page needs.

        Without the row of the tap, the line would leave a symbol and end in
        the air. Or the line is the only one that draws a wire into the
        jumper bar of the terminal. The build picks the terminal that the
        wire lands on, and a line to any terminal of the bar draws it.
        """
        found = {
            tap
            for tap, at in self.instead.items()
            if at and at.root and at.root not in self.used and not self._lands(at)
        }
        fed: set[tuple[NodeId, NodeId]] = set()
        for pins_, at in self.joins:
            cell = self.pen.glyphs.get(at)
            into = (cell.w.pin, *cell.w.names) if cell is not None and cell.w is not None else ()
            fed |= {(far, self.screws.one(pin)) for far in pins_ for pin in into if pin}
        for cell in self.pen.glyphs.values():
            # The name "TB-1 / P" draws the wire from P to TB:1 by itself.
            names = cell.w.names if cell.w is not None and cell.w.pin is None else ()
            fed |= {(far, self.screws.one(pin)) for far in names for pin in names}
        for wire in self.built.wires:
            if wire.kind == "bar" or self.sheet.number not in wire.sheets:
                continue
            ends = wire.drawn or (wire.start, wire.end)
            for far, pin in (ends, ends[::-1]):
                bar = self.screws.one(pin)
                if pin not in self.screws.bank_of or self.screws.one(far) == bar:
                    continue
                if (far, bar) in fed:
                    continue
                # One line is enough, so the topmost row with such a tap gives its tap up.
                taps = (
                    tap
                    for tap, at in self.instead.items()
                    if at and far in at.pins and self.screws.one(tap[1]) == bar
                )
                found.update(islice(taps, 1))
        return found

    def _lands(self, at: _At) -> bool:
        """Say whether the line at *at* can end at the terminals that it leaves, as at a feed.

        A line has to come to each of them.
        """
        if not at.pins or not (len(at.pins) == 1 or self._barred(at.pins)):
            return False
        cells = (self.pen.glyphs.get(cell) for _, cell in self.joins)
        come = {cell.w.pin for cell in cells if cell is not None and cell.w is not None}
        return all(isinstance(pin, StripEnd) and pin in come for pin in at.pins)

    def _needless(self) -> set[_Head]:
        """Return the names of blocks that no line leaves, and that the page can do without.

        Each row of such a block starts at a cell elsewhere. A block that
        starts no line has no name at all (`ferrule.grid.started`).
        The name of a rail stays when no other name with a line gives the
        rail, because the check asks for the name of each rail that a row or
        an end starts from.
        The `as` name of a row of this sheet goes. With an error of the build
        it goes only when a row of the block starts elsewhere, because it can
        be all that the page draws of the block. An arrow from another sheet
        stays, because the arrow at its other end refers to it.
        Any other name stays when the sheet shows neither the rail nor a
        terminal that the name gives. "TB-1 / 1" is then all that says where
        the line into the bank comes from.

        A name also stays when it gives a terminal that no row draws and
        no row of the block starts elsewhere. An error of the build leaves
        such a name, and it is then all that the page draws of the source.
        """
        shown = {pin for name in self.left & self.started.keys() for pin in self.started[name][1]}
        # The pins that a symbol draws, and those that a row draws. No row starts at the symbol
        # where the line of a feed ends.
        symbols: set[NodeId | None] = set()
        drawn: set[NodeId | None] = set()
        for cell in self.pen.glyphs.values():
            pins_ = {port.pin for port in cell.ports}
            symbols |= pins_
            if cell.glyph is not None and self.glyphs[cell.glyph].kind != "end":
                drawn |= pins_
        # The names whose line a row would leave if it did not start at a cell elsewhere.
        passed = {at.name for at in self.instead.values() if at is not None}
        found: set[_Head] = set()
        for name, (source, given) in self.started.items():
            if name in self.left:
                continue
            if isinstance(source, BuiltRailRef):
                needless = given <= shown
            elif isinstance(source, BuiltPointRef):
                needless = source in self.named and (name in passed or not self.built.errors)
            elif name in passed:
                # A name such as "TB / 1" gives neither, so the page loses nothing without it.
                needless = not given or not given.isdisjoint(shown | symbols)
            else:
                ends = {pin for pin in given if isinstance(pin, StripEnd | PinId)}
                needless = ends <= drawn or given <= shown
            if needless:
                found.add(name)
        return found

    # ── Spans ──────────────────────────────────────────────────────────

    def _can_spread(self, symbol: str | None) -> bool:
        """Say whether a glyph with *symbol* can stand as one box over the rows of a span (`Spreads`)."""
        return self.spreads is None or self.spreads(symbol or BOX)

    def _is_card(self, symbol: str) -> bool:
        """Say whether *symbol* is the box of a PLC card (`Prints`)."""
        return self.prints is not None and self.prints(symbol) == "card"

    def _symbols(self) -> dict[tuple[str, str], str]:
        """Return the symbol of each part, by the tag of its device and the name of the part.

        It is the symbol that the build gives the part. When a device has a
        part with the symbol of a PLC card, its parts that would be plain
        boxes have that symbol too. So the rows of one device all draw it
        as a card.
        """
        found: dict[tuple[str, str], str] = {}
        for device in self.built.devices:
            card = next((p.symbol for p in device.parts if self._is_card(p.symbol)), None)
            for part in device.parts:
                plain = self.prints is not None and self.prints(part.symbol) == "inside"
                found[device.tag, part.name] = card if card and plain else part.symbol
        return found

    def _spanned(self, found: Grid) -> Grid:
        """Return *found* with each run of parts of a block device that stand one under the other as one span.

        A part can join a span when it stands alone on its lines, has a
        symbol that can spread over the rows (`Spreads`), prints only the
        reference to its figure, and hangs no stub. Each of its tracks must
        reach the device once. A part of several lines, such as a channel
        with two pins, joins as a whole. A part is a head when its row starts
        from it, and an end when its row ends at it. A part in the middle of
        a row joins no span. The parts of a run are of one device and one
        class, in one column. Their tracks follow each other, but for the
        tracks that `_free` left empty. No part appears twice in a run. The
        cut splits a span that a page ends in.
        """

        def span(run: list[int]) -> Glyph:
            glyph = found.glyphs[run[0]]
            n = sum(found.glyphs[i].lines for i in run)
            return replace(
                glyph,
                stubs=_ANY if self.carries is None else self.carries(glyph.symbol or BOX, n),
            )

        return self._merged(found, self._span_runs(found), span)

    def _short(self) -> dict[int, int]:
        """Return how many columns each row has to move right, by the `id()` of the row.

        The parts of a card that start rows stand in one column, so that
        one box can hold those that follow each other. It is the furthest
        right that one of them needs, as when one row passes a terminal in
        front of the card. Only rows of the sheet that start in one column
        count. Other rows can stand between them. A row that moved before
        (`shifts`) doesn't move again.
        """
        groups: dict[tuple[str, int], list[tuple[int, int]]] = {}
        for index, (row, start) in self.heads.items():
            glyph = self.glyphs[index]
            if glyph.device in self.blocks and self._can_spread(glyph.symbol):
                groups.setdefault((glyph.device, start), []).append((glyph.column, row))
        short: dict[int, int] = {}
        for group in groups.values():
            right = max(column for column, _ in group)
            short |= {row: right - column for column, row in group if column < right}
        return {row: n for row, n in short.items() if row not in self.shifts}

    def _span_runs(self, found: Grid) -> list[list[int]]:
        """Return the glyphs of each span of *found*, by index, from the top down (`_spanned`)."""
        reach: dict[tuple[int, str], int] = {}
        for glyph in found.glyphs:
            if glyph.device is not None:
                for track, _ in cells_of(glyph):
                    reach[track, glyph.device] = reach.get((track, glyph.device), 0) + 1
        hung = {stub.glyph for stub in found.stubs}
        runs: dict[tuple[str, str, int], list[int]] = {}
        for index, glyph in enumerate(found.glyphs):
            kind = "end" if glyph.kind == "end" else "head" if index in self.heads else None
            device = glyph.device
            if (
                kind is None
                or device not in self.blocks
                or glyph.part is None
                or (device, glyph.part) in self.moving
                or index in hung
                or any(reach[track, device] != 1 for track, _ in cells_of(glyph))
                or not self._can_spread(glyph.symbol)
            ):
                continue
            runs.setdefault((device, kind, glyph.column), []).append(index)
        merged: list[list[int]] = []
        for members in runs.values():
            members.sort(key=lambda index: found.glyphs[index].track)
            run = [members[0]]
            for index in members[1:]:
                before, glyph = found.glyphs[run[-1]], found.glyphs[index]
                taken = {found.glyphs[i].part for i in run}
                between = range(before.track + before.lines, glyph.track)
                if self._goes_over(found, between, glyph.column) and glyph.part not in taken:
                    run.append(index)
                    continue
                merged.append(run)
                run = [index]
            merged.append(run)
        return [run for run in merged if len(run) > 1]

    @staticmethod
    def _goes_over(found: Grid, between: range, column: int) -> bool:
        """Say whether a run of glyphs in *column* goes on over the tracks *between*, which `_free` left empty."""
        return all(
            found.tracks[t].kind == "line" and (t, column) not in found.cells for t in between
        )

    # ── Cables ─────────────────────────────────────────────────────────

    def _cabled(self, found: Grid) -> Grid:
        """Return *found* with each run of cores of one cable as one capsule.

        A run is the cores of one cable, of one kind, in one column. Their
        tracks follow each other, but for the tracks that `_free` left
        empty. A capsule reaches over its run only,
        so it never crosses a row whose line is not a core of its cable.
        A cable split over rows that do not follow each other has a capsule
        for each run, and each prints the tag. A run of one core is a
        capsule too. A core is a lone core, a slash and its marking such as
        "W1-BK" with no capsule, when it is the only core of its cable that
        the sheet draws and the sheet draws none of the cable's spares and
        prints none of its notes. The cores of a run that starts at the second
        or a later line of a row are lone cores too.
        The first sheet whose rows draw a core of the cable draws its
        spares, on tracks of their own (`_spared`), and prints its notes
        over the cable's first capsule (`_capsule_notes`). A ZIPLink cable has no
        spares: the first sheet whose rows draw a pin of it draws each of its
        free pins joined (`_connected`). A shielded cable's
        capsule is dashed. The capsule prints the cable's description, or
        its part when the cable has none.
        """
        runs = self._core_runs(found)
        if not runs:
            return found
        cables = {cable.tag: cable for cable in self.built.cables}
        looks = self.looks
        spares, noted = self._spares(cables)
        positions = self._positions()

        def cable_of(index: int) -> _Cable:
            glyph = found.glyphs[index]
            assert glyph.device is not None
            return glyph.device, glyph.cable

        drawn: dict[_Cable, int] = {}
        for run in runs:
            drawn[cable_of(run[0])] = drawn.get(cable_of(run[0]), 0) + len(run)
        capsules: list[list[int]] = []
        for run in runs:
            key = cable_of(run[0])
            lone = drawn[key] == 1 and not (spares.get(key) or noted.get(key) or positions.get(key))
            if not lone and found.tracks[found.glyphs[run[0]].track].kind != "line":
                capsules.append(run)

        def capsule(run: list[int]) -> Glyph:
            symbol, description = looks[cable_of(run[0])]
            return replace(
                found.glyphs[run[0]],
                symbol=symbol,
                parts=tuple(found.glyphs[i].part or "" for i in run),
                description=description,
            )

        found = self._merged(found, capsules, capsule)
        for key in sorted(drawn, key=lambda key: (key[0], key[1] or "")):
            if spares.get(key):
                found = _spared(found, key, looks[key], spares[key])
            if positions.get(key):
                found = self._connected(found, key, looks[key], positions[key])
            if noted.get(key):
                found = _capsule_notes(found, key, looks[key], noted[key])
        return found

    def _looks(self) -> dict[_Cable, tuple[str, str | None]]:
        """Return the symbol and the description of the capsule of each cable, by the cable's tag and the class of a pre-made cable."""
        found: dict[_Cable, tuple[str, str | None]] = {
            (cable.tag, None): (
                "cable" if cable.shield is None else "shielded_cable",
                cable.description or cable.part,
            )
            for cable in self.built.cables
        }
        for cords in self.cords.values():
            for cord in cords.cords:
                found[cord.tag, cord.type] = ("cable", cord.description)
        return found

    def _core_runs(self, found: Grid) -> list[list[int]]:
        """Return each run of cores of *found*, by index, from the top down (`_cabled`)."""
        held: dict[tuple[str, str | None, GlyphKind, int], list[int]] = {}
        for index, glyph in enumerate(found.glyphs):
            tag = glyph.device
            if (
                glyph.kind in ("core", "derived", "end")
                and tag is not None
                and (tag, glyph.cable) in self.looks
                and glyph.symbol == "core"
                and glyph.lines == 1
            ):
                key = (tag, glyph.cable, glyph.kind, glyph.column)
                held.setdefault(key, []).append(index)
        runs: list[list[int]] = []
        for members in held.values():
            members.sort(key=lambda index: found.glyphs[index].track)
            run = [members[0]]
            for index in members[1:]:
                between = range(found.glyphs[run[-1]].track + 1, found.glyphs[index].track)
                if self._goes_over(found, between, found.glyphs[index].column):
                    run.append(index)
                    continue
                runs.append(run)
                run = [index]
            runs.append(run)
        return sorted(
            runs, key=lambda run: (found.glyphs[run[0]].track, found.glyphs[run[0]].column)
        )

    def _spares(
        self, cables: dict[str, BuiltCable]
    ) -> tuple[dict[_Cable, tuple[str, ...]], dict[_Cable, tuple[BuiltNote, ...]]]:
        """Return the spare cores that this sheet draws of each cable, and the notes that it prints.

        A spare core is a core that no wire of the build ends at. The
        first sheet whose rows draw a core of the cable draws the spares
        and prints the notes. A core with a note is in the second value
        only, so it draws no stub.
        """
        used: dict[str, set[str]] = {}
        for wire in self.built.wires:
            for end in (wire.start, wire.end):
                if isinstance(end, CoreId) and end.tag in cables:
                    used.setdefault(end.tag, set()).add(end.core)
        spares: dict[_Cable, tuple[str, ...]] = {}
        noted: dict[_Cable, tuple[BuiltNote, ...]] = {}
        for tag, cable in cables.items():
            if self.first.get(tag) != self.sheet.number:
                continue
            taken = used.get(tag, set())
            noted[tag, None] = tuple(note for note in self.built.notes if note.tag == tag)
            taken = taken | {core for note in noted[tag, None] for core in note.cores}
            if self.draw_spares:
                spares[tag, None] = tuple(core for core in cable.cores if core not in taken)
        return spares, noted

    def _positions(self) -> dict[_Cable, tuple[BuiltFreePin, ...]]:
        """Return the free pins of each pre-made cable that this sheet draws them for (`BuiltFreePins`)."""
        return {
            (each.tag, each.type): each.pins
            for each in self.built.free_pins
            if each.sheet == self.sheet.number
        }

    def _connected(
        self,
        found: Grid,
        cable: _Cable,
        look: tuple[str, str | None],
        positions: tuple[BuiltFreePin, ...],
    ) -> Grid:
        """Return *found* with each of *positions* of *cable* drawn joined, on a row of its own.

        A row holds the module terminal, the cable's core and the card's
        pin, in that order from the left when the topmost core of the cable
        on the sheet stands in front of the card, and the other way round
        when it stands after it (`after`). The line between them is a tie of
        mounting and no wire. A terminal that a wire of the build ends at
        has a name on its far side (`_joined`).

        The rows stand under the first capsule of the cable, from the top
        down, whose last track ends every row around it and has room under
        it (`_lane_room`), and the cores join that capsule as its last
        lines. Otherwise they stand in a capsule of their own, in the
        column of the topmost capsule or core of the cable, under the first
        such track below it. The last track of the sheet is always one. The
        card's pins on the rows join the span of the card's parts above
        them, when one ends on the track above (`_carded`).
        """
        held = sorted(
            (g.symbol == "core", g.track, g.column, index)
            for index, g in enumerate(found.glyphs)
            if (g.device, g.cable) == cable
            and g.symbol is not None
            and (g.symbol == "core" or g.symbol in CAPSULES)
        )
        markings = tuple(p.core.pin for p in positions)
        _, track, column, like = min(held, key=lambda each: each[1:])
        port = found.cells[track, column].w
        left = port is not None and port.pin in self.after
        # The columns that the rows take: the card's, the core's, the terminal's and the name's.
        far = self.group + (1 if any(p.wires for p in positions) else 0)
        reach = (column - self.group, column + far) if left else (column - far, column + self.group)

        def free(track: int) -> bool:
            return _ends_rows(found, track) and _lane_room(found, track, *reach)

        for lone, track, at, index in held:
            last = track + found.glyphs[index].lines - 1
            if not lone and at == column and free(last):
                found = _added(found, last, column, markings, index)
                break
        else:
            glyph = found.glyphs[like]
            last = next(
                t for t in range(glyph.track + glyph.lines - 1, len(found.tracks)) if free(t)
            )
            new = replace(glyph, symbol=look[0], description=look[1])
            found = _added(found, last, column, markings, None, new)
            index = len(found.glyphs) - 1
        # The first of these rows stands as any row does, and the others stand close under it.
        rows = range(last + 1, last + 1 + len(positions))
        kinds = (Track("row"), *(Track("close"),) * (len(rows) - 1))
        tracks = (*found.tracks[: rows.start], *kinds, *found.tracks[rows.stop :])
        found = replace(found, tracks=tracks)
        return self._joined(found, rows, column, index, positions, left)

    def _joined(
        self,
        found: Grid,
        rows: range,
        column: int,
        index: int,
        positions: tuple[BuiltFreePin, ...],
        left: bool,
    ) -> Grid:
        """Return *found* with the spare cores of capsule *index* on *rows* as *positions*, each joined.

        The card stands left of the core when *left* is True, and the
        module terminal right of it. A terminal that a wire of the build
        ends at, such as the one that `PLC1.pin("C1", N1)` asks for, has a
        short line on the side away from the cable, to the name that
        `_pinned` gives. A core with no terminal is the module's own pin
        (`BuiltFreePin.terminal`), so the name stands where the terminal
        would.
        """
        cells = dict(found.cells)
        glyphs = list(found.glyphs)
        capsule = glyphs[index]
        n = len(positions)
        base = capsule.lines - n
        glyphs[index] = replace(
            capsule,
            pins=capsule.pins[:base] + tuple((p.core.pin, None) for p in positions),
            spares=capsule.spares[: len(capsule.spares) - n],
        )
        cards: list[int] = []
        card = next((p.card.tag for p in positions if p.card is not None), None)
        runs = dict(found.runs)
        way = 1 if left else -1
        terminal_at, card_at = column + way * self.group, column - way * self.group
        for k, (track, p) in enumerate(zip(rows, positions, strict=True)):
            ends = [column]
            port = None
            # When the core is the module's own pin, the wires end at the core, so its cell lists them.
            alone = p.alone if p.terminal is None else ()
            cells[track, column] = Cell(
                "screw", "", index, base + k, Port(p.core, p.point, wires=alone)
            )
            name_at = terminal_at
            if p.terminal is not None:
                at_terminal = Port(p.terminal, p.point, wires=p.alone)
                cells[track, terminal_at] = Cell("screw", "", len(glyphs), 0, at_terminal)
                if isinstance(p.terminal, PinId):
                    glyphs.append(self._pin_box(p.terminal, track, terminal_at, not left))
                else:
                    glyphs.append(
                        Glyph(
                            "derived",
                            "terminal",
                            track,
                            terminal_at,
                            1,
                            self.screws.text(p.terminal) or str(p.terminal),
                            pins=((_pin_name(p.terminal), None),),
                            device=p.terminal.tag,
                            part=self.screws.part(p.terminal),
                        )
                    )
                ends.append(terminal_at)
                name_at = terminal_at + way
            if p.wires:
                text, port = self._pinned(p)
                cells[track, name_at] = Cell("name", "", len(glyphs), 0, port)
                glyphs.append(Glyph("return" if left else "rail", None, track, name_at, 1, text))
                ends.append(name_at)
            if p.card is not None:
                pin = Port(p.card, p.point)
                cell = Cell("part", "", len(glyphs), 0, None, pin) if left else None
                cells[track, card_at] = cell or Cell("screw", "", len(glyphs), 0, pin)
                cards.append(len(glyphs))
                glyphs.append(self._pin_box(p.card, track, card_at, left))
                ends.append(card_at)
            elif card is not None:
                # A pin of the cable that the card leaves free keeps a line of the card's box,
                # with no pin and no line to it, so the box stays whole.
                cells[track, card_at] = Cell("screw", "", len(glyphs), 0)
                cards.append(len(glyphs))
                glyphs.append(
                    Glyph(
                        "derived",
                        BOX,
                        track,
                        card_at,
                        1,
                        card,
                        pins=((None, None),),
                        device=card,
                    )
                )
            lo, hi = min(ends), max(ends)
            for c in range(lo, hi + 1):
                cell = cells.get((track, c)) or Cell("wire", "")
                sides = ("E" if c < hi else "") + ("W" if c > lo else "")
                cells[track, c] = replace(cell, sides=sides, east=Link(p.point) if c < hi else None)
            if port is not None:
                # The line between the terminal and the name draws each wire that no row draws.
                # It draws none of the others, and only names their point.
                at = min(name_at, name_at - way)
                cells[track, at] = replace(cells[track, at], east=Link(p.point, p.alone))
                for wire in p.alone:
                    runs[wire] = runs.get(wire, 0) + 1
        columns = max(found.columns, *(c + 1 for _, c in cells))
        found = replace(found, cells=cells, glyphs=tuple(glyphs), columns=columns, runs=runs)
        return self._carded(found, rows[0] - 1, card_at, cards, left)

    def _pin_box(self, pin: PinId, track: int, column: int, left: bool) -> Glyph:
        """Return the glyph of a device's pin *pin* that a pre-made cable plugs into, at *track* and *column*.

        It draws the symbol of the device's part whose last pin is *pin*,
        or a box. The pin's name stands on the E side when *left* is True,
        toward a cable on its right, and on the W side otherwise.
        """
        part = next(
            (q.name for q in self.parts.get(pin.tag, ()) if q.pins[-1:] == (pin.pin,)),
            None,
        )
        return Glyph(
            "derived",
            BOX if part is None else self.symbols.get((pin.tag, part), BOX),
            track,
            column,
            1,
            pin.tag,
            pins=((None, pin.pin),) if left else ((pin.pin, None),),
            device=pin.tag,
            part=part,
        )

    def _pinned(self, p: BuiltFreePin) -> tuple[str, Port]:
        """Return the name that the wires at *p* come from, and its port.

        The wires are those at the terminal, or at the core when *p* has no
        terminal. The name is the rail or the number of the point, as `_land` writes
        the name that a line ends at: "N1", or "TB-8 / N1" when a wire
        that no row draws comes from a screw (`Screws.lands`). The port
        lists only the wires that no row draws (`BuiltFreePin.alone`).
        """
        screws = self.screws.lands((p.core if p.terminal is None else p.terminal,), None)
        rails = self.rail_ids.get(p.point, ()) if p.point is not None else ()
        name = self._number(p.point) or (str(p.point) if p.point is not None else "?")
        text = ", ".join(self.screws.text(s) or str(s) for s in screws)
        port = Port(None, p.point, (*rails, *screws), wires=p.alone)
        return f"{text} / {name}" if text else name, port

    def _carded(self, found: Grid, last: int, column: int, cards: list[int], left: bool) -> Grid:
        """Return *found* with the card's pins *cards*, in *column* under track *last*, as spans.

        The pins on tracks that follow each other are one span. The first
        span joins the card's part or span that ends on track *last*, when
        each line of it ends there: no line leaves it on the side away
        from the cable.

        A span with a PLC card's symbol among its glyphs is a card (`Prints`),
        whatever its other parts are. A part on a row whose symbol does not
        spread, such as a coil, joins no card and stays above it. The first
        glyph of any other span gives the symbol, which has to spread
        (`Spreads`).
        """

        def drawn(run: list[int]) -> str:
            names = [found.glyphs[i].symbol or BOX for i in run]
            return next((name for name in names if self._is_card(name)), names[0])

        runs: list[list[int]] = []
        for index in cards:
            glyph = found.glyphs[index]
            if runs and found.glyphs[runs[-1][-1]].track == glyph.track - 1:
                runs[-1].append(index)
            else:
                runs.append([index])
        above = found.cells.get((last, column))
        if runs and above is not None and above.glyph is not None:
            glyph = found.glyphs[above.glyph]
            away = "W" if left else "E"
            hung = {stub.glyph for stub in found.stubs}
            if (
                found.glyphs[runs[0][0]].track == last + 1
                and glyph.device == found.glyphs[runs[0][0]].device
                and glyph.device in self.blocks
                and not glyph.across
                and glyph.track + glyph.lines - 1 == last
                and above.glyph not in hung
                and all(away not in found.cells[at].sides for at in cells_of(glyph))
                and (self._can_spread(glyph.symbol) or not self._is_card(drawn(runs[0])))
            ):
                runs[0].insert(0, above.glyph)
        runs = [run for run in runs if len(run) > 1 and self._can_spread(drawn(run))]

        def span(run: list[int]) -> Glyph:
            symbol = drawn(run)
            n = sum(found.glyphs[i].lines for i in run)
            return replace(
                found.glyphs[run[0]],
                symbol=symbol,
                stubs=_ANY if self.carries is None else self.carries(symbol, n),
            )

        return self._merged(found, runs, span)

    # ── Plugs ──────────────────────────────────────────────────────────

    def _plugged(self, found: Grid) -> Grid:
        """Return *found* with the molded plugs that each pin of a part goes through (`Glyph.plugs`).

        A pin counts at the cell of its line, and a pin of a stub at the
        stub's pin. The count comes from the build (`BuiltDevice.plugs`).
        """
        plugs = {d.tag: d.plugs for d in self.built.devices if d.plugs}
        if not plugs:
            return found

        def count(port: Port | None) -> int:
            pin = None if port is None else port.pin
            if not isinstance(pin, PinId):
                return 0
            return plugs.get(pin.tag, {}).get(pin.pin, 0)

        held: dict[int, list[tuple[PlugPin, int, int]]] = {}
        for index, glyph in enumerate(found.glyphs):
            if (
                glyph.device not in plugs
                or glyph.parts
                or glyph.kind in NAME_KINDS
                or glyph.cable is not None
            ):
                # A core of a ZIPLink cable meets no molded connector.
                continue
            for line, at in enumerate(cells_of(glyph)):
                cell = found.cells[at]
                for name, port in (("in", cell.w), ("out", cell.e)):
                    if n := count(port):
                        held.setdefault(index, []).append((name, line, n))
        for stub in found.stubs:
            if found.glyphs[stub.glyph].parts:
                continue
            n = max((count(port) for port in stub.pins), default=0)
            if n:
                held.setdefault(stub.glyph, []).append((stub.name, 0, n))
        if not held:
            return found
        glyphs = tuple(
            replace(glyph, plugs=tuple(held[index])) if index in held else glyph
            for index, glyph in enumerate(found.glyphs)
        )
        return replace(found, glyphs=glyphs)

    def _noted(self, found: Grid) -> Grid:
        """Return *found* with a line for the spare leads of each device (`Glyph.notes`).

        A cordset draws no core (`drawn_cords`), so its spare leads print
        as a line such as "WH spare". A lead is spare when no wire of the
        build ends at it (`BuiltCord.spares`) and the device has no pin on
        it, or a pin that is spare too. The line has no tag of the cordset,
        because the molded connector says which sensor the lead is from. A
        core that has only a number, such as that of an extension into a
        strip box, prints as "cable core 2 spare". A bare "2 spare" would
        read as pin 2 of the sensor.
        The build reports any other pin
        that has no wire, so its lead is not listed. A lead with a `note=`
        prints in the line of its note instead, such as "WH cut", and so
        does the lead of a pigtail. The lines stand on the
        first glyph of the device, on the first sheet whose rows draw the
        device.
        """
        drawn = self.chains
        open_pins = set(self.built.spares)
        spares: dict[str, list[str]] = {}
        marked = {(note.tag, core) for note in self.built.notes for core in note.cores}
        for d in self.built.devices:
            if d.premade:
                # The device at the end of the chain prints the line.
                continue
            taken = {
                (c.type, c.core)
                for name, cords in d.cords.items()
                if PinId(d.tag, name) not in open_pins
                for c in cords.cords
            }
            for name, cords in d.cords.items():
                if PinId(d.tag, name) in drawn:
                    continue
                for cord in cords.cords:
                    free = [each for each in cord.spares if (cord.type, each) not in taken]
                    listed = spares.setdefault(d.tag, [])
                    listed += [
                        each for each in free if each not in listed and (d.tag, each) not in marked
                    ]
        notes: dict[str, list[str]] = {}
        for tag, listed in spares.items():
            if listed and self.draw_spares:
                cores = "cable cores " if len(listed) > 1 else "cable core "
                numbered = cores if all(each.isdecimal() for each in listed) else ""
                notes[tag] = [f"{numbered}{', '.join(listed)} spare"]
        cables = {cable.tag for cable in self.built.cables}  # a capsule prints their notes
        for note in self.built.notes:
            if note.tag not in cables:
                notes.setdefault(note.tag, []).append(note.printed)
        noted = {
            tag: tuple(lines)
            for tag, lines in notes.items()
            if self.first.get(tag) == self.sheet.number
        }
        held = sorted(
            (glyph.track, glyph.column, index)
            for index, glyph in enumerate(found.glyphs)
            if glyph.device in noted and glyph.cable is None and glyph.kind not in NAME_KINDS
        )
        glyphs = list(found.glyphs)
        for _, _, index in held:
            tag = glyphs[index].device
            if tag in noted:
                glyphs[index] = replace(glyphs[index], notes=noted.pop(tag))
        return replace(found, glyphs=tuple(glyphs))

    @staticmethod
    def _merged(found: Grid, runs: list[list[int]], make: Callable[[list[int]], Glyph]) -> Grid:
        """Return *found* with the glyphs of each run of *runs* as one span, which *make* returns.

        Each run lists glyphs, each on tracks below the one before. The
        span takes the place of the run's first glyph and has each line of
        each glyph of the run, with its pins and its part. A part of
        several lines stands in `Glyph.parts` once for each. A glyph that is
        a span already gives its parts. A track between two glyphs of the run
        is a line of the span with no pin and no part.
        """
        if not runs:
            return found
        # Each glyph of a span moves to the span, which takes the place of its first part. Any
        # other glyph keeps the lines of its cells (`None`).
        where: dict[int, tuple[int, int | None]] = {}
        glyphs: list[Glyph] = []
        cells = dict(found.cells)
        firsts = {run[0]: run for run in runs}
        joined = {index for run in runs for index in run[1:]}
        for index, glyph in enumerate(found.glyphs):
            if index in joined:
                continue
            run = firsts.get(index)
            if run is None:
                where[index] = (len(glyphs), None)
                glyphs.append(glyph)
                continue
            pins: list[tuple[str | None, str | None]] = []
            parts: list[str] = []
            for i in run:
                member = found.glyphs[i]
                for line in range(len(pins), member.track - glyph.track):
                    cells[glyph.track + line, glyph.column] = Cell("screw", "", len(glyphs), line)
                    pins.append((None, None))
                    parts.append("")
                where[i] = (len(glyphs), len(pins))
                pins += member.pins
                parts += member.parts or (member.part or "",) * member.lines
            made = make(run)
            glyphs.append(replace(made, lines=len(pins), pins=tuple(pins), parts=tuple(parts)))
        for at, cell in found.cells.items():
            if cell.glyph is not None:
                index, line = where[cell.glyph]
                moved = cell.line if line is None else line + (cell.line or 0)
                cells[at] = replace(cell, glyph=index, line=moved)
        stubs = tuple(replace(stub, glyph=where[stub.glyph][0]) for stub in found.stubs)
        moves = {index: to for index, (to, _) in where.items()}
        return replace(found, cells=cells, glyphs=renumbered(glyphs, moves), stubs=stubs)

    # ── Blocks ─────────────────────────────────────────────────────────

    def _power(
        self,
        block: BuiltPower,
        feeds: tuple[_At | None, ...],
        top: int,
        column: int,
        ret: _Ret | None,
        depth: int,
        shared: dict[_Shared, _At] | None = None,
    ) -> tuple[int, int]:
        """Compose *block* from track *top* down.

        Return its first track and the first track below it.

        The first track is further down than *top* when a line of the block
        comes from the left of a header that has cells on *top* (`_clear`).

        Each line of the block starts in one of five ways. It goes on from
        a line of *feeds* on its point. It taps a rail that the block
        before it shares. It starts at a name over a lane: a rail, a point
        or the output of a supply. It runs from the cell that already
        draws its pin, or at a name of the pin when no line can run from
        that cell. Or it starts at a part that the block draws on its first
        tracks.
        """
        self.item = id(block)
        inherited: dict[NodeId | None, _At] = {
            at.point: at for at in feeds if at is not None and at.point is not None
        }
        # What starts each line: a line that is there already, a name to put, or a part to draw.
        lines: list[_At | tuple[object, _Ref | _Pin, NodeId | None] | None] = []
        parts: list[tuple[int, Box]] = []
        # The lines that run from a cell of the page: the index of each, its pin and the cell.
        tapped: list[tuple[int, BuiltPinAt, _Where]] = []
        after = column
        sources = [each for source in block.sources for each in self._outputs(source, block)]
        for k, source in enumerate(sources):
            found = box(source, self.rails)
            named = isinstance(source, BuiltRailRef | BuiltPointRef) or (
                isinstance(source, BuiltPartRef | BuiltBankRef)
                and self._supply(source, block) is not None
            )
            if named:
                assert isinstance(source, _Ref)
                first = len(lines)
                for j, point in enumerate(found.outs):
                    if (on := self._on(source, point, inherited, block, first + j)) is not None:
                        lines.append(on)
                    elif shared and _key(source, point) in shared:
                        lines.append(shared[_key(source, point)])
                    else:
                        lines.append((k, source, point))
                        self._set_apart(source, point)
                continue
            for place in found.boxes if found.kind == "group" else (found,):
                ons = [
                    self._on(place.item, point, inherited, block, len(lines) + j)
                    for j, point in enumerate(place.outs)
                ]
                if ons and all(on is not None for on in ons):
                    # The line on the point goes on for the block.
                    lines += ons
                    continue
                taps = self._taps(place, block)
                if taps is not None:
                    for pin, where in taps:
                        if where == "name":
                            lines.append(((k, pin.pin), _Pin(pin.pin), pin.point))
                        elif where == "wait":
                            # This walk does not know the cell yet. The next walk does.
                            at = _At(pin.point, top, column, None, True, frozenset({pin.pin}))
                            lines.append(at)
                        else:
                            tapped.append((len(lines), pin, where))
                            lines.append(None)
                            after = max(after, self._symbol_column(where[1] + 1))
                    continue
                parts.append((len(lines), place))
                lines += [None] * max(self._height(place), place.lines)
        fresh = [i for i, line in enumerate(lines) if isinstance(line, tuple)]
        top = self._clear(
            top,
            [where[1] for *_, where in tapped] + [at.left for at in lines if isinstance(at, _At)],
        )
        for i, pin, where in tapped:
            joined = self.joined.get(pin.pin, _Touched())
            at = self._tap(pin, where, top, id(block))
            lines[i] = replace(at, pins=at.pins | joined.pins, names=joined.names)
        head = top
        # The line of a block that belongs to the block above starts at a name on its own track.
        close = id(block) in self.close and block.ret is None
        if (fresh and not close) or block.ret is not None:
            self.kinds[top] = "head"
            top += 1
        elif close:
            self.kinds[top] = "close"
        elif shared:
            self.kinds[top] = "block"
        base = self._lanes(column) if depth else 0
        ats: list[_At | None] = []
        given: frozenset[NodeId] = frozenset()
        for i, line in enumerate(lines):
            if not isinstance(line, tuple):
                ats.append(line)
                continue
            k, source, point = line
            lane = base + fresh.index(i)
            if not _again(lines[i - 1] if i else None, k):
                # A name of several points is one glyph across the lanes of its rails.
                run: list[NodeId | None] = []
                for each in lines[i:]:
                    if not isinstance(each, tuple) or each[0] != k:
                        break
                    run.append(each[2])
                shown = (id(block), k) not in self.bare
                given = self._name(source, head, lane, tuple(run), block.body, True, shown)
                self.started[id(block), k] = (source, given)
            bank = BankId(source.device, source.part) if isinstance(source, BuiltBankRef) else None
            name = (id(block), k)
            ink = (_Ink(partial(self.left.add, name)),)
            at = _At(point, head, lane, lane, True, given, bank, _names(source), name=name, ink=ink)
            ats.append(at)
            if shared is not None and not close:
                shared[_key(source, point)] = at
        if depth and fresh:
            column = self._symbol_column(base + len(fresh))
        column = max(column, after)
        tall = 0
        if parts:
            g = self._symbol_column(column)
            column = g + 1
            for first, place in parts:
                outs, right = self._box(
                    place, tuple([None] * place.lines), top + first, g, "source"
                )
                tall = first + max(self._height(place), place.lines)
                ats[first : first + len(outs)] = outs
                column = max(column, right)
        if block.ret is not None:
            text, given = self._ret_name(block.ret, block.body)
            bar = self._bar(block.ret)
            output = self._output(block.ret)
            strip = self._strip(block.ret)
            on = _names(block.ret)
            ret = _Ret(self._point_of(block.ret), head, depth, given, bar, strip, output, on)
            self.rets.append((ret, text))
        return head, self._under(block.body, ats, top, tall, column, ret, depth, None)

    def _clear(self, top: int, columns: Sequence[Column]) -> int:
        """Return the first track from *top* down where a line from each of *columns* runs through no header.

        A header of several tracks stands beside the first items of the
        rows in it. A line that the header does not feed, such as one from
        a pin further left, can reach no item on those tracks.
        """
        for right, below in self.headers:
            if any(before(column, right) for column in columns):
                top = max(top, below)
        return top

    def _taps(
        self, place: Box, block: BuiltPower
    ) -> list[tuple[BuiltPinAt, _Where | Literal["name", "wait"]]] | None:
        """Return the pin that each line of *place* leaves, with where the page draws it.

        *place* is a part that starts *block*. The value is None when
        the page draws one of those pins nowhere else. The block draws the
        part then.
        """
        ref = place.item
        if place.kind != "part" or not isinstance(ref, BuiltPartRef) or not all(ref.pins):
            return None
        found: list[tuple[BuiltPinAt, _Where | Literal["name", "wait"]]] = []
        for pin in (line[-1] for line in ref.pins):
            where = self._drawn(pin.pin, id(block))
            if where == "draw":
                return None
            found.append((pin, "name" if where == "end" else where))
        return found or None

    def _drawn(self, pin: NodeId, to: int = 0) -> _Where | Literal["name", "wait", "end", "draw"]:
        """Return where the page draws *pin*, for a line that starts at it.

        The value is the cell to run the line from, or one of four words.
        "name" says that the line starts at a name of the pin. "wait" says
        that a header draws the pin and this walk does not know its cell
        yet. "end" says that a load, a sense or a feed draws the pin, and no
        row. Nothing stands right of the column where the rows end, so no
        line can run from that cell. "draw" says that no cell draws the
        pin, so the line draws it.

        A pin that a header draws is drawn there, whichever row the walk
        reaches first. Any other pin is drawn by the topmost line that
        starts at it. *to* is the `id()` of the item that the line runs to.
        The line starts at a name when a tap to that item has no free way
        (`wrong`), and at a terminal that a contact of an odd return draws.
        """
        home = self._home(pin)
        owner = self.claims.owner.get(pin) if isinstance(pin, StripEnd) and not home else None
        contact = owner is not None and owner.role == "contact"
        if (home, pin) in self.names or (to, pin) in self.names or contact:
            return "name"
        cell = self._find(pin, home)
        if cell is None and (home, pin) in self.headed:
            self.asked.add((home, pin))
            return self.known.get((home, pin), "wait")
        return cell or ("end" if pin in self.ending and not home else "draw")

    def _home(self, pin: NodeId) -> int:
        """Return the block whose rail the row being composed leaves to *pin*, or 0 (`Screws.homes`)."""
        return self.homes.get((self.item, self.screws.one(pin)), 0)

    def _find(self, pin: NodeId, home: int = 0) -> _Where | None:
        """Return the topmost symbol of *pin*, or the name that stands for it, or None.

        With *home*, only the rows of that block count.
        """
        found = self.pen.find(pin, among=lambda at: not home or self.home_of.get(at) == home)
        return found or self.titled.get((home, pin))

    def _cell_of(self, pin: NodeId) -> bool:
        """Say whether the page draws *pin* already: a cell put so far, a name, or an end."""
        return (0, pin) in self.names or pin in self.ending or self.pen.find(pin) is not None

    def _ended(self, pin: NodeId) -> bool:
        """Say whether a block that starts at *pin* starts at a name, as when only a feed draws the pin."""
        return self._drawn(pin) in ("name", "end")

    def _landed(self, pin: NodeId, at: _At) -> bool:
        """Say whether a load, a sense or a feed draws the wire that the line at *at* would draw into *pin*.

        A row that goes on from such a terminal starts at its symbol, with
        no line on the left. On a jumper bar each row starts at the rail,
        so the value is False there. It is False too when *at* leaves a
        name of the terminal.
        """
        return pin in self.landings and pin not in self.screws.bar_of and pin not in at.pins

    def _tap(self, pin: BuiltPinAt, cell: _Where, to: int, item: int, at: _At | None = None) -> _At:
        """Return a line from the cell that draws *pin*, in a lane of its own.

        *to* is the first track that the line feeds, *item* the `id()` of
        what it runs to, and *at* the line that it takes the place of.
        """
        track, column, side = cell
        lane = self.pen.lane(track, column, side, up=to < track)
        tap = (item, pin.pin)
        found = _At(pin.point, track, lane, lane, True, frozenset({pin.pin}), tap=tap)
        old = at if at is not None and _same(at.point, pin.point) else None
        beside = any(before(column, right) and to < below for right, below in self.headers)
        row = self.item

        def draw() -> None:
            self.pen.along(track, column, lane, pin.point, found.pins, tap)
            self.instead[tap] = old
            if beside:
                self.low.add((row, tap))

        return replace(found, ink=(_Ink(draw),))

    def _from(
        self, pin: BuiltPinAt, at: _At | None, track: int, column: int, item: int
    ) -> _At | None:
        """Return a line that starts at *pin*, which a line into *item* on *track* has to leave.

        It says how such a line starts for a header, a branch, an end and a
        line along a jumper bar. `_taps` says it for a block. The line runs
        from the cell that draws the pin (`_tap`). When it can't, it starts
        at a name of the pin, in the first symbol column from *column* on.
        When no row draws the pin, the line draws it there. A terminal that
        a load, a sense or a feed draws then stands in the row too. *at* is
        the line that comes to the item. It feeds such a name when the build
        joins the two (`_meets`), and `_start` says what feeds such a symbol.
        """
        cell = self._drawn(pin.pin, item)
        if cell == "wait":
            # This walk does not know the cell yet. The next walk does.
            return None
        if isinstance(cell, tuple):
            return self._tap(pin, cell, track, item, at)
        if cell == "name" or not isinstance(pin.pin, StripEnd):
            fed = self._drop(at, track) if at is not None and self._meets(at, pin) else None
            return self._at_name(pin, track, column, fed)
        fed = self._start(pin, at, track, item)
        if fed is None or pin.pin in fed.pins:
            return fed or self._at_name(pin, track, column, None)
        g = self._symbol_column(self._right(column, [fed]))
        self._screw(pin.pin, pin.point, track, g, None if self._landed(pin.pin, fed) else fed)
        return _At(pin.point, track, g, pins=frozenset({pin.pin}))

    def _start(self, pin: BuiltPinAt, at: _At | None, track: int, item: int) -> _At | None:
        """Return the line on *track* that comes to terminal *pin*, or None.

        That is *at*, when the build joins the two (`_meets`). Otherwise the line runs from a
        terminal on the jumper bar of *pin* that a row above draws. The end of a feed does not
        count, because no line can leave it. When the value is None, a name of *pin*, such as
        "TB-4 / P", stands in place of the symbol (`_at_name`).
        """
        bar = self.screws.on_bar.get(self.screws.one(pin.pin), ())
        fed = at if at is not None and self._meets(at, pin) else None
        for beside in sorted(bar, key=self.screws.place):
            if fed is None and (cell := self._find(beside)) is not None:
                fed = self._tap(BuiltPinAt(beside, pin.point), cell, track, item)
        return self._drop(fed, track)

    def _at_name(self, pin: BuiltPinAt, track: int, column: int, fed: _At | None) -> _At:
        """Return a line that starts at a name of *pin* on *track*, and that *fed* runs to.

        When no line runs to the name, it gives the rail too.
        """
        g = self._symbol_column(column)
        k, home = len(self.inked), self._home(pin.pin)
        self.inked.append(None)

        def draw() -> None:
            self.inked[k] = len(self.glyphs)
            text = self.screws.text(pin.pin) or str(pin.pin)
            names: tuple[NodeId, ...] = (pin.pin,)
            if fed is None and pin.point is not None:
                text = f"{text} / {self._number(pin.point)}"
                names = (*self.rail_ids.get(pin.point, ()), pin.pin)
                self.started[0, k] = (None, frozenset(names))
                self.left.add((0, k))
                for each in (0, home):
                    self.titled.setdefault((each, pin.pin), (track, g, "E"))
            self._put_name(track, g, "rail", text, pin.point, names)
            if fed is not None:
                self._join(fed, track, g)

        return _At(pin.point, track, g, pins=frozenset({pin.pin}), ink=(_Ink(draw),))

    def _right(self, column: int, ats: Iterable[_At | None]) -> int:
        """Return the first column from *column* on that stands right of the start of each of *ats*."""
        for at in ats:
            if at is not None:
                start = at.column
                after = start + 1 if isinstance(start, int) else self._symbol_column(start[0] + 1)
                column = max(column, after)
        return column

    # ── Rows ───────────────────────────────────────────────────────────

    def _item(
        self,
        item: _Body,
        feeds: tuple[_At | None, ...],
        top: int,
        column: int,
        ret: _Ret | None,
        depth: int,
        taken: int = 0,
    ) -> tuple[int, int]:
        """Compose one item of a body from track *top* down.

        Return its first track and the first track below it.
        *taken* counts the tracks from *top* that the header outside the
        item takes, when the item stands beside that header.
        """
        self.item = id(item)
        match item:
            case BuiltPower():
                return self._power(item, feeds, top, column, ret, depth + 1)
            case BuiltRow():
                found = header(item.items, self.rails)
                if not found.boxes and found.after:
                    # The lines pass through sensors and land on nothing. The wire of an end can
                    # start at a terminal, which stands before the loop.
                    self.kinds.setdefault(top, "row")
                    ats = list(feeds)
                    if len(item.body) == 1 and isinstance(end := item.body[0], BuiltEnd):
                        ats, column = self._enter(box(end.item, self.rails), feeds, top, column)
                    outs, column = self._windows(found.after, ats, top, column)
                    return top, self._under(
                        item.body, outs, top, len(feeds), column, ret, depth, item
                    )
                if not found.boxes:
                    # The build left nothing in the header, so each line goes on to the body. The
                    # body stands where a body of the header outside would, below its tracks.
                    below = self._under(
                        item.body, list(feeds), top, taken, column, ret, depth, item
                    )
                    return top, below
                found = branched(found, self.screws, self._begun, self.claims)
                top, start = self._lower(item, top), column
                ats, column = self._enter(found, feeds, top, column)
                column = self._beside(item, found, column) + self.shifts.get(id(item), 0)
                first = len(self.glyphs)
                lines = max((b.lines for b in found.boxes if b.kind != "parallel"), default=0)
                self.ahead = range(top, top + lines)
                outs, column = self._box(found, tuple(ats), top, column, "part")
                self.ahead = range(0)
                head = self._first(found)
                if head is not None:
                    key = (head.device, head.part, top)
                    drawn = ((g.device, g.part, g.track) for g in self.glyphs[first:])
                    index = next((i for i, each in enumerate(drawn, first) if each == key), None)
                    if index is not None:
                        self.heads[index] = (id(item), start)
                # When other items draw each terminal of the header, only a name takes a track.
                if not self._gone(found) or any(
                    out is not None and out is not at and isinstance(out.column, int)
                    for out, at in zip(outs, ats, strict=False)
                ):
                    tall = max(self._height(found), found.lines)
                    self.kinds.setdefault(top, "row")
                else:
                    tall = 0
                return top, self._under(item.body, outs, top, tall, column, ret, depth, item)
            case BuiltEnd():
                found = box(item.item, self.rails)
                top = self._lower(item, top)
                self.kinds.setdefault(top, "row")
                ats, column = self._enter(found, feeds, top, column)
                self.cursor = max(self.cursor, column)
                places = item.item.places if isinstance(item.item, BuiltLines) else (item.item,)
                outlets = self._led(item)
                taken = 0
                for place in places:
                    n = max(len(place.pins), 1)
                    if not self._away(place):
                        self.pending.append(
                            _Ending(
                                place,
                                tuple(ats[taken : taken + n]),
                                top + taken,
                                ret,
                                item.kind == "load",
                                outlets,
                            )
                        )
                    taken += n
                return top, top + max(found.lines, *(line + 1 for line in outlets), 0)

    def _led(self, item: BuiltEnd) -> dict[int, Outlet]:
        """Return each output that the symbol of load *item* draws, by the line of the symbol.

        Each output leaves the first line that has no `Return` pin and no
        other output on that side. The outputs that are left over take lines
        under the pins of the load. A sheet draws the outputs of a device once.
        """
        ref = item.item
        found = self.outlets.of(self.sheet.number, ref)
        if not found or not isinstance(ref, BuiltPartRef) or ref.device in self.led:
            return {}
        self.led.add(ref.device)
        held = {i for i, line in enumerate(ref.pins) if len(line) > 1}
        free = (i for i in count() if i not in held)
        return dict(zip(free, found, strict=False))

    def _lower(self, item: BuiltRow | BuiltEnd, top: int) -> int:
        """Return the first track from *top* down where no tap to *item* runs through a header beside it."""
        cells = [self._drawn(pin, to) for row, (to, pin) in self.lowered if row == id(item)]
        return self._clear(top, [cell[1] for cell in cells if isinstance(cell, tuple)])

    def _enter(
        self,
        found: Box,
        ats: Sequence[_At | None],
        top: int,
        column: int,
    ) -> tuple[list[_At | None], int]:
        """Bring a line to each line of *found*, from *ats*. Return them, and the first column that *found* may stand in.

        Line i goes to track *top* + i, and only to a pin that the build has
        on its point. A line that the build starts at a terminal or a core
        starts there (`_starts_at`, `_from`).

        No line runs to a pin of a block device whose wire a row above
        draws (`_drawn_above`). A line to a terminal that another item draws
        stays where it is, because the item only goes on from there
        (`_past`).
        """
        fed: list[_At | None] = []
        for i in range(found.lines):
            at = ats[i] if i < len(ats) else None
            entry = _entry(found, i)
            if at is None or (entry is not None and self._away(entry[0])):
                fed.append(at)
                continue
            if at.point not in _enters(found, i) or (
                entry is not None and self._drawn_above(*entry, top + i)
            ):
                fed.append(None)
                continue
            if self._splits(found, i, at):
                # Each branch starts at its own terminal. The line splits in the lane that it has,
                # or in the one that `_parallel` gives it.
                fed.append(at if at.open else self._drop(at, top + i))
                continue
            screw = self._starts_at(found, at)
            if screw is not None:
                to = next((id(ref) for ref in self._entered(found)), id(found.item))
                at = self._from(BuiltPinAt(screw, at.point), at, top + i, column, to)
                column = self._right(column, [at] if at is not None and at.tap else [])
            elif entry is not None and self.screws.terminal(entry[1][0].pin):
                pin = entry[1][0]
                at = self._start(pin, at, top + i, id(entry[0]))
                if at is None:
                    at = self._at_name(pin, top + i, column, None)
                    self.replaced.add(id(entry[0]))
                    self._use(at)
            fed.append(self._drop(at, top + i))
        return fed, self._right(column, fed)

    def _begun(self, pin: BuiltPinAt) -> set[NodeId]:
        """Return where the wires into *pin* start."""
        return self._fars([pin], pin.point)

    def _splits(self, found: Box, line: int, at: _At) -> bool:
        """Say whether line *line*, which comes from *at*, splits before the terminals of the `Or` *found*.

        That is so when the branches start at terminals of a jumper bar, and
        not all at one (`ferrule.grid.branches`). It is also so when the
        topmost branch starts or goes on from a terminal that the line does
        not leave, because that branch has a line of its own. What the line
        comes from makes no difference.
        """
        while found.kind == "series" and found.boxes:
            found = found.boxes[0]
        if found.kind != "parallel":
            return False
        if len(starts(found, line, self.screws, self._begun)) > 1:
            return True
        begin: list[NodeId | None] = []
        for k in (k for k in found.stack if line < found.boxes[k].lines):
            each = found.boxes[k]
            entry = _entry(each, branch_line(found, k, line))
            if entry is not None and self._away(entry[0]):
                pin = entry[1][0].pin
                begin.append(None if pin in at.pins else pin)
            else:
                begin.append(self._starts_at(each, at))
        return bool(begin) and begin[0] is not None and any(each != begin[0] for each in begin)

    def _past(
        self, line: tuple[BuiltPinAt, ...], at: _At | None, track: int, column: int, ref: BuiltRef
    ) -> _At | None:
        """Return the line that goes on from *line* of *ref*, a terminal that another item draws.

        That is *at*, the line that comes to it, when *at* leaves the
        terminal already, and at a bank that no wire ends at, because no
        cell draws that. Any other line starts at the terminal.
        """
        if at is not None and (line[0].pin in at.pins or self.screws.bare(line[0].pin)):
            return at
        return self._from(line[0], at, track, column, id(ref))

    def _entered(self, found: Box) -> list[BuiltRef]:
        """Return each part that a line from the left enters *found* at, and that the row draws."""
        while found.kind == "series" and found.boxes:
            found = found.boxes[0]
        refs = (
            [ref for each in found.boxes for ref in self._entered(each)]
            if found.boxes
            else _parts(found.item)
            if found.item is not None
            else []
        )
        return [ref for ref in refs if not self._away(ref)]

    def _first(self, found: Box) -> BuiltRef | None:
        """Return the first part of *found* that the row draws, or None when a name or a split is first."""
        while found.kind == "series" and found.boxes:
            boxes = [each for each in found.boxes if not self._gone(each)]
            if not boxes:
                return None
            found = boxes[0]
        if found.kind == "part" and isinstance(found.item, BuiltPartRef | BuiltBankRef):
            return None if self._away(found.item) else found.item
        return None

    def _gone(self, found: Box) -> bool:
        """Say whether other items draw each terminal of *found*, so that the row draws nothing of it."""
        if found.boxes:
            return found.kind != "parallel" and all(map(self._gone, found.boxes))
        return self._away(found.item)

    def _starts_at(self, found: Box, feed: _At) -> StripEnd | None:
        """Return the terminal or core that the line from *feed* into *found* starts at, or None.

        It is the far end of the wire that the row draws to each pin of
        the first item of *found* on the line's point. Only a pin that a
        line enters a part at counts. The pin that the line leaves the
        part at can be on the same point, when a load has one point on
        both sides, and its wire belongs to the return. The value is None
        when those wires do not all start at one terminal or core, or when
        *feed* leaves it. It is also None when a name on *feed* leads
        to the terminal, because a second line from the terminal could run
        through a part. A `straight` line runs through none yet, so it
        still starts at the terminal.
        """
        entered = self._entered(found)
        first = [line[0] for ref in entered for line in ref.pins if line]
        own = {pin.pin for ref in entered for pin in pins(ref)}
        fars = self._fars(first, feed.point) - own
        if len(fars) != 1 or not feed.pins.isdisjoint(fars):
            return None
        screw = fars.pop()
        if not self.screws.terminal(screw):
            return None
        return None if not feed.straight and self._route(screw, feed.names) else screw

    def _fars(self, found: Sequence[BuiltPinAt], point: NodeId | None) -> set[NodeId]:
        """Return the other end of the wire that a row draws to each pin of *found* on *point*.

        The wire of a pin on a pre-made cable can end at a terminal of the
        cable, such as ZL1:X1 for PLC1:X1.
        """
        ends: set[NodeId] = set()
        for pin in found:
            if not _same(pin.point, point):
                continue
            far = self.screws.far(pin.wire, pin.pin)
            cords = self.cords.get(pin.pin)
            if far is None and cords is not None:
                far = self.screws.far(pin.wire, cords.lands)
            if far is not None:
                ends.add(far)
        return ends

    def _draws(self, at: _At, found: Sequence[BuiltPinAt]) -> bool:
        """Say whether the page can draw the wire to each pin of *found* on the line at *at*.

        A line on the point of a wire can stand past the screw that the
        build starts the wire at. Under `wire(TB[1])`, the line leaves
        TB:1, and the wire of a block from the rail starts before TB:1.
        The line draws a wire that starts at one of these:

        - an end that the line touches (`_At.pins`)
        - an end that the names on the line lead to (`_route`)
        - a terminal or a core that a wire or a jumper bar joins to the line
          (`_meets`), because `_from` starts the line there
        """
        return all(
            far in at.pins
            or self._route(far, at.names)
            or (self.screws.terminal(far) and self._meets(at, BuiltPinAt(far, at.point)))
            for far in self._fars(found, at.point)
        )

    def _meets(self, at: _At, pin: BuiltPinAt) -> bool:
        """Say whether a wire or a jumper bar of the build joins the line at *at* to *pin* (`Screws.near`).

        The name of a block can give no screw, such as "TB / P" or "PS1 / P". It then
        stands for the bank that the block starts at, or for each screw of the strip or
        the device on the point.
        """
        on: Set[NodeId] = at.pins
        source, given = self.started[at.name] if at.name else (None, at.pins)
        if isinstance(source, BuiltBankRef):
            on = on | {BankId(source.device, source.part)}
        elif isinstance(source, BuiltPartRef) and not any(map(tag_of, given)):
            on = on | self.screws.on(source.device, at.point)
        return _same(at.point, pin.point) and any(
            place in on or self._route(place, at.names) for place in self.screws.near(pin.pin)
        )

    def _cross(self, at: _At, pin: BuiltPinAt) -> None:
        """Note the far end of the wire to *pin*, when the line at *at* draws it and does not touch that end."""
        self.crossed |= {(far, at.names) for far in self._fars([pin], at.point) - at.pins}

    def _port(self, pin: NodeId, point: NodeId | None, wire: WireId | None) -> Port:
        """Return the port of *pin* that draws the end of *wire*, and of each wire that meets it there."""
        others = self.meet.get(wire, ()) if wire is not None else ()
        return Port(pin, point, wire=wire, wires=others)

    def _screw(
        self,
        pin: StripEnd,
        point: NodeId | None,
        track: int,
        column: int,
        at: _At | None,
        wire: WireId | None = None,
        number: str | None = None,
    ) -> None:
        """Put terminal or core *pin*, which no row names, and join the line at *at* to it.

        A full bank is such a screw too, and its text is the bank as the
        wire list writes it, "TB:P". The port of the
        screw draws the end of *wire*, and its cell prints *number*.
        """
        tag = pin.tag
        index = len(self.glyphs)
        port = self._port(pin, point, wire)
        self.pen.put(track, column, Cell("screw", "", index, 0, port, number=number))
        self.home_of[track, column] = self._home(pin)
        self.glyphs.append(
            Glyph(
                "derived",
                "core" if tag in self.cables else "terminal",
                track,
                column,
                1,
                self.screws.text(pin) or str(pin),
                pins=((_pin_name(pin), None),),
                device=tag,
                part=self.screws.part(pin),
            )
        )
        if at is not None:
            self._use(at)
            self.pen.along(track, at.column, column, point, at.pins, at.tap)

    def _under(
        self,
        body: tuple[_Body, ...],
        outs: list[_At | None],
        top: int,
        tall: int,
        column: int,
        ret: _Ret | None,
        depth: int,
        row: BuiltRow | None,
    ) -> int:
        """Compose the body of a block or a row whose lines are at *outs*, and return the first track below it.

        The header of a row, or the parts that start a block, take *tall*
        tracks from *top*. The first item goes on those tracks unless it
        is a block. Each later item goes below, and its lines drop from a
        lane right of the header. A row whose name starts a line somewhere
        else ends at arrows (`_goes_on`). The arrow of a row of one line with no body
        stands on the row's line. Any other row has a track under it for
        each arrow.
        """
        # A load, a sense, a feed or a block that draws nothing takes no track (`_quiet`).
        items: list[_Body | _Arrows] = [each for each in body if id(each) not in self.quiet]
        if row is not None:
            named = tuple(name for name in row.points if self._goes_on(name, row))
            if named:
                items.append(_Arrows(named))
        first = items[0] if items else None
        below = top + tall
        self.headers.append((column, below))
        inline = (
            first is not None
            and not isinstance(first, BuiltPower)
            and not (isinstance(first, _Arrows) and first.lines > 1)
            and all(at is None or at.straight or at.track == top + i for i, at in enumerate(outs))
            and (isinstance(first, _Arrows) or self._lower(first, top) == top)
        )
        if len(items) > 1 or (items and not inline):
            base = self._lanes(column)
            n = len(outs)
            # A line takes a lane right of the header when it leaves the header, or when it has
            # no lane yet. A line from further up drops in the lane that it has, because a line
            # from its cell to another lane would run through the rows between.
            moved = [
                at is not None
                and not at.straight
                and (at.lane is None or top <= at.track < top + tall)
                for at in outs
            ]
            # Line 1 drops in the rightmost lane, so that the lines nest.
            outs = [
                replace(at, lane=base + n - 1 - i) if at is not None and moved[i] else at
                for i, at in enumerate(outs)
            ]
            if any(moved):
                column = self._symbol_column(base + n)
        self.cursor = max(self.cursor, column)
        feeds = tuple(outs)
        self.headers[-1] = (column, below)
        outer = self.bank_lines
        self.bank_lines = outer | {
            bank: at for at in feeds if at is not None for bank in self._banks(at)
        }
        for j, item in enumerate(items):
            at = top if inline and tall and j == 0 else self._free(item, below, column)
            if isinstance(item, _Arrows):
                self.kinds.setdefault(at, "row")
                track = at
                for name in item.names:
                    points = name.points or (None,)
                    ats = tuple(
                        self._drop(
                            next((f for f in feeds if f and _same(f.point, p)), None), track + i
                        )
                        for i, p in enumerate(points)
                    )
                    self.pending.append(_Going(name, ats, track))
                    track += len(points)
                end = track
            else:
                self.level += 1
                taken = tall if inline and j == 0 else 0
                began = self._drawn_yet()
                at, end = self._item(item, feeds, at, column, ret, depth, taken)
                self.level -= 1
                self._range(item, at, end, self.level + 1, began)
            below = max(below, end)
        self.bank_lines = outer
        self.headers.pop()
        return below

    def _free(self, item: _Body | _Arrows | Box, at: int, column: int) -> int:
        """Return the first track from *at* down where *item* can start, with its first symbol in *column* or further right.

        Beside the lines of a part, a column holds one symbol. The rule is
        the same for every symbol: a terminal, a core and a name count as
        a switch does. So *item* never starts at the second or a later line
        of a part when another symbol stands beside that part, over the place
        of *item*. When *item* has several lines itself, no two rows of
        one column start beside them either.
        """
        lines = self._lines_of(item)
        # The tracks and the column of each symbol. One that waits for its column stands at the end.
        found: list[tuple[range, float]] = [(self.ahead, inf)]
        found += [
            (range(g.track, g.track + g.lines), g.column) for g in self.glyphs if not g.across
        ]
        for end in self.pending:
            n = len(end.item.pins) if isinstance(end, _Ending) else len(end.ats)
            found.append((range(end.track, end.track + max(n, 1)), inf))
        while True:
            past = [
                part.stop
                for part, _ in found
                if at in part[1:]
                and any(
                    each != part and part.start < each.stop and each.start < at and where >= column
                    for each, where in found
                )
            ]
            # A line of a group of terminals is no row of its own, so it has no kind.
            past += [
                under.start
                for under, where in found
                if at < under.start < at + lines
                and under.start in self.kinds
                and any(
                    over.start < under.start and at < over.stop and beside == where
                    for over, beside in found
                )
            ]
            if not past:
                return at
            at = max(past)

    def _lines_of(self, item: _Body | _Arrows | Box) -> int:
        """Return the number of lines that *item* draws from its first track down."""
        match item:
            case _Arrows() | Box():
                return item.lines
            case BuiltEnd():
                return box(item.item, self.rails).lines
            case BuiltRow() if (found := header(item.items, self.rails)).boxes:
                return found.lines
            case BuiltPower() | BuiltRow():
                return self._lines_of(item.body[0]) if item.body else 1

    def _goes_on(self, name: BuiltPointRef, row: BuiltRow) -> bool:
        """Say whether *row* ends at *name*, because its line goes on somewhere else.

        A row with no body always does, because only the name ends its line.
        A row with a body does when a block outside it
        starts from the name, and when the `ret=` of any block names it. It
        also does when a block or a header inside it starts at the name and
        not at the row's line. A `power(X)` under a `wire(LS2)` in the row
        `X` starts there.
        """
        if name.name is None:
            return False
        if not row.body or name in self.ended or name in self.returned:
            return True
        inside = sum(found == name for item in row.body for found in _started(item))
        if self.starts.get(name, 0) > inside:
            return True
        self.unended.add(name)
        return False

    def _set_apart(self, source: _Ref, point: NodeId | None) -> None:
        """Note the `as` name of *source*, where a line on *point* starts at the name and not at the line of its row.

        A name on no point starts no line.
        """
        if isinstance(source, BuiltPointRef) and source.name is not None and point is not None:
            self.apart.add(source)

    # ── Boxes ──────────────────────────────────────────────────────────

    def _height(self, found: Box) -> int:
        """Return the number of tracks that *found* takes, once the walk composed each `Or` in it."""
        match found.kind:
            case "parallel":
                return self.heights[id(found)]
            case "series":
                return max((self._height(b) for b in found.boxes), default=1)
            case _:
                return found.lines

    def _box(
        self,
        found: Box,
        ats: tuple[_At | None, ...],
        top: int,
        column: int,
        kind: GlyphKind,
    ) -> tuple[list[_At | None], int]:
        """Compose *found* from (*top*, *column*), fed by *ats*.

        Return where each line leaves the box, and the first free column
        right of it.
        """
        outs: list[_At | None]
        match found.kind:
            case "part":
                assert isinstance(found.item, BuiltPartRef | BuiltBankRef)
                if self._away(found.item):
                    outs = [
                        self._past(line, ats[i], top + i, column, found.item)
                        for i, line in enumerate(found.item.pins)
                    ]
                    return outs, self._right(column, outs)
                g = self._symbol_column(column)
                lines = [(top + i, line) for i, line in enumerate(found.item.pins)]
                keep = self.depth.get(found.item.device, 0)
                ats, g, chained = self._into(lines, ats, g, kind, keep)
                outs = self._part(found.item, ats, top, g, kind, chained)
                return self._onto(lines, outs, g)
            case "group":
                g = self._symbol_column(column)
                refs: list[BuiltPartRef | BuiltBankRef] = []
                for place in found.boxes:
                    assert isinstance(place.item, BuiltPartRef | BuiltBankRef)
                    refs.append(place.item)
                if self._gone(found):
                    outs = [
                        self._past(ref.pins[0], ats[i], top + i, column, ref)
                        for i, ref in enumerate(refs)
                    ]
                    return outs, self._right(column, outs)
                lines = [(top + i, ref.pins[0] if ref.pins else ()) for i, ref in enumerate(refs)]
                keep = max((self.depth.get(ref.device, 0) for ref in refs), default=0)
                ats, g, chained = self._into(lines, ats, g, kind, keep)
                outs = []
                for i, ref in enumerate(refs):
                    if self._away(ref):
                        at = self._past(ref.pins[0], ats[i], top + i, g, ref)
                        outs.append(self._drop(at, top + i))
                        continue
                    lined = frozenset({0}) if i in chained else frozenset()
                    outs += self._part(ref, ats[i : i + 1], top + i, g, kind, lined)[:1]
                return self._onto(lines, outs, g)
            case "name":
                g = self._symbol_column(column)
                assert isinstance(found.item, BuiltRailRef | BuiltPointRef)
                given = self._name(found.item, top, g, tuple(found.outs), ())
                outs = []
                names = _names(found.item)
                for i, point in enumerate(found.outs):
                    at = ats[i] if i < len(ats) else None
                    if point is None:
                        outs.append(None)
                    elif at is not None and _same(at.point, point):
                        # The line goes on through the name.
                        self._join(at, top + i, g)
                        pins_ = at.pins | given
                        outs.append(_At(point, top + i, g, pins=pins_, names=at.names | names))
                        self.shown |= {name for name in names if self._ends_at(name, at)}
                    else:
                        self._set_apart(found.item, point)
                        outs.append(_At(point, top + i, g, pins=given, names=names))
                return outs, g + 1
            case "series":
                outs = list(ats)
                for k, each in enumerate(found.boxes):
                    fed = tuple(outs[i] if i < len(outs) else None for i in range(each.lines))
                    if k:
                        fed, column = self._enter(each, fed, top, column)
                    if each.before:
                        fed, column = self._windows(each.before, fed, top, column)
                    outs, column = self._box(each, tuple(fed), top, column, kind)
                if found.after:
                    outs, column = self._windows(found.after, outs, top, column)
                return outs, column
            case "parallel":
                return self._parallel(found, ats, top, column, kind)

    def _windows(
        self,
        windows: Sequence[BuiltWindow],
        ats: Sequence[_At | None],
        top: int,
        column: int,
    ) -> tuple[list[_At | None], int]:
        """Draw the loop of each sensor of *windows* around its lines of *ats*, from track *top* down.

        Return where each line is after the last of them, and the first
        free column. A loop is drawn once something further on joins one of
        the lines, and not where one of them is not on the page.
        """
        outs: list[_At | None] = [self._drop(at, top + i) for i, at in enumerate(ats)]
        for window in windows:
            column = self._symbol_column(column)
            lines = [at for at in outs if at is not None and at.point is not None]
            if len(lines) == len(outs):
                ink = _Ink(partial(self._loop, window, lines, top, column))
                outs = [
                    _At(at.point, top + i, column, pins=at.pins, names=at.names, ink=(ink,))
                    for i, at in enumerate(lines)
                ]
            column += 1
        return outs, column

    def _loop(self, window: BuiltWindow, ats: Sequence[_At], top: int, column: int) -> None:
        """Put the loop of *window* on the lines *ats*, on tracks from *top* down, and draw each line up to it."""
        for i in range(len(ats)):
            self.pen.put(top + i, column, Cell("wire", "", len(self.glyphs), i))
        self.glyphs.append(
            Glyph(
                "window",
                self.symbols.get((window.device, window.part), BOX),
                top,
                column,
                len(ats),
                window.device,
                pins=((None, None),) * len(ats),
                description=self.described.get(window.device),
                device=window.device,
                part=window.part,
                loop=window.line,
            )
        )
        for i, at in enumerate(ats):
            self._join(at, top + i, column)

    def _ends_at(self, name: BuiltPointRef, at: _At) -> bool:
        """Say whether the line at *at* is the line that the row of *name* ends at."""
        row = self.rows.get(name, _Touched())
        return not at.pins.isdisjoint(row.pins) or (not row.pins and row.names <= at.names)

    def _parallel(
        self,
        found: Box,
        ats: tuple[_At | None, ...],
        top: int,
        column: int,
        kind: GlyphKind,
    ) -> tuple[list[_At | None], int]:
        """Compose the branches of an `Or` under each other, between the lanes that split and join its lines.

        The branches of a `Meeting` can take the lines in another order,
        and join them in another order.
        """
        n = found.lines
        straight = tuple(range(n))
        meeting = found.item if isinstance(found.item, Meeting) else None
        into = meeting.into if meeting else (straight,) * len(found.boxes)
        onto = meeting.onto if meeting else (straight,) * len(found.boxes)
        lowest = found.stack[-1] if found.boxes else None
        base = self._lanes(column)
        # The top line of the lowest branch splits in the rightmost lane, so that the lines nest.
        order = straight if lowest is None else into[lowest]
        split: list[_At | None] = []
        kept = fresh = False
        for i in range(n):
            at = ats[i] if i < len(ats) else None
            # A line that no branch takes in ends where it is. It does not run to the split.
            at = at if at and at.point in _enters(found, i) else None
            if at is not None and at.open and self._splits(found, i, at):
                kept = True
                split.append(at)
                continue
            at = self._drop(at, top + i)
            lane = base + n - 1 - order.index(i)
            split.append(replace(at, lane=lane, straight=False) if at and at.point else None)
            fresh = fresh or split[-1] is not None
        # When each line splits in the lane that it has, the branches need no lanes before them.
        column = self._symbol_column(column if kept and not fresh else base + n)
        ends: list[list[_At | None]] = []
        right = column
        track = top
        drew: list[range] = []
        for k in found.stack:
            branch = found.boxes[k]
            track = self._free(branch, track, column)
            self.kinds.setdefault(track, "row")
            began = self._drawn_yet()
            come = [split[i] for i in into[k]]
            fed, after = self._enter(branch, come, track, column)
            fed, after = self._unfed(branch, come, fed, track, after)
            outs, after = self._box(branch, tuple(fed), track, after, kind)
            if self._gone(branch):
                # Other items draw each terminal of the branch. Its lines leave those terminals
                # and run on to the join.
                outs = [self._drop(at, track + i) for i, at in enumerate(outs)]
            if meeting is not None:
                outs = [outs[onto[k].index(i)] for i in range(n)]
            ends.append(outs)
            drew.append(range(began[0], len(self.glyphs)))
            for row in meeting.rows[k] if meeting else ():
                if row.comment is not None:
                    stop = track + self._height(branch)
                    self._range(row, track, stop, self.level + 1, began, branch=True)
            track += self._height(branch)
            right = max(right, after)
        if meeting is not None:
            self._interlock(drew, n)
        self.heights[id(found)] = track - top or found.lines
        base = self._lanes(right)
        order = straight if lowest is None else onto[lowest]
        left: list[_At | None] = []
        for i in range(n):
            point = found.outs[i] if i < len(found.outs) else None
            joined = [
                out
                for outs in ends
                for out in outs[i : i + 1]
                if out is not None and _same(out.point, point)
            ]
            # The top line of the lowest branch joins in the leftmost lane.
            lane = base + order.index(i)
            if not joined:
                left.append(None)
            elif len(joined) == 1:
                # One branch ends on the point. Its line goes on, and no line joins it here.
                left.append(replace(joined[0], lane=lane, straight=False))
            else:
                top_track = min(out.track for out in joined)
                # Each branch runs up the lane to the topmost. A step that two branches run
                # up is one link.
                given = frozenset(pin for out in joined for pin in out.pins)
                names = frozenset(name for out in joined for name in out.names)
                root = (top_track, lane)
                draw = partial(self._joins, joined, lane, top_track, given)
                if self._barred(given):
                    # The jumper bar joins the terminals too. So the page draws this join only
                    # when something leaves it.
                    ink = (_Ink(draw),)
                else:
                    draw()
                    ink = ()
                left.append(
                    _At(point, top_track, lane, lane, pins=given, names=names, root=root, ink=ink)
                )
                self.crossed |= {(far, names) for far in self._joined_to(found, i) - given}
        return left, self._symbol_column(base + n)

    def _interlock(self, branches: Sequence[range], n: int) -> None:
        """Link the poles that a mechanical interlock keeps from closing together (`Glyph.interlocked`).

        *branches* holds the glyphs of each branch of joined rows of *n*
        lines, from the top down. Two contactors get the link when they are in
        branches next to each other and no other device stands in the way. The
        line runs down the column of the upper one, and turns off only right above
        the lower one (`ferrule.grid.links`). To get the mark, the user writes the
        two interlocked rows one after the other. Two contactors in one row, in
        series or in an `Or`, get no mark. An `interlock-not-drawn` info then says
        so (`ferrule.grid.page`).
        """
        for above, under in pairwise(branches):
            for one, two in product(above, under):
                upper, lower = self.glyphs[one], self.glyphs[two]
                tags = {upper.device, lower.device}
                if len(tags) < 2 or not upper.lines == lower.lines == n:
                    continue
                tracks = range(upper.track + n, lower.track)
                others = (self.glyphs[index] for index in (*above, *under))
                if any(tags <= {*held.hosts} for held in self.built.interlocks) and not any(
                    other.device is not None
                    and other.track in tracks
                    and other.column == upper.column
                    for other in others
                ):
                    self.glyphs[one] = replace(upper, interlocked=(*upper.interlocked, two))

    def _joins(self, joined: Sequence[_At], lane: int, top: int, given: frozenset[NodeId]) -> None:
        """Draw the lines at *joined* to *lane*, and up the lane to track *top*."""
        for out in joined:
            self._use(out)
            self.pen.along(out.track, out.column, lane, out.point, out.pins, out.tap)
            self.pen.across(lane, out.track, top, out.point, given)

    def _barred(self, found: Collection[NodeId]) -> bool:
        """Say whether *found* holds only terminals of one jumper bar."""
        bars = {self.screws.one(pin) for pin in found}
        return len(bars) == 1 and all(pin in self.screws.bank_of for pin in found)

    def _unfed(
        self,
        branch: Box,
        split: Sequence[_At | None],
        fed: list[_At | None],
        track: int,
        column: int,
    ) -> tuple[list[_At | None], int]:
        """Start each line of *branch* that no line of *split* feeds at the terminal that its wire leaves.

        A build with an error can have no wire into a bank. Its rows still go
        on from their terminals, so the branch draws its own.
        """
        for i in range(branch.lines):
            entry = _entry(branch, i)
            if split[i] is not None or entry is None or not entry[1]:
                continue
            pin = entry[1][0]
            used = starts(branch, i, self.screws, self._begun) - {None, pin.pin}
            if len(used) == 1 and isinstance(screw := used.pop(), StripEnd):
                start = BuiltPinAt(screw, pin.point)
                fed[i] = self._from(start, None, track + i, column, id(entry[0]))
        return fed, self._right(column, fed)

    def _joined_to(self, found: Box, line: int) -> set[NodeId]:
        """Return the ends of the wires that join line *line* of the branches of *found*, an `Or`."""
        item = found.item
        ids = item.joins[line] if isinstance(item, BuiltBranches) and line < len(item.joins) else ()
        wires = [self.screws.wires[wire] for wire in ids if wire is not None]
        return {end for wire in wires for end in wire.drawn or (wire.start, wire.end)}

    # ── Pre-made cables ────────────────────────────────────────────────

    def _pieces_in(self, track: int, line: tuple[BuiltPinAt, ...], at: _At | None) -> list[_Piece]:
        """Return what stands in front of the pin that *line*, on *track*, enters, from the left.

        That is the core of each pre-made cable under the pin, from the
        outermost in. When the wire lands on a terminal, such as a ZIPLink
        module's terminal, and the line *at* feeds the pin and does not
        leave that terminal, the terminal stands first. Only the line that
        draws the wire into the pin has them (`_brings`), so a pin that
        several lines reach, such as the shared V1 of a PLC's outputs, has
        its cables once.
        Where no line of the sheet draws a wire into the pin, the first
        line into it has them, because the pin is in the cable whether it
        is wired or not. A row that names the terminal and then the pin is
        such a line, because its wire ends at the terminal.
        """
        cords = self.chains.get(line[0].pin) if line else None
        if cords is None or (line[0].wire is None and line[0].pin in self.entered):
            return []
        key = (line[0].pin, line[0].wire)
        if self.brought.setdefault(key, track) != track:
            return []
        pieces = self._chain(line[0].pin)
        lands = self._landing(line[0].pin)
        fed = at is not None and _same(at.point, line[0].point)
        if lands is not None and not (fed and at is not None and lands not in at.pins):
            pieces.pop()
        return list(reversed(pieces))

    def _pieces_out(self, line: tuple[BuiltPinAt, ...]) -> list[_Piece]:
        """Return what stands after the pin that *line* leaves, from the left.

        That is the core of each pre-made cable under the pin, from the pin
        out. A terminal that the wire lands on stands last, even where a
        row of the sheet names it: the row's line then starts again at the
        terminal, and the port of the pin names no wire (`grid.nets`).
        They stand where no wire lands on the terminal too, because the
        cable joins the pin to it either way.
        """
        if len(line) < 2 or line[-1].pin not in self.chains:
            return []
        return self._chain(line[-1].pin)

    def _chain(self, pin: NodeId) -> list[_Piece]:
        """Return what stands on the line of *pin*, a pin with pre-made cables, from the pin out.

        That is the core of each cable that the page draws as cores
        (`drawn_cords`), then the place where the wire lands when it stands
        as a piece of its own (`_landing`). An extension with a molded plug
        draws no core, so only the place stands, such as the pin BX:24V of
        the field box.
        """
        cords = self.chains[pin]
        pieces: list[_Piece] = list(cords.cords) if pin in self.cords else []
        if (lands := self._landing(pin)) is not None:
            pieces.append(lands)
        return pieces

    def _landing(self, pin: NodeId) -> StripEnd | PinId | None:
        """Return the place where the wire to *pin* lands, when it stands as a piece of its own.

        That is a terminal of a strip, such as a ZIPLink module's terminal,
        or the pin of a device that the last cable plugs into, such as
        ZL1:T12 of a module that is no strip. A cable with no tag takes the
        tag of the device it plugs into, so its core is that pin already
        and stands for it, unless the page draws no core of the cable.
        """
        cords = self.chains[pin]
        lands = cords.lands
        if self.screws.terminal(lands):
            return lands
        if isinstance(lands, PinId) and (lands != cords.cords[-1].pin or pin not in self.cords):
            return lands
        return None

    @staticmethod
    def _lines(waiting: _Ending) -> list[tuple[int, tuple[BuiltPinAt, ...]]]:
        """Return the track and the pins of each line of the load, sense or feed *waiting*."""
        return [(waiting.track + i, line) for i, line in enumerate(waiting.item.pins)]

    def _deep(
        self, lines: list[tuple[int, tuple[BuiltPinAt, ...]]], ats: Sequence[_At | None]
    ) -> int:
        """Return how many symbol columns the pieces in front of *lines* take (`_pieces_in`)."""
        return max(
            (
                len(self._pieces_in(track, line, ats[i] if i < len(ats) else None))
                for i, (track, line) in enumerate(lines)
            ),
            default=0,
        )

    def _into(
        self,
        lines: list[tuple[int, tuple[BuiltPinAt, ...]]],
        ats: tuple[_At | None, ...],
        column: int,
        kind: GlyphKind,
        keep: int = 0,
    ) -> tuple[tuple[_At | None, ...], int, frozenset[int]]:
        """Put the pieces in front of each of *lines*, a track and the pins of a line, from symbol column *column*.

        The pieces of each line stand right-aligned, in the symbol columns
        left of the part. The part stands *keep* symbol columns right of
        *column* at least (`depth`). Return the lines that leave them, the
        column of the part, and the index of each line that has pieces. A
        source has a line into it from nowhere, so nothing stands in front
        of it.
        """
        if kind == "source":
            return ats, column, frozenset()
        deep = max(self._deep(lines, ats), keep)
        if not deep:
            return ats, column, frozenset()
        found = [ats[i] if i < len(ats) else None for i in range(len(lines))]
        chained: set[int] = set()
        for i, (track, line) in enumerate(lines):
            chain = self._pieces_in(track, line, found[i])
            if not chain:
                continue
            chained.add(i)
            first = line[0]
            at = found[i]
            at = at if at is not None and _same(at.point, first.point) else None
            fed = at is not None
            if at is not None:
                self._cross(at, first)
            for k, piece in enumerate(chain):
                g = column + (deep - len(chain) + k) * self.group
                wire = first.wire if k == 0 and fed else None
                number = self._number(first.point) if k == 0 and fed else None
                at = self._piece(piece, first.point, track, g, at, wire, number)
            found[i] = at
        return tuple(found), column + deep * self.group, frozenset(chained)

    def _onto(
        self, lines: list[tuple[int, tuple[BuiltPinAt, ...]]], outs: list[_At | None], column: int
    ) -> tuple[list[_At | None], int]:
        """Put the pieces after each of *lines*, which leave a part in symbol column *column*.

        Return the lines that leave them, and the first free column right
        of them.
        """
        chains = [self._pieces_out(line) for _, line in lines]
        deep = max((len(chain) for chain in chains), default=0)
        for i, ((track, line), chain) in enumerate(zip(lines, chains, strict=True)):
            at = outs[i] if i < len(outs) else None
            self.after |= {piece.pin for piece in chain if isinstance(piece, BuiltCord)}
            for k, piece in enumerate(chain):
                g = column + (k + 1) * self.group
                at = self._piece(piece, line[-1].point, track, g, at, east=False)
            if chain and i < len(outs):
                outs[i] = at
        return outs, column + deep * self.group + 1

    def _piece(
        self,
        piece: _Piece,
        point: NodeId | None,
        track: int,
        column: int,
        at: _At | None,
        wire: WireId | None = None,
        number: str | None = None,
        east: bool = True,
    ) -> _At:
        """Put *piece*, a core of a pre-made cable, a terminal or a device's pin, and join the line at *at* to it.

        The port of the piece draws the end of *wire*, and its cell prints
        *number*. A device's pin prints its name on the E side when *east*
        is True, toward the cable on its right. Return the line that leaves
        it.
        """
        if isinstance(piece, PinId):
            port = self._port(piece, point, wire)
            self.pen.put(track, column, Cell("screw", "", len(self.glyphs), 0, port, number=number))
            self.glyphs.append(self._pin_box(piece, track, column, east))
            pin: NodeId = piece
        elif isinstance(piece, BuiltCord):
            index = len(self.glyphs)
            port = self._port(piece.pin, point, wire)
            self.pen.put(track, column, Cell("screw", "", index, 0, port, number=number))
            self.glyphs.append(
                Glyph(
                    "derived",
                    "core",
                    track,
                    column,
                    1,
                    piece.tag,
                    pins=((piece.core, None),),
                    device=piece.tag,
                    part=piece.core,
                    cable=piece.type,
                )
            )
            pin = piece.pin
        else:
            self._screw(piece, point, track, column, None, wire, number)
            pin = piece
        if at is not None:
            self._join(at, track, column)
        return _At(point, track, column, pins=frozenset({pin}), root=(track, column))

    def _part(
        self,
        ref: BuiltRef,
        ats: tuple[_At | None, ...],
        top: int,
        column: int,
        kind: GlyphKind,
        chained: frozenset[int] = frozenset(),
        outlets: Mapping[int, Outlet] = MappingProxyType({}),
    ) -> list[_At | None]:
        """Put the cells of *ref* in *column* from track *top*, and join each line that feeds it.

        Return where each line leaves the part. That is the E side of the
        line's cell. A line that ends in the part, such as a line of a
        motor, leaves nowhere. A line of *chained* comes in through the
        cores of pre-made cables (`_into`). The first of them prints the
        number and draws the end of the wire. No line comes into a terminal
        or a core whose wire a load, a sense or a feed draws (`_landed`).
        *outlets* holds the outputs that leave the part, by their lines.
        """
        symbol = self._symbol(ref)
        room = 0 if self.output_places is None else self.output_places(symbol)
        if kind == "end" and len(outlets) != room and any(len(line) > 1 for line in ref.pins):
            # The windings of a transformer have only outputs on their E side. This part has a
            # `Return` pin there too, and more or fewer outputs than its symbol has a place for.
            symbol = BOX
        strip = self._terminal(ref)
        if kind == "part" and strip:
            kind = "core" if ref.device in self.cables else "terminal"
        n = max(len(ref.pins), *(line + 1 for line in outlets), 1)
        index = len(self.glyphs)
        names: list[tuple[str | None, str | None]] = []
        outs: list[_At | None] = []
        joined: list[tuple[_At, int]] = []
        for i in range(n):
            line = ref.pins[i] if i < len(ref.pins) else ()
            first = line[0] if line else None
            last = line[-1] if len(line) > 1 else outlets[i].at if i in outlets else None
            at = ats[i] if i < len(ats) else None
            if kind == "part" and self._sharing(ref, line) and not self._brings(line, top + i):
                # A row above draws this wire into the pin, so this cell draws no pin there.
                first = None
            fed = at is not None and first is not None and _same(at.point, first.point)
            if fed and at and first and first.wire is None and kind in ("terminal", "core"):
                fed = not self._landed(first.pin, at)
            chain = i in chained and first is not None
            wire = first.wire if first and not chain else None
            w = self._port(first.pin, first.point, wire) if first else None
            # An output with no point here has a bare lead, which is ink and a name. No wire
            # comes to it, or the figure of its device draws the pin. So no cell has the pin.
            bare = i in outlets and outlets[i].at.point is None
            e = Port(last.pin, last.point) if last and not bare else None
            number = self._number(first.point) if fed and first and not chain else None
            token = "part" if last is not None else "screw"
            self.pen.put(top + i, column, Cell(token, "", index, i, w, e, number))
            self.home_of[top + i, column] = self._home(first.pin) if first else 0
            if fed and at is not None and first is not None:
                joined.append((at, top + i))
                if not chain:
                    self._cross(at, first)
            names.append(
                (_pin_name(first.pin) if first else None, _pin_name(last.pin) if last else None)
            )
            leaves = last if kind == "end" else last or first
            if leaves is None or leaves.point is None:
                outs.append(None)
            else:
                root = (top + i, column)
                outs.append(
                    _At(leaves.point, top + i, column, pins=frozenset({leaves.pin}), root=root)
                )
        self.glyphs.append(
            Glyph(
                kind,
                symbol,
                top,
                column,
                n,
                ref.device,
                isinstance(ref, BuiltPartRef) and ref.nc,
                tuple(names),
                None if strip else self.described.get(ref.device),
                ref.device,
                ref.part,
                stubs=frozenset()
                if strip
                else _ANY
                if self.carries is None
                else self.carries(symbol, n),
            )
        )
        for at, track in joined:
            self._join(at, track, column)
        return outs

    def _name(
        self,
        source: _Ref | _Pin,
        track: int,
        column: int,
        on: tuple[NodeId | None, ...],
        body: tuple[_Body, ...],
        across: bool = False,
        shown: bool = True,
    ) -> frozenset[NodeId]:
        """Put the name that the lines of points *on* start at, as one glyph.

        Return the ends of wires that the name lists. The cell of line 0 is (*track*, *column*). The other
        lines stand below it, or right of it when *across* is True. *body*
        holds what hangs on the rail of a supply output. When *shown* is
        False, no line leaves the name, and the page leaves it out.
        """
        match source:
            case BuiltRailRef():
                kind: GlyphKind = "rail"
                text = source.name
                points: tuple[NodeId | None, ...] = (self.rails.get(source.name),)
                names: tuple[NodeId, ...] = (RailId(source.name),)
            case BuiltPointRef():
                kind = "point" if source in self.named else "arrow"
                text = source.name or ""
                points = on or (None,)
                names = ()
            case _Pin():
                kind = "rail"
                text = self.screws.text(source.pin) or str(source.pin)
                points = on or (None,)
                names = (source.pin,)
            case BuiltPartRef() | BuiltBankRef():
                # The output of a supply, or a bank that no wire ends at, by its point's name.
                # The name is one line, so every line of the reference starts on one point.
                kind = "rail"
                points = (source.pins[0][0].point if source.pins and source.pins[0] else None,)
                assert all(line[0].point == points[0] for line in source.pins if line), source
                label = self._number(points[0]) or ""
                given: frozenset[NodeId] = frozenset()
                if isinstance(source, BuiltBankRef):
                    text = f"{source.device} / {label}"
                else:
                    text, given = self.screws.rail(
                        source, points[0], label, body, self._cell_of, self._ended
                    )
                # The names hold the rail, not the point's wire number (such as "1" on the point
                # of an unfed bank).
                rails = self.rail_ids.get(points[0], ()) if points[0] is not None else ()
                names = (*rails, *sorted(given))
        if not shown:
            return frozenset(names)
        listed = names
        if isinstance(source, BuiltBankRef) and not given:
            # A text such as "TC / P" gives no terminal, so the name lists the bank. A full bank
            # has a symbol of its own where a wire ends at it.
            bank = BankId(source.device, source.part)
            listed = names if self.screws.landed(bank) else (*names, bank)
        index = len(self.glyphs)
        for i, point in enumerate(points):
            at = (track, column + i) if across else (track + i, column)
            token = "arrow" if kind == "arrow" else "name"
            number = self._number(point) if kind != "rail" else None
            self.pen.put(*at, Cell(token, "", index, i, Port(None, point, listed), number=number))
        wire = self._whole(names, points[0]) if len(points) == 1 else None
        output = None if isinstance(source, _Pin) else self._output(source)
        self.glyphs.append(
            Glyph(
                kind,
                None,
                track,
                column,
                len(points),
                text,
                across=across,
                wire=wire,
                output=output,
            )
        )
        return frozenset(names)

    def _put_name(
        self,
        track: int,
        column: int,
        kind: GlyphKind,
        text: str,
        point: NodeId | None,
        names: tuple[NodeId, ...] = (),
        output: PinId | None = None,
        outlets: tuple[NodeId, ...] = (),
        strip: str | None = None,
    ) -> None:
        """Put a name of one line. It stands for *point*, for each of *names*, and for *output*, the pin of a supply.

        *outlets* is as in `Glyph.outlets`. *strip* is the tag of the strip
        that a right rail is the power line of.
        """
        token = "arrow" if kind == "arrow" else "name"
        cell = Cell(token, "", len(self.glyphs), 0, Port(None, point, names))
        self.pen.put(track, column, cell)
        wire = self._whole(names, point)
        glyph = Glyph(kind, None, track, column, 1, text, device=strip)
        self.glyphs.append(replace(glyph, wire=wire, output=output, outlets=outlets))

    def _whole(self, names: tuple[NodeId, ...], point: NodeId | None) -> WireId | None:
        """Return the id of the wire that a name draws by itself, or None.

        The name draws a wire when it lists both of its ends. The name of
        a rail lists the rail too. The smallest such id counts.
        """
        listed = set(names)
        if point is not None:
            listed.update(self.rail_ids.get(point, ()))
        wires = sorted(
            wire.id
            for wire in self.built.wires
            if len(ends := set(wire.drawn or (wire.start, wire.end))) == 2 and ends <= listed
        )
        return wires[0] if wires else None

    def _drop(self, at: _At | None, track: int) -> _At | None:
        """Bring the line at *at* to *track* along its lane, and return where it is then."""
        if at is None or at.point is None or at.track == track:
            return at
        if at.lane is None:
            return None
        old, lane = at, at.lane

        def draw() -> None:
            self.pen.along(old.track, old.column, lane, old.point, old.pins, old.tap)
            self.pen.across(lane, old.track, track, old.point, old.pins, old.tap)

        ink = (*at.ink, _Ink(draw))
        return replace(at, track=track, column=lane, lane=None, straight=False, bank=None, ink=ink)

    def _use(self, at: _At) -> None:
        """Draw the line up to where it is at *at*, because something joins it."""
        self.used.add(at.root)
        for ink in at.ink:
            if not ink.done:
                ink.done = True
                ink.draw()

    def _join(self, at: _At, track: int, column: int) -> None:
        """Draw the line from *at* to the W side of the cell at (*track*, *column*)."""
        found = self._drop(at, track)
        if found is not None and found.point is not None:
            self._use(found)
            self.joins.append((found.pins, (track, column)))
            cell = self.pen.glyphs.get((track, column))
            ends = (
                {cell.w.pin} if cell and cell.token == "part" and cell.w and cell.w.pin else set()
            )
            pins_ = found.pins | ends
            self.pen.along(track, found.column, column, found.point, pins_, found.tap)

    # ── The end column and the right rails ─────────────────────────────

    def _ends(self, end: int) -> tuple[int, int]:
        """Put every waiting load, sense, feed and arrow in column *end*, and draw the right rails.

        The pre-made cables of a Return pin stand in the columns right of
        *end*, and the contacts of an odd return right of them. Return the
        column right of the longest run of these, and the number of right
        rails that stand side by side. A line lands in that column, and
        the right rails stand right of it.
        """
        loads = [w for w in self.pending if isinstance(w, _Ending) and w.load]
        runs = [
            len(self._pieces_out(line)) + len(self._contacts(line))
            for w in loads
            for line in w.item.pins
        ]
        land = end + 1 + max(runs, default=0)
        deepest = max((ret.depth for ret, _ in self.rets), default=-1)
        # The last track that a line reaches each right rail on, and the returns that reach none.
        reached: dict[_Ret, int] = {}
        apart: list[_Return] = []
        # The track of the first cable after each Return pin, by the pin. Loads can share a Return pin.
        cabled: dict[NodeId, int] = {}
        for k, waiting in sorted(enumerate(self.pending), key=lambda each: each[1].track):
            first_glyph = len(self.glyphs)
            if isinstance(waiting, _Going):
                self._arrow(waiting, end)
                self.drawn_at_end[k] = range(first_glyph, len(self.glyphs))
                continue
            lines = self._lines(waiting)
            column = end - self.group * self._deep(lines, waiting.ats)
            ats, _, chained = self._into(lines, waiting.ats, column, "end")
            if isinstance(waiting.item, BuiltGround) or self._earthed(waiting.item):
                self._ground(waiting.item, ats[0], waiting.track, end)
                self.drawn_at_end[k] = range(first_glyph, len(self.glyphs))
                continue
            outs = self._part(
                waiting.item, ats, waiting.track, end, "end", chained, waiting.outlets
            )
            self.drawn_at_end[k] = range(first_glyph, len(self.glyphs))
            for i, outlet in waiting.outlets.items():
                if outlet.name is not None:
                    # The name stands past every right rail, so the load keeps its place before them.
                    self._lead(outlet, waiting.track + i, end, land + 2 + max(deepest, 0))
            if not waiting.load:
                continue
            # The track of the first cable or contact after each Return pin of the load, by the pin.
            switches = dict(cabled)
            for i, line in enumerate(waiting.item.pins):
                if len(line) < 2:
                    continue
                at = outs[i] if i < len(outs) else None
                track = waiting.track + i
                pin = line[-1]
                if pin.pin in switches:
                    # Another line ends on the same Return pin: a line of this load, or of any
                    # load of the sheet when the pin is on a cable. This line joins the line into
                    # the first cable or contact, which the page draws once.
                    if at is not None:
                        first = switches[pin.pin]
                        beside = self.pen.tap(first, end + 1, "W", at.point)
                        self.pen.along(track, end, beside, at.point)
                        self.pen.across(beside, first, track, at.point)
                    continue
                pieces = self._pieces_out(line)
                contacts = self._contacts(line)
                if pieces or (contacts and contacts[0].pins and contacts[0].pins[0]):
                    switches[pin.pin] = track
                right = end + 1
                for piece in pieces:
                    at = self._piece(piece, pin.point, track, right, at, east=False)
                    right += 1
                if pieces:
                    cabled[pin.pin] = track
                    # The wire of the pin ends where its cable does.
                    self.after |= {piece.pin for piece in pieces if isinstance(piece, BuiltCord)}
                    pin = replace(pin, pin=self.chains[pin.pin].lands)
                # The wire into the last contact, which its line draws already.
                drawn: WireId | None = None
                for j, contact in enumerate(contacts):
                    # Every contact gets a glyph. A contact that the build left off the
                    # line gets no line into it and none out of it.
                    at = self._part(contact, (at,), track, right + j, "part")[0]
                    into = contact.pins[0] if contact.pins else ()
                    if at is not None and into:
                        # The wire that leaves the contact is not the wire that enters it, so look up
                        # the wire at this pin and skip the entering wire.
                        leaves = self.screws.wire_to(into[-1].pin, at.point, into[0].wire)
                        pin = replace(into[-1], wire=leaves)
                        drawn = into[0].wire
                if at is not None and at.point is not None:
                    found = self._land(pin, at, waiting.ret, land, drawn)
                    if found is not None and self.one_return:
                        apart.append(found)
                    elif found is not None:
                        self._alone(found, land)
                    elif waiting.ret is not None:
                        reached[waiting.ret] = at.track
        self._rails(land)
        if self.one_return:
            self._share(apart, reached, land)
        return land, deepest + 1

    def _lead(self, outlet: Outlet, track: int, end: int, column: int) -> None:
        """Draw the line of *outlet* from the load in column *end* to the name of its point in *column*."""
        assert outlet.name is not None
        self._put_name(
            track,
            column,
            "arrow" if outlet.away else "point",
            outlet.name,
            outlet.at.point,
            outlet.rails,
            outlets=(outlet.at.pin,) if outlet.away else (),
        )
        self.pen.along(track, end, column, outlet.at.point)
        self.leads.append((track, end, column, outlet))

    def _leave(
        self, done: Finished, cells: dict[tuple[int, int], Cell], runs: dict[WireId, int]
    ) -> None:
        """Put each wire that only other sheets draw whole on the line of its output (`Outlet.wires`).

        The stamper runs a wire only on the sheets that draw it whole. This
        method adds the others to the links in *cells*, to the port of the
        output and to *runs*. The line is straight, and no other line joins it.
        """
        for track, end, column, outlet in self.leads:
            first, last = done.column(end), done.column(column)
            wires = outlet.wires
            for at in ((track, c) for c in range(first, last)):
                if (link := cells[at].east) is not None:
                    link = replace(link, wires=tuple(sorted({*link.wires, *wires})))
                    cells[at] = replace(cells[at], east=link)
            load = cells[track, first]
            if load.e is not None:
                port = replace(load.e, wires=tuple(sorted({*load.e.wires, *wires})))
                cells[track, first] = replace(load, e=port)
            for wire in wires:
                runs[wire] = runs.get(wire, 0) + last - first

    def _alone(self, each: _Return, column: int) -> None:
        """Draw the line of *each* to a name of its own in *column*."""
        self._put_name(each.track, column, "return", each.text, each.point, each.screws)
        self.pen.along(each.track, each.column, column, each.point)

    def _rails(self, land: int) -> None:
        """Put the name of each right rail that a line joins right of column *land*."""
        for ret, text in self.rets:
            if ret in self.onto:
                column = land + 1 + ret.depth
                names = tuple(sorted(ret.names))
                self._put_name(
                    ret.head, column, "rail", text, ret.point, names, ret.output, strip=ret.strip
                )

    def _share(self, apart: list[_Return], reached: dict[_Ret, int], land: int) -> None:
        """Draw the returns of *apart*, with one rail for those of one block that share a place.

        The returns of one block of the sheet share a rail when their
        names are the same. The rail stands in the column of the right
        rail, or in the first column past it where no other rail runs over
        its tracks, and its name stands on its first track. The line of a
        return that shares its place with no other ends at its name in the
        column that its rail would have.
        """
        # The first and the last track of each rail, by its column.
        held: dict[int, list[tuple[int, int]]] = {}
        for ret, last in reached.items():
            held.setdefault(land + 1 + ret.depth, []).append((ret.head, last))
        groups: dict[tuple[int, NodeId | None, str], list[_Return]] = {}
        for each in apart:
            block = next(
                r.track for r in self.ranges if r.depth == 0 and r.track <= each.track < r.stop
            )
            groups.setdefault((block, each.point, each.text), []).append(each)
        for group in groups.values():
            first, last = group[0], group[-1]
            lane = land + 1
            while any(a <= last.track and first.track <= b for a, b in held.get(lane, ())):
                lane += 1
            held.setdefault(lane, []).append((first.track, last.track))
            self._alone(first, lane)
            for each in group[1:]:
                self.pen.along(each.track, each.column, lane, each.point)
                self.pen.across(lane, first.track, each.track, each.point)

    def _contacts(self, line: tuple[BuiltPinAt, ...]) -> tuple[BuiltRef, ...]:
        """Return the contacts that the Return pin at the end of *line* runs through.

        The value is empty when the line has no Return pin, and when the
        Return pin has no odd return.
        """
        switched = self.switched.get(line[-1].pin) if len(line) > 1 else None
        return () if switched is None else switched.contacts

    def _land(
        self,
        pin: BuiltPinAt,
        at: _At,
        ret: _Ret | None,
        land: int,
        drawn: WireId | None = None,
    ) -> _Return | None:
        """Draw the line from *pin* to its rail or screw. Return the line when it ends at a name instead.

        *pin* is the Return pin of a load, or the pin that the line leaves
        the last contact of an odd return at. *land* is the column that a
        line lands in, left of the right rails. *drawn* is the wire into
        that last contact, or None. When the last contact is a terminal,
        both wires end on its one screw. The name at the end of the line
        leaves out the far end of *drawn*, because the line draws that wire
        already.

        The line runs to the right rail of the block when the rail is on
        the pin's point and its name gives the screw that the wire lands
        on. When `ret=` names a terminal or a bank of a strip, the line reaches
        the rail only by a wire that lands on the bar of that terminal or
        bank (`_Ret.bar`). The line passes the symbol of the terminal that
        its wire lands on, also when another line passes the same terminal.
        Two rows can end at one load, which has one return wire. The line of
        the second row then joins the line of the first before that terminal.
        Such a line whose wire lands on a rail or a supply output of the same
        point ends at a name of its own. Under any other `ret=`, a line whose
        wire lands on a terminal or a core draws it before the rail. That
        terminal stands once on a page, so a second line joins the line into
        it. If the first line runs to the line of a strip, the line of another
        wire ends at a name instead. The terminal where a wire lands past a
        pin's pre-made cables, such as a ZIPLink module's, is the exception.
        The pin's line draws it after the cable's core (`_pieces_out`), so it
        stands twice when a row starts from it too. The build reports
        `terminal-full` for such a terminal. A line whose wire lands on a screw
        that the page draws elsewhere, or on a pin of another part, ends at
        a name that gives the screw. So does a line on another point than
        the rail's, and a line to a terminal that no wire or jumper bar joins
        to the rail (`_meets`). This method draws no such line, and returns it.
        """
        point, track = at.point, at.track
        wire = pin.wire or self.screws.wire_to(pin.pin, point)
        far = self.screws.far(wire, pin.pin)
        if ret is not None and _same(point, ret.point):
            lane = land + 1 + ret.depth
            # The rail of a strip's terminal or bank stands for its bar. A rail or a supply output
            # on the same point is not on that bar.
            start: Column | None = None
            # Stands for the rail, to ask what the build joins to it.
            rails = self.rail_ids.get(point, ()) if point is not None else ()
            rail = replace(at, pins=ret.names.union(rails), name=None, names=ret.on)
            shared = self.passed.get((wire, land))
            if shared is None and ret.bar is None and far is not None:
                free = self.pen.find(far, lambda c: c[1] == land and c not in self.on_strip)
                shared = free[0] if free else None
            if far is None or far in ret.names or (ret.bar is None and not self.screws.text(far)):
                start = at.column
            elif shared is not None:
                beside = self.pen.tap(shared, land, "W", point)
                self.pen.along(track, at.column, beside, point)
                self.pen.across(beside, shared, track, point)
                return None
            elif self.screws.terminal(far) and (
                self.screws.one(far) in ret.bar
                if ret.bar is not None
                else far not in self.ending
                and not self.pen.find(far)
                and self._meets(rail, BuiltPinAt(far, point))
            ):
                self._screw(far, point, track, land, at)
                self.passed[wire, land] = track
                if ret.bar is not None:
                    self.on_strip.add((track, land))
                start = land
            if start is not None:
                self.pen.along(track, start, lane, point)
                self.pen.across(lane, ret.head, track, point)
                self.onto.add(ret)
                return None
        # A jumper bar feeds the line only where the terminal has no other wire that does.
        ways = [w for w in self.built.wires if pin.pin in self.screws.ends_of(w.id)]
        bars = all(w.kind == "bar" or w.id == drawn for w in ways)
        screws = self.screws.lands((pin.pin,), pin.wire, skip=drawn, bars=bars)
        name = self._number(point) or (str(point) if point is not None else "?")
        text = ", ".join(self.screws.text(s) or str(s) for s in screws)
        said = f"{text} / {name}" if text else name
        return _Return(track, at.column, point, said, tuple(screws))

    def _arrow(self, waiting: _Going, end: int) -> None:
        """Put the arrows of one name in column *end*, as one glyph with a line for each point."""
        name = waiting.name
        points = name.points or (None,)
        index = len(self.glyphs)
        # The name is an arrow when a block of another sheet starts from it, or when the line goes
        # on to a pin of a device that no row draws.
        to = (name.pin,) if isinstance(name, PinArrow) else ()
        away = name.name is not None and self.starts.get(name, 0) > self.here.get(name, 0)
        away = away or bool(to)
        kind: GlyphKind = "arrow" if away else "point"
        for i, point in enumerate(points):
            at = waiting.ats[i] if i < len(waiting.ats) else None
            joined = at is not None and _same(at.point, point)
            number = self._number(point) if joined else None
            port = Port(None, point, to)
            cell = Cell("arrow" if away else "name", "", index, i, port, number=number)
            self.pen.put(waiting.track + i, end, cell)
        self.glyphs.append(Glyph(kind, None, waiting.track, end, len(points), name.name or ""))
        for i, point in enumerate(points):
            at = waiting.ats[i] if i < len(waiting.ats) else None
            if at is not None and _same(at.point, point):
                self._join(at, waiting.track + i, end)

    # ── The ends of ground rows ────────────────────────────────────────

    def _earthed(self, ref: BuiltRef) -> bool:
        """Say whether *ref*, where a row ends, is the earth pin of a device drawn part by part.

        Only `feed(M1.earth)` ends a row on a pin and not on a part. The
        figure of a block device, such as a drive, draws its earth pin. So
        the row ends at a screw there, with a reference to the figure.
        """
        if not isinstance(ref, BuiltPartRef) or ref.screw is None or not any(ref.pins):
            return False
        return ref.part is None and ref.device not in self.blocks

    def _beside(self, item: BuiltRow, found: Box, column: int) -> int:
        """Return the first column, from *column* on, for *found*, the header of row *item*.

        A ground row under the row of its device often goes through the same
        cable or the same strip. Its last such core or terminal then stands
        in the column of the other row's, so the cores of the cable stand
        under each other. Any other header starts at *column*.
        """
        end = item.body[0] if len(item.body) == 1 else None
        above = self.pending[-1] if self.pending else None
        if (
            not isinstance(end, BuiltEnd)
            or not isinstance(end.item, BuiltPartRef)
            or not self._earthed(end.item)
            or not isinstance(above, _Ending)
            or not isinstance(above.item, BuiltPartRef)
            or above.item.device != end.item.device
        ):
            return column
        tracks = range(above.track, above.track + max(len(above.item.pins), 1))
        beside = {glyph.device: glyph.column for glyph in self.glyphs if glyph.track in tracks}
        for k, each in reversed(list(enumerate(found.boxes))):
            if isinstance(each.item, BuiltPartRef) and each.item.device in beside:
                return max(column, beside[each.item.device] - k * self.group)
        return column

    def _ground(self, item: BuiltRef | BuiltGround, at: _At | None, track: int, end: int) -> None:
        """Draw the end of a ground row in column *end*: at an earth pin, or at the mark of a rail."""
        pin = item.pins[0][0] if item.pins and item.pins[0] else None
        fed = at is not None and pin is not None and _same(at.point, pin.point)
        if isinstance(item, BuiltGround):
            glyph = Glyph("ground", None, track, end, 1, item.name)
            number = item.name
        else:
            assert pin is not None
            label = _pin_name(pin.pin)
            glyph = Glyph(
                "pin",
                None,
                track,
                end,
                1,
                f"{item.device}:{label}",
                pins=((label, None),),
                device=item.device,
                joins=self._over(item.device, pin, track, end),
            )
            number = self._number(pin.point)
        port = Port(pin.pin, pin.point, wire=pin.wire) if pin is not None else None
        cell = Cell("screw", "", len(self.glyphs), 0, port, number=number if fed else None)
        self.pen.put(track, end, cell)
        self.glyphs.append(glyph)
        if fed and at is not None and pin is not None:
            self._cross(at, pin)
            self._join(at, track, end)

    def _over(self, tag: str, pin: BuiltPinAt, track: int, end: int) -> int | None:
        """Return the glyph whose earth pin the line on *track* can run up to, or None.

        It is the topmost symbol of device *tag* with an earth pin, when it
        stands over the track in column *end* and nothing stands between
        the two. A symbol takes one line at its earth pin. So the value is
        None when another row or a tail of a `.pin()` has that place, also
        for another earth pin of the device.
        """
        # The symbol has no tail for a `.pin()` that bonds an output (`earth_ends`).
        bonded = bonded_outputs(self.built)
        mine = {
            PinId(tag, name)
            for each in self.built.devices
            if each.tag == tag
            for name, point in each.points.items()
            if point not in bonded
        }
        if self._tail(mine, pin.wire) or any(
            glyph.device == tag and glyph.joins is not None for glyph in self.glyphs
        ):
            return None
        tracks = [
            (glyph.track, index)
            for index, glyph in enumerate(self.glyphs)
            if glyph.device == tag and "earth" in glyph.stubs
        ]
        if not tracks:
            return None
        _, index = min(tracks)
        glyph = self.glyphs[index]
        under = glyph.track + glyph.lines
        clear = all((t, end) not in self.pen.glyphs for t in range(under, track))
        return index if glyph.column == end and under <= track and clear else None

    def _tail(self, pins: Set[NodeId], wire: WireId | None) -> bool:
        """Say whether a `.pin()` wires one of *pins* to an earth rail with another wire than *wire*."""
        rails = {RailId(rail.name) for rail in self.built.rails if rail.earth}
        return any(
            each.id != wire
            and not pins.isdisjoint((each.start, each.end))
            and not rails.isdisjoint((each.start, each.end))
            and any(place.kind == "pin" for places in each.places for place in places)
            for each in self.built.wires
        )

    # ── Stubs ──────────────────────────────────────────────────────────

    def _stubs(self) -> tuple[Stub, ...]:
        """Return a stub for each earth entry and for the Return pins of each device on the page.

        A device counts when a glyph of the page draws one of its parts
        and it is not drawn as a block. Each `.pin()` entry of
        `earth_ends()` is one stub, for the pins that no cell draws. The Return pins
        that no part holds are one stub for each point that the build has
        them on. A stub hangs under the topmost glyph of
        its device whose symbol has a pin for it (`Glyph.stubs`). A device
        with no such glyph on the page has no stub here.
        """
        ends = earth_ends(self.built)
        drawn = {
            port.pin
            for cell in self.pen.glyphs.values()
            for port in (cell.w, cell.e)
            if port is not None and port.pin is not None
        }
        # The wire that a ground row brings to each earth pin. A tail draws the others there.
        rowed = {
            port.pin: port.wire
            for cell in self.pen.glyphs.values()
            if cell.glyph is not None and self.glyphs[cell.glyph].kind == "pin"
            if (port := cell.w) is not None and port.pin is not None
        }
        tailed = {pin for pin, wire in rowed.items() if self._tail({pin}, wire)}
        first: dict[tuple[str, str], int] = {}
        order = sorted(range(len(self.glyphs)), key=lambda i: (self.glyphs[i].track, i))
        for i in order:
            glyph = self.glyphs[i]
            if glyph.kind in ("part", "end", "source") and glyph.device is not None:
                for name in glyph.stubs:
                    first.setdefault((glyph.device, name), i)
        on: dict[NodeId | None, list[tuple[WireId, tuple[NodeId, ...]]]] = {}
        for wire in self.built.wires:
            # A bar on no point is on no stub's point (`BuiltWire.point`).
            if wire.point is not None and wire.id not in rowed.values():
                on.setdefault(wire.point, []).append(
                    (wire.id, wire.drawn or (wire.start, wire.end))
                )
        # The pin of a field box that the extension of each sensor's pin plugs into, such as
        # BX:0V for PX1:BU (`chained_cords`).
        lands = {pin: cords.lands for pin, cords in self.chains.items() if pin not in self.cords}

        def stub(
            glyph: int, name: Literal["earth", "return"], pins: tuple[Port, ...], to: Port
        ) -> Stub:
            """Return the stub from *pins* to *to*, whose ports list the wires between them.

            Each wire on the point of *to* with an end at a pin of *pins*
            is drawn by the stub, and so is one with an end at the pin of
            the field box that the pin's extension plugs into (*lands*).
            Only *to* names that pin, so only its port lists such a wire.
            `Stub.wire` is the smallest of them.
            """
            wires = {
                port.pin: tuple(w for w, ends in on.get(to.point, ()) if port.pin in ends)
                for port in pins
            }
            boxed = {at for port in pins if (at := lands.get(port.pin)) is not None}
            pins = tuple(replace(port, wires=tuple(sorted(wires[port.pin]))) for port in pins)
            every = tuple(
                sorted(
                    {w for each in wires.values() for w in each}
                    | {w for w, ends in on.get(to.point, ()) if not boxed.isdisjoint(ends)}
                )
            )
            return Stub(glyph, name, pins, replace(to, wires=every), every[0] if every else None)

        found: list[Stub] = []
        for device in self.built.devices:
            if device.drawn_as == "block":
                continue
            earthed, returned = first.get((device.tag, "earth")), first.get((device.tag, "return"))
            for entry, end in ends.get(device.tag, ()):
                if earthed is None:
                    break
                ports = self._ports(device, entry.pins, drawn - tailed)
                if ports:
                    to = Port(None, end.point, (end.pin,))
                    found.append(stub(earthed, "earth", ports, to))
            if returned is None:
                continue
            returns = self._ports(device, device.returns, drawn)
            for point in sorted({p.point for p in returns if p.point is not None}):
                ports = tuple(p for p in returns if p.point == point)
                screws = self.screws.lands(
                    [p.pin for p in ports if p.pin is not None], None, self.named_returns
                )
                # The stub runs through the box's pin, so the name at its end gives the pin
                # before the rail, such as "BX 0V / N", as it gives a terminal.
                boxed = sorted(
                    {at for p in ports if (at := lands.get(p.pin)) is not None} - set(screws),
                    key=str,
                )
                to = Port(None, point, (*boxed, *screws))
                found.append(stub(returned, "return", ports, to))
        return tuple(found)

    def _ports(
        self, device: BuiltDevice, names: tuple[str, ...], drawn: set[NodeId]
    ) -> tuple[Port, ...]:
        """Return a port for each pin of *names* on *device* that no cell draws.

        A pin that sits in a socket under the device's tag has the id of
        the socket's pin, as a wire to it has, such as a sensor's BU on the
        lead of its cordset.
        """
        return tuple(
            Port(pin, device.points.get(name))
            for name in names
            if (pin := PinId(device.tag, device.seated.get(name, name))) not in drawn
        )

    # ── Lookups ────────────────────────────────────────────────────────

    def _widest(self, item: _Body) -> int:
        """Return the most lines that any box of *item* runs on."""
        match item:
            case BuiltPower():
                own = sum(box(source, self.rails).lines for source in item.sources)
                return max([own, *(self._widest(each) for each in item.body)])
            case BuiltRow():
                own = header(item.items, self.rails).lines
                return max([own, *(self._widest(each) for each in item.body)])
            case BuiltEnd():
                return box(item.item, self.rails).lines

    def _outputs(self, source: BuiltItem, block: BuiltPower) -> list[BuiltItem]:
        """Return *source* of *block*, with each line of a named output as a source of its own.

        Each line of a drive's output "U,V,W" is a rail with its own name,
        as L1, L2 and L3 of a supply are. An output with no name on any line
        stays one part. Of the pins that the drawing names one by one, such
        as `PS1["+", "-"]`, each output of a supply is a source of its own
        (`_one_of_several`), and the others stay together. The line side of
        a breaker is on a rail too, but it is no output, so the lines run
        from the cells that draw it.

        An output part of a transformer, such as `T1.x1`, starts one of
        several lines of *block* as its pin `T1["X1"]` does. A symbol on
        each line would print its texts over the line beside it.
        """
        if self._is_part_of_several(source, block):
            assert isinstance(source, BuiltPartRef)
            pin = source.pins[0][0].pin
            assert isinstance(pin, PinId)
            return [replace(source, part=None, screw=pin.pin)]
        if isinstance(source, BuiltLines):
            split: list[BuiltItem] = []
            for named, run in groupby(
                source.places,
                lambda ref: (
                    isinstance(ref, BuiltBankRef)
                    or self._is_output(ref)
                    or self._one_of_several(ref, block)
                ),
            ):
                places = tuple(run)
                split += places if named else [BuiltLines(places)]
            return split
        if not isinstance(source, BuiltPartRef) or len(source.pins) < 2:
            return [source]
        points = [
            self.points.get(line[0].point)
            for line in source.pins
            if len(line) == 1 and line[0].point
        ]
        if not any(point is not None and point.origin == "rail" for point in points):
            return [source]
        return [replace(source, pins=(line,)) for line in source.pins]

    def _is_part_of_several(self, source: BuiltItem, block: BuiltPower) -> bool:
        """Say whether *source* is an output part with one pin and no name, on one of several lines of *block*.

        The outputs of a block device start at names (`_one_of_several`).
        """
        return (
            isinstance(source, BuiltPartRef)
            and source.part is not None
            and source.device not in self.blocks
            and [len(line) for line in source.pins] == [1]
            and source.pins[0][0].pin in self.outputs
            and not self._is_output(source)
            and sum(box(each, self.rails).lines for each in block.sources) > 1
        )

    def _is_output(self, ref: BuiltRef) -> bool:
        """Say whether *ref* is an output of a supply that has a name, such as `PS1["+"]`."""
        points = [
            self.points.get(at.point)
            for line in ref.pins
            for at in line
            if at.pin in self.outputs and at.point is not None
        ]
        return any(point is not None and point.origin == "rail" for point in points)

    def _one_of_several(self, ref: BuiltRef, block: BuiltPower) -> bool:
        """Say whether *ref* is one pin of a supply's output and starts one of several lines of *block*.

        Such a line starts at the name of its point, as the line of a named
        output and the return of a block do. A symbol of the supply on each
        line would print its tag and its reference on the line beside it.
        The figure of a block device says which output has which number, and
        `ferrule.grid.page` places the figure for these names too. A
        transformer is no block device. It starts at its pins, because no
        page would say which number is X1.
        """
        return (
            isinstance(ref, BuiltPartRef)
            and ref.device in self.blocks
            and len(ref.pins) == 1
            and any(ref in _parts(source) for source in block.sources)
            and any(at.pin in self.outputs for at in ref.pins[0])
            and sum(box(source, self.rails).lines for source in block.sources) > 1
        )

    def _supply(self, ref: BuiltPartRef | BuiltBankRef, block: BuiltPower) -> BuiltPoint | None:
        """Return the point whose name starts the lines from *ref*, or None when *ref* itself starts them.

        *ref* starts *block*. The output of a supply starts at the name of
        its rail. So does a bank, because each row from the bank passes a
        terminal of its own (`ferrule.grid.branches`). An output on no rail
        starts at the number of its point when the block has other lines
        beside it (`_one_of_several`), and a bank on no rail always does.
        """
        first = ref.pins[0][0] if ref.pins and len(ref.pins[0]) == 1 else None
        point = self.points.get(first.point) if first and first.point else None
        if point is None or not point.name:
            return None
        if point.origin == "rail":
            return point
        return point if isinstance(ref, BuiltBankRef) or self._one_of_several(ref, block) else None

    def _on(
        self,
        item: object,
        point: NodeId | None,
        inherited: dict[NodeId | None, _At],
        block: BuiltPower,
        line: int,
    ) -> _At | None:
        """Return the line outside *block* that its line number *line* goes on from, or None.

        *item* is the source of that line, and *point* is its point.

        A bank's line comes from its own terminals and bars, never from the line of another
        bank that happens to be on its point. So a block from a bank goes on
        from the line of that bank that a block outside it draws, though a block from another
        bank stands between. Otherwise it goes on from the line on its point of the block just
        outside it, unless that line is another bank's: it leaves a terminal of another bank,
        or starts at a name of another bank's rail. The build must also join the bank to that
        line (`_meets`). Any other block goes on from the line on its point, when that line can
        draw the wires of the block (`_draws`). So does one from a bank that no wire ends at,
        when no block outside it draws a line of the bank.
        """
        at = inherited.get(point)
        if isinstance(item, BuiltBankRef):
            bank = BankId(item.device, item.part)
            own = self.bank_lines.get(bank)
            if own is not None and own.point == point:
                return own
            if at is None or not self._meets(at, BuiltPinAt(bank, point)):
                return None
            if not self._bare(item):
                return at if self._banks(at) <= {bank} else None
        firsts = _firsts(block.body, block.sources, line)
        return at if at is not None and self._draws(at, firsts) else None

    def _banks(self, at: _At) -> set[BankId]:
        """Return the banks whose line *at* is: the bank of its rail's name, and of each screw it leaves."""
        found = {bank for pin in at.pins if (bank := self.screws.bank_of.get(pin)) is not None}
        return found | ({at.bank} if at.bank is not None else set())

    def _bare(self, ref: BuiltBankRef) -> bool:
        """Say whether each line of *ref* leaves a bank that no wire ends at (`Screws.bare`)."""
        return bool(ref.pins) and all(line and self.screws.bare(line[0].pin) for line in ref.pins)

    def _cell_pins(self, ref: BuiltRef) -> list[NodeId]:
        """Return the pins that the cells of *ref* draw: the first and the last of each line."""
        return [pin.pin for line in ref.pins for pin in line[:1] + line[1:][-1:]]

    def _terminal(self, ref: BuiltRef) -> bool:
        """Say whether *ref* is drawn as a terminal: a terminal, a bank, a core or a screw."""
        return ref.device in self.strips or ref.part is None

    def _through(self, ref: BuiltRef, line: tuple[BuiltPinAt, ...]) -> bool:
        """Say whether *line* runs through a part of a block device, in at one pin and out at another."""
        return ref.device in self.blocks and ref.part is not None and len(line) > 1

    def _sharing(self, ref: BuiltRef, line: tuple[BuiltPinAt, ...]) -> bool:
        """Say whether *line* of *ref* enters at a pin of `several` and the row brings a wire into it."""
        return self._through(ref, line) and line[0].pin in self.several and line[0].wire is not None

    def _drawn_above(self, ref: BuiltRef, line: tuple[BuiltPinAt, ...], track: int) -> bool:
        """Say whether a row above draws the wire that *line* of *ref*, on *track*, brings into its first pin.

        Only a pin that the headers of several parts of a block device
        take a line in at counts (`several`). It asks and claims nothing
        (`_brings` claims).
        """
        if not self._sharing(ref, line):
            return False
        return self.brought.get((line[0].pin, line[0].wire), track) != track

    def _brings(self, line: tuple[BuiltPinAt, ...], track: int) -> bool:
        """Say whether *line*, on *track*, draws the wire into its first pin, and claim the wire if no line has.

        The walk meets the rows from the top down, so the first line that
        claims a wire into a pin draws it, and no other line does. Asking
        again from that line's track gives the same answer. A shared pin
        of a block device draws its wire once (`_part`), and the pre-made
        cables of a pin go on the line that draws its wire (`_into`).
        """
        first = line[0]
        if first.wire is None:
            return True
        return self.brought.setdefault((first.pin, first.wire), track) == track

    def _away(self, ref: BuiltItem | None) -> bool:
        """Say whether another item of the sheet, or a name, draws each terminal of *ref*, a part of a header or an end (`Claims`)."""
        if not isinstance(ref, BuiltPartRef | BuiltBankRef) or not ref.pins:
            return False
        if id(ref) in self.replaced:
            return True
        found = [self.claims.at(ref, i) for i in range(len(ref.pins))]
        return all(claim is not None and not claim.draws for claim in found)

    def _quiet(self, item: _Body) -> bool:
        """Say whether *item* draws nothing, and note each load, sense, feed and block in it that does.

        A load, a sense or a feed draws nothing when other items draw each
        terminal that it names (`_away`). A block draws nothing when each
        item of its body draws nothing, so it leaves no rail and no `ret=`
        name alone on a track. A row always draws.
        """
        if isinstance(item, BuiltEnd):
            inside = [self._away(ref) for ref in _parts(item.item)]
        else:
            inside = [self._quiet(each) for each in item.body]
        if isinstance(item, BuiltRow) or not inside or not all(inside):
            return False
        self.quiet.add(id(item))
        return True

    def _symbol(self, ref: BuiltRef) -> str:
        if ref.device in self.cables:
            return "core"
        if self._terminal(ref):
            return "terminal"
        return self.symbols.get((ref.device, ref.part), BOX)

    def _number(self, point: NodeId | None) -> str | None:
        found = self.points.get(point) if point is not None else None
        return found.name if found is not None else None

    def _point_of(self, ref: _Ref) -> NodeId | None:
        match ref:
            case BuiltRailRef():
                return self.rails.get(ref.name)
            case BuiltPointRef():
                return ref.points[0] if ref.points else None
            case BuiltPartRef() | BuiltBankRef():
                return ref.pins[0][0].point if ref.pins and ref.pins[0] else None

    def _output(self, ref: _Ref) -> PinId | None:
        """Return the first pin of a supply output that *ref* names, or None."""
        if not isinstance(ref, BuiltPartRef):
            return None
        pins = (at.pin for line in ref.pins for at in line)
        return next((pin for pin in pins if isinstance(pin, PinId) and pin in self.outputs), None)

    def _outlets(self, glyph: Glyph) -> tuple[NodeId, ...]:
        """Return each output that *glyph* cites the other end of (`Glyph.outlets`)."""
        if glyph.outlets:
            return glyph.outlets
        cells = [self.pen.glyphs[at] for at in cells_of(glyph)]
        pins = [pin for cell in cells for p in cell.ports for pin in (p.pin, *p.names)]
        pins.append(glyph.output)
        number = self.sheet.number
        found = [pin for pin in pins if pin is not None and self.outlets.elsewhere(number, pin)]
        return tuple(dict.fromkeys(found))

    def _bar(self, ref: _Ref) -> frozenset[NodeId] | None:
        """Return the jumper bars (`Screws.one`) of `ret=` *ref*, or None when it is on no strip."""
        if isinstance(ref, BuiltPartRef | BuiltBankRef) and ref.device in self.strips:
            return frozenset(self.screws.one(pin.pin) for line in ref.pins for pin in line)
        return None

    def _strip(self, ref: _Ref) -> str | None:
        """Return the tag of the strip that `ret=` *ref* names a terminal or a bank of, or None."""
        named = isinstance(ref, BuiltPartRef | BuiltBankRef) and ref.device in self.screws.terminals
        return ref.device if named else None

    def _ret_name(self, ref: _Ref, body: tuple[_Body, ...]) -> tuple[str, frozenset[NodeId]]:
        """Return the name of the right rail that `ret=` names as *ref*, and the screws that it gives."""
        match ref:
            case BuiltRailRef():
                return ref.name, frozenset({RailId(ref.name)})
            case BuiltPointRef():
                text = " ".join(t for t in (ref.name, self._number(self._point_of(ref))) if t)
                return text, frozenset()
            case BuiltPartRef() | BuiltBankRef():
                point = self._point_of(ref)
                name = self._number(point)
                if not name:
                    return ref.text, frozenset()
                if isinstance(ref, BuiltBankRef):
                    self.named_returns |= {pick.terminal for pick in ref.picks}
                elif ref.device in self.strips:
                    self.named_returns |= {pin.pin for line in ref.pins for pin in line}
                if isinstance(ref, BuiltBankRef) or self._strip(ref):
                    # Each line to the rail passes its own terminal, so the name gives none.
                    return f"{ref.device} / {name}", frozenset()
                return self.screws.rail(ref, point, name, body)


# The kind of `Range` that each kind of block, row and end is.
_KINDS: dict[str, Literal["block", "row", "end"]] = {
    "power": "block",
    "wire": "row",
    "load": "end",
    "sense": "end",
    "feed": "end",
}


# ── Spare cores ────────────────────────────────────────────────────────


def _capsule_notes(
    found: Grid, cable: _Cable, look: tuple[str, str | None], notes: tuple[BuiltNote, ...]
) -> Grid:
    """Return *found* with *notes* over the first capsule of *cable*, from the top down.

    When no core of the cable has room for a capsule, as on the second line
    of a row, the cores with a note stand as spares in a capsule of their
    own (`_spared`), and the notes stand over it.
    """

    def first() -> int | None:
        held = [
            (g.track, g.column, index)
            for index, g in enumerate(found.glyphs)
            if (g.device, g.cable) == cable and g.symbol in CAPSULES
        ]
        return min(held)[2] if held else None

    at = first()
    if at is None:
        found = _spared(found, cable, look, tuple(core for note in notes for core in note.cores))
        at = first()
    if at is None:
        return found
    glyphs = list(found.glyphs)
    glyphs[at] = replace(glyphs[at], notes=tuple(note.printed for note in notes))
    return replace(found, glyphs=tuple(glyphs))


def _spared_under(found: Grid, cable: _Cable, spares: tuple[str, ...]) -> Grid | None:
    """Return *found* with the spare cores *spares* of *cable* under a capsule of it, or None.

    The spares stand under the first capsule of the cable, from the top
    down, that has room under its last track. The spares of another
    cable may stand on the tracks under it already, and then the spares
    of this cable stand beside them, on those tracks, with nothing on
    them in the capsule's column (`_spare_room`). The composer adds
    a track for each spare that these tracks leave over, under the last
    of them. No glyph may have lines both on that track and on the track
    below, and no line may go down from its cell in the capsule's
    column. The spares then join the capsule as its last lines. None
    means that no capsule of the cable has such room.
    """
    held = sorted(
        (g.track, g.column, index)
        for index, g in enumerate(found.glyphs)
        if (g.device, g.cable) == cable and g.symbol in CAPSULES
    )
    for track, column, index in held:
        last = track + found.glyphs[index].lines - 1
        free = _spare_room(found, last, column, len(spares))
        if free == len(spares) or _room(found, last + free, column):
            found = _beside(found, last, column, spares[:free], index)
            if free == len(spares):
                return found
            return _added(found, last + free, column, spares[free:], index)
    return None


def _spared(
    found: Grid, cable: _Cable, look: tuple[str, str | None], spares: tuple[str, ...]
) -> Grid:
    """Return *found* with the spare cores *spares* of *cable*, each on a track of spares.

    *look* is the symbol and the description of the cable's capsule.

    The spares stand under a capsule of the cable when one has room
    (`_spared_under`). Otherwise they stand in a capsule of their own in
    the column of the topmost capsule or lone core of the cable, under
    the first track below it that has room and ends every row around it.
    That capsule prints the tag too. So a capsule crosses no line, and no
    spare stands on a line.
    """
    under = _spared_under(found, cable, spares)
    if under is not None:
        return under
    held = sorted(
        (g.track, g.column, index)
        for index, g in enumerate(found.glyphs)
        if (g.device, g.cable) == cable and g.symbol in CAPSULES
    )
    held += sorted(
        (g.track, g.column, index)
        for index, g in enumerate(found.glyphs)
        if (g.device, g.cable) == cable and g.symbol == "core"
    )
    if not held:
        return found
    track, column, index = min(held)
    first = track + found.glyphs[index].lines - 1
    after = next(
        t
        for t in range(first, len(found.tracks))
        if _room(found, t, column) and _ends_rows(found, t)
    )
    like = replace(
        found.glyphs[index],
        symbol=look[0],
        description=look[1],
    )
    return _added(found, after, column, spares, None, like)


def _spare_room(found: Grid, track: int, column: int, most: int) -> int:
    """Return how many tracks under *track* hold spares only and nothing in *column*, up to *most*.

    The spares of another cable stand on such a track, so the spares of
    this cable can stand beside them under their own capsule.
    """
    free = 0
    while free < most:
        under = track + free + 1
        held = [cell for (t, _), cell in found.cells.items() if t == under]
        if (
            under >= len(found.tracks)
            or (under, column) in found.cells
            or not any(_spare_cell(found, cell) for cell in held)
            or not all(
                _spare_cell(found, cell) or (cell.token, cell.sides) == ("wire", "NS")
                for cell in held
            )
        ):
            break
        free += 1
    return free


def _spare_cell(found: Grid, cell: Cell) -> bool:
    """Say whether *cell* is the cell of a spare core of a capsule."""
    if cell.glyph is None:
        return False
    glyph = found.glyphs[cell.glyph]
    return (cell.line or 0) >= glyph.lines - len(glyph.spares)


def _beside(found: Grid, last: int, column: int, spares: tuple[str, ...], index: int) -> Grid:
    """Return *found* with *spares* under track *last* in *column*, as the last lines of capsule *index*.

    The tracks under *last* hold spares of other cables already
    (`_spare_room`), so no track is added.
    """
    if not spares:
        return found
    capsule = found.glyphs[index]
    cells = dict(found.cells)
    for k in range(len(spares)):
        cells[last + 1 + k, column] = Cell("screw", "", glyph=index, line=capsule.lines + k)
    glyphs = list(found.glyphs)
    glyphs[index] = replace(
        capsule,
        lines=capsule.lines + len(spares),
        pins=capsule.pins + ((None, None),) * len(spares),
        parts=capsule.parts + spares,
        spares=capsule.spares + spares,
    )
    return replace(found, cells=cells, glyphs=tuple(glyphs))


def _room(found: Grid, track: int, column: int) -> bool:
    """Say whether tracks can be added under *track*, with nothing in *column* on them.

    No glyph may have lines on *track* and on the track below, and no line
    may go down from the cell of *track* in *column*.
    """
    if any(not g.across and g.track <= track < g.track + g.lines - 1 for g in found.glyphs):
        return False
    cell = found.cells.get((track, column))
    return cell is None or cell.south is None


def _lane_room(found: Grid, track: int, left: int, right: int) -> bool:
    """Say whether tracks can be added under *track*, with nothing on them from column *left* to column *right*.

    No glyph may have lines on *track* and on the track below, and no line
    may go down from a cell of *track* in those columns.
    """
    if any(not g.across and g.track <= track < g.track + g.lines - 1 for g in found.glyphs):
        return False
    return all(
        (cell := found.cells.get((track, c))) is None or cell.south is None
        for c in range(left, right + 1)
    )


def _ends_rows(found: Grid, track: int) -> bool:
    """Say whether every row and end that holds *track* ends on it."""
    return all(
        r.stop == track + 1 for r in found.ranges if r.kind != "block" and r.track <= track < r.stop
    )


def _added(
    found: Grid,
    after: int,
    column: int,
    spares: tuple[str, ...],
    index: int | None,
    like: Glyph | None = None,
) -> Grid:
    """Return *found* with a track for each of *spares* under track *after*, in *column*.

    Each line that goes down from a cell of *after* goes on through the
    tracks, as an upright wire. With *index*, the spares join that
    capsule as its last lines. Without it, they are a capsule of their
    own, of the cable of *like*.

    When every row and end that holds *after* ends on it, each spare is a
    row of its own beside them, so that a page cut can end between two
    spares (`ferrule.grid.cut`), and each piece prints the tag. Otherwise
    the spares are part of the row that holds *after*, and so is each
    block that holds it.
    """
    n = len(spares)

    def at(track: int) -> int:
        return track if track <= after else track + n

    cells = {(at(t), c): cell for (t, c), cell in found.cells.items()}
    runs = dict(found.runs)
    for (t, c), cell in found.cells.items():
        if t == after and cell.south is not None:
            for k in range(1, n + 1):
                cells[after + k, c] = Cell("wire", "NS", south=cell.south)
            for wire in cell.south.wires:
                runs[wire] = runs.get(wire, 0) + n
    glyphs = [replace(g, track=at(g.track)) for g in found.glyphs]
    if index is None:
        assert like is not None
        index = len(glyphs)
        glyphs.append(
            replace(
                like,
                kind="core",
                track=after + 1,
                lines=0,
                pins=(),
                part=None,
                parts=(),
                stubs=frozenset(),
                plugs=(),
            )
        )
    capsule = glyphs[index]
    for k in range(n):
        cells[after + 1 + k, column] = Cell("screw", "", glyph=index, line=capsule.lines + k)
    glyphs[index] = replace(
        capsule,
        lines=capsule.lines + n,
        pins=capsule.pins + ((None, None),) * n,
        parts=capsule.parts + spares,
        spares=capsule.spares + spares,
    )
    apart = _ends_rows(found, after)
    holds = [r for r in found.ranges if r.track <= after < r.stop]
    ranges: list[Range] = []
    for r in found.ranges:
        if r.track > after:
            ranges.append(replace(r, track=r.track + n, stop=r.stop + n))
        elif r in holds and (r.kind == "block" or not apart):
            ranges.append(replace(r, stop=r.stop + n))
        else:
            ranges.append(r)
    if apart and holds:
        rows = [r for r in holds if r.kind != "block"]
        outer = min(rows or holds, key=lambda r: r.depth)
        depth = outer.depth + (0 if rows else 1)
        ranges += [
            Range("row", after + 1 + k, after + 2 + k, depth, outer.file, outer.line)
            for k in range(n)
        ]
    # The spares of a capsule of their own start a row, so the tag over them has room.
    added = (Track("row" if like is not None else "line"), *(Track("line"),) * (n - 1))
    tracks = (*found.tracks[: after + 1], *added, *found.tracks[after + 1 :])
    problems = tuple(replace(p, track=at(p.track)) for p in found.problems)
    return replace(
        found,
        tracks=tracks,
        cells=cells,
        glyphs=tuple(glyphs),
        ranges=tuple(sorted(ranges, key=lambda r: (r.track, r.depth))),
        problems=problems,
        runs=runs,
    )


def _entry(found: Box, line: int) -> tuple[BuiltRef, tuple[BuiltPinAt, ...]] | None:
    """Return the part that line *line* enters *found* at, with the pins of its line, or None.

    The value is None when the line enters a name or a split. It is also
    None when a group names fewer places than *found* has lines. The
    build reports that group as a mistake, and the grid still draws it.
    """
    match found.kind:
        case "series":
            return _entry(found.boxes[0], line) if found.boxes else None
        case "group" if line >= len(found.boxes):
            return None
        case "part" | "group":
            place = found.boxes[line] if found.kind == "group" else found
            at = 0 if found.kind == "group" else line
            ref = place.item
            if isinstance(ref, BuiltPartRef | BuiltBankRef) and at < len(ref.pins):
                return ref, ref.pins[at]
            return None
        case _:
            return None


def _enters(found: Box, line: int) -> set[NodeId]:
    """Return the points of the pins that line *line* can enter *found* at."""
    match found.kind:
        case "part" | "group":
            point = found.ins[line] if line < len(found.ins) else None
            return {point} if point is not None else set()
        case "name":
            point = found.outs[line] if line < len(found.outs) else None
            return {point} if point is not None else set()
        case "series":
            return _enters(found.boxes[0], line) if found.boxes else set()
        case "parallel":
            return {
                point
                for k, branch in enumerate(found.boxes)
                for point in _enters(branch, branch_line(found, k, line))
            }


def _again(line: object, source: object) -> bool:
    """Say whether *line* is a name to put for source number *source* of a block."""
    return isinstance(line, tuple) and line[0] == source


def _key(source: _Ref | _Pin, point: NodeId | None) -> _Shared:
    """Return the key under which two blocks share a line.

    The key is the name of a rail, or the id of the point of any other
    source. A rail's name is text and a point's id is not, so the two kinds
    of key are never equal.
    """
    return source.name if isinstance(source, BuiltRailRef) else point


def _rail_names(block: BuiltPower) -> tuple[str, ...] | None:
    """Return the names of the rails that *block* starts from, or None when it starts from anything else."""
    if all(isinstance(source, BuiltRailRef) for source in block.sources):
        return tuple(source.name for source in block.sources if isinstance(source, BuiltRailRef))
    return None


def _started(item: _Body) -> list[BuiltPointRef]:
    """Return the `as` name of each point that a block in *item* starts from, at any depth."""
    if isinstance(item, BuiltEnd):
        return []
    found = [name for each in item.body for name in _started(each)]
    if isinstance(item, BuiltPower):
        found += [s for s in item.sources if isinstance(s, BuiltPointRef) and s.name]
    else:
        found += [name for each in item.items for name in _named(each)]
    return found


def _returned(item: _Body) -> set[BuiltPointRef]:
    """Return the `as` name that each `ret=` in *item* names, at any depth."""
    if isinstance(item, BuiltEnd):
        return set()
    found = {name for each in item.body for name in _returned(each)}
    if isinstance(item, BuiltPower) and isinstance(item.ret, BuiltPointRef) and item.ret.name:
        found.add(item.ret)
    return found


def _named(item: BuiltItem) -> list[BuiltPointRef]:
    """Return the `as` names in a header item, at any depth."""
    match item:
        case BuiltPointRef():
            return [item] if item.name else []
        case BuiltBranches():
            return [name for each in item.items for name in _named(each)]
        case _:
            return []


def _ends(item: _Body) -> list[BuiltEnd]:
    """Return each load, sense and feed in *item*, at any depth."""
    if isinstance(item, BuiltEnd):
        return [item]
    return [end for each in item.body for end in _ends(each)]


def _entries(item: BuiltItem, line: int | None = None) -> list[BuiltPinAt]:
    """Return the pins that line *line* from the left enters *item* at, before any name in it.

    Return those of every line when *line* is None.
    """
    match item:
        case BuiltBranches(kind="and"):
            return next((_entries(each, line) for each in cutting(item.items)), [])
        case BuiltBranches():
            return [pin for each in item.items for pin in _entries(each, line)]
        case _:
            found = [each for ref in _parts(item) for each in ref.pins]
            return [each[0] for i, each in enumerate(found) if each and line in (None, i)]


def _firsts(body: Sequence[_Body], sources: tuple[BuiltItem, ...], line: int) -> list[BuiltPinAt]:
    """Return the pins that line *line* of a block from *sources* can enter *body* at.

    They are those of its ends and of the first item of each row. A block
    in *body* from the same *sources* shares the line. Any other block
    asks for a line of its own (`_Composer._on`), so its pins are left
    out.
    """
    found: list[BuiltPinAt] = []
    for item in body:
        match item:
            case BuiltEnd():
                found += _entries(item.item, line)
            case BuiltRow() if inside := cutting(item.items):
                found += _entries(inside[0], line)
            case BuiltRow():
                found += _firsts(item.body, sources, line)
            case BuiltPower() if item.sources == sources:
                found += _firsts(item.body, sources, line)
    return found


def _joins(found: Box) -> list[Box]:
    """Return each `Or` in *found*, at any depth."""
    inside = [place for each in found.boxes for place in _joins(each)]
    return [found, *inside] if found.kind == "parallel" else inside


def _names(source: object) -> frozenset[BuiltPointRef]:
    """Return the `as` name of *source*, which starts a line, or nothing for any other source."""
    named = isinstance(source, BuiltPointRef) and source.name is not None
    return frozenset({source}) if named else frozenset()


def _sorted(names: Iterable[BuiltPointRef]) -> list[BuiltPointRef]:
    """Return *names* in the order of their texts, then of their points, then of their rows."""
    return sorted(names, key=lambda name: (name.name or "", name.points, name.row))


def _drawn(item: _Body) -> list[BuiltRef]:
    """Return each part reference that *item* draws, in its headers, its sources and its ends, at any depth."""
    if isinstance(item, BuiltEnd):
        return _parts(item.item)
    heads = item.sources if isinstance(item, BuiltPower) else item.items
    found = [ref for each in heads for ref in _parts(each)]
    return found + [ref for each in item.body for ref in _drawn(each)]


def _rows(item: _Body) -> list[BuiltRow]:
    """Return each row in *item*, at any depth."""
    if isinstance(item, BuiltEnd):
        return []
    found = [row for each in item.body for row in _rows(each)]
    return [item, *found] if isinstance(item, BuiltRow) else found


def _parts(item: BuiltItem) -> list[BuiltRef]:
    """Return each part reference in a header item, at any depth."""
    match item:
        case BuiltPartRef() | BuiltBankRef():
            return [item]
        case BuiltLines():
            return list(item.places)
        case BuiltBranches():
            return [ref for each in item.items for ref in _parts(each)]
        case _:
            return []


def _pin_name(pin: NodeId) -> str:
    """Return the name that a glyph prints at *pin*: the pin, the marking or the core, else the whole id."""
    match pin:
        case PinId(_, name) | TerminalId(_, name) | BankId(_, name) | CoreId(_, name):
            return name or str(pin)
        case RailId() | SupplyId():
            return str(pin)
        case _:
            assert_never(pin)
