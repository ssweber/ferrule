"""Compose the grid of each ladder sheet from the built project.

`grid(built, sheet)` returns one `Grid` for the whole sheet. It breaks no
pages.

The composer reads a row's header as series-parallel boxes
(`ferrule.boxes`) and gives every box a rectangle of cells:

- A part takes one cell on each of its lines, in a symbol column.
- The items of a header or of an `And` stand side by side.
- The branches of an `Or` are stacked. Lanes left of them split each line,
  and lanes right of them join it on the point that the build states.
- The first item of a row's body goes on the row's own tracks. Each later
  item goes below, and its lines drop from lanes right of the header.
- Every load, sense, feed and arrow stands in one column, `Grid.end`.
- The contacts of an odd return stand right of their load, on the line of
  its Return pin, one column each (decisions #166, #175). The right rails
  stand right of the longest such run of the sheet.

Columns come in groups: lanes for upright lines, then one column for
symbols. A split, a join or a drop takes the lanes of the next free group,
so an upright line never shares a column with a symbol.

The composer joins two places only by drawing a line between them, and it
draws that line only when the build has both places on one point (`_same`).
Each function returns where its lines end, and the caller hands that to
the next function. Whatever needs the whole page waits until every row is
composed: the column where the rows end, how far down each right rail
runs, and the earth and return stubs.

The composer also says which wires of the build each line draws. Each
line carries on from a pin, a name or a split, so the composer knows
where each run of lines starts. Where two runs meet, it stamps each wire
between their starts on their lines (`ferrule.grid.trails`). A wire that
runs through the names of its point takes the shortest way through
them. The pen writes the stamps on the links of the cells (`Grid.link`), and
no later step works them out again.

The composer notes the tracks of each block, row and end in `Grid.ranges`.
`ferrule.grid.cut` reads them to find the tracks that a page may end at.

A line starts at the screw that the build starts its wire at (decisions
#179), and a page draws that screw once. These rules say which cell
draws a pin:

- A header draws each pin that it names, with one exception. Several
  parts of a block device can take a line in at one pin, such as the
  outputs of a PLC at V1. Each wire of the build into such a pin is
  drawn once on the sheet, by the topmost row whose header brings it in
  (`BuiltPinAt.wire`). Each lower row that brings in the same wire
  draws no pin there and no line into it. A lower row that brings in
  another wire draws its own (decisions #175, #189, #190). The pages
  that the cut makes play no part in this.
- A line that starts at a pin that a header draws runs from the pin's
  cell, in a lane of its own beside it (`Pen.tap`).
  The header may stand above the line or below it. What the line feeds
  stands right of that cell.
- A load, a sense or a feed draws each pin that it names. The rows end in
  one column, so nothing can stand right of such a cell. A line that
  starts at such a pin starts at a name that gives the pin. The same
  holds for a pin of a contact of an odd return.
- When the line leaves the cell of its screw, or a rail whose name gives
  the screw, the line draws nothing more.
- The topmost line that starts at any other screw draws it, as a glyph of
  kind "derived". A lower line runs from that cell.

A block that starts at a pin follows the same rules. When no header and
no end draws the pin, the topmost block that starts at it draws the part,
as a glyph of kind "source". A Return pin lands the same way, on the far
side of its load.

A header can stand below a line that starts at one of its pins, so one
walk over the sheet cannot know every cell. `grid()` walks the sheet
again until every such line starts at the cell that the walk put.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass, field, replace
from typing import Literal

from ferrule.boxes import Box, box, header
from ferrule.built import (
    BOX,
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
    odd_returns,
)
from ferrule.grid.cells import (
    Cell,
    Glyph,
    GlyphKind,
    Grid,
    Port,
    Range,
    Stub,
    Track,
    TrackKind,
    cells_of,
)
from ferrule.grid.pen import Column, Lane, Pen
from ferrule.grid.screws import Screws, pins
from ferrule.grid.stamp import stamp
from ferrule.grid.trails import Stamper, Trail, extend, from_name, ids

_Body = BuiltPower | BuiltRow | BuiltEnd
_Ref = BuiltRailRef | BuiltPointRef | BuiltPartRef
# The cell that draws a pin: its track, its column and the side that the pin is on.
_Where = tuple[int, int, Literal["W", "E"]]
Carries = Callable[[str, int], frozenset[str]]
"""A function that says which stubs a symbol has a pin for.

It takes the name of the symbol and its number of lines. It returns a set
that holds "earth", "return", both or neither. `ferrule.symbols.stubs`
answers this for the symbol set of a style.
"""
_ANY = frozenset({"earth", "return"})

Boxed = Callable[[str], bool]
"""A function that says whether the symbol of a name draws as a box, with each pin's name inside.

