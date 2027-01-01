"""The grid of one ladder page: cells on tracks and columns, and the rule that joins them.

A `Grid` is plain data. A track is one level line, and a column is one
upright strip. Each cell holds one token. The token and the cell's open
sides say what the cell joins:

- "wire": every open side is one net. The sides give the shape: a level
  wire is "EW", a wire down is "NS", a corner is "ES", and a tee is "ESW".
  The loop of a sensor that a wire passes through stands around a level
  wire (`Glyph.kind` "window"). It changes nothing that the cell joins.
- "crossing": the line from W to E crosses the line from N to S and does
  not join it. The cell holds two nets, and it is the only cell that
  does. The composer sets it where a level line and an upright line both
  run through one cell (`ferrule.grid.pen`). No glyph stands on one.
- "part": a part with a pin on each side, such as a contact or a coil. The
  W side and the E side are two nets.
- "screw": a terminal, a core or one screw of a device. The line runs
  through it, so its sides are one net. A spare core of a cable is a
  screw with no open side and no port, which joins nothing
  (`Glyph.spares`).
- "name": the place where a line starts or ends at the name of a rail or
  of a point. Every name cell and every arrow cell of one point on a page
  is one net.
- "arrow": the place where a line ends at the name of a point that a
  block of another sheet starts from, or starts at the name of a point
  that a row of another sheet names. A name of a point is a "name" when
  the row and every block are on this sheet.

A cell owns the links on its E side and on its S side (`Cell.east`,
`Cell.south`). The link on its W side is the E link of the cell to its
left, and the link on its N side the S link of the cell above
(`Grid.link`). So each edge between two cells has one owner, and a line
can't be drawn twice over one edge or joined on one side only.
`Cell.sides` lists the open sides: its E and S are the cell's own
links, and its N and W repeat the links of the neighbors, as a
reader's view of them. A side that faces no open side is "loose"
(`ferrule.grid.nets`), which no composed grid has. `groups()` returns the nets inside one cell. No other rule joins
anything, so `ferrule.grid.nets` reads what a page connects from the
cells alone. A junction is a wire cell with three or more open sides,
and the look draws its dot.

A `Link` names the built point that its line is on and the wires of the
build that run along it. The composer sets the links and stamps their
wires from the build's wires (`ferrule.grid.compose`). No later step
works out a wire or a point from where the lines run. The wires of a
link join nothing. The check of `ferrule.grid.nets` reads them only at
the loop of a sensor and on the line of an output.

A `Glyph` says what a part, a screw, a name or an arrow draws: its symbol,
its texts and the cells that it takes. The cells of the glyph name it by
its index. A `Track` says how far its line stands below the line before
it, by kind. Neither changes what the cells join.

A sheet that does not fit on one page is cut into pages, and each page is
a `Grid` of its own (`ferrule.grid.cut`). A line that a cut goes through
ends at an arrow on the page before the cut, and it starts at a name on
the page after. Both stand for the line's point. Their glyphs are of the
kinds "onward" and "from", and each names the page that holds the other.
The arrows of a cut between two tracks stand on a track of the kind
"arrows", and the names on a track of the kind "names".

A `Stub` is the one thing that joins and is not a cell. It draws an earth
pin or a Return pin of a device that no row draws, on a short line under
the device's glyph, to the name of the pin's point. A cell for it would
need a track under every load.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Literal

if TYPE_CHECKING:
    from ferrule.grid.uses import Crossed
    from ferrule.ids import NodeId, PinId, WireId

Token = Literal["wire", "crossing", "part", "screw", "name", "arrow"]
GlyphKind = Literal[
    "part",
    "terminal",
    "core",
    "end",
    "source",
    "derived",
    "rail",
    "point",
    "arrow",
    "return",
    "pin",
    "ground",
    "onward",
    "from",
    "window",
]
PlugPin = Literal["in", "out", "earth", "return"]
"""A pin of a glyph's symbol that a chevron can stand at (`Glyph.plugs`)."""
TrackKind = Literal["head", "row", "line", "block", "close", "names", "arrows"]
Side = Literal["N", "E", "S", "W"]

