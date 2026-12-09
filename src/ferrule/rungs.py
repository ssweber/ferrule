"""Find what each ladder sheet connects, before anything on it has a size or a place.

`rungs(built, sheet)` walks the power blocks of one sheet in source order
and returns `Rungs`. It reads only the built project, and it knows no sizes.
The layout then gives each track a y and each glyph and lane an x.

A ladder sheet is drawn on a grid of level and upright lines:

- A track is one level line of a row: each line of a row, of a branch of
  an `Or` and of a column of parts that starts a block has a track. A
  block's top is a track too, where its rails start.
- A band is the tracks that a block, a row or a branch takes, one for
  each line, `line_gap` apart.
- A glyph is a symbol on one or more tracks: a part, a terminal, a core,
  the arrow of a point that continues on another sheet, or the terminal
  that ends a Return pin.
- A net is an upright line of one point: a rail, a drop from a row to the
  rows below, the split or the join of an `Or`, or a right rail.
- A channel is an upright strip of the sheet that holds nets side by side,
  each on a lane of its own.
- A run is a level line on a track, from one anchor to the next: from a
  glyph's pin, a net's lane or a name to the next glyph or lane.
- A name is the place where a line starts at the name of a rail or a
  point. No line reaches it from the left.

Each run and each piece of a net names the wire that it draws, or None
when it draws only its point. The build can name one wire at the joins of
two branches of an `Or`. The walk draws the wire at the first join. At the
other join it draws the wire only when the line there touches an end of
what is drawn. When an earlier page of the same sheet draws the wire, a
join shows only its point. A part that a header names twice, at a pin or at a name,
is drawn twice.

A run carries a wire number when it is part of a wire, or when it joins
two places of one point. A run that waits for the wire of the next pin
carries none when no line goes on from it and it is the only line at its
join.

The walk follows the rules of design §5 "Drawing". These rules decide what
connects:

- A branch of an `Or` that starts at a rail or a point is never joined to
  the split. It starts at its name.
- A name that `as` gives to several points, such as the three lines of a
  breaker, is as wide as its points wherever it appears. A block that
  starts from it starts one rail for each point.
- Each body item of a row after the first, and a block that is the
  first, drops from a lane right of the row's end. A row that starts at a
  rail or a point gets no drop.
- The join of each line of an `Or` is on the point that the build states
  for it (`BuiltBranches.points`). A branch that ends on another point,
  or on none, stops short of the join.
- Each block with `ret=` has a right rail of its own, in the sheet's
  channel of right rails.

The walk reads each row's header as series-parallel boxes
(`ferrule.boxes`), and connects their ports. It joins two places only when
the build has both on one point (`_same`). It picks no point itself.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, field, replace
from typing import Literal, assert_never

from ferrule.boxes import Box, box, header
from ferrule.built import (
    BuiltBranches,
    BuiltEnd,
    BuiltItem,
    BuiltLines,
    BuiltPartRef,
    BuiltPinAt,
    BuiltPoint,
    BuiltPointRef,
    BuiltPower,
    BuiltProject,
    BuiltRailRef,
    BuiltRow,
    BuiltSheet,
)

# ── What the walk returns ─────────────────────────────────────────────


@dataclass(frozen=True)
class Band:
    """The tracks of a block, a column of parts, a row or a branch of an `Or`, one for each line.

    `kind` says how far below what is already placed the band goes:

    - "block": the one track where a block's rails start. A block on the
      sheet's top level goes `block_gap` below what is placed, with room
      above for its rail names. `nested` is True for a block inside
      another, which starts right below what is placed. `arrow` is True
      when the block starts from a point that comes from another sheet.
      `bracket` is True when the block starts from a name of several
      points, which is written over a bracket above its rails.
    - "column": the lines of the parts that a block starts from, such as
      terminals. They go where a row would.
    - "row" and "branch": the lines of a row or of a branch of an `Or`.
    - "aside": the one track at the top of the outline that the sheet
      shows in place of a block that the layout set aside (decisions #154).
    - "down": the one track below a block's body where its rails end at
      arrows down, because a page break splits the block (decisions #157).
      It goes `row_clear` below what is placed, because no tag stands over it.

    `on` is the id of a column band whose tracks the band starts on, or
    None. The first row of a block that starts from parts goes on the
    parts' lines. Its first tracks are then the column band's tracks.
    """

    id: int
    kind: Literal["block", "column", "row", "branch", "aside", "down"]
    tracks: tuple[int, ...]
    on: int | None = None
    nested: bool = False
    arrow: bool = False
    bracket: bool = False


@dataclass(frozen=True)
class Glyph:
    """A symbol on one or more tracks, one track for each of its lines.

    `kind` is one of these:

    - "part", "terminal" or "core": the symbol of `ref`, a part, a terminal
      of a strip, or a core of a cable.
    - "arrow": the arrow of a point that continues on another sheet.
    - "end": the terminal where a Return pin on a point other than the
      right rail's ends.

    `ref` is None for an arrow and an end. `point` is the point of an
    arrow or an end, or None. `column` is the id of the column that sets
    the glyph's x.

    `ins` holds the built point of the pin where each line enters the
    glyph, and `outs` the pin where each line leaves. None means the build
    left the pin on no point.

    `refs` is how many lines of cross-references the part prints under its
    symbol. The walk leaves it 0, and the layout sets it before it places
    the sheet (decisions #155).

    `under` is how many lines of text the part prints under its symbol
    for its rating and its description. The walk leaves it 0, and the
    layout sets it with `refs`.

    `bare` is True on the end of a Return pin of a device drawn as a block.
    The sheet draws no terminal there, because the device's figure shows
    the pin. The line from the pin ends at the point's name (decisions
    #158).

    `hidden` lists the lines of a part of a device drawn as a block whose
    first pin an earlier row on the page already reached with the same
    wire, such as V1 that feeds the outputs Y1 to Y4 of a PLC. The page
    draws that pin and its wire once, at the first row (decisions #175).
    No line reaches the pin on the hidden lines, and the part prints no
    name for it there.

    `text` is what a terminal or a core prints, such as "TB-8" or
    "PS1 -2", as `_Walk._screw` names it (decisions #179). It is None for
    every other kind.
    """

    id: int
    kind: Literal["part", "terminal", "core", "arrow", "end"]
    ref: BuiltPartRef | None
    symbol: str
    tracks: tuple[int, ...]
    column: int
    point: str | None = None
    ins: tuple[str | None, ...] = ()
    outs: tuple[str | None, ...] = ()
    refs: int = 0
    bare: bool = False
    hidden: tuple[int, ...] = ()
    text: str | None = None
    under: int = 0


@dataclass(frozen=True)
class Earth:
    """The pins of one device that a `.pin()` puts on an earth rail, when no row draws them.

    `pins` are the pins, such as "MTR1:E". `rail` is the earth rail's name
    and `point` the id of its point. `wire` is the `BuiltWire.id` of the
    wire to the first pin, or None. `number` is the point's wire number when
    a row of the file writes one, and None otherwise. `named` is True when
    the project has more than one earth rail, so that the earth mark has to
    say which rail it is. A device that is drawn as a block has no entry,
    because its block draws the pins.

    With `kind` "return", the entry is the Return pins of a device that no
    part holds, such as BU of a 3-wire prox, and `rail` is the name of their
    point. The stub ends at that name, not at an earth mark (decisions #175).
    When a wire from the pins lands on a screw, `rail` gives the screw
    first, such as "CBL3-BU / N1" (decisions #179).
    """

    device: str
    pins: tuple[str, ...]
    rail: str
    point: str | None
    wire: str | None
    number: str | None
    named: bool
    kind: Literal["earth", "return"] = "earth"


@dataclass(frozen=True)
class Column:
    """Glyphs whose x is set by one rule.

    `kind` is one of these:

    - "lead": one glyph of a row, a lead's length past the line ends
      before it.
    - "group": the terminals or cores that a row names in parentheses, one
      on each line, at one x.
    - "sources": the parts that a block starts from and that are not
      supply outputs, such as terminals or a thermocouple. They end at one
      x, right of the rails before them.
    - "end": the glyphs where a row ends: a load, a sense, a feed, a group
      of terminals, or the arrows of points that continue on another
      sheet. Every end column of a sheet is centred on one x, unless its
      row is too long for that x.
    - "switch": one contact of an odd return, a lead past the pin before
      it (decisions #166). The right rail stands past it.
    - "return": the terminal that ends a Return pin, half a lead past the
      pin.
    """

    id: int
    kind: Literal["lead", "group", "sources", "end", "switch", "return"]
    glyphs: tuple[int, ...]


@dataclass(frozen=True)
class PinOf:
    """The pin of glyph `glyph` on its line `line`, on its left side ("in") or its right ("out")."""

    glyph: int
    side: Literal["in", "out"]
    line: int


@dataclass(frozen=True)
class LaneOf:
    """The lane of net `net`. A run that starts or ends here joins the net."""

    net: int


@dataclass(frozen=True)
class Spot:
    """The x of lane `lane` of channel `channel`, where no net is.

    A line that no wire reaches starts here. The sheet draws nothing at a
    spot. `channel` is None for the left rail of the sheet.
    """

    channel: int | None
    lane: int


@dataclass(frozen=True)
class NameOf:
    """The place where a line starts at name `name`, an index into `Rungs.names`."""

    name: int


Anchor = PinOf | LaneOf | Spot | NameOf


@dataclass(frozen=True)
class Name:
    """A place where a line starts at the name of a rail or a point, on track `track`.

    No line reaches the place from the left. A branch of an `Or` that
    starts at a name starts here, and so does a name inside a header that
    the build has on another point than the line before it.

    The place has an x of its own. `after` lists the anchors that it stands
    right of. It stands clear of each pin, lane and name among them. It
    stands on or right of each spot.
    """

    id: int
    track: int
    after: tuple[Anchor, ...]


@dataclass(frozen=True)
class Run:
    """A level line on track `track`, from the anchor `start` to the anchor `end`.

    `wire` is the `BuiltWire.id` of the wire that the run draws, or None.
    `point` is the id of its point, or None. `number` is True when the
    wire's number goes over the run. `open` is True for a line that no wire
    reaches, such as a line of a part that the row before it does not
    bring. An open run is not drawn. Its anchors still count where the
    layout measures the leads.
    """

    id: int
    track: int
    start: Anchor
    end: Anchor
    wire: str | None
    point: str | None
    number: bool
    open: bool = False


@dataclass(frozen=True)
class Piece:
    """The stretch of a net from track `top` down to track `bottom`, and the wire that it draws, or None."""

    top: int
    bottom: int
    wire: str | None
    point: str | None


@dataclass(frozen=True)
class Tap:
    """Where a level line meets a net.

    `side` is "right" for a run that leaves the net to the right, "left"
    for a run that ends at the net, and "through" for a run that passes
    the net's lane, where the net starts and drops. `after` is the anchor
    that the run of a "through" tap leaves, and None for the other sides.
    """

    track: int
    side: Literal["left", "right", "through"]
    after: Anchor | None = None


@dataclass(frozen=True)
class Net:
    """An upright line of one point, on a lane of its own in channel `channel`.

    `top` is the track of the block where a rail starts, or None for a net
    that starts at its first tap. `supply` is True for the rail of a supply
    output, which starts with a short line of the output's own wire. `head`
    is the id of that wire, or None. `arrow` is True for the rail of a
    point that comes from another sheet, or from the page before a page
    break (decisions #157). `pair` then names that break, such as "4.1"
    for the break after page 4.1, and it is None for any other rail.
    A rail can start under the arrow of a row's name, where a row that a
    break split goes on (decisions #156). When the rail of a block's rest
    goes on there too, the arrow down on the page before cites that arrow,
    and `also` names its break. It is None for any other rail. `down` is
    the track where the rail ends at an arrow down, because a page break
    splits its block and the rail goes on after the break. `down_pair`
    names that break. Both are None for any other rail.

    `lane` is the net's lane in its channel. In a "rails" channel it is the
    line of the block that the rail starts. In a "drops", "split" or "join"
    channel it is the net's line. `pieces` lists the stretches between its
    taps, from top to bottom.
    """

    id: int
    point: str | None
    channel: int
    lane: int
    top: int | None
    head: str | None
    supply: bool
    arrow: bool
    taps: tuple[Tap, ...]
    pieces: tuple[Piece, ...]
    pair: str | None = None
    down: int | None = None
    down_pair: str | None = None
    also: str | None = None


@dataclass(frozen=True)
class Channel:
    """An upright strip of the sheet that holds nets side by side.

    `kind` is one of these:

    - "rails": the rails that a block starts from. A block can start from
      parts too, such as terminals, which stand between its rails.
      `slots` lists the rails and those parts in the order of the block's
      sources.
    - "drops": the lines that drop from the end of a row, or from the
      parts that start a block, to the rows below. Lane i is line i.
    - "split" and "join": where the branches of an `Or` split and join.
      Lane i is line i.
    - "returns": the right rails of the sheet. The layout gives two of
      them one lane when they do not overlap.

    `after` lists the anchors that the channel stands right of.
    """

    id: int
    kind: Literal["rails", "drops", "split", "join", "returns"]
    after: tuple[Anchor, ...]
    nets: tuple[int, ...]
    slots: tuple[LaneOf | PinOf, ...] = ()


@dataclass(frozen=True)
class Label:
    """A text that the sheet prints, placed from what it names.

    `kind` is one of these:

    - "rail": over the top of net `net`, such as a rail's name.
    - "name": the name of a rail or a point in a row, just right of the
      anchor `at` on track `track`.
    - "beside": right of glyph `glyph`, an arrow or an end terminal.
    - "comment": a note right of the right rail, on track `track`.
    - "bracket": a name of several points, written once beside a bracket
      over its lines. The bracket is above the rails `nets` of a block
      that starts from the name, or right of the arrows `glyphs` of a row
      that `as` names. `point` is None, because the name is on several.
    - "down": beside the arrow at the foot of net `net`, a rail that goes on
      after a page break. `text` is empty. The sheet prints only the
      reference to the arrow on the other side of the break.

    `refs` is how many references to the other ends of its point the name
    at an arrow prints after its text. The walk leaves it 0, and the layout
    sets it before it places the sheet (decisions #155).

    `output` is set on the name of a rail that names a device and its
    point, such as "PWS1 / 24vdc". It is the pin of that device that the
    name stands for, such as "PWS1:+". A rail's point can hold the outputs
    of several supplies, and the name says which one it means.

    `zone` is True on the name of a rail that prints, after its text, the
    zone of `output` on the figure of its device. The walk leaves it
    False, and the layout sets it the same way (decisions #158).
    """

    id: int
    kind: Literal["rail", "name", "beside", "comment", "bracket", "down"]
    text: str
    point: str | None
    track: int | None = None
    net: int | None = None
    glyph: int | None = None
    at: Anchor | None = None
    nets: tuple[int, ...] = ()
    glyphs: tuple[int, ...] = ()
    refs: int = 0
    zone: bool = False
    output: str | None = None


@dataclass(frozen=True)
class Break:
    """One side of a page break that splits a block on a sheet's top level (decisions #157).

    `pair` names the break: the label of the page before it, such as
    "4.1". `side` is "down" for the piece of the block on the page before
    the break, whose rails end at arrows down, and "up" for the piece after
    it, whose rails start under arrows. `other` is a piece of the block on
    the other side of the break. The piece that `other` names need not be
    the next one: a rail pairs with the nearest piece that draws it, so
    rails chain page to page. `here` is True when `other` is on the same
    page. A rail whose nearest piece on that side is on the same page gets
    no arrow on that side.
    """

    pair: str
    side: Literal["down", "up"]
    other: BuiltPower
    here: bool = False


Step = tuple[Literal["band", "glyph", "label", "net", "run", "piece"], int]


@dataclass(frozen=True)
class Rungs:
    """What one ladder sheet connects, by tracks, glyphs, nets, runs and labels.

    `steps` lists the bands, glyphs, labels, runs, the rails of supplies
    ("net") and the pieces of nets in the order that the walk made them. A
    piece's step names its net: the k-th step of a net is its k-th piece.
    The layout gives the tracks their ys in that order, so that a band goes
    below everything before it, and draws the lines in that order.

    `aligned` lists groups of columns that stand at one x. A group holds the
    first column of each row that starts with a symbol, for the rows that
    start from the same lines: the rows of one block, the rows of blocks
    that share their rails, or the rows inside one row.

    `earths` lists the earth pins of each device that has a part on the
    sheet. The layout draws them at the device's symbol.

    `asides` lists the blocks that the walk left out, in source order. Each
    entry is the id of the block's "aside" band and the index of the block
    among the blocks of its sheet.
    """

    number: int
    title: str | None
    tracks: int
    bands: tuple[Band, ...]
    glyphs: tuple[Glyph, ...]
    columns: tuple[Column, ...]
    channels: tuple[Channel, ...]
    nets: tuple[Net, ...]
    runs: tuple[Run, ...]
    labels: tuple[Label, ...]
    names: tuple[Name, ...]
    aligned: tuple[tuple[int, ...], ...]
    earths: tuple[Earth, ...]
    steps: tuple[Step, ...]
    asides: tuple[tuple[int, int], ...] = ()


def rungs(
    built: BuiltProject,
    sheet: BuiltSheet,
    aside: frozenset[int] = frozenset(),
    package: Sequence[BuiltSheet] | None = None,
    before: frozenset[str] = frozenset(),
    breaks: Sequence[tuple[int, Break]] = (),
) -> Rungs:
    """Return what *sheet* of *built* connects, in source order.

    *aside* holds the indexes of the blocks of *sheet* that the layout set
    aside (decisions #154). The walk leaves each of them out and makes one
    "aside" band in its place.

    *package* holds the sheets of the package, as the layout breaks them
    into pages (decisions #156). It is `built.sheets` when it is None. A
    row that `as` names ends at arrows when a block of *package* outside
    the row starts from its point.

    *before* holds the id of each wire that the earlier pages of the same
    sheet draw. The build can name one wire at the joins of two branches
    of an `Or`. When an earlier page draws the wire, a join on this page
    shows only its point, as the second join on one page does.

    *breaks* holds each page break that splits a block of *sheet*, as the
    index of the block and the side of the break (decisions #157). Each
    rail that the pieces on both sides of the break draw, and that has no
    arrow of its own, ends at an arrow down below the piece before the
    break, and starts under an arrow on the piece after it.
    """
    return _Walk(built, sheet, aside, package, before, breaks).walk()


def row_ends(built: BuiltProject, sheet: BuiltSheet) -> dict[int, tuple[str | None, ...]]:
    """Return the points of the lines that leave the header of each row of *sheet*.

    The key is the `id()` of the row. The body of the row starts from
    those lines. A line that the build left on no point is None.
    """
    walk = _Walk(built, sheet)
    walk.walk()
    return walk.ends


def supply_output(ref: BuiltPartRef, points: Mapping[str, BuiltPoint]) -> BuiltPoint | None:
    """Return the named rail that *ref* is on, or None.

    *points* holds the points of the build by id. A supply's output has
    one pin on each line. A part with a pin on each side of a line, such
    as a fuse fed from a rail, is not a supply output, even when its
    first pin is on a rail.
    """
    first = ref.pins[0][0] if ref.pins and len(ref.pins[0]) == 1 else None
    point = points.get(first.point) if first and first.point else None
    if point is not None and point.origin == "rail" and point.name:
        return point
    return None


# ── The walk ──────────────────────────────────────────────────────────


@dataclass
class _RunB:
    """A run while the walk builds it. `Run` describes the fields."""

    track: int
    start: Anchor
    end: Anchor
    wire: str | None
    point: str | None
    number: bool
    open: bool = False


@dataclass
class _PieceB:
    """A piece of a net while the walk builds it. `Piece` describes the fields."""

    top: int
    bottom: int
    wire: str | None
    point: str | None


@dataclass
class _NetB:
    """A net while the walk builds it. `Net` describes the fields.

    `last` is the track of its lowest tap so far, where the next piece starts.
    """

    point: str | None
    channel: int
    lane: int
    top: int | None
    head: str | None = None
    supply: bool = False
    arrow: bool = False
    through: list[tuple[int, Anchor]] = field(default_factory=list)
    pieces: list[_PieceB] = field(default_factory=list)
    last: int | None = None
    pair: str | None = None
    down: int | None = None
    down_pair: str | None = None
    also: str | None = None


@dataclass
class _ChannelB:
    """A channel while the walk builds it. `Channel` describes the fields."""

    kind: Literal["rails", "drops", "split", "join", "returns"]
    after: tuple[Anchor, ...]
    nets: list[int] = field(default_factory=list)
    slots: list[LaneOf | PinOf] = field(default_factory=list)


@dataclass
class _Drops:
    """The drops channel of a row's end, or of the parts that start a block, made when first needed."""

    after: tuple[Anchor, ...]
    channel: int | None = None


@dataclass
class _Choice:
    """Stretches of a join that carry a wire only if the line goes on with that wire.

    An `Or` inside a branch of another does not know which of its branches
    its line leaves from, because the outer `Or` names that wire. `options`
    lists, for each branch, its wire and the stretches of the join from its
    end up to the first branch. When the line goes on with one of those
    wires, those stretches carry it.
    """

    options: list[tuple[str, list[_PieceB]]]


@dataclass
class _End:
    """The open end of a line, where the next run starts.

    `point` is the id of the built point at the end, or None for a line
    that no wire reaches. `pending` lists the runs and pieces, already made
    from this end, that take the wire of the next pin, such as a branch's
    stub to the join of an `Or`. `name` is the id of the label of a rail or
    a point just right of the anchor, or None.

    A later row drops from an end through a net. `net` is that net, once
    there is one. `drops` is the channel that the net goes in when the end
    is not a lane, and `lane` is the net's lane there.

    `clear` lists the anchors that a name or the split of an `Or` stands
    clear of when it starts at this end, besides `anchor`. When no line
    reaches the split of an `Or`, the first branch starts on the row's
    track, and a name there stands clear of the end before the `Or`. An end
    that no line of its block reaches lists the anchor of every line of
    the block.

    `shows` is the terminal or core that the sheet prints where the line
    starts, such as "TB:1" for a line from a terminal that starts a block,
    or None.
    """

    anchor: Anchor
    track: int
    point: str | None
    pending: list[_RunB | _PieceB | _Choice] = field(default_factory=list)
    name: int | None = None
    net: int | None = None
    drops: _Drops | None = None
    lane: int = 0
    clear: tuple[Anchor, ...] = ()
    shows: str | None = None


def _same(a: str | None, b: str | None) -> bool:
    """Say whether the build has two places on one point.

    This is the one rule for joining two places on a sheet. The walk draws
    a line between them, or lets them share a net, only when it holds. A
    place that the build left on no point is joined to nothing.
    """
    return a is not None and a == b


def _pins(item: BuiltItem) -> list[BuiltPinAt]:
    """Return every pin of the parts in *item*, at any depth."""
    match item:
        case BuiltPartRef():
            return [pin for line in item.pins for pin in line]
        case BuiltLines():
            return [pin for place in item.places for pin in _pins(place)]
        case BuiltBranches():
            return [pin for each in item.items for pin in _pins(each)]
        case _:
            return []


@dataclass
class _Ret:
    """The right rail of a block with `ret=`, made when the first Return pin reaches it.

    `pair` names the page break that the rail comes from, when it starts
    under an arrow (decisions #157), and is None otherwise. `output` is
    the pin that the rail's name stands for (`Label.output`).

    `names` holds the screw that the rail's name names, such as "TB:8" for
    "TB-8 / neutral", or the one pin of PWS1 on the point for
    "PWS1 / 24vdc". It is empty when the name names no screw, as for a rail
    or a bank. A return whose wire lands on a terminal or a core that is
    not in it draws that terminal on its line (decisions #179).
    """

    top: int
    point: str | None
    label: str
    head: str | None
    net: int | None = None
    pair: str | None = None
    output: str | None = None
    names: frozenset[str] = frozenset()


@dataclass(frozen=True)
class _Landing:
    """How the line from a Return pin meets its end (decisions #179).

    With `meets` "rail", the line runs to the block's right rail, and the
    rail's name gives the screw that the wire lands on. With "terminal",
    it runs to the rail through `terminal`, a terminal or core that the
    rail's name does not give. With "end", it ends at a terminal symbol of
    its own, and `name` is the text beside it, such as "R1 A2 / N1".
    """

    meets: Literal["rail", "terminal", "end"]
    terminal: str | None = None
    name: str = ""


class _Walk:
    """The state of one sheet while its blocks are walked."""

    def __init__(
        self,
        built: BuiltProject,
        sheet: BuiltSheet,
        aside: frozenset[int] = frozenset(),
        package: Sequence[BuiltSheet] | None = None,
        before: frozenset[str] = frozenset(),
        breaks: Sequence[tuple[int, Break]] = (),
    ) -> None:
        self.built = built
        self.sheet = sheet
        self.aside = aside
        # The page breaks that split each block of the sheet, by the index of the block.
        self.breaks: dict[int, list[Break]] = {}
        for index, found in breaks:
            self.breaks.setdefault(index, []).append(found)
        # What `_rails` returns for each block, by the `id()` of the block, with the block
        # itself so that no other block gets its id.
        self.plain: dict[int, tuple[BuiltPower, dict[str, bool]]] = {}
        # The wires that the earlier pages of the same sheet draw (decisions #156).
        self.before = before
        # The band of each block that the walk leaves out, with the block's index.
        self.asides: list[tuple[int, int]] = []
        self.points: dict[str, BuiltPoint] = {p.id: p for p in built.points}
        # The tag of each device that is drawn as a block.
        self.blocks = {d.tag for d in built.devices if d.drawn_as == "block"}
        # The contacts and the point of each odd return, by its pin (decisions #166).
        self.switched: dict[str, BuiltBranches] = {
            f"{d.tag}:{pin}": entry.target
            for d in built.devices
            for entry in d.pinned
            if isinstance(entry.target, BuiltBranches)
            for pin in entry.pins
        }
        # The id of the point of each rail, by the rail's name.
        self.rails: dict[str, str] = {}
        for point in built.points:
            for name in point.rails:
                self.rails.setdefault(name, point.id)
        self.symbols = {(d.tag, p.name): p.symbol for d in built.devices for p in d.parts}
        self.cables = {c.tag for c in built.cables}
        self.strips = {s.tag for s in built.strips} | self.cables
        # The terminals of each strip by marking, and the names of its banks.
        self.markings = {s.tag: {t.marking for t in s.terminals} for s in built.strips}
        self.banks = {s.tag: {t.bank for t in s.terminals if t.bank} for s in built.strips}
        self.terminals = {s.tag: s.terminals for s in built.strips}
        self.wires = {w.id: w for w in built.wires}
        self.ntracks = 0
        # The latest band that holds each track, and that band's tracks.
        self.band_of: dict[int, list[int]] = {}
        self.bands: list[Band] = []
        # The tracks of each band, which `_next` can add to.
        self.band_tracks: list[list[int]] = []
        self.glyphs: list[Glyph] = []
        self.columns: list[Column] = []
        self.channels: list[_ChannelB] = []
        self.nets: list[_NetB] = []
        self.runs: list[_RunB] = []
        self.labels: list[Label] = []
        self.names: list[Name] = []
        # The wires that the runs made so far draw, each with the anchors where its runs
        # start and end. The build can name one wire at two places of a sheet. The sheet
        # draws it at the first, and at a place that goes on from one of those anchors.
        self.drawn: dict[str, set[Anchor]] = {}
        self.steps: list[Step] = []
        # The (anchor, track) of each line end that a run leaves to the right.
        self.leaving: set[tuple[Anchor, int]] = set()
        # Each pin of a device drawn as a block that a drawn run reaches, with the run's wire.
        self.reached: set[tuple[str, str]] = set()
        # The rails of the last block, when it starts from rails only, by rail name. The
        # next block that starts from the same rails taps the same rails.
        self.bus: dict[str, _End] | None = None
        self.returns = self._channel("returns", ())
        # The first column of each row that starts with a symbol, by the lines that the row
        # starts from. The key holds the `id()` of each of those ends, and the value holds
        # the ends themselves, so that no other end gets one of the ids.
        self.beside: dict[frozenset[int], tuple[list[_End], list[int]]] = {}
        # The `id()` of each block of the project that starts from a point, by the point.
        self.started: dict[str, list[int]] = {}
        # The same for a point with no name. Only a page break starts such a block (#156).
        self.unnamed: dict[str, list[int]] = {}
        for other in built.sheets if package is None else package:
            for block in other.blocks:
                self._starts(block)
        # The points of the lines that leave the header of each row, by the `id()` of the row.
        self.ends: dict[int, tuple[str | None, ...]] = {}

    def _starts(self, item: BuiltPower | BuiltRow | BuiltEnd) -> None:
        """Note each block in *item*, or *item* itself, that starts from a point that `as` names."""
        if isinstance(item, BuiltEnd):
            return
        if isinstance(item, BuiltPower):
            for source in item.sources:
                if isinstance(source, BuiltPointRef):
                    for point in source.points:
                        self.started.setdefault(point, []).append(id(item))
                        if source.name is None:
                            self.unnamed.setdefault(point, []).append(id(item))
        for child in item.body:
            self._starts(child)

    def walk(self) -> Rungs:
        for i, block in enumerate(self.sheet.blocks):
            if i in self.aside:
                self._aside(i)
            else:
                self._power(block, None, None, breaks=self.breaks.get(i, ()))
        return self._freeze()

    def _plain_rails(self, block: BuiltPower) -> frozenset[str]:
        """Return the point of each rail that *block* draws with no arrow, on the sheet's top level.

        These are its rails and supply outputs, and its right rail when a
        Return pin reaches it. The rails of a point that `as` names, or of
        a part's point after a page break, have arrows of their own.
        """
        return frozenset(point for point, arrow in self._rails(block).items() if not arrow)

    def _top_rails(self, block: BuiltPower) -> frozenset[str]:
        """Return the point of each rail that *block* draws on the sheet's top level, with an arrow or not."""
        return frozenset(self._rails(block))

    def _rails(self, block: BuiltPower) -> dict[str, bool]:
        """Return the point of each rail that *block* draws on the sheet's top level.

        Each point maps to True when every rail of it starts under an arrow.
        A rail under the bracket of a name of several points is left out:
        the bracket prints its references once, beside the name, and not
        on each rail, so no arrow down pairs with it.
        """
        known = self.plain.get(id(block))
        if known is not None:
            return known[1]
        walk = _Walk(self.built, replace(self.sheet, blocks=(block,)))
        walk.walk()
        bracketed = {n for label in walk.labels if label.kind == "bracket" for n in label.nets}
        # The walk of one block gives that block's top the first track.
        found: dict[str, bool] = {}
        for i, net in enumerate(walk.nets):
            if (
                net.top == 0
                and net.point is not None
                and i not in bracketed
                and walk.channels[net.channel].kind in ("rails", "returns")
            ):
                found[net.point] = found.get(net.point, True) and net.arrow
        self.plain[id(block)] = (block, found)
        return found

    def _paired(self, power: BuiltPower, breaks: Sequence[Break]) -> dict[str, dict[str, str]]:
        """Return the rails of *power* that get an arrow at each of its page breaks.

        The result has two keys. "down" holds the rails that end at an arrow
        down, at a break below the piece. "up" holds the rails that start
        under an arrow, at a break above the piece. Each one maps the point
        of a rail to the name of its break, the label of the page before
        the break, such as "4.1".

        Rails chain page to page (decisions #157). *breaks* lists the other
        pieces of the block on each side, the nearest first. A rail pairs
        with the nearest piece on that side that draws a rail of its point,
        when that piece is on another page. Only the rails of the block
        chain: a point that some piece draws with no arrow of its own. A
        point that every piece draws under the arrow of a name gets no
        rail arrows, because the arrows of the name tie its pages together.
        """
        paired: dict[str, dict[str, str]] = {"down": {}, "up": {}}
        if not breaks:
            return paired
        mine = self._top_rails(power)
        block = self._plain_rails(power).union(*(self._plain_rails(b.other) for b in breaks))
        for side in ("down", "up"):
            left = set(mine)
            for found in breaks:
                if found.side != side:
                    continue
                theirs = self._top_rails(found.other)
                for point in sorted(left & theirs & block):
                    if not found.here:
                        paired[side][point] = found.pair
                left -= theirs
        return paired

    def _aside(self, block: int) -> None:
        """Make the band of block *block* of the sheet, which the walk leaves out.

        The block after it starts rails of its own, so that no rail runs
        down through the place of the block that is left out.
        """
        self.bus = None
        self._band("aside", 1)
        self.asides.append((self.bands[-1].id, block))

    # ── Blocks ────────────────────────────────────────────────────────

    def _power(
        self,
        power: BuiltPower,
        inherited: list[_End] | None,
        ret: _Ret | None,
        on: int | None = None,
        breaks: Sequence[Break] = (),
    ) -> None:
        """Walk a block, below what is already placed, fed from *inherited* or from its sources.

        *on* is the id of a column band that the block's top goes on, or
        None. The top is where the block's right rail starts, so it must not
        stand below the block's first row. A block that starts from parts of
        its own puts its first row on the parts' band.

        *breaks* holds the page breaks that split the block (decisions
        #157). Each rail with an arrow at a break that the block comes from
        starts under that arrow. Each rail with an arrow at a break that the
        block goes on after ends at an arrow down, below the block's body.
        """
        paired = self._paired(power, breaks)
        up = paired["up"]
        arrow = any(isinstance(s, BuiltPointRef) for s in power.sources) or bool(up)
        bracket = any(
            isinstance(s, BuiltPointRef) and len(self._made(s, inherited)) > 1
            for s in power.sources
        )
        nested = inherited is not None
        top = self._band("block", 1, nested=nested, arrow=arrow, bracket=bracket, on=on)[0]
        feeds, on = self._sources(power, inherited, top, up)
        own = self._ret(power.ret, top, power.body) if power.ret is not None else None
        if own is not None and own.point is not None:
            own.pair = up.get(own.point)
        if power.comment:
            self._label("comment", power.comment, None, track=top)
        for k, item in enumerate(power.body):
            self._child(item, feeds, own or ret, on if k == 0 else None)
        going = self._parts_go_on(power, feeds)
        if going:
            # A page break moved the rest of the block to the next page, which starts from
            # the points of the block's parts (decisions #156). Those lines drop to arrows
            # below the body, as the lines of a row that `as` names do.
            tracks = self._band("row", len(going))
            names = tuple(BuiltPointRef(None, (f.point,) if f.point else ()) for f in going)
            row = BuiltRow((), (), names, (), None, power.file, power.line)
            self._off_page(row, [self._drop(f, t) for f, t in zip(going, tracks, strict=True)])
        down = paired["down"]
        rails = [
            f.net
            for f in feeds
            if f.net is not None and self.channels[self.nets[f.net].channel].kind == "rails"
        ]
        if own is not None and own.net is not None:
            rails.append(own.net)
        rails = [n for n in rails if self.nets[n].point in down]
        if rails:
            # A page break splits the block, and its rails go on after the break. Each one
            # runs down below the body to an arrow (decisions #157).
            track = self._band("down", 1)[0]
            for net in rails:
                found = self.nets[net]
                assert found.point is not None
                self._tap(net, track)
                found.down = track
                found.down_pair = down[found.point]
                self._label("down", "", found.point, net=net)
        if own is not None and own.net is not None:
            self._label("rail", own.label, own.point, net=own.net, output=own.output)

    def _sources(
        self,
        power: BuiltPower,
        inherited: list[_End] | None,
        top: int,
        up: Mapping[str, str] | None = None,
    ) -> tuple[list[_End], int | None]:
        """Return an end for each line that the block starts from, and label each rail.

        A block on the sheet's top level that starts from the same rails as
        the block before it taps the same rails. The second value is the id
        of the band of the parts that start the block, or None. *up* holds
        the break that each rail on a point of it comes from, by the point
        (decisions #157). Such a rail starts under an arrow.
        """
        up = up or {}
        names = [s.name for s in power.sources if isinstance(s, BuiltRailRef)]
        bus = inherited is None and bool(names) and len(names) == len(power.sources)
        if bus and not up and self.bus is not None and set(names) == set(self.bus):
            return [self.bus[name] for name in names], None
        if inherited is None:
            self.bus = None
        # A group of terminals or cores starts one line from each of its places, and a
        # name that stands for several points starts one line for each point.
        sources: list[BuiltItem] = []
        # The name of several points that each source is a line of, or None.
        of: list[BuiltPointRef | None] = []
        for source in power.sources:
            match source:
                case BuiltLines():
                    sources += source.places
                case BuiltPointRef() if len(source.points) > 1:
                    sources += [BuiltPointRef(source.name, (p,)) for p in source.points]
                    of += [source] * len(source.points)
                case _:
                    sources.append(source)
            of += [None] * (len(sources) - len(of))
        # The rails made for each name of several points, by the `id()` of the name.
        several: dict[int, list[int]] = {}
        rails = self._channel("rails", tuple(f.anchor for f in inherited or ()))
        # The lines that the parts that start the block take, up to the last such part.
        lines = column = 0
        for source in sources:
            point = self._item_point(source)
            n = 1
            if isinstance(source, BuiltPartRef) and self._source_label(source, point) is None:
                if not any(_same(f.point, point) for f in inherited or ()):
                    n = max(len(source.pins), 1)
                    column = lines + n
            lines += n
        # The parts stand in one column, and later rows drop from them through the
        # channel after it.
        parts = self._column("sources") if column else None
        after = _Drops(())
        # The band of the parts, made when the first part is placed.
        band: list[int] = []
        feeds: list[_End] = []
        for source, name in zip(sources, of, strict=True):
            point = self._item_point(source)
            match = [f for f in inherited or [] if _same(f.point, point)]
            if match:
                feeds.append(match[0])
                continue
            text = self._source_label(source, point, power.body)
            if isinstance(source, BuiltPartRef) and text is None:
                assert parts is not None
                feeds += self._source_part(source, len(feeds), column, rails, parts, after, band)
                continue
            net = self._net(point, rails, top, lane=len(feeds))
            self.channels[rails].slots.append(LaneOf(net))
            match source:
                case BuiltPointRef():
                    self.nets[net].arrow = True
                case BuiltPartRef():
                    assert self._supply_output(source) is not None, source
                    # A supply output's own wire is the short line at the top of its rail.
                    self.nets[net].head = source.pins[0][0].wire
                    self.nets[net].supply = True
                    self.steps.append(("net", net))
            if point is not None and point in up:
                # The rail comes from the page before a page break (decisions #157). A rail
                # under the arrow of a name answers both that name and the break.
                if isinstance(source, BuiltPointRef):
                    self.nets[net].also = up[point]
                else:
                    self.nets[net].arrow = True
                    self.nets[net].pair = up[point]
            if name is not None and len(self._made(name, inherited)) > 1:
                # A name of several points is written once, over a bracket above its rails.
                # The wire number on each line says which line it is.
                several.setdefault(id(name), []).append(net)
                if len(several[id(name)]) == len(self._made(name, inherited)):
                    self._label("bracket", name.name or "?", None, nets=tuple(several[id(name)]))
            else:
                output = source.pins[0][0].pin if isinstance(source, BuiltPartRef) else None
                self._label(
                    "rail", text if text is not None else "?", point, net=net, output=output
                )
            # The rail of a supply output shows the screw that its name gives, such as TB-1
            # in "TB-1 / P".
            rail = (
                self._source_rail(source, point, power.body)
                if isinstance(source, BuiltPartRef)
                else None
            )
            shows = next(iter(rail[1])) if rail is not None and len(rail[1]) == 1 else None
            feeds.append(_End(LaneOf(net), top, point, net=net, shows=shows))
        after.after = tuple(f.anchor for f in feeds if isinstance(f.anchor, PinOf))
        if bus and len(set(names)) == len(names):
            self.bus = dict(zip(names, feeds, strict=True))
        return feeds, (band[0] if band else None)

    def _made(self, name: BuiltPointRef, inherited: list[_End] | None) -> list[str]:
        """Return the points of *name* that get a rail: those that no line of *inherited* is on."""
        return [p for p in name.points if not any(_same(f.point, p) for f in inherited or ())]

    def _source_label(
        self,
        source: BuiltItem,
        point: str | None,
        body: Sequence[BuiltPower | BuiltRow | BuiltEnd] = (),
    ) -> str | None:
        """Return the label over the rail of *source*, or None for a part placed at its top.

        *body* holds the children of the block that the rail feeds on this page.
        """
        match source:
            case BuiltRailRef():
                return source.name
            case BuiltPointRef():
                return " ".join(t for t in (source.name, self._name(point)) if t)
            case BuiltPartRef():
                rail = self._source_rail(source, point, body)
                return rail[0] if rail is not None else None
        return "?"

    def _source_rail(
        self,
        source: BuiltPartRef,
        point: str | None,
        body: Sequence[BuiltPower | BuiltRow | BuiltEnd] = (),
    ) -> tuple[str, frozenset[str]] | None:
        """Return the name of the rail of supply output *source* and the screws that it names.

        The value is None when *source* is no supply output. *body* holds
        the children of the block that the rail feeds on this page. The rail
        of a strip or a cable names a screw only when every line that leaves
        the rail on this page starts at that one screw. Otherwise it names
        the tag alone, such as "TB / P", and each line draws its own
        terminal (decisions #179).
        """
        found = self._supply_output(source)
        if found is None or found.name is None:
            return None
        return self._page_rail(source, point, found.name, body)

    def _page_rail(
        self,
        ref: BuiltPartRef,
        point: str | None,
        name: str,
        body: Sequence[BuiltPower | BuiltRow | BuiltEnd],
    ) -> tuple[str, frozenset[str]]:
        """Return the name of a rail from *ref* on *point*, and the screws that it names.

        A block's left rail and its right rail both take their names here.
        *body* holds the children of the block on this page. The rail of a
        strip or a cable names a screw only when every line on this page
        that a wire joins to one of its screws uses that one screw.
        Otherwise it names the tag alone, such as "TB / P", and each line
        draws its own terminal (decisions #179). The rail of a device names
        the pin that *ref* lists, when it lists one and a wire lands on it.
        """
        if ref.device in self.strips and body:
            screws = self._joined(ref.device, point, body)
        else:
            screws = {p.pin for line in ref.pins for p in line}
            screws = {s for s in screws if self._landed(s)}
        one = next(iter(screws)) if len(screws) == 1 else None
        return self._rail_text(ref.device, one, point, name)

    def _landed(self, pin: str) -> bool:
        """Say whether a wire of the build lands on *pin*."""
        return any(pin in (w.drawn or (w.start, w.end)) for w in self.built.wires)

    def _joined(
        self, tag: str, point: str | None, body: Sequence[BuiltPower | BuiltRow | BuiltEnd]
    ) -> set[str]:
        """Return the screws of *tag* that a wire joins to a pin on *point* of a part in *body*.

        The answer comes from the build alone. It counts the parts of nested
        blocks and of the bodies of rows. Each pin counts the wire that its
        line draws.
        """
        found: set[str] = set()
        for item in body:
            match item:
                case BuiltPower():
                    found |= self._joined(tag, point, item.body)
                    continue
                case BuiltRow():
                    found |= self._joined(tag, point, item.body)
                    parts = list(item.items)
                case BuiltEnd():
                    parts = [item.item]
                case _:
                    assert_never(item)
            for pin in (pin for part in parts for pin in _pins(part)):
                if not _same(pin.point, point):
                    continue
                far = self._far(pin.wire or self._wire_to(pin.pin, point), pin.pin)
                if far is not None and far.partition(":")[0] == tag:
                    found.add(far)
        return found

    def _supply_output(self, ref: BuiltPartRef) -> BuiltPoint | None:
        return supply_output(ref, self.points)

    def _source_part(
        self,
        ref: BuiltPartRef,
        line: int,
        lines: int,
        rails: int,
        column: int,
        after: _Drops,
        band: list[int],
    ) -> list[_End]:
        """Return the ends of a part that starts a block and is not a supply output.

        The part stands at the top of the block, such as a terminal or a
        thermocouple, on lines *line* onward of the block's *lines* lines
        of parts. A later row drops from each of its lines through a lane
        of its own in the channel after the column.
        """
        n = max(len(ref.pins), 1)
        if not band:
            self._band("column", lines)
            band.append(self.bands[-1].id)
        tracks = self.band_tracks[band[0]][line : line + n]
        ports = box(ref, self.rails)
        glyph = self._glyph(
            self._kind(ref), ref, self._symbol(ref), tracks, column, ins=ports.ins, outs=ports.outs
        )
        self.channels[rails].slots.append(PinOf(glyph, "out", 0))
        # A terminal or a core prints its first screw, such as TB-1 of a bank.
        terminal = self._kind(ref) != "part"
        shows = [
            ref.pins[k][0].pin if terminal and k < len(ref.pins) and ref.pins[k] else None
            for k in range(n)
        ]
        return [
            _End(
                PinOf(glyph, "out", k),
                track,
                ports.outs[k],
                drops=after,
                lane=line + k,
                shows=shows[k],
            )
            for k, track in enumerate(tracks)
        ]

    def _ret(
        self, item: BuiltItem, top: int, body: Sequence[BuiltPower | BuiltRow | BuiltEnd]
    ) -> _Ret:
        """Return the right rail of a block that `ret=` names as *item*.

        *body* holds the children of the block on this page.
        """
        point = self._item_point(item)
        head: str | None = None
        output: str | None = None
        names: frozenset[str] = frozenset()
        match item:
            case BuiltRailRef():
                label = item.name
            case BuiltPointRef():
                label = " ".join(t for t in (item.name, self._name(point)) if t)
            case BuiltPartRef():
                pin = item.pins[0][0] if item.pins and item.pins[0] else None
                name = self._name(point)
                label = item.text
                if name:
                    label, names = self._page_rail(item, point, name, body)
                head = pin.wire if pin is not None else None
                output = pin.pin if pin is not None and name else None
            case _:
                label = "?"
        return _Ret(top, point, label, head, output=output, names=names)

    # ── Rows ──────────────────────────────────────────────────────────

    def _child(
        self,
        item: BuiltPower | BuiltRow | BuiltEnd,
        feeds: list[_End],
        ret: _Ret | None,
        on: int | None = None,
        ends: list[_End] | None = None,
    ) -> None:
        """Walk *item*, a child of a block or of a row, fed from *feeds*.

        Every child of every kind passes through here, and so through
        `_starts_at`, which draws the screw that each of its lines starts
        from (decisions #179). A row or a load goes on lines of its own
        below what is already placed, unless *ends* gives the lines that it
        continues, as for the first body item of a row. *feeds* then holds
        the lines that the item and the rows beside it start from. *on* is
        the id of a column band that the item's first row goes on, or None.
        """
        match item:
            case BuiltPower():
                self._power(item, self._starts_at(item, feeds), ret, on)
            case BuiltRow():
                ends = ends if ends is not None else self._lines_under(item, feeds, on)
                first = len(self.columns)
                self._row(item, self._starts_at(item, ends), ret, feeds, first)
            case BuiltEnd():
                ends = ends if ends is not None else self._lines_under(item, feeds, on)
                self._end(item, self._starts_at(item, ends), ret)
            case _:
                assert_never(item)

    def _lines_under(
        self, item: BuiltRow | BuiltEnd, feeds: list[_End], on: int | None
    ) -> list[_End]:
        """Make the lines of *item* below what is already placed, and return their ends.

        Each line drops from the line of *feeds* that it continues. *on* is
        the id of a column band that the lines go on, or None.
        """
        tracks = self._band("row", self._span(item), on=on)
        # A row that starts at a rail or a point, such as an `Or` of names, is not
        # reached from the lines above it, so nothing drops to it.
        named = isinstance(item, BuiltRow) and not header(item.items, self.rails).fed
        ends = []
        for i, track in enumerate(tracks):
            if i < len(feeds) and not named:
                ends.append(self._drop(feeds[i], track))
            else:
                # No line reaches this end. What starts here stands right of every line
                # that the row is under, whichever of them is the rightmost.
                anchor = feeds[-1].anchor if feeds else Spot(None, 0)
                ends.append(_End(anchor, track, None, clear=tuple(f.anchor for f in feeds)))
        return ends

    def _row(
        self, row: BuiltRow, ends: list[_End], ret: _Ret | None, under: list[_End], first: int
    ) -> None:
        """Walk *row* from *ends*. *first* is the id of the row's first column."""
        if row.comment:
            self._label("comment", row.comment, None, track=ends[0].track)
        found = header(row.items, self.rails)
        ends = self._box(found, ends)
        self.ends[id(row)] = tuple(e.point for e in ends)
        while found.kind == "series" and found.boxes:
            found = found.boxes[0]
        if found.kind in ("part", "group") and under:
            # The row starts with a symbol. It stands in one column with the first symbol
            # of each other row that starts from the same lines.
            key = frozenset(id(feed) for feed in under)
            self.beside.setdefault(key, (under, []))[1].append(first)
        if not row.body:
            self._off_page(row, ends)
            return
        if len(row.body) > 1:
            # Several wires leave the end of the row, so the runs and pieces made before
            # that end, such as the stub of an `Or`'s branch, belong to the point only.
            for e in ends:
                self._settle(e, None)
        # A later body item drops from a lane in the channel after the row's end. Each
        # line has a lane of its own, so that the drops of a row of several lines do not
        # overlap.
        drops = _Drops(tuple(e.anchor for e in ends))
        feeds = [
            _End(e.anchor, e.track, e.point, drops=drops, lane=i, shows=e.shows)
            for i, e in enumerate(ends)
        ]
        for k, child in enumerate(row.body):
            if k == 0 and not isinstance(child, BuiltPower):
                self._child(child, feeds, ret, ends=self._widen(ends, self._lines(child)))
            else:
                self._child(child, feeds, ret)
        if self._goes_on(row):
            # The point that `as` names continues at a block outside the row, so the row's
            # lines also drop to arrows below its body, as a last body item would.
            tracks = self._band("row", len(feeds))
            self._off_page(row, [self._drop(f, t) for f, t in zip(feeds, tracks, strict=True)])
        for e in ends:
            if e.pending and (e.anchor, e.track) not in self.leaving:
                # No line goes on from this end, because the body is a block that does not
                # start from it. The runs that wait for the wire of the next pin end with no
                # wire.
                self._leave(e)

    def _parts_go_on(self, power: BuiltPower, feeds: list[_End]) -> list[_End]:
        """Return each line of *power* that goes on in a block that a page break made.

        *power* starts from parts. When a page break falls inside *power*,
        the next page goes on in a block that starts from the points of
        those parts, under names with no text. A block outside *power* that
        starts from such a name is that block. Each line of *power* on one
        of those points ends at an arrow.
        """
        if not any(isinstance(s, BuiltPartRef | BuiltLines) for s in power.sources):
            return []
        inside: set[int] = set()

        def collect(item: BuiltPower | BuiltRow | BuiltEnd) -> None:
            if isinstance(item, BuiltEnd):
                return
            if isinstance(item, BuiltPower):
                inside.add(id(item))
            for child in item.body:
                collect(child)

        collect(power)
        return [
            f
            for f in feeds
            if f.point is not None
            and any(block not in inside for block in self.unnamed.get(f.point, ()))
        ]

    def _goes_on(self, row: BuiltRow) -> bool:
        """Say whether a block that no body item of *row* holds starts from a point that `as` names on *row*."""
        inside: set[int] = set()

        def collect(item: BuiltPower | BuiltRow | BuiltEnd) -> None:
            if isinstance(item, BuiltEnd):
                return
            if isinstance(item, BuiltPower):
                inside.add(id(item))
            for child in item.body:
                collect(child)

        collect(row)
        return any(
            block not in inside
            for ref in row.points
            for point in ref.points
            for block in self.started.get(point, ())
        )

    def _off_page(self, row: BuiltRow, ends: list[_End]) -> None:
        """End each line at an arrow with the name and number of the point that `as` names.

        A name of several points is written once, beside a bracket over the
        arrows of its lines. The wire number on each line says which line
        it is.
        """
        if not row.points:
            return
        column = self._column("end")
        # A name of several points names one line for each point.
        named = [(ref, p) for ref in row.points for p in ref.points or (None,)]
        # How many lines each name gets an arrow on, by the position of the name in the row.
        count = [0] * len(row.points)
        which = [k for k, ref in enumerate(row.points) for _ in ref.points or (None,)]
        for k in which[: len(ends)]:
            count[k] += 1
        # The arrows made so far for each name of several lines.
        several: dict[int, list[int]] = {}
        for i, end in enumerate(ends):
            ref, point = named[i] if i < len(named) else (None, None)
            if i >= len(named):
                point = end.point
            glyph = self._glyph("arrow", None, "arrow", [end.track], column, point, ins=(point,))
            self._connect(end, PinOf(glyph, "in", 0), point, None)
            if ref is not None and count[which[i]] > 1:
                arrows = several.setdefault(which[i], [])
                arrows.append(glyph)
                if len(arrows) == count[which[i]]:
                    self._label("bracket", ref.name or "?", None, glyphs=tuple(arrows))
                continue
            text = " ".join(t for t in (ref.name if ref else None, self._name(point)) if t)
            self._label("beside", text, point, glyph=glyph)

    def _end(self, end: BuiltEnd, ends: list[_End], ret: _Ret | None) -> None:
        item = end.item
        ports = box(item, self.rails)
        n = min(ports.lines, len(ends))
        if end.comment:
            self._label("comment", end.comment, None, track=ends[0].track)
        column = self._column("end")
        if isinstance(item, BuiltLines):
            for line, place in zip(ends, ports.boxes, strict=False):
                self._terminal(place, line, column)
            return
        symbol = self._symbol(item)
        firsts = [
            item.pins[i][0] if i < len(item.pins) and item.pins[i] else None for i in range(n)
        ]
        # Every Return pin of a load, once each, leaves on a line of its own. A load
        # with more Return pins than lines reaches down onto more lines for them.
        returns: dict[str, BuiltPinAt] = {}
        if end.kind == "load":
            for i in range(n):
                pins = item.pins[i] if i < len(item.pins) else ()
                for pin in pins[1:]:
                    returns.setdefault(pin.pin, pin)
        tracks = [e.track for e in ends[:n]]
        while len(tracks) < len(returns):
            tracks.append(self._next(tracks[-1]))
        glyph = self._glyph(
            self._kind(item),
            item,
            symbol,
            tracks,
            column,
            ins=ports.ins[:n],
            outs=tuple(pin.point for pin in returns.values())
            if end.kind == "load"
            else ports.outs[:n],
        )
        for i in range(n):
            self._run_to(ends[i], PinOf(glyph, "in", i), firsts[i])
        for j, pin in enumerate(returns.values()):
            self._return(pin, glyph, j, tracks[j], ret)

    def _return(self, pin: BuiltPinAt, glyph: int, line: int, track: int, ret: _Ret | None) -> None:
        """Make the run from a load's Return pin to the right rail, or to a terminal of its own.

        An odd return first runs through its contacts, one after another
        past the pin, and the run after the last one goes on to the point
        (decisions #166).
        """
        start: Anchor = PinOf(glyph, "out", line)
        point, wire = pin.point, pin.wire
        leaves: str | None = pin.pin
        switched = self.switched.get(pin.pin)
        if switched is not None:
            start, point, wire, leaves = self._switch(switched, _End(start, track, point))
        landing = self._landing((leaves,) if leaves is not None else (), wire, ret, point)
        terminal = landing.terminal
        if landing.meets != "end":
            assert ret is not None
            if ret.net is None:
                ret.net = self._net(ret.point, self.returns, ret.top)
                self.nets[ret.net].head = ret.head
                self.nets[ret.net].supply = ret.head is not None
                if ret.pair is not None:
                    self.nets[ret.net].arrow = True
                    self.nets[ret.net].pair = ret.pair
            net = ret.net
            if terminal is not None:
                # The rail's name does not give the terminal that the wire lands on, such as
                # TB-8 of a bank. The line draws it before the rail (decisions #179).
                column = self._column("switch")
                landed = self._screw_at(terminal, _End(start, track, point), column, wire, False)
                start, wire = landed.anchor, None
            self._run(track, start, LaneOf(net), wire, point, number=False)
            self._tap(net, track)
            return
        # A Return pin on another point ends at a terminal with the point's name (design §5).
        # So does one whose wire lands on another part's pin. The Return pin of a device drawn
        # as a block ends at the name alone, because the device's figure shows the pin
        # (decisions #158). The name gives the screws that the pin's wires land on first, such
        # as "TB-2 / N1" (decisions #179).
        column = self._column("return")
        end = self._glyph("end", None, "terminal", [track], column, point, ins=(point,))
        load = self.glyphs[glyph].ref
        if load is not None and load.device in self.blocks:
            self.glyphs[end] = replace(self.glyphs[end], bare=True)
        self._run(track, start, PinOf(end, "in", 0), wire, point, number=False, open=point is None)
        self._label("beside", landing.name, point, glyph=end)

    def _switch(
        self, switched: BuiltBranches, end: _End
    ) -> tuple[Anchor, str | None, str | None, str | None]:
        """Walk the contacts of an odd return from *end*, and return where the last run starts.

        The values are the anchor of the last contact's out pin, the id of
        the point after the contacts, the id of the wire from that pin to the
        point, and the pin itself.
        """
        *contacts, after = switched.items
        before = len(self.columns)
        ends = self._box(box(BuiltBranches("and", tuple(contacts)), self.rails), [end])
        last = ends[0]
        for column in self.columns[before:]:
            # A contact on one line stands a fixed lead past the pin before it, so that the
            # layout knows how far right of the load the right rail must stand.
            one = len(column.glyphs) == 1 and len(self.glyphs[column.glyphs[0]].tracks) == 1
            if column.kind == "lead" and one:
                self.columns[column.id] = replace(column, kind="switch")
        match after:
            case BuiltRailRef():
                point = self.rails.get(after.name)
            case BuiltPointRef():
                point = after.points[0] if len(after.points) == 1 else None
            case BuiltPartRef():
                point = after.pins[0][0].point if after.pins and after.pins[0] else None
            case _:
                point = None
        # The pin of the last contact on the point after the contacts, and its wire.
        leaving = sorted(
            (pin.pin, wire)
            for item in contacts
            for pin in _pins(item)
            if point is not None
            and _same(pin.point, point)
            and (wire := self._wire_to(pin.pin, point)) is not None
        )
        leaves, wire = leaving[0] if leaving else (None, None)
        return last.anchor, point, wire, leaves

    def _box(self, found: Box, ends: list[_End]) -> list[_End]:
        """Walk one box of a row's header after *ends*, and return the ends that leave it."""
        item = found.item
        match found.kind:
            case "series":
                for each in found.boxes:
                    ends = self._box(each, ends)
                return ends
            case "parallel":
                return self._or(found, ends)
            case "part":
                assert isinstance(item, BuiltPartRef)
                n = found.lines
                ends = self._widen(ends, n)
                glyph = self._glyph(
                    self._kind(item),
                    item,
                    self._symbol(item),
                    [e.track for e in ends[:n]],
                    self._column("lead"),
                    ins=found.ins,
                    outs=found.outs,
                )
                out = []
                hidden: list[int] = []
                for i, end in enumerate(ends[:n]):
                    first = item.pins[i][0] if i < len(item.pins) and item.pins[i] else None
                    if first is not None and self._reached(item, first, end):
                        # A shared pin of a block device, such as a PLC's V1, is drawn
                        # once on the page (decisions #175). This line takes its room and
                        # draws nothing, and the rail does not reach down for it.
                        self._leave(end)
                        self._untap(end)
                        into = PinOf(glyph, "in", i)
                        self._run(end.track, end.anchor, into, None, None, number=True, open=True)
                        hidden.append(i)
                    else:
                        self._run_to(end, PinOf(glyph, "in", i), first)
                        self._reach(item, first, end)
                    # The line that leaves a terminal or a core shows its screw.
                    screw = first.pin if first is not None and self._kind(item) != "part" else None
                    out.append(_End(PinOf(glyph, "out", i), end.track, found.outs[i], shows=screw))
                if hidden:
                    self.glyphs[glyph] = replace(self.glyphs[glyph], hidden=tuple(hidden))
                return out + ends[n:]
            case "group":
                # A group of terminals or cores stands in one column, one on each line.
                column = self._column("group")
                out = list(ends)
                for i, (end, place) in enumerate(zip(ends, found.boxes, strict=False)):
                    out[i] = self._terminal(place, end, column)
                return out
            case "name":
                # A rail or a point named inside a header: the line takes its name from
                # here. A name of several points names one line for each point.
                assert isinstance(item, BuiltRailRef | BuiltPointRef)
                ends = self._widen(ends, found.lines)
                out = list(ends)
                for i, point in enumerate(found.outs):
                    end = ends[i]
                    if not _same(end.point, point):
                        # The built project has this line on another point than the name's,
                        # or on none. The name starts a line of its own after the end before
                        # it, and no line joins the two.
                        self._leave(end)
                        self.names.append(
                            Name(len(self.names), end.track, (end.anchor, *end.clear))
                        )
                        end = _End(NameOf(len(self.names) - 1), end.track, None)
                    label = self._label(
                        "name", item.name or "?", point, track=end.track, at=end.anchor
                    )
                    out[i] = _End(end.anchor, end.track, point, pending=end.pending, name=label)
                return out
        assert_never(found.kind)

    # ── Screws (decisions #179) ───────────────────────────────────────
    #
    # Every screw that a sheet names is the one that the build lands the wire on. `_lead`
    # draws the screw that a line starts from, from the build's wires alone. `_starts_at`
    # calls it for each child of a block or a row that `_child` walks, and `_or` for each
    # branch of an `Or`. Each Return pin's line meets its end through `_landing`, which
    # `_return` calls for each load and `_earths` for each stub.

    def _starts_at(self, item: BuiltPower | BuiltRow | BuiltEnd, ends: list[_End]) -> list[_End]:
        """Draw the screw that each line of *item* starts from, when the line before shows another.

        A block that starts from a bank draws the bank's first terminal, such
        as TB-1, or a rail whose name gives it, such as "TB-1 / P". The build
        lands the wire of each row on a terminal of its own, such as TB-2.
        The line then draws that terminal where the row leaves the block's
        line (`_lead`). This holds for a row of any shape, and for a load, a
        sense or a feed with no row. `_or` draws the terminal of each branch
        of an `Or` the same way.

        A nested block draws nothing on the lines that it takes from the
        block around it, and this returns *ends* as they are. Each child of
        the nested block comes back here through `_child`.
        """
        match item:
            case BuiltPower():
                return ends
            case BuiltRow():
                first = item.items[0] if item.items else None
            case BuiltEnd():
                first = item.item
            case _:
                assert_never(item)
        return self._lead(_pins(first) if first is not None else [], ends)

    def _lead(self, pins: Sequence[BuiltPinAt], ends: list[_End]) -> list[_End]:
        """Draw the terminal or core that the wires into *pins* start at, on each line of *ends*.

        *pins* holds the pins of the first item that starts from *ends*. The
        answer comes from the build alone. For each pin on the point of a
        line, the row draws `BuiltPinAt.wire` to it from the item before.
        When the far ends of those wires are one terminal or core, and the
        line shows another screw or none, the line draws that screw. Nothing
        that the walk carries from block to block or from page to page
        changes the answer. The run into the screw draws no wire of its own,
        so it prints no wire number.
        """
        names = {pin.pin for pin in pins}
        out = list(ends)
        for i, end in enumerate(ends):
            if end.point is None:
                continue
            screws = {
                far
                for pin in pins
                if _same(pin.point, end.point)
                and (far := self._far(pin.wire, pin.pin)) is not None
                and far not in names
                and self._terminal_pin(far)
            }
            # The wires from one line start at two screws when the build gives the branches
            # of an `Or` a terminal each. `_or` then draws each branch's terminal on its
            # branch.
            if len(screws) != 1 or end.shows in screws:
                continue
            lead = self._column("lead")
            out[i] = self._screw_at(screws.pop(), end, lead, None, number=False)
        return out

    def _landing(
        self, pins: Sequence[str], wire: str | None, ret: _Ret | None, point: str | None
    ) -> _Landing:
        """Return how the line from Return pins *pins* on *point* meets its end.

        *pins* holds the pins that the line leaves: a load's Return pin, the
        last contact of an odd return, or the Return pins of a stub. It is
        empty when the line leaves no pin. *wire* is the wire that a row asks
        the line to draw, or None. *ret* is the right rail of the block, or
        None for a stub.
        """
        own = wire or (self._wire_to(pins[0], point) if pins else None)
        far = self._far(own, pins[0]) if pins else None
        if ret is not None and _same(point, ret.point):
            if far is None or far in ret.names or self._screw(far) is None:
                return _Landing("rail")
            if self._terminal_pin(far):
                return _Landing("terminal", far)
            # The wire lands on a pin of another part. No symbol on the line can show it, so
            # the line ends at a name that gives the pin.
        name = self._name(point) or "?"
        # A wire that a row draws elsewhere is not named here, so taking out its lines there
        # leaves it undrawn.
        screws = self._lands(pins, wire)
        return _Landing("end", None, f"{screws} / {name}" if screws else name)

    def _screw_at(
        self, pin: str, end: _End, column: int, wire: str | None, number: bool = True
    ) -> _End:
        """Draw terminal or core *pin* on the line of *end*, and return the end that leaves it.

        The run into it draws *wire*, with the wire number when *number* is
        True. The terminal is on the point of *end*.
        """
        tag, _, name = pin.partition(":")
        part = next((t.part for t in self.terminals.get(tag, ()) if t.marking == name), name)
        point = end.point
        ref = BuiltPartRef(
            tag, part, f"{tag}:{name}", None, False, (), pins=((BuiltPinAt(pin, point, wire),),)
        )
        glyph = self._glyph(
            self._kind(ref), ref, "terminal", [end.track], column, ins=(point,), outs=(point,)
        )
        self._settle(end, wire)
        self._run(end.track, end.anchor, PinOf(glyph, "in", 0), wire, point, number=number)
        self.leaving.add((end.anchor, end.track))
        return _End(PinOf(glyph, "out", 0), end.track, point, shows=pin)

    def _wire_to(self, pin: str, point: str | None) -> str | None:
        """Return the id of the wire that a line from *pin* on *point* draws, or None.

        A wire that a row asks for comes before one that only a declaration
        asks for, and then the lowest id comes first. The choice depends on
        the build alone, and never on the order of its list.
        """
        found = [
            wire
            for wire in self.built.wires
            if wire.point == point and pin in (wire.drawn or (wire.start, wire.end))
        ]
        if not found:
            return None
        return min(found, key=lambda wire: (wire.sheet is None, wire.id)).id

    def _terminal(self, place: Box, end: _End, column: int) -> _End:
        """Place one terminal or core of a group on the line of *end*, and return the end that leaves it."""
        ref = place.item
        assert isinstance(ref, BuiltPartRef)
        first = ref.pins[0][0] if ref.pins and ref.pins[0] else None
        glyph = self._glyph(
            self._kind(ref),
            ref,
            "terminal",
            [end.track],
            column,
            ins=place.ins[:1],
            outs=place.outs[:1],
        )
        self._run_to(end, PinOf(glyph, "in", 0), first)
        screw = first.pin if first is not None else None
        return _End(PinOf(glyph, "out", 0), end.track, place.outs[0], shows=screw)

    def _or(self, found: Box, ends: list[_End]) -> list[_End]:
        """Walk the branches of an `Or` one under another, between a split and a join.

        Each line of the `Or` has its own split and its own join, on lanes a
        line's gap apart. A branch that starts at a rail or a point is not
        joined to the split, so it goes below the others. It starts at its
        name. When every branch starts at a rail or a point, the first goes
        on the lines of the row and no line reaches it from the row.

        The join of each line is on the point that the build states
        (`BuiltBranches.points`). A branch whose end is on another point, or
        on none, stops short of the join. The build keeps the two apart, and
        a finding says why.

        The stub from the end of each branch to the join belongs to the wire
        that the build names for that end (`BuiltBranches.joins`). The stub
        of the branch that the line leaves from belongs to the wire of the
        next pin (`BuiltBranches.leaves`). So does the stretch of the join
        from that branch's end up to the first branch's, where the line goes
        on. Any other stub, the splits and the other stretches of the join
        belong to their point only.
        """
        item = found.item
        assert isinstance(item, BuiltBranches)
        if not found.boxes:
            return ends
        n = found.lines
        ends = self._widen(ends, n)
        heads = ends[:n]
        split = self._channel("split", tuple(a for h in heads for a in (h.anchor, *h.clear)))
        order = found.stack
        joined = found.boxes[order[0]].fed
        splits: list[_End] = []
        for i, head in enumerate(heads):
            if head.point is None or not joined:
                # No line reaches the split, so a name that starts the first branch
                # stands clear of the end before the `Or`.
                self._leave(head)
                clear = (head.anchor, *head.clear)
                splits.append(_End(Spot(split, i), head.track, None, clear=clear))
                continue
            self._settle(head, None)
            net = self._net(head.point, split, None, lane=i)
            self._run(head.track, head.anchor, LaneOf(net), None, head.point, number=False)
            self.leaving.add((head.anchor, head.track))
            self._tap(net, head.track)
            splits.append(_End(LaneOf(net), head.track, head.point, net=net, shows=head.shows))
        branch_ends: list[list[_End]] = []
        for pos, k in enumerate(order):
            branch = found.boxes[k]
            if pos == 0:
                starts = [
                    _End(s.anchor, s.track, s.point, clear=s.clear, shows=s.shows) for s in splits
                ]
            elif not branch.fed:
                tracks = self._band("branch", n)
                starts = [_End(Spot(split, i), t, None) for i, t in enumerate(tracks)]
            else:
                tracks = self._band("branch", n)
                starts = [self._drop(s, t) for s, t in zip(splits, tracks, strict=True)]
            if branch.item is not None:
                # The build can give each branch a terminal of its own (decisions #179).
                starts = self._lead(_pins(branch.item), starts)
            branch_ends.append(self._box(branch, starts)[:n])
        join = self._channel("join", tuple(e.anchor for line in branch_ends for e in line))
        out: list[_End] = []
        for i in range(n):
            joins = item.joins[i] if i < len(item.joins) else ()
            leaves = item.leaves[i] if i < len(item.leaves) else None
            last = order.index(leaves) if leaves is not None else -1
            first = branch_ends[0][i]
            point = found.outs[i]
            net = self._net(point, join, None, lane=i)
            pending: list[_RunB | _PieceB | _Choice] = []
            # The stretches of the join from each branch's end up to the first branch.
            stretches: list[_PieceB] = []
            choice = _Choice([])
            above = first.track
            for pos, (k, line) in enumerate(zip(order, branch_ends, strict=True)):
                e = line[i]
                if not _same(e.point, point):
                    self._settle(e, None)
                    continue
                wire = joins[k] if k < len(joins) else None
                met = self.drawn.get(wire) if wire is not None else None
                if met is not None and e.anchor not in met:
                    # The build names this wire at a place that the sheet has drawn, such
                    # as the pin of a terminal that stands between one point and itself, or
                    # the stub of an earlier branch of this join, on another track. The
                    # stub touches no end of what is drawn, so it shows only its point.
                    wire = None
                elif met is None and wire in self.before:
                    # An earlier page of the same sheet draws the wire at another join. This
                    # stub touches nothing of it, so it shows only its point.
                    wire = None
                run = self._run(e.track, e.anchor, LaneOf(net), wire, point, number=True)
                self.leaving.add((e.anchor, e.track))
                if wire is None and k == leaves:
                    pending += [*e.pending, run]
                else:
                    self._settle(e, wire)
                if pos:
                    piece = _PieceB(above, e.track, None, point)
                    above = e.track
                    self.nets[net].pieces.append(piece)
                    self.steps.append(("piece", net))
                    # The line goes on from the first branch's place, so the stretch from
                    # the end that it leaves from up to there carries the leaving wire.
                    if pos <= last:
                        pending.append(piece)
                    stretches = [*stretches, piece]
                    if leaves is None and wire is not None:
                        choice.options.append((wire, stretches))
            if choice.options:
                pending.append(choice)
            out.append(_End(LaneOf(net), first.track, point, pending=pending))
        return out + ends[n:]

    # ── Lines, runs and nets ──────────────────────────────────────────

    def _drop(self, feed: _End, track: int) -> _End:
        """Return an end on *track*, reached from *feed* by a net that drops from it.

        A feed that is not a lane, such as the end of a row, gets a net in
        the channel after it. A run reaches that net from the feed, unless a
        run already leaves the feed on its track and passes the net's lane.
        """
        if track == feed.track or feed.point is None:
            return _End(feed.anchor, track, feed.point, shows=feed.shows)
        if feed.net is None:
            drops = feed.drops
            assert drops is not None, feed
            if drops.channel is None:
                drops.channel = self._channel("drops", drops.after)
            net = self._net(feed.point, drops.channel, feed.track, lane=feed.lane)
            if (feed.anchor, feed.track) in self.leaving:
                self.nets[net].through.append((feed.track, feed.anchor))
            else:
                self._run(feed.track, feed.anchor, LaneOf(net), None, feed.point, number=False)
                self.leaving.add((feed.anchor, feed.track))
            feed.net = net
            feed.anchor = LaneOf(net)
        self._tap(feed.net, track)
        return _End(feed.anchor, track, feed.point, shows=feed.shows)

    def _tap(self, net: int, track: int) -> None:
        """Extend *net* down to *track*, where a level line meets it."""
        found = self.nets[net]
        if found.last is not None and found.last != track:
            found.pieces.append(_PieceB(found.last, track, None, found.point))
            self.steps.append(("piece", net))
        found.last = track

    def _untap(self, end: _End) -> None:
        """Take back the piece that brought a net down to *end*, when no line leaves the net there.

        The next tap of the net then starts from the tap before it.
        """
        if not isinstance(end.anchor, LaneOf):
            return
        net = end.anchor.net
        found = self.nets[net]
        if found.last != end.track or not found.pieces or found.pieces[-1].bottom != end.track:
            return
        meets = (end.anchor in (r.start, r.end) for r in self.runs if r.track == end.track)
        if any(meets) or any(t == end.track for t, _ in found.through):
            return
        piece = found.pieces.pop()
        found.last = piece.top
        k = len(self.steps) - 1 - self.steps[::-1].index(("piece", net))
        del self.steps[k]

    def _reached(self, item: BuiltPartRef, pin: BuiltPinAt, end: _End) -> bool:
        """Say whether a drawn run on the page already reaches *pin* of *item* with the wire that *end* brings.

        Only the pins of a device drawn as a block count. The figure of
        such a device shows each pin once, and a slice of its box stands
        for one device (decisions #158).
        """
        return (
            item.device in self.blocks
            and pin.wire is not None
            and _same(end.point, pin.point)
            and (pin.pin, pin.wire) in self.reached
        )

    def _reach(self, item: BuiltPartRef, pin: BuiltPinAt | None, end: _End) -> None:
        """Note that a drawn run from *end* reaches *pin* of *item*, when *item* is drawn as a block."""
        if (
            pin is not None
            and pin.wire is not None
            and item.device in self.blocks
            and _same(end.point, pin.point)
        ):
            self.reached.add((pin.pin, pin.wire))

    def _run_to(
        self, end: _End, anchor: Anchor, pin: BuiltPinAt | None, point: str | None = None
    ) -> None:
        """Make the run from *end* to *anchor* on the same track, ending at *pin*.

        The run, and the runs and pieces that *end* has pending, belong to
        the wire that the built project names on *pin*.
        """
        self._connect(end, anchor, pin.point if pin else None, pin.wire if pin else None)

    def _connect(self, end: _End, anchor: Anchor, point: str | None, wire: str | None) -> None:
        """Make the run from *end* to *anchor*, drawn only when the build joins the two.

        *point* is the point that the built project has *anchor* on. The
        run is drawn when *end* is on the same point. Otherwise the run is
        open: it takes its room, and no line is drawn. This function decides
        whether a line reaches the in pin of a part, a terminal or a core, and
        whether it reaches an arrow to another sheet.

        `_same` is the rule. The stubs of an `Or`, a name inside a header, a
        Return pin and the rails that a nested block starts from call it
        too. A split and a drop leave from one end, and the walk makes them
        only when that end is on a point.
        """
        drawn = _same(end.point, point)
        if drawn:
            self._settle(end, wire)
        else:
            self._leave(end)
        self._run(
            end.track,
            end.anchor,
            anchor,
            wire if drawn else None,
            point if drawn else None,
            number=True,
            open=not drawn,
        )
        if drawn:
            self.leaving.add((end.anchor, end.track))

    def _settle(self, end: _End, wire: str | None) -> None:
        """Give *end*'s pending runs and pieces the wire *wire*."""
        if wire is not None and end.pending:
            self.drawn.setdefault(wire, set()).add(end.anchor)
        for made in end.pending:
            if isinstance(made, _Choice):
                for option, stretches in made.options:
                    if wire is not None and option == wire:
                        for piece in stretches:
                            piece.wire = wire
                continue
            made.wire = wire
        end.pending = []

    def _leave(self, end: _End) -> None:
        """Leave *end* with no line that goes on from it.

        Call it only when no line goes on from *end*. It counts the runs
        that end at the lane, not the runs that leave it. A run that waited
        for the wire of the next pin belongs to no wire. When it is the only
        line at a join, it ends in the air there, so it carries no wire
        number.
        """
        for made in end.pending:
            if isinstance(made, _RunB) and isinstance(made.end, LaneOf):
                if sum(1 for run in self.runs if run.end == made.end) == 1:
                    made.number = False
        self._settle(end, None)

    def _widen(self, ends: list[_End], n: int) -> list[_End]:
        """Return *ends* with an open end added on each next track, up to *n* ends."""
        ends = list(ends)
        while len(ends) < n:
            last = ends[-1]
            ends.append(_End(last.anchor, self._next(last.track), None, clear=last.clear))
        return ends

    def _run(
        self,
        track: int,
        start: Anchor,
        end: Anchor,
        wire: str | None,
        point: str | None,
        number: bool,
        open: bool = False,
    ) -> _RunB:
        run = _RunB(track, start, end, wire, point, number, open)
        if wire is not None:
            self.drawn.setdefault(wire, set()).update((start, end))
        self.steps.append(("run", len(self.runs)))
        self.runs.append(run)
        return run

    def _net(
        self, point: str | None, channel: int, top: int | None, lane: int | None = None
    ) -> int:
        """Make a net in *channel* and return its id.

        The net goes on lane *lane*, or on the lane after the channel's last
        net. It starts at track *top*, or at its first tap when *top* is None.
        """
        nets = self.channels[channel].nets
        found = _NetB(point, channel, len(nets) if lane is None else lane, top, last=top)
        self.nets.append(found)
        nets.append(len(self.nets) - 1)
        return len(self.nets) - 1

    def _channel(
        self, kind: Literal["rails", "drops", "split", "join", "returns"], after: tuple[Anchor, ...]
    ) -> int:
        self.channels.append(_ChannelB(kind, after))
        return len(self.channels) - 1

    # ── Bands, glyphs and labels ──────────────────────────────────────

    def _band(
        self,
        kind: Literal["block", "column", "row", "branch", "aside", "down"],
        n: int,
        nested: bool = False,
        arrow: bool = False,
        bracket: bool = False,
        on: int | None = None,
    ) -> list[int]:
        """Make a band of *n* tracks and return them.

        A band on the column band *on* starts on that band's tracks.
        """
        tracks: list[int] = []
        if on is not None:
            tracks = list(self.bands[on].tracks[:n])
        while len(tracks) < n:
            tracks.append(self.ntracks)
            self.ntracks += 1
        band = Band(len(self.bands), kind, tuple(tracks), on, nested, arrow, bracket)
        self.bands.append(band)
        self.band_tracks.append(tracks)
        self.steps.append(("band", band.id))
        for track in tracks:
            self.band_of[track] = tracks
        return tracks

    def _next(self, track: int) -> int:
        """Return the track below *track* in its band, adding one when the band has no more."""
        tracks = self.band_of[track]
        i = tracks.index(track) + 1
        if i == len(tracks):
            tracks.append(self.ntracks)
            self.band_of[self.ntracks] = tracks
            self.ntracks += 1
        return tracks[i]

    def _column(self, kind: Literal["lead", "group", "sources", "end", "switch", "return"]) -> int:
        self.columns.append(Column(len(self.columns), kind, ()))
        return len(self.columns) - 1

    def _glyph(
        self,
        kind: Literal["part", "terminal", "core", "arrow", "end"],
        ref: BuiltPartRef | None,
        symbol: str,
        tracks: list[int],
        column: int,
        point: str | None = None,
        ins: tuple[str | None, ...] = (),
        outs: tuple[str | None, ...] = (),
    ) -> int:
        text = None
        if kind in ("terminal", "core") and ref is not None:
            pin = ref.pins[0][0].pin if ref.pins and ref.pins[0] else None
            # A wire that the build ends at a bank, because the strip had no terminal left for
            # it, prints the tag, a dash and the bank's name, such as "TB-P".
            text = ref.device if pin is None else self._screw(pin) or pin.replace(":", "-", 1)
        glyph = Glyph(
            len(self.glyphs), kind, ref, symbol, tuple(tracks), column, point, ins, outs, text=text
        )
        self.glyphs.append(glyph)
        found = self.columns[column]
        self.columns[column] = Column(found.id, found.kind, (*found.glyphs, glyph.id))
        self.steps.append(("glyph", glyph.id))
        return glyph.id

    def _label(
        self,
        kind: Literal["rail", "name", "beside", "comment", "bracket", "down"],
        text: str,
        point: str | None,
        track: int | None = None,
        net: int | None = None,
        glyph: int | None = None,
        at: Anchor | None = None,
        nets: tuple[int, ...] = (),
        glyphs: tuple[int, ...] = (),
        output: str | None = None,
    ) -> int:
        label = Label(
            len(self.labels), kind, text, point, track, net, glyph, at, nets, glyphs, output=output
        )
        self.labels.append(label)
        self.steps.append(("label", label.id))
        return label.id

    # ── The result ────────────────────────────────────────────────────

    def _freeze(self) -> Rungs:
        runs = tuple(
            Run(i, r.track, r.start, r.end, r.wire, r.point, r.number, r.open)
            for i, r in enumerate(self.runs)
        )
        taps: dict[int, list[Tap]] = {}
        for run in runs:
            if run.open:
                continue
            if isinstance(run.start, LaneOf):
                taps.setdefault(run.start.net, []).append(Tap(run.track, "right"))
            if isinstance(run.end, LaneOf):
                taps.setdefault(run.end.net, []).append(Tap(run.track, "left"))
        nets = tuple(
            Net(
                i,
                n.point,
                n.channel,
                n.lane,
                n.top,
                n.head,
                n.supply,
                n.arrow,
                (*(Tap(t, "through", a) for t, a in n.through), *taps.get(i, ())),
                tuple(Piece(p.top, p.bottom, p.wire, p.point) for p in n.pieces),
                n.pair,
                n.down,
                n.down_pair,
                n.also,
            )
            for i, n in enumerate(self.nets)
        )
        channels = tuple(
            Channel(i, c.kind, c.after, tuple(c.nets), tuple(c.slots))
            for i, c in enumerate(self.channels)
        )
        return Rungs(
            self.sheet.number,
            self.sheet.title,
            self.ntracks,
            tuple(replace(b, tracks=tuple(self.band_tracks[b.id])) for b in self.bands),
            tuple(self.glyphs),
            tuple(self.columns),
            channels,
            nets,
            runs,
            tuple(self.labels),
            tuple(self.names),
            tuple(tuple(columns) for _, columns in self.beside.values() if len(columns) > 1),
            self._earths(),
            tuple(self.steps),
            tuple(self.asides),
        )

    def _earths(self) -> tuple[Earth, ...]:
        """Return the earth pins, then the Return pins that no part holds, of each device on the sheet.

        Only the pins that no row of the sheet draws count, and only those
        of a device with a part on the sheet that is not drawn as a block.
        A Return pin counts when it is on a point.
        """
        earth = {rail.name for rail in self.built.rails if rail.earth}
        on_sheet = {g.ref.device for g in self.glyphs if g.kind == "part" and g.ref is not None}
        drawn = {
            pin.pin for g in self.glyphs if g.ref is not None for line in g.ref.pins for pin in line
        }
        found: list[Earth] = []
        for device in self.built.devices:
            if device.tag not in on_sheet or device.drawn_as == "block":
                continue
            for entry in device.pinned:
                if not isinstance(entry.target, BuiltRailRef) or entry.target.name not in earth:
                    continue
                pins = tuple(f"{device.tag}:{pin}" for pin in entry.pins)
                if not pins or drawn & set(pins):
                    continue
                point = next((p for p in self.built.points if pins[0] in p.pins), None)
                wire = next((w.id for w in self.built.wires if pins[0] in (w.start, w.end)), None)
                number = point.name if point is not None and point.origin == "inline" else None
                found.append(
                    Earth(
                        device.tag,
                        pins,
                        entry.target.name,
                        point.id if point is not None else None,
                        wire,
                        number,
                        len(earth) > 1,
                    )
                )
        for device in self.built.devices:
            if device.tag not in on_sheet or device.drawn_as == "block" or not device.returns:
                continue
            pins = tuple(f"{device.tag}:{pin}" for pin in device.returns)
            point = next((p for p in self.built.points if pins[0] in p.pins), None)
            if point is None or drawn & set(pins):
                continue
            wire = next((w.id for w in self.built.wires if pins[0] in (w.start, w.end)), None)
            # The name under the stub gives the screws that the pins land on first, such as
            # "CBL3-BU / N1" (decisions #179).
            text = self._landing(pins, wire, None, point.id).name
            found.append(Earth(device.tag, pins, text, point.id, wire, None, False, "return"))
        return tuple(found)

    # ── Lookups ───────────────────────────────────────────────────────

    def _symbol(self, ref: BuiltPartRef) -> str:
        if ref.device in self.strips or ref.part is None:
            return "terminal"
        return self.symbols.get((ref.device, ref.part), "box")

    def _kind(self, ref: BuiltPartRef) -> Literal["part", "terminal", "core"]:
        if self._symbol(ref) != "terminal":
            return "part"
        return "core" if ref.device in self.cables else "terminal"

    def _item_point(self, item: BuiltItem | None) -> str | None:
        match item:
            case BuiltRailRef():
                return self.rails.get(item.name)
            case BuiltPointRef():
                return item.points[0] if item.points else None
            case BuiltPartRef():
                return item.pins[0][0].point if item.pins and item.pins[0] else None
        return None

    def _lines(self, item: BuiltRow | BuiltEnd) -> int:
        """Return the number of lines that a row brings to its end, or that an end takes."""
        if isinstance(item, BuiltEnd):
            return box(item.item, self.rails).lines
        n = header(item.items, self.rails).lines
        if item.body and isinstance(item.body[0], BuiltEnd):
            n = max(n, box(item.body[0].item, self.rails).lines)
        return n

    def _span(self, item: BuiltRow | BuiltEnd) -> int:
        """Return the number of tracks that *item* needs: the most lines of any glyph on its lines.

        A row's first body item goes on the row's lines, so the row needs its
        tracks too. A load needs a track for each of its Return pins.
        """
        if isinstance(item, BuiltEnd):
            n = box(item.item, self.rails).lines
            if item.kind == "load" and isinstance(item.item, BuiltPartRef):
                returns = {pin.pin for line in item.item.pins[:n] for pin in line[1:]}
                n = max(n, len(returns))
            return n
        n = self._lines(item)
        if item.body and not isinstance(item.body[0], BuiltPower):
            n = max(n, self._span(item.body[0]))
        return n

    def _name(self, point: str | None) -> str | None:
        found = self.points.get(point) if point is not None else None
        return found.name if found is not None else None

    # ── Screws (decisions #179) ───────────────────────────────────────

    def _screw(self, pin: str) -> str | None:
        """Return how the sheet names *pin*, such as "TB-8" or "PS1 -2", or None when it is no screw.

        A terminal and a core print as their symbols print them. A device's
        pin prints as its tag and the pin's name. A rail, a supply name, a
        bare strip and a bank are not screws. The build ends a wire at a
        bank or a bare strip only when it had no terminal left for it, and
        `terminal-full` says so.
        """
        tag, colon, name = pin.partition(":")
        if not colon:
            return None
        if tag in self.cables:
            return f"{tag}-{name}"
        if tag in self.strips:
            if name in self.banks[tag] and name not in self.markings[tag]:
                return None
            return f"{tag}-{name}"
        return f"{tag} {name}"

    def _terminal_pin(self, pin: str) -> bool:
        """Say whether *pin* is a terminal of a strip or a core of a cable."""
        return pin.partition(":")[0] in self.strips and self._screw(pin) is not None

    def _pins_on(self, tag: str, point: str | None) -> set[str]:
        """Return the screws of device, strip or cable *tag* that are on *point*.

        A bank counts each of its terminals.
        """
        found = self.points.get(point) if point is not None else None
        if found is None:
            return set()
        pins = {p for p in found.pins if p.partition(":")[0] == tag and self._screw(p)}
        for terminal in self.terminals.get(tag, ()):
            if terminal.point == point:
                pins.add(f"{tag}:{terminal.marking}")
        return pins

    def _rail_text(
        self, tag: str, pin: str | None, point: str | None, name: str
    ) -> tuple[str, frozenset[str]]:
        """Return the name of a rail from *pin* of *tag* on *point*, and the screws that it names.

        The name is the tag and the point's *name*, such as "PWS1 / 24vdc".
        A strip or a cable always gives its terminal or core instead, such
        as "TB-8 / neutral". A device gives its pin when it has more than one
        screw on the point, such as "PS1 -2 / 0V" (decisions #179). *pin* is
        None when the rail stands for no one screw, such as a bank whose
        returns land on several of its terminals. The name then gives the
        tag and names no screw.
        """
        on = self._pins_on(tag, point)
        screw = self._screw(pin) if pin is not None else None
        if tag in self.strips and screw is not None and pin is not None:
            # A strip or a cable always gives its terminal or core (Sam, 2026-12-09).
            return f"{screw} / {name}", frozenset({pin})
        if len(on) > 1:
            if screw is None or pin is None:
                return f"{tag} / {name}", frozenset()
            return f"{screw} / {name}", frozenset({pin})
        return f"{tag} / {name}", frozenset(on)

    def _far(self, wire: str | None, pin: str) -> str | None:
        """Return the end of *wire* that is not *pin*, as the rows draw it, or None."""
        found = self.wires.get(wire) if wire is not None else None
        if found is None:
            return None
        start, end = found.drawn or (found.start, found.end)
        if pin not in (start, end) or start == end:
            return None
        return end if start == pin else start

    def _lands(self, pins: Sequence[str], wire: str | None) -> str:
        """Return the screws that the wires from *pins* land on, as the sheet prints them.

        These are the far end of *wire*, and the far end of each wire at one
        of *pins* that only a declaration asks for. No row draws such a wire,
        so the sheet names its far end where the pin's line ends. The text is
        empty when no such end is a screw.
        """
        found: set[str] = set()
        for each in self.built.wires:
            if each.id != wire and each.sheet is not None:
                continue
            for pin in pins:
                far = self._far(each.id, pin)
                text = self._screw(far) if far is not None and far not in pins else None
                if text is not None:
                    found.add(text)
        return ", ".join(sorted(found))
