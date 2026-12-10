"""Cut the grid of a sheet into the pages that fit.

`cut(grid, built)` returns the pages of one sheet, each as a `Grid`. A
sheet that fits is one page, and that page is *grid* itself. `splice()`
makes the pages once the places of the cuts are known.

A cut runs between two tracks or between two columns. A page keeps every
cell of the sheet that stands on its tracks and columns, with the sides
that the cell has on the sheet. The cut adds only this:

- Where a line goes through a cut between two tracks, the page before the
  cut gets an arrow under the line, on a track of the kind "arrows" below
  its last track. The page after the cut gets a name over the line, on a
  track of the kind "names" above its first track.
- Where a line goes through a cut between two columns, the page before
  the cut gets an arrow at the end of the line, in a column of its own
  right of its last column. The page after the cut gets a name at the
  start of the line, in a column of its own left of its first column.

The arrow and the name stand for the point of the line, which
`ferrule.grid.nets` reads from the cells. Each of them names the page of
the other in `Glyph.page`. Both print the same text: the name of the
point's rail, the point's wire number, or the point's id when it has
neither. A cut that no line goes through adds nothing.

On a sheet that is cut both ways, every page beside a cut between two
tracks gets the track when a line goes through the cut on any of them.
The pages side by side then have the same tracks, and the name of a line
stands on the track of its arrow. The same holds for the columns of the
pages one below the other.

A sheet that is cut both ways makes one page for each piece, and
`Grid.piece` says which piece a page is. The pieces between two cuts of
the tracks follow each other from left to right, and then the pieces
below them follow. The first page keeps the sheet's number, and the
others print as 4.1, 4.2 and so on (decisions #156).

Where the tracks are cut
------------------------

A page ends only where a block, a row, a load, a sense or a feed starts
(`Grid.spans`). It never ends between the lines of a part or between the
branches of an `Or`. The blocks of the sheet go onto the pages in order,
by the rules of `ferrule.pages`:

- A block that fits below the blocks before it goes there.
- A block that does not fit there, and that fits on a page of its own,
  starts the next page.
- A block taller than a page starts below the blocks before it when one
  of the rows and ends in it fits there. The page ends after the last
  one that fits, and the rest of the block starts the next page. The
  rest then goes onto the pages by these rules, as a block does.
- When nothing in the block fits on an empty page, the page ends inside
  the first row of the block, by the same rule.
- A row whose body starts below its header can end at arrows below the
  header. It does when nothing of the first thing in its body fits below
  the header on an empty page. The body then starts the next page.
- A run of tracks that no rule can cut, and that is taller than a page,
  gets a page of its own and reaches past the foot of that page. `cut()`
  returns a `row-not-drawn` error that points at the row. The error is
  `block-too-tall` when the run holds no row.

Where the columns are cut
-------------------------

A sheet that is too wide ends its first page right of the last column of
symbols that fits. Every row that reaches past that column goes on at the
left of the next page. `cut()` returns a `row-too-wide` info for each such
row, which says to name a point in the row with `as`. A page that is
still too wide, because no column of symbols is left to cut after, gets
a `row-too-wide` error.

Sizes
-----

`Sizes` holds a few sizes in grid units, fitted to where
`ferrule.layout` breaks the sheets of Tumbler and of the drawings in the
tests. They are not the sizes of that layout, and they are not the sizes
that `ferrule.grid.place` gives a page:

- That layout places a row where its texts clear the texts of the row
  above. Here a row has one of a few sizes, by whether it and the row
  above end at a load.
- That layout can draw the load of a row on the next page, away from the
  row's header. Here the first load of a row stands on the header's
  track, and no cut can part them.

So a sheet of plain rows breaks where `ferrule.pages` breaks it, and
another sheet can break a row earlier or later. `tests/test_cut.py`
compares the two on every drawing and lists each one that differs, with
the cause.
"""

from __future__ import annotations

from bisect import bisect_right
from collections.abc import Sequence
from dataclasses import dataclass, replace
from itertools import pairwise
from typing import NamedTuple

from ferrule.built import BuiltProject
from ferrule.findings import Finding, Where, finding
from ferrule.grid.cells import (
    BACK,
    STEP,
    Cell,
    Glyph,
    Grid,
    Port,
    Side,
    Span,
    Track,
    cells_of,
    groups,
)
from ferrule.grid.nets import nets