SIDES: tuple[Side, ...] = ("N", "E", "S", "W")
# The kinds of glyph that draw a name and no symbol.
NAME_KINDS: frozenset[GlyphKind] = frozenset(
    {"rail", "point", "arrow", "return", "pin", "ground", "onward", "from"}
)
# The kinds of glyph that a page cut puts where it goes through a line.
CUT_KINDS: frozenset[GlyphKind] = frozenset({"onward", "from"})
# The symbols of the capsule over the cores of a cable, a span that may have one line.
CAPSULES: frozenset[str] = frozenset({"cable", "shielded_cable"})
# The neighbor on each side as (tracks down, columns right), and the side that faces back.
STEP: dict[Side, tuple[int, int]] = {"N": (-1, 0), "E": (0, 1), "S": (1, 0), "W": (0, -1)}
BACK: dict[Side, Side] = {"N": "S", "E": "W", "S": "N", "W": "E"}


@dataclass(frozen=True)
class Port:
    """What one net of a cell is in the built project.

    `pin` is the pin on that side of a part, or the pin of a screw, such as
    LS1:2. `point` is the id of the built point that the pin or the name
    is on, or None when the build left it on no point. `names` lists what a
    name cell stands for: the name of its rail, and each pin that the name
    gives, such as the output of a supply that the rail starts at or the
    terminal in "TB-8 / N1". The name of a block that starts from a bank
    can give no terminal, as in "TC / P". It then lists the bank. At an
    arrow to a device that no row draws, it is the pin of the device. At the
    name of an output beside its symbol, it is the rail or the supply name
    that the wire of the output ends at.

    `wire` is the id of the wire of the build that the row brings into the
    pin (`BuiltPinAt.wire`). The composer sets it on the W port of a part,
    a terminal or a core that a row, a block or an end names. It is None
    on the E port, on a name, on an arrow and when the row brings no wire
    into the pin.

    Where rows meet at the pin (`ferrule.grid.joined`), the composer lists
    the wires of the other rows in `wires`.

    `wires` lists the id of each wire of the build whose end the port
    draws, sorted: each wire whose way the stamper runs from or to the
    port (`ferrule.grid.stamp`). It holds `wire` when the page draws that
    wire. Every port that draws an end of a wire lists it: the ports of
    parts, screws, names and arrows, and the ports of a stub.
    It can list a wire of another sheet that no link of this sheet
    carries, where the way of that wire starts or ends at the port. The port
    of an output at the symbol of its device lists each wire of the output
    that leaves by the line there (`ferrule.grid.outlets`).
    """

    pin: NodeId | None
    point: NodeId | None
    names: tuple[NodeId, ...] = ()
    wire: WireId | None = None
    wires: tuple[WireId, ...] = ()


@dataclass(frozen=True)
class Link:
    """The line between a cell and the cell to its E or below it.

    `point` is the id of the built point that the line is on, or None
    when the build left it on no point. `wires` holds the id of each wire
    of the build that runs along the link, in sorted order. A link that
    several wires share, such as one on the line from a pin to the place
    where it splits to two branches of an `Or`, has the id of each. A wire
    runs along links of each sheet that draws it whole (`BuiltWire.sheets`).
    A wire of an output, such as X1 of a transformer, also runs along the line
    from the symbol to the name of the output's point (`ferrule.grid.outlets`).
    `wires` is empty when no wire of the build runs along it.
    """

    point: NodeId | None
    wires: tuple[WireId, ...] = ()


