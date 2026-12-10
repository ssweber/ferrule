"""Lay out the ladder sheets of a built project as plain placements.

`layout(built)` reads only the built project and returns `Placements`: for
each sheet, where each part, terminal, piece of wire, mark and label goes.
It draws nothing. `ladder.py` turns the placements of one sheet into a
scene. A later step, such as the cross-references of design §5, reads the
placements to find where a part or a point is drawn.

The layout puts a sheet's power blocks from top to bottom, in source order,
with the rows of each block below its rails. Nothing on the sheet comes from
coordinates in the drawing file (decisions #60).

- Each power block starts from a rail on the left for each line, labelled
  with its rail, supply or point name. A supply output's rail is labelled
  with the supply's tag and the output's name, such as "PWS1 / 24vdc". A
  part that starts a block and is not a supply output, such as a
  thermocouple, is placed at the top of its rail. When two or more blocks
  in a row start from the same rails, they share those rails. Each rail
  runs down once, with a dot at each tap. Where the lines of a row drop
  or split, line 1 takes the rightmost lane, so that the lines nest
  (decisions #147).
- A row runs to the right through the symbols of its header. Each lead is
  long enough for the wire's number between the texts at its ends: a pin's
  name below the line, or a terminal's marking above it.
  The row's first body item continues on the same line, and each later
  one drops to a line of its own below. A line drops past the name of the
  pin that it leaves, and `branch` past a terminal, so that no dot sits on
  a pin (decisions #146).
- The first symbols of the rows that start from the same lines stand in
  one column (decisions #148).
- The wire numbers of the lines that end at one place, such as one column
  of symbols or one join, stand in one column, in the middle of the stretch
  that those lines share (decisions #152).
- A row goes as close below the row before it as their texts allow: the
  tag of the new row clears the lowest text of the old one by `row_clear`.
- Each `load()`, `sense()` and `feed()` ends at one column. The right rail
  stands on the grid at a zone line a short way right of that column, set
  from the widest row. A load whose Return pin is on the block's `ret=` point joins
  the right rail. Any other Return pin ends at a terminal labelled with
  its point's name. The Return pin of a device drawn as a block ends at
  the name with no terminal, because the device's figure shows the pin
  (decisions #158). An odd return, such as `.pin("X2", And(~K1, DC_0V))`,
  draws its contacts on the pin's line past the load, before the end.
  When rows on one page reach the same pin of a device drawn as a block,
  only the first row draws a line to it (decisions #175). Nothing moves a
  row that is too long for the sheet to another sheet. When a line leaves
  such a row for the right rail, the rail stands right of the row's end,
  past the frame.
- A row that `as` names and that has no body ends at an arrow with the
  point's name and number. A row that `as` names and that has a body ends
  at arrows too when a block outside the row starts from its point. They
  stand below the body, as a last body item would. Each arrow's name is
  followed by the zone of each arrow at the other end of its point
  (`ferrule.xref`). A name of several lines is written once,
  beside a bracket over its lines (decisions #149).
- An earth pin that a `.pin()` puts on an earth rail leaves the bottom of
  its device's symbol as a stub to an earth mark (decisions #150). A
  Return pin that no part of its device holds, such as BU of a 3-wire
  prox, leaves it as a stub to the name of its point (decisions #175).
- A line hops over each upright line that it crosses, of any point.

Each line that a row draws to a pin belongs to the wire that the built
project names on that pin (`BuiltPinAt.wire`). A rail, a drop from one row
to the next and the upright line where the branches of an `Or` join belong
to their point only. A supply output's own wire is the short line at the
top of its rail.

The layout places a sheet in four steps:

1. `rungs()` finds what the sheet connects, as tracks, glyphs, nets and
   runs (`ferrule.rungs`).
2. `_lines()` gives each track its line, a whole number of grid units below the top rail.
3. `_Xs` gives each glyph, each lane of a net, each name and each wire
   number its x. It
   states each rule as a constraint in a `Graph` (`ferrule.graph`), and
   the graph is solved once.
4. `_draw()` adds each line to a `Board` (`ferrule.board`), and the board
   finds the dots and the hops. The board raises `Short` for a line that
   would short to another point.

Before step 2, the layout counts the lines of cross-references that each
part prints under its symbol, and the references that each name at an
arrow prints after it, from what the rows of the whole package name. Steps
2 and 3 leave room for them. Once every sheet is placed, `_refer()` fills
them in from where the sheets draw each part and each arrow
(`ferrule.xref`, decisions #155). So no place depends on the text of a
reference.

A `Short` from the board, and a `Cycle` or a `NoPlace` from the graph, is a
bug in ferrule (decisions #140, #143, #151). The layout then sets a block
of the sheet aside and places the sheet without it (decisions #154). The
sheet shows a dashed outline with a note in the block's place, and
`Placements.findings` holds a `block-not-drawn` error for the block.

Before it places a sheet, the layout asks `ferrule.pages` whether the
sheet's rows fit above the title band. A sheet whose rows do not fit goes on
over extra pages, numbered 4.1, 4.2 and so on, and each page is placed as a
sheet of its own (decisions #156). A row whose header alone is taller than
a page is set aside on a page of its own, with a `row-not-drawn` error. A
block whose sources, with the first load below them, are taller than a
page is set aside the same way, with a `block-too-tall` error.

Each device drawn as a block has a figure with every terminal, at the top
of the right edge of a page (`ferrule.figures`, decisions #158). Once the
pages are known, the layout asks which figures each page holds. It reads
only which pins the rows of each page draw. The last place where a right
rail may stand on a page then moves left by the width of the page's
figures, and by more when the page's widest comment needs it, so that the
rows and the comments end left of the figures. A row too long for that
still runs on to the right. `_refer()` fills in the zones between the rows
and the figures: under each box of the device in a row, at each terminal
of the figure, and after the name of a rail on a supply output. The boxes
of one device that stand in one column, on rows that follow each other,
are one `SlicePlace`, which the sheet draws as one tall box.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass, replace
from pathlib import Path
from typing import Literal, assert_never

from ferrule import figures, fonts, pages, symbols, xref
from ferrule.board import Board, Line, Short
from ferrule.built import (
    BuiltEnd,
    BuiltPartRef,
    BuiltPinAt,
    BuiltPointRef,
    BuiltPower,
    BuiltProject,
    BuiltRow,
    BuiltSheet,
)
from ferrule.figures import FigurePlace
from ferrule.findings import Finding, Where, finding
from ferrule.graph import Cycle, Graph, NoPlace
from ferrule.quantities import AmpRange, Amps
from ferrule.rungs import Anchor as RungAnchor
from ferrule.rungs import (
    Break,
    Channel,
    Column,
    Earth,
    Glyph,
    Label,
    LaneOf,
    Name,
    NameOf,
    Net,
    PinOf,
    Run,
    Rungs,
    Spot,
    rungs,
)
from ferrule.scene import Anchor, Box, Font
from ferrule.style import STYLE, Style
from ferrule.xref import reference as reference
from ferrule.xref import zone as zone

# A variable of a sheet's constraint graph, and how far right of it a place is.
_Term = tuple[int, float]


@dataclass(frozen=True)
class PartPlace:
    """A part, or a terminal of a strip, placed on a sheet.

    `kind` is "part", "terminal" or "core". `name` is the part's name, such
    as "OL1.trip", the terminal, such as "TB4:2", or the core of a cable,
    such as "CBL2:1". The symbol runs from `x` on the lines at `ys`. `box`
    is the ink of the symbol, without its labels. `earth` is True when a
    stub to an earth mark leaves the symbol's bottom. The description then
    goes beside the symbol. `ret` is True when a stub to the name of a
    return leaves it instead (decisions #175). The description then goes
    under the name.

    `refs` are the lines of cross-references under the symbol, in order
    (`ferrule.xref`). `ref_lines()` says where each one goes.

    `hidden` lists the lines whose first pin an earlier row on the page
    draws (`Glyph.hidden`). The part prints no name for that pin.

    `text` is what a terminal or a core prints (`Glyph.text`), and None for
    a part.
    """

    kind: Literal["part", "terminal", "core"]
    name: str
    ref: BuiltPartRef
    symbol: str
    x: float
    ys: tuple[float, ...]
    box: Box
    earth: bool = False
    refs: tuple[xref.XRef, ...] = ()
    hidden: tuple[int, ...] = ()
    ret: bool = False
    text: str | None = None


@dataclass(frozen=True)
class WirePlace:
    """The lines of one piece of a point, and the wire that they draw, if any.

    `wire` is the `BuiltWire.id` of the wire, or None for a piece that draws
    no wire of its own, such as a rail or a drop between rows. `point` is
    the id of the point that the piece is on, or None. `number` is True when
    the wire's number goes above the piece's level line. `at` is then the x
    of the middle of the number.
    """

    points: tuple[tuple[float, float], ...]
    wire: str | None
    point: str | None
    number: bool
    at: float | None = None


@dataclass(frozen=True)
class MarkPlace:
    """A mark on a point at (x, y).

    `kind` is one of these:

    - "dot": a dot where lines join.
    - "from": an arrow down onto a rail, for a point that continues from another sheet,
      or a rail that continues from the page before a page break (decisions #157).
    - "to": an arrow to the right, for a point that continues on another sheet.
    - "down": an arrow down below the foot of a rail, for a rail that goes on after a page
      break (decisions #157). The rail ends at (x, y), and the arrow points down from there.
    - "end": a terminal that ends a Return pin on a point other than the right rail's.
    - "name": the end of the line from a Return pin of a device drawn as a block. The
      line ends at the point's name, and the mark draws nothing (decisions #158).
    - "earth": an earth mark at the bottom end of the stub from an earth pin.
    - "stub": the bottom end of the stub from a Return pin that no part of its device
      holds. The point's name stands under it, and the mark draws nothing (decisions #175).
    """

    kind: Literal["dot", "from", "to", "down", "end", "name", "earth", "stub"]
    point: str | None
    x: float
    y: float


@dataclass(frozen=True)
class BracketPlace:
    """The bracket over the lines of a name of several points, as the corners of one line.

    It is on no point, because its name stands for several.
    """

    points: tuple[tuple[float, float], ...]


@dataclass(frozen=True)
class LabelPlace:
    """A text with its baseline at y, such as a rail's name, on a point or on none.

    `arrow` is set on the name at an arrow to or from another sheet. It
    says which side the arrow is on, the points of its arrows and where
    the first arrow is drawn. The references after the name are a label of
    their own, with the role "xref". The arrow under a rail that goes on
    after a page break prints no name (decisions #157). Its label is the
    references alone, with the role "xref" and `arrow` set.

    `output` is set on the name of a rail that prints the zone of a
    supply output after its text. It is the pin that the name stands for,
    such as "PWS1:+" for "PWS1 / 24vdc" (decisions #158).
    """

    text: str
    role: Font
    point: str | None
    x: float
    y: float
    anchor: Anchor = "start"
    arrow: xref.End | None = None
    output: str | None = None


@dataclass(frozen=True)
class AsidePlace:
    """The outline that a sheet shows in place of a block that the layout set aside (decisions #154).

    `file` and `line` say where the block's `power(...)` is. `last` is the
    last line where a block, a row or an end inside the block starts. `box`
    is the dashed outline, and `labels` are the lines of the note inside
    it. `why` is the name and the message of the error that the layout
    raised with the block on the sheet.

    `code` is "block-not-drawn" for a block that a bug in the layout
    stops. It is "row-not-drawn" for a block that holds a row taller than
    a sheet, which no page can hold (decisions #156). `file`, `line` and
    `last` then say where that row is. It is "block-too-tall" for a block
    whose sources, with the first load below them, are taller than a
    sheet. `file`, `line` and `last` then say where that block is. A block
    that a page break makes starts at its first item.
    """

    file: str
    line: int
    last: int
    box: Box
    labels: tuple[LabelPlace, ...]
    why: str
    code: Literal["block-not-drawn", "row-not-drawn", "block-too-tall"] = "block-not-drawn"


@dataclass(frozen=True)
class SlicePlace:
    """The boxes of one block device that stand in one column on rows that follow each other.

    The sheet draws them as one tall box, `box`, with the device's tag once
    above it and each pin's name inside it (decisions #158). `names` are the
    names of the parts, as `PartPlace.name` has them, from the top. `ref`
    is the line under the box that points to the device's figure.
    """

    device: str
    names: tuple[str, ...]
    box: Box
    ref: xref.XRef | None = None


@dataclass(frozen=True)
class SheetPlan:
    """The placements of one sheet, each list in drawing order.

    `number` is the number of the built sheet. `extra` is 0 for the sheet
    itself, and k for the k-th extra page that its rows go on to, which
    prints as 4.k (decisions #156). `figures` are the figures of the
    devices drawn as blocks, and `slices` the boxes of such devices that
    the sheet draws as one (decisions #158). `lines` holds the number of
    each line of the page that a reference by line would name
    (`xref.line_of`). The border prints those numbers when it prints line
    numbers (decisions #180).
    """

    number: int
    title: str | None
    parts: tuple[PartPlace, ...]
    wires: tuple[WirePlace, ...]
    marks: tuple[MarkPlace, ...]
    labels: tuple[LabelPlace, ...]
    brackets: tuple[BracketPlace, ...] = ()
    asides: tuple[AsidePlace, ...] = ()
    extra: int = 0
    figures: tuple[FigurePlace, ...] = ()
    slices: tuple[SlicePlace, ...] = ()
    lines: frozenset[int] = frozenset()

    @property
    def label(self) -> str:
        """The sheet's number as it prints, such as "4" or "4.1"."""
        return pages.label(self.number, self.extra)


@dataclass(frozen=True)
class Placements:
    """The placements of every ladder sheet of a built project, in source order.

    An extra page of a sheet comes right after the sheet. `findings` holds
    an error for each block that the layout set aside, in the order of the
    sheets: `block-not-drawn` for a bug in the layout, `row-not-drawn` for a
    row taller than a sheet, and `block-too-tall` for a block whose sources
    and first load are taller than a sheet. A frame of such a finding has no source
    line yet. `carets.place()` fills it in, as the build does for its own
    findings. After those come the warnings about the style's border
    settings (`border_findings()`).
    """

    sheets: tuple[SheetPlan, ...]
    findings: tuple[Finding, ...] = ()

    def sheet(self, number: int, extra: int = 0) -> SheetPlan:
        """Return the placements of sheet *number*, or of its extra page *extra*.

        Raise KeyError when there is no such sheet.
        """
        for plan in self.sheets:
            if (plan.number, plan.extra) == (number, extra):
                return plan
        raise KeyError(pages.label(number, extra))


# Where a user reports a block that the layout set aside.
ISSUES = "https://github.com/ssweber/ferrule/issues"


def layout(built: BuiltProject, style: Style = STYLE) -> Placements:
    """Return where each part, wire, mark and label of every sheet of *built* goes.

    A sheet whose rows do not fit above its title band goes on over extra
    pages (decisions #156). When a bug in the layout stops a page, the
    layout sets one or more of its blocks aside and places the rest
    (decisions #154). Each page then gets its cross-references (decisions
    #155).
    """
    room = _room(built, style)
    # A block that a page break makes starts from points that no block of the file starts
    # from. A row that `as` names on one of those points then ends at arrows, which need room.
    # So the pages are decided again, with room for those arrows, until no break makes a block
    # from a point that the pages before did not leave room for.
    stated = _started(b for sheet in built.sheets for b in sheet.blocks)
    starts: frozenset[str] = frozenset()
    while True:
        paged = [
            page for sheet in built.sheets for page in _pages(built, sheet, style, room, starts)
        ]
        made = _started(b for page in paged for b in page.sheet.blocks) - stated
        if made <= starts:
            break
        starts |= made
    package = [page.sheet for page in paged]
    ends: list[xref.End] = []
    # The pins that the rows of each page draw, and the width of its widest comment.
    pins: dict[str, list[str]] = {}
    comment: dict[str, float] = {}
    for page in paged:
        found = rungs(built, page.sheet, package=package, breaks=page.breaks)
        ends += [end for label in found.labels if (end := _end(found, label)) is not None]
        pins[page.label] = [
            at.pin
            for glyph in found.glyphs
            if glyph.ref is not None
            for line in glyph.ref.pins
            for at in line
        ]
        comment[page.label] = max(
            (
                fonts.text_width(lb.text, "note", style)
                for lb in found.labels
                if lb.kind == "comment"
            ),
            default=0.0,
        )
    room = replace(room, ends=ends, wide=xref.widest((page.label for page in paged), style))
    drawn_figures = figures.place(
        built,
        [(page.label, page.sheet.number) for page in paged],
        pins,
        room.wide,
        (_left_rail(style), _rail_top(style)),
        style,
    )
    # The wires that the earlier pages of each sheet draw, by the sheet's number.
    drawn: dict[int, frozenset[str]] = {}
    placed: list[SheetPlan] = []
    for page in paged:
        before = drawn.get(page.sheet.number, frozenset())
        on_page = drawn_figures.get(page.label, ())
        # A jumper on the stub of a pin of another point is a bug in ferrule, so this raises.
        figures.board(on_page, style)
        last = _last_return(style, figures.width(on_page, style), comment[page.label])
        plan = _sheet(built, page, style, room, package, before, last)
        drawn[page.sheet.number] = before | {w.wire for w in plan.wires if w.wire is not None}
        placed.append(replace(plan, figures=on_page))
    sheets = _refer(built, tuple(placed), room, style)
    aside = [_finding(plan, aside) for plan in sheets for aside in plan.asides]
    return Placements(sheets, (*aside, *border_findings(built.file or "", style)))


def border_findings(file: str, style: Style) -> list[Finding]:
    """Return a warning for each setting of `style.border` that leaves a reader unable to follow a reference.

    The sheets still draw as the settings say (decisions #174, #180).
    *file* is the drawing file, which the warnings point at.
    """
    border = style.border
    where = Where(file, 0)
    found: list[Finding] = []
    lines = border.rows == "lines" or border.rail_lines
    if border.cites == "zone" and (border.columns != "numbers" or border.rows != "letters"):
        found.append(
            finding(
                "border-without-zones",
                where,
                problem="the references name zones, and the border does not print them",
                hint=(
                    'set `Border.columns` to "numbers" and `Border.rows` to "letters",'
                    ' or set `Border.cites` to "line"'
                ),
                level="warning",
            )
        )
    if border.cites == "line" and not lines:
        found.append(
            finding(
                "border-without-lines",
                where,
                problem="the references name lines, and the border prints no line numbers",
                hint='set `Border.rail_lines` to True or `Border.rows` to "lines"',
                level="warning",
            )
        )
    if border.rows == "lines" and border.rail_lines:
        found.append(
            finding(
                "border-lines-twice",
                where,
                problem="the line numbers print twice: in the border and beside the rail",
                hint='set `Border.rail_lines` to False, or `Border.rows` to "letters"',
                level="warning",
            )
        )
    if border.line_every < 1:
        found.append(
            finding(
                "border-line-every",
                where,
                problem=f"`Border.line_every` is {border.line_every}, and a count starts at 1",
                hint="set `Border.line_every` to 1 or more. The border reads it as 1 now",
                level="warning",
            )
        )
    return found


def _finding(plan: SheetPlan, aside: AsidePlace) -> Finding:
    """Return the error for a block that *plan* sets aside."""
    if aside.code == "row-not-drawn":
        return finding(
            "row-not-drawn",
            Where(aside.file, aside.line),
            problem=(
                f"this row is taller than a sheet, so sheet {plan.label} shows a dashed outline"
                " in place of its block"
            ),
            hint="split the row into shorter rows, so that each one fits on a sheet",
        )
    if aside.code == "block-too-tall":
        return finding(
            "block-too-tall",
            Where(aside.file, aside.line),
            problem=(
                "the sources of this block, with the first load below them, are taller than"
                f" a sheet, so sheet {plan.label} shows a dashed outline in place of the block"
            ),
            hint=(
                "split the sources, or the load below them, into several power() blocks,"
                " so that each one fits on a sheet"
            ),
        )
    return finding(
        "block-not-drawn",
        Where(aside.file, aside.line),
        problem=(
            f"ferrule could not draw this block, so sheet {plan.label} shows a dashed"
            f" outline in its place ({aside.why})"
        ),
        hint=(
            "nothing in your file is wrong. This is a bug in ferrule."
            f" Report it at {ISSUES} and attach this file"
        ),
    )


def _limit(style: Style) -> float:
    """Return the lowest y that a sheet may print at: `row_clear` above the title band."""
    st = style
    return st.page_height - st.margin - st.zone_band - st.title_height - st.row_clear


def _pages(
    built: BuiltProject, sheet: BuiltSheet, style: Style, room: _Room, starts: frozenset[str]
) -> list[pages.Page]:
    """Return the pages of *sheet*: the sheet itself, then each extra page (decisions #156).

    A page fits when its blocks take no more lines than `page_lines()`. The
    lines alone say so, and the cross-references change no line, so the
    pages are decided before any x is placed. A block may start from each
    point of *starts* on some page, so a row that `as` names on one of them
    gets room for its arrows.
    """
    others = [s for s in built.sheets if s is not sheet]
    stubs = tuple(
        BuiltPower((BuiltPointRef(None, (point,)),), None, (), None, sheet.file, sheet.line)
        for point in sorted(starts)
    )

    def lines(
        blocks: Sequence[BuiltPower],
        rest: Sequence[BuiltPower],
        breaks: Sequence[tuple[int, Break]],
    ) -> int:
        page = replace(sheet, blocks=tuple(blocks))
        package = [*others, replace(sheet, blocks=(*blocks, *rest, *stubs))]
        found = rungs(built, page, package=package, breaks=breaks)
        return _lines(_reserve(found, room), style).count

    return pages.pages(built, sheet, lines, page_lines(style))


def _started(blocks: Iterable[BuiltPower | BuiltRow | BuiltEnd]) -> frozenset[str]:
    """Return each point that a block in *blocks*, or a block inside one, starts from by name."""
    found: set[str] = set()
    for item in blocks:
        if isinstance(item, BuiltEnd):
            continue
        if isinstance(item, BuiltPower):
            for source in item.sources:
                if isinstance(source, BuiltPointRef):
                    found.update(source.points)
        found |= _started(item.body)
    return frozenset(found)


# ── Cross-references (ferrule.xref, decisions #155) ───────────────────


@dataclass(frozen=True)
class _Room:
    """What the rows of the whole package name, which the cross-references leave room for.

    `named` holds, for each part, whether each place where a row names it
    is NC, in the order of the sheets. It comes from the rung trees of
    every sheet with no block set aside. `ends` holds the name at each
    arrow that the rows of the pages make, and `wide` is the width of the
    widest reference to a page. Both are known once the sheets are broken
    into pages. No y depends on them.

    `blocks` holds the tag of each device drawn as a block. A part of one
    prints a line under its symbol that points to the device's figure.
    `outputs` holds the id of each supply output of such a device, such as
    "PWS1:+". The name of a rail that stands for one of them prints the
    zone of that pin on the figure (decisions #158).

    `under` says which rating and description each part prints under its
    symbol. The pages count a part's lines from it.
    """

    moves: xref.Moves
    named: dict[xref.Key, list[bool]]
    ends: list[xref.End]
    wide: float
    under: Under
    blocks: frozenset[str] = frozenset()
    outputs: frozenset[str] = frozenset()


def _room(built: BuiltProject, style: Style) -> _Room:
    """Return how many cross-references each part of *built* leaves room for.

    `ends` is empty, and `wide` is the width of the widest reference to a
    sheet of *built*. `layout()` replaces both once it knows the pages.
    """
    named: dict[xref.Key, list[bool]] = {}
    for sheet in built.sheets:
        found = rungs(built, sheet)
        for glyph in found.glyphs:
            if glyph.kind == "part" and glyph.ref is not None and glyph.ref.part is not None:
                named.setdefault((glyph.ref.device, glyph.ref.part), []).append(glyph.ref.nc)
    wide = xref.widest((str(sheet.number) for sheet in built.sheets), style)
    blocks = figures.blocks(built)
    outputs = frozenset(
        f"{device.tag}:{pin}"
        for device in blocks.values()
        for part in device.parts
        if part.role == "Source"
        for pin in part.pins
    )
    return _Room(
        xref.Moves(built), named, [], wide, Under(built, style), frozenset(blocks), outputs
    )


def _end(found: Rungs, label: Label, spot: xref.Spot | None = None) -> xref.End | None:
    """Return the arrow end that *label* names, or None for a label that names no arrow."""
    side: xref.Side
    pair: str | None = None
    also: str | None = None
    match label.kind:
        case "beside" if label.glyph is not None and found.glyphs[label.glyph].kind == "arrow":
            side, points = "to", [found.glyphs[label.glyph].point]
        case "bracket" if label.glyphs:
            side, points = "to", [found.glyphs[g].point for g in label.glyphs]
        case "rail" if label.net is not None and found.nets[label.net].arrow:
            net = found.nets[label.net]
            side, points, pair, also = "from", [net.point], net.pair, net.also
        case "down" if label.net is not None:
            net = found.nets[label.net]
            side, points, pair = "to", [net.point], net.down_pair
        case "bracket" if label.nets:
            side, points = "from", [found.nets[n].point for n in label.nets]
        case _:
            return None
    return xref.End(side, frozenset(p for p in points if p is not None), spot, pair, also)


def _reserve(found: Rungs, room: _Room) -> Rungs:
    """Return *found* with the number of references that each part and each arrow's name prints.

    Each part also gets the number of lines of its rating and its
    description (`Glyph.under`).

    A part of a device drawn as a block prints one line, which points to
    the device's figure. A part that prints the lines of a coil or of a
    contact, such as a relay of a relay module, prints those lines alone,
    so that its row stays as tall as it is without a figure. The name of a
    rail that names a supply output of a device drawn as a block, such as
    "PWS1 / 24vdc", prints the zone of that output on the figure (decisions
    #158).
    """

    def lines(g: Glyph) -> int:
        assert g.ref is not None
        moved = room.moves.lines((g.ref.device, g.ref.part), room.named) if g.ref.part else 0
        return moved or (1 if g.ref.device in room.blocks else 0)

    glyphs = tuple(
        replace(g, refs=lines(g), under=len(room.under.texts(g.ref, g.symbol)))
        if g.kind == "part" and g.ref is not None
        else g
        for g in found.glyphs
    )

    def reserve(label: Label) -> Label:
        end = _end(found, label)
        if end is not None:
            return replace(label, refs=xref.expected(end, room.ends))
        return replace(label, zone=label.kind == "rail" and label.output in room.outputs)

    return replace(found, glyphs=glyphs, labels=tuple(reserve(label) for label in found.labels))


def _refer(
    built: BuiltProject, sheets: tuple[SheetPlan, ...], room: _Room, style: Style
) -> tuple[SheetPlan, ...]:
    """Return *sheets* with the cross-references that the places on all of them give.

    A part is at the middle of the box of its symbol, and an arrow's name
    at its first arrow. The references after an arrow's name start
    `label_gap` right of the name, on its baseline.

    A pin of a device drawn as a block is at its terminal on the device's
    figure, and at the middle of each symbol that draws it, on the pin's
    own line (decisions #158). A terminal of a figure cites the first of
    those symbols. A part of the device that prints no other reference
    cites the terminal of the first of its pins that a figure draws. The
    boxes that the sheet draws as one
    slice cite it once, under the slice.
    """
    drawn: dict[xref.Key, list[tuple[xref.Spot, bool]]] = {}
    ends: list[xref.End] = []
    ids = figures.pin_ids(built)
    # Where the rows draw each pin of a block, and where a figure draws it.
    rows: dict[tuple[str, str], list[xref.Spot]] = {}
    on_figure: dict[tuple[str, str], xref.Spot] = {}
    # Each place that a reference names. The border numbers the lines of these places.
    seen: set[xref.Spot] = set()
    for plan in sheets:
        for place in plan.parts:
            if place.kind == "part" and place.ref.part is not None:
                box = place.box
                # A reference by line names the part's first line, because the middle of
                # its box need not be on a line.
                spot = xref.Spot(plan.label, box.x + box.w / 2, box.y + box.h / 2, place.ys[0])
                drawn.setdefault((place.ref.device, place.ref.part), []).append(
                    (spot, place.ref.nc)
                )
            for i, line in enumerate(place.ref.pins):
                y = place.ys[min(i, len(place.ys) - 1)]
                for at in line:
                    if at.pin in ids:
                        spot = xref.Spot(plan.label, place.box.x + place.box.w / 2, y)
                        rows.setdefault(ids[at.pin], []).append(spot)
        ends += [label.arrow for label in plan.labels if label.arrow is not None]
        for figure in plan.figures:
            for terminal in figure.terminals:
                on_figure[figure.device, terminal.pin] = figures.spot(plan.label, terminal)

    def cite(key: tuple[str, str]) -> str:
        return xref.cite(on_figure[key], style, seen) if key in on_figure else xref.NOT_DRAWN

    def refs(place: PartPlace) -> tuple[xref.XRef, ...]:
        """Return the lines of references under *place*."""
        ref = place.ref
        if place.kind != "part":
            return place.refs
        found = (
            room.moves.refs((ref.device, ref.part), drawn, room.named, style, seen)
            if ref.part
            else ()
        )
        if found or ref.device not in room.blocks:
            return found
        first = first_pin(place)
        # A slice prints the line of its first box alone (`_fused`), so the lines that
        # these references name are counted after the slices are made.
        text = xref.cite(on_figure[first], style) if first is not None else xref.NOT_DRAWN
        return (xref.XRef(text, figure=True),)

    def first_pin(place: PartPlace) -> tuple[str, str] | None:
        """Return the first pin of *place* that a figure draws, or None."""
        keys = [ids[at.pin] for line in place.ref.pins for at in line if at.pin in ids]
        return next((key for key in keys if key in on_figure), None)

    def home(place: PartPlace) -> str | None:
        """Return the page of the figure that the line under *place* names, or None."""
        first = first_pin(place)
        return on_figure[first].sheet if first is not None else None

    def referred(figure: FigurePlace) -> FigurePlace:
        """Return *figure* with the text of each zone and of its note."""
        terminals = tuple(
            replace(
                t,
                zone=replace(
                    t.zone,
                    text=xref.cite(places[0], style, seen)
                    if (places := rows.get((figure.device, t.pin)))
                    else xref.NOT_DRAWN,
                ),
            )
            if t.zone is not None
            else t
            for t in figure.terminals
        )
        note = figure.note
        if note is not None:
            runs = [(run, cite((figure.device, run.first))) for run in figure.rest]
            note = replace(note, text=figures.note_text(runs))
        return replace(figure, terminals=terminals, note=note)

    out: list[SheetPlan] = []
    for plan in sheets:
        parts = tuple(replace(place, refs=refs(place)) for place in plan.parts)
        # The arrow under a rail that goes on after a page break prints no name. Its label
        # holds the place of its references, and it is dropped when there are none.
        labels = [label for label in plan.labels if not _placeholder(label)]
        for k, label in enumerate(labels):
            key = ids.get(label.output) if label.output is not None else None
            if key in on_figure:
                # The name of a rail that stands for a supply output is followed by the
                # zone of the output's terminal.
                labels[k] = replace(label, text=f"{label.text} {cite(key)}")
        for label in plan.labels:
            if label.arrow is None:
                continue
            named = xref.expected(label.arrow, room.ends)
            text = xref.arrow_text(label.arrow, ends, named, style, seen)
            if text is None:
                continue
            if _placeholder(label):
                labels.append(replace(label, text=text))
                continue
            if label.role == "rail" and label.arrow.side == "from":
                # The references go under the name of a rail under an arrow (decisions #157).
                y = label.y + _stack(style)
                labels.append(LabelPlace(text, "xref", label.point, label.x, y, label.anchor))
                continue
            w = fonts.text_width(label.text, label.role, style)
            x = label.x + (w / 2 if label.anchor == "middle" else w) + style.label_gap
            labels.append(LabelPlace(text, "xref", label.point, x, label.y))
        referred_plan = replace(
            plan,
            parts=parts,
            labels=tuple(labels),
            figures=tuple(referred(figure) for figure in plan.figures),
        )
        fused = _fused(referred_plan, room.blocks, home, style)
        out.append(fused)
        for place in fused.parts:
            # The line to the figure under a box that no slice draws, or under a slice.
            found = slice_of(fused.slices, place)
            prints = place.refs and place.refs[0].figure
            if prints or (found is not None and place.name == found.names[0]):
                first = first_pin(place)
                if first is not None:
                    seen.add(on_figure[first])
    # A reference can name a place on a page before or after its own, so the lines of
    # each page are known only when every page has its references.
    lines: dict[str, set[int]] = {}
    for spot in seen:
        lines.setdefault(spot.sheet, set()).add(xref.line_of(spot, style))
    return tuple(replace(plan, lines=frozenset(lines.get(plan.label, ()))) for plan in out)


def _fused(
    plan: SheetPlan,
    blocks: frozenset[str],
    home: Callable[[PartPlace], str | None],
    style: Style,
) -> SheetPlan:
    """Return *plan* with each run of boxes of one block device as one slice (decisions #158).

    The boxes of a run stand in one column, one under the other, and each
    prints only the line that points to the figure. Nothing else may stand
    between two of them: no part, wire, mark or text. The slice then prints
    that line once, under its last box, and the boxes print none.

    *home* gives the page of the figure that the line under a box names. A
    device can have figures on several pages. The boxes of a run all name
    one figure, so that the one line under the slice is true for each.
    """
    st = style

    def fusible(place: PartPlace) -> bool:
        return (
            place.kind == "part"
            and place.ref.device in blocks
            and symbols.boxed(place.symbol, st)
            and len(place.refs) == 1
            and place.refs[0].figure
        )

    obstacles: list[Box] = [place.box for place in plan.parts]
    for wire in plan.wires:
        for (x1, y1), (x2, y2) in itertools.pairwise(wire.points):
            obstacles.append(Box(min(x1, x2), min(y1, y2), abs(x2 - x1), abs(y2 - y1)))
    obstacles += [Box(mark.x, mark.y, 0.0, 0.0) for mark in plan.marks]
    obstacles += [fonts.text_box(lb.x, lb.y, lb.text, lb.role, lb.anchor, st) for lb in plan.labels]
    obstacles += [aside.box for aside in plan.asides]
    head = _head(st)
    for place in plan.parts:
        # The texts of every other part. A box prints its own above it and inside it.
        if not fusible(place):
            sym = symbols.place(
                symbols.symbol(place.symbol, len(place.ys), place.ref.nc, st),
                place.x,
                place.ys[0],
                st,
            )
            low = _refs_bottom(sym, place, st)
            box = place.box
            obstacles.append(Box(box.x, box.y - head, box.w, low - box.y + head))

    def clear(upper: PartPlace, lower: PartPlace) -> bool:
        """Say whether nothing stands between the boxes of *upper* and *lower*."""
        a, b = upper.box, lower.box
        top, bottom = a.y + a.h, b.y
        left, right = min(a.x, b.x), max(a.x + a.w, b.x + b.w)
        if bottom <= top or not (math.isclose(a.x, b.x) and math.isclose(a.w, b.w)):
            return False
        return not any(
            o.x < right and o.x + o.w > left and o.y < bottom and o.y + o.h > top for o in obstacles
        )

    columns: dict[float, list[PartPlace]] = {}
    for place in plan.parts:
        if fusible(place):
            columns.setdefault(round(place.x, 3), []).append(place)
    slices: list[SlicePlace] = []
    for column in columns.values():
        column.sort(key=lambda place: place.ys[0])
        run: list[PartPlace] = []
        for place in [*column, None]:
            if (
                place is not None
                and run
                and place.ref.device == run[-1].ref.device
                and home(place) == home(run[-1])
                and clear(run[-1], place)
            ):
                run.append(place)
                continue
            if len(run) > 1:
                top, low = run[0].box, run[-1].box
                slices.append(
                    SlicePlace(
                        run[0].ref.device,
                        tuple(member.name for member in run),
                        Box(top.x, top.y, top.w, low.y + low.h - top.y),
                        run[0].refs[0],
                    )
                )
            run = [place] if place is not None else []
    if not slices:
        return plan
    parts = tuple(
        replace(place, refs=()) if slice_of(slices, place) is not None else place
        for place in plan.parts
    )
    return replace(plan, parts=parts, slices=tuple(slices))


def slice_of(slices: Sequence[SlicePlace], place: PartPlace) -> SlicePlace | None:
    """Return the slice of *slices* that draws the box of *place*, or None."""
    box = place.box
    x, y = box.x + box.w / 2, box.y + box.h / 2
    for found in slices:
        inside = found.box
        if (
            place.name in found.names
            and inside.x <= x <= inside.x + inside.w
            and inside.y <= y <= inside.y + inside.h
        ):
            return found
    return None


def _refs_bottom(sym: symbols.Symbol, place: PartPlace, style: Style) -> float:
    """Return the bottom of the lowest thing that the placed *sym* of *place* prints under it."""
    box = place.box
    low = box.y + box.h
    # A description and a rating take two lines at most.
    lines = ref_lines(sym, place.earth, 2, max(len(place.refs), 1), style, ret=place.ret)
    return max(low, lines[-1][1] + style.text_gap)


def _placeholder(label: LabelPlace) -> bool:
    """Say whether *label* holds the place of the references under an arrow down (decisions #157)."""
    return label.role == "xref" and label.arrow is not None and not label.text


def ref_lines(
    sym: symbols.Symbol,
    earth: bool,
    above: int,
    n: int,
    style: Style = STYLE,
    *,
    ret: bool = False,
) -> list[tuple[float, float]]:
    """Return the middle and the baseline of each of *n* lines of references under the placed *sym*.

    The lines start at the symbol's "refs" slot, under the *above* lines of
    the description slot when the refs slot follows it, such as a rating
    and a description. With *earth*, a stub to an earth mark leaves the
    symbol's bottom, and the stub's refs slot is under the mark. With
    *ret*, a stub to a return's name leaves it, and the stub's refs slot is
    under the description, which is under the name.
    """
    st = style
    step = st.types["xref"].size + st.text_gap
    stub = sym.earth if earth and sym.earth is not None else sym.ret if ret else None
    slot = next(found for found in sym.slots_for(stub) if found.name == "refs")
    # A box and a terminal print no description, so their references start at the slot.
    printed: dict[symbols.SlotName, int] = (
        {"description": above} if "description" in PRINTED[sym.names] else {}
    )
    top = sym.baseline(slot, printed, st)
    return [(slot.x, top + k * step) for k in range(n)]


# The slots that a part prints its texts in on a level sheet, by where its symbol prints its
# pins' names. A terminal prints only its marking. A box prints no description.
PRINTED: dict[symbols.Names, frozenset[symbols.SlotName]] = {
    "outside": frozenset({"tag", "pin", "description", "rail"}),
    "inside": frozenset({"tag", "pin"}),
    "marking": frozenset({"screw"}),
}

# The symbols that print a rating above their description, such as "5 A".
RATED = frozenset({"fuse", "breaker", "overload"})


class Under:
    """The rating and the description that each part of a built project prints under its symbol."""

    def __init__(self, built: BuiltProject, style: Style) -> None:
        self.style = style
        self.devices = {d.tag: d for d in built.devices}
        self.ratings = {(p.device, p.part): p.rating for p in built.protections}

    def texts(self, ref: BuiltPartRef, symbol: str) -> tuple[str, ...]:
        """Return the lines that the part *ref* prints under *symbol*: its rating, then its description.

        A box and a terminal print neither.
        """
        if "description" not in PRINTED[symbols.symbol(symbol, style=self.style).names]:
            return ()
        device = self.devices.get(ref.device)
        under = (self.rating(ref, symbol), device.description if device else None)
        return tuple(text for text in under if text)

    def rating(self, ref: BuiltPartRef, symbol: str) -> str | None:
        """Return the rating to print at a fuse, a breaker or an overload, such as "5 A".

        An overload prints the range that it can be set to, such as "2.5..4 A".
        """
        if symbol not in RATED or ref.part is None:
            return None
        amps = self.ratings.get((ref.device, ref.part))
        if amps is not None:
            return f"{amps:g} A"
        device = self.devices.get(ref.device)
        for value in device.values if device is not None else ():
            if ref.part not in value.parts:
                continue
            match value.quantity:
                case Amps(amps=float() | int() as stated) if value.kind == "rating":
                    return f"{stated:g} A"
                case AmpRange() as setting if value.kind == "setting":
                    return str(setting)
        return None


def pin_name(pin: str) -> str:
    """Return the pin's name without its device's tag, such as "95" for "OL1:95"."""
    return pin.split(":", 1)[1] if ":" in pin else pin


def evenly_spaced(ys: Sequence[float], style: Style = STYLE) -> bool:
    """Say whether the lines at *ys* are `line_gap` apart, as a symbol spaces its lines."""
    return all(math.isclose(b - a, style.line_gap) for a, b in itertools.pairwise(ys))


def part_id(ref: BuiltPartRef) -> str:
    """Return the name of the part that *ref* names, such as "OL1.trip", or "TB4[1]" on a strip."""
    if ref.part is None:
        return f'{ref.device}["{ref.screw}"]' if ref.screw is not None else ref.device
    if ref.part.startswith("["):
        return ref.device + ref.part
    return f"{ref.device}.{ref.part}"


def _head(style: Style) -> float:
    """Return how far above its first line a row prints: the top of the tallest symbol's tag.

    A terminal prints no tag, only its marking.
    """
    ascent = -fonts.text_box(0, 0, "", "tag", style=style).y
    drawn = [symbols.symbol(name, style=style) for name in sorted(symbols.NAMES)]
    return max(
        ascent - slot.y
        for sym in drawn
        if "tag" in PRINTED[sym.names]
        for slot in sym.slots
        if slot.name == "tag"
    )


def _aside_height(style: Style) -> float:
    """Return the least height of the outline of a block that is set aside: its note of two lines."""
    return 2 * style.row_clear + 2 * style.types["note"].size + style.text_gap


@dataclass(frozen=True)
class _Lines:
    """Where each track of a page goes, in whole grid units below the top rail of the page.

    `units` holds the units of each track, by its id, and `ys` the same
    places in points. `spans` has an entry for each block on the sheet's
    top level, in source order: the y of the highest and of the lowest
    thing that the block prints. `count` is the line that the lowest
    printed thing reaches, less the room under the page's last line. The
    page fits when `count` is no more than `page_lines()`.
    """

    units: tuple[int, ...]
    ys: list[float]
    spans: list[tuple[float, float]]
    count: int


def _lines(found: Rungs, style: Style, room: Mapping[int, float] | None = None) -> _Lines:
    """Return the line of each track of *found*, and the top and bottom of each block.

    Every track goes a whole number of grid units below `_rail_top()`. The
    units come from the sizes of the symbols and of the fonts, and no text
    is measured. A block that is set aside has a span too, for its outline.
    The outline is as tall as *room* says for the block's index, and at
    least as tall as its note. It stops at `_limit()`, above the title
    band, unless its note needs more room.

    The bands go down the sheet in the order that the walk made them. A
    block on the sheet's top level goes on the first line that is
    `block_gap` below what is placed, with room above for its rail names. A
    block inside a row or inside another block goes under the line above
    it, with that room below the line. Its rail names also clear the lowest
    thing placed, such as a pin name under the line, by `row_clear`, as a
    row's tag does. A band goes on the first line where what its row prints
    above the line, such as a tag, clears the lowest thing placed so far by
    `row_clear`. The first row of a block that starts from parts goes on
    the parts' lines. The outline of a block that is set aside goes
    `block_gap` below what is placed.
    """
    st = style
    pitch = st.pitch
    # The top rail is on the grid of the page, this many units below the page's top.
    first = round(_rail_top(st) / pitch.unit)
    units: list[int] = [0] * found.tracks
    ys: list[float] = [0.0] * found.tracks

    def at(n: int) -> float:
        """Return the y of line *n*. Each y is one product, so two equal lines have equal ys."""
        return (first + n) * pitch.unit

    def line(y: float) -> int:
        """Return the first line at or below *y*."""
        return math.ceil(round(y / pitch.unit, 9)) - first

    def put(track: int, n: int) -> None:
        units[track] = n
        ys[track] = at(n)

    # The first line that the next band can take.
    next_n = 0
    # The lowest y that anything placed so far reaches. A part reaches down to the room
    # for its rating and its description, whether it prints them or not.
    floor = 0.0
    # The lowest y that anything printed reaches.
    ink = 0.0
    head = _head(st)
    earthed = _earthed(found, st)
    rail = -fonts.text_box(0, 0, "", "rail", style=st).y + st.label_gap
    # The top track of each rail under an arrow. It prints references under its name. The room
    # does not depend on how many, because the pages are decided before the references are
    # counted.
    stacked = {
        found.nets[label.net].top
        for label in found.labels
        if label.kind == "rail" and label.net is not None and found.nets[label.net].arrow
    }
    asides = dict(found.asides)
    # Whether a row or a column of parts is placed yet.
    placed = False
    # The top of each block on the sheet's top level, and the bottom of each one that
    # another block follows.
    tops: list[float] = []
    bottoms: list[float] = []
    for kind, i in found.steps:
        match kind:
            case "band":
                band = found.bands[i]
                if band.kind == "aside":
                    if tops:
                        bottoms.append(floor)
                    n = max(next_n, line(floor + st.block_gap))
                    put(band.tracks[0], n)
                    top = ys[band.tracks[0]]
                    asked = room.get(asides[i], 0.0) if room is not None else 0.0
                    # An outline stops above the title band, even for a block taller than a sheet.
                    asked = min(asked, _limit(st) - top)
                    tops.append(top)
                    floor = top + max(asked, _aside_height(st))
                    ink = max(ink, floor)
                    next_n = line(floor)
                    continue
                if band.kind == "block":
                    above = rail + (2 * st.arrow if band.arrow else 0)
                    if band.tracks[0] in stacked:
                        # A rail under an arrow prints its name over a line of references.
                        above += _stack(st)
                    if band.bracket:
                        tag = -fonts.text_box(0, 0, "", "tag", style=st).y
                        above = tag + 2 * st.label_gap + 2 * st.arrow
                    if band.nested:
                        # The line of the row or the block that the block is in runs above its
                        # rails, with the texts that hang under that line.
                        over = at(next_n - pitch.pole)
                        under = floor + st.row_clear + above
                        next_n = max(next_n, line(over + st.label_gap + above), line(under))
                    else:
                        if tops:
                            bottoms.append(floor)
                        next_n = max(next_n, line(floor + st.block_gap + above))
                        tops.append(at(next_n) - above)
                    put(band.tracks[0], next_n)
                    next_n += pitch.rail_drop
                    continue
                if band.kind == "down":
                    # The arrows under the rails of a block that a page break splits. No tag
                    # stands over them (decisions #157). They stand below what the page prints.
                    # The layout leaves room under each part for a rating and a description,
                    # even when the part prints neither, and the arrows may stand in it,
                    # because no row follows them.
                    top = max(next_n, line(ink + st.row_clear))
                elif band.on is not None:
                    top = units[found.bands[band.on].tracks[0]]
                else:
                    top = max(next_n, line(floor + st.row_clear + head))
                    if not placed:
                        # Every page starts its first row on one line (decisions #157).
                        top = max(top, _first_row(st))
                placed = True
                for k, track in enumerate(band.tracks):
                    put(track, top + k * pitch.pole)
                next_n = units[band.tracks[-1]] + pitch.pole
                floor = max(floor, ys[band.tracks[-1]])
                ink = max(ink, ys[band.tracks[-1]])
            case "glyph":
                glyph = found.glyphs[i]
                stub = earthed[i].kind if i in earthed else None
                earth, ret = stub == "earth", stub == "return"
                floor = max(floor, _glyph_bottom(glyph, ys, st, earth, ret))
                ink = max(ink, _glyph_bottom(glyph, ys, st, earth, ret, printed=True))
            case "label":
                bottom = _label_bottom(found, found.labels[i], ys, st)
                floor = max(floor, bottom)
                ink = max(ink, bottom)
            case "net":
                net = found.nets[i]
                if net.top is not None and net.supply:
                    floor = max(floor, ys[net.top] + st.branch)
                    ink = max(ink, ys[net.top] + st.branch)
            case "run" | "piece":
                pass
    if tops:
        bottoms.append(floor)
    # A page's last line is less than a unit above `_limit()`. The lowest thing may reach
    # into that room, so the count leaves it out. Then the page fits when the count is no
    # more than `page_lines()`, and only then. The count reads what the page prints. The
    # room under a part for a rating or a description that the part does not print may
    # reach past the page's last line.
    spare = _limit(st) - at(page_lines(st))
    count = max(line(ink - spare), 0) if tops else 0
    return _Lines(tuple(units), ys, list(zip(tops, bottoms, strict=True)), count)


def _earthed(found: Rungs, style: Style) -> dict[int, Earth]:
    """Return the earth pins and the stubbed Return pins that the sheet draws, by the glyph that each leaves.

    A device's earth pins leave the first of its symbols on the sheet that
    has a place for an earth pin. A device with no such symbol on the sheet
    gets no earth mark there. Its Return pins that no part holds leave the
    first of its symbols with a place for pin "return", which no earth stub
    leaves (decisions #175).
    """
    drawn: dict[int, Earth] = {}
    devices: set[tuple[str, str]] = set()
    for earth in found.earths:
        if (earth.device, earth.kind) in devices:
            continue
        for glyph in found.glyphs:
            if glyph.kind != "part" or glyph.ref is None or glyph.ref.device != earth.device:
                continue
            if glyph.id in drawn:
                continue
            sym = symbols.symbol(glyph.symbol, len(glyph.tracks), style=style)
            if (sym.earth if earth.kind == "earth" else sym.ret) is not None:
                drawn[glyph.id] = earth
                devices.add((earth.device, earth.kind))
                break
    return drawn


def _earth_text(earth: Earth) -> str:
    """Return what an earth mark prints beside it.

    The mark names its rail only when the project has more than one earth
    rail, and it carries a wire number only when the file states one.
    """
    return " ".join(t for t in (earth.rail if earth.named else None, earth.number) if t)


def _earth_reach(built: BuiltProject, glyph: Glyph, earth: Earth, style: Style) -> float:
    """Return how far right of its first pin an earthed symbol's texts and its earth mark reach.

    The description stands beside the symbol. The earth mark's bar reaches
    right of the stub, and the text that the mark prints stands right of the
    bar. Under a stub to a return's name, the name and the description are
    centred under the stub.
    """
    assert glyph.ref is not None
    sym = symbols.symbol(glyph.symbol, len(glyph.tracks), glyph.ref.nc, style)
    device = next((d for d in built.devices if d.tag == earth.device), None)
    text = (device.description if device is not None else None) or ""
    if earth.kind == "return":
        assert sym.ret is not None and sym.ret.name is not None
        name = sym.ret.name.x + fonts.text_width(earth.rail, "rail", style) / 2
        return max(name, sym.ret.description.x + fonts.text_width(text, "description", style) / 2)
    pin = sym.pin("earth", 0)
    assert sym.earth is not None and pin is not None
    described = sym.earth.description.x + fonts.text_width(text, "description", style)
    mark = pin.x + style.earth_half
    name = _earth_text(earth)
    if name:
        mark += style.label_gap + fonts.text_width(name, "rail", style)
    return max(described, mark)


def _glyph_bottom(
    glyph: Glyph,
    ys: list[float],
    style: Style,
    earth: bool = False,
    ret: bool = False,
    *,
    printed: bool = False,
) -> float:
    """Return the lowest y that *glyph* and the texts that its symbol prints reach.

    An arrow and the terminal that ends a Return pin print nothing below
    their line. With *earth*, a stub to an earth mark leaves the symbol's
    bottom, and the description stands beside the symbol. With *ret*, a
    stub to the name of a return leaves it, and the description stands
    under the name (decisions #175).

    The result leaves room for a rating and a description under every
    symbol that can print them, so that the rows of a sheet stand evenly.
    With *printed*, it counts only the lines that the part prints
    (`Glyph.under`), and its references under those lines.
    """
    st = style
    y = ys[glyph.tracks[0]]
    if glyph.ref is None:
        return y
    sym = symbols.symbol(glyph.symbol, len(glyph.tracks), glyph.ref.nc, st)
    placed = symbols.place(sym, 0, y, st)
    bottom = placed.box.y + placed.box.h
    pin = placed.pin("earth", 0)
    if earth and pin is not None:
        # The mark's lowest bar, and the lower half of a text beside the mark.
        mark = pin.y + st.earth_stub + 2 * st.earth_step
        bottom = max(bottom, mark + st.types["rail"].size / 2)
    shown = PRINTED[placed.names]
    for slot in placed.slots_for(placed.ret if ret else None):
        if slot.name not in shown or (earth and slot.name == "description"):
            continue
        text = fonts.text_box(slot.x, slot.y, "", slot.font, slot.anchor, st)
        low = text.y + text.h
        if slot.name == "description":
            if printed and not glyph.under:
                continue
            # A rating prints above the description.
            more = glyph.under - 1 if printed else int(glyph.symbol in RATED)
            low += more * (st.types["description"].size + st.text_gap)
        bottom = max(bottom, low)
    above = glyph.under if printed else 2 if glyph.symbol in RATED else 1
    for x, y in ref_lines(placed, earth, above, glyph.refs, st, ret=ret):
        text = fonts.text_box(x, y, "", "xref", "middle", st)
        bottom = max(bottom, text.y + text.h)
    return bottom


def _label_bottom(found: Rungs, label: Label, ys: list[float], style: Style) -> float:
    """Return the lowest y that *label* reaches."""
    _, y, role, anchor = _label_at(found, label, ys, style)
    box = fonts.text_box(0, y, label.text, role, anchor, style)
    return box.y + box.h


def _label_at(
    found: Rungs, label: Label, ys: list[float], style: Style
) -> tuple[float, float, Font, Anchor]:
    """Return how far right of its anchor *label* starts, its baseline, its role and its anchor.

    The first value is an offset from the x of what the label names: the
    lane of a rail, the anchor of a name, the glyph beside it, or the
    right rail for a comment.
    """
    st = style
    match label.kind:
        case "rail":
            assert label.net is not None
            net = found.nets[label.net]
            assert net.top is not None
            y = ys[net.top] - st.label_gap
            if net.arrow:
                # The name stands over the line of references above the arrow (decisions #157).
                y -= 2 * st.arrow + _stack(st)
            return 0.0, y, "rail", "middle"
        case "name":
            assert label.track is not None
            return st.text_gap, ys[label.track] - st.label_gap, "number", "start"
        case "beside":
            assert label.glyph is not None
            glyph = found.glyphs[label.glyph]
            y = ys[glyph.tracks[0]] + st.types["rail"].size / 3
            if glyph.kind == "arrow":
                return 2 * st.arrow + st.label_gap, y, "rail", "start"
            if glyph.bare:
                # The stub of a block's Return pin ends at the name (decisions #158).
                return st.text_gap, y, "rail", "start"
            w = symbols.symbol("terminal", style=st).width
            return w + st.text_gap, y, "rail", "start"
        case "comment":
            assert label.track is not None
            y = ys[label.track] + st.types["note"].size / 3
            return st.comment_inset, y, "note", "start"
        case "bracket" if label.nets:
            # The name is centred over a bar above the arrows onto its rails.
            top = found.nets[label.nets[0]].top
            assert top is not None
            return 0.0, ys[top] - 2 * st.arrow - 2 * st.label_gap, "tag", "middle"
        case "bracket":
            # The name is right of a bracket, right of the arrows of its lines.
            tracks = [found.glyphs[g].tracks[0] for g in label.glyphs]
            y = (ys[tracks[0]] + ys[tracks[-1]]) / 2 + st.types["tag"].size / 3
            return 2 * st.arrow + 3 * st.label_gap, y, "tag", "start"
        case "down":
            # The references stand centred under the arrow, `label_gap` below its tip, as the
            # references at the arrow where the rail starts again stand above it (decisions #157).
            assert label.net is not None
            down = found.nets[label.net].down
            assert down is not None
            ascent = -fonts.text_box(0, 0, "", "xref", style=st).y
            return 0.0, ys[down] + 2 * st.arrow + st.label_gap + ascent, "xref", "middle"
    assert_never(label.kind)


def _rail_top(style: Style) -> float:
    """Return the y where the rails of a page's first block start (decisions #157).

    Over the rails stands the tallest head that a block can print: a rail's
    name over a line of references and an arrow, or the tag of a bracket
    over an arrow. Its top stands at least `head_margin` below the inner
    frame, and the rails start on the first grid line that leaves that room.
    """
    st = style
    name = -fonts.text_box(0, 0, "", "rail", style=st).y + st.label_gap
    tag = -fonts.text_box(0, 0, "", "tag", style=st).y + 2 * st.label_gap
    tallest = max(name + _stack(st), tag) + 2 * st.arrow
    return _grid(st.margin + st.zone_band + st.head_margin + tallest, st)


def page_lines(style: Style = STYLE) -> int:
    """Return how many lines a page has, from the top of its first rails down to `_limit()`."""
    return math.floor(round((_limit(style) - _rail_top(style)) / style.grid, 9))


def line_span(style: Style = STYLE) -> tuple[int, int]:
    """Return the numbers of the first and the last line of a page that the border numbers (`xref.line`).

    They run from the top of the page's first rails down to `_limit()`.
    """
    first = xref.line(_rail_top(style), style)
    return first, first + page_lines(style)


def _first_row(style: Style) -> int:
    """Return the line of the first row of a page, in units below the top rail (decisions #157).

    The first row goes on the first line that clears the tallest thing
    that can stand between it and the rails' top: the branch of a supply's
    output, then `row_clear`, then the tallest tag of a symbol. A row that
    needs more room goes lower.
    """
    pitch = style.pitch
    return pitch.branch + pitch.row_gap + math.ceil(round(_head(style) / pitch.unit, 9))


def _left_rail(style: Style) -> float:
    """Return the x of the left rail: the first grid line that leaves `rail_inset` from the inner frame."""
    return _grid(style.margin + style.zone_band + style.rail_inset, style)


def _stack(style: Style) -> float:
    """Return how far the name of a rail under an arrow stands above the references under it."""
    return style.types["xref"].size + style.text_gap


def _grid(x: float, style: Style) -> float:
    """Return *x* moved onto the next line of the grid, or *x* when it is on one."""
    return math.ceil(round(x / style.grid, 9)) * style.grid


class _Xs:
    """The x of each glyph, lane and name of one sheet's rung tree, from a constraint graph.

    Each column, each channel, each rail, each name and each wire number
    has a variable in a `Graph`. Each rule of the layout is a constraint between them, so the
    order in which the rules are stated does not matter. `x`, `glyph` and
    `net` return the solved values.

    These are the rules, each stated once:

    - `_lead`: the room that a lead leaves for its texts.
    - `_channel`: where the lanes of a split or of a row's drops start.
    - `_join`: where the lanes of a join start.
    - `_rails`: where the rails of a block and the parts that start it stand.
    - `_name`: where a line starts at a name.
    - `_ends`: where the end columns and the right rails stand.
    - `_place`: which lane of a channel each line takes.
    - `_align`: which first symbols of rows stand in one column.
    - `_numbers`: where each wire number stands, and which stand in one column.
    """

    def __init__(
        self,
        built: BuiltProject,
        found: Rungs,
        ys: list[float],
        style: Style,
        wide: float = 0.0,
        last: float | None = None,
    ) -> None:
        st = style
        # The last x where a right rail stands when every row fits the sheet.
        self.last = _last_return(st) if last is None else last
        # The width of the widest cross-reference (`ferrule.xref`).
        self.wide = wide
        self.built = built
        self.found = found
        self.ys = ys
        self.st = st
        self.names: dict[str, str | None] = {p.id: p.name for p in built.points}
        # The point whose name each wire carries as its number.
        self.wire_point = {w.id: w.point for w in built.wires}
        # The run into each line of each glyph, and the runs into each net.
        self.into: dict[tuple[int, int], Run] = {}
        self.into_net: dict[int, list[Run]] = {}
        for run in found.runs:
            match run.end:
                case PinOf():
                    self.into[(run.end.glyph, run.end.line)] = run
                case LaneOf():
                    self.into_net.setdefault(run.end.net, []).append(run)
        # The runs from each glyph's Return pins.
        self.out_of: dict[int, list[Run]] = {}
        for run in found.runs:
            if isinstance(run.start, PinOf):
                self.out_of.setdefault(run.start.glyph, []).append(run)
        rails_of = {s.glyph for c in found.channels for s in c.slots if isinstance(s, PinOf)}
        # The drops channel after each part that starts a block, where its lines drop.
        self.drops_of = {
            a.glyph: c.id
            for c in found.channels
            if c.kind == "drops"
            for a in c.after
            if isinstance(a, PinOf) and a.glyph in rails_of
        }
        self.earthed = _earthed(found, style)
        self.named = {(lb.at, lb.track): lb for lb in found.labels if lb.kind == "name"}
        self.named_at = {lb.at: lb for lb in found.labels if lb.kind == "name"}
        # Half the width of the widest text centred on each rail: its name, the references
        # under the name of a rail under an arrow, and the references under an arrow down at
        # its foot (decisions #157).
        self.rail_half: dict[int, float] = {}
        for lb in found.labels:
            if lb.kind not in ("rail", "down") or lb.net is None:
                continue
            refs = xref.room(lb.refs, self.wide, self.st)
            text = fonts.text_width(lb.text, "rail", self.st) if lb.text else 0.0
            if lb.zone:
                # The zone of a supply's output stands after the name, on its line.
                text += fonts.text_width(" ", "rail", self.st) + xref.room(1, self.wide, self.st)
            half = max(text, refs) / 2
            self.rail_half[lb.net] = max(self.rail_half.get(lb.net, 0.0), half)
        # Half the width of the tag of a bracket over rails, by the first of its rails. The
        # tag is centred over the rails, so it reaches left of the first rail by less.
        self.bracket_half: dict[int, float] = {
            lb.nets[0]: fonts.text_width(lb.text, "tag", self.st) / 2
            for lb in found.labels
            if lb.kind == "bracket" and lb.nets
        }
        # The x that a text centred on a rail, or on a part that starts a block, must stay
        # right of. It is the right edge of the column where the us preset prints line
        # numbers, plus a label's gap. Every style keeps this room, so that no place depends
        # on the border (decisions #180).
        self.clear = style.margin + 2 * style.zone_band + style.label_gap
        # The lanes of drops that a row's line passes, where the later rows drop, by the
        # anchor and the track that the line leaves from.
        self.passes: dict[tuple[RungAnchor, int], list[int]] = {}
        for net in found.nets:
            channel = found.channels[net.channel]
            if channel.kind != "drops":
                continue
            for tap in net.taps:
                if tap.after is not None:
                    self.passes.setdefault((tap.after, tap.track), []).append(net.id)
        # A line of a row that brings fewer lines than its block reaches the drop from a
        # rail. The first body item starts from the same rail on the same track, so it
        # stands right of the drop too.
        for run in found.runs:
            if run.open or not isinstance(run.end, LaneOf):
                continue
            if found.channels[found.nets[run.end.net].channel].kind == "drops":
                passed = self.passes.setdefault((run.start, run.track), [])
                if run.end.net not in passed:
                    passed.append(run.end.net)
        # The lanes of drops that each anchor's lines reach or pass.
        self.reached: dict[RungAnchor, set[int]] = {}
        for run in found.runs:
            if run.open:
                continue
            reached = set(self.passes.get((run.start, run.track), ()))
            if (
                isinstance(run.end, LaneOf)
                and found.channels[found.nets[run.end.net].channel].kind == "drops"
            ):
                reached.add(run.end.net)
            if reached:
                self.reached.setdefault(run.start, set()).update(reached)
        self.lane = self._return_lanes()
        self.lanes = self._lane_counts()
        # The first line and the number of lines of each part that starts a block, by the
        # drops channel where the part's lines drop.
        self.part_lanes: dict[int, list[tuple[int, int]]] = {}
        for glyph_id, drops in self.drops_of.items():
            glyph = found.glyphs[glyph_id]
            self.part_lanes.setdefault(drops, []).append((self._line_of(glyph), len(glyph.tracks)))

        # One variable for each x that the sheet has to find.
        g = self.graph = Graph()
        grid = st.grid
        self.left_rail = g.var("the left rail", grid)
        g.at_least(self.left_rail, _left_rail(st), "the sheet's frame")
        self.ret = g.var("the right rail")
        self.column = [
            g.var(f"{c.kind} column {c.id}", None if c.kind == "sources" else grid)
            for c in found.columns
        ]
        # A channel of rails has a variable only inside another block, where its rails
        # start right of the lines that the block starts from.
        self.channel = [
            g.var(f"{c.kind} channel {c.id}", grid)
            if c.kind != "returns" and (c.kind != "rails" or c.after)
            else None
            for c in found.channels
        ]
        self.rail = {
            n: g.var(f"rail {n}") for c in found.channels if c.kind == "rails" for n in c.nets
        }
        self.name = [g.var(f"name {n.id}", grid) for n in found.names]
        # The variable where the row of each end column ends, by the column.
        self.row: dict[int, int] = {}
        # The width of each end column, and the variable where its row ends without the
        # room for the wire numbers of the lines beside it.
        self.end_rows: dict[int, tuple[float, int]] = {}
        # The room between the middle of an end column and the right rail (`_ends`).
        self.end_gap = 0.0
        # The variable of the wire number over each run that carries one, by the run.
        self.number: dict[int, int] = {}

        for column in found.columns:
            self._column(column)
        for channel in found.channels:
            match channel.kind:
                case "drops" | "split":
                    self._channel(channel)
                case "join":
                    self._join(channel)
                case "rails":
                    self._rails(channel)
                case "returns":
                    pass
        for name in found.names:
            self._name(name)
        self._ends()
        self._align()
        self._numbers()
        self.values = g.solve()
        self.ret_x = self.values[self.ret]

    # ── The solved places ─────────────────────────────────────────────

    def x(self, anchor: RungAnchor) -> float:
        """Return the x of *anchor*, with the exact place of its grid line when it is on one."""
        var, offset = self._term(anchor)
        return self.st.on_grid(self.values[var] + offset)

    def net(self, net: int) -> float:
        """Return the x of the lane of *net*."""
        return self.x(LaneOf(net))

    def glyph(self, glyph: int) -> float:
        """Return the x of the left side of *glyph*."""
        return self.x(PinOf(glyph, "in", 0))

    def width(self, glyph: int) -> float:
        found = self.found.glyphs[glyph]
        st = self.st
        if found.kind == "arrow":
            return st.sizes.width
        nc = found.ref.nc if found.ref is not None else False
        return symbols.symbol(found.symbol, len(found.tracks), nc, st).width

    def tag_half(self, glyph: Glyph) -> float:
        """Return half the width of the widest tag that *glyph* can print over its symbol.

        A part prints its device's tag, or the tag and its one pin name, such
        as "R3:2", when it is drawn as a box. The width counts the longer form.
        """
        if glyph.ref is None:
            return 0.0
        ref = glyph.ref
        tags = [
            ref.device,
            *(f"{ref.device}:{pin_name(at.pin)}" for line in ref.pins for at in line),
        ]
        return max(fonts.text_width(tag, "tag", self.st) for tag in tags) / 2

    def refs_width(self, n: int) -> float:
        """Return how far right of a name the *n* references after it reach, or 0 for none."""
        if n <= 0:
            return 0.0
        return self.st.label_gap + xref.room(n, self.wide, self.st)

    # ── Variables ─────────────────────────────────────────────────────

    def _term(self, anchor: RungAnchor) -> _Term:
        """Return the variable that places *anchor*, and how far right of it the anchor is."""
        gap = self.st.line_gap
        match anchor:
            case PinOf():
                glyph = self.found.glyphs[anchor.glyph]
                column = self.found.columns[glyph.column]
                # Every part that starts a block ends at the x of its column.
                offset = -self.width(glyph.id) if column.kind == "sources" else 0.0
                if anchor.side == "out":
                    offset += self.width(glyph.id)
                return self.column[column.id], offset
            case LaneOf():
                net = self.found.nets[anchor.net]
                channel = self.found.channels[net.channel]
                if channel.kind == "rails":
                    return self.rail[net.id], 0.0
                if channel.kind == "returns":
                    return self.ret, -self.lane[net.id] * gap
                return self._lane(channel.id, net.lane)
            case Spot():
                if anchor.channel is None:
                    return self.left_rail, anchor.lane * gap
                return self._lane(anchor.channel, anchor.lane)
            case NameOf():
                return self.name[anchor.name], 0.0
        assert_never(anchor)

    def _lane(self, channel: int, lane: int) -> _Term:
        var = self.channel[channel]
        assert var is not None, channel
        return var, self._place(channel, lane) * self.st.line_gap

    def _place(self, channel: int, lane: int) -> int:
        """Return how many lanes right of the first lane of *channel* the lane of line *lane* is.

        Line 0 takes the rightmost lane where the lines of a row leave to the
        rows below: at the drops of a row and at the split of an `Or`. The
        upright line of each line then stands left of the upright lines of
        the lines above it, and the last row below crosses none of them.
        Rails keep line 0 on the left, so that `power(L1, L2, L3)` reads L1,
        L2, L3 (decisions #147). So does a join, because its lines come up
        from the rows below. The parts that start a block each drop their
        own lines, so the order turns round within each part.
        """
        if self.found.channels[channel].kind in ("join", "rails"):
            return lane
        for first, lines in self.part_lanes.get(channel, ()):
            if first <= lane < first + lines:
                return 2 * first + lines - 1 - lane
        return self.lanes[channel] - 1 - lane

    def _lane_counts(self) -> list[int]:
        """Return the number of lanes of each channel, by the channel."""
        counts: list[int] = []
        for channel in self.found.channels:
            used = [self.found.nets[n].lane for n in channel.nets]
            if channel.kind == "split":
                used.append(len(channel.after) - 1)
            for slot in channel.slots:
                if isinstance(slot, PinOf):
                    glyph = self.found.glyphs[slot.glyph]
                    used.append(self._line_of(glyph) + len(glyph.tracks) - 1)
            counts.append(max(used, default=0) + 1)
        return counts

    def _after(self, var: int, term: _Term, gap: float, reason: str) -> None:
        """Constrain *var* to be at least *gap* right of *term*."""
        self.graph.after(var, term[0], term[1] + gap, reason)

    def _need(
        self, var: int, terms: Sequence[_Term], rule: Callable[[list[float]], float], reason: str
    ) -> None:
        """Constrain *var* to be at least what *rule* returns for the xs of *terms*."""
        offsets = [offset for _, offset in terms]

        def shifted(*values: float) -> float:
            return rule([v + o for v, o in zip(values, offsets, strict=True)])

        self.graph.rule(var, [v for v, _ in terms], shifted, reason)

    # ── Columns ───────────────────────────────────────────────────────

    def _column(self, column: Column) -> None:
        st = self.st
        glyphs = [self.found.glyphs[g] for g in column.glyphs]
        var = self.column[column.id]
        match column.kind:
            case "sources" | "end":
                # `_rails` places the parts that start a block, and `_ends` the end columns.
                pass
            case "lead" | "group":
                runs, pins = self._into(glyphs)
                symbol = "terminal" if column.kind == "group" else glyphs[0].symbol
                self._lead(var, runs, pins, symbol, "a lead's length past the line before it")
            case "switch":
                (glyph,) = glyphs
                run = self.into[(glyph.id, 0)]
                gap = self.switch_lead(run, glyph)
                self._after(var, self._term(run.start), gap, "a lead past the pin before it")
            case "return":
                (glyph,) = glyphs
                run = self.into[(glyph.id, 0)]
                self._after(var, self._term(run.start), st.lead / 2, "half a lead past its pin")

    def _ends(self) -> None:
        """Place the end columns and the right rails.

        Each end column stands a lead's length past its row, or further right
        where the sheet's end x is. Each is centred on that x, unless its row
        is too long. The column is on the grid, so it stands on the last grid
        line that is not right of that place. The right rail stands on the
        grid at the first zone line that leaves the end columns and the texts
        right of them their room (`_return_x`). Nothing moves a row that is too long for the sheet
        to another sheet. The right rail then stands past the frame, right of
        every end column and of the texts right of it, so that the line from
        a Return pin to the rail still runs to the right and the rail crosses
        no row. It stands as far past a Return pin as any upright line does
        (`_beside`), clear of the pin's name.
        """
        st = self.st
        g = self.graph
        natural: list[_Term] = []
        past: list[_Term] = []
        beyond = 0.0
        placed: list[tuple[int, float, int]] = []
        for column in self.found.columns:
            if column.kind != "end":
                continue
            glyphs = [self.found.glyphs[i] for i in column.glyphs]
            runs, pins = self._into(glyphs)
            first = glyphs[0]
            if first.kind == "arrow":
                w = st.sizes.width
                symbol = None
                pins = [None] * len(pins)
            elif first.kind != "part":
                w = symbols.symbol("terminal", len(runs), style=st).width
                symbol = "terminal"
            else:
                nc = first.ref is not None and first.ref.nc
                w = symbols.symbol(first.symbol, len(runs), nc, st).width
                symbol = first.symbol
            # Where the row ends with the room for its own wire numbers. `_numbers` moves
            # `row` further right for the numbers of the lines beside it.
            alone = g.var(f"the row of end column {column.id} alone", st.grid)
            self._lead(alone, runs, pins, symbol, "a lead's length past the line before it")
            row = self.row[column.id] = g.var(f"the row of end column {column.id}", st.grid)
            g.after(row, alone, 0.0, "a lead's length past the line before it")
            self.end_rows[column.id] = (w, alone)
            natural.append((row, w / 2))
            leaving = [
                run
                for glyph in glyphs
                for run in self.out_of.get(glyph.id, [])
                if self._returns(run)
            ]
            own = self._beyond(glyphs, w)
            # The rail stands right of the column and of the texts right of it.
            reach = w / 2 + max(w / 2, own) + st.line_clear
            if leaving:
                # The rail is an upright line right of the pins that these lines leave.
                reach = max(reach, w + max(self.drop_gap(run.start) for run in leaving))
            past.append((row, reach))
            placed.append((column.id, w, row))
            g.after(self.column[column.id], row, 0.0, "its row is too long for the end x")
            beyond = max(beyond, own)
        # Each right rail past the first stands a line's gap left of the one before.
        lanes = max(self.lane.values(), default=0) + 1
        end_gap = max(st.end_inset, beyond + st.line_clear) + (lanes - 1) * st.line_gap
        self._need(
            self.ret,
            natural,
            lambda xs: _return_x(max(xs, default=0.0), end_gap, st, self.last),
            "the first zone line right of the widest row",
        )
        inner = (lanes - 1) * st.line_gap
        self._need(
            self.ret,
            past,
            lambda xs: _grid(max(xs, default=0.0) + inner, st),
            "right of each end column and its texts, when a row is too long for the sheet",
        )
        self.end_gap = end_gap
        for column, w, row in placed:
            # The column hangs from the end x, so its snap moves it left, away from the
            # rail. The room of `end_gap` between the column and the rail then holds.
            g.at_most(
                self.column[column],
                [self.ret, row],
                lambda ret, row, w=w: max(ret - end_gap - w / 2, row),
                "centred on the end x, or where its row ends when the row is too long",
            )

    def _returns(self, run: Run) -> bool:
        """Say whether *run* ends on a right rail."""
        if not isinstance(run.end, LaneOf):
            return False
        return self.found.channels[self.found.nets[run.end.net].channel].kind == "returns"

    def _beyond(self, glyphs: list[Glyph], w: float) -> float:
        """Return how far right of the middle of an end column the texts right of it reach.

        The references after the name at an arrow, and the lines of
        references under a part, count as texts (decisions #155).
        """
        st = self.st
        first = glyphs[0]
        beyond = 0.0
        if first.kind == "arrow":
            for glyph in glyphs:
                for label in self.found.labels:
                    refs = self.refs_width(label.refs)
                    if label.kind == "beside" and label.glyph == glyph.id:
                        box = fonts.text_box(0, 0, label.text, "rail", style=st)
                        beyond = max(beyond, 2 * st.arrow + st.label_gap + box.w + refs - w / 2)
                    if label.kind == "bracket" and glyph.id in label.glyphs:
                        box = fonts.text_box(0, 0, label.text, "tag", style=st)
                        reach = 2 * st.arrow + 3 * st.label_gap + box.w + refs
                        beyond = max(beyond, reach - w / 2)
            return beyond
        if first.kind != "part":
            return beyond
        full = self.width(first.id)
        right = full
        for glyph in glyphs:
            if glyph.refs:
                # The lines stand in the middle of the symbol.
                right = max(right, (full + xref.line_width(self.wide, st)) / 2)
        # The contacts of an odd return stand right of the load (decisions #166).
        reach, last = self._switched(first)
        right = max(right, reach)
        for glyph, x in ((first, full), (last, reach)):
            for run in self.out_of.get(glyph.id, []):
                if self._returns(run) and glyph is last is not first:
                    # The line from the last contact drops to the right rail past its pin.
                    right = max(right, x + self.drop_gap(run.start))
                if not isinstance(run.end, PinOf):
                    continue
                end = self.found.glyphs[run.end.glyph]
                if end.kind != "end":
                    continue
                # The terminal that ends a Return pin stands half a lead past the pin.
                at = _grid(x + st.lead / 2, st)
                for label in self.found.labels:
                    if label.kind == "beside" and label.glyph == end.id:
                        box = fonts.text_box(0, 0, label.text, "rail", style=st)
                        term = symbols.symbol("terminal", style=st).width
                        right = max(right, at + term + st.text_gap + box.w)
        for glyph in glyphs:
            if glyph.id in self.earthed:
                # The description stands right of the symbol. The earth mark's bar, and the
                # text that the mark prints, stand right of the stub.
                right = max(right, _earth_reach(self.built, glyph, self.earthed[glyph.id], st))
        return max(beyond, right - full / 2)

    def switch_lead(self, run: Run, glyph: Glyph) -> float:
        """Return the length of the lead into a contact of an odd return (decisions #166).

        It is a lead, or longer when the wire number and the pin names
        beside it need the room, by the rule of `_lead`. The length does not
        depend on any x, so the right rail can stand past the contacts.
        """
        st = self.st
        pin = _first(glyph, 0)
        name = self.names.get(pin.point if pin is not None and pin.point else run.point or "")
        number = fonts.text_width(name, "number", st) if name and run.number else 0.0
        near = max(_near(glyph.symbol, pin, st), self.name_width(run.start, run.track))
        return max(st.lead, number + 2 * near + 4 * st.text_gap)

    def _switched(self, glyph: Glyph) -> tuple[float, Glyph]:
        """Return how far right of *glyph*'s x the contacts of an odd return after it reach, and the last.

        Each contact stands on the grid, a `switch_lead()` past the pin
        before it. *glyph* itself is the last when no contact follows it.
        """
        st = self.st
        right = self.width(glyph.id)
        while True:
            run = next(
                (
                    r
                    for r in self.out_of.get(glyph.id, [])
                    if isinstance(r.end, PinOf)
                    and self.found.columns[self.found.glyphs[r.end.glyph].column].kind == "switch"
                ),
                None,
            )
            if run is None:
                return right, glyph
            assert isinstance(run.end, PinOf)
            glyph = self.found.glyphs[run.end.glyph]
            right = _grid(right + self.switch_lead(run, glyph), st) + self.width(glyph.id)

    def _into(self, glyphs: list[Glyph]) -> tuple[list[Run], list[BuiltPinAt | None]]:
        """Return the runs into each line of *glyphs*, and the first pin of each of those lines."""
        runs: list[Run] = []
        pins: list[BuiltPinAt | None] = []
        for g in glyphs:
            for line in range(len(g.tracks)):
                run = self.into.get((g.id, line))
                if run is None:
                    continue
                runs.append(run)
                pins.append(_first(g, line))
        return runs, pins

    def _lead(
        self,
        var: int,
        runs: list[Run],
        pins: list[BuiltPinAt | None],
        symbol: str | None,
        reason: str,
        least: float | None = None,
    ) -> None:
        """Constrain *var*, where the next symbol or join starts, to a lead's length past *runs*.

        This is the one rule for the room that a lead leaves for its texts.
        The lead is at least *least* long, or `lead`. It is long enough for
        each line's wire number between the texts that the symbols at its two
        ends print beside it: a pin's name below the line, or a terminal's
        marking above it. A line that starts left of the others hops over
        their rails, so the room starts past the last hop. That holds for a
        rail that none of *runs* starts from too, when a row brings fewer
        lines than its block. A line that passes the lanes where later rows
        drop has its room past those lanes.
        """
        st = self.st
        if not runs:
            self.graph.after(var, self.left_rail, 0.0, reason)
            return
        terms: list[_Term] = []
        sizes: list[int] = []
        rooms: list[float | None] = []
        for run, pin in zip(runs, pins, strict=True):
            passed = self.passes.get((run.start, run.track), ())
            group = [self._term(run.start), *(self._term(LaneOf(n)) for n in passed)]
            terms += group
            sizes.append(len(group))
            if run.open:
                rooms.append(None)
                continue
            name = self.names.get(pin.point if pin is not None and pin.point else run.point or "")
            number = fonts.text_width(name, "number", st) if name else 0
            near = _near(symbol, pin, st)
            rooms.append(
                number + 2 * max(near, self.name_width(run.start, run.track)) + 4 * st.text_gap
            )
        for rail in self._crossed(runs):
            terms.append(self._term(rail))
            sizes.append(1)
            rooms.append(None)
        base = st.lead if least is None else least
        # The room past a hop, so that the number keeps one grid unit from the hop.
        hop = max(st.hop, st.grid - 2 * st.text_gap)

        def rule(xs: list[float]) -> float:
            starts: list[float] = []
            k = 0
            for size in sizes:
                starts.append(max(xs[k : k + size]))
                k += size
            left = max(starts)
            need = base + (hop if any(x < left for x in starts) else 0)
            for room, x in zip(rooms, starts, strict=True):
                if room is not None:
                    need = max(need, room + (hop if x < left else 0))
            return left + need

        self._need(var, terms, rule, reason)

    def _crossed(self, runs: list[Run]) -> list[LaneOf]:
        """Return the rails that *runs* hop over and that none of them starts from.

        A run from a rail crosses each rail of its block that stands right
        of its own and goes on below the run's track.
        """
        nets, channels = self.found.nets, self.found.channels
        starts = {run.start for run in runs}
        found: list[LaneOf] = []
        for run in runs:
            if not isinstance(run.start, LaneOf):
                continue
            own = nets[run.start.net]
            channel = channels[own.channel]
            if channel.kind != "rails":
                continue
            for slot in channel.slots:
                if not isinstance(slot, LaneOf) or slot in starts or slot in found:
                    continue
                other = nets[slot.net]
                below = any(piece.bottom > run.track for piece in other.pieces)
                if other.lane > own.lane and below:
                    found.append(slot)
        return found

    def name_width(self, anchor: RungAnchor, track: int) -> float:
        """Return how far the text printed just right of *anchor* on *track* reaches over the lead."""
        label = self.named.get((anchor, track))
        if label is not None:
            return fonts.text_box(0, 0, label.text, "number", style=self.st).w
        if not isinstance(anchor, PinOf) or anchor.side != "out":
            return 0.0
        glyph = self.found.glyphs[anchor.glyph]
        if glyph.ref is None:
            return 0.0
        pins = glyph.ref.pins[anchor.line] if anchor.line < len(glyph.ref.pins) else ()
        if glyph.symbol == "terminal":
            return _near("terminal", _first(glyph, anchor.line), self.st)
        if _shows_last(glyph.symbol, pins, self.st):
            return fonts.text_width(pin_name(pins[-1].pin), "pin", self.st)
        return 0.0

    def drop_gap(self, anchor: RungAnchor) -> float:
        """Return how far right of *anchor* a line may drop from it.

        A line drops a short way past a part, and past its pin's name. It
        drops a short way past a terminal too. The dot of the drop then
        never sits on the terminal's pin, where it would cover the pin
        (decisions #146). The drop also passes the markings of the other
        terminals in the terminal's column, which it runs beside. A line
        drops past the name of a rail or a point that starts at the anchor.
        """
        return _beside(self._reach(anchor), self.st)

    def _reach(self, anchor: RungAnchor) -> float:
        """Return how far right of *anchor* the texts reach that a line down from it runs beside."""
        st = self.st
        label = self.named_at.get(anchor)
        if label is not None:
            return st.text_gap + fonts.text_box(0, 0, label.text, "number", style=st).w
        if not isinstance(anchor, PinOf) or anchor.side != "out":
            return 0.0
        glyph = self.found.glyphs[anchor.glyph]
        if glyph.ref is None:
            return 0.0
        pins = glyph.ref.pins[anchor.line] if anchor.line < len(glyph.ref.pins) else ()
        if glyph.symbol == "terminal":
            return self._markings(glyph.column, glyph.id)
        if self.found.columns[glyph.column].kind == "sources":
            near = _near(glyph.symbol, pins[-1] if pins else None, st)
            return st.pin_gap + near if near else 0.0
        if _shows_last(glyph.symbol, pins, st):
            return st.pin_gap + fonts.text_width(pin_name(pins[-1].pin), "pin", st)
        return 0.0

    def _markings(self, column: int, but: int | None = None) -> float:
        """Return how far the markings of the terminals in *column* reach past the terminals.

        A marking is centred over its terminal, so it reaches as far on
        each side. *but* is the id of a glyph to leave out.
        """
        return max(
            (
                _near("terminal", _first(glyph, line), self.st)
                for glyph in map(self.found.glyphs.__getitem__, self.found.columns[column].glyphs)
                if glyph.symbol == "terminal" and glyph.id != but
                for line in range(len(glyph.tracks))
            ),
            default=0.0,
        )

    # ── Channels ──────────────────────────────────────────────────────

    def _passed(self, channel: Channel, anchor: RungAnchor) -> list[_Term]:
        """Return the lanes of drops, in other channels, that the lines from *anchor* reach or pass.

        A channel stands right of them. Two channels of drops can stand
        after one anchor, when a row and a row inside it end at one place.
        The walk makes the channel of the row inside first. It stands right
        of the other, and so does everything in that row, so that the drops
        of the outer row pass left of it all.
        """
        found: list[_Term] = []
        for n in sorted(self.reached.get(anchor, ())):
            other = self.found.nets[n].channel
            if other == channel.id or (channel.kind == "drops" and other < channel.id):
                continue
            found.append(self._term(LaneOf(n)))
        return found

    def _channel(self, channel: Channel) -> None:
        """Place lane 0 of a "drops" or a "split" channel.

        This is the one rule for where such a channel starts. Each anchor
        that the channel stands right of has a line that leaves it to the
        right. The lane stands past the rightmost place where that line is:
        the anchor itself, or the last lane of drops that the line reaches or
        passes. Past an anchor, the lane leaves the room that `drop_gap`
        gives. Past a lane of drops, it leaves `branch`.
        """
        st = self.st
        var = self.channel[channel.id]
        assert var is not None
        several = len(channel.after) > 1
        for anchor in channel.after:
            gap = self.drop_gap(anchor)
            if several:
                # The lanes of several lines stand apart, so the drop of the first
                # line does not meet the line below it at its anchor.
                gap = max(gap, st.branch)
            self._after(var, self._term(anchor), gap, "past the end that its lines leave")
            for term in self._passed(channel, anchor):
                self._after(var, term, st.branch, "past the drops that its lines pass")

    def _join(self, channel: Channel) -> None:
        """Place lane 0 of a "join" channel.

        The join leaves room for the wire numbers of the branches that reach
        it (`_lead`). It stands half a lead right of the end of every branch,
        so that the join and the line that leaves it are clear of a branch
        that the build keeps apart from it.
        """
        st = self.st
        var = self.channel[channel.id]
        assert var is not None
        runs = [r for net in channel.nets for r in self.into_net.get(net, [])]
        if runs:
            reason = "room for the wire numbers of its branches"
            self._lead(var, runs, [None] * len(runs), None, reason, st.lead / 2)
        for anchor in channel.after:
            self._after(var, self._term(anchor), st.lead / 2, "right of the end of every branch")

    def _rails(self, channel: Channel) -> None:
        """Place the rails of a block, and the parts that it starts from.

        Rails are a line's gap apart, or further apart when their labels need
        it. The rail of line 0 is the leftmost. A block inside
        another starts a lead's length right of the lines that it starts
        from. Parts that start the block, such as terminals, end at one x,
        each on the block's lines from its own place among the sources. They
        stand right of a rail before them by a line's gap, and by more when
        the marking of a terminal would reach the rail. A
        rail right of such a part stands clear of the lanes where the part's
        lines drop.
        """
        st = self.st
        gap = st.line_gap
        base: _Term = (self.left_rail, 0.0)
        var = self.channel[channel.id]
        if var is not None:
            base = (var, 0.0)
            for anchor in channel.after:
                reason = "a lead's length past the lines that the block starts from"
                self._after(var, self._term(anchor), st.lead, reason)
                for term in self._passed(channel, anchor):
                    self._after(var, term, st.lead, reason)
        # What the next rail or part stands a line's gap right of.
        before: list[_Term] = []
        # The last rail with a label, and half the width of the widest text centred on it.
        edge: tuple[_Term, float] | None = None
        column: int | None = None
        for slot in channel.slots:
            if isinstance(slot, PinOf):
                glyph = self.found.glyphs[slot.glyph]
                if column is None:
                    column = self.column[glyph.column]
                    places = self._place(channel.id, self._line_of(glyph))
                    self._after(column, base, places * gap, "on its line of the block")
                    # The part ends at its column, and its tag is centred over it. The tag
                    # stays right of the column of line numbers, as a rail's name does.
                    if reach := self.tag_half(glyph) + self.width(glyph.id) / 2:
                        self.graph.at_least(
                            column, _grid(self.clear + reach, st), "clear of the line numbers"
                        )
                    # A rail before the part runs down beside the markings of the terminals.
                    reach = self.width(glyph.id) + _beside(self._markings(glyph.column), st)
                    for term in before:
                        self._after(
                            column,
                            term,
                            max(gap, _grid(reach, st)),
                            "a line's gap right of the rail before it, and clear of the markings",
                        )
                before.append((column, 0.0))
                drops = self.drops_of.get(glyph.id)
                if drops is not None:
                    # The rightmost lane of the part's drops is the lane of its first line.
                    before.append(self._lane(drops, self._line_of(glyph)))
                continue
            net = self.found.nets[slot.net]
            rail = self.rail[net.id]
            places = self._place(channel.id, net.lane)
            self._after(rail, base, places * gap, "on its line of the block")
            for term in before:
                self._after(
                    rail, term, gap, "a line's gap right of the rail or the drops before it"
                )
            half = self.rail_half.get(slot.net, 0.0)
            if edge is not None and half:
                room = edge[1] + st.label_gap + half
                self._need(
                    rail,
                    [edge[0]],
                    lambda xs, room=room: _grid(xs[0] + room, st),
                    "clear of the label of the rail before it",
                )
            if reach := max(half, self.bracket_half.get(slot.net, 0.0)):
                # The texts centred on the rail stay right of the column where the us preset
                # prints line numbers, in every style, so that no place depends on the border.
                self.graph.at_least(
                    rail, _grid(self.clear + reach, st), "clear of the line numbers"
                )
            before.append((rail, 0.0))
            if half:
                edge = ((rail, 0.0), half)

    def _line_of(self, glyph: Glyph) -> int:
        """Return the line of its block that a part that starts the block stands on first."""
        for band in self.found.bands:
            if band.kind == "column" and glyph.tracks[0] in band.tracks:
                return band.tracks.index(glyph.tracks[0])
        raise AssertionError(glyph)

    def _name(self, name: Name) -> None:
        """Place the start of a line at a name.

        No line reaches the name from the left. It stands clear of each end
        before it, by the room that a drop leaves there and at least
        `branch`. A spot is a place with nothing on it, so the name may
        stand on a spot.
        """
        st = self.st
        var = self.name[name.id]
        for anchor in name.after:
            if isinstance(anchor, Spot):
                self._after(var, self._term(anchor), 0.0, "on the lane where its branch starts")
            else:
                gap = max(self.drop_gap(anchor), st.branch)
                self._after(var, self._term(anchor), gap, "clear of the end before it")

    def _align(self) -> None:
        """Put the first symbols of the rows that start from the same lines in one column.

        The rows of one block, or the rows inside one row, each start with a
        lead of their own length. The symbols all take the x that the
        longest of those leads asks for.
        """
        for first, *others in self.found.aligned:
            for other in others:
                self.graph.align(self.column[first], self.column[other])

    def _numbers(self) -> None:
        """Place each wire number, and put the numbers of lines that run side by side in one column.

        This is the one rule for the x of a wire number. Lines run side by
        side when they end at one place: the lines into one symbol, into the
        first symbols that `_align` puts in one column, into one join, or
        into the end columns of the sheet. Any other line is alone. So is a
        line into an end column whose row is too long for the sheet, or
        would be with the room for its group (`_number_column`).

        A number stands between the texts at the two ends of its line. The
        lines of a group share the stretch from the rightmost of their
        starts to the leftmost of their ends. Every number of the group
        stands in the middle of that stretch. Where an upright line crosses
        a line of the group inside the stretch, the numbers stand in the
        middle of the widest part that no upright line crosses. Each line of
        the group is long enough for the widest of the numbers.
        """
        first = {c: group[0] for group in self.found.aligned for c in group}
        groups: dict[tuple[str, int], list[_Beside]] = {}
        for run in self.found.runs:
            if run.open or not run.number:
                continue
            key: tuple[str, int] = ("run", run.id)
            side = self._sides(run)
            var, offset = side.end
            member = _Beside(run, side, None, 0.0, side.right - offset, None)
            if isinstance(run.end, PinOf):
                column = self.found.columns[self.found.glyphs[run.end.glyph].column]
                if column.kind == "end":
                    key = ("end", 0)
                    w, alone = self.end_rows[column.id]
                    fits = self.last - self.end_gap - w / 2
                    row = self.row[column.id]
                    member = _Beside(run, side, row, -w / 2, side.right + w / 2, (alone, fits))
                elif column.kind in ("lead", "group"):
                    key = ("column", first.get(column.id, column.id))
                    member = replace(member, end=var)
            elif isinstance(run.end, LaneOf):
                net = self.found.nets[run.end.net]
                if self.found.channels[net.channel].kind == "join":
                    key = ("join", net.channel)
                    member = replace(member, end=var)
            groups.setdefault(key, []).append(member)
        for members in groups.values():
            self._number_column(members)

    def _number_column(self, members: list[_Beside]) -> None:
        """Place the wire numbers of the lines in *members* at one x, and leave room for them.

        The numbers of lines that always stay side by side are one variable
        (`Graph.align`). The lines into the end columns each have a variable
        with the same rule, because the solved xs say which lines leave the
        group. A line into an end column leaves when its row alone is too
        long for the sheet. The widest number of the lines that are left
        sets the room for the group. A line leaves too when its row would
        be too long with that room. A row that leaves keeps the length it
        has alone, and its line has its number in the middle, as a line
        that is alone does. So the room for a column of numbers never makes
        a row too long for the sheet, and it never moves the right rail past
        the frame.
        """
        st = self.st
        g = self.graph
        gap = 2 * st.text_gap
        # A number keeps one grid unit from each hop of its line.
        clear = max(st.grid, st.line_clear)
        ends = members[0].long is not None and len(members) > 1
        terms: list[_Term] = []
        # Where each line's terms start in `terms`, and how many upright lines pass its
        # track. The terms are the start, the end, where the row ends alone, the hops and
        # then those upright lines.
        spans: list[tuple[int, int]] = []
        for m in members:
            spans.append((len(terms), len(m.side.cuts)))
            alone = m.side.end if m.long is None else (m.long[0], 0.0)
            terms += [m.side.start, m.side.end, alone, *m.side.hops, *m.side.cuts]

        def fits(k: int, alones: Sequence[float]) -> bool:
            """Say whether the row of line *k* alone fits the sheet. *alones* is empty when all do."""
            long = members[k].long
            return long is None or not alones or alones[k] <= long[1] + _TINY

        def room(i: int, start: float, hops: Sequence[float], alones: Sequence[float]) -> float:
            """Return where line *i* ends at least, with the room for the widest number.

            The widest number is that of the lines whose rows alone fit the
            sheet, and line *i* is one of them.
            """
            m = members[i]
            kept = [other for k, other in enumerate(members) if fits(k, alones)]
            width = max(other.side.width for other in kept)
            # How far the text at the end of another line of the group reaches left of the
            # place where the lines end. End columns of two widths snap to the grid apart.
            reach = max(other.reach + (st.grid if other.back != m.back else 0.0) for other in kept)
            last = max([start, *hops])
            past = max(st.hop + gap, clear) if start < last else gap
            return max(start + m.side.left + gap, last + past) + width + gap + reach + m.back

        def leaves(i: int, start: float, hops: Sequence[float], alones: Sequence[float]) -> bool:
            """Say whether line *i* leaves the group: its row is too long, alone or with the room."""
            long = members[i].long
            if long is None or not alones:
                return False
            if not fits(i, alones):
                return True
            # The row's end snaps to the grid, so the room is compared on the grid.
            return _grid(room(i, start, hops, alones), st) > long[1] + _TINY

        def gone(xs: list[float], i: int) -> bool:
            """Say whether line *i* leaves the group, from the xs of `terms`."""
            at = spans[i][0]
            hops = xs[at + 3 : at + 3 + len(members[i].side.hops)]
            alones = [xs[a + 2] for a, _ in spans] if ends else []
            return leaves(i, xs[at], hops, alones)

        def middle(xs: list[float], i: int) -> float:
            """Return the x of the number of line *i*: its group's, or its own when it is gone."""
            beside = [i] if gone(xs, i) else [k for k in range(len(members)) if not gone(xs, k)]
            lo: list[float] = []
            hi: list[float] = []
            cuts: list[float] = []
            for k in beside:
                at, count = spans[k]
                side = members[k].side
                first = at + 3 + len(side.hops)
                lo.append(xs[at] + side.left + gap)
                hi.append(xs[at + 1] - side.right - gap)
                cuts += [x for x in xs[first : first + count] if xs[at] < x < xs[at + 1]]
            return _widest(max(lo), min(hi), cuts, clear)

        reason = "in the middle of the stretch that the lines beside it share"
        column: int | None = None
        for i, m in enumerate(members):
            number = self.number[m.run.id] = g.var(f"the wire number of run {m.run.id}")
            if m.long is not None or column is None:
                self._need(number, terms, lambda xs, i=i: middle(xs, i), reason)
            else:
                g.align(column, number)
            if m.long is None and column is None:
                column = number
        if len(members) == 1:
            # `_lead` leaves the room for the number of a line that is alone.
            return
        # Where the row of each line into an end column ends alone.
        rows: list[_Term] = [(m.long[0], 0.0) for m in members if m.long is not None]
        for i, m in enumerate(members):
            if m.end is None:
                continue
            own = 1 + len(m.side.hops)

            def longer(xs: list[float], i: int = i, own: int = own) -> float:
                start, hops, alones = xs[0], xs[1:own], xs[own:]
                # A row that leaves the group ends where it does alone.
                if leaves(i, start, hops, alones):
                    return alones[i]
                return room(i, start, hops, alones)

            self._need(
                m.end,
                [m.side.start, *m.side.hops, *rows],
                longer,
                "room for the widest wire number of the lines beside it",
            )

    def _sides(self, run: Run) -> _Sides:
        """Return what the wire number over *run* stands between."""
        st = self.st
        point = self.wire_point.get(run.wire, run.point) if run.wire else run.point
        text = self.names.get(point) if point is not None else None
        right = 0.0
        if isinstance(run.end, PinOf):
            glyph = self.found.glyphs[run.end.glyph]
            symbol = glyph.symbol if glyph.kind == "part" else "terminal"
            right = _near(symbol, _first(glyph, run.end.line), st)
        y = self.ys[run.track]
        cuts = [
            self._term(LaneOf(net.id))
            for net in self.found.nets
            if net.pieces
            and min(self.ys[p.top] for p in net.pieces) < y
            and y < max(self.ys[p.bottom] for p in net.pieces)
        ]
        passed = self.passes.get((run.start, run.track), ())
        hops = [self._term(LaneOf(n)) for n in passed] + [
            self._term(rail) for rail in self._crossed([run])
        ]
        return _Sides(
            self._term(run.start),
            self._term(run.end),
            self.name_width(run.start, run.track),
            right,
            fonts.text_width(text, "number", st) if text else 0.0,
            tuple(cuts),
            tuple(hops),
        )

    def _return_lanes(self) -> dict[int, int]:
        """Return the lane of each right rail, by its net: 0, and one more for each rail that overlaps.

        A rail that starts lower takes the first lane that no rail placed so
        far overlaps, so that two blocks one under the other share one lane,
        and a block inside another has a rail of its own left of the outer one.
        A rail reaches as far down as its last piece, which ends below its last
        tap when a page break splits the block and the rail ends at an arrow
        down.
        """
        lanes: dict[int, int] = {}
        for channel in self.found.channels:
            if channel.kind != "returns":
                continue
            spans: list[list[tuple[float, float]]] = []
            nets = [self.found.nets[n] for n in channel.nets]
            for net in sorted(nets, key=lambda n: (self.ys[n.top or 0], n.id)):
                top = self.ys[net.top or 0]
                ends = [t.track for t in net.taps] + [p.bottom for p in net.pieces]
                bottom = max([self.ys[track] for track in ends] or [top])
                lane = 0
                while lane < len(spans) and any(a <= bottom and top <= b for a, b in spans[lane]):
                    lane += 1
                if lane == len(spans):
                    spans.append([])
                spans[lane].append((top, bottom))
                lanes[net.id] = lane
        return lanes


@dataclass(frozen=True)
class _Sides:
    """What the wire number over one run stands between.

    `start` and `end` are the two ends of the run. `left` is how far the
    text at the start reaches over the run, and `right` the same for the
    text at the end. `width` is the width of the number. `cuts` are the
    upright lines that pass the run's track, each of which crosses the run
    if it stands between the two ends. `hops` are the upright lines that
    `_lead` counts as crossed: the lanes of drops that the run passes, and
    the rails of its block that it hops over.
    """

    start: _Term
    end: _Term
    left: float
    right: float
    width: float
    cuts: tuple[_Term, ...]
    hops: tuple[_Term, ...]


@dataclass(frozen=True)
class _Beside:
    """One line of a group of lines that run side by side, for `_Xs._number_column`.

    `end` is the variable that the room for the group's numbers moves, or
    None for a line that is alone. The lines of a group end at one place.
    `back` is how far right of that place `end` stands at most, so it is
    negative when `end` stands left of the place. `reach` is how far left
    of the place the text at this line's end reaches. `long` is None,
    except for a line into an end column. It then holds the variable where
    the line's row ends without the room for the group's numbers, and the
    last x where a row can end and still fit the sheet.
    """

    run: Run
    side: _Sides
    end: int | None
    back: float
    reach: float
    long: tuple[int, float] | None


# What two xs may differ by and still count as one x.
_TINY = 1e-6


def _widest(lo: float, hi: float, cuts: Sequence[float], clear: float) -> float:
    """Return the middle of the widest stretch from *lo* to *hi* that keeps *clear* from each of *cuts*.

    Of two stretches that are as wide, the middle of the later one is
    returned. When no stretch has any width, the result is the middle of
    *lo* and *hi*.
    """
    stretches: list[tuple[float, float]] = []
    left = lo
    for cut in sorted(cuts):
        if cut + clear <= left or cut - clear >= hi:
            continue
        stretches.append((left, cut - clear))
        left = cut + clear
    stretches.append((left, hi))
    wide = [(round(b - a, 6), a, b) for a, b in stretches if b > a]
    if not wide:
        return (lo + hi) / 2
    _, a, b = max(wide)
    return (a + b) / 2


def _beside(reach: float, style: Style) -> float:
    """Return how far from a pin an upright line stands, when texts reach *reach* from the pin.

    This is the one rule for an upright line beside a pin: a drop, the
    upright of a split, a rail, or the start of a line at a name. The line
    stands `branch` from the pin, and `line_clear` past the texts beside the
    pin when that is further. *reach* is 0 when no text stands there.
    """
    return max(style.branch, reach + style.line_clear) if reach else style.branch


def _first(glyph: Glyph, line: int) -> BuiltPinAt | None:
    """Return the first pin of *glyph* on *line*, or None."""
    ref = glyph.ref
    if ref is None or line >= len(ref.pins) or not ref.pins[line]:
        return None
    return ref.pins[line][0]


def _shows_last(symbol: str, pins: Sequence[BuiltPinAt], style: Style) -> bool:
    """Say whether a part prints the name of the pin that its line leaves from.

    A box prints its names inside, and a line whose last pin is its first
    leaves from where it came in.
    """
    return not symbols.boxed(symbol, style) and len(pins) > 1 and pins[-1].pin != pins[0].pin


def _near(symbol: str | None, pin: BuiltPinAt | None, style: Style) -> float:
    """Return how far the text that *symbol* prints for *pin* reaches over the lead beside it.

    A pin's name sits just past the end of the symbol. A terminal's
    marking is centred over the terminal, so only the part wider than the
    terminal reaches over a lead. A box prints its names inside.
    """
    st = style
    if pin is None or symbol is None:
        return 0.0
    if symbol == "terminal":
        marking = fonts.text_width(pin.pin.replace(":", "-"), "pin", st)
        return max(0.0, (marking - symbols.symbol("terminal", style=st).width) / 2)
    if symbols.boxed(symbol, st):
        return 0.0
    return fonts.text_width(pin_name(pin.pin), "pin", st)


def _last_return(style: Style, taken: float = 0.0, comment: float = 0.0) -> float:
    """Return the last x where a right rail stands when every row fits the sheet.

    *taken* is the width that the figures of the page take at the right
    edge (`figures.width`), and *comment* the width of the page's widest
    comment. On a page with figures, the rail stands left of them by the
    room that a page with none leaves right of its rail, and by more when
    the widest comment needs it, so that the comment ends left of the
    figures (decisions #158).
    """
    st = style
    last = st.page_width - st.margin - st.zone_band - st.right_inset
    if not taken:
        return last
    return last - taken - max(0.0, st.comment_inset + comment - st.right_inset)


def _return_x(reach: float, end_gap: float, style: Style, most: float | None = None) -> float:
    """Return the x of the right rail that rows reaching *reach* need.

    It is the first grid line at or right of the first zone line that is at
    least *end_gap* right of the middle of the end column, and at least
    `least_return` of the way across the sheet. It is never further right
    than the last grid line at or left of *most*, which is `right_inset`
    from the inner frame on a page with no figures (`_last_return`).
    `_Xs._ends` moves the rail further right when a row is too long.
    """
    st = style
    if most is None:
        most = _last_return(st)
    most = math.floor(round(most / st.grid, 9)) * st.grid
    least = max(reach + end_gap, st.page_width * st.least_return)
    col_w = (st.page_width - 2 * st.margin) / st.zone_columns
    for i in range(1, st.zone_columns):
        x = _grid(st.margin + i * col_w, st)
        if least <= x <= most:
            return x
    return most


# The errors that a bug in the layout raises (decisions #140, #143, #151).
_BUGS = (Short, Cycle, NoPlace)


def _sheet(
    built: BuiltProject,
    page: pages.Page,
    style: Style,
    refs: _Room,
    package: Sequence[BuiltSheet] | None = None,
    before: frozenset[str] = frozenset(),
    last: float | None = None,
) -> SheetPlan:
    """Lay out one page, without the blocks that a bug in the layout stops (decisions #154).

    When the whole sheet lays out, that is the result. Otherwise the blocks
    are added one at a time, in source order. A block is set aside when the
    sheet up to it does not lay out with the blocks before it that are
    kept. A block that fails on its own is then the only block set aside.
    When a block fails only together with a later block, the later block
    is set aside.

    `_lines()` raises none of these errors, so it returns the lines of the
    whole sheet also when the sheet does not lay out. The outline of a
    block is as tall as the block is on those lines.

    *page* is one page of a sheet (decisions #156). A block of the page
    that holds a row taller than a sheet (`Page.tall`) is set aside from
    the start. *package* holds the pages of every sheet, and *before* the
    wires that the earlier pages of the same sheet draw.
    """
    sheet = page.sheet
    why = {k: _TALL if isinstance(item, BuiltRow) else _TALL_BLOCK for k, item in page.tall}

    def heights() -> dict[int, float]:
        found = rungs(built, sheet, package=package, breaks=page.breaks)
        spans = _lines(_reserve(found, refs), style).spans
        return {k: bottom - top for k, (top, bottom) in enumerate(spans)}

    room = heights() if why else {}
    try:
        return _plan(built, page, style, refs, why, room, package, before, last)
    except _BUGS:
        pass
    room = room or heights()
    plan: SheetPlan | None = None
    for k in range(len(sheet.blocks)):
        upto = replace(page, sheet=replace(sheet, blocks=sheet.blocks[: k + 1]))
        try:
            plan = _plan(built, upto, style, refs, why, room, package, before, last)
        except _BUGS as error:
            why[k] = f"{type(error).__name__}: {error}"
            plan = None
    # The last sheet of the loop is the whole sheet, unless its last block was set aside.
    return (
        plan
        if plan is not None
        else _plan(built, page, style, refs, why, room, package, before, last)
    )


# Why the layout sets aside a block that holds a row taller than a sheet.
_TALL = "the row is taller than a sheet"
# Why the layout sets aside a block whose sources and first load are taller than a sheet.
_TALL_BLOCK = "the block's sources and first load are taller than a sheet"


def _plan(
    built: BuiltProject,
    page: pages.Page,
    style: Style,
    refs: _Room,
    why: Mapping[int, str],
    room: Mapping[int, float],
    package: Sequence[BuiltSheet] | None = None,
    before: frozenset[str] = frozenset(),
    last: float | None = None,
) -> SheetPlan:
    """Lay out *page* from its rung tree: ys from the tracks, then xs from the constraints.

    *why* holds the error of each block to set aside, by the block's index,
    and *room* the height of each block's outline. *refs* says how many
    cross-references each part and each arrow's name leaves room for.
    """
    sheet = page.sheet
    tall = dict(page.tall)
    found = _reserve(rungs(built, sheet, frozenset(why), package, before, page.breaks), refs)
    placed = _lines(found, style, room)
    ys, spans = placed.ys, placed.spans
    asides = tuple(
        _aside(sheet.blocks[k], spans[k], why[k], style, tall.get(k), last)
        for k in sorted(k for _, k in found.asides)
    )
    return _draw(found, ys, _Xs(built, found, ys, style, refs.wide, last), asides, page.extra)


def _aside(
    block: BuiltPower,
    span: tuple[float, float],
    why: str,
    style: Style,
    tall: BuiltPower | BuiltRow | None = None,
    limit: float | None = None,
) -> AsidePlace:
    """Return the outline and the note that stand in the place of *block*, between the ys of *span*.

    The outline runs from the sheet's left rail to the furthest place of a
    right rail, whatever the rest of the sheet needs. That place is
    *limit*, or the place on a page with no figures when *limit* is None.
    *tall* is the row taller than a sheet that *block* holds, or None for a
    block that a bug in the layout stops. The note then names that row.
    """
    st = style
    top, bottom = span
    left = _left_rail(st)
    right = _last_return(st) if limit is None else limit
    named = tall if tall is not None else block
    last = _last_line(named)
    lines = f"{named.line}" if last == named.line else f"{named.line}-{last}"
    size = st.types["note"].size
    at = f"{Path(named.file).name}:{lines}"
    code: Literal["block-not-drawn", "row-not-drawn", "block-too-tall"]
    if tall is None:
        code = "block-not-drawn"
        texts = (
            f"ferrule could not draw the block at {at}.",
            "This is a bug in ferrule. Report it with this file.",
        )
    elif isinstance(tall, BuiltRow):
        code = "row-not-drawn"
        texts = (
            f"ferrule did not draw the row at {at}, because it is taller than a sheet.",
            "Split it into shorter rows.",
        )
    else:
        code = "block-too-tall"
        texts = (
            f"ferrule did not draw the block at {at}, because its sources and first load"
            " are taller than a sheet.",
            "Split them into several power() blocks.",
        )
    labels = tuple(
        LabelPlace(
            text,
            "note",
            None,
            left + st.row_clear,
            top + st.row_clear + size + i * (size + st.text_gap),
        )
        for i, text in enumerate(texts)
    )
    return AsidePlace(
        named.file,
        named.line,
        last,
        Box(left, top, right - left, bottom - top),
        labels,
        why,
        code,
    )


def _last_line(item: BuiltPower | BuiltRow | BuiltEnd) -> int:
    """Return the last line where *item*, or a block, a row or an end inside it, starts."""
    if isinstance(item, BuiltEnd):
        return item.line
    return max([item.line, *(_last_line(child) for child in item.body)])


def _draw(
    found: Rungs, ys: list[float], xs: _Xs, asides: tuple[AsidePlace, ...] = (), extra: int = 0
) -> SheetPlan:
    """Return the placements of a sheet from its rung tree, its ys and its xs.

    The lines go onto a board in the order that the walk made them, so that
    the sheet's SVG lists them in that order. *asides* are the outlines of
    the blocks that the layout set aside. *extra* says which page of the
    sheet this is (`SheetPlan.extra`).
    """
    st = xs.st
    board = Board()
    marks: list[MarkPlace] = []
    parts: list[PartPlace] = []
    labels: list[LabelPlace] = []
    brackets: list[BracketPlace] = []
    # How many pieces of each net are drawn so far.
    drawn: dict[int, int] = {}
    # The x of the wire number over each line of the board that carries one, by the line.
    ats: dict[int, float] = {}

    def upright(net: Net, top: float, bottom: float, wire: str | None) -> None:
        x = xs.net(net.id)
        rail = found.channels[net.channel].kind in ("rails", "returns")
        kind = "rail" if rail else "branch"
        board.add(Line(((x, top), (x, bottom)), wire, net.point, False, kind))

    def head(net: Net) -> None:
        """Draw a supply output's own wire, the short line at the top of its rail."""
        assert net.top is not None
        upright(net, ys[net.top], st.on_grid(ys[net.top] + st.branch), net.head)

    def top_of(net: Net, track: int) -> float:
        """Return where a piece of *net* from *track* starts, below a supply's own wire."""
        return st.on_grid(ys[track] + (st.branch if net.supply and track == net.top else 0))

    def arrow(label: Label) -> xref.End | None:
        """Return the arrow end that *label* names, at its first arrow, or None."""
        if _end(found, label) is None:
            return None
        first = label.glyph if label.glyph is not None else (label.glyphs or (None,))[0]
        if first is not None:
            x, y = xs.glyph(first), ys[found.glyphs[first].tracks[0]]
        else:
            net = found.nets[label.net if label.net is not None else label.nets[0]]
            track = net.down if label.kind == "down" else net.top
            assert track is not None
            x, y = xs.net(net.id), ys[track]
        return _end(found, label, xref.Spot(pages.label(found.number, extra), x, y))

    for kind, i in found.steps:
        match kind:
            case "run":
                run = found.runs[i]
                if run.open:
                    continue
                x1, x2, y = xs.x(run.start), xs.x(run.end), ys[run.track]
                if x1 == x2 and run.wire is None:
                    continue
                board.add(Line(((x1, y), (x2, y)), run.wire, run.point, run.number))
                number = xs.number.get(run.id)
                if number is not None:
                    ats[len(board.lines) - 1] = xs.values[number]
            case "net":
                head(found.nets[i])
            case "piece":
                net = found.nets[i]
                k = drawn.get(i, 0)
                drawn[i] = k + 1
                if k == 0 and net.supply and found.channels[net.channel].kind == "returns":
                    # A right rail on a supply's output starts with the output's own wire.
                    head(net)
                piece = net.pieces[k]
                upright(net, top_of(net, piece.top), ys[piece.bottom], piece.wire)
            case "glyph":
                glyph = found.glyphs[i]
                x, y = xs.glyph(i), ys[glyph.tracks[0]]
                if glyph.kind == "arrow":
                    marks.append(MarkPlace("to", glyph.point, x, y))
                    continue
                if glyph.kind == "end":
                    kind = "name" if glyph.bare else "end"
                    marks.append(MarkPlace(kind, glyph.point, x, y))
                    continue
                ref = glyph.ref
                assert ref is not None
                tracks = tuple(ys[t] for t in glyph.tracks)
                sym = symbols.symbol(glyph.symbol, len(tracks), ref.nc, st)
                placed = symbols.place(sym, x, y, st)
                for p in placed.pins:
                    if p.name in ("earth", "return"):
                        # The stub below leaves this pin, when the device uses it.
                        continue
                    # The pin's point comes from the built project, not from the run that
                    # reaches it, so the board checks each line against the build.
                    side = glyph.ins if p.name == "in" else glyph.outs
                    board.pin((p.x, p.y), side[p.line] if p.line < len(side) else None)
                if glyph.kind == "part":
                    name = part_id(ref)
                else:
                    # A terminal is named by the terminal itself, so that two terminals of
                    # one bank are placed as two terminals.
                    name = ref.pins[0][0].pin if ref.pins and ref.pins[0] else ref.device
                earth = xs.earthed.get(glyph.id)
                parts.append(
                    PartPlace(
                        glyph.kind,
                        name,
                        ref,
                        glyph.symbol,
                        x,
                        tracks,
                        placed.box,
                        earth is not None and earth.kind == "earth",
                        hidden=glyph.hidden,
                        ret=earth is not None and earth.kind == "return",
                        text=glyph.text,
                    )
                )
                if earth is not None and earth.kind == "return":
                    # A stub from the Return pin to the name of its point (decisions #175).
                    pin = placed.pin("return", 0)
                    assert pin is not None and placed.ret is not None
                    named = placed.ret.name
                    assert named is not None
                    ex, ey = pin.x, pin.y
                    end = st.on_grid(ey + st.earth_stub)
                    board.pin((ex, ey), earth.point)
                    board.add(Line(((ex, ey), (ex, end)), earth.wire, earth.point, False, "branch"))
                    marks.append(MarkPlace("stub", earth.point, ex, end))
                    pins = ", ".join(pin_name(pin) for pin in earth.pins)
                    below = ey + st.types["pin"].size + st.pin_gap
                    labels.append(
                        LabelPlace(pins, "pin", earth.point, ex - st.line_clear, below, "end")
                    )
                    labels.append(
                        LabelPlace(earth.rail, "rail", earth.point, named.x, named.y, "middle")
                    )
                elif earth is not None:
                    pin = placed.pin("earth", 0)
                    assert pin is not None
                    ex, ey = pin.x, pin.y
                    end = st.on_grid(ey + st.earth_stub)
                    board.pin((ex, ey), earth.point)
                    board.add(Line(((ex, ey), (ex, end)), earth.wire, earth.point, False, "branch"))
                    marks.append(MarkPlace("earth", earth.point, ex, end))
                    pins = ", ".join(pin_name(pin) for pin in earth.pins)
                    below = ey + st.types["pin"].size + st.pin_gap
                    labels.append(
                        LabelPlace(pins, "pin", earth.point, ex - st.line_clear, below, "end")
                    )
                    text = _earth_text(earth)
                    if text:
                        beside = end + st.earth_step + st.types["rail"].size / 3
                        at = ex + st.earth_half + st.label_gap
                        labels.append(LabelPlace(text, "rail", earth.point, at, beside))
            case "label":
                label = found.labels[i]
                dx, y, role, anchor = _label_at(found, label, ys, st)
                match label.kind:
                    case "rail":
                        assert label.net is not None
                        net = found.nets[label.net]
                        x = xs.net(net.id)
                        if net.arrow:
                            # A point that continues from another sheet: an arrow down
                            # onto its rail.
                            assert net.top is not None
                            marks.append(MarkPlace("from", net.point, x, ys[net.top]))
                        labels.append(
                            LabelPlace(
                                label.text,
                                role,
                                label.point,
                                x,
                                y,
                                anchor,
                                arrow(label),
                                label.output if label.zone else None,
                            )
                        )
                        continue
                    case "down":
                        assert label.net is not None
                        net = found.nets[label.net]
                        assert net.down is not None
                        x = xs.net(net.id)
                        marks.append(MarkPlace("down", net.point, x, ys[net.down]))
                    case "name":
                        assert label.at is not None
                        x = xs.x(label.at)
                    case "beside":
                        assert label.glyph is not None
                        x = xs.glyph(label.glyph)
                    case "comment":
                        x = xs.ret_x
                    case "bracket" if label.nets:
                        nets = [found.nets[n] for n in label.nets]
                        rails = sorted(xs.net(net.id) for net in nets)
                        for net in nets:
                            assert net.top is not None
                            marks.append(MarkPlace("from", net.point, xs.net(net.id), ys[net.top]))
                        bar = y + st.label_gap
                        brackets.append(
                            BracketPlace(((rails[0] - st.arrow, bar), (rails[-1] + st.arrow, bar)))
                        )
                        x = (rails[0] + rails[-1]) / 2
                    case "bracket":
                        tracks = [ys[found.glyphs[g].tracks[0]] for g in label.glyphs]
                        x = xs.glyph(label.glyphs[0])
                        near = x + 2 * st.arrow + st.label_gap
                        far = near + st.label_gap
                        top, bottom = tracks[0] - st.arrow, tracks[-1] + st.arrow
                        brackets.append(
                            BracketPlace(((near, top), (far, top), (far, bottom), (near, bottom)))
                        )
                labels.append(
                    LabelPlace(label.text, role, label.point, x + dx, y, anchor, arrow(label))
                )
    marks += [MarkPlace("dot", point, x, y) for point, x, y in board.dots()]
    hopped = board.hopped(st.hop)
    for line, drawn_line in zip(board.lines, hopped, strict=True):
        # A rail never hops (`board.crossings`).
        assert line.kind != "rail" or drawn_line.points == line.points, f"a rail hops: {line}"
    wires = tuple(
        WirePlace(n.points, n.wire, n.point, n.number, ats.get(i)) for i, n in enumerate(hopped)
    )
    return SheetPlan(
        found.number,
        found.title,
        tuple(parts),
        wires,
        tuple(marks),
        tuple(labels),
        tuple(brackets),
        asides,
        extra,
    )