@dataclass(frozen=True)
class Sizes:
    """The size of a page and of each kind of track and column, in grid units.

    `tall` is how far the lowest line of a page may stand below the top
    of the page, and `wide` is how far the last column may reach right
    of the first.

    `line` is how far a track of the kind "line" stands below the track
    before it. `row` says the same for the first track of a row below a
    row of one line, and `after` for one below a row of several lines.
    `load` is added when both rows end at a load of several lines or of
    two pins, because the texts under the load above need the room.
    `bare` is the size of a track of the kind "row" that holds no part
    and no screw, such as the arrows of a row's name. It is 0, because
    `ferrule.layout` prints those arrows on the lines of the row. `head`
    is how far the names of a block's rails stand below the track before
    them. `block` is the same for a block that starts in line with its
    rails.

    `top` says how far the first row of a page stands below the top of
    the page, and how far a row stands below the header over it. A header
    that starts a page stands at the top. `under` is the room under the
    last track of a page, for the texts of its parts and for the arrows
    of a cut. The room is the same with arrows and without, so a row that
    is added below a row never moves that row to the next page.

    `symbol` is the width of a column that holds a part, and `screw` is
    the width of one that holds a screw and no part. `label` is the width
    of a column whose widest cell is a name or an arrow at the start or
    the end of a level line. `lane` is the width of any other column that
    the sheet uses. A column that the sheet does not use has no width.
    """

    tall: int = 88
    wide: int = 180
    line: int = 2
    row: int = 7
    after: int = 8
    load: int = 2
    bare: int = 0
    head: int = 6
    block: int = 10
    top: int = 6
    under: int = 2
    symbol: int = 8
    screw: int = 4
    label: int = 2
    lane: int = 1


FIXED = Sizes()


@dataclass(frozen=True)
class Cut:
    """The pages of one sheet, and what the cut found.

    `pages` holds the grid of each page, in order. `tracks` holds the
    track of the sheet's grid that each cut between two tracks runs over,
    and `columns` holds the column that each cut between two columns runs
    left of. `findings` holds an error for each row or block that is
    taller than a page, an info for each row that a cut between two
    columns goes through, and an error for each page that is still too
    wide.
    """

    pages: tuple[Grid, ...]
    findings: tuple[Finding, ...] = ()
    tracks: tuple[int, ...] = ()
    columns: tuple[int, ...] = ()


def cut(grid: Grid, built: BuiltProject, sizes: Sizes = FIXED) -> Cut:
    """Return the pages of the sheet of *grid*, which `ferrule.grid.compose` made."""
    tracks, tall = _tracks(grid, sizes)
    columns, over = _columns(grid, sizes)
    if not tracks and not columns and not tall and not over:
        return Cut((grid,))
    pages = splice(grid, built, tracks, columns) if tracks or columns else (grid,)
    labels = _labels(grid, tracks, columns)
    found: list[Finding] = []
    for run in tall:
        span = _span(grid, run)
        band = bisect_right(tracks, run.first)
        label = labels[min(piece for piece in labels if piece[0] == band)]
        if span.kind == "row":
            found.append(
                finding(
                    "row-not-drawn",
                    Where(span.file, span.line),
                    problem=(
                        "this row is taller than a sheet, so it reaches past the foot of"
                        f" sheet {label}"
                    ),
                    hint="split the row into shorter rows, so that each one fits on a sheet",
                )
            )
        else:
            found.append(
                finding(
                    "block-too-tall",
                    Where(span.file, span.line),
                    problem=(
                        "the rails of this block, with the first load below them, are taller"
                        f" than a sheet, so they reach past the foot of sheet {label}"
                    ),
                    hint=(
                        "split the sources, or the load below them, into several power()"
                        " blocks, so that each one fits on a sheet"
                    ),
                )
            )
    hint = (
        "name a point in the row with `as`, and start a block from the name with power()."
        " Each of the two then fits on a sheet"
    )
    for span, track, column in _wide(grid, columns):
        band = bisect_right(tracks, track)
        here = labels[band, bisect_right(columns, column - 1)]
        there = labels[band, bisect_right(columns, column)]
        found.append(
            finding(
                "row-too-wide",
                Where(span.file, span.line),
                problem=(
                    f"this row is too wide for a sheet, so it goes on from sheet {here} to"
                    f" sheet {there}"
                ),
                hint=hint,
                level="info",
            )
        )
    for span, track, column in _past(grid, columns, over):
        label = labels[bisect_right(tracks, track), bisect_right(columns, column)]
        found.append(
            finding(
                "row-too-wide",
                Where(span.file, span.line),
                problem=(
                    "this row is too wide for a sheet, and it has no symbol that a sheet can"
                    f" end after, so it reaches past the right edge of sheet {label}"
                ),
                hint=hint,
            )
        )
    return Cut(pages, tuple(found), tuple(tracks), tuple(columns))