@dataclass(frozen=True)
class Cell:
    """One cell of the grid.

    `sides` holds the open sides, in the order N, E, S, W: the sides of
    the links of the cell and of the links of the cells to its W and N.
    `glyph` is the index in `Grid.glyphs` of the glyph that the cell is a
    line of, and `line` is that line. Both are None on a crossing, and on
    a wire that no sensor stands around. `w` is the
    port of the W side of a part, and of the one net of a screw, a name or
    an arrow. `e` is the port of the E side of a part, and it is None at a
    bare lead (`Glyph.pins`). `number` is the text
    that stands over the wire into the cell: a wire number or a rail's
    name. `east` and `south` are the links that the cell owns, on its E
    side and its S side, or None where the side is closed. `comments` holds
    the text of each `comment()` whose block, row or end draws its first
    symbol here, the outermost first.

    `slant` is True on a wire cell where the wire to a later row of a `chain()` leaves the
    line of the row before by the S side. The sides join as in any tee, and the page draws a
    slant there in place of a dot (`ferrule.grid.placed.Placed.arms`).
    """

    token: Token
    sides: str
    glyph: int | None = None
    line: int | None = None
    w: Port | None = None
    e: Port | None = None
    number: str | None = None
    east: Link | None = None
    south: Link | None = None
    comments: tuple[str, ...] = ()
    slant: bool = False

    @property
    def ports(self) -> tuple[Port, ...]:
        """The ports of the cell: the W side's, then the E side's."""
        return tuple(p for p in (self.w, self.e) if p is not None)

    def port(self, group: str) -> Port | None:
        """Return the port of net *group* of the cell, or None on a wire and on a crossing."""
        match self.token:
            case "part":
                return self.e if group == "E" else self.w
            case "screw" | "name" | "arrow":
                return self.w
            case "wire" | "crossing":
                return None


