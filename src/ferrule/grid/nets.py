"""Read what a grid connects, and compare it with the wires of the built project.

`nets(grid)` joins cells by the one local rule of `ferrule.grid.cells`: two
cells side by side are joined when each has the side that faces the other
open, and `groups()` says which sides a token joins inside its cell. Every
name and arrow of one point is one net too, because that is what a name
means to a reader. A stub is one net with the names of its point, for the
same reason. Nothing here reads a coordinate, a text or a shape.

`check(grid, built, sheet)` returns what is wrong with a sheet of one page.
`check_pages(pages, built, sheet)` does the same for a sheet that
`ferrule.grid.cut` cut into pages. It joins the cells of each page by
itself. Then every name, arrow and stub of one point is one net over all
the pages, because a reader follows a name from page to page.

The arrow and the name that a page cut puts on a line are the exception.
The two are one line: the check joins the arrow with the name that
answers it on the next page, and with nothing else. Neither is a name of
its point to the rules below, so the pages must draw every name and
arrow that the sheet draws as one page. Each fault is one of these:

- "short": a net that holds pins or names of two points.
- "undrawn": something that the sheet asks for and the page does not
  draw. The rules below say what a sheet asks for.
- "loose": an open side with no open side facing it, or an open side
  that no net of its cell joins, such as a line into a part from above.
  A row's line ends at a symbol or at a name, and never in the air. So a
  pin on a point with a wire is "loose" too when no line leaves a cell of
  the pin for another port:
  - Each pin of a part that a line leaves needs such a line. A drawing can
    name one contact twice, which the build reports. One line then draws
    the wire, and the other cell of the pin needs none.
  - A terminal or a core needs one when the row goes on from it. A row
    goes on when the next pin has a wire from the terminal or from
    another terminal of its bar. A block in the row can start at the `as`
    name of the row. The block goes on from the row's line, so the next
    pin can be one of the block. A row with no body also goes on to its
    `as` name, and so does a row whose `as` name is used by a `ret=` or
    by a block outside the row. Otherwise the page can leave the name
    out. The terminal at the end of a branch of an `Or`
    needs a line too when a wire joins it to the end of another branch.
    A row can reach that terminal along the bar from another terminal.
    That other terminal then needs a line too. A terminal and a core have
    one port, so the line at the W side is the line that comes in, and it
    is not enough. So the symbol where the line of a feed ends is not
    enough for a row that goes on from the terminal. The
    line can also leave a name that gives the terminal, such as
    "TB-1 / P", when it leads to that next pin. When the line leaves a name
    of another terminal of the bar, the check reports "strayed". It then
    does not also report the symbol where the feed ends as "loose".
  - A row can end at a terminal with nothing after it, as when the only
    block in its body starts at another rail. That terminal needs no line.
  - A line may end at a terminal of a jumper bar, as at a feed, when the
    row goes on from another terminal of the bar. The wire into the next
    pin starts at that other terminal, or the row names that terminal next.
    The page then has to draw it with a line that comes to it and a line
    that leads on.
  - An `as` name that stands in a row needs a line at one of its cells.
- "false": a stretch of line that the build has no wire for. A stretch
  is the wire cells that are joined with no pin between them.
- "misnamed": a port that names the wrong wire for its line. The build
  brings another wire into the pin of a W port, or the wire that a port
  lists has no end there. A W port that names no wire is "misnamed" too
  when its line leads to the other end of a wire into the pin. So is a name
  or an arrow that cites the wrong output.
- "join": a wire cell with four open sides. Where two lines cross, the
  cell is a crossing, so a reader never takes a crossing for a join.
- "continued": an arrow where a line goes on to another page, or a name
  where a line comes from one, that the other page does not answer. The
  rules for the two follow the list of what a sheet asks for.
- "unplaced": a terminal symbol for a terminal that the build did not
  place on the sheet.
- "unlisted": a port claims a wire that its list of drawn ends omits.
- "repeated": a wire that the sheet draws twice. Two cells bring it in, or
  one line leaves two symbols of a terminal or a core. Two device pins that
  share the lead of a wire can each draw it. The power line of a `ret=` at a
  strip, such as "TB / N", stands for the bars and is no wire. So several
  returns can each pass a symbol of one terminal before it. When a pin is on
  the power line itself, the wire from the pin to a terminal of the strip has
  not passed the symbol of the terminal, and the terminal is "undrawn" there.
  When several returns join before one symbol, the fault is "misjoined".
- "strayed": the line of a device's wire ends at the wrong terminal of the
  right jumper bar. The rule follows the rules for a stretch.
- "misjoined": the line of a ground row that runs up to the wrong symbol
  (`Glyph.joins`). The symbol is of the device of the earth pin, it has an
  earth pin, and it stands over the end of the line with nothing between.
  One line comes to its earth pin, and a stub there is a line too.
- "misplaced": a wire that passes through the window of a sensor and runs
  outside its loops, or a wire inside a loop that does not pass there.
- "twice": a second symbol for one terminal on the sheet. A block that
  starts at a bank can have a symbol of its own for the terminal. The rules
  for terminal symbols follow the rules for a page cut.

A sheet asks its pages for each of these. It asks for no name and no pin
of the source of a block that starts no line, because `check_pages()`
reads the build through `ferrule.grid.started`, and through
`ferrule.grid.joined` where the rows of the pages are joined:

- A cell for each pin that a header, a `load()`, a `sense()` or a
  `feed()` names: the first and the last pin of each line of a part, and
  the first terminal of a bank. The name that a row starts at, such as
  "TB-1 / P", stands for the terminal. A bank that no wire ends at asks for
  none, and a block that only feeds such banks asks for nothing.
- A glyph with a cell for each part that a header or an end names. A part
  that the sheet names twice needs two glyphs. The rule for a cell of each
  pin asks for the terminals and the cores, because a sheet draws each of
  them once. A full bank needs a symbol for each wire that an item brings
  to it, and one for each item that brings no wire.
- The loop of each window that a wire passes through
  (`BuiltWindow.wires`). Each of these wires runs along a link inside a
  loop of the window, and no other wire does.
- For each wire that the build brings into the first pin of a line of
  such a part, a W port of that pin whose `Port.wire` is that wire. No
  W port of the pin names another wire. A W port of the pin can name no
  wire when its line does not lead to the other end of such a wire, or
  when the line comes from a name of the pin, such as "TB-1 / P". A
  second drawing of a pin can start a row with no line into it. The line
  between an overload and the contactor that it is mounted on is no wire,
  though another contactor is wired to the same pin. The place where a
  wire lands past a pin's pre-made cables, such as a ZIPLink module's
  terminal, can name no wire either (`BuiltDevice.cords`). The page draws
  that terminal after the cable's core, and the wire there leaves it.
  The composer draws a wire into a shared pin of a
  block device once on the sheet. The other lines into that pin have no W
  port.
- A cell for each core of the ZIPLink cable of a card's pin that a row of
  the sheet names (`drawn_cords`, `row_pins`, `_cores_undrawn`). A
  cordset draws no core.
- A cell for each free pin of such a cable, and for the module terminal
  and the card's pin that it is tied to, on the sheet that draws free
  pins (`BuiltFreePins`). A free pin with a wire at its terminal needs a
  name of its point on its net too. When only the free pin draws the
  wire, a name on the net lists the wire's far end, such as "LS2 14 / 3"
  (`Screws.lands`).
- The name of the bank that a block starts at, such as "TB / P", when a row
  leaves the rail of the bank (`users`). The name of a full bank
  lists only the rail, so the check doesn't ask for it.
- A cell for the pin that each other line of a block starts at, or a name that
  gives the pin. A block that starts at the output of a supply is the
  exception, because the name of the output's rail stands for it. The
  sheet then asks for the pin or that name. The wires that leave
  the pin do not ask for it alone: a name of its point would hold them.
- A name for each rail that a block starts from, when a row or an end
  starts there. The rail of a `ret=` needs a name only where a load
  returns to it. The rule for Return pins asks for that name.
- A line from each name at the head of a block, when the build has no error.
  An arrow from another sheet can stand there with no line.
- An earth mark for each row that ends on an earth rail, as with
  `feed(PE)`. The check reads the wire into the rail on the point of the
  row's line, as the composer does (`ferrule.grid.grounds`).
- An arrow for each `as` name of the sheet that a block of another sheet
  starts from.
- For each output that a load's symbol draws and a wire lands on, such as X1
  of a transformer (`ferrule.grid.outlets`), a cell of the pin at the load,
  on a net with a name of its point. The name is an arrow that cites the
  output when another sheet draws the output (`Glyph.outlets`). The arrow
  stands on the net of that output. Each wire of the output that this sheet
  doesn't draw whole runs along the line from the pin to the name
  (`Outlet.wires`). Its other end can be on this sheet too, such as a terminal
  that a block starts from, and the sheet needs no line between the two.
- For each output that this sheet draws and another sheet has the symbol of, a
  name or a symbol that cites the output. Each name and each symbol cites
  the outputs that it stands for, and no other.
- A net that joins the Return pin of each load with a name of the pin's
  point.
- For a Return pin with an odd return, such as
  `.pin("X2", And(~K1, DC_0V))`:
  - A glyph and a cell for each contact, as for a part of a header. A
    load that has the Return pin on two lines draws the contacts once.
  - A net that holds both ends of the wire into each contact.
  - A net that joins the pin after the last contact with a name of that
    pin's point. It holds both ends of each wire that a declaration lands
    on that pin. The page has such a net at one cell of that pin for
    each odd return that ends on it, right of the column where the rows
    end. A drawing can name the same contact a second time, which the
    build reports, and those other cells of the pin need no such net.
- The first cell that brings in a wire (`Port.wire`) has it in `Port.wires`
  too, and no other cell brings it in. The net of a port holds both ends of
  each wire in `Port.wires`. A port of a stub counts too.
- The line of each wire that the build draws on the sheet
  (`drawing_sheets`). The rows of the sheet draw it (`BuiltWire.sheets`),
  or only a free pin that the sheet draws does (`BuiltFreePin.alone`).
  The sheet does not ask for the links of a jumper bar.
- Something that feeds each terminal of a jumper bar that a page draws.
  One of these feeds it:
  - A pin with a wire into the bar, at the other end of the line.
  - A name of the terminal's point on the line, when the line leaves the
    name.
  - The name that the line of a Return pin ends at, such as "0V". A wire
    has to come into the bar from what the name gives. When the name gives
    no pin, the wire has to come from a rail.
  - Another terminal on the line, when something feeds that one. It can
    be a terminal of no bar. A row from TB:5 to TB:1 can stand for the
    wire TB:1>TB:5.
  - The header of a block that starts at the terminal.
- The line of each mounting that a row goes through, and the line through
  each core of a ZIPLink cable that the sheet draws (`BuiltProject.ties`).
  No wire stands for these lines. A row goes through a mounting when its
  line runs from one of the two pins to the other, as in `wire(C1, OL1)`
  with OL1 mounted on C1.

The check judges a line by its stretch (`Stretch`). A
stretch is the line between two ports, and it ends at every port. The net
of a port is not enough, because it goes on through a terminal and
through names, so a way round the missing line can hide it. A wire, a
mounting or a core is drawn in two cases:

- One stretch ends at both of its pins.
- The stretch at each pin ends at a name of the point.

The line into a W port that names a wire has to lead to the other end of
that wire, or to a name of its point. So an arrow after TB:1 does not
stand for the rail name before TB:1.

A jumper bar makes the terminals of its bank one place, as a `Joins` does
for the pins of a device, and a comb makes the banks on its two sides one
place (`Screws.bar_of`). So a line to one terminal of a
bar stands for a line to any other terminal of that bar. A line at a bar
is "false" when no wire joins the bar to anything else on the line, and
every other port of the line gives a pin. The terminal list says which
terminal each wire lands on. The text of a name can give a strip and no
terminal, such as "TC / P". It stands for each terminal of TC on P, so a line
from it to a terminal of another strip needs a wire that joins one of those
to the bar of that terminal. The rules for terminal symbols still ask
for a symbol or a name of each terminal where the sheet puts the end of
a wire.

A head is a cell where a line gets its supply from off the row. It is the
name of a rail or of a point, an arrow from another sheet, or the pin that a
block starts from. The cell shows it (`_Lines.heads`): a line leaves the
cell, and no line runs into it at the W side. A name inside a row is a head
too, for the line that leaves it.

Each row that uses a bank starts at the rail, though the jumper bar can feed
its terminal with no wire from the rail to it. So a line from a head
is right at each terminal of a bar that the head feeds, whatever stands at
the head. Two terminals that are fed this way need no line between them. A
line between two terminals of one bar stands for the bar, also when it
passes terminals that the sheet does not draw.

The wire of a device in a row lands on one terminal, and a line has to
join the device to that terminal (`Screws.exact`). More lines to other
terminals of the bar are right. When the lines join the device only to
other terminals, the wire is "strayed". A name that gives a terminal counts
as that terminal, such as "TB-1 / P".

Any other name or arrow where a line ends feeds nothing, because the line
goes on from there to another place.

The plug pins whose wires land on one flying lead stay one place in this
rule, because a field box has one wire for the lead.

The sheet also asks for this:

- A cell or a stub for each earth pin and each Return pin of a device on
  one of the pages.

A page cut puts an arrow where a line leaves a page, and a name where the
line goes on. The glyph of the arrow is of the kind "onward", and the
glyph of the name is of the kind "from". The check asks each of them for
these:

- The arrow has one open side. It is N on the last track of its page, or
  W in the last column. The name has one open side. It is S on the first
  track of its page, or E in the first column.
- The glyph names the page that the line goes on to: the piece of the
  sheet below this one for an arrow under a column, and the piece right
  of it for an arrow at the end of a track (`Grid.piece`). A name names
  the piece above, or the piece to the left.
- That page has the other end of the line in the place that faces this
  one. For an arrow under a column, that is a name over the same column.
  For an arrow at the end of a track, that is a name at the start of the
  same track. The other end names this page, and it stands for the same
  point.
- The glyph stands for the point of its line, when the pins and the
  names on the line have a point.

So a line that a cut goes through has an arrow on the page before the cut
and a name on the page after. A side that a cut left open with no arrow
or name is "loose", because each page is read by itself.

A terminal symbol is the cell of a screw whose pin is a terminal of a
strip, a bank that a wire ends at because the bank had no terminal
left, or a core of a cable. The check reads the pins and the wires of
the cells, and no line. It asks three things of the terminal symbols of
a sheet:

- The build placed each one on the sheet. A terminal is placed there in
  any of these cases, and every other terminal symbol is "unplaced":
  - A row, a `ret=` or a `power()` of the sheet puts an end of a wire on
    the terminal (`BuiltWire.places`).
  - A row of the sheet names the terminal, or a block of the sheet
    starts at it.
  - A row of the sheet takes a wire from the terminal (`users`), also
    when the build places the wire on another sheet only.
  - The sheet draws a wire that ends at the terminal (`drawing_sheets`).
  - The terminal is tied to a free pin that the sheet draws.
  - A pre-made cable joins the terminal to a pin that the sheet names.

  A bank that a row names is placed only when a wire of the build ends
  at the bank. So a symbol of a bank that no wire ends at is "unplaced".
- Each terminal where a row, a `ret=` or a `power()` of the sheet puts
  an end of a wire has a symbol on one of the pages, or a name that
  gives the terminal, such as "TB-1 / P". Otherwise the terminal is
  "undrawn", with the wire in the text, as "TB:2, the end of
  TB:2>LS3:13". A terminal that a row names and no cell draws is
  "undrawn" by the rule for named pins already, so this rule leaves it
  out. The end of a jumper bar asks for neither, because the line
  between two terminals of the bar draws it. Neither does an end that
  the place of an `as` name puts on the sheet. The block draws an arrow
  there, and the rows of the other sheet draw the terminal. An `as` name
  in the header of a row, such as `wire(Or(X1, X2))`, stands for the
  terminals of its point too, because the page draws an arrow for the name.
  When a `ret=` or a block with a line starts from X1 too, the sheet asks
  for the terminal where the row of X1 ends. The line starts at its symbol.
  A wire can also join two terminals of one bar, and a row of another sheet
  that runs along the bar counts on it too. A sheet that does not name both
  ends then leaves an end to the sheet that names it.
- Each symbol of a terminal or a core draws the end of a wire that no
  other symbol of it draws, across all the pages. No two symbols of a
  terminal draw the end of one wire. The line of a mounting or a pre-made
  cable (`BuiltProject.ties`) counts too. A symbol is right when a wire of its
  own comes in there and ends at the terminal, whether a row, a feed or a
  return brings it. A bar is no such wire. Any other row shares a symbol.
  Each block that starts at a bank can draw one symbol for such rows of its
  own (`users`). The check has these exceptions:
  - A ZIPLink module's terminal can stand both at the end of the cable's
    core and where a row names it (`_pieces_out`).
  - A symbol of a full bank stands for a terminal that the bank does not
    have. Two of them are a fault only when both draw the end of one wire.

  The rule counts symbols and not names. Whether a name that gives a
  terminal counts as a second drawing of it is open (issue #304).

A port or a name stands for an end of a wire when it has that pin, or
gives the pin or the rail. A wire can come from a pin that this sheet does
not name and no cell draws. That pin is on another page, so a name, an
arrow or a stub of the wire's point stands for it. Nothing but a port
stands that way for a pin that the sheet names, or for a terminal or a
core that a wire of the sheet ends on.

A wire of another sheet counts for "false" too, because the line from a
pin to an arrow is the part of that wire that this page shows.

The check has these limits:

- "repeated" reads the wire that comes into a cell. So it misses a second
  line from a rail to the `Return` pin of a load that two rows draw.
- "false" reads a stretch as a whole. When a stretch has one port on a
  pin and another port on a second pin of the same point, and the build
  has a wire between any two ports of the stretch, the check accepts
  every link of the stretch. It does not ask for a wire along each link.
- "undrawn" treats the names of one point as joined. So it misses a line
  to a name when another name of the point still stands for each wire.
- "undrawn" asks for no line that is not a wire, a mounting or a core. So
  it misses a line between two pins of one point that the build joins in
  another way, such as the line from a terminal to a name when no other
  wire ends at the terminal.
- A name that gives only the rail stands for everything that feeds a bar
  on the rail's point. So the check accepts the bare name `P` before a
  terminal that another bank of P feeds.
- "strayed" asks only about a wire between a pin of a device and a terminal
  of a bank. For a wire from another terminal or a core, the page does not
  show which terminal the row uses. So the check misses such a line at the
  wrong terminal of the right bar.
- "undrawn" accepts a pin that the sheet draws twice when one of the two
  cells has the line.
- "loose" asks for the line that a row draws along a bar, from one
  terminal to the next, only when no other item names the two. Another
  item can draw the terminal, and the row then needs no line from it.
- "loose" accepts the line from a name that gives a terminal, such as
  "TB-1 / P", when it leads to each pin that the rows go on to from TB:1.
  So it misses a second drawing of the wire at the symbol of TB:1.
- When one line ends at both sides of a terminal, "undrawn" asks for only
  one of the two ends, because the page then joins the same pins.
- "undrawn" misses a name that a load ends right at, with no line between,
  when the name is also elsewhere on the sheet.
- "undrawn" asks for no line at a mounted device that a row starts at. The
  page does not say what carries the device.
- The check asks for a stub by the rule of `ferrule.grid.compose`: each
  earth pin and each Return pin of a device, when a glyph of the page
  draws the device with a symbol that has a pin for the stub. The check
  reads no symbol. It reads `Glyph.stubs`, which the composer fills from
  what its caller says about each symbol.
- The check does not ask for every name of a rail or of an `as` point. It
  accepts a page without such a name in three cases, because the page
  still joins the same pins:
  - Two names of one point stand on one net.
  - A rail has a name at each of two blocks, and no row hangs on one of
    them.
  - A name ends a line, and the block that starts from the name later
    joins no pin to it.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Collection, Mapping, Sequence, Set
from dataclasses import dataclass, field, replace
from itertools import product, zip_longest
from typing import TYPE_CHECKING, NamedTuple

from ferrule.built import (
    BuiltBankRef,
    BuiltBranches,
    BuiltEnd,
    BuiltGround,
    BuiltItem,
    BuiltLines,
    BuiltPartRef,
    BuiltPinAt,
    BuiltPointRef,
    BuiltPower,
    BuiltProject,
    BuiltRailRef,
    BuiltRef,
    BuiltRow,
    BuiltSheet,
    BuiltWindow,
    BuiltWire,
    chained_cords,
    drawing_sheets,
    drawn_cords,
    earth_ends,
    odd_returns,
    row_refs,
    windows_of,
)
from ferrule.grid.boxed import PinArrow
from ferrule.grid.cells import (
    BACK,
    CUT_KINDS,
    SIDES,
    STEP,
    Cell,
    Grid,
    Port,
    Side,
    cells_of,
    groups,
    parts_of,
)
from ferrule.grid.grounds import on_their_lines
from ferrule.grid.joined import Meeting, rows_in, rows_joined
from ferrule.grid.outlets import Outlet, Outlets
from ferrule.grid.screws import Screws
from ferrule.grid.started import started
from ferrule.ids import BankId, CoreId, PinId, RailId, SupplyId, TerminalId, tag_of

if TYPE_CHECKING:
    from ferrule.ids import NodeId, WireId

# The kinds of glyph that draw a part reference of a header or of an end.
_ROWS = ("part", "terminal", "core", "end", "pin", "ground")
# The kinds of those glyphs that a row goes on from. A `load()`, a `sense()` or a `feed()` is the
# end of its row, so no line need leave its last pin.
_ON = ("part", "terminal", "core")
# The ids of the places on a strip or a cable that the build puts the end of a wire on: a
# terminal, a bank that had no terminal left, and a core.
_PLACED = (TerminalId, BankId, CoreId)
# One net of one cell: its track, its column and the sides that it joins. Stub i of the grid is
# the node (-1, i, "stub").
Node = tuple[int, int, str]


@dataclass(frozen=True)
class Net:
    """One net of a page: its nodes, and the ports of its parts, screws, names and arrows."""

    nodes: frozenset[Node]
    ports: tuple[Port, ...]

    @property
    def points(self) -> frozenset[NodeId]:
        """The ids of the built points of the net's ports."""
        return frozenset(p.point for p in self.ports if p.point is not None)