# ── The splice ─────────────────────────────────────────────────────────


@dataclass(frozen=True)
class _Through:
    """A line that goes through a cut, from the cell at (`track`, `column`) on side `side`.

    `point` is the point of the line, and `text` is what its arrow and
    its name print.
    """

    track: int
    column: int
    side: Side
    point: str | None
    text: str


def splice(
    grid: Grid, built: BuiltProject, tracks: Sequence[int] = (), columns: Sequence[int] = ()
) -> tuple[Grid, ...]:
    """Return the pages that the cuts over *tracks* and left of *columns* make of *grid*.

    Each track of *tracks* is the first track of a page, and each column
    of *columns* is the first column of a page. A piece with no cell of
    *grid* makes no page. The module docstring states what a cut adds.
    A cut must not run through a glyph.
    """
    bands = _pieces(len(grid.tracks), tracks)
    strips = _pieces(grid.columns, columns)
    tops = [top for top, _ in bands]
    lefts = [left for left, _ in strips]

    def piece(track: int, column: int) -> tuple[int, int]:
        return bisect_right(tops, track) - 1, bisect_right(lefts, column) - 1

    labels = _labels(grid, tracks, columns)
    through = _through(grid, built, set(tops[1:]), set(lefts[1:]))
    # The first track or column after each cut that a line goes through. Every piece beside
    # such a cut gets the track or the column, so that the pieces side by side keep their
    # tracks level, and the pieces one below the other keep their columns in line.
    down = {t.track + 1 for t in through if t.side == "S"}
    along = {t.column + 1 for t in through if t.side == "E"}
    # The cells, the glyphs and the cut lines of each piece.
    cells: dict[tuple[int, int], dict[tuple[int, int], Cell]] = {at: {} for at in labels}
    for (track, column), cell in grid.cells.items():
        cells[piece(track, column)][track, column] = cell
    glyphs: dict[tuple[int, int], list[int]] = {at: [] for at in labels}
    for index, glyph in enumerate(grid.glyphs):
        on = {piece(t, c) for t, c in cells_of(glyph) if (t, c) in grid.cells}
        if len(on) > 1:
            raise ValueError(f"a cut runs through {glyph.kind} {glyph.text}")
        for at in on:
            glyphs[at].append(index)
    leaves: dict[tuple[int, int], list[_Through]] = {at: [] for at in labels}
    enters: dict[tuple[int, int], list[_Through]] = {at: [] for at in labels}
    for line in sorted(through, key=lambda t: (t.track, t.column, t.side)):
        step = STEP[line.side]
        leaves[piece(line.track, line.column)].append(line)
        enters[piece(line.track + step[0], line.column + step[1])].append(line)
    pages: list[Grid] = []
    for (i, j), label in sorted(labels.items()):
        (top, foot), (left, right) = bands[i], strips[j]
        dt = (1 if top in down else 0) - top
        dc = (1 if left in along else 0) - left
        moved = {index: k for k, index in enumerate(glyphs[i, j])}
        drawn = [
            replace(glyph, track=glyph.track + dt, column=glyph.column + dc)
            for glyph in (grid.glyphs[index] for index in glyphs[i, j])
        ]
        page: dict[tuple[int, int], Cell] = {}
        for (track, column), cell in cells[i, j].items():
            if cell.glyph is not None:
                cell = replace(cell, glyph=moved[cell.glyph])
            page[track + dt, column + dc] = cell
        for line in leaves[i, j]:
            # The line leaves this page, and it goes on in the piece below or beside.
            step = STEP[line.side]
            at = (line.track + step[0] + dt, line.column + step[1] + dc)
            other = labels[(i + 1, j) if line.side == "S" else (i, j + 1)]
            page[at] = Cell("arrow", BACK[line.side], len(drawn), 0, Port(None, line.point))
            drawn.append(Glyph("onward", None, at[0], at[1], 1, line.text, page=other))
        for line in enters[i, j]:
            at = (line.track + dt, line.column + dc)
            other = labels[(i - 1, j) if line.side == "S" else (i, j - 1)]
            page[at] = Cell("name", line.side, len(drawn), 0, Port(None, line.point))
            drawn.append(Glyph("from", None, at[0], at[1], 1, line.text, page=other))
        kinds = list(grid.tracks[top:foot])
        if top in down:
            kinds.insert(0, Track("names"))
        if foot in down:
            kinds.append(Track("arrows"))
        width = right + dc + (1 if right in along else 0)
        pages.append(
            Grid(
                label=label,
                title=grid.title,
                tracks=tuple(kinds),
                columns=width,
                cells=page,
                glyphs=tuple(drawn),
                end=grid.end + dc if left <= grid.end < right else width - 1,
                stubs=tuple(
                    replace(stub, glyph=moved[stub.glyph])
                    for stub in grid.stubs
                    if stub.glyph in moved
                ),
                problems=tuple(
                    replace(p, track=p.track + dt, column=p.column + dc)
                    for p in grid.problems
                    if piece(p.track, p.column) == (i, j)
                ),
                piece=(i, j),
            )
        )
    return tuple(pages)