@dataclass(frozen=True)
class Glyph:
    """What one part, screw, name or arrow draws, on one track for each of its lines.

    `kind` says what the glyph is:

    - "part", "terminal" or "core": a part of a device, a terminal of a
      strip or a core of a cable, in a header.
    - "end": the load, the sense or the feed where a row ends.
    - "source": a part that a block starts from.
    - "derived": a terminal or a core that no row names, where the build
      starts or lands the wire of a line.
    - "rail": the name over a rail, or over a line that starts at a
      screw that the page draws in another place.
    - "point": the name of a point where a line starts or ends, when the
      row that names the point and every block that starts from it are
      on this sheet.
    - "arrow": the name of a point where a line goes on to another sheet
      or comes from one, or where the line of an output, such as X1 of a
      transformer, does. It is also the name of a pin where a line goes on
      to a device that no row draws, such as "R3-A1".
    - "return": the name where a Return pin ends on another point than
      its block's `ret=`.
    - "pin": the earth pin of a device where a row ends, as in
      `feed(M1.earth)`. The line runs up to the earth pin of the symbol
      over it (`joins`), or the name of the pin stands there, such as
      "MTR1:PE". Its cell is a "screw" with the pin. The earth pin of a
      block device is an "end".
    - "ground": the earth mark of the rail where a row ends, as in
      `feed(PE)`. Its cell is a "screw" with the rail.
    - "onward": the arrow where a line goes on to another page of its
      sheet. Its cell is an "arrow".
    - "from": the name where a line comes from another page of its
      sheet. Its cell is a "name".
    - "window": the loop of a sensor, such as a current transformer,
      around the lines that pass through it. Each of its cells is a "wire",
      because the lines are not cut there. It has no pins. `loop` is the
      number of the one line inside, or None when every line is.

    `symbol` is the symbol that the build gives the part
    (`BuiltPart.symbol`), such as "coil", and "terminal" on a strip or a
    cable. Every symbol set lists it. It is "box" when the device type
    writes a `symbol=` that no set lists, and for a reference to a part
    that the device does not have. A part of a PLC card that would be a
    plain box has the symbol of the card (`ferrule.grid.spans.Prints`).
    `symbol` is None on each kind of `NAME_KINDS`, which draws its
    text only. `track` and
    `column` are the cell of line 0. Line i is the cell i tracks below it.
    When `across` is True, line i is the cell i columns right of it. That
    is the name of several points over the rails of a block, which the
    sheet writes once over a bracket. `text` is the tag of a part, or the
    words of a name. `pins` holds the name of the pin on the W side and on
    the E side of each line, as `Symbol.pin("in", line)` and
    `Symbol.pin("out", line)` place them. An output with a bare lead has its
    name here and no port in its cell: no wire lands on it, or the figure of
    its transformer has its wires. `description` is the device's
    description. `device` and `part` name the part in the built project.
    On the name of a right rail, `device` is the tag of the strip that a
    `ret=` names a terminal or a bank of.
    `stubs` holds each stub that the glyph's symbol has a pin for: "earth",
    "return", both or none. The composer is told this for each symbol,
    because it reads no symbol set. A stub hangs only under a glyph that
    lists it.
    `page` is the label of the page that holds the other end of the line,
    such as "4.1", on a glyph of kind "onward" or "from". It is None on
    every other kind.

    `parts` is empty unless the glyph is a span: the parts of one block
    device on tracks under each other, drawn as one box.
    It then holds the part of each line, and `part` is the first
    of them. A part of several lines, such as a channel with two pins that
    a row uses, stands there once for each of its lines. The line of a free
    pin holds a part only when the pin is the last one of the part. A line
    with the part "" and no pin is empty. It stands on a track that no row
    of the device takes, beside a part of several lines.
    The tracks of a span are rows, each as tall as its row needs.

    A span whose symbol is in `CAPSULES` is the capsule of a cable over a
    run of its cores, in one column. It can have empty lines too.
    Its kind is "core", "derived" or "end", and it may
    have one line. Its last lines can be spare cores, cores that no wire
    of the build ends at. `spares` holds the marking of each, in the order
    of the lines, and each draws a stub that ends "spare". A spare's cell is a
    "screw" with no open side and no port, on a track that the composer
    adds for it. `parts` holds the core of each line that a row wires,
    then the marking of each spare. A capsule can hold spares only, under
    the rows that it stands beside. `spares` is empty on every other glyph.
    `colors` holds (core, color) for each core of the cable that prints a color
    after its marking, such as ("1", "BK"). A core drawn alone has it too.

    `plugs` holds a count for each pin of a part that goes through molded
    plugs, as (pin, line, count): "in" or "out" of a line, or the pin
    "return" or "earth" of a stub under the glyph. The symbol draws that
    many chevrons at the pin (`BuiltDevice.plugs`).

    `cable` is the class of the pre-made cable whose core the glyph
    draws, such as "ZL_C0_CBL20", on a core that the composer puts
    between a pin and the terminal where its wire lands (`drawn_cords`).
    The tag and the class together tell the cable.
    `cable` is None on every other glyph.

    `notes` lists lines of text about spare conductors, one for each line
    that prints. On the first capsule of a field cable, and on the first
    glyph of a device with a cordset or a pigtail, they are the notes of
    `.spare()`, each with its conductors, such as "RD, WH cut". On
    the device, the line "WH spare" lists the spare leads with no note.
    `notes` is empty on every other glyph.

    `wire` is the id of the wire of the build that a name draws by itself,
    because the name lists both of its ends. Such a name stands where a
    block starts from the output of a supply, as "24vdc" for
    `PWS1.pos("24vdc")`. `wire` is None on every other glyph.

    `joins` is the index of the glyph whose earth pin the line of a glyph of
    kind "pin" runs to. That glyph stands over this one in the same column.
    `joins` is None on every other glyph. A page cut between the two makes
    it None, and the page then prints the name of the pin.

    `interlocked` lists the index of each glyph further down that a mechanical
    interlock links to this one. Both draw the poles of a device in a branch
    of joined rows (`ferrule.grid.joined`), and no other device stands in
    the way of the line. It is empty on every other glyph.

    `output` is the pin of the supply output that the name of a rail stands
    for, such as `PS1:-` for "PS1 / 0V". The names of its cell list that pin
    only when a wire lands on it. `output` is None on every other glyph.

    `cites` lists each pin where two sheets share a line at this glyph
    (`ferrule.grid.uses`), such as LS1:14 or the output T1:X1. The arrow at the
    pin lists it, and so does each name and each symbol of another sheet that
    stands for the pin. For the name of a row, that is the pin where the row
    ends. It is empty on every other glyph.

    `mark` is the side of a contact as the row writes it, ".nc", ".no" or nothing.
    The page does not print it.
    """

    kind: GlyphKind
    symbol: str | None
    track: int
    column: int
    lines: int
    text: str
    nc: bool = False
    pins: tuple[tuple[str | None, str | None], ...] = ()
    description: str | None = None
    device: str | None = None
    part: str | None = None
    across: bool = False
    stubs: frozenset[str] = frozenset()
    page: str | None = None
    parts: tuple[str, ...] = ()
    wire: WireId | None = None
    spares: tuple[str, ...] = ()
    plugs: tuple[tuple[PlugPin, int, int], ...] = ()
    cable: str | None = None
    notes: tuple[str, ...] = ()
    joins: int | None = None
    interlocked: tuple[int, ...] = ()
    loop: int | None = None
    output: PinId | None = None
    cites: tuple[NodeId, ...] = ()
    colors: tuple[tuple[str, str], ...] = ()
    mark: str = ""

    @property
    def printed(self) -> tuple[tuple[str, ...], ...]:
        """What the core on each line prints: its marking, and its color when it has one. An empty line prints nothing."""
        colors = dict(self.colors)
        wired = [first or last for first, last in self.pins[: self.lines - len(self.spares)]]
        return tuple(
            () if core is None else (core, colors[core]) if core in colors else (core,)
            for core in (*wired, *self.spares)
        )