`ferrule.symbols.boxed` answers this for the symbol set of a style.
"""


def grids(built: BuiltProject, carries: Carries | None = None) -> list[Grid]:
    """Return the grid of each sheet of *built* that has power blocks."""
    return [grid(built, sheet, carries) for sheet in built.sheets if sheet.blocks]


def grid(
    built: BuiltProject,
    sheet: BuiltSheet,
    carries: Carries | None = None,
    boxed: Boxed | None = None,
) -> Grid:
    """Return the grid of *sheet*.

    Each glyph of a part has the symbol that the build gives the part
    (`BuiltPart.symbol`), which every symbol set lists.

    *carries* says which stubs each symbol has a pin for. The composer
    hangs a stub only under a glyph whose symbol has the pin, and the
    glyph lists it in `Glyph.stubs`.

    Without *carries*, every part can have every stub. Such a grid is for
    the check of `ferrule.grid.nets` and for reading as text. It can hang
    a stub under a symbol that has no pin for it, and `ferrule.grid.place`
    raises `LookupError` for that stub. `ferrule.grid.sheet.placed`
    composes the grid that a page is drawn from, with the symbols of one
    style.

    *boxed* says which symbols draw as a box. Only parts drawn as a box
    join a span (decisions #190). Without it, every part of a block
    device can join one. The grid knows no pages. The cut splits a span
    that a page ends in.

    A line that starts at a pin of a header runs from the cell of that
    pin, and the header may stand below the line. One walk over the
    sheet puts each cell where it meets it, so the walk does not know a
    cell further down. Each walk therefore reads where the walk before
    it put the cells, and the walks end when no cell that a line asked
    for has moved. Only columns move, because a walk gives every row the
    same tracks.

    The cells keep moving when a header stands right of a line that
    starts at one of its own pins, since the line then pushes the header
    further right on each walk. Such a line starts at a name of the pin
    after as many walks as the sheet has pins in headers. Each such
    round can name as few as one pin, so the worst case is the square of
    that number of walks.
    """
    known: dict[str, _Where] = {}
    names: frozenset[str] = frozenset()
    walks = 0
    while True:
        composer = _Composer(built, sheet, known, names, carries, boxed)
        found = composer.compose()
        moved = {pin for pin in composer.asked if known.get(pin) != composer.places.get(pin)}
        if not moved:
            return found
        walks += 1
        if walks > len(composer.places) + 1:
            names |= moved
            walks = 0
        known = composer.places


def _same(a: str | None, b: str | None) -> bool:
    """Say whether the build has two places on one point. A place on no point joins nothing."""
    return a is not None and a == b


@dataclass(frozen=True)
class _At:
    """Where a line can be picked up.

    `point` is the line's point, and `track` and `column` are its cell.
    `lane` is the column that the line may run up or down in, or None.
    `keep` is True for a rail and for a line from a cell that the page
    already draws. Such a line keeps its lane, and any other line takes a
    lane beside what it feeds. `pins` holds the screws that the line
    leaves: the pin of its cell, the screws of the branches that it joins,
    or the screws that the name of its rail gives. `trails` holds a trail
    from each place that the line starts at: one, or one for each branch
    that a join of an `Or` brings in.
    """

    point: str | None
    track: int
    column: Column
    lane: Column | None = None
    keep: bool = False
    pins: frozenset[str] = frozenset()
    trails: tuple[Trail, ...] = ()


@dataclass(frozen=True)
class _Pin:
    """A pin that a block starts at, when a load, a sense or a feed of the sheet draws it."""

    pin: str


@dataclass(frozen=True)
class _Ret:
    """The right rail of a block with `ret=`.

    `head` is the track of its name and `depth` picks its lane. `names`
    holds the screws that its name gives.
    """

    point: str | None
    head: int
    depth: int
    names: frozenset[str] = frozenset()


@dataclass(frozen=True)
class _Ending:
    """A load, a sense or a feed, which waits for the column where the rows end."""

    item: BuiltPartRef
    ats: tuple[_At | None, ...]
    track: int
    ret: _Ret | None
    load: bool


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
    # Where the walk before this one put the topmost header cell of each pin.
    known: dict[str, _Where] = field(default_factory=dict)
    # The pins of headers that a line cannot run from. A line starts at a name of such a pin.
    names: frozenset[str] = frozenset()
    # The stubs that each symbol has a pin for, or None when every part can have every stub.
    carries: Carries | None = None
    # Which symbols draw as a box, or None when every symbol may.
    boxed: Boxed | None = None
    pen: Pen = field(default_factory=Pen)
    glyphs: list[Glyph] = field(default_factory=list)
    kinds: dict[int, TrackKind] = field(default_factory=dict)
    # The pins that a line looked up in `known`, and where this walk put each pin of a header.
    asked: set[str] = field(default_factory=set)
    places: dict[str, _Where] = field(default_factory=dict)
    pending: list[_Ending | _Going] = field(default_factory=list)
    rets: list[tuple[_Ret, str]] = field(default_factory=list)
    cursor: int = 0
    # The tracks of each block, row and end, and how many blocks and rows the walk is inside.
    ranges: list[Range] = field(default_factory=list)
    level: int = 0
    # The glyph of the part that each row with a header starts from.
    heads: set[int] = field(default_factory=set)
    # Each pin of `several`, with each wire into it that a row above already draws.
    brought: set[tuple[str, str]] = field(default_factory=set)
    # The lines that land on each right rail, by the track they land on: the trails of the
    # lines, each with the lines of the rail from that track up to the rail's name.
    landed: dict[_Ret, dict[int, tuple[tuple[int, ...], list[Trail]]]] = field(default_factory=dict)
    # The lines of each drop: by where it drops from and its lane, the lines of the lane
    # from there to each track that it reached.
    dropped: dict[tuple[str, int, Lane, Lane], dict[int, tuple[int, ...]]] = field(
        default_factory=dict
    )
    # The level lines that run from each place: by the point, the track and the column that
    # they run from, the lines from there to each place that they reached.
    leveled: dict[tuple[str, int, Lane], dict[Lane, tuple[int, ...]]] = field(default_factory=dict)

    def __post_init__(self) -> None:
        built = self.built
        self.screws = Screws(built)
        self.stamper = Stamper(built, self.pen)
        self.points: dict[str, BuiltPoint] = {p.id: p for p in built.points}
        self.rails: dict[str, str] = {}
        for point in built.points:
            for name in point.rails:
                self.rails.setdefault(name, point.id)
        self.symbols = {(d.tag, p.name): p.symbol for d in built.devices for p in d.parts}
        self.described = {d.tag: d.description for d in built.devices}
        self.cables = self.screws.cables
        self.strips = self.screws.strips
        self.blocks = {d.tag for d in built.devices if d.drawn_as == "block"}
        # The parts that move others or that another moves. They print references of their own.
        self.moving = {
            (d.tag, part) for d in built.devices for k, v in d.moves.items() for part in (k, *v)
        }
        # How many times the blocks of the project start from each `as` name.
        self.starts: dict[str, int] = {}
        for other in built.sheets:
            for block in other.blocks:
                for name in _started(block):
                    self.starts[name] = self.starts.get(name, 0) + 1
        # The odd return of each Return pin that has one, by the pin (decisions #166).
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
        self.headed = {
            pin
            for block in self.sheet.blocks
            for row in _rows(block)
            for item in row.items
            for ref in _parts(item)
            for pin in self._cell_pins(ref)
        }
        # The pins of block devices that the headers of several parts take a line in at.
        takers: dict[str, set[str | None]] = {}
        for block in self.sheet.blocks:
            for row in _rows(block):
                for item in row.items:
                    for ref in _parts(item):
                        for line in ref.pins:
                            if self._through(ref, line):
                                takers.setdefault(line[0].pin, set()).add(ref.part)
        self.several = frozenset(pin for pin, parts in takers.items() if len(parts) > 1)
        # The `as` names of the sheet's rows, and how many blocks of the sheet start from each.
        self.named = {
            name.name for block in self.sheet.blocks for row in _rows(block) for name in row.points
        }
        self.here: dict[str, int] = {}
        for block in self.sheet.blocks:
            for name in _started(block):
                self.here[name] = self.here.get(name, 0) + 1
        lines = max((self._widest(block) for block in self.sheet.blocks), default=1)
        self.group = lines + 1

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
        shared: dict[str, _At] = {}
        names: tuple[str, ...] = ()
        for block in self.sheet.blocks:
            rails = _rail_names(block)
            if rails is None or set(rails) != set(names):
                shared = {}
            names = rails or ()
            start = top
            top = self._power(block, (), top, self.group - 1, None, 0, shared)
            self.ranges.append(Range("block", start, top, 0, block.file, block.line))
        for pin in sorted(self.headed):
            cell = self.pen.find(pin)
            if cell is not None:
                self.places[pin] = cell
        end = self._symbol_column(max(self.cursor, self.group - 1))
        land, depth = self._ends(end)
        self.stamper.stood()
        self.stamper.through_names(self.glyphs)
        stubs = self._stubs()
        done = self.pen.finish(land + 2 + depth)
        cells, runs = stamp(self.built, done.cells, lambda index: self.glyphs[index].text)
        tracks = tuple(Track(self.kinds.get(t, "line")) for t in range(top))
        found = Grid(
            label=str(self.sheet.number),
            title=self.sheet.title or "",
            tracks=tracks,
            columns=len(done.numbers),
            cells=cells,
            glyphs=tuple(replace(g, column=done.column(g.column)) for g in self.glyphs),
            end=done.column(end),
            stubs=stubs,
            problems=done.problems,
            ranges=tuple(sorted(self.ranges, key=lambda each: (each.track, each.depth))),
            runs=runs,
        )
        return self._spanned(found)

    # ── Spans ──────────────────────────────────────────────────────────

    def _spanned(self, found: Grid) -> Grid:
        """Return *found* with each run of parts of a block device that stand one under the other as one span.

        A part can join a span when it stands alone on its line, is drawn
        as a box, prints only the reference to its figure, and hangs no
        stub. Its track must reach the device once. It is a head when its
        row starts from it, and an end when its row ends at it. A part in
        the middle of a row joins no span. The parts of a run are of one
        device and one class, in one column, on tracks that follow each
        other. No part appears twice in a run (decisions #190). The cut
        splits a span that a page ends in.
        """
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
                or glyph.lines != 1
                or glyph.part is None
                or (device, glyph.part) in self.moving
                or index in hung
                or reach[glyph.track, device] != 1
                or (self.boxed is not None and not self.boxed(glyph.symbol or BOX))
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
                if glyph.track == before.track + 1 and glyph.part not in taken:
                    run.append(index)
                    continue
                merged.append(run)
                run = [index]
            merged.append(run)
        spans = [run for run in merged if len(run) > 1]
        if not spans:
            return found
        # Each glyph of a span moves to the span, which takes the place of its first part.
        where: dict[int, tuple[int, int]] = {}
        glyphs: list[Glyph] = []
        firsts = {run[0]: run for run in spans}
        joined = {index for run in spans for index in run[1:]}
        for index, glyph in enumerate(found.glyphs):
            if index in joined:
                continue
            run = firsts.get(index)
            if run is None:
                where[index] = (len(glyphs), 0)
                glyphs.append(glyph)
                continue
            members = [found.glyphs[i] for i in run]
            for line, member in enumerate(run):
                where[member] = (len(glyphs), line)
            n = len(members)
            glyphs.append(
                replace(
                    glyph,
                    lines=n,
                    pins=tuple(pin for member in members for pin in member.pins),
                    parts=tuple(member.part or "" for member in members),
                    stubs=_ANY if self.carries is None else self.carries(glyph.symbol or BOX, n),
                )
            )
        cells = {
            at: cell
            if cell.glyph is None
            else replace(cell, glyph=where[cell.glyph][0], line=where[cell.glyph][1])
            for at, cell in found.cells.items()
        }
        stubs = tuple(replace(stub, glyph=where[stub.glyph][0]) for stub in found.stubs)
        return replace(found, cells=cells, glyphs=tuple(glyphs), stubs=stubs)

    # ── Blocks ─────────────────────────────────────────────────────────

    def _power(
        self,
        block: BuiltPower,
        feeds: tuple[_At | None, ...],
        top: int,
        column: int,
        ret: _Ret | None,
        depth: int,
        shared: dict[str, _At] | None = None,
    ) -> int:
        """Compose *block* from track *top* down, and return the first track below it.

        Each line of the block starts in one of five ways. It goes on from
        a line of *feeds* on its point. It taps a rail that the block
        before it shares. It starts at a name over a lane: a rail, a point
        or the output of a supply. It runs from the cell that already
        draws its pin, or at a name of the pin when no line can run from
        that cell. Or it starts at a part that the block draws on its first
        tracks.
        """
        inherited: dict[str | None, _At] = {
            at.point: at for at in feeds if at is not None and at.point is not None
        }
        # What starts each line: a line that is there already, a name to put, or a part to draw.
        lines: list[_At | tuple[object, _Ref | _Pin, str | None] | None] = []
        parts: list[tuple[int, Box]] = []
        after = column
        for k, source in enumerate(block.sources):
            found = box(source, self.rails)
            named = isinstance(source, BuiltRailRef | BuiltPointRef) or (
                isinstance(source, BuiltPartRef) and self._supply(source) is not None
            )
            if named:
                assert isinstance(source, _Ref)
                for point in found.outs:
                    if point in inherited:
                        lines.append(inherited[point])
                    elif shared and _key(source, point) in shared:
                        lines.append(shared[_key(source, point)])
                    else:
                        lines.append((k, source, point))
                continue
            for place in found.boxes if found.kind == "group" else (found,):
                if place.outs and all(point in inherited for point in place.outs):
                    # The line on the point goes on, and it stands for the pins of the part too.
                    ref = place.item
                    pins = ref.pins if isinstance(ref, BuiltPartRef) else ()
                    for point in place.outs:
                        held = frozenset(p.pin for line in pins for p in line if p.point == point)
                        lines.append(_standing(inherited[point], held))
                    continue
                taps = self._taps(place)
                if taps is not None:
                    for pin, where in taps:
                        if where == "name":
                            lines.append(((k, pin.pin), _Pin(pin.pin), pin.point))
                        elif where == "wait":
                            # This walk does not know the cell yet. The next walk does.
                            pinned = frozenset({pin.pin})
                            lines.append(
                                _At(pin.point, top, 0, None, True, pinned, (Trail(pinned),))
                            )
                        else:
                            lines.append(self._tap(pin.pin, pin.point, where, top))
                            after = max(after, self._symbol_column(where[1] + 1))
                    continue
                parts.append((len(lines), place))
                lines += [None] * max(self._height(place), place.lines)
        fresh = [i for i, line in enumerate(lines) if isinstance(line, tuple)]
        head = top
        if fresh or block.ret is not None:
            self.kinds[top] = "head"
            top += 1
        elif shared:
            self.kinds[top] = "block"
        base = self._lanes(column) if depth else 0
        ats: list[_At | None] = []
        given: frozenset[str] = frozenset()
        ends: frozenset[str] = frozenset()
        text = ""
        for i, line in enumerate(lines):
            if not isinstance(line, tuple):
                ats.append(line)
                continue
            k, source, point = line
            lane = base + fresh.index(i)
            if not _again(lines[i - 1] if i else None, k):
                # A name of several points is one glyph across the lanes of its rails.
                run: list[str | None] = []
                for each in lines[i:]:
                    if not isinstance(each, tuple) or each[0] != k:
                        break
                    run.append(each[2])
                given, ends, text = self._name(
                    source, head, lane, tuple(run), block.body, across=True
                )
            at = _At(point, head, lane, lane, True, given, (from_name(ends, point, text),))
            ats.append(at)
            if shared is not None:
                shared[_key(source, point)] = at
        if depth and fresh:
            column = self._symbol_column(base + len(fresh))
        column = max(column, after)
        tall = 0
        if parts:
            g = self._symbol_column(column)
            for first, place in parts:
                outs, _ = self._box(place, tuple([None] * place.lines), top + first, g, "source")
                tall = first + max(self._height(place), place.lines)
                ats[first : first + len(outs)] = outs
            column = g + 1
        if block.ret is not None:
            text, given = self._ret_name(block.ret, block.body)
            ret = _Ret(self._point_of(block.ret), head, depth, given)
            self.rets.append((ret, text))
        return self._under(block.body, ats, top, tall, column, ret, depth, None)

    def _taps(self, place: Box) -> list[tuple[BuiltPinAt, _Where | Literal["name", "wait"]]] | None:
        """Return the pin that each line of *place* leaves, with where the page draws it.

        *place* is a part that starts a block. The value is None when
        the page draws one of those pins nowhere else. The block draws the
        part then.
        """
        ref = place.item
        if place.kind != "part" or not isinstance(ref, BuiltPartRef) or not all(ref.pins):
            return None
        strip = ref.device in self.strips or ref.part is None
        leaves = [line[0] if strip else line[-1] for line in ref.pins]
        found: list[tuple[BuiltPinAt, _Where | Literal["name", "wait"]]] = []
        for pin in leaves:
            where = self._drawn(pin.pin)
            if where == "draw":
                return None
            found.append((pin, where))
        return found or None

    def _drawn(self, pin: str) -> _Where | Literal["name", "wait", "draw"]:
        """Return where the page draws *pin*, for a line that starts at it.

        The value is the cell to run the line from, or one of three
        words. "name" says that the line starts at a name of the pin. That
        is the case when a load, a sense or a feed draws the pin, because
        nothing stands right of the column where the rows end. "wait" says
        that a header draws the pin and this walk does not know its cell
        yet. "draw" says that no cell draws the pin, so the line draws it.

        A pin that a header draws is drawn there, whichever row the walk
        reaches first. Any other pin is drawn by the topmost line that
        starts at it.
        """
        if pin in self.names:
            return "name"
        if pin in self.headed:
            cell = self.pen.find(pin)
            if cell is None:
                self.asked.add(pin)
                cell = self.known.get(pin)
            return cell or "wait"
        if pin in self.ending:
            return "name"
        return self.pen.find(pin) or "draw"

    def _tap(self, pin: str, point: str | None, cell: _Where, to: int) -> _At:
        """Return a line of *point* from the cell that draws *pin*, in a lane of its own.

        *to* is the first track that the line feeds.
        """
        track, column, side = cell
        lane, line = self.pen.tap(track, column, side, point, up=to < track)
        pinned = frozenset({pin})
        return _At(point, track, lane, lane, True, pinned, (Trail(pinned, ids(line)),))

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
    ) -> int:
        """Compose one item of a body from track *top* down, and return the first track below it.

        *taken* counts the tracks from *top* that the header outside the
        item takes, when the item stands beside that header.
        """
        match item:
            case BuiltPower():
                return self._power(item, feeds, top, column, ret, depth + 1)
            case BuiltRow():
                found = header(item.items, self.rails)
                if not item.items:
                    # The build left nothing in the header, so each line goes on to the body. The
                    # body stands where a body of the header outside would, below its tracks.
                    return self._under(item.body, list(feeds), top, taken, column, ret, depth, item)
                self.kinds.setdefault(top, "row")
                ats, column = self._start(feeds, found, top, column)
                before = len(self.glyphs)
                outs, column = self._box(found, ats, top, column, "part")
                head = _first(found)
                if head is not None:
                    self.heads.update(
                        index
                        for index, glyph in enumerate(self.glyphs[before:], before)
                        if (glyph.device, glyph.part, glyph.track) == (head.device, head.part, top)
                    )
                tall = max(self._height(found), found.lines)
                return self._under(item.body, outs, top, tall, column, ret, depth, item)
            case BuiltEnd():
                self.kinds.setdefault(top, "row")
                found = box(item.item, self.rails)
                ats, column = self._start(feeds, found, top, column)
                self.cursor = max(self.cursor, column)
                places = item.item.places if isinstance(item.item, BuiltLines) else (item.item,)
                taken = 0
                for place in places:
                    n = max(len(place.pins), 1)
                    self.pending.append(
                        _Ending(
                            place, ats[taken : taken + n], top + taken, ret, item.kind == "load"
                        )
                    )
                    taken += n
                return top + found.lines

    def _start(
        self, feeds: tuple[_At | None, ...], found: Box, top: int, column: int
    ) -> tuple[tuple[_At | None, ...], int]:
        """Bring line i of *feeds* to track *top* + i, for each line that *found* takes it in on.

        Return the lines, and the first column that *found* may stand in.
        A line runs down only to a pin that the build has on its point. A
        line that the build starts at a terminal or a core starts there
        (see the module docstring). No line runs to a pin of a block
        device whose wire a row above draws (`_drawn_above`).
        """
        starts: list[_At | None] = []
        for i in range(found.lines):
            feed = feeds[i] if i < len(feeds) else None
            entry = _entry(found, i)
            if (
                feed is None
                or feed.point not in _enters(found, i)
                or (entry is not None and self._drawn_above(*entry))
            ):
                starts.append(None)
                continue
            screw = self._starts_at(found, feed)
            cell = self._drawn(screw) if screw is not None else None
            if screw is None or cell is None:
                starts.append(self._drop(feed, top + i))
            elif cell == "wait":
                # This walk does not know the cell yet. The next walk does.
                starts.append(None)
            elif cell == "name" or cell == "draw":
                g = self._symbol_column(column)
                at = self._drop(feed, top + i)
                if cell == "name":
                    text = self.screws.text(screw) or screw
                    name = self._put_name(top + i, g, "rail", text, feed.point, (screw,))
                    if at is not None:
                        line = self.pen.level(top + i, at.column, g, feed.point)
                        self.stamper.meet(extend(at.trails, line), [name])
                else:
                    self._screw(screw, feed.point, top + i, g, at)
                pinned = frozenset({screw})
                starts.append(_At(feed.point, top + i, g, pins=pinned, trails=(Trail(pinned),)))
            else:
                starts.append(self._drop(self._tap(screw, feed.point, cell, top + i), top + i))
                column = max(column, self._symbol_column(cell[1] + 1))
        column = max(
            [column, *(at.column + 1 for at in starts if at and isinstance(at.column, int))]
        )
        return tuple(starts), column

    def _starts_at(self, found: Box, feed: _At) -> str | None:
        """Return the terminal or core that the line from *feed* into *found* starts at, or None.

        It is the far end of the wire that the row draws to each pin of
        the first item of *found* on the line's point. Only a pin that a
        line enters a part at counts. The pin that the line leaves the
        part at can be on the same point, when a load has one point on
        both sides, and its wire belongs to the return. The value is None
        when those wires start at no terminal or core, or at several, or at
        one that *feed* leaves.
        """
        while found.kind == "series" and found.boxes:
            found = found.boxes[0]
        first = pins(found.item) if found.item is not None else []
        own = {pin.pin for pin in first}
        refs = _parts(found.item) if found.item is not None else []
        left = {line[-1].pin for ref in refs for line in ref.pins if len(line) > 1}
        screws = {
            far
            for pin in first
            if _same(pin.point, feed.point)
            and pin.pin not in left
            and (far := self.screws.far(pin.wire, pin.pin)) is not None
            and far not in own
            and self.screws.terminal(far)
        }
        if len(screws) != 1 or screws & feed.pins:
            return None
        return screws.pop()

    def _screw(self, pin: str, point: str | None, track: int, column: int, at: _At | None) -> None:
        """Put terminal or core *pin*, which no row names, and join the line at *at* to it."""
        tag = pin.partition(":")[0]
        index = len(self.glyphs)
        self.pen.put(track, column, Cell("screw", "", index, 0, Port(pin, point)))
        self.glyphs.append(
            Glyph(
                "derived",
                "terminal",
                track,
                column,
                1,
                self.screws.text(pin) or pin,
                pins=((_pin_name(pin), None),),
                device=tag,
                part=self.screws.part(pin),
            )
        )
        if at is not None:
            line = self.pen.level(track, at.column, column, point)
            self.stamper.meet(extend(at.trails, line), [Trail(frozenset({pin}))])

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
        lane right of the header. A row that a block outside it starts
        from ends at arrows. The arrow of a row of one line with no body
        stands on the row's line. Any other row has a track under it for
        each arrow.
        """
        items: list[_Body | _Arrows] = list(body)
        if row is not None:
            named = tuple(name for name in row.points if self._goes_on(name, row))
            if named:
                items.append(_Arrows(named))
        first = items[0] if items else None
        inline = (
            first is not None
            and not isinstance(first, BuiltPower)
            and not (isinstance(first, _Arrows) and first.lines > 1)
            and all(at is None or at.keep or at.track == top + i for i, at in enumerate(outs))
        )
        if len(items) > 1 or (items and not inline):
            base = self._lanes(column)
            n = len(outs)
            # A line takes a lane right of the header when it leaves the header, or when it has
            # no lane yet. A line from further up drops in the lane that it has, because a line
            # from its cell to another lane would run through the rows between.
            moved = [
                at is not None and not at.keep and (at.lane is None or top <= at.track < top + tall)
                for at in outs
            ]
            # Line 1 drops in the rightmost lane, so that the lines nest (decisions #147).
            outs = [
                replace(at, lane=base + n - 1 - i) if at is not None and moved[i] else at
                for i, at in enumerate(outs)
            ]
            if any(moved):
                column = self._symbol_column(base + n)
        self.cursor = max(self.cursor, column)
        feeds = tuple(outs)
        below = top + tall
        for j, item in enumerate(items):
            at = top if inline and j == 0 else below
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
                end = self._item(item, feeds, at, column, ret, depth, taken)
                self.level -= 1
                kind = _KINDS[item.kind]
                self.ranges.append(Range(kind, at, end, self.level + 1, item.file, item.line))
            below = max(below, end)
        return below

    def _goes_on(self, name: BuiltPointRef, row: BuiltRow) -> bool:
        """Say whether a block outside *row* starts from *name*, so that the row ends at an arrow."""
        if name.name is None:
            return False
        inside = sum(found == name.name for item in row.body for found in _started(item))
        return self.starts.get(name.name, 0) > inside

    # ── Boxes ──────────────────────────────────────────────────────────

    def _height(self, found: Box) -> int:
        """Return the number of tracks that *found* takes."""
        match found.kind:
            case "parallel":
                return sum(self._height(b) for b in found.boxes) or found.lines
            case "series":
                return max((self._height(b) for b in found.boxes), default=1)
            case _:
                return found.lines

    def _box(
        self, found: Box, ats: tuple[_At | None, ...], top: int, column: int, kind: GlyphKind
    ) -> tuple[list[_At | None], int]:
        """Compose *found* from (*top*, *column*), fed by *ats*.

        Return where each line leaves the box, and the first free column
        right of it.
        """
        match found.kind:
            case "part":
                assert isinstance(found.item, BuiltPartRef)
                g = self._symbol_column(column)
                return self._part(found.item, ats, top, g, kind), g + 1
            case "group":
                g = self._symbol_column(column)
                outs: list[_At | None] = []
                for i, place in enumerate(found.boxes):
                    assert isinstance(place.item, BuiltPartRef)
                    outs += self._part(place.item, ats[i : i + 1], top + i, g, kind)[:1]
                return outs, g + 1
            case "name":
                g = self._symbol_column(column)
                assert isinstance(found.item, BuiltRailRef | BuiltPointRef)
                given, ends, text = self._name(found.item, top, g, tuple(found.outs), ())
                outs = []
                for i, point in enumerate(found.outs):
                    at = ats[i] if i < len(ats) else None
                    name = from_name(ends, point, text)
                    if at is not None and _same(at.point, point):
                        self.stamper.meet(self._join(at, top + i, g), [name])
                    outs.append(
                        _At(point, top + i, g, pins=given, trails=(name,))
                        if point is not None
                        else None
                    )
                return outs, g + 1
            case "series":
                outs = list(ats)
                for each in found.boxes:
                    fed = tuple(outs[i] if i < len(outs) else None for i in range(each.lines))
                    outs, column = self._box(each, fed, top, column, kind)
                return outs, column
            case "parallel":
                return self._parallel(found, ats, top, column, kind)

    def _parallel(
        self, found: Box, ats: tuple[_At | None, ...], top: int, column: int, kind: GlyphKind
    ) -> tuple[list[_At | None], int]:
        """Compose the branches of an `Or` under each other, between the lanes that split and join its lines."""
        n = found.lines
        base = self._lanes(column)
        # Line 1 splits in the rightmost lane, so that the lines nest (decisions #147).
        split: list[_At | None] = []
        for i in range(n):
            at = ats[i] if i < len(ats) else None
            # A line that no branch takes in ends where it is. It does not run to the split.
            at = self._drop(at, top + i) if at and at.point in _enters(found, i) else None
            lane = base + n - 1 - i
            split.append(replace(at, lane=lane, keep=False) if at and at.point else None)
        column = self._symbol_column(base + n)
        ends: list[list[_At | None]] = []
        right = column
        track = top
        for k in found.stack:
            branch = found.boxes[k]
            self.kinds.setdefault(track, "row")
            fed, start = self._start(tuple(split), branch, track, column)
            outs, after = self._box(branch, fed, track, start, kind)
            ends.append(outs)
            right = max(right, after)
            track += self._height(branch)
        base = self._lanes(right)
        left: list[_At | None] = []
        for i in range(n):
            point = found.outs[i] if i < len(found.outs) else None
            joined = [
                out
                for outs in ends
                for out in outs[i : i + 1]
                if out is not None and _same(out.point, point)
            ]
            # Line 1 joins in the leftmost lane.
            lane = base + i
            if not joined:
                left.append(None)
            elif len(joined) == 1:
                # One branch ends on the point. Its line goes on, and no line joins it here.
                left.append(replace(joined[0], lane=lane, keep=False))
            else:
                top_track = min(out.track for out in joined)
                # Each branch runs up the lane to the branch above it, and on up the lines of
                # the branches above to the topmost. So the lane draws each step once.
                order = sorted(range(len(joined)), key=lambda k: joined[k].track)
                place = {k: i for i, k in enumerate(order)}
                levels: list[int | None] = []
                ups: list[int | None] = []
                for k, out in enumerate(joined):
                    above = joined[order[place[k] - 1]].track if place[k] else top_track
                    levels.append(self.pen.level(out.track, out.column, lane, point))
                    ups.append(self.pen.upright(lane, out.track, above, point))
                branches: list[tuple[Trail, ...]] = []
                for k, out in enumerate(joined):
                    # The way up from the branch is its own upright and that of each branch above.
                    way = [ups[j] for j in order[1 : place[k] + 1]]
                    branches.append(extend(out.trails, levels[k], *way))
                for k, mine in enumerate(branches):
                    for theirs in branches[k + 1 :]:
                        self.stamper.meet(mine, theirs)
                given = frozenset(pin for out in joined for pin in out.pins)
                trails = tuple(trail for branch in branches for trail in branch)
                left.append(_At(point, top_track, lane, lane, pins=given, trails=trails))
        return left, self._symbol_column(base + n)

    def _part(
        self, ref: BuiltPartRef, ats: tuple[_At | None, ...], top: int, column: int, kind: GlyphKind
    ) -> list[_At | None]:
        """Put the cells of *ref* in *column* from track *top*, and join each line that feeds it.

        Return where each line leaves the part. That is the E side of the
        line's cell. A line that ends in the part, such as a line of a
        motor, leaves nowhere.
        """
        symbol = self._symbol(ref)
        strip = ref.device in self.strips or ref.part is None
        if kind == "part" and strip:
            kind = "core" if ref.device in self.cables else "terminal"
        n = max(len(ref.pins), 1)
        index = len(self.glyphs)
        names: list[tuple[str | None, str | None]] = []
        outs: list[_At | None] = []
        for i in range(n):
            line = ref.pins[i] if i < len(ref.pins) else ()
            first = line[0] if line else None
            # A bank lists each terminal that the build picked on it. Its cell draws the first.
            last = line[-1] if len(line) > 1 and not strip else None
            at = ats[i] if i < len(ats) else None
            if kind == "part" and self._drawn_above(ref, line):
                # A row above draws this wire into the pin, so this cell draws no pin there.
                first = None
            elif kind == "part" and self._sharing(ref, line):
                assert line[0].wire is not None
                self.brought.add((line[0].pin, line[0].wire))
            fed = at is not None and first is not None and _same(at.point, first.point)
            w = Port(first.pin, first.point, wire=first.wire) if first else None
            e = Port(last.pin, last.point) if last else None
            number = self._number(first.point) if fed and first else None
            token = "part" if last is not None else "screw"
            self.pen.put(top + i, column, Cell(token, "", index, i, w, e, number))
            if fed and at is not None and first is not None:
                self.stamper.meet(self._join(at, top + i, column), [Trail(frozenset({first.pin}))])
            names.append(
                (_pin_name(first.pin) if first else None, _pin_name(last.pin) if last else None)
            )
            leaves = last if kind == "end" else last or first
            if leaves is None or leaves.point is None:
                outs.append(None)
            else:
                pinned = frozenset({leaves.pin})
                outs.append(
                    _At(leaves.point, top + i, column, pins=pinned, trails=(Trail(pinned),))
                )
        self.glyphs.append(
            Glyph(
                kind,
                symbol,
                top,
                column,
                n,
                ref.device,
                ref.nc,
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
        return outs

    def _name(
        self,
        source: _Ref | _Pin,
        track: int,
        column: int,
        on: tuple[str | None, ...],
        body: tuple[_Body, ...],
        across: bool = False,
    ) -> tuple[frozenset[str], frozenset[str], str]:
        """Put the name that the lines of points *on* start at, as one glyph.

        Return the screws that the name gives, the names that it lists and
        its text. The cell of line 0 is (*track*, *column*). The other
        lines stand below it, or right of it when *across* is True. *body*
        holds what hangs on the rail of a supply output.
        """
        given: frozenset[str] = frozenset()
        match source:
            case BuiltRailRef():
                kind: GlyphKind = "rail"
                text = source.name
                points: tuple[str | None, ...] = (self.rails.get(source.name),)
                names: tuple[str, ...] = (source.name,)
            case BuiltPointRef():
                kind = "point" if source.name in self.named else "arrow"
                text = source.name or ""
                points = on or (None,)
                names = ()
            case _Pin():
                kind = "rail"
                text = self.screws.text(source.pin) or source.pin
                points = on or (None,)
                names = (source.pin,)
                given = frozenset(names)
            case BuiltPartRef():
                kind = "rail"
                supply = self._supply(source)
                label = supply.name if supply is not None and supply.name else ""
                points = (source.pins[0][0].point if source.pins and source.pins[0] else None,)
                text, given = self.screws.rail(source, points[0], label, body)
                names = (label, *sorted(given)) if label else tuple(sorted(given))
        index = len(self.glyphs)
        for i, point in enumerate(points):
            at = (track, column + i) if across else (track + i, column)
            token = "arrow" if kind == "arrow" else "name"
            number = self._number(point) if kind != "rail" else None
            self.pen.put(*at, Cell(token, "", index, i, Port(None, point, names), number=number))
        wire = self.stamper.whole(names, points[0]) if len(points) == 1 else None
        self.glyphs.append(
            Glyph(kind, None, track, column, len(points), text, across=across, wire=wire)
        )
        return given, frozenset(names), text

    def _put_name(
        self,
        track: int,
        column: int,
        kind: GlyphKind,
        text: str,
        point: str | None,
        names: tuple[str, ...] = (),
    ) -> Trail:
        """Put a name of one line that stands for *point*, and for each of *names*.

        Return the trail that starts at the name.
        """
        cell = Cell("name", "", len(self.glyphs), 0, Port(None, point, names))
        self.pen.put(track, column, cell)
        wire = self.stamper.whole(names, point)
        self.glyphs.append(Glyph(kind, None, track, column, 1, text, wire=wire))
        return from_name(frozenset(names), point, text)

    def _drop(self, at: _At | None, track: int) -> _At | None:
        """Bring the line at *at* to *track* along its lane, and return where it is then."""
        if at is None or at.point is None or at.track == track:
            return at
        if at.lane is None:
            return None
        # A line that drops from one place more than once runs on from where it reached before,
        # so the lane draws each step once.
        level = self._along(at.point, at.track, at.column, at.lane)
        reached = self.dropped.setdefault(
            (at.point, at.track, _lane(at.column), _lane(at.lane)), {}
        )
        if track not in reached:
            way = 1 if track > at.track else -1
            near = [t for t in reached if 0 < (t - at.track) * way < (track - at.track) * way]
            start = max(near, key=lambda t: (t - at.track) * way, default=at.track)
            upright = self.pen.upright(at.lane, start, track, at.point)
            reached[track] = (*reached.get(start, ()), *ids(upright))
        lines = (*level, *reached[track])
        return _At(at.point, track, at.lane, pins=at.pins, trails=extend(at.trails, *lines))

    def _along(
        self, point: str, track: int, column: Column, to: Column, stop: Column | None = None
    ) -> tuple[int, ...]:
        """Draw the level line of *point* on *track* from *column* to *to*, and return its lines.

        A level line that already runs from *column* the same way goes on
        from the furthest place that it reached short of *to*, so the
        track draws each step once. When *stop*, the lane of the line, is
        on the way, the line breaks there, so that a drop down the lane
        later runs on from it.
        """
        start = _lane(column)
        stops = [_lane(stop)] if stop is not None else []
        for end in (*stops, _lane(to)):
            if not (start < end <= _lane(to) or _lane(to) <= end < start):
                continue
            reached = self.leveled.setdefault((point, track, start), {})
            if end not in reached:
                near = [k for k in reached if start < k < end or end < k < start]
                key = (lambda k: k) if start < end else (lambda k: tuple(-v for v in k))
                on = max(near, key=key, default=start)
                line = self.pen.level(track, on, end, point)
                reached[end] = (*reached.get(on, ()), *ids(line))
        return self.leveled.get((point, track, start), {}).get(_lane(to), ())

    def _join(self, at: _At, track: int, column: int) -> tuple[Trail, ...]:
        """Draw the line from *at* to the W side of the cell at (*track*, *column*).

        Return the trails of the line, which end at that cell. The value is
        empty when no line is drawn.
        """
        found = self._drop(at, track)
        if found is None or found.point is None:
            return ()
        lines = self._along(found.point, track, found.column, column, found.lane)
        return extend(found.trails, *lines)

    # ── The end column and the right rails ─────────────────────────────

    def _ends(self, end: int) -> tuple[int, int]:
        """Put every waiting load, sense, feed and arrow in column *end*, and draw the right rails.

        The contacts of an odd return stand in the columns right of
        *end*. Return the column right of the longest run of contacts,
        and the number of right rails that stand side by side. A line
        lands in that column, and the right rails stand right of it.
        """
        loads = [w for w in self.pending if isinstance(w, _Ending) and w.load]
        runs = [len(self._contacts(line)) for w in loads for line in w.item.pins]
        land = end + 1 + max(runs, default=0)
        deepest = max((ret.depth for ret, _ in self.rets), default=-1)
        rails: dict[_Ret, Trail] = {}
        for ret, text in self.rets:
            names = tuple(sorted(ret.names))
            rails[ret] = self._put_name(
                ret.head, land + 1 + ret.depth, "rail", text, ret.point, names
            )
        # From the top down, so that each line lands on a right rail below the ones before (`_rail`).
        for waiting in sorted(self.pending, key=lambda waiting: waiting.track):
            if isinstance(waiting, _Going):
                self._arrow(waiting, end)
                continue
            outs = self._part(waiting.item, waiting.ats, waiting.track, end, "end")
            if not waiting.load:
                continue
            # The track of the first contact of each odd return of the load, by its pin, and
            # the pin that the line enters that contact at.
            switches: dict[str, tuple[int, str]] = {}
            for i, line in enumerate(waiting.item.pins):
                if len(line) < 2:
                    continue
                at = outs[i] if i < len(outs) else None
                track = waiting.track + i
                pin = line[-1]
                if pin.pin in switches:
                    # A second line of the load ends on the same Return pin. It joins the
                    # line into the first contact, which the page draws once.
                    if at is not None:
                        first, into = switches[pin.pin]
                        beside, short = self.pen.tap(first, end + 1, "W", at.point)
                        level = self.pen.level(track, end, beside, at.point)
                        up = self.pen.upright(beside, first, track, at.point)
                        trails = extend(at.trails, level, up, short)
                        self.stamper.meet(trails, [Trail(frozenset({into}))])
                    continue
                contacts = self._contacts(line)
                if contacts and contacts[0].pins and contacts[0].pins[0]:
                    switches[pin.pin] = (track, contacts[0].pins[0][0].pin)
                for j, contact in enumerate(contacts):
                    # Every contact gets a glyph. A contact that the build left off the
                    # line gets no line into it and none out of it.
                    at = self._part(contact, (at,), track, end + 1 + j, "part")[0]
                    into = contact.pins[0] if contact.pins else ()
                    if at is not None and into:
                        # The wire that leaves the contact is not the wire that enters it, so look up
                        # the wire at this pin and skip the entering wire.
                        leaves = self.screws.wire_to(into[-1].pin, at.point, into[0].wire)
                        pin = replace(into[-1], wire=leaves)
                if at is not None and at.point is not None:
                    rail = rails.get(waiting.ret) if waiting.ret is not None else None
                    self._land(pin, at, waiting.ret, land, rail)
        return land, deepest + 1

    def _contacts(self, line: tuple[BuiltPinAt, ...]) -> tuple[BuiltPartRef, ...]:
        """Return the contacts that the Return pin at the end of *line* runs through.

        The value is empty when the line has no Return pin, and when the
        Return pin has no odd return.
        """
        switched = self.switched.get(line[-1].pin) if len(line) > 1 else None
        return () if switched is None else switched.contacts

    def _land(
        self, pin: BuiltPinAt, at: _At, ret: _Ret | None, land: int, rail: Trail | None
    ) -> None:
        """Draw the line from *pin*, at *at*, to where the build lands its wire.

        *pin* is the Return pin of a load, or the pin that the line leaves
        the last contact of an odd return at. *land* is the column that a
        line lands in, left of the right rails. *rail* is the trail that
        starts at the name of the right rail of *ret*.

        The line runs to the right rail of the block when the rail is on
        the pin's point and its name gives the screw that the wire lands
        on. When the wire lands on another terminal or core, the line draws
        it before the rail. That terminal stands once on a page, so a second
        line joins the line into it. A line whose wire lands on a screw
        that the page draws elsewhere, or on a pin of another part, ends at
        a name that gives the screw. So does a line on another point than
        the rail's.
        """
        point, track = at.point, at.track
        far = self.screws.far(pin.wire or self.screws.wire_to(pin.pin, point), pin.pin)
        if ret is not None and rail is not None and _same(point, ret.point):
            lane = land + 1 + ret.depth
            if far is None or far in ret.names or self.screws.text(far) is None:
                level = self.pen.level(track, at.column, lane, point)
                self._rail(ret, lane, track, point, extend(at.trails, level), rail)
                return
            cell = self.pen.find(far, land)
            if cell is not None:
                beside, short = self.pen.tap(cell[0], land, "W", point)
                level = self.pen.level(track, at.column, beside, point)
                up = self.pen.upright(beside, cell[0], track, point)
                self.stamper.meet(extend(at.trails, level, up, short), [Trail(frozenset({far}))])
                return
            if self.screws.terminal(far) and far not in self.ending and not self.pen.find(far):
                self._screw(far, point, track, land, at)
                level = self.pen.level(track, land, lane, point)
                self._rail(ret, lane, track, point, [Trail(frozenset({far}), ids(level))], rail)
                return
        screws = self.screws.lands((pin.pin,), pin.wire)
        name = self._number(point) or point or "?"
        text = ", ".join(self.screws.text(s) or s for s in screws)
        named = self._put_name(
            track, land, "return", f"{text} / {name}" if text else name, point, tuple(screws)
        )
        level = self.pen.level(track, at.column, land, point)
        self.stamper.meet(extend(at.trails, level), [named])

    def _rail(
        self,
        ret: _Ret,
        lane: int,
        track: int,
        point: str | None,
        trails: Sequence[Trail],
        rail: Trail,
    ) -> None:
        """Draw the right rail of *ret* in *lane* down to *track*, where *trails* land on it.

        The rail runs from the nearest track above that a line lands on,
        or from its name. The trails meet the name of the rail, and each
        line that landed on the rail before. `_ends` lands the lines in the
        order of their tracks, so each piece of the rail is drawn once, and a wire
        between two lines that land on it takes only the pieces between
        them.
        """
        landed = self.landed.setdefault(ret, {})
        if track in landed:
            root = landed[track][0]
        else:
            above = max((t for t in landed if t < track), default=None)
            start = ret.head if above is None else above
            line = self.pen.upright(lane, start, track, point)
            root = (*(landed[above][0] if above is not None else ()), *ids(line))
            landed[track] = (root, [])
        here = extend(trails, *root)
        self.stamper.meet(here, [rail])
        for _, before in sorted(landed.items()):
            self.stamper.meet(here, before[1])
        landed[track][1].extend(here)

    def _arrow(self, waiting: _Going, end: int) -> None:
        """Put the arrows of one name in column *end*, as one glyph with a line for each point."""
        name = waiting.name
        points = name.points or (None,)
        index = len(self.glyphs)
        # The name is an arrow when a block of another sheet starts from it.
        away = name.name is not None and self.starts.get(name.name, 0) > self.here.get(name.name, 0)
        kind: GlyphKind = "arrow" if away else "point"
        for i, point in enumerate(points):
            at = waiting.ats[i] if i < len(waiting.ats) else None
            joined = at is not None and _same(at.point, point)
            number = self._number(point) if joined else None
            cell = Cell("arrow" if away else "name", "", index, i, Port(None, point), number=number)
            self.pen.put(waiting.track + i, end, cell)
            if joined and at is not None:
                trails = self._join(at, waiting.track + i, end)
                self.stamper.meet(trails, [from_name(frozenset(), point, name.name or "")])
        self.glyphs.append(Glyph(kind, None, waiting.track, end, len(points), name.name or ""))

    # ── Stubs ──────────────────────────────────────────────────────────

    def _stubs(self) -> tuple[Stub, ...]:
        """Return a stub for each earth entry and for the Return pins of each device on the page.

        A device counts when a glyph of the page draws one of its parts
        and it is not drawn as a block. Each `.pin()` entry on an earth
        rail is one stub, for the pins that no cell draws. The Return pins
        that no part holds are one stub for each point that the build has
        them on (decisions #175). A stub hangs under the topmost glyph of
        its device whose symbol has a pin for it (`Glyph.stubs`). A device
        with no such glyph on the page has no stub here.
        """
        earth = {rail.name for rail in self.built.rails if rail.earth}
        drawn = {
            port.pin
            for cell in self.pen.glyphs.values()
            for port in (cell.w, cell.e)
            if port is not None and port.pin is not None
        }
        first: dict[tuple[str, str], int] = {}
        order = sorted(range(len(self.glyphs)), key=lambda i: (self.glyphs[i].track, i))
        for i in order:
            glyph = self.glyphs[i]
            if glyph.kind in ("part", "end", "source") and glyph.device is not None:
                for name in glyph.stubs:
                    first.setdefault((glyph.device, name), i)
        on: dict[str | None, list[tuple[str, tuple[str, ...]]]] = {}
        for wire in self.built.wires:
            on.setdefault(wire.point, []).append((wire.id, wire.drawn or (wire.start, wire.end)))

        def wire(pins: tuple[Port, ...], to: Port) -> str | None:
            """Return the smallest id of a wire on the point of *to* with an end at a pin of *pins*."""
            held = {port.pin for port in pins if port.pin}
            found = sorted(w for w, ends in on.get(to.point, ()) if held & set(ends))
            return found[0] if found else None

        found: list[Stub] = []
        for device in self.built.devices:
            if device.drawn_as == "block":
                continue
            earthed, returned = first.get((device.tag, "earth")), first.get((device.tag, "return"))
            for entry in device.pinned:
                if earthed is None:
                    break
                if not isinstance(entry.target, BuiltRailRef) or entry.target.name not in earth:
                    continue
                ports = self._ports(device.tag, entry.pins, device.points, drawn)
                if ports:
                    to = Port(None, self.rails.get(entry.target.name), (entry.target.name,))
                    found.append(Stub(earthed, "earth", ports, to, wire(ports, to)))
            if returned is None:
                continue
            returns = self._ports(device.tag, device.returns, device.points, drawn)
            for point in sorted({p.point for p in returns if p.point is not None}):
                ports = tuple(p for p in returns if p.point == point)
                screws = self.screws.lands([p.pin for p in ports if p.pin], None)
                to = Port(None, point, tuple(screws))
                found.append(Stub(returned, "return", ports, to, wire(ports, to)))
        return tuple(found)

    def _ports(
        self,
        tag: str,
        names: tuple[str, ...],
        points: dict[str, str | None],
        drawn: set[str],
    ) -> tuple[Port, ...]:
        """Return a port for each pin of *names* on device *tag* that no cell draws."""
        return tuple(
            Port(f"{tag}:{name}", points.get(name))
            for name in names
            if f"{tag}:{name}" not in drawn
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

    def _supply(self, ref: BuiltPartRef) -> BuiltPoint | None:
        """Return the named rail that the supply output *ref* is on, or None for any other part."""
        first = ref.pins[0][0] if ref.pins and len(ref.pins[0]) == 1 else None
        point = self.points.get(first.point) if first and first.point else None
        if point is not None and point.origin == "rail" and point.name:
            return point
        return None

    def _cell_pins(self, ref: BuiltPartRef) -> list[str]:
        """Return the pins that the cells of *ref* draw: the first and the last of each line.

        A bank lists each terminal that the build picked on it, and its
        cell draws the first.
        """
        strip = ref.device in self.strips or ref.part is None
        found: list[str] = []
        for line in ref.pins:
            found += [pin.pin for pin in (line[:1] if strip else (line[:1] + line[1:][-1:]))]
        return found

    def _through(self, ref: BuiltPartRef, line: tuple[BuiltPinAt, ...]) -> bool:
        """Say whether *line* runs through a part of a block device, in at one pin and out at another."""
        return ref.device in self.blocks and ref.part is not None and len(line) > 1

    def _sharing(self, ref: BuiltPartRef, line: tuple[BuiltPinAt, ...]) -> bool:
        """Say whether *line* of *ref* enters at a pin of `several` and the row brings a wire into it."""
        return self._through(ref, line) and line[0].pin in self.several and line[0].wire is not None

    def _drawn_above(self, ref: BuiltPartRef, line: tuple[BuiltPinAt, ...]) -> bool:
        """Say whether a row above draws the wire that *line* of *ref* brings into its first pin.

        Only a pin that the headers of several parts of a block device
        take a line in at counts (`several`). The walk meets the rows from
        the top down, so the first row that it meets with the wire draws it.
        """
        return self._sharing(ref, line) and (line[0].pin, line[0].wire) in self.brought

    def _symbol(self, ref: BuiltPartRef) -> str:
        if ref.device in self.strips or ref.part is None:
            return "terminal"
        return self.symbols.get((ref.device, ref.part), BOX)

    def _number(self, point: str | None) -> str | None:
        found = self.points.get(point) if point is not None else None
        return found.name if found is not None else None

    def _point_of(self, ref: _Ref) -> str | None:
        match ref:
            case BuiltRailRef():
                return self.rails.get(ref.name)
            case BuiltPointRef():
                return ref.points[0] if ref.points else None
            case BuiltPartRef():
                return ref.pins[0][0].point if ref.pins and ref.pins[0] else None

    def _ret_name(self, ref: _Ref, body: tuple[_Body, ...]) -> tuple[str, frozenset[str]]:
        """Return the name of the right rail that `ret=` names as *ref*, and the screws that it gives."""
        match ref:
            case BuiltRailRef():
                return ref.name, frozenset({ref.name})
            case BuiltPointRef():
                text = " ".join(t for t in (ref.name, self._number(self._point_of(ref))) if t)
                return text, frozenset()
            case BuiltPartRef():
                point = self._point_of(ref)
                name = self._number(point)
                if not name:
                    return ref.text, frozenset()
                return self.screws.rail(ref, point, name, body)


# The kind of `Range` that each kind of block, row and end is.
_KINDS: dict[str, Literal["block", "row", "end"]] = {
    "power": "block",
    "wire": "row",
    "load": "end",
    "sense": "end",
    "feed": "end",
}


def _standing(at: _At, pins: frozenset[str]) -> _At:
    """Return *at*, with each of its trails standing for *pins* too (`Trail.stands`)."""
    if not pins:
        return at
    return replace(at, trails=tuple(replace(t, stands=t.stands | pins) for t in at.trails))


def _lane(column: Column) -> Lane:
    """Return *column* as the pen orders it: a lane, or a column as a lane of its own."""
    return (column, 0, 0) if isinstance(column, int) else column


def _first(found: Box) -> BuiltPartRef | None:
    """Return the part that the lines enter *found* at, or None when they enter a name or a split."""
    while found.kind == "series" and found.boxes:
        found = found.boxes[0]
    if found.kind == "part" and isinstance(found.item, BuiltPartRef):
        return found.item
    return None


def _entry(found: Box, line: int) -> tuple[BuiltPartRef, tuple[BuiltPinAt, ...]] | None:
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
            if isinstance(ref, BuiltPartRef) and at < len(ref.pins):
                return ref, ref.pins[at]
            return None
        case _:
            return None


def _enters(found: Box, line: int) -> set[str]:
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
            return {point for branch in found.boxes for point in _enters(branch, line)}


def _again(line: object, source: object) -> bool:
    """Say whether *line* is a name to put for source number *source* of a block."""
    return isinstance(line, tuple) and line[0] == source


def _key(source: _Ref | _Pin, point: str | None) -> str:
    """Return the name that two blocks share a rail by: the rail's name, or the point of any other source."""
    return source.name if isinstance(source, BuiltRailRef) else f"point {point}"


def _rail_names(block: BuiltPower) -> tuple[str, ...] | None:
    """Return the names of the rails that *block* starts from, or None when it starts from anything else."""
    if all(isinstance(source, BuiltRailRef) for source in block.sources):
        return tuple(source.name for source in block.sources if isinstance(source, BuiltRailRef))
    return None


def _started(item: _Body) -> list[str]:
    """Return the `as` name of each point that a block in *item* starts from, at any depth."""
    if isinstance(item, BuiltEnd):
        return []
    found = [name for each in item.body for name in _started(each)]
    if isinstance(item, BuiltPower):
        found += [s.name for s in item.sources if isinstance(s, BuiltPointRef) and s.name]
    else:
        found += [name for each in item.items for name in _named(each)]
    return found


def _named(item: BuiltItem) -> list[str]:
    """Return the `as` names in a header item, at any depth."""
    match item:
        case BuiltPointRef():
            return [item.name] if item.name else []
        case BuiltBranches():
            return [name for each in item.items for name in _named(each)]
        case _:
            return []


def _ends(item: _Body) -> list[BuiltEnd]:
    """Return each load, sense and feed in *item*, at any depth."""
    if isinstance(item, BuiltEnd):
        return [item]
    return [end for each in item.body for end in _ends(each)]


def _rows(item: _Body) -> list[BuiltRow]:
    """Return each row in *item*, at any depth."""
    if isinstance(item, BuiltEnd):
        return []
    found = [row for each in item.body for row in _rows(each)]
    return [item, *found] if isinstance(item, BuiltRow) else found


def _parts(item: BuiltItem) -> list[BuiltPartRef]:
    """Return each part reference in a header item, at any depth."""
    match item:
        case BuiltPartRef():
            return [item]
        case BuiltLines():
            return list(item.places)
        case BuiltBranches():
            return [ref for each in item.items for ref in _parts(each)]
        case _:
            return []


def _pin_name(pin: str) -> str:
    return pin.partition(":")[2] or pin