@dataclass(frozen=True)
class Joined:
    """One net of a sheet: the nets of its pages that are one net to a reader.

    The names of one point join them, and so does a line that a page cut
    goes through. `nodes` holds each node with the index of its page
    first.
    """

    nodes: frozenset[tuple[int, Node]]
    ports: tuple[Port, ...]

    @property
    def points(self) -> frozenset[NodeId]:
        """The ids of the built points of the net's ports."""
        return frozenset(p.point for p in self.ports if p.point is not None)


@dataclass(frozen=True)
class Fault:
    """One thing that `check()` found.

    `where` is a cell, or None for a pin or a wire that is not drawn.
    `page` is the label of the page that the cell is on. It is None when
    `where` is None.

    `wire` is the id of the wire that an "undrawn" fault is about, or None
    when it is about a pin or a name. For a "twice" fault it is the wire
    whose end two symbols draw, or None when their wires differ. `ends`
    holds the pins and the points that the fault is about. `part` is the
    device and the part that a fault says no page draws.
    `ferrule.grid.mismatch` reads the three to write the fault for the
    user. Only `kind`, `text`, `where` and `page` take part in a
    comparison.
    """

    kind: str
    text: str
    where: tuple[int, int] | None = None
    page: str | None = None
    wire: WireId | None = field(default=None, compare=False)
    ends: tuple[NodeId, ...] = field(default=(), compare=False)
    part: tuple[str, str | None] | None = field(default=None, compare=False)


# A side of a cell: the index of its page, its track and column, and the side.
Place = tuple[int, tuple[int, int], Side]


@dataclass(frozen=True)
class Stretch:
    """One line of a sheet between the ports that it ends at, with no port in between.

    A part, a screw, a name and an arrow end a stretch at each of their
    open sides. So a terminal in a row is the end of one stretch and the
    start of the next. A stretch goes on through a page cut that the other
    page answers. `ends` holds the port at each end, by the side of the
    cell that the line runs to. `cells` holds the wire cells and the
    crossings, each with the index of its page first. It is empty when the
    two ends stand side by side.
    """

    ends: dict[Place, Port]
    cells: frozenset[tuple[int, tuple[int, int]]]

    @property
    def ports(self) -> list[Port]:
        """The ports at the ends, in the order of their cells."""
        return [self.ends[place] for place in sorted(self.ends)]


def edges(grid: Grid) -> dict[Node, set[Node]]:
    """Return, for each net of each cell, the nets that it is joined to.

    These are the nets of the neighbor cells, and for a name, an arrow
    or a stub the other names, arrows and stubs of its point. The arrow
    and the name of a page cut join no name of their point.
    """
    found: dict[Node, set[Node]] = {}
    for (track, column), cell in grid.cells.items():
        for group in groups(cell):
            node = (track, column, group)
            found.setdefault(node, set())
            for side in SIDES:
                other = _facing(grid, track, column, side) if side in group else None
                if other is not None:
                    found[node].add(other)
    named: dict[NodeId, list[Node]] = {}
    for (track, column), cell in sorted(grid.cells.items()):
        if _cut(grid, cell):
            continue
        if cell.token in ("name", "arrow") and cell.w is not None and cell.w.point is not None:
            for group in groups(cell):
                named.setdefault(cell.w.point, []).append((track, column, group))
    for i, stub in enumerate(grid.stubs):
        found[-1, i, "stub"] = set()
        if stub.to.point is not None:
            named.setdefault(stub.to.point, []).append((-1, i, "stub"))
    for nodes in named.values():
        for node in nodes[1:]:
            found[nodes[0]].add(node)
            found[node].add(nodes[0])
    return found


def _facing(grid: Grid, track: int, column: int, side: Side) -> Node | None:
    """Return the net of the neighbor on *side* that has the facing side open, or None."""
    dt, dc = STEP[side]
    cell = grid.cells.get((track + dt, column + dc))
    if cell is None:
        return None
    for group in groups(cell):
        if BACK[side] in group:
            return (track + dt, column + dc, group)
    return None


def nets(grid: Grid) -> list[Net]:
    """Return the nets of *grid*."""
    return _nets(grid, edges(grid))


def _nets(grid: Grid, edges_of: dict[Node, set[Node]]) -> list[Net]:
    """Return the nets of *grid*, whose `edges()` are *edges_of*."""
    seen: set[Node] = set()
    found: list[Net] = []
    for start in sorted(edges_of):
        if start in seen:
            continue
        seen.add(start)
        todo = [start]
        nodes = []
        while todo:
            node = todo.pop()
            nodes.append(node)
            for other in edges_of[node]:
                if other not in seen:
                    seen.add(other)
                    todo.append(other)
        ports: list[Port] = []
        for node in sorted(nodes):
            ports += _ports(grid, node)
        found.append(Net(frozenset(nodes), tuple(ports)))
    return found


def _ports(grid: Grid, node: Node) -> tuple[Port, ...]:
    """Return the ports of *node*: those of a stub, the one of a glyph's cell, or none.

    The arrow and the name of a page cut have none, because they are a
    piece of the line and no name of its point.
    """
    track, column, group = node
    if track < 0:
        stub = grid.stubs[column]
        return (*stub.pins, stub.to)
    cell = grid.cells[track, column]
    at = None if _cut(grid, cell) else cell.port(group)
    return (at,) if at is not None else ()