@dataclass(frozen=True)
class Stub:
    """A pin of a device that no row draws, on a short line from a glyph to a name.

    `glyph` is the index of the glyph that the stub hangs under. `name` is
    the pin of the symbol that the stub leaves, "earth" or "return", as
    `ferrule.symbols` names it. `pins` holds a port for each pin of the
    device that the stub draws. `to` is the port of the name at the end of
    the stub: the earth rail, or the point of the Return pins with each
    screw that their wires land on.

    The pins and the name are one net. That net is joined to every name
    and arrow of its point on the page, as an arrow is.

    `wire` is the id of a wire of the build from one of the pins to the
    point of `to`, the smallest such id. It is None when the build has no
    such wire.

    `cites` lists the pins of another sheet that the name stands for, as it does
    on a `Glyph`.
    """

    glyph: int
    name: Literal["earth", "return"]
    pins: tuple[Port, ...]
    to: Port
    wire: WireId | None = None
    cites: tuple[NodeId, ...] = ()


@dataclass(frozen=True)
class Track:
    """How far a track stands from the track before it.

    - "head": the names over the rails of a block.
    - "row": the first line of a row, of a branch of an `Or` or of a load.
    - "line": a further line of the same row, such as L2 under L1.
    - "block": the first line of a block that shares the rails of the
      block before it.
    - "close": a track that stands as close to the track before it as
      their texts allow (`close_tracks`). It is a free pin of a ZIPLink
      cable under another one of the same cable, or the row of a ground
      wire under the symbol that its line runs up to.

    `pitch` is the least distance in points from the track to the track
    before it. `ferrule.grid.place.pitched` sets it from the texts of the
    whole sheet, for a "close" track and for one at a fixed space under
    another (`fixed_tracks`). It is 0 before that, and for every other
    track. Each page that a cut makes of the track keeps it or widens it
    (`ferrule.grid.place.place`).
    """

    kind: TrackKind
    pitch: float = 0.0


@dataclass(frozen=True)
class Range:
    """The tracks of one block, row, load, sense or feed of a sheet.

    `kind` is "end" for a load, a sense or a feed. It is "branch" for a
    block, a row or an end with a comment that the page draws as a branch of
    joined rows (`ferrule.grid.joined`), and for an arrow that belongs to the
    row above it (`ferrule.grid.uses.RowArrow`). No page ends before a branch.
    The range takes the tracks from `track` up to `stop`, and `stop` is not
    one of them. Its arrows and everything in its body are among them. `depth` counts the
    blocks and rows that the range is inside, so a block of the sheet
    itself has depth 0. `file` and `line` are the place of the block, the
    row or the end in the drawing file. `groups` holds each `Group` of a
    device whose parts the block, the row or the end draws, at any depth,
    as "PLC1.inputs". The cut reads it to find where a block may break.
    `comment` is the text of the `comment()` that describes the block, the
    row or the end. It is None when there is no comment, or when the sheet
    draws no symbol of the item.
    """

    kind: Literal["block", "row", "end", "branch"]
    track: int
    stop: int
    depth: int
    file: str
    line: int
    groups: frozenset[str] = frozenset()
    comment: str | None = None