def _pieces(size: int, cuts: Sequence[int]) -> list[tuple[int, int]]:
    """Return each piece that *cuts* make of *size* tracks or columns: its first one, and the one after its last."""
    starts = sorted({0, *(c for c in cuts if 0 < c < size)})
    return list(zip(starts, [*starts[1:], size], strict=True))


def _labels(
    grid: Grid, tracks: Sequence[int], columns: Sequence[int]
) -> dict[tuple[int, int], str]:
    """Return the label of the page of each piece of *grid* that holds a cell.

    A piece is named by its place among the pieces of tracks, and then
    among the pieces of columns.
    """
    tops, lefts = sorted({0, *tracks}), sorted({0, *columns})
    used = {(bisect_right(tops, t) - 1, bisect_right(lefts, c) - 1) for t, c in grid.cells}
    used.add((0, 0))
    return {piece: f"{grid.label}.{k}" if k else grid.label for k, piece in enumerate(sorted(used))}


def _through(
    grid: Grid, built: BuiltProject | None, tracks: set[int], columns: set[int]
) -> list[_Through]:
    """Return each line of *grid* that goes through a cut over one of *tracks* or left of one of *columns*.

    A line goes through a cut when a cell before the cut has the side
    toward it open, and the cell after the cut has the facing side open.
    The point of the line is the point of its net. The text is the name
    of the point's rail, or else the point's wire number, or else its id.
    A line of no point prints the first pin of its net. *built* can be
    None when the caller reads no text.
    """
    names: dict[str, str] = {}
    if built is not None:
        names = {p.id: (p.rails[0] if p.rails else p.name) or p.id for p in built.points}
    point: dict[tuple[int, int, str], str | None] = {}
    text: dict[tuple[int, int, str], str] = {}
    for net in nets(grid):
        on = min(net.points, default=None)
        pins = sorted(p.pin for p in net.ports if p.pin is not None)
        said = names.get(on, on) if on is not None else pins[0] if pins else "?"
        for node in net.nodes:
            point[node] = on
            text[node] = said
    found: list[_Through] = []
    for (track, column), cell in sorted(grid.cells.items()):
        sides: list[Side] = []
        if track + 1 in tracks:
            sides.append("S")
        if column + 1 in columns:
            sides.append("E")
        for side in sides:
            step = STEP[side]
            far = grid.cells.get((track + step[0], column + step[1]))
            if far is None or not any(BACK[side] in group for group in groups(far)):
                continue
            for group in groups(cell):
                if side in group:
                    node = (track, column, group)
                    found.append(_Through(track, column, side, point.get(node), text[node]))
    return found


# ── Where the tracks are cut ───────────────────────────────────────────


class Run(NamedTuple):
    """A run of tracks that goes onto one page when it fits.

    The run starts at track `first` and ends before track `stop`. It is
    a span of `Grid.spans` or the rest of one, and `depth` is the depth
    of that span.
    """

    first: int
    stop: int
    depth: int


@dataclass(frozen=True)
class _Split:
    """Where a page ends inside a run, and what follows.

    The page ends before track `stop`. `rest` holds the runs that go onto
    the next pages. `tall` is the run on the page that is taller than a
    page, when the page holds one.
    """

    stop: int
    rest: tuple[Run, ...] = ()
    tall: Run | None = None