def _labels(port_: Port) -> tuple[NodeId, ...]:
    """Return the pin of *port_* and each name that it lists.

    `_holds()` matches the end of a wire against these.
    """
    return port_.names if port_.pin is None else (port_.pin, *port_.names)


def _first(port_: Port) -> tuple[NodeId, ...]:
    """Return what a fault calls *port_*: its pin, or else its first name, or else its point."""
    return tuple(end for end in (*_labels(port_), port_.point) if end is not None)[:1]


def _on(port_: Port, end: NodeId, screws: Screws) -> bool:
    """Say whether *port_* stands for *end*, or for another place of the jumper bar of *end*."""
    return screws.one(end) in map(screws.one, _labels(port_))


def _holds(
    ports: Sequence[Port], wire: BuiltWire, end: NodeId, here: set[NodeId], screws: Screws
) -> bool:
    """Say whether the net of *ports* holds *end* of *wire*.

    The net holds a pin of *here*, the pins that the sheet names or its
    pages draw, only by a port. It holds any other pin by a name of the
    wire's point too.
    """
    if any(_on(p, end, screws) for p in ports):
        return True
    if end in here:
        return False
    # A bar on no point is held by no port of a point (`BuiltWire.point`).
    return wire.point is not None and any(p.pin is None and p.point == wire.point for p in ports)


def joined(pages: Sequence[Grid]) -> list[Joined]:
    """Return the nets of a sheet whose pages are *pages*.

    A net of one page that has a name, an arrow or a stub of a point is
    one net with each net of another page that has one of the same point.
    The net of an arrow of a page cut is one net with the net of the name
    that answers it.
    """
    return _joined(pages, [edges(page) for page in pages])