@dataclass(frozen=True)
class Problem:
    """Something that the grid cannot show. `kind` is "collision" when two things need one cell.

    `hint` says how to fix it, when the usual hint of its finding does not fit.
    """

    kind: str
    track: int
    column: int
    text: str
    hint: str = ""


Ask = Literal["sides", "fits", "along"]
"""What the cut asks about a page.

"sides" asks on which sides the page reaches past its frame. "fits" asks
whether the page fits, and "along" whether it is too long along its rows.
"""


@dataclass(frozen=True)
class Grid:
    """One page as cells.

    `cells` holds each cell that is not blank, by (track, column). `end`
    is the column where the rows end. `rail` is the column of the return
    rail of a block that stands in no other block. It stands right of `end`,
    and no line need run in it. `title` and `label` are the page's
    title and its number as the title band prints them. `stubs` holds the
    earth and return stubs of the page. `ranges` holds the tracks of each
    block, row and end. On a page that a cut made, each range covers only
    its tracks on that page.

    `piece` says which piece of its sheet a page is. A sheet that is cut
    between tracks and between columns is a table of pieces, and `piece`
    holds the row and the column of the page in that table. The sheet
    itself, and its first page, is (0, 0).

    `runs` holds the run of each wire that the links carry: the number
    of links of the sheet that it runs along. Each page of the sheet
    keeps the runs of the whole sheet.

    `apart` is True when the sheet does not join the rows that end at one
    place (`ferrule.grid.joined`).

    `crossed` holds each pin that a text on another page of the sheet stands
    for, and each such `as` name (`ferrule.grid.uses.CrossedSheet`). It is
    empty until a cut has parted a pin or a name from such a text.
    """

    label: str
    title: str
    tracks: tuple[Track, ...]
    columns: int
    cells: Mapping[tuple[int, int], Cell]
    glyphs: tuple[Glyph, ...]
    end: int
    rail: int
    stubs: tuple[Stub, ...] = ()
    problems: tuple[Problem, ...] = ()
    ranges: tuple[Range, ...] = ()
    piece: tuple[int, int] = (0, 0)
    runs: Mapping[WireId, int] = field(default_factory=dict)
    apart: bool = False
    crossed: Crossed = frozenset()

    def link(self, at: tuple[int, int], side: Side) -> Link | None:
        """Return the link on side *side* of the cell at *at*, or None where that side is closed.

        The cell owns its E link and its S link. Its W link is the E link
        of the cell to its left, and its N link the S link of the cell
        above.
        """
        track, column = at
        cell = self.cells.get(at)
        if cell is None or side not in cell.sides:
            return None
        match side:
            case "E" | "S":
                return cell.east if side == "E" else cell.south
            case "W":
                far = self.cells.get((track, column - 1))
                return far.east if far is not None else None
            case "N":
                far = self.cells.get((track - 1, column))
                return far.south if far is not None else None


def groups(cell: Cell) -> tuple[str, ...]:
    """Return the nets inside *cell*, each as the open sides that it joins.

    This is the whole rule of what a token joins. A part keeps its W side
    apart from its E side. A crossing keeps the level line apart from the
    upright line. Every other token joins all its open sides. A name and
    an arrow are a net with no side open too, because the name alone joins
    them to the other names of their point.
    """
    match cell.token:
        case "part":
            return tuple(side for side in "WE" if side in cell.sides)
        case "crossing":
            return ("EW", "NS")
        case "name" | "arrow":
            return (cell.sides,)
        case "wire" | "screw":
            return (cell.sides,) if cell.sides else ()


def parts_of(glyph: Glyph) -> tuple[tuple[int, str | None], ...]:
    """Return the first line of each part that *glyph* draws, with the part.

    A span names the part of each line. A spare core of a cable's capsule is
    no part that a row names, so its line is left out. Any other glyph
    draws `Glyph.part` on its first line.
    """
    if glyph.parts:
        lines = range(glyph.lines - len(glyph.spares))
        return tuple((n, glyph.parts[n]) for n in lines if not goes_on(glyph, n))
    return ((0, glyph.part),)