class _Heights:
    """How far each track of a sheet stands below the track before it, by `Sizes`."""

    def __init__(self, grid: Grid, sizes: Sizes) -> None:
        self.grid = grid
        self.sizes = sizes
        symbols: set[int] = set()
        loads: set[int] = set()
        for (track, _), cell in grid.cells.items():
            if cell.token in ("part", "screw"):
                symbols.add(track)
            glyph = None if cell.glyph is None else grid.glyphs[cell.glyph]
            if glyph is not None and glyph.kind == "end":
                if glyph.lines > 1 or any(e for _, e in glyph.pins):
                    loads.add(glyph.track)
        # The first track of the part or the row that each track is a line of.
        start = 0
        self.gaps: list[int] = []
        for t, track in enumerate(grid.tracks):
            above = start
            if track.kind != "line":
                start = t
            loaded = sizes.load if above in loads else 0
            match track.kind:
                case "line":
                    gap = sizes.line
                case "head":
                    gap = sizes.head + loaded
                case "block":
                    gap = sizes.block + loaded
                case _ if t and grid.tracks[t - 1].kind == "head":
                    gap = sizes.top
                case _ if t not in symbols:
                    gap = sizes.bare
                case _:
                    gap = sizes.row if above == t - 1 else sizes.after
                    gap += loaded if t in loads else 0
            self.gaps.append(gap)

    def fits(self, first: int, stop: int) -> bool:
        """Say whether the tracks from *first* up to *stop* fit on one page."""
        tall = 0 if self.grid.tracks[first].kind == "head" else self.sizes.top
        tall += sum(self.gaps[first + 1 : stop])
        return tall + self.sizes.under <= self.sizes.tall


def _parts(spans: Sequence[Span], run: Run) -> tuple[list[Run], bool]:
    """Return the runs that *run* breaks into, and whether the first of them is a header alone.

    The runs are those of the spans one level deeper. When only one span
    is there, they are the runs inside it, and so on down. The tracks
    over the first span go with it. When the spans are the body of a row
    and they start below the row's header, the header is a run of its
    own, so that the row can end at arrows below it.
    """
    first, stop, depth = run
    deepest = max((span.depth for span in spans), default=0)
    while depth < deepest:
        depth += 1
        inside = [s for s in spans if s.depth == depth and first <= s.track < stop]
        starts = sorted({span.track for span in inside})
        if not starts:
            continue
        over = [s for s in spans if s.depth == depth - 1 and s.track <= starts[0] < s.stop]
        rows = [span for span in over if span.kind == "row" and span.track < starts[0]]
        header = first < starts[0] and bool(rows)
        bounds = [first, *starts[0 if header else 1 :], stop]
        if len(bounds) > 2:
            return [Run(a, b, depth) for a, b in pairwise(bounds)], header
    return [run], False


def _split(
    spans: Sequence[Span], heights: _Heights, run: Run, start: int, empty: bool
) -> _Split | None:
    """Return where the page that starts at track *start* ends inside *run*.

    The value is None when nothing of *run* fits below what the page
    holds, so that *run* starts the next page. *empty* says whether the
    page holds nothing yet. The module docstring states the rules.
    """
    runs, header = _parts(spans, run)
    if len(runs) == 1:
        return _Split(run.stop, tall=run) if empty else None
    inner = runs[0].depth
    # The runs that must fit before the page can end: none, or the header of a row.
    least = 1 if header else 0
    if header and not heights.fits(start, runs[0].stop):
        return _Split(run.stop, tall=run) if empty else None
    fit = least
    while fit < len(runs) and heights.fits(start, runs[fit].stop):
        fit += 1
    if fit == len(runs):
        return _Split(run.stop)
    rest = Run(runs[fit].first, run.stop, inner - 1)
    if fit > least:
        return _Split(runs[fit - 1].stop, (rest,))
    if not empty:
        return None
    found = _split(spans, heights, runs[least], start, True)
    assert found is not None
    after = (Run(runs[least + 1].first, run.stop, inner - 1),) if least + 1 < len(runs) else ()
    if header and found.tall is not None:
        # Nothing of the body fits below the header, so the row ends at arrows below it.
        return _Split(runs[0].stop, (rest,))
    return _Split(found.stop, (*found.rest, *after), found.tall)