def _joined(pages: Sequence[Grid], edges_of: Sequence[dict[Node, set[Node]]]) -> list[Joined]:
    """Return `joined()` of *pages*, whose `edges()` are *edges_of*, page by page."""
    found: list[tuple[int, Net]] = [
        (k, net) for k, page in enumerate(pages) for net in _nets(page, edges_of[k])
    ]
    of = {(k, node[:2]): i for i, (k, net) in enumerate(found) for node in net.nodes}
    parent = list(range(len(found)))

    def root(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    first: dict[NodeId, int] = {}
    for i, (k, net) in enumerate(found):
        for point in sorted(_named(pages[k], net)):
            if point in first:
                parent[root(i)] = root(first[point])
            else:
                first[point] = i
    for k, page in enumerate(pages):
        for at, cell in sorted(page.cells.items()):
            other = _answer(pages, k, at) if _cut(page, cell) else None
            if other is not None:
                parent[root(of[k, at])] = root(of[other])
    merged: dict[int, list[int]] = {}
    for i in range(len(found)):
        merged.setdefault(root(i), []).append(i)
    return [
        Joined(
            frozenset((found[i][0], node) for i in each for node in found[i][1].nodes),
            tuple(port for i in each for port in found[i][1].ports),
        )
        for each in merged.values()
    ]


def _named(grid: Grid, net: Net) -> set[NodeId]:
    """Return the point of each name, arrow and stub of *net*, which is a net of *grid*.

    The arrow and the name of a page cut are left out.
    """
    found: set[NodeId] = set()
    for track, column, _ in net.nodes:
        if track < 0:
            at = grid.stubs[column].to
        else:
            cell = grid.cells[track, column]
            named = cell.token in ("name", "arrow") and not _cut(grid, cell)
            at = cell.w if named else None
        if at is not None and at.point is not None:
            found.add(at.point)
    return found


def check(grid: Grid, built: BuiltProject, sheet: BuiltSheet) -> list[Fault]:
    """Return what the page of *grid* draws wrong, against what *built* puts on *sheet*.

    *grid* is the whole sheet. `check_pages()` checks a sheet of several
    pages.
    """
    return check_pages((grid,), built, sheet)


def check_pages(pages: Sequence[Grid], built: BuiltProject, sheet: BuiltSheet) -> list[Fault]:
    """Return what *pages* draw wrong, against what *built* puts on *sheet*.

    *pages* holds every page of the sheet, in order.
    """
    built = started(on_their_lines(built))
    built = rows_joined(built, sheet.number, any(page.apart for page in pages))
    (sheet,) = (each for each in built.sheets if each.number == sheet.number)
    found = [
        Fault(p.kind, p.text, (p.track, p.column), page.label)
        for page in pages
        for p in page.problems
    ]
    # The nets and the stretches of line both read the edges of each page.
    edges_of = [edges(page) for page in pages]
    whole = _joined(pages, edges_of)
    for net in whole:
        if len(net.points) > 1:
            k, node = min(net.nodes)
            text = " and ".join(str(point) for point in sorted(net.points))
            ends = tuple(sorted(net.points))
            found.append(Fault("short", text, node[:2], pages[k].label, ends=ends))
    every: list[tuple[int, tuple[int, int], Cell]] = [
        (k, at, cell) for k, page in enumerate(pages) for at, cell in sorted(page.cells.items())
    ]
    stubs = [stub for page in pages for stub in page.stubs]
    ports = [p for _, _, cell in every for p in cell.ports]
    cells = {p.pin for p in ports if p.pin is not None}
    given = {name for p in ports for name in p.names}
    given |= {name for stub in stubs for name in stub.to.names}
    screws = Screws(built)
    used = users(sheet, screws)
    asked = _asked(built, sheet, used)
    # The symbol that a block starts at stands for no part of a header or an end.
    in_rows = {
        p.pin
        for k, _, cell in every
        if cell.glyph is not None and pages[k].glyphs[cell.glyph].kind in _ROWS
        for p in cell.ports
    }
    # A name such as "TB-1 / P" that a row starts at stands for the terminal.
    titles = Counter(
        name
        for k, _, cell in every
        if cell.glyph is not None and pages[k].glyphs[cell.glyph].kind == "rail"
        if cell.w is not None and cell.sides == "E"
        for name in cell.w.names
    )
    in_rows |= titles.keys()
    found += [
        Fault("undrawn", str(pin), ends=(pin,))
        for pin in sorted((asked.named | asked.led.keys()) - in_rows)
    ]
    found += _cores_undrawn(pages, every, whole, built, sheet, asked.named)
    # A load that draws its output doesn't draw the start of the block that leaves the output.
    begins = {
        p.pin
        for k, _, cell in every
        if cell.glyph is not None and pages[k].glyphs[cell.glyph].kind == "source"
        for p in cell.ports
    }
    found += [
        Fault("undrawn", str(pin), ends=(pin,))
        for pin in sorted(asked.started - asked.named - (cells - asked.led.keys()) - begins - given)
    ]
    found += [Fault("undrawn", f"the name of rail {name}") for name in sorted(asked.rails - given)]
    drawn_by = [pages[k].glyphs[cell.glyph] for k, _, cell in every if cell.glyph is not None]
    marks = Counter(glyph.text for glyph in drawn_by if glyph.kind == "ground")
    found += [
        Fault("undrawn", f"the earth mark of rail {name}") for name in sorted(asked.marks - marks)
    ]
    found += [
        Fault("undrawn", f"the name of the rail of {pin}", ends=(pin,))
        for pin, rails in sorted(asked.outputs.items())
        if pin not in cells and given.isdisjoint((pin, *rails))
    ]
    placed: dict[tuple[str, str | None], int] = {}
    for page in pages:
        for key, times in _placed(page).items():
            placed[key] = placed.get(key, 0) + times
    for key, times in sorted(asked.parts.items(), key=str):
        if (drawn := placed.get(key, 0)) < times:
            text = f"{key[0]}.{key[1]}" if key[1] else key[0]
            if drawn:
                text += f", drawn {drawn} of {times} times"
            ends = tuple(sorted(asked.pins[key]))
            found.append(Fault("undrawn", text, ends=ends, part=key))
    symbols = Counter(
        cell.w.pin
        for k, _, cell in every
        if cell.token == "screw" and cell.w is not None and cell.glyph is not None
        if pages[k].glyphs[cell.glyph].kind in _ROWS
    )
    for bank, items in sorted(asked.full.items(), key=str):
        if (drawn := symbols[bank] + titles[bank]) < len(items):
            text = f"{bank.tag}.{bank.bank}"
            if drawn:
                text += f", drawn {drawn} of {len(items)} times"
            found.append(Fault("undrawn", text, ends=(bank,), part=(bank.tag, bank.bank)))
    # The arrow of a page cut is no arrow to another sheet, and neither is an arrow to a pin.
    arrows = {
        cell.w.point
        for k, _, cell in every
        if cell.token == "arrow" and cell.w is not None and not _cut(pages[k], cell)
        if not any(isinstance(name, PinId) for name in cell.w.names)
        if cell.glyph is not None and not pages[k].glyphs[cell.glyph].outlets
    }
    found += [
        Fault("undrawn", f"the arrow of {point}", ends=(point,))
        for point in sorted(asked.away - arrows)
    ]
    # Another arrow can have the point of an output, so these compare the outputs.
    cited = {(pin, g.kind == "arrow") for page in pages for g in page.glyphs for pin in g.outlets}
    lost = asked.outlets ^ cited
    found += [
        Fault("undrawn", f"the {'arrow' if arrow else 'name'} of {pin}", ends=(pin,))
        for pin, arrow in sorted(lost)
    ]
    for page in pages:
        for glyph in (each for each in page.glyphs if each.kind != "arrow"):
            on = [p for at in cells_of(glyph) if at in page.cells for p in page.cells[at].ports]
            stands = [glyph.output, *(name for p in on for name in (p.pin, *p.names))]
            due = {pin for pin in stands if pin is not None and (pin, False) in asked.outlets}
            found += [
                Fault(
                    "misnamed",
                    f"the name of {pin}",
                    (glyph.track, glyph.column),
                    page.label,
                    ends=(pin,),
                )
                for pin in sorted(due ^ {*glyph.outlets})
                if (pin, False) not in lost
            ]
    carried = {(p.pin, p.wire) for _, _, cell in every if (p := cell.w) is not None}
    for pin, wires in sorted(asked.into.items()):
        found += [
            Fault("undrawn", f"{w} into {pin}", wire=w, ends=(pin,))
            for w in sorted(wires)
            if (pin, w) not in carried
        ]
    lines = stretches(pages)
    found += _repeated(pages, lines, asked, screws)
    of = {node: net for net in whole for node in net.nodes}
    here = asked.named | asked.started | asked.rails | cells | given
    here |= {p.pin for stub in stubs for p in stub.pins if p.pin is not None}
    here |= asked.screws
    by_id = {wire.id: wire for wire in built.wires}
    # The cells right of the loads that draw the pin after the last contact of an odd return,
    # by the pin: those whose net has a name of the pin's point, and the others.
    landed: dict[NodeId, int] = {}
    open_cells: dict[NodeId, list[Fault]] = {}
    led = {pin: each.at.point for pin, each in asked.led.items() if each.at.point is not None}
    for k, (track, column), cell in every:
        label = pages[k].label
        # The line leaves a part on its E side. A terminal that ends an odd return is one net.
        leaves = cell.e if cell.token == "part" else cell.w if cell.token == "screw" else None
        # A load draws its Return pins and its outputs. A block that starts from an output draws the
        # output again, with no name after it.
        at_load = cell.glyph is not None and pages[k].glyphs[cell.glyph].kind == "end"
        points = asked.returns | led if at_load else asked.returns
        if leaves is not None and leaves.pin is not None and leaves.pin in points:
            net = of.get((k, (track, column, "E" if cell.token == "part" else cell.sides)))
            point = points[leaves.pin]
            lands = net is not None and any(p.pin is None and p.point == point for p in net.ports)
            text = f"the name that {leaves.pin} returns to"
            fault = Fault("undrawn", text, (track, column), label, ends=(leaves.pin, point))
            if leaves.pin not in asked.switched:
                if not lands:
                    found.append(fault)
            elif column > pages[k].end:
                if lands:
                    landed[leaves.pin] = landed.get(leaves.pin, 0) + 1
                else:
                    open_cells.setdefault(leaves.pin, []).append(fault)
        if _cut(pages[k], cell):
            continue
        if cell.token == "arrow" and cell.glyph is not None:
            net = of.get((k, (track, column, cell.sides)))
            on = {p.pin for p in net.ports} if net is not None else set()
            found += [
                Fault("misnamed", f"the arrow of {pin}", (track, column), label, ends=(pin,))
                for pin in pages[k].glyphs[cell.glyph].outlets
                if pin not in on
            ]
        for port, group in _sides(cell):
            net = of.get((k, (track, column, group))) if group is not None else None
            outlet = asked.led.get(port.pin) if port.pin is not None else None
            if outlet is not None and at_load and port is cell.e:
                # `_unled()` asks for the line of the wires that this sheet doesn't draw whole.
                own = tuple(wire for wire in port.wires if wire not in outlet.wires)
                port = replace(port, wires=own)
            found += _ends(port, net, by_id, here, screws, (track, column), label)
    for k, page in enumerate(pages):
        for i, stub in enumerate(page.stubs):
            net = of.get((k, (-1, i, "stub")))
            for port in (*stub.pins, stub.to):
                found += _ends(port, net, by_id, here, screws, None, page.label)
    # A drawing can name a contact of an odd return a second time, which the build reports:
    # in a header, or among the contacts of another odd return. So the page must land as
    # many cells of the pin, right of the loads, as odd returns end on it.
    for name, count in sorted(asked.switched.items()):
        if landed.get(name, 0) < count:
            text = f"the name that {name} returns to"
            ends = (name, asked.returns[name])
            found += open_cells.get(name) or [Fault("undrawn", text, ends=ends)]
    drawn = _Lines(pages, lines, here, screws)
    found += _unjoined(drawn, built, sheet, asked)
    found += _unled(drawn, asked)
    found += _unfed(pages, lines, built, screws)
    found += [Fault("undrawn", str(pin), ends=(pin,)) for pin in _unstubbed(pages, built)]
    for k, (track, column), cell in every:
        page = pages[k]
        for group in groups(cell):
            for side in SIDES:
                if side in group and _facing(page, track, column, side) is None:
                    text = f"side {side}"
                    on = _ends_on(lines, (k, (track, column), side))
                    found.append(Fault("loose", text, (track, column), page.label, ends=on))
        for side in set(cell.sides).difference(*groups(cell)):
            text = f"side {side}, which no net of the cell joins"
            found.append(Fault("loose", text, (track, column), page.label))
        if cell.token == "wire" and len(cell.sides) < 2:
            text = "a line that ends in the air"
            found.append(Fault("loose", text, (track, column), page.label))
        if cell.token == "wire" and len(cell.sides) == 4:
            text = "a wire with four open sides"
            found.append(Fault("join", text, (track, column), page.label))
    found += _in_air(pages, lines, built, asked.left, screws)
    found += _bare_names(pages)
    # A pin that a row names is "undrawn" already when no cell draws it.
    named = asked.named | asked.started
    terminals = _terminals(pages, built, sheet, named, asked.by_name, used)
    found += [
        f
        for f in terminals
        if f.kind != "undrawn" or Fault("undrawn", str(f.ends[0]), ends=f.ends) not in found
    ]
    reasons = _Reasons(built, screws)
    # The bars that each name such as "TB / P" stands for.
    heads = {
        (k, at): set(map(screws.one, screws.on(text.partition(" / ")[0], cell.w.point)))
        for k, at, cell in every
        if cell.token == "name" and cell.glyph is not None and cell.w is not None
        if " / " in (text := pages[k].glyphs[cell.glyph].text)
    }
    for line in lines:
        strips = {bar for place in line.ends for bar in heads.get(place[:2], ())}
        if line.cells and not reasons.wired(line.ports, strips):
            k, at = min(line.cells)
            text = f"a line of no wire, of {len(line.cells)} cells"
            on = tuple(dict.fromkeys(end for p in line.ports for end in _first(p)))
            found.append(Fault("false", text, at, pages[k].label, ends=on))
    found += _continued(pages, whole)
    found += _misjoined(pages)
    found += _misplaced(pages, sheet)
    found += [
        Fault("undrawn", f"the line from the name {g.text}", (g.track, g.column), page.label)
        for page in pages
        for g in page.glyphs
        if g.across and g.kind in ("rail", "point") and not built.errors
        if {cell.sides for at in cells_of(g) if (cell := page.cells.get(at))} == {""}
    ]
    return found


def _misplaced(pages: Sequence[Grid], sheet: BuiltSheet) -> list[Fault]:
    """Return a fault for each window of *sheet* with no loop, and for each wire on the wrong side of a loop."""
    asked: dict[tuple[str, str | None], set[WireId]] = {}
    for _, window in windows_of(sheet):
        asked.setdefault((window.device, window.part), set()).update(window.wires)
    inside: dict[tuple[str, str | None], set[WireId]] = {}
    for page in pages:
        for glyph in page.glyphs:
            if glyph.kind == "window" and glyph.device is not None:
                drawn = inside.setdefault((glyph.device, glyph.part), set())
                for line, at in enumerate(cells_of(glyph)):
                    if glyph.loop in (None, line) and (link := page.link(at, "E")) is not None:
                        drawn.update(link.wires)
    found: list[Fault] = []
    for part in sorted(asked.keys() | inside.keys(), key=str):
        wanted, passing = asked.get(part, set()), inside.get(part)
        text = f"{part[0]}.{part[1]}"
        if passing is None:
            found.append(Fault("undrawn", text, part=part))
            continue
        for side, wires in (("outside", wanted - passing), ("inside", passing - wanted)):
            found += [
                Fault("misplaced", f"{side} the loop of {text}", wire=wire)
                for wire in sorted(wires, key=str)
            ]
    return found


def _misjoined(pages: Sequence[Grid]) -> list[Fault]:
    """Return a fault for each ground row whose line runs up to the wrong symbol.

    The module docstring states the rule.
    """
    found: list[Fault] = []
    for page in pages:
        lines = Counter(stub.glyph for stub in page.stubs if stub.name == "earth")
        lines += Counter(glyph.joins for glyph in page.glyphs if glyph.joins is not None)
        for (track, column), cell in sorted(page.cells.items()):
            end = page.glyphs[cell.glyph] if cell.glyph is not None else None
            if end is None or end.joins is None or cell.w is None or cell.w.pin is None:
                continue
            symbol = page.glyphs[end.joins]
            under = symbol.track + symbol.lines
            between = any((t, column) in page.cells for t in range(under, track))
            if (
                symbol.device != tag_of(cell.w.pin)
                or "earth" not in symbol.stubs
                or symbol.column != column
                or under > track
                or between
                or lines[end.joins] > 1
            ):
                text = f"the line to {cell.w.pin}, which runs to the wrong symbol"
                found.append(
                    Fault("misjoined", text, (track, column), page.label, ends=(cell.w.pin,))
                )
    return found


def _cut(grid: Grid, cell: Cell) -> bool:
    """Say whether *cell* of *grid* is an arrow or a name that a page cut put."""
    return cell.glyph is not None and grid.glyphs[cell.glyph].kind in CUT_KINDS


def _faces(page: Grid, at: tuple[int, int]) -> tuple[tuple[int, int], bool] | None:
    """Return the piece that the arrow or the name of a page cut at cell *at* leads to.

    The second value says whether the line runs down the sheet, between
    two tracks. The value is None when the cell is not at the edge of
    the page that its kind and its open side ask for.
    """
    cell = page.cells[at]
    assert cell.glyph is not None
    onward = page.glyphs[cell.glyph].kind == "onward"
    i, j = page.piece
    if onward:
        down = cell.sides == "N" and at[0] == len(page.tracks) - 1
        along = cell.sides == "W" and at[1] == page.columns - 1
    else:
        down = cell.sides == "S" and at[0] == 0
        along = cell.sides == "E" and at[1] == 0
    if cell.token != ("arrow" if onward else "name") or not (down or along):
        return None
    step = 1 if onward else -1
    return ((i + step, j) if down else (i, j + step)), down


def _answer(
    pages: Sequence[Grid], k: int, at: tuple[int, int]
) -> tuple[int, tuple[int, int]] | None:
    """Return the page and the cell of the other end of the cut line at cell *at* of page *k*.

    The value is None when no cell answers. The module docstring states
    the rules.
    """
    page = pages[k]
    cell = page.cells[at]
    faces = _faces(page, at)
    if faces is None or cell.glyph is None:
        return None
    piece, down = faces
    glyph = page.glyphs[cell.glyph]
    onward = glyph.kind == "onward"
    for other, far in enumerate(pages):
        if far.piece != piece or far.label != glyph.page or other == k:
            continue
        if onward:
            there = (0, at[1]) if down else (at[0], 0)
        else:
            there = (len(far.tracks) - 1, at[1]) if down else (at[0], far.columns - 1)
        end = far.cells.get(there)
        if (
            end is not None
            and end.glyph is not None
            and far.glyphs[end.glyph].kind == ("from" if onward else "onward")
            and far.glyphs[end.glyph].page == page.label
            and _faces(far, there) == (page.piece, down)
            and end.w is not None
            and cell.w is not None
            and end.w.point == cell.w.point
        ):
            return other, there
    return None


def _continued(pages: Sequence[Grid], whole: Sequence[Joined]) -> list[Fault]:
    """Return each arrow and name of a page cut that is wrong.

    The other page does not answer it, or it stands for a point that its
    line is not on. *whole* holds the nets of the sheet. The module
    docstring states the rules.
    """
    labels = {page.piece: page.label for page in pages}
    of = {(k, node[:2]): net for net in whole for k, node in net.nodes}
    found: list[Fault] = []
    for k, page in enumerate(pages):
        for at, cell in sorted(page.cells.items()):
            if not _cut(page, cell):
                continue
            assert cell.glyph is not None
            glyph = page.glyphs[cell.glyph]
            point = cell.w.point if cell.w is not None else None
            if _answer(pages, k, at) is not None:
                on = of[k, at].points
                if on and point not in on:
                    text = f"the {cell.token} stands for {point}, and its line is on {min(on)}"
                    found.append(Fault("continued", text, at, page.label, ends=(min(on),)))
                continue
            faces = _faces(page, at)
            if faces is None:
                text = f"{cell.token} with the sides {cell.sides or 'none'} is no end of a cut line"
            elif labels.get(faces[0]) != glyph.page or glyph.page is None:
                way = "goes on to" if glyph.kind == "onward" else "comes from"
                text = (
                    f"the line of {point} {way} page {labels.get(faces[0])}, and its"
                    f" {cell.token} names page {glyph.page}"
                )
            else:
                text = f"page {glyph.page} has no other end of the line of {point}"
            ends = (point,) if point is not None else ()
            found.append(Fault("continued", text, at, page.label, ends=ends))
    return found


def _placed(grid: Grid) -> dict[tuple[str, str | None], int]:
    """Return how many glyphs with a cell on the page draw each part in a header or at an end."""
    drawn = {cell.glyph for cell in grid.cells.values() if cell.glyph is not None}
    found: dict[tuple[str, str | None], int] = {}
    for index, glyph in enumerate(grid.glyphs):
        if index in drawn and glyph.kind in _ROWS and glyph.device is not None:
            for _, part in parts_of(glyph):
                key = (glyph.device, part)
                found[key] = found.get(key, 0) + 1
    return found


_Step = tuple[set["NodeId"], "NodeId"]
"""A pin that a line of a row runs into, after the pins and the points that the line comes from."""


@dataclass
class _Asked:
    """What a sheet asks its page to draw. The module docstring states each rule.

    `named` holds the pins of the headers and the ends, and `started` the
    pins that the blocks start at. `outputs` holds the rails and supplies
    of the point of each other pin that a block starts at, such as an
    output of a supply, by the pin. `rails` holds the name of each rail
    that a block starts from or returns to. `parts`
    counts the part references of the headers and the ends, by device and
    part. `pins` holds the first and the last pin of each line of those
    parts. The contacts of an odd return count in all three.
    `returns` holds the Return pin of each line of each load, with its
    point. For a Return pin with an odd return, it holds the pin that the
    line leaves the last contact at, and `switched` counts the odd returns
    that end on that pin. `led` holds each output that the symbol of a load
    draws and a wire lands on, by its pin. `outlets` holds each output that
    this sheet and another one both draw, one of them at the symbol of the
    device. The flag says whether the symbol is on this sheet. `away` holds
    the points of each `as` name that a block of another sheet starts from.
    `full` holds what each symbol of a full bank stands for: a wire that an
    item brings to the bank, or the `id()` of an item that brings none.
    `screws` holds each terminal and each core where a place of the sheet
    puts an end of a wire (`BuiltWire.places`). It leaves out those of `by_name`, which holds each
    one that an `as` name in a header stands for. `into` holds each wire
    that the build brings into the first pin of a line that a header or
    an end names, by the pin. `before` holds the pins and the points that
    a row's line comes from, by the pin that the line runs into. `left`
    holds what a row goes on to from each pin. That is the next pin in the
    row, or the last pin of another branch of an `Or`, when a wire leads to
    it from the pin or from another terminal of its bar. It is also the point
    of an `as` name that the row ends at. Each comes with the pins that such
    a wire starts at. For a row that runs along a bar to the next terminal,
    that is the next terminal. `marks` counts the rows that end on each
    earth rail, by the name of the rail.
    """

    named: set[NodeId] = field(default_factory=set)
    rails: set[NodeId] = field(default_factory=set)
    started: set[NodeId] = field(default_factory=set)
    outputs: dict[NodeId, tuple[NodeId, ...]] = field(default_factory=dict)
    parts: dict[tuple[str, str | None], int] = field(default_factory=dict)
    pins: dict[tuple[str, str | None], set[NodeId]] = field(default_factory=dict)
    returns: dict[NodeId, NodeId] = field(default_factory=dict)
    switched: dict[NodeId, int] = field(default_factory=dict)
    led: dict[NodeId, Outlet] = field(default_factory=dict)
    outlets: set[tuple[NodeId, bool]] = field(default_factory=set)
    away: set[NodeId] = field(default_factory=set)
    full: dict[BankId, set[WireId | int]] = field(default_factory=dict)
    screws: set[NodeId] = field(default_factory=set)
    by_name: set[NodeId] = field(default_factory=set)
    into: dict[NodeId, set[WireId]] = field(default_factory=dict)
    before: dict[NodeId, set[NodeId]] = field(default_factory=dict)
    left: dict[NodeId, dict[NodeId, set[NodeId]]] = field(default_factory=dict)
    marks: Counter[str] = field(default_factory=Counter)

    def leave(self, pin: NodeId, to: NodeId, start: NodeId) -> None:
        """Note that a row goes on from *pin* to *to*, and that the line to *to* can leave *start*."""
        self.left.setdefault(pin, {}).setdefault(to, set()).add(start)


def _cores_undrawn(
    pages: Sequence[Grid],
    every: Sequence[tuple[int, tuple[int, int], Cell]],
    whole: Sequence[Joined],
    built: BuiltProject,
    sheet: BuiltSheet,
    named: set[NodeId],
) -> list[Fault]:
    """Return a fault for each core of a pre-made cable that *pages* leave out.

    A pin that the sheet names (*named*) has a core of each pre-made cable
    under it (`drawn_cords`). Each pin of such a cable that no row of the
    drawing draws stands with what it is tied to, on the sheet that
    `BuiltProject.free_pins` gives. When a wire ends at its terminal, its
    net holds a name of its point that no page cut put there. A name on
    the net gives the far end of each wire that only the free pin draws.
    `_unjoined()` asks for the line through a core.
    """
    drawn: set[tuple[str | None, str, NodeId | None]] = set()
    for k, _, cell in every:
        if cell.glyph is None or cell.w is None:
            continue
        glyph = pages[k].glyphs[cell.glyph]
        if glyph.cable is not None:
            drawn.add((glyph.device, glyph.cable, cell.w.pin))
    found: list[Fault] = []
    ported = {p.pin for _, _, cell in every for p in cell.ports}
    for pin, cords in sorted(drawn_cords(built).items(), key=str):
        if pin not in named:
            continue
        found += [
            Fault(
                "undrawn",
                f"the core {cord.core} of {cord.tag}'s {cord.type} for {pin}",
                ends=(pin,),
            )
            for cord in cords.cords
            if (cord.tag, cord.type, cord.pin) not in drawn
        ]
    # Each pin whose net holds a name or an arrow of the build, with the port of the name.
    names = [
        (port.pin, cell.w)
        for net in whole
        for k, (track, column, _) in net.nodes
        if track >= 0
        and (cell := pages[k].cells[track, column]).token in ("name", "arrow")
        and cell.w is not None
        and not _cut(pages[k], cell)
        for port in net.ports
        if port.pin is not None
    ]
    given = {(pin, name.point) for pin, name in names}
    listed = {(pin, end) for pin, name in names for end in name.names}
    screws = Screws(built)
    for cable in built.free_pins:
        if cable.sheet != sheet.number:
            continue
        for each in cable.pins:
            if (cable.tag, cable.type, each.core) not in drawn:
                text = f"the free pin {each.core} of {cable.tag}'s {cable.type}"
                found.append(Fault("undrawn", text))
            found += [
                Fault("undrawn", f"{end}, tied to the free pin {each.core}")
                for end in (each.terminal, each.card)
                if end is not None and end not in ported
            ]
            if each.wires and (each.core, each.point) not in given:
                found.append(Fault("undrawn", f"the name of the point that {each.terminal} is on"))
            if each.terminal is None:
                continue
            for wire in each.alone:
                far = screws.far(wire, each.terminal)
                # A name never lists a strip or a supply, which `Screws.text` gives no text.
                if far is None or not (isinstance(far, RailId) or screws.text(far)):
                    continue
                if (each.core, far) not in listed:
                    found.append(Fault("undrawn", f"{far} in the name at {each.terminal}"))
    return found


def _asked(built: BuiltProject, sheet: BuiltSheet, used: Users) -> _Asked:
    """Return what *sheet* asks its page to draw. *used* is what `users` returns for it."""
    screws = Screws(built)
    strips = screws.strips
    supplied = {p.id: p.rails for p in built.points if p.origin == "rail" and p.name}
    elsewhere = {
        name
        for other in built.sheets
        if other is not sheet
        for block in other.blocks
        for name in _starts(block)
    }
    uses = Counter(name for each in built.sheets for block in each.blocks for name in _uses(block))
    # The odd return of each Return pin that has one, by the pin.
    switched = odd_returns(built)
    lands = {pin: cords.lands for pin, cords in chained_cords(built).items()}
    found = _Asked()
    on: dict[NodeId, frozenset[NodeId]] = {p.id: frozenset(p.pins) for p in built.points}
    steps: list[_Step] = []
    # The points of the `as` names in the headers, and the names that a line starts at because a
    # block or a `ret=` names them.
    headed: set[NodeId] = set()
    begun: set[BuiltPointRef] = set()
    outlets = Outlets(built)
    found.outlets |= {(pin, False) for pin in outlets.used if outlets.elsewhere(sheet.number, pin)}
    # The Return pins on a cable that a load above ends at. What stands after such a pin is drawn once.
    cabled: set[NodeId] = set()

    def returns(ref: BuiltRef) -> list[BuiltRef]:
        """Note where each Return pin of load *ref* ends, and return the contacts of its odd returns.

        The line of a Return pin with an odd return ends at the last pin
        of the last contact. Loads that share a Return pin on a cable join
        before its core, so only the first of them notes what follows.
        """
        contacts: list[BuiltRef] = []
        seen = set(cabled)
        for line in ref.pins:
            if len(line) < 2 or line[-1].pin in seen:
                continue
            last: BuiltPinAt | None = line[-1]
            seen.add(line[-1].pin)
            if line[-1].pin in lands:
                cabled.add(line[-1].pin)
            chain = switched.get(line[-1].pin)
            for contact in chain.contacts if chain else ():
                contacts.append(contact)
                into = contact.pins[0] if contact.pins else ()
                last = into[-1] if into else None
            if last is None or last.point is None:
                continue
            found.returns[last.pin] = last.point
            if chain is not None:
                found.switched[last.pin] = found.switched.get(last.pin, 0) + 1
        return contacts

    def nowhere(ref: BuiltRef) -> bool:
        """Say whether *ref* is a bank that no wire ends at."""
        return bool(ref.pins) and all(line and screws.bare(line[0].pin) for line in ref.pins)

    def idle(item: BuiltPower | BuiltRow | BuiltEnd) -> bool:
        """Say whether *item* only feeds banks that no wire ends at, so that the page draws none of it."""
        if isinstance(item, BuiltEnd):
            return not isinstance(item.item, BuiltGround) and all(map(nowhere, _parts(item.item)))
        return isinstance(item, BuiltPower) and bool(item.body) and all(map(idle, item.body))

    def walk(
        item: BuiltPower | BuiltRow | BuiltEnd,
        lines: list[set[NodeId]],
        ended: Mapping[NodeId, set[NodeId]],
    ) -> None:
        # *lines* holds the pins and the points that each line into *item* comes from, and *ended*
        # the pins that the rows around *item* end at, by the point of the row's `as` name.
        if isinstance(item, BuiltPower) and idle(item):
            return
        match item:
            case BuiltEnd():
                _follow(item.item, lines, steps)
            case BuiltRow():
                for each in item.items:
                    lines = _follow(each, lines, steps)
            case BuiltPower():
                lines = [line for source in item.sources for line in _follow(source, [], [])]
                # A block that starts at the name of a row around it goes on from the row's line.
                lines = [line.union(*(ended.get(each, ()) for each in line)) for line in lines]
        match item:
            case BuiltEnd():
                if isinstance(item.item, BuiltGround):
                    found.marks[item.item.name] += 1
                heads: tuple[BuiltItem, ...] = (item.item,)
                for ref in _parts(item.item) if item.kind == "load" else ():
                    heads += tuple(returns(ref))
                for outlet in outlets.of(sheet.number, item.item):
                    if outlet.name is not None:
                        found.led[outlet.at.pin] = outlet
                        found.outlets |= {(outlet.at.pin, True)} if outlet.away else set()
            case BuiltRow():
                heads = item.items
                headed.update(p for name in _uses(replace(item, body=())) for p in name.points)
                inside = Counter(name for each in item.body for name in _starts(each))
                for name in item.points:
                    if isinstance(name, PinArrow):
                        # `undrawn_ends()` asks for this arrow, by its wire.
                        continue
                    # A row with a body needs no line to the name when only blocks in it use the name.
                    needed = not item.body or uses[name] > inside[name]
                    for point in name.points:
                        # A point lists a bank and not its terminals.
                        last = {
                            each
                            for each in set().union(*lines)
                            if screws.bank_of.get(each, each) in on[point]
                        }
                        ended = {**ended, point: last}
                        for each in last if needed else ():
                            found.leave(each, point, each)
                    if name in elsewhere:
                        found.away.update(name.points)
            case BuiltPower():
                heads = ()
                names = (*item.sources, item.ret)
                begun.update(name for name in names if isinstance(name, BuiltPointRef))
                found.rails.update(
                    RailId(source.name)
                    for source in item.sources
                    if isinstance(source, BuiltRailRef)
                )
                # The pin that each line of the block starts at. The name of a supply output's
                # rail stands for a one-pin start on it. A bank is a rail too, and `screws` asks
                # for the terminal that each of its rows passes.
                for ref in (ref for source in item.sources for ref in _parts(source)):
                    if isinstance(ref, BuiltBankRef):
                        bank = BankId(ref.device, ref.part)
                        # The name of a full bank lists only the rail.
                        if (id(item), screws.one(bank)) in used.left and not screws.landed(bank):
                            found.rails.add(bank)
                        continue
                    for line in ref.pins:
                        rails = supplied.get(line[-1].point) if line and line[-1].point else None
                        if len(line) == 1 and rails is not None:
                            found.outputs[line[-1].pin] = rails
                        elif line:
                            found.started.add(line[-1].pin)
        for ref in (ref for head in heads for ref in _parts(head)):
            key = (ref.device, ref.part)
            if nowhere(ref):
                continue
            # The page draws a terminal or a core once, however many items name it, and `named` asks
            # for its cell. An item can have no pin, because the build reports its line.
            if ref.device not in strips or not any(ref.pins):
                found.parts[key] = found.parts.get(key, 0) + 1
            for line in ref.pins:
                if line and isinstance(line[0].pin, BankId):
                    found.full.setdefault(line[0].pin, set()).add(line[0].wire or id(ref))
            pins = found.pins.setdefault(key, set())
            pins.update(pin.pin for line in ref.pins if line for pin in (line[0], line[-1]))
            for line in filter(None, ref.pins):
                found.named.update(pin.pin for pin in (line[0], line[-1]))
                # A wire to a pin in a ZIPLink cable ends at the module's terminal.
                into = lands.get(line[0].pin, line[0].pin) if line[0].wire else line[0].pin
                wires = found.into.setdefault(into, set())
                wires.update([line[0].wire] if line[0].wire is not None else [])
        if not isinstance(item, BuiltEnd):
            for each in item.body:
                walk(each, lines, ended)

    # Each end of a wire at a terminal or a core that a place of the sheet puts there.
    for wire in built.wires:
        ends = wire.drawn or (wire.start, wire.end)
        found.screws.update(
            end
            for end, places in zip(ends, wire.places, strict=True)
            if tag_of(end) in strips and any(p.sheet == sheet.number for p in places)
        )
    for block in sheet.blocks:
        walk(block, [], {})
    for wire in built.wires:
        if wire.point in headed:
            found.by_name.update(wire.drawn or (wire.start, wire.end))
    found.by_name &= found.screws - found.named - found.started
    for other in built.sheets if found.by_name else ():
        found.by_name -= _row_ends(other.blocks, begun)
    found.screws -= found.by_name
    for come, pin in steps:
        found.before.setdefault(pin, set()).update(come)
    # The wires at each terminal and at the others of its bar, with the two ends of each.
    at: dict[NodeId, list[tuple[WireId, NodeId, NodeId]]] = {}
    for wire in built.wires:
        one, two = wire.drawn or (wire.start, wire.end)
        if wire.kind != "bar":
            at.setdefault(screws.one(one), []).append((wire.id, one, two))
            at.setdefault(screws.one(two), []).append((wire.id, two, one))
    for come, pin in steps:
        # A row goes on from a terminal to the next pin, or to another branch that ends with it.
        ends = {lands.get(pin, pin), *come}
        for each in come:
            for wire, near, far in at.get(screws.one(each), ()):
                # The bar joins two of its own terminals, so a row between them needs no line.
                barred = near != each and screws.one(far) == screws.one(each)
                comes = wire in found.into.get(each, ()) or far in found.before.get(each, ())
                if far in ends and not comes and not barred:
                    found.leave(each, far, near)
    # A row that goes on from a terminal can come to it along the bar. The line from the terminal
    # before it stands for no wire, and another item that names one of the two can draw it. No cell
    # draws a bank that no wire ends at.
    times = Counter(pin for _, pin in steps)
    for come, pin in reversed(steps):
        once = times[pin] == 1 and not screws.bare(pin)
        for each in come if pin in found.left and once else ():
            if times[each] == 1 and each != pin and screws.one(each) == screws.one(pin):
                found.leave(each, pin, pin)
    return found


def _sides(cell: Cell) -> list[tuple[Port, str | None]]:
    """Return each port of *cell* with the net of the cell that it is on, or None when it has none.

    A part keeps a port on its W side and one on its E side. A port whose
    side is closed has no net.
    """
    nets = groups(cell)
    if cell.token == "part":
        return [
            (port, side if side in nets else None)
            for port, side in ((cell.w, "W"), (cell.e, "E"))
            if port is not None
        ]
    if cell.w is None:
        return []
    return [(cell.w, nets[0] if nets else None)]


def _ends(
    port: Port,
    net: Joined | None,
    wires: dict[WireId, BuiltWire],
    here: set[NodeId],
    screws: Screws,
    at: tuple[int, int] | None,
    page: str | None,
) -> list[Fault]:
    """Return what is wrong with the wire ends that *port* draws, on its net *net*.

    The port draws an end of each wire that it lists or claims.
    The wire must end at the port's pin, at a pin that a
    name gives, or, for a name of the wire's point, at a pin that the
    page does not draw. The net must hold both ends of the wire. A page
    need not draw each link of a jumper bar, so a bar that a port lists is
    not checked.
    """
    found: list[Fault] = []
    # A name is told by what it lists, as its text prints it, or by its point.
    where = port.pin or " / ".join(str(name) for name in port.names) or port.point
    listed = port.wires
    if port.wire is not None and port.wire not in listed:
        # A wire that is missing from `Port.wires` is still checked for a wrong end or line.
        listed = (*listed, port.wire)
    for name in listed:
        wire = wires.get(name)
        if wire is not None and wire.kind == "bar":
            continue
        ends = (wire.drawn or (wire.start, wire.end)) if wire is not None else ()
        held = wire is not None and (
            any(_on(port, end, screws) for end in ends)
            or (port.pin is None and wire.point is not None and port.point == wire.point)
        )
        if wire is None or not held:
            found.append(Fault("misnamed", f"{name} at {where}", at, page, ends=_first(port)))
        elif net is None or not all(_holds(net.ports, wire, end, here, screws) for end in ends):
            text = f"the line of {name} at {where}"
            found.append(Fault("undrawn", text, at, page, wire=name, ends=ends))
    return found


def _starts(item: BuiltPower | BuiltRow | BuiltEnd) -> list[BuiltPointRef]:
    """Return the `as` name of each point that a block in *item* starts from, at any depth."""
    if isinstance(item, BuiltEnd):
        return []
    found = [name for each in item.body for name in _starts(each)]
    if isinstance(item, BuiltPower):
        found += [s for s in item.sources if isinstance(s, BuiltPointRef) and s.name]
    return found


def _uses(item: BuiltPower | BuiltRow | BuiltEnd) -> list[BuiltPointRef]:
    """Return the `as` name that each block, `ret=` and header in *item* names, at any depth."""
    if isinstance(item, BuiltEnd):
        return []
    heads = (*item.sources, item.ret) if isinstance(item, BuiltPower) else item.items
    todo: list[BuiltItem | None] = list(heads)
    found = [name for each in item.body for name in _uses(each)]
    while todo:
        each = todo.pop()
        if isinstance(each, BuiltBranches):
            todo += each.items
        elif isinstance(each, BuiltPointRef) and each.name:
            found.append(each)
    return found


def _row_ends(
    items: Sequence[BuiltPower | BuiltRow | BuiltEnd], names: Set[BuiltPointRef]
) -> set[NodeId]:
    """Return where the lines of each row with one of *names* end, in *items* at any depth."""
    found: set[NodeId] = set()
    for item in items:
        if isinstance(item, BuiltEnd):
            continue
        if isinstance(item, BuiltRow) and not names.isdisjoint(item.points):
            lines: list[set[NodeId]] = []
            for each in item.items:
                lines = _follow(each, lines, [])
            found.update(*lines)
        found |= _row_ends(item.body, names)
    return found


def _follow(item: BuiltItem, lines: list[set[NodeId]], steps: list[_Step]) -> list[set[NodeId]]:
    """Return the pins and the points that each line leaves *item* from.

    *lines* holds those that each line into *item* comes from. The function
    adds a step to *steps* for each pin that a line runs into.
    """
    match item:
        case BuiltPartRef() | BuiltBankRef():
            into = zip_longest(item.pins, lines[: len(item.pins)], fillvalue=())
            steps += [(set(come), line[0].pin) for line, come in into if line]
            return [{line[-1].pin} if line else set() for line in item.pins]
        case BuiltPointRef():
            return [{point} for point in item.points]
        case BuiltWindow():
            return lines
        case BuiltBranches() if item.kind != "or":
            for each in item.items:
                lines = _follow(each, lines, steps)
            return lines
        case Meeting():
            joins: list[set[NodeId]] = [set() for _ in item.points]
            for each, into, onto in zip(item.items, item.into, item.onto, strict=True):
                come = [lines[i] if i < len(lines) else set() for i in into]
                for i, line in zip(onto, _follow(each, come, steps), strict=True):
                    joins[i] |= line
            return joins
        case BuiltBranches():
            outs = [_follow(each, lines, steps) for each in item.items]
            return [set().union(*line) for line in zip_longest(*outs, fillvalue=())]
        case BuiltLines():
            each_line = zip_longest(item.places, lines[: len(item.places)], fillvalue=None)
            return [
                line
                for place, come in each_line
                if place is not None
                for line in _follow(place, [come or set()], steps)
            ]
        case _:
            return [set()]


def _parts(item: BuiltItem) -> list[BuiltRef]:
    """Return each part reference in *item*, at any depth."""
    match item:
        case BuiltPartRef() | BuiltBankRef():
            return [item]
        case BuiltLines():
            return list(item.places)
        case BuiltBranches():
            return [ref for each in item.items for ref in _parts(each)]
        case _:
            return []


def _unstubbed(pages: Sequence[Grid], built: BuiltProject) -> list[PinId]:
    """Return each earth pin and each Return pin of a device on *pages* that nothing draws.

    A device counts when it is not drawn as a block, and a glyph of one of
    the pages draws one of its parts with a symbol that has a pin for the
    stub (`Glyph.stubs`). Its earth pins are the pins of the entries of
    `earth_ends()`. Its Return pins are those that no part holds and
    that the build has on a point. One page draws each of
    them, and the other pages need not.
    """
    kinds = ("part", "end", "source")
    on_page = {
        (g.device, name)
        for grid in pages
        for g in grid.glyphs
        if g.kind in kinds
        for name in g.stubs
    }
    drawn = {
        p.pin
        for grid in pages
        for cell in grid.cells.values()
        for p in (cell.w, cell.e)
        if p is not None
    }
    drawn |= {p.pin for grid in pages for stub in grid.stubs for p in stub.pins}
    ends = earth_ends(built)
    found: list[PinId] = []
    for device in built.devices:
        if device.drawn_as == "block":
            continue
        pins: list[str] = []
        if (device.tag, "earth") in on_page:
            pins += [pin for entry, _ in ends.get(device.tag, ()) for pin in entry.pins]
        if (device.tag, "return") in on_page:
            pins += [pin for pin in device.returns if device.points.get(pin) is not None]
        # A pin in a socket of the device's tag has the id of the socket's pin, as a port has.
        shown = (PinId(device.tag, device.seated.get(pin, pin)) for pin in pins)
        found += [each for each in shown if each not in drawn]
    return found


def stretches(pages: Sequence[Grid]) -> list[Stretch]:
    """Return each stretch of line of a sheet whose pages are *pages*."""
    parent: dict[Place, Place] = {}

    def root(place: Place) -> Place:
        parent.setdefault(place, place)
        while parent[place] != place:
            parent[place] = parent[parent[place]]
            place = parent[place]
        return place

    ends: dict[Place, Port] = {}
    for k, page in enumerate(pages):
        for at, cell in page.cells.items():
            gone = _cut(page, cell)
            for group in groups(cell):
                port = None if gone else cell.port(group)
                places: list[Place] = [(k, at, side) for side in SIDES if side in group]
                for place in places:
                    parent[root(place)] = root(place if port is not None else places[0])
                    if port is not None:
                        ends[place] = port
                    facing = _facing(page, *at, place[2])
                    if facing is not None:
                        parent[root(place)] = root((k, facing[:2], BACK[place[2]]))
                if not gone or not places:
                    continue
                far = _answer(pages, k, at)
                if far is None:
                    continue
                for side in SIDES:
                    if side in pages[far[0]].cells[far[1]].sides:
                        parent[root(places[0])] = root((*far, side))
    of: dict[Place, list[Place]] = {}
    for place in sorted(parent):
        of.setdefault(root(place), []).append(place)
    return [
        Stretch(
            {place: ends[place] for place in places if place in ends},
            frozenset(
                (k, at) for k, at, _ in places if pages[k].cells[at].token in ("wire", "crossing")
            ),
        )
        for places in of.values()
    ]


def _ends_on(lines: Sequence[Stretch], place: Place) -> tuple[NodeId, ...]:
    """Return a pin that the line at *place* ends at, or else a name or a point, or nothing.

    The line is the stretch and not the net, which goes on through names
    to pins whose own lines are right. A crossing is on two stretches, and
    its cell does not say which, so it gives nothing.
    """
    on = [line for line in lines if place in line.ends or place[:2] in line.cells]
    if len(on) != 1:
        return ()
    ports = sorted(on[0].ports, key=lambda port: port.pin is None)
    return tuple(end for port in ports for end in _first(port))[:1]


class _Lines:
    """Finds the stretches at the ends of a wire or of a mounting, and says whether they join the two."""

    def __init__(
        self,
        pages: Sequence[Grid],
        lines: Sequence[Stretch],
        here: Collection[NodeId],
        screws: Screws,
    ) -> None:
        self.pages = pages
        self.lines = lines
        self.screws = screws
        self.here = here
        self.at = {place: line for line in lines for place in line.ends}
        # The first cell that draws each pin, and the point that the pin is on.
        self.stands: dict[NodeId, tuple[int, tuple[int, int]]] = {}
        self.point: dict[NodeId, NodeId | None] = {}
        # The ports of each stretch, of each stub, and of each name that no line leaves.
        self.held = [tuple(line.ends.values()) for line in lines]
        for k, page in enumerate(pages):
            self.held += [(*stub.pins, stub.to) for stub in page.stubs]
            for at, cell in sorted(page.cells.items()):
                for port in cell.ports:
                    if port.pin is not None:
                        self.stands.setdefault(port.pin, (k, at))
                        self.point.setdefault(port.pin, port.point)
                    elif not cell.sides:
                        self.held.append((port,))
        # The index in `held` of each group that a pin or a name is in, and of each that has a
        # name of a point.
        self.of: dict[NodeId, set[int]] = {}
        self.named: dict[NodeId | None, set[int]] = {}
        for i, ports in enumerate(self.held):
            for port in ports:
                for name in map(screws.one, _labels(port)):
                    self.of.setdefault(name, set()).add(i)
                if port.pin is None:
                    self.named.setdefault(port.point, set()).add(i)

    def heads(self, line: Stretch) -> list[Port]:
        """Return the port of each head that *line* starts at.

        The module docstring says what a head is.
        """

        def starts(place: Place) -> bool:
            """Say whether a line leaves the cell of *place* there, and none runs into the cell."""
            k, at, side = place
            name = self.pages[k].cells[at].token == "name"
            return side != "W" and (name or (k, at, "W") not in self.at)

        return [port for place, port in line.ends.items() if starts(place)]

    def lost(self, ends: tuple[NodeId, NodeId], point: NodeId | None) -> NodeId | None:
        """Return the end of *ends* that the pages do not join to the other end, or None.

        One stretch joins the two ends, or a name of *point* on the stretch
        at each end does. The far end comes first, because a wire mostly
        runs into it. An end that the sheet neither names nor draws needs a
        name of *point* somewhere on the pages, also when the sheet draws
        another terminal of its jumper bar. For any other end, each terminal
        of a bar stands for the others (`Screws.one`).
        """
        one, two = (self.of.get(self.screws.one(end), set()) for end in ends)
        if one & two:
            return None
        names = self.named.get(point, set()) if point is not None else set()
        for end, held in ((ends[1], two), (ends[0], one)):
            if not (held & names or (end not in self.here and names)):
                return end
        return None

    def strays(self, ends: tuple[NodeId, NodeId]) -> bool:
        """Say whether lines join a device to other terminals of a jumper bar, and none to the right one.

        One of *ends* is the device's and the other the terminal, or the answer
        is False. The module docstring states the rule. The answer is False too
        when no line joins the two, not even at another terminal.
        """
        exact, banks = self.screws.exact, self.screws.bank_of
        one, two = map(exact, ends)
        device = two if one in banks else one
        if not isinstance(device, PinId) or not (one in banks or two in banks):
            return False
        on_one, on_two = (self.of.get(self.screws.one(end), set()) for end in ends)
        near = False
        for i in on_one & on_two:
            heads = self.heads(self.lines[i]) if i < len(self.lines) else []
            starts, stops = ([p for p in self.held[i] if _on(p, end, self.screws)] for end in ends)
            for p, q in product(starts, stops):
                if p is q:
                    continue
                if (p in heads and two in banks) or (q in heads and one in banks):
                    return False
                if one in map(exact, _labels(p)) and two in map(exact, _labels(q)):
                    return False
                near = True
        return near

    def fault(
        self,
        text: str,
        end: NodeId,
        ends: tuple[NodeId, ...],
        wire: WireId | None = None,
        kind: str = "undrawn",
    ) -> Fault:
        """Return a fault of *kind* at the first cell that draws *end*."""
        if end not in self.stands:
            return Fault(kind, text, wire=wire, ends=ends)
        k, at = self.stands[end]
        return Fault(kind, text, at, self.pages[k].label, wire=wire, ends=ends)


def _has_name(line: Stretch | None, point: NodeId | None) -> bool:
    """Say whether a name or an arrow of *point* is at an end of *line*."""
    return (
        line is not None
        and point is not None
        and any(p.pin is None and p.point == point for p in line.ends.values())
    )


def _unjoined(drawn: _Lines, built: BuiltProject, sheet: BuiltSheet, asked: _Asked) -> list[Fault]:
    """Return a fault for each wire and each mounting that the lines of the sheet do not draw.

    The module docstring states the rules. *drawn* holds the lines of the
    sheet, and *asked* what the sheet asks for.
    """
    screws = drawn.screws
    wires = {wire.id: wire for wire in built.wires}

    def leads(line: Stretch | None, wire: BuiltWire, pin: NodeId) -> bool:
        """Say whether *line*, which runs into *pin*, leads to the other end of *wire*."""
        far = [end for end in wire.drawn or (wire.start, wire.end) if end != pin]
        return line is not None and (
            any(_on(p, end, screws) for p in line.ends.values() for end in far)
            or _has_name(line, wire.point)
        )

    # The page draws the place where a cable's wire lands after the cable's core, on the pin's
    # line. The wire leaves the place there, so its W port names no wire.
    cords = chained_cords(built).values()
    landings = {each.lands for each in cords}
    found: list[Fault] = []
    unfed: set[WireId] = set()
    for k, page in enumerate(drawn.pages):
        for at, cell in sorted(page.cells.items()):
            port = cell.w
            if port is None or port.pin is None:
                continue
            line = drawn.at.get((k, at, "W"))
            wire = wires.get(port.wire) if port.wire is not None else None
            if wire is not None and not leads(line, wire, port.pin):
                unfed.add(wire.id)
                ends = wire.drawn or (wire.start, wire.end)
                found.append(
                    Fault("undrawn", str(wire.id), at, page.label, wire=wire.id, ends=ends)
                )
            # The line into a terminal can come from the bar, and not from a wire.
            # A line can also come from a name of the terminal, as in a block that starts at it.
            named = line is not None and any(port.pin in p.names for p in line.ends.values())
            free = named or port.pin in landings or port.pin in screws.bar_of
            if port.wire is None and not free:
                if any(leads(line, wires[w], port.pin) for w in asked.into.get(port.pin, ())):
                    text = f"no wire into {port.pin}"
                    found.append(Fault("misnamed", text, at, page.label, ends=(port.pin,)))
    drawing = drawing_sheets(built)
    for wire in built.wires:
        if wire.kind == "bar" or sheet.number not in drawing[wire.id] or wire.id in unfed:
            continue
        ends = wire.drawn or (wire.start, wire.end)
        end = drawn.lost(ends, wire.point)
        if end is not None:
            found.append(drawn.fault(str(wire.id), end, ends, wire.id))
        elif drawn.strays(ends):
            found.append(drawn.fault(str(wire.id), ends[1], ends, wire.id, "strayed"))
    cores: set[NodeId] = {cord.pin for each in cords for cord in each.cords}
    cores |= {each.core for cable in built.free_pins for each in cable.pins}
    for tie in _ties(built, drawn.stands):
        # A row asks for the line of a mounting when its own line runs from one pin to the other.
        # A row that starts at a mounted device asks for no line to what carries the device.
        places = {*tie, drawn.point[tie[0]]}
        if any(pin in cores or not places.isdisjoint(asked.before.get(pin, ())) for pin in tie):
            end = drawn.lost(tie, drawn.point[tie[0]])
            if end is not None:
                found.append(drawn.fault(f"the line between {tie[0]} and {tie[1]}", end, tie))
    return found


def _unled(drawn: _Lines, asked: _Asked) -> list[Fault]:
    """Return a fault for each wire of `Outlet.wires` that is not on the line from its output to a name."""
    found: list[Fault] = []
    for k, page in enumerate(drawn.pages):
        for at, cell in sorted(page.cells.items()):
            if cell.glyph is None or page.glyphs[cell.glyph].kind != "end" or cell.e is None:
                continue
            led = asked.led.get(cell.e.pin) if cell.e.pin is not None else None
            if led is None:
                continue
            line = drawn.at.get((k, at, "E"))
            links = [drawn.pages[n].link(to, side) for n, to, side in (line.ends if line else ())]
            named = _has_name(line, led.at.point)
            found += [
                Fault("undrawn", f"{wire} at {led.at.pin}", at, page.label, wire, (led.at.pin,))
                for wire in led.wires
                if not named or any(link is None or wire not in link.wires for link in links)
            ]
    return found


def _repeated(
    pages: Sequence[Grid], lines: Sequence[Stretch], asked: _Asked, screws: Screws
) -> list[Fault]:
    """Return a fault for each cell that brings in a wrong wire, and for each wire that *pages* draw again.

    The list also holds a fault for each wire from a pin on the power line of
    a strip (`Glyph.device`) to a terminal of the strip. The line of the pin
    has not passed the symbol of that terminal. It also holds a fault for each
    symbol before that power line that the wires of several returns come into.
    """
    found: list[Fault] = []
    bars = {bar.id for bar in screws.bars.values()}
    brought: dict[WireId, set[NodeId]] = {}
    for page in pages:
        for at, cell in sorted(page.cells.items()):
            port = cell.w
            if port is None or port.pin is None or port.wire is None:
                continue
            fault = Fault("", f"{port.wire} into {port.pin}", at, page.label, ends=(port.pin,))
            pins = brought.setdefault(port.wire, set())
            # Two device pins can share the lead that one wire lands on. The first one lists the wire.
            lead = port.pin not in pins and all(isinstance(p, PinId) for p in (port.pin, *pins))
            if port.wire not in asked.into.get(port.pin, {port.wire}):
                found.append(replace(fault, kind="misnamed"))
            if pins and not lead:
                found.append(replace(fault, kind="repeated"))
            if not pins and port.wire not in port.wires:
                found.append(replace(fault, kind="unlisted"))
            pins.add(port.pin)
    for line in lines:
        left = Counter(port.pin for (_, _, side), port in line.ends.items() if side == "E")
        # The strips whose power line this is.
        strips = {
            glyph.device
            for k, at, _ in line.ends
            if (index := pages[k].cells[at].glyph) is not None
            if (glyph := pages[k].glyphs[index]).kind == "rail"
        } - {None}
        for pin in left:
            if left[pin] < 2 or not isinstance(pin, TerminalId | CoreId):
                continue
            if pin.tag not in strips:
                found.append(Fault("repeated", f"the line that leaves {pin}", ends=(pin,)))
        for (k, at, side), port in sorted(line.ends.items()) if strips else ():
            if port.pin is None:
                continue
            if tag_of(port.pin) in strips:
                into = pages[k].link(at, "W") if side == "E" else None
                come = set(into.wires if into else ()).intersection(port.wires) - bars
                if len(come) > 1:
                    text = f"{len(come)} returns into one symbol of {port.pin}"
                    found.append(Fault("misjoined", text, at, pages[k].label, ends=(port.pin,)))
                continue
            for wire in screws.built.wires:
                far = screws.far(wire.id, port.pin)
                if far is not None and tag_of(far) in strips:
                    text = f"{far}, the end of {wire.id}"
                    found.append(Fault("undrawn", text, at, pages[k].label, ends=(far,)))
    return found


def _unfed(
    pages: Sequence[Grid], lines: Sequence[Stretch], built: BuiltProject, screws: Screws
) -> list[Fault]:
    """Return a fault for each terminal of a jumper bar that nothing on its line feeds.

    The module docstring states the rule.
    """
    into: dict[NodeId, set[NodeId]] = {}
    for wire in built.wires:
        start, end = wire.drawn or (wire.start, wire.end)
        if screws.one(start) != screws.one(end):
            into.setdefault(screws.one(end), set()).add(start)
    # A line can come to the bar from a terminal of no bar, so the walk goes through those too.
    cells = {
        (k, at): (cell.w.pin, cell.w.point)
        for k, page in enumerate(pages)
        for at, cell in sorted(page.cells.items())
        if cell.w is not None
        and cell.w.pin is not None
        and (cell.token == "screw" or cell.w.pin in screws.bar_of)
    }

    def feeds(bar: NodeId, point: NodeId | None, place: Place, port: Port) -> bool:
        """Say whether *port*, at *place*, stands for something that feeds *bar*."""
        if port.pin is None:
            if port.point != point or place[2] != "W":
                return port.point == point
            # A line that runs into a name goes on from there to another place. Only the name at
            # the end of a return says where the line comes from.
            k, at, _ = place
            glyph = pages[k].cells[at].glyph
            if glyph is None or pages[k].glyphs[glyph].kind != "return":
                return False
            return any(
                start in port.names if port.names else isinstance(start, RailId | SupplyId)
                for start in into.get(bar, ())
            )
        # Two symbols of a terminal of no bar are one screw. So one with no line on its left is fed
        # when the other is.
        starts = "W" not in pages[place[0]].cells[place[1]].sides
        if place[:2] in fed or starts and port.pin not in screws.bar_of and port.pin in screwed:
            return True
        # A terminal only carries the feed on, so its own feed has to be there.
        return port.pin in into.get(bar, ()) and place[:2] not in cells

    # A block can start at a terminal, and another place shows what feeds the bar.
    fed = {
        (k, at)
        for k, at in cells
        if (glyph := pages[k].cells[at].glyph) is not None
        and pages[k].glyphs[glyph].kind == "source"
    }
    screwed = {cells[at][0] for at in fed}
    more = True
    while more:
        more = False
        for line in lines:
            for at in {place[:2] for place in line.ends} & cells.keys() - fed:
                pin, point = cells[at]
                if any(feeds(screws.one(pin), point, *end) for end in line.ends.items()):
                    fed.add(at)
                    screwed.add(pin)
                    more = True
    return [
        Fault("undrawn", f"what feeds {pin}", at, pages[k].label, ends=(pin,))
        for (k, at), (pin, _) in cells.items()
        if (k, at) not in fed and pin in screws.bar_of
    ]


def _ties(built: BuiltProject, drawn: Collection[NodeId]) -> list[tuple[NodeId, NodeId]]:
    """Return each two pins of *drawn* that a mounting or a cable joins.

    A pre-made lead joins two pins through a pin of its own that no page
    draws. So a pin that is not in *drawn* joins the pins on its two sides.
    """
    beside: dict[NodeId, list[NodeId]] = {}
    for one, two in built.ties:
        beside.setdefault(one, []).append(two)
        beside.setdefault(two, []).append(one)
    found: dict[tuple[NodeId, NodeId], None] = {}
    for one, two in built.ties:
        for start, after in ((one, two), (two, one)):
            if start not in drawn:
                continue
            seen = {start}
            todo = [after]
            while todo:
                pin = todo.pop()
                if pin in seen:
                    continue
                seen.add(pin)
                if pin not in drawn:
                    todo += beside[pin]
                elif (pin, start) not in found:
                    found[start, pin] = None
    return list(found)


def _bare_names(pages: Sequence[Grid]) -> list[Fault]:
    """Return a fault for each `as` name in a row that no line of the pages comes to or leaves.

    When the block that starts from a name starts no line, no other rule
    asks for the line to the name. A name in a header is left out here. A
    name of a row that the build rejects has no point, and needs no line.
    """
    lined: set[tuple[NodeId, str]] = set()
    bare: dict[tuple[NodeId, str], Fault] = {}
    for page in pages:
        for at, cell in sorted(page.cells.items()):
            if cell.glyph is None or cell.w is None or cell.w.point is None:
                continue
            glyph = page.glyphs[cell.glyph]
            if glyph.kind not in ("point", "arrow") or glyph.across:
                continue
            name = (cell.w.point, glyph.text)
            if cell.sides:
                lined.add(name)
            else:
                text = f"the line to the name {glyph.text}"
                bare.setdefault(name, Fault("loose", text, at, page.label, ends=(cell.w.point,)))
    return [fault for name, fault in bare.items() if name not in lined]


def _in_air(
    pages: Sequence[Grid],
    lines: Sequence[Stretch],
    built: BuiltProject,
    left: Mapping[NodeId, Mapping[NodeId, Set[NodeId]]],
    screws: Screws,
) -> list[Fault]:
    """Return a fault for each pin where a row goes on and the page draws no line that does.

    The module docstring states the rule. *left* holds what a row goes on to
    from each pin (`_Asked.left`).
    """
    of = {place: line for line in lines for place in line.ends}
    wired = {wire.point for wire in built.wires if wire.point is not None}
    earths = {RailId(rail.name) for rail in built.rails if rail.earth}
    # The pins that a line leaves, and the first cell of each pin that no line leaves there.
    reached: set[NodeId] = set()
    in_air: dict[NodeId, Fault] = {}
    # The pins of `in_air` with a symbol of a row, and not only the symbol where a feed ends.
    rows: set[NodeId] = set()
    # What stands on the lines of the names that give each terminal.
    named: dict[NodeId, set[NodeId]] = {}
    # The terminals of bars that a line comes to. `fed` holds each of them that a line leaves too,
    # with the pins on the lines that leave it.
    landed: set[NodeId] = set()
    fed: dict[NodeId, set[NodeId]] = {}
    for k, page in enumerate(pages):
        for at, cell in sorted(page.cells.items()):
            if cell.glyph is None or _cut(page, cell):
                continue
            if (
                cell.token == "screw"
                and cell.w is not None
                and cell.w.pin is not None
                and cell.w.pin in screws.bank_of
            ):
                come = of[k, at, "W"].ends if "W" in cell.sides else {}
                if len(come) > 1:
                    on = {
                        end.pin
                        for side in SIDES
                        if side in cell.sides and side != "W"
                        for end in of[k, at, side].ends.values()
                        if end.pin is not None
                    }
                    landed.add(cell.w.pin)
                    if on - {cell.w.pin}:
                        fed.setdefault(cell.w.pin, set()).update(on | {cell.w.pin})
            part = cell.token == "part"
            # The symbol where the line of a feed ends does not stand for the row that goes on. An
            # error of the build can leave a feed with no line, and the symbol then says nothing.
            ended = cell.token == "screw" and cell.sides != ""
            row = page.glyphs[cell.glyph].kind in _ON
            goes_on = row or ended
            for port, sides in ((cell.w, "W" if part else "NES"), (cell.e, "E")):
                if port is None or not (goes_on or port.pin is None):
                    continue
                going = [of[k, at, side] for side in SIDES if side in sides and side in cell.sides]
                if port.pin is None:
                    # A name that gives a terminal, such as "TB-1 / P", stands for it on its line.
                    # A row from an earth pin starts at a name that gives the pin, such as "M1 PE".
                    on = {
                        name
                        for line in going
                        for end in line.ends.values()
                        for name in _labels(end)
                    }
                    for name in port.names:
                        if isinstance(name, _PLACED) or (
                            port.point in earths and name != port.point
                        ):
                            named.setdefault(name, set()).update(on)
                elif any(len(line.ends) > 1 for line in going):
                    reached.add(port.pin)
                elif port.point in wired and (part or port.pin in left):
                    text = f"the line at {port.pin}, which ends in the air"
                    fault = Fault("loose", text, at, page.label, ends=(port.pin,))
                    in_air.setdefault(port.pin, fault)
                    if row:
                        rows.add(port.pin)
    reached |= {pin for pin in named.keys() & left.keys() if named[pin] >= set(left[pin])}
    # A name of another terminal of the bar can lead to each pin that has a wire from the terminal.
    # "strayed" then tells of the wrong terminal, and the symbol where the feed ends adds nothing.
    for pin in (in_air.keys() - rows) & left.keys():
        own = {to for to, starts in left[pin].items() if pin in starts}
        bar = [on for name, on in named.items() if screws.one(name) == screws.one(pin)]
        if own and own <= set().union(*bar):
            reached.add(pin)
    # The line to a terminal of a bar can end there when the row goes on from other terminals of the
    # bar, or from a name of the terminal.
    for pin in in_air.keys() & landed & left.keys():
        if all(
            to in named.get(pin, ()) or any(to in fed.get(start, ()) for start in starts - {pin})
            for to, starts in left[pin].items()
        ):
            reached.add(pin)
    return [fault for pin, fault in in_air.items() if pin not in reached]


def _terminals(
    pages: Sequence[Grid],
    built: BuiltProject,
    sheet: BuiltSheet,
    named: Collection[NodeId],
    by_name: Collection[NodeId],
    used: Users,
) -> list[Fault]:
    """Return a fault for each terminal that *pages* draw and the build did not place on *sheet*.

    The list also holds a fault for each terminal that the build placed on
    *sheet* and the pages draw nowhere, and for each terminal that the
    pages draw more than once. *named* holds the pins that the sheet names,
    and *by_name* the terminals that an `as` name stands for. *used* is what
    `users` returns for *sheet*. The module docstring states the rules.
    """
    # A row of the sheet names a terminal or takes a wire from it, or a block starts at it. The
    # build can place that wire on another sheet only. A bank stands for a terminal only where a
    # wire ends at it, because the bank was full (`Screws.text`).
    landed = {end for wire in built.wires for end in wire.drawn or (wire.start, wire.end)}
    placed: set[NodeId] = {
        pin
        for pin in (*named, *used.blocks)
        if isinstance(pin, (TerminalId, CoreId)) or (isinstance(pin, BankId) and pin in landed)
    }
    # The wires of each terminal that the sheet asks a symbol or a name for.
    asking: dict[NodeId, set[WireId]] = {}
    drawing = drawing_sheets(built)
    # The wires that join two terminals of one bar, and the pins that each sheet names. A row that
    # runs along the bar can ask for such a wire and name neither of its ends.
    screws = Screws(built)
    tied = screws.tied
    names = {
        each.number: {at.pin for ref, _ in row_refs(each, {}) for line in ref.pins for at in line}
        for each in (built.sheets if tied else ())
    }
    for wire in built.wires:
        ends = wire.drawn or (wire.start, wire.end)
        # A row of the sheet can draw a wire from a terminal that another sheet puts there, such
        # as the terminal that feeds an output's common.
        if sheet.number in drawing[wire.id]:
            placed.update(end for end in ends if isinstance(end, _PLACED))
        for end, places in zip(ends, wire.places, strict=True):
            # The block whose `as` names the point of an end draws an arrow for it. The rows on
            # the other sheet draw the end itself.
            if isinstance(end, _PLACED) and any(
                p.sheet == sheet.number and p.kind != "as" for p in places
            ):
                placed.add(end)
                # A bar is drawn by the line between its terminals, or by a name of the terminal
                # before it (`Screws.rail`). So the end of a bar asks for no symbol.
                along = (
                    frozenset(ends) in tied
                    and not names[sheet.number].issuperset(ends)
                    and any(end in names[n] for n in wire.sheets if n != sheet.number)
                )
                if wire.kind != "bar" and end not in by_name and not along:
                    asking.setdefault(end, set()).add(wire.id)
    # The sheet that draws a free pin draws the module's terminal that the pin is tied to. Only
    # a `.pin()` puts a wire on that terminal, and a `.pin()` is on no sheet.
    for cable in built.free_pins:
        if cable.sheet == sheet.number:
            placed |= {each.terminal for each in cable.pins if each.terminal is not None}
    # The sheet draws the cores under each pin that it names, and the terminal where the last one ends.
    cords = drawn_cords(built)
    chained = chained_cords(built)
    placed |= {chained[pin].lands for pin in named if pin in chained}
    drawn: dict[NodeId, list[tuple[int, tuple[int, int]]]] = {}
    # A name can give a terminal, as "TB-1 / P" over a block whose first row leaves TB:1.
    given = {name for page in pages for stub in page.stubs for name in stub.to.names}
    for k, page in enumerate(pages):
        for at, cell in sorted(page.cells.items()):
            port = cell.w
            if port is None or _cut(page, cell):
                continue
            given.update(port.names)
            if cell.token == "screw" and isinstance(port.pin, _PLACED):
                drawn.setdefault(port.pin, []).append((k, at))
    found: list[Fault] = []
    landings = {each.lands for each in cords.values()}
    seated = {end for tie in built.ties for end in tie}
    bars = {bar.id for bar in screws.bars.values()}
    for pin, cells in sorted(drawn.items(), key=str):
        if pin not in placed:
            for k, at in cells:
                found.append(Fault("unplaced", str(pin), at, pages[k].label, ends=(pin,)))
            continue
        if len(cells) < 2:
            continue
        on = [pages[k].cells[at] for k, at in cells]
        times: Counter[WireId | None] = Counter(
            wire for cell in on if cell.w for wire in {*cell.w.wires, cell.w.wire} if wire
        )
        # Each symbol, with the sides where a line leaves it, and whether it brings a wire of its
        # own. No row names the terminal that a return passes, so the line into it says which
        # wire comes in and ends there.
        symbols: list[tuple[Port, set[str], bool]] = []
        for (k, at), cell in zip(cells, on, strict=True):
            if cell.w is not None:
                link = pages[k].link(at, "W")
                come = {*(link.wires if link else ())}.intersection(cell.w.wires) - bars
                mine = any(times[wire] == 1 for wire in {cell.w.wire, *come})
                symbols.append((cell.w, set(cell.sides) - {"W"}, mine))
        again = sorted((w for w, n in times.items() if n > 1 and w in asking.get(pin, ())), key=str)
        # Each symbol of a full bank stands for another terminal that the bank does not have.
        if not again and isinstance(pin, BankId):
            continue
        # A row that brings a wire of its own is right. The others of its block share a symbol.
        shared = [(port, sides) for port, sides, mine in symbols if not mine]
        rails = [block for port, _ in shared if (block := used.block(port))]
        most = max(1, len(used.blocks.get(pin, ())))
        brings = any(sides and mine for _, sides, mine in symbols)
        apart = len(set(rails)) == len(rails) and len(shared) + brings <= most
        # The line of a mounting or a pre-made cable is no wire, and it ends at the terminal too.
        own = pin in seated or all(any(times[w] == 1 for w in port.wires) for port, _ in shared)
        if not again and apart and own and all(sides for _, sides in shared):
            continue
        # A ZIPLink core draws its landing even when a row names the terminal too.
        if not again and len(cells) == 2 and pin in landings:
            kinds = {
                pages[k].glyphs[g].kind
                for k, at in cells
                if (g := pages[k].cells[at].glyph) is not None
            }
            if "derived" in kinds and kinds.intersection({"terminal", "source", "end"}):
                continue
        k, at = cells[-1]
        text = f"{pin} drawn {len(cells)} times"
        found += [
            Fault("twice", text, at, pages[k].label, wire=wire, ends=(pin,))
            for wire in again or [None]
        ]
    # The text names one wire, so that it differs from the fault of a pin that a row names.
    undrawn = sorted(asking.keys() - drawn.keys() - given, key=str)
    found += [
        Fault("undrawn", f"{pin}, the end of {min(asking[pin], key=str)}", ends=(pin,))
        for pin in undrawn
    ]
    return found


class Users(NamedTuple):
    """The blocks from a bank whose rows use each terminal of the bank, by the `id()` of the block (`Screws.homes`).

    `blocks` holds the block of each row that names a terminal or takes a
    wire from it. A row outside such a block counts as 0. `takers` holds the
    block of the row that takes each wire, by the terminal and the wire. A
    wire that a row outside such a block takes has no entry there. Rows of
    two blocks can take one wire, as two outputs of a PLC at V1 do, and the
    first row draws it. `left` holds each block whose rail a row leaves, with
    the bar of the bank. A row whose first item only goes on from a terminal
    that a row above draws leaves no rail. A row leaves no rail either when
    another row draws its wire from the bank.
    """

    blocks: dict[NodeId, set[int]]
    takers: dict[tuple[NodeId, WireId], int]
    left: set[tuple[int, NodeId]]

    def block(self, port: Port) -> int:
        """Return the block whose row takes a wire from the symbol at *port*, or 0."""
        if port.pin is None:
            return 0
        found = (self.takers.get((port.pin, wire), 0) for wire in port.wires)
        return next(filter(None, found), 0)


def users(sheet: BuiltSheet, screws: Screws) -> Users:
    """Return the blocks from a bank whose rows use each terminal of *sheet*."""
    homes = screws.homes(sheet.blocks)
    found = Users({}, {}, set())
    # The wires that the items above have drawn. A header draws its wire before any load, sense or
    # feed that brings the same one.
    drawn: set[WireId | None] = set()
    headed = {
        line[0].wire
        for row in rows_in(sheet.blocks)
        for head in row.items
        for ref in _parts(head)
        for line in ref.pins
        if line
    }

    def walk(item: BuiltPower | BuiltRow | BuiltEnd) -> None:
        heads: tuple[BuiltItem, ...] = ()
        if not isinstance(item, BuiltPower):
            heads = (item.item,) if isinstance(item, BuiltEnd) else item.items
        # The places that the line into the first item starts at or runs to.
        first: set[NodeId | None] = set()
        for k, into in (
            (k, line[0])
            for k, head in enumerate(heads)
            for ref in _parts(head)
            for line in ref.pins
            if line
        ):
            far = screws.far(into.wire, into.pin)
            fresh = into.wire not in (drawn | headed if isinstance(item, BuiltEnd) else drawn)
            if not k:
                first.add(screws.one(into.pin))
                first.add(screws.one(far) if far and fresh else None)
            drawn.add(into.wire)
            # No line leaves the terminal at the end of a row.
            for pin in (far, None if isinstance(item, BuiltEnd) else into.pin):
                if pin is not None:
                    home = homes.get((id(item), screws.one(pin)), 0)
                    found.blocks.setdefault(pin, set()).add(home)
                    if pin == far and into.wire is not None and home:
                        found.takers.setdefault((pin, into.wire), home)
                        if fresh and screws.one(pin) in first:
                            found.left.add((home, screws.one(pin)))
        for each in () if isinstance(item, BuiltEnd) else item.body:
            walk(each)

    for block in sheet.blocks:
        walk(block)
    return found


class _Reasons:
    """Says whether the build has a reason for a line, reading the wires and the points of the build once."""

    def __init__(self, built: BuiltProject, screws: Screws) -> None:
        self.screws = screws
        self.links = built.links
        self.ties = built.ties
        # The ends that each tie of mounting joins, and the pins of the pre-made cables that the
        # page draws no core of, such as an extension into a field box. A walk from a pin passes
        # through those pins (`tied`). A ZIPLink cable draws its cores, so a line past them needs
        # a reason of its own.
        self.joined: dict[NodeId, list[NodeId]] = {}
        for a, b in built.ties:
            self.joined.setdefault(a, []).append(b)
            self.joined.setdefault(b, []).append(a)
        cored = drawn_cords(built)
        coreless = {
            (cord.tag, cord.type)
            for pin, cords in chained_cords(built).items()
            if pin not in cored
            for cord in cords.cords
        }
        self.cabled: set[NodeId] = set()
        todo = list(built.devices)
        while todo:
            d = todo.pop()
            todo += d.fitted
            if d.premade and (d.tag, d.type) in coreless:
                self.cabled |= {PinId(d.tag, d.seated.get(name, name)) for name in d.points}
        self.through: dict[NodeId, set[NodeId]] = {}
        self.unwired = {p.id for p in built.points if not p.wired}
        self.points = {wire.point for wire in built.wires if wire.point is not None}

    def wired(self, ports: list[Port], strips: Set[NodeId] = frozenset()) -> bool:
        """Say whether the build has a reason for a line between two of *ports*.

        *strips* holds the bars that a name on the line stands for when it gives only a strip.
        The reason is a wire or a link between two of their pins, a tie of
        mounting between them, such as a ZIPLink cable's pin in the card,
        or a point that the build gave no wire, such as an
        overload mounted on its contactor. A name or an arrow stands for
        every pin of its point. A line between two cells of one pin needs
        no wire: a header that names a contact twice draws it twice. Nor
        does a line between two terminals of one jumper bar. Any other line
        at a terminal of a bar needs something at another port that a wire
        joins to the bar.
        """
        pins = {self.screws.one(p.pin) if p.pin is not None else None for p in ports}
        if len(ports) > 1 and len(pins) == 1 and None not in pins:
            return True
        if {p.point for p in ports if p.point is not None} & self.unwired:
            return True
        given = [set(map(self.screws.one, _labels(p))) for p in ports]
        for i, here in enumerate(given):
            others = [each for k, each in enumerate(given) if k != i]
            for bar in here.intersection(self.screws.bar_of.values()):
                # A mounting is tied to one terminal of the bar, and not to the others.
                on = [p.pin for p in ports if p.pin is not None and self.screws.one(p.pin) == bar]
                joined = {bar}.union(self.screws.wired[bar], *map(self.tied, on))
                if not strips & joined and not any(not o or o & joined for o in others):
                    return False
        # A name stands for both ends of each wire of its point.
        if {p.point for p in ports if p.pin is None} & self.points:
            return True
        drawn = set().union(*given)
        if any(self.screws.wired[start] & drawn for start in drawn):
            return True
        for link in self.links:
            if all(PinId(link.device, pin) in drawn for pin in link.pins):
                return True
        # A plug pin in its socket needs no wire, such as a ZIPLink cable's pin in the card
        # (`BuiltProject.ties`).
        if any(drawn.issuperset(tie) for tie in self.ties):
            return True
        # Nor does a line through a pre-made cable that the page draws no core of, such as
        # the extension from PX1:BN to the field box's pin BX:24V.
        near = drawn.union(*map(_labels, ports))
        return any(not near.isdisjoint(self.tied(pin)) for pin in near)

    def tied(self, pin: NodeId) -> set[NodeId]:
        """Return the ends that mounting ties to *pin* through the pins of pre-made cables.

        The walk crosses each tie from *pin*, and passes on through each pin
        of a pre-made cable, as `ferrule.ends.Ends.tied` does. It leaves out
        *pin* and the cable's pins.
        """
        if pin in self.through:
            return self.through[pin]
        found: set[NodeId] = set()
        seen = {pin}
        todo = list(self.joined.get(pin, ()))
        while todo:
            here = todo.pop()
            if here in seen:
                continue
            seen.add(here)
            if here in self.cabled:
                todo += self.joined.get(here, ())
            else:
                found.add(here)
        self.through[pin] = found
        return found