def goes_on(glyph: Glyph, line: int) -> bool:
    """Say whether line *line* of span *glyph* draws the part of the line above it, such as IN1- of a channel.

    The value is False for a capsule, because each core has one line.
    """
    part = glyph.parts[line]
    return (
        line > 0 and part != "" and part == glyph.parts[line - 1] and glyph.symbol not in CAPSULES
    )


def cells_of(glyph: Glyph) -> tuple[tuple[int, int], ...]:
    """Return the cell of each line of *glyph*, as (track, column)."""
    if glyph.across:
        return tuple((glyph.track, glyph.column + i) for i in range(glyph.lines))
    return tuple((glyph.track + i, glyph.column) for i in range(glyph.lines))


def columns_of(glyph: Glyph) -> range:
    """Return the columns that the lines of *glyph* stand in."""
    return range(glyph.column, glyph.column + (glyph.lines if glyph.across else 1))


def tracks_of(glyph: Glyph) -> range:
    """Return the tracks that the lines of *glyph* stand on."""
    return range(glyph.track, glyph.track + (1 if glyph.across else glyph.lines))


def refers(glyph: Glyph) -> bool:
    """Say whether *glyph* stands for a pin that is drawn at another place.

    A name does, and so does the symbol that a block starts at. The symbol of
    a part in a row draws the pin itself.
    """
    return glyph.kind in NAME_KINDS or glyph.kind == "source"


def goes_out(grid: Grid, glyph: Glyph) -> bool:
    """Say whether *glyph* is an arrow that a line of *grid* runs into, and not one that a line starts at."""
    sides = {side for at in cells_of(glyph) if at in grid.cells for side in grid.cells[at].sides}
    return glyph.kind == "arrow" and sides <= {"W", "N"}


def renumbered(glyphs: Iterable[Glyph], moved: Mapping[int, int]) -> tuple[Glyph, ...]:
    """Return *glyphs* with each index in `joins` and `interlocked` changed to its new number in *moved*.

    An index that is not in *moved* is left out.
    """
    return tuple(
        glyph
        if glyph.joins is None and not glyph.interlocked
        else replace(
            glyph,
            joins=None if glyph.joins is None else moved.get(glyph.joins),
            interlocked=tuple(moved[each] for each in glyph.interlocked if each in moved),
        )
        for glyph in glyphs
    )


def lead_sides(glyph: Glyph, cell: Cell) -> str:
    """Return the sides of *cell*, a line of *glyph*, that its line is drawn to.

    They are the open sides of the cell. A core of a ZIPLink cable that
    the card has no pin for joins nothing on the card's side. Its line
    runs to that side of the cell too, so it ends past the slash and the
    marking.
    """
    return "EW" if glyph.cable is not None and cell.sides in ("E", "W") else cell.sides


def close_tracks(grid: Grid) -> list[bool]:
    """Say of each track whether it stands close under the track before it.

    That holds for a track of kind "close". The first track of a page has
    no track before it, and neither has one that only the names of a page
    cut stand over. So the first such track on a page stands as any row does.
    """
    return [
        track.kind == "close" and t > 0 and grid.tracks[t - 1].kind != "names"
        for t, track in enumerate(grid.tracks)
    ]


def fixed_tracks(grid: Grid) -> list[bool]:
    """Say of each track whether its line stands at a fixed space under the line of the track before.

    The space is `Style.line_gap`, or more when the texts of the two lines
    need it. A text of a whole symbol, such as a tag, makes it wider only
    where the text would meet something else (`ferrule.grid.place.place`).

    That holds for a track of kind "line", and for each line of a glyph
    after its first. The lines of a span are rows, each as tall as its row
    needs, so they hold only where the track's kind says.
    """
    found = [track.kind == "line" and t > 0 for t, track in enumerate(grid.tracks)]
    for glyph in grid.glyphs:
        if glyph.parts or glyph.across:
            continue
        for t in range(glyph.track + 1, glyph.track + glyph.lines):
            found[t] = True
    return found