def _tracks(grid: Grid, sizes: Sizes) -> tuple[list[int], list[Run]]:
    """Return the first track of each page after the first, and each run of tracks taller than a page.

    The module docstring states the rules.
    """
    heights = _Heights(grid, sizes)
    count = len(grid.tracks)
    cuts: list[int] = []
    tall: list[Run] = []
    start = 0
    seen: tuple[int, int] | None = None
    queue = [Run(span.track, span.stop, 0) for span in grid.spans if span.depth == 0]
    while queue:
        # Each pass takes a run off the queue or starts a page further down.
        assert (start, len(queue)) != seen, f"the cut of sheet {grid.label} makes no progress"
        seen = (start, len(queue))
        run = queue.pop(0)
        if heights.fits(start, run.stop):
            continue
        if run.first > start and heights.fits(run.first, run.stop):
            cuts.append(run.first)
            start = run.first
            continue
        found = _split(grid.spans, heights, run, start, run.first == start)
        if found is None:
            cuts.append(run.first)
            start = run.first
            queue.insert(0, run)
            continue
        if found.tall is not None:
            tall.append(found.tall)
        if found.stop < count:
            cuts.append(found.stop)
            start = found.stop
        queue[0:0] = found.rest
    return cuts, tall


def _span(grid: Grid, run: Run) -> Span:
    """Return the span that the finding for *run* points at.

    It is the outermost row that starts on the tracks of *run*, or the
    outermost span when no row starts there.
    """
    inside = [span for span in grid.spans if run.first <= span.track < run.stop]
    rows = [span for span in inside if span.kind == "row"]
    return min(rows or inside, key=lambda span: (span.depth, span.track))


# ── Where the columns are cut ──────────────────────────────────────────


def _columns(grid: Grid, sizes: Sizes) -> tuple[list[int], list[int]]:
    """Return the first column of each page after the first, and of each page that is too wide.

    A page may end right of a column that holds a part or a screw, and
    left of the column where the rows end. Each page ends right of the
    last such column that fits. When none fits, it ends right of the
    first one, and it is too wide. So is a last page that no such column
    is left to cut.
    """
    widths = [0] * grid.columns
    stops: set[int] = set()
    for (_, column), cell in grid.cells.items():
        if cell.token == "part":
            wide = sizes.symbol
        elif cell.token == "screw":
            wide = sizes.screw
        elif cell.token in ("name", "arrow") and ("W" in cell.sides or "E" in cell.sides):
            wide = sizes.label
        else:
            wide = sizes.lane
        widths[column] = max(widths[column], wide)
        if cell.token in ("part", "screw") and column < grid.end:
            stops.add(column + 1)
    for glyph in grid.glyphs:
        if glyph.across:
            stops -= set(range(glyph.column + 1, glyph.column + glyph.lines))
    cuts: list[int] = []
    over: list[int] = []
    start = 0
    # A page has a column for the names of a cut on its left, and one for its arrows.
    while sum(widths[start:]) + (sizes.label if start else 0) > sizes.wide:
        ahead = sorted(stop for stop in stops if stop > start)
        room = sizes.wide - sizes.label - (sizes.label if start else 0)
        fit = [stop for stop in ahead if sum(widths[start:stop]) <= room]
        if not fit:
            over.append(start)
        if not ahead:
            break
        start = fit[-1] if fit else ahead[0]
        cuts.append(start)
    return cuts, over


def _row(grid: Grid, track: int) -> Span | None:
    """Return the innermost row that holds *track*, or the innermost span when no row holds it."""
    holds = [span for span in grid.spans if span.track <= track < span.stop]
    rows = [span for span in holds if span.kind == "row"] or holds
    return max(rows, key=lambda span: (span.depth, span.track), default=None)


def _wide(grid: Grid, columns: Sequence[int]) -> list[tuple[Span, int, int]]:
    """Return each row that a cut left of one of *columns* goes through, once for each cut.

    The value holds the row, the track of its line and the column of the
    cut.
    """
    found: dict[tuple[str, int, int], tuple[Span, int, int]] = {}
    for line in _through(grid, None, set(), set(columns)):
        span = _row(grid, line.track)
        if span is not None:
            key = (span.file, span.line, line.column + 1)
            found.setdefault(key, (span, line.track, line.column + 1))
    return [found[key] for key in sorted(found)]


def _past(grid: Grid, columns: Sequence[int], over: Sequence[int]) -> list[tuple[Span, int, int]]:
    """Return the row that reaches furthest right on each page that starts at a column of *over*.

    The value holds the row, the track of its last cell and the first
    column of the page.
    """
    found: list[tuple[Span, int, int]] = []
    for left in over:
        right = min((c for c in columns if c > left), default=grid.columns)
        inside = [(column, -track) for track, column in grid.cells if left <= column < right]
        if not inside:
            continue
        track = -max(inside)[1]
        span = _row(grid, track)
        if span is not None:
            found.append((span, track, left))
    return found
