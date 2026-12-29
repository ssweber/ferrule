"""Cut the grid of a sheet into the pages that fit.

`cut(grid, built, over)` returns the pages of one sheet, each as a
`Grid`. A sheet that fits is one page, which is *grid*. `splice()` makes
the pages once the places of the cuts are known.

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

The arrow and the name stand for the point of the line, and they carry
the line's link (`Grid.link`): the point and the wires that the composer
wrote on the link that the cut goes through. The name owns that link on
its page, and on the page before the cut the cell before the cut still
owns it. Each of them names the
page of the other in `Glyph.page`. Both print the same text: the name of
the point's rail, the point's wire number, or the point's id when it has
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
others print as 4.1, 4.2 and so on.

When a page fits
----------------

The cut has no sizes of its own. It makes a page and asks *over*, the
measure of the caller, whether the page reaches past its frame along its
rows or across them. `ferrule.grid.sheet.measure` places the page with
`ferrule.grid.place` and compares the placed page with the frame of the
style. The page has the arrows and the names that the cut adds, and each
of them prints the number of the page at the other end of its line. So
the measure reads the page as it is drawn, with its wrapped texts and
its wire numbers, level or upright.

The cut asks about each page once. It keeps the answer for a page that
it makes again.

Where the tracks are cut
------------------------

An end is a load, a sense or a feed. A page ends only where a block, a
row or an end starts (`Grid.ranges`). It never ends between the lines of
a part or between the branches of an `Or`. It can end between the lines
of a span, which are rows, and each page then draws the span's lines on
its tracks as a span of its own, or as a part when one line is left.
`split()` makes those pieces, and it is the one place
that says which glyph splits and how. The cut asks it before it ends a
page, so a page never ends inside a glyph that cannot split. The cut
takes no line away. A pin of a block device that the composer draws
once on the sheet stays on the one page that holds its cell.

The blocks of the sheet go onto the pages in the order of the file, by
the rules below. No page is balanced against another. The 13 published
packages that ferrule was compared with, about 85 pages of them, break
between whole circuits, and none of them balances its pages.

1. A block that fits below the blocks before it goes there. A block that
   does not fit there, and that fits on a page of its own, starts the
   next page. So a block that fits on a page is never split.
2. A block that fits on no page breaks at its boundaries. A boundary is
   where a nested `power()` block starts, where what follows a nested
   block starts, and where a child of a block or a row starts whose
   `Group`s share none with those of the nearest child before it that
   draws a group (`Range.groups`). So a row with no group between two
   groups keeps the boundary. The boundaries come from the block tree
   of `Grid.ranges`, and the cut reads no place of a glyph to find one.
   The block breaks at the boundaries of the smallest depth inside it,
   which are the largest. The pieces between them go onto the pages as
   blocks do in rule 1, so they make the fewest pieces. A piece that
   fits on no page breaks the same way at the boundaries inside it.
3. A block or a piece that fits on no page, and that holds no boundary,
   breaks between its rows and ends, in the same way: at the starts of
   the rows and the ends of the smallest depth inside it first, and
   deeper only inside a piece that still fits on no page. The
   innermost block or row that holds both sides of a break gets
   the warning `block-split-between-rows`, one for all its breaks. It
   lists the pages, speaks of the rows between boundaries when the
   block or the row holds one, and names the child to split at. The
   warning speaks only of the rows that the author wrote. The free pins
   of a ZIPLink cable (`BuiltProject.free_pins`) stand on rows that
   ferrule adds. So a block or a piece that would fit on a page without
   them gets no warning (`_Tracks.padded`), and each page draws its part
   of the capsule with the cable's tag. In any other, a page that starts
   at a free pin counts as a break before the author's next row.
4. No page ends after the heading of a block or a row alone, or after
   the heading of a block and its first row or end alone. A boundary or
   a row there is no place to end. Only a piece that fits on no page
   and that holds no other place breaks there, and never after the
   heading of a block alone. A ground row that stands close under its
   motor is in the range of the motor's block, and a page can end before
   it. So the two stay on one page when they fit there. When they do not,
   the ground row starts the next page.
5. A run of tracks that no rule can cut, and that does not fit on a
   page, gets a page of its own and reaches past the frame of that page.
   When the page is too long across its rows, `cut()` returns a
   `row-not-drawn` error that points at the row. The error is
   `block-too-tall` when the run holds no row. The cut then runs again
   without the texts of `comment()`. An error that this second cut does not
   have is caused by a comment, and it names the comment and the page.

Every page that ends before the end of the sheet gets an arrow at its
foot under each line that goes on below it. A page that runs on past
the end of a piece can have fewer of those arrows, and the last page of
the sheet has none. So a page that is too long when it ends with a piece
can fit when it runs on further. The cut puts a piece below the tracks
before it when that page fits up to the end of the piece, up to the end
of any piece or block that holds it, or up to the end of the sheet. It
starts the next page at the piece when the page from there fits by the
same test. The cut does not try the end of a later piece beside it in
the same block. It assumes that the arrows that make the shorter page
too long are those of lines that go on past that end too, such as the
rails.

So each page fits, or a finding names what reaches past its frame.
`Cut.refused` names, for each cut between two tracks, the track that the
page before the cut would end before with the next block, piece, row or
end. The page that ends there does not fit.

A row's first load stands on the track of the row's header, so no cut
between two tracks parts the two.

Where the columns are cut
-------------------------

A cut between two columns sends each row that it goes through on to
another page, so the cut makes one only for a row that fits on no page
otherwise. The pages one below the other have the same columns, so the
columns are cut for the whole sheet.

A page may end right of a column that holds a part or a screw, and left
of the column where the rows end. Every row that reaches past the cut
goes on at the left of the next page. `cut()` returns a `row-too-wide`
info for each such row, which says to name a point in the row with `as`.
A page that is too long along its rows, and that has no such column to
end after, reaches past its frame, and `cut()` returns a `row-too-wide`
error for it.

The order of the steps
----------------------

The arrows and the names of a cut take room, and that room can move a
cut. The steps run in an order that ends:

1. Ask about the sheet. When it fits, it is the one page.
2. Cut the tracks, from the top down, with the columns cut so far, which
   are none at first. Each test asks about a page from the last cut to a
   track further down. A page that is too long either way does not fit,
   so a page can end early to stay narrow.
3. Find the pages of step 2 that are too long along their rows and that
   hold a column that a page may end after. When there are none, the
   pages of step 2 are the pages of the sheet.
4. Otherwise cut the columns of each such page, from left to right, and
   keep every cut made before. A page may end right of a column when the
   columns from the last cut up to it fit with the tracks of each page
   of step 2. The arrows and the names there print the longest number
   that a page of the sheet can have, because no number is known yet.
   When each such test fits, the page ends right of the last column that
   it may end after. Then go back to step 2.

Step 2 can put two rows on separate pages only because they are too long along
their rows, and a cut between two columns takes care of that. So step 4 reads
the pages that step 2 would make if a page could have any length along its
rows. It then chooses one column for all the rows that fit beside each other.

Step 4 adds a cut each time, and it never takes one away. A sheet has
only so many columns that a page may end after, so the steps end. They
end only at step 3, so no page of the sheet is too long along its rows
while it holds a column that it may end after.

A test in step 2 knows the number of each page above the page and beside
it. On a sheet whose columns are not cut, it knows the number of the
page below too. On a sheet whose columns are cut, a piece that holds no
cell makes no page, so the number of the page below depends on where the
pages below end. The test then asks about the page once for each number
that the page below can get, and the page fits when it fits each time.

No step reads the order of the cells or of the glyphs of the grid.
"""

from __future__ import annotations

from bisect import bisect_left, bisect_right
from collections import Counter
from collections.abc import Iterable, Iterator, Mapping, Sequence, Set
from dataclasses import dataclass, replace
from itertools import chain, pairwise
from typing import TYPE_CHECKING, Literal, NamedTuple, Protocol, assert_never

from ferrule.built import BuiltProject
from ferrule.findings import Finding, Where, finding
from ferrule.grid.cells import (
    BACK,
    CAPSULES,
    STEP,
    Cell,
    Glyph,
    Grid,
    Link,
    Port,
    Range,
    Side,
    Track,
    cells_of,
    goes_on,
    groups,
    renumbered,
)

if TYPE_CHECKING:
    from ferrule.ids import NodeId, WireId


class Edge(NamedTuple):
    """A side of the sheet that a page reaches past.

    `more` is "wider" or "taller", and `larger` says whether ferrule has a
    sheet that is longer that way. `boxes` says whether the box of a device
    takes some of the room.
    """

    more: str
    larger: bool
    boxes: bool = False

    def hint(self, way: str = "") -> str:
        """Return *way*, the move of a box and the larger sheet as one hint."""
        box = "list the device in the `show=` of another sheet" if self.boxes else ""
        paper = f"choose a {self.more} sheet with `sheet_size` or `sheet_layout` in ferrule.toml"
        found = [each for each in (way, box, paper if self.larger else "") if each]
        return ", or ".join(found) or f"ferrule has no {self.more} sheet"


class Over(NamedTuple):
    """How a page reaches past its frame along its rows, and how it does across them. None says that it fits.

    A quick answer of a `Measure` tells only whether the page fits. When
    it says that the page does not fit, one side has an `Edge`, and the other
    side can be None although the page reaches past its frame there too.
    """

    along: Edge | None
    across: Edge | None


class Measure(Protocol):
    """Says whether a page reaches past its frame along its rows, and whether it does across them.

    With *quick*, the measure may stop as soon as it finds that the page
    reaches past its frame on one side, and it then says nothing sure of
    the other side. A quick answer that says the page fits is the whole
    answer.
    """

    def __call__(self, page: Grid, /, quick: bool = False) -> Over: ...


@dataclass(frozen=True)
class Cut:
    """The pages of one sheet, and what the cut found.

    `pages` holds the grid of each page, in order. `tracks` holds the
    track of the sheet's grid that each cut between two tracks runs over,
    and `columns` holds the column that each cut between two columns runs
    left of. `findings` holds an error for each row or block that is too
    long for a page across its rows, an info for each row that a cut
    between two columns goes through, and an error for each page that is
    still too long along its rows.

    `refused` holds one entry for each track of `tracks`: the track that
    the page before that cut would end before with one more block, row
    or end. That longer page does not fit. The entry is None when the
    page before the cut holds a run that no rule can cut, which reaches
    past the frame.
    """

    pages: tuple[Grid, ...]
    findings: tuple[Finding, ...] = ()
    tracks: tuple[int, ...] = ()
    columns: tuple[int, ...] = ()
    refused: tuple[int | None, ...] = ()


def cut(grid: Grid, built: BuiltProject, over: Measure) -> Cut:
    """Return the pages of the sheet of *grid*, which `ferrule.grid.compose` made.

    *over* says whether a page reaches past its frame, and
    `ferrule.grid.sheet.measure` makes one. It must give the same answer
    for the same page each time.
    """
    over = kept(over)
    if not any(over(grid)):
        return Cut((grid,))
    splicer = _Splicer(grid, built)
    stops = _stops(grid)
    free = _free_tracks(grid, built)
    written = _without(grid, free) if free else None
    columns: list[int] = []
    while True:
        author = _Pager(written, _Splicer(written, built), over, columns) if written else None
        found = _Tracker(grid, _Pager(grid, splicer, over, columns), free, author).tracks()
        pages = _splice(splicer, found.cuts, columns) if found.cuts or columns else (grid,)
        wide = {page.piece[1] for page in pages if over(page).along}
        if not wide:
            break
        beside = _Tracker(grid, _Pager(grid, splicer, _across(over), columns)).tracks().cuts
        more = _columns(grid, splicer, over, stops, beside, columns, wide)
        if more == columns:
            break
        # Each pass adds a cut between two columns, and a sheet has only so many places for one.
        assert set(more) > set(columns), f"the cut of sheet {grid.label} makes no progress"
        columns = more
    errors = _errors(grid, pages, over, found, columns)
    if errors and (said := _said(grid)):
        bare = cut(_unsaid(grid, said), built, over)
        own = {(f.code, f.where) for f in bare.findings if f.level == "error"}
        errors = [
            (f if (f.code, f.where) in own else _comments_blamed(f, page, grid, over), page)
            for f, page in errors
        ]
    # A name in a row does not help when a part of the row fits on no page.
    failed = {(f.code, f.where): f.hint for f, _ in errors}
    rest = _findings(grid, found, columns, free)
    rest = (f.hinted(failed[at]) if (at := (f.code, f.where)) in failed else f for f in rest)
    findings = (*(f for f, _ in errors), *rest)
    return Cut(pages, findings, tuple(found.cuts), tuple(columns), tuple(found.refused))


def _across(over: Measure) -> Measure:
    """Return *over* as a measure that lets a page be any size along its rows."""

    def across(page: Grid, /, quick: bool = False) -> Over:
        return Over(None, over(page).across)

    return across


def kept(over: Measure) -> Measure:
    """Return *over* as a measure that asks about each page once, or twice when a quick answer comes first.

    A quick answer that the page does not fit serves the later quick
    questions about that page. A later whole question asks *over* again.
    """
    # The whole answers. A quick answer that says the page fits is whole too, so it goes here.
    known: dict[object, Over] = {}
    # The quick answers that say the page does not fit.
    past: dict[object, Over] = {}

    def kept(page: Grid, quick: bool = False) -> Over:
        # The key holds what a page draws. It also holds the ranges, because the width of a
        # comment depends on them. `title`, `piece` and `problems` are left out:
        # the title is the same on every page of a sheet, and no size depends on the
        # other two.
        key = (
            page.label,
            page.tracks,
            page.columns,
            page.end,
            page.glyphs,
            page.stubs,
            page.ranges,
            tuple(sorted(page.cells.items())),
        )
        # A tuple does not keep its hash, and the key holds every cell of the page. So each
        # dict is asked once, with `get()`.
        found = known.get(key)
        if found is None and quick:
            found = past.get(key)
        if found is not None:
            return found
        found = over(page, quick)
        if quick and any(found):
            past[key] = found
        else:
            known[key] = found
        return found

    return kept


_NAME_A_POINT = "name a point in the row with `as`, and start a block from the name with power()"


def _errors(
    grid: Grid, pages: Sequence[Grid], over: Measure, found: _Tracks, columns: Sequence[int]
) -> list[tuple[Finding, Grid]]:
    """Return the error for each page of *pages* that reaches past its frame, with that page."""
    labels = _labels(grid, found.cuts, columns)
    errors: list[tuple[Finding, Grid]] = []
    bands = _pieces(len(grid.tracks), found.cuts)
    strips = _pieces(grid.columns, columns)
    high: set[int] = set()
    for page in pages:
        along, across = over(page)
        band, strip = page.piece
        (top, foot), (left, right) = bands[band], strips[strip]
        if across and band not in high:
            # The finding names the first page of the pages side by side, once.
            high.add(band)
            run = next((r for r in found.tall if top <= r.first < foot), Run(top, foot))
            first = labels[min(piece for piece in labels if piece[0] == band)]
            errors.append((_too_tall(grid, run, first, across), page))
        if along:
            stretch = _furthest(grid, top, foot, left, right)
            if stretch is not None:
                # No symbol can end the page, so a name in the row would not help.
                error = finding(
                    "row-too-wide",
                    Where(stretch.file, stretch.line),
                    problem=(
                        "this row has a stretch with no symbol that a sheet can end"
                        f" after, and not all of the stretch fits on sheet {page.label}. {_BESIDE}"
                    ),
                    hint=along.hint("make the texts of the row shorter"),
                )
                errors.append((error, page))
    return errors


def _findings(
    grid: Grid, found: _Tracks, columns: Sequence[int], free: Set[int]
) -> tuple[Finding, ...]:
    """Return the warning for each block or row that breaks between rows, and the info for each row that a cut between two columns goes through.

    *free* holds the tracks of the free pins of ZIPLink cables. A warning
    about a split names only the pages and the lines of the author's rows
    around it.
    """
    labels = _labels(grid, found.cuts, columns)
    findings: list[Finding] = []
    if found.between:
        usable = {t for t, b in _breaks(grid).items() if b.boundary and not b.orphan}
        held: dict[Range, list[_Split]] = {}
        spared: dict[str, list[tuple[int, str, str]]] = {}
        spares = _spare_tracks(grid)
        added = free | spares.keys()
        for piece, track in found.between:
            before, after = track - 1, track
            if track not in spares:
                if piece in found.padded:
                    continue
                # The author's rows around the break, past the rows that ferrule added.
                while before in added:
                    before -= 1
                while after in added:
                    after += 1
                if after >= piece.stop:
                    continue
            here, there = (
                labels[min(p for p in labels if p[0] == bisect_right(found.cuts, t))]
                for t in (before, after)
            )
            if track in spares:
                spared.setdefault(spares[track], []).append((track, here, there))
            elif (cut := (piece, after, here, there)) not in (
                cuts := held.setdefault(_holder(grid, after), [])
            ):
                cuts.append(cut)
        findings += [_between(grid, holder, cuts, usable) for holder, cuts in held.items()]
        findings += [_spares_split(grid, tag, cuts) for tag, cuts in spared.items()]
    for stretch, track, column in _wide(grid, columns):
        band = bisect_right(found.cuts, track)
        here = labels[band, bisect_right(columns, column - 1)]
        there = labels[band, bisect_right(columns, column)]
        findings.append(
            finding(
                "row-too-wide",
                Where(stretch.file, stretch.line),
                problem=(
                    f"this row is too long for the room on sheet {here}, so it goes on to"
                    f" sheet {there}"
                ),
                hint=_NAME_A_POINT,
                level="info",
            )
        )
    return tuple(findings)


def _said(grid: Grid) -> list[tuple[int, str]]:
    """Return the text of each `comment()` that *grid* prints, with its track, from the top down."""
    return [
        (track, text)
        for (track, _), cell in sorted(grid.cells.items())
        for text in cell.comments
        if text.strip()
    ]


def _unsaid(grid: Grid, said: Iterable[tuple[int, str]]) -> Grid:
    """Return *grid* without the comments *said*, each of which is a track and a text."""
    gone = set(said)
    cells = {
        at: replace(cell, comments=tuple(c for c in cell.comments if (at[0], c) not in gone))
        for at, cell in grid.cells.items()
    }
    return replace(grid, cells=cells)


def _comments_blamed(error: Finding, page: Grid, sheet: Grid, over: Measure) -> Finding:
    """Return *error*, which *sheet* does not have without its comments, with the comments as the cause.

    *page* is the page that reaches past its frame on the side that *error*
    reports. When it no longer does without one of its comments, the error
    names that comment and points at its row. So does an error of a sheet
    with one comment, which can also stand on another page. Otherwise several
    comments cause the error together. The error then keeps its place and
    names the longest.
    """

    def named(text: str) -> str:
        first, *more = text.strip().splitlines()
        return f'"{first[:40]}..."' if more or len(first) > 40 else f'"{first}"'

    def fits(said: tuple[int, str]) -> bool:
        along, across = over(_unsaid(page, [said]))
        return not (along if error.code == "row-too-wide" else across)

    here, every = _said(page), _said(sheet)
    room = "so much room" if here else "so much room on another sheet"
    alone = [each for each in here if fits(each)]
    if not alone and len(every) > 1:
        longest = max((text for _, text in here or every), key=len)
        problem = (
            f"the texts of comment() take {room} that the rows here don't fit on sheet"
            f" {page.label}. The longest text is {named(longest)}"
        )
        return replace(error, problem=problem).hinted("make the texts shorter")
    grid, said = (page, alone) if alone else (sheet, every)
    track, text = max(said, key=lambda each: len(each[1]))
    rows = [r for r in grid.ranges if r.comment == text and r.track <= track < r.stop]
    at = max(rows, key=lambda r: r.depth, default=None)
    return finding(
        error.code,
        error.where if at is None else Where(at.file, at.line),
        problem=(
            f"the text {named(text)} of comment() at this row takes {room} that the rows"
            f" don't fit on sheet {page.label}"
        ),
        hint="make the text shorter",
    )


_BESIDE = "Its references, and the figures of the sheet, take room too"


def _too_tall(grid: Grid, run: Run, label: str, edge: Edge) -> Finding:
    """Return the error for the row or the block of *run*, which is too long across its rows for page *label*."""
    stretch = _range_of(grid, run)
    if stretch.kind == "row":
        code, what, way = "row-not-drawn", "this row", "split the row into shorter rows"
    else:
        code = "block-too-tall"
        what = "the rails of this block, with the first load below them,"
        way = "split the sources, or the load below them, into several power() blocks"
    tracks = range(stretch.track, min(stretch.stop, run.stop))
    lines = [g.lines for g in grid.glyphs if g.track in tracks and not g.across]
    # The lines of one symbol stay together.
    whole = len(tracks) <= max(lines, default=1)
    return finding(
        code,
        Where(stretch.file, stretch.line),
        problem=f"not all of {what} fits on sheet {label}. {_BESIDE}",
        hint=edge.hint("" if whole else way),
    )


def _spare_tracks(grid: Grid) -> dict[int, str]:
    """Return the tag of the cable of each track of *grid* that holds a spare core (`Glyph.spares`)."""
    return {
        track: glyph.device or ""
        for glyph in grid.glyphs
        if glyph.spares
        for track in range(glyph.track + glyph.lines - len(glyph.spares), glyph.track + glyph.lines)
    }


def _free_tracks(grid: Grid, built: BuiltProject) -> frozenset[int]:
    """Return each track of *grid* that draws a free pin of a ZIPLink cable (`BuiltProject.free_pins`)."""
    cores = {each.core for cable in built.free_pins for each in cable.pins}
    return frozenset(
        track
        for (track, _), cell in grid.cells.items()
        if cell.glyph is not None
        and grid.glyphs[cell.glyph].cable is not None
        and cell.w is not None
        and cell.w.pin in cores
    )


def _without(grid: Grid, free: Set[int]) -> Grid:
    """Return *grid* without the tracks *free*, as the sheet would be if it held only the author's rows.

    The free pins of a cable stand on rows of their own, so each line
    that crosses their tracks goes straight down. A capsule or a card's
    box that goes on over them keeps its lines on the other tracks. When
    the sheet then draws one core of a ZIPLink cable, that core is a lone
    core with no capsule, as the composer draws it.
    """
    kept = [track for track in range(len(grid.tracks)) if track not in free]
    at = {track: k for k, track in enumerate(kept)}

    def above(track: int) -> int:
        return bisect_left(kept, track)

    glyphs: list[Glyph] = []
    moved: dict[int, int] = {}
    for index, glyph in enumerate(grid.glyphs):
        under = {track for track, _ in cells_of(glyph)} & free
        if glyph.track in free:
            continue
        if under:
            # The free pins are the last lines of a capsule or a box that they join.
            pieces = split(glyph, (min(under),))
            assert pieces is not None, f"a free pin stands inside {glyph.kind} {glyph.text}"
            glyph = pieces[0]
        moved[index] = len(glyphs)
        glyphs.append(replace(glyph, track=at[glyph.track]))
    capsules = [
        k for k, g in enumerate(glyphs) if g.cable is not None and g.symbol in ("core", *CAPSULES)
    ]
    cores: Counter[tuple[str | None, str | None]] = Counter()
    for k in capsules:
        cores[glyphs[k].device, glyphs[k].cable] += glyphs[k].lines
    for k in capsules:
        if cores[glyphs[k].device, glyphs[k].cable] == 1:
            glyphs[k] = replace(glyphs[k], symbol="core", description=None, parts=())
    cells = {
        (at[track], column): cell if cell.glyph is None else replace(cell, glyph=moved[cell.glyph])
        for (track, column), cell in grid.cells.items()
        if track in at
    }
    return replace(
        grid,
        tracks=tuple(grid.tracks[track] for track in kept),
        cells=cells,
        glyphs=renumbered(glyphs, moved),
        stubs=tuple(replace(s, glyph=moved[s.glyph]) for s in grid.stubs if s.glyph in moved),
        ranges=tuple(
            replace(r, track=above(r.track), stop=above(r.stop))
            for r in grid.ranges
            if above(r.track) < above(r.stop)
        ),
        problems=tuple(replace(p, track=at[p.track]) for p in grid.problems if p.track in at),
    )


def _spares_split(grid: Grid, tag: str, cuts: Sequence[tuple[int, str, str]]) -> Finding:
    """Return the warning for the spare cores of the cable *tag*, which go on between pages at *cuts*.

    Each cut comes with the track that starts the page after it and the
    pages on either side. The warning points at the row over the spares.
    """
    track = cuts[0][0]
    at = min((s for s in grid.ranges if s.track == track), key=lambda s: s.depth)
    goes = _listed(f"from sheet {here} to sheet {there}" for _, here, there in cuts)
    return finding(
        "cable-spares-split",
        Where(at.file, at.line),
        problem=(
            f"the spare cores of {tag} stand under the capsule of {tag}, and there are more"
            f" of them than a sheet has room for there, so they go on {goes}"
        ),
        hint=(
            f"start the rows of {tag} nearer the top of a sheet, or on a sheet of their own,"
            " so that its spare cores fit under its capsule. Spares that a whole sheet cannot"
            " hold go on to the next sheet, and the sheets draw them either way"
        ),
        level="warning",
    )


def _between(grid: Grid, holder: Range, cuts: Sequence[_Split], usable: set[int]) -> Finding:
    """Return the warning for *holder*, the innermost block or row that holds each cut of *cuts* between rows.

    Each cut comes with the piece that it breaks and the pages on either
    side. When *holder* holds a boundary of *usable*, the text speaks of
    the pieces, which lie between its boundaries. The hint names the
    child of *holder* that each cut starts a page at, which is where the
    split it proposes goes.
    """
    what = "block" if holder.kind == "block" else "row"
    goes = _listed(f"from sheet {here} to sheet {there}" for _, _, here, there in cuts)
    whole = "nested power() block and no Group of a device to break at"
    children = _children(grid, holder)
    if any(holder.track < t < holder.stop for t in usable):
        spans = []
        for piece, *_ in cuts:
            rows = [c for c in children if c.track < piece.stop and piece.first < c.stop]
            span = f"from line {rows[0].line} to line {rows[-1].line}"
            if span not in spans:
                spans.append(span)
        problem = (
            f"the rows of this {what} {_listed(spans)}, between its boundaries, don't fit"
            f" on one sheet and hold no {whole}, so they go on between two rows {goes}"
        )
    else:
        problem = (
            f"this {what} doesn't fit on one sheet, and it holds no {whole}, so it goes on"
            f" between two rows {goes}"
        )
    lines: list[int] = []
    for _, track, *_ in cuts:
        at = next((c for c in children if c.track == track), None) or min(
            (s for s in grid.ranges if s.track == track), key=lambda s: s.depth
        )
        if at.line not in lines:
            lines.append(at.line)
    at = ("line " if len(lines) == 1 else "lines ") + _listed(str(line) for line in lines)
    if holder.kind == "block":
        hint = (
            f"split the block into power() blocks at {at}, or nest its rows in power()"
            " blocks, so that a page can end between two blocks"
        )
    else:
        hint = (
            "name the point of this row with `as`, and start a power() block from the name at"
            f" {at}, which takes the rows from there down, so that a page can end there"
        )
    return finding(
        "block-split-between-rows",
        Where(holder.file, holder.line),
        problem=problem,
        hint=hint,
        level="warning",
    )


def _listed(items: Iterable[str]) -> str:
    """Return *items* as a list in words, such as "a, b and c"."""
    found = list(items)
    return ", ".join(found[:-1]) + " and " + found[-1] if len(found) > 1 else found[0]


# ── The splice ─────────────────────────────────────────────────────────


@dataclass(frozen=True)
class _Through:
    """A line that goes through a cut, from the cell at (`track`, `column`) on side `side`.

    `point` is the point of the line, `wires` holds the wires that the
    composer stamped on it, and `text` is what its arrow and its name
    print.
    """

    track: int
    column: int
    side: Side
    point: NodeId | None
    wires: tuple[WireId, ...]
    text: str


def splice(
    grid: Grid, built: BuiltProject, tracks: Sequence[int] = (), columns: Sequence[int] = ()
) -> tuple[Grid, ...]:
    """Return the pages that the cuts over *tracks* and left of *columns* make of *grid*.

    Each track of *tracks* is the first track of a page, and each column
    of *columns* is the first column of a page. A piece with no cell of
    *grid* makes no page. The module docstring states what a cut adds.
    A cut must run through no glyph that `split()` cannot cut, and
    through no glyph at all between two columns. Raise `ValueError` when
    one does.
    """
    return _splice(_Splicer(grid, built), tracks, columns)


def _splice(splicer: _Splicer, tracks: Sequence[int], columns: Sequence[int]) -> tuple[Grid, ...]:
    grid = splicer.grid
    bands = _pieces(len(grid.tracks), tracks)
    strips = _pieces(grid.columns, columns)
    labels = _labels(grid, tracks, columns)
    return tuple(
        splicer.page(
            bands[i],
            strips[j],
            label,
            {
                "N": labels.get((i - 1, j)),
                "E": labels.get((i, j + 1)),
                "S": labels.get((i + 1, j)),
                "W": labels.get((i, j - 1)),
            },
            (i, j),
        )
        for (i, j), label in sorted(labels.items())
    )


class _Splicer:
    """Makes any page of a sheet.

    A page holds the cells of some tracks and columns, and the arrows and
    the names of the cuts around them.
    """

    def __init__(self, grid: Grid, built: BuiltProject) -> None:
        self.grid = grid
        count = len(grid.tracks)
        # The cells of each track, and the lines through a cut before each track and column.
        self.rows: list[list[tuple[int, Cell]]] = [[] for _ in range(count)]
        for (track, column), cell in grid.cells.items():
            self.rows[track].append((column, cell))
        # The cells of each glyph that the sheet holds, and the glyphs with a cell on each track.
        self.cells = [[at for at in cells_of(glyph) if at in grid.cells] for glyph in grid.glyphs]
        self.glyphs: list[list[tuple[int, int]]] = [[] for _ in range(count)]
        for index, held in enumerate(self.cells):
            for track, column in held:
                self.glyphs[track].append((column, index))
        self.down: dict[int, list[_Through]] = {}
        self.along: dict[int, list[_Through]] = {}
        every = _through(grid, built, set(range(1, count)), set(range(1, grid.columns)))
        for line in sorted(every, key=_order):
            if line.side == "S":
                self.down.setdefault(line.track + 1, []).append(line)
            else:
                self.along.setdefault(line.column + 1, []).append(line)

    def page(
        self,
        band: tuple[int, int],
        strip: tuple[int, int],
        label: str,
        beside: Mapping[Side, str | None],
        piece: tuple[int, int],
    ) -> Grid:
        """Return the page of the tracks of *band* and the columns of *strip*.

        *band* and *strip* each hold the first track or column and the one
        after the last. *beside* holds the label of the page on each side
        that a line goes through. Raise `ValueError` when a side of the
        page runs through a glyph other than a span.
        """
        grid = self.grid
        (top, foot), (left, right) = band, strip
        # The first track or column after each cut that a line goes through, anywhere on the
        # sheet. Every piece beside such a cut gets the track or the column, so that the
        # pieces side by side keep their tracks level, and the pieces one below the other
        # keep their columns in line.
        dt = (1 if top in self.down else 0) - top
        dc = (1 if left in self.along else 0) - left
        held = {
            (track, column): cell
            for track in range(top, foot)
            for column, cell in self.rows[track]
            if left <= column < right
        }
        kept = sorted(
            {
                index
                for track in range(top, foot)
                for column, index in self.glyphs[track]
                if left <= column < right
            }
        )
        # A glyph that a cut between two tracks runs through splits itself (`split`), and
        # the page keeps the piece on its tracks.
        skipped: dict[int, int] = {}
        drawn: list[Glyph] = []
        for index in kept:
            glyph = grid.glyphs[index]
            if not all(at in held for at in self.cells[index]):
                pieces = split(glyph, (top, foot))
                if pieces is None or any(not left <= c < right for _, c in cells_of(glyph)):
                    raise ValueError(f"a cut runs through {glyph.kind} {glyph.text}")
                (glyph,) = [p for p in pieces if top <= p.track < foot]
                skipped[index] = glyph.track - grid.glyphs[index].track
            drawn.append(replace(glyph, track=glyph.track + dt, column=glyph.column + dc))
        moved = {index: k for k, index in enumerate(kept)}
        page: dict[tuple[int, int], Cell] = {}
        for (track, column), cell in held.items():
            if cell.glyph in skipped:
                line = (cell.line or 0) - skipped[cell.glyph]
                cell = replace(cell, glyph=moved[cell.glyph], line=line)
            elif cell.glyph is not None:
                cell = replace(cell, glyph=moved[cell.glyph])
            page[track + dt, column + dc] = cell
        leaves = [t for t in self.down.get(foot, ()) if left <= t.column < right]
        leaves += [t for t in self.along.get(right, ()) if top <= t.track < foot]
        enters = [t for t in self.down.get(top, ()) if left <= t.column < right]
        enters += [t for t in self.along.get(left, ()) if top <= t.track < foot]
        for line in sorted(leaves, key=_order):
            # The line leaves this page, and it goes on in the piece below or beside.
            step = STEP[line.side]
            at = (line.track + step[0] + dt, line.column + step[1] + dc)
            other = beside[line.side]
            assert other is not None
            page[at] = Cell("arrow", BACK[line.side], len(drawn), 0, Port(None, line.point))
            drawn.append(Glyph("onward", None, at[0], at[1], 1, line.text, page=other))
        for line in sorted(enters, key=_order):
            at = (line.track + dt, line.column + dc)
            other = beside[BACK[line.side]]
            assert other is not None
            link = Link(line.point, line.wires)
            page[at] = Cell(
                "name",
                line.side,
                len(drawn),
                0,
                Port(None, line.point),
                east=link if line.side == "E" else None,
                south=link if line.side == "S" else None,
            )
            drawn.append(Glyph("from", None, at[0], at[1], 1, line.text, page=other))
        kinds = list(grid.tracks[top:foot])
        if top in self.down:
            kinds.insert(0, Track("names"))
        if foot in self.down:
            kinds.append(Track("arrows"))
        width = right + dc + (1 if right in self.along else 0)
        return Grid(
            label=label,
            title=grid.title,
            tracks=tuple(kinds),
            columns=width,
            cells=page,
            glyphs=renumbered(drawn, moved),
            end=grid.end + dc if left <= grid.end < right else width - 1,
            rail=grid.rail + dc if left <= grid.rail < right else width - 1,
            stubs=tuple(
                replace(stub, glyph=moved[stub.glyph]) for stub in grid.stubs if stub.glyph in moved
            ),
            problems=tuple(
                replace(p, track=p.track + dt, column=p.column + dc)
                for p in grid.problems
                if top <= p.track < foot and left <= p.column < right
            ),
            ranges=tuple(
                replace(r, track=max(r.track, top) + dt, stop=min(r.stop, foot) + dt)
                for r in grid.ranges
                if r.track < foot and top < r.stop
            ),
            piece=piece,
            runs=grid.runs,
            apart=grid.apart,
            crossed=grid.crossed,
        )


def split(glyph: Glyph, tracks: Sequence[int]) -> tuple[Glyph, ...] | None:
    """Return the pieces of *glyph* that cuts over *tracks* make, from the top down, or None.

    A cut over a track runs between that track and the one above it. A
    glyph that no cut runs through is its own one piece. A glyph whose
    lines stand side by side on one track, such as the name of several
    points over the rails of a block, is one piece too. A span splits
    into one piece for the lines between two cuts. A
    piece of two lines or more is a span, and a piece of one line is the
    part of that line. A piece of a cable's capsule is a capsule, even on
    one line, and it draws the spare cores on its lines.
    The first piece prints the notes of the glyph.
    Each piece prints the tag, and the page that holds it prints its
    references. A split returns pieces of *glyph* only. It changes no
    other glyph, no cell and no line.

    The value is None when a cut runs through a glyph of any other kind,
    or through a part that is not a span, such as a breaker of three
    poles. It is None too when a cut runs between two lines of one part of
    a span, such as a channel with two pins that a row uses. The cut asks
    before it ends a page between two tracks, and it ends no page where the
    value is None. The whole glyph then goes onto one page.
    """
    rows = sorted({track for track, _ in cells_of(glyph)})
    top, stop = rows[0], rows[-1] + 1
    inside = sorted({t for t in tracks if top < t < stop} | {top, stop})
    if len(inside) == 2:
        return (glyph,)
    match glyph.kind:
        case "part" | "end" | "core" | "derived" if glyph.parts:
            # A piece of a cable's capsule stays a capsule on one line, and it keeps the
            # spare cores on its lines.
            cable = glyph.symbol in CAPSULES
            cores = glyph.lines - len(glyph.spares)
            if any(goes_on(glyph, t - glyph.track) for t in inside[1:-1]):
                return None
            pieces: list[Glyph] = []
            for first, last in pairwise(t - glyph.track for t in inside):
                pieces.append(
                    replace(
                        glyph,
                        track=glyph.track + first,
                        lines=last - first,
                        pins=glyph.pins[first:last],
                        part=glyph.parts[first] if first < cores else None,
                        parts=glyph.parts[first:last] if cable or last - first > 1 else (),
                        spares=glyph.spares[max(first - cores, 0) : max(last - cores, 0)],
                        notes=glyph.notes if first == 0 else (),
                    )
                )
            return tuple(pieces)
        case (
            "part"
            | "end"
            | "terminal"
            | "core"
            | "source"
            | "derived"
            | "rail"
            | "point"
            | "arrow"
            | "return"
            | "pin"
            | "ground"
            | "onward"
            | "from"
            | "window"
        ):
            return None
        case _:
            assert_never(glyph.kind)


def _order(line: _Through) -> tuple[int, int, str]:
    return line.track, line.column, line.side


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
    The point and the wires of the line are those of the link that the
    cell before the cut owns on that side. The text is the name of the point's rail,
    or else the point's wire number, or else its id. A line of no point
    prints the smallest pin, in sorted order, of the ends of the wires
    that its link carries, and "?" when the link carries none. *built* can
    be None when the caller reads no text.
    """
    names: dict[NodeId, str] = {}
    ends: dict[WireId, tuple[NodeId, ...]] = {}
    if built is not None:
        names = {p.id: (p.rails[0].name if p.rails else p.name) or str(p.id) for p in built.points}
        ends = {w.id: (w.start, w.end) for w in built.wires}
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
            if any(side in group for group in groups(cell)):
                link = cell.east if side == "E" else cell.south
                point = link.point if link is not None else None
                wires = link.wires if link is not None else ()
                pins = [str(pin) for wire in wires for pin in ends.get(wire, ())]
                text = names.get(point, str(point)) if point is not None else min(pins, default="?")
                found.append(_Through(track, column, side, point, wires, text))
    return found


# ── Where the tracks are cut ───────────────────────────────────────────


class Run(NamedTuple):
    """A run of tracks, from track `first` up to track `stop`, which is not one of them."""

    first: int
    stop: int


_Split = tuple[Run, int, str, str]


@dataclass(frozen=True)
class _Tracks:
    """Where the tracks of a sheet are cut.

    `cuts` holds the first track of each page after the first, and
    `refused` holds what `Cut.refused` states for each of them. `tall`
    holds each run that fits on no page. `between` holds each cut that
    breaks between rows (rule 3), with the piece that it breaks: a
    block, or the tracks between two boundaries, that is taller than a
    page and holds no boundary where the rules let it break. `padded`
    holds each piece of those that would fit on a page without the rows
    that ferrule adds for the free pins of ZIPLink cables.
    """

    cuts: list[int]
    refused: list[int | None]
    tall: list[Run]
    between: list[tuple[Run, int]]
    padded: set[Run]


class _Pager:
    """Says whether the tracks from one track up to another fit on a page, with the columns already cut.

    `cuts` holds the first track of each page that is settled, and the
    caller adds to it. A test may start at the last of them, or at a
    track further down, which then counts as one more cut.
    """

    def __init__(
        self, grid: Grid, splicer: _Splicer, over: Measure, columns: Sequence[int]
    ) -> None:
        self.grid, self.splicer, self.over = grid, splicer, over
        self.strips = _pieces(grid.columns, columns)
        lefts = [left for left, _ in self.strips]
        # The strips that hold a cell on each track.
        self.on: list[set[int]] = [set() for _ in grid.tracks]
        for track, column in grid.cells:
            self.on[track].add(bisect_right(lefts, column) - 1)
        # Each track that a page can end before.
        self.feet = sorted({stretch.track for stretch in _feet(grid)} | {len(grid.tracks)})
        self.cuts: list[int] = []
        self.known: dict[tuple[int, int, int], bool] = {}

    def fits(self, first: int, stop: int) -> bool:
        """Say whether a page of the tracks from *first* up to *stop* fits, for each strip of columns."""
        above = max((c for c in self.cuts if c < first), default=0)
        key = (above, first, stop)
        if key not in self.known:
            # Only whether each page fits counts here, so a quick answer does.
            self.known[key] = all(
                not any(self.over(page, quick=True)) for page in self.pages(first, stop)
            )
        return self.known[key]

    def used(self, first: int, stop: int) -> list[int]:
        """Return each strip that makes a page of the tracks from *first* up to *stop*."""
        found = set().union(*self.on[first:stop])
        if first == 0:
            # The first piece of a sheet is a page even when it holds nothing.
            found.add(0)
        return sorted(found)

    def below(self, stop: int) -> list[list[int]]:
        """Return each set of strips that can make the pages of the tracks from *stop* down.

        The set depends on where those pages end, which no test knows yet.
        """
        if len(self.strips) == 1:
            return [[0]]
        found: list[list[int]] = []
        for foot in self.feet:
            if foot > stop:
                strips = self.used(stop, foot)
                if strips not in found:
                    found.append(strips)
        return found or [[]]

    def pages(self, first: int, stop: int) -> Iterator[Grid]:
        """Yield each page of the tracks from *first* up to *stop*, with each number that its arrows down can print."""
        label = self.grid.label
        tops = [c for c in self.cuts if c < first]
        if first:
            tops = [0, *tops]
        bands = list(pairwise([*tops, first]))
        count = sum(len(self.used(*band)) for band in bands)
        over = self.used(*bands[-1]) if bands else []
        north = {j: _label(label, count - len(over) + k) for k, j in enumerate(over)}
        here = self.used(first, stop)
        own = {j: _label(label, count + k) for k, j in enumerate(here)}
        for under in self.below(stop):
            south = {j: _label(label, count + len(here) + k) for k, j in enumerate(under)}
            for j in here:
                beside: dict[Side, str | None] = {
                    "N": north.get(j),
                    "E": own.get(j + 1),
                    "S": south.get(j),
                    "W": own.get(j - 1),
                }
                yield self.splicer.page(
                    (first, stop), self.strips[j], own[j], beside, (len(bands), j)
                )


def _label(sheet: str, page: int) -> str:
    """Return the label of page *page* of the sheet *sheet*, such as "4.1". Page 0 is the sheet itself."""
    return f"{sheet}.{page}" if page else sheet


@dataclass(frozen=True)
class _Break:
    """A track that a page may start at inside a block or a row, which the rules of the module docstring name.

    `level` is the depth of the block or the row whose children the
    break falls between. `boundary` says whether the break is one of
    rule 2: before or after a nested block, or between two children
    that draw parts of different `Group`s. `orphan` says whether the
    page before the break would end after the heading of the block or
    the row alone, or after the heading of any block around it and the
    first row or end of that block, or a part of that row, alone.
    `heading` says whether it would end after the heading of a block
    alone, which no page ever does.
    """

    level: int
    boundary: bool
    orphan: bool
    heading: bool


def _whole(grid: Grid) -> list[Range]:
    """Return the ranges of *grid* without the branches of joined rows, because no page ends between those."""
    return [each for each in grid.ranges if each.kind != "branch"]


def _children(grid: Grid, parent: Range) -> list[Range]:
    """Return the blocks, rows and ends one level inside *parent*, from the top down, whatever the order of `Grid.ranges`."""
    return sorted(
        (
            s
            for s in _whole(grid)
            if s.depth == parent.depth + 1 and parent.track <= s.track < parent.stop
        ),
        key=lambda s: (s.track, s.stop),
    )


def _breaks(grid: Grid) -> dict[int, _Break]:
    """Return each track that a page may start at inside a block or a row of *grid*, from the block tree of `Grid.ranges`.

    A track is a break when a child of a block or a row starts there,
    below the top of the block or the row. A page never starts inside a
    glyph that `split()` cannot cut (`_feet`). A child that draws a group
    is compared with the nearest child before it that draws one, so a row
    with no group between two groups keeps the boundary.
    """
    feet = {stretch.track for stretch in _feet(grid)}
    found: dict[int, _Break] = {}
    for parent in sorted(_whole(grid), key=lambda s: (s.depth, s.track, s.stop)):
        children = _children(grid, parent)
        grouped: Range | None = None
        for k, child in enumerate(children):
            before = children[k - 1] if k else None
            boundary = before is not None and (
                child.kind == "block"
                or before.kind == "block"
                or bool(
                    grouped is not None and child.groups and grouped.groups.isdisjoint(child.groups)
                )
            )
            if child.groups:
                grouped = child
            if child.track <= parent.track or child.track not in feet:
                continue
            heading = k == 0 and parent.kind == "block"
            found.setdefault(child.track, _Break(parent.depth, boundary, k == 0, heading))
    # The page before a break would end after the heading of a block and its first row or
    # end, or a part of that row, when the break is no lower than the start of the second.
    # The ground row that stands close under a block is no part of its body, so a page can end
    # before it.
    for parent in _whole(grid):
        children = [
            each
            for each in _children(grid, parent)
            if each.kind != "block" or grid.tracks[each.track].kind != "close"
        ]
        if parent.kind == "block" and len(children) > 1 and children[0].kind != "block":
            for track, at in found.items():
                if parent.track < track <= children[1].track:
                    found[track] = replace(at, orphan=True)
    return found


class _Tracker:
    """Cuts the tracks of a sheet, by the rules of the module docstring.

    *free* holds the tracks of the free pins of ZIPLink cables, and
    *author* tests the pages of the sheet without them. It is None when
    the sheet has no such track.
    """

    def __init__(
        self, grid: Grid, pager: _Pager, free: Set[int] = frozenset(), author: _Pager | None = None
    ) -> None:
        self.grid, self.pager = grid, pager
        self.free, self.author = free, author
        self.breaks = _breaks(grid)
        self.refused: list[int | None] = []
        self.tall: list[Run] = []
        self.between: list[tuple[Run, int]] = []
        self.padded: set[Run] = set()

    def tracks(self) -> _Tracks:
        start = 0
        # The last page of the sheet has no arrows at its foot. So the end of the sheet is a
        # stop around every block.
        end = (len(self.grid.tracks),)
        for group in self.grid.ranges:
            if group.depth == 0:
                start = self._place(group.track, group.stop, start, outer=end)
        cuts = list(self.pager.cuts)
        return _Tracks(cuts, self.refused, self.tall, self.between, self.padded)

    def _pads(self, first: int, ends: Iterable[int]) -> bool:
        """Say whether the tracks from *first* up to one of *ends* fit on a page without the free pins."""
        if self.author is None:
            return False
        top, *stops = (t - sum(f < t for f in self.free) for t in (first, *ends))
        return any(stop <= top or self.author.fits(top, stop) for stop in stops)

    def _cut(self, start: int, track: int, refused: int | None) -> int:
        """End the page from *start* before *track*. The page does not fit with the tracks up to *refused*.

        Return *track*. When the page from *start* does not fit as it
        is, it holds a run that fits on no page, and it refuses nothing.
        """
        if track < len(self.grid.tracks):
            self.pager.cuts.append(track)
            self.refused.append(refused if self.pager.fits(start, track) else None)
        return track

    def _place(
        self,
        first: int,
        stop: int,
        start: int,
        mode: _Mode = "boundaries",
        outer: tuple[int, ...] = (),
    ) -> int:
        """Put the tracks from *first* up to *stop* onto pages, the first of which starts at track *start*.

        Return the first track of the last page. The tracks go below
        the ones before them when they fit there, and else onto the next
        page when they fit on a page of its own (rule 1).
        Otherwise they break at the places of the smallest level inside
        them that *mode* allows, and each piece goes onto pages the same
        way. *mode* is "boundaries" for the boundaries of rule 2. With
        none inside, the tracks break between rows (rule 3): "rows"
        allows each place that leaves no orphan, and "orphans", only
        when "rows" finds none, each place but the heading of a block.

        *outer* holds the stop of each run that holds these tracks, from
        the innermost out, and the end of the sheet last. The tracks go
        onto a page when that page fits up to *stop* or up to one of
        those stops. A page that ends at *stop* gets an arrow under each
        line that goes on below it. A page that runs on to a later stop
        can have fewer of those arrows, and the last page of the sheet
        has none. So a page can fit up to a later stop when it does not
        fit up to *stop*. The stop of a later piece beside these tracks,
        inside the run that holds them, is not tried.
        """
        fits = self.pager.fits
        ends = (stop, *outer)
        if any(fits(start, end) for end in ends):
            return start
        if first > start and any(fits(first, end) for end in ends):
            return self._cut(start, first, stop)
        inside = {t: b for t, b in self.breaks.items() if first < t < stop and _allows(b, mode)}
        if inside:
            level = min(b.level for b in inside.values())
            bounds = sorted(t for t, b in inside.items() if b.level == level)
            for a, b in pairwise([first, *bounds, stop]):
                start = self._place(a, b, start, mode, ends)
            return start
        match mode:
            case "boundaries":
                count = len(self.pager.cuts)
                start = self._place(first, stop, start, "rows", outer)
                piece = Run(first, stop)
                self.between += [(piece, t) for t in self.pager.cuts[count:] if t > first]
                if self._pads(first, ends):
                    self.padded.add(piece)
                return start
            case "rows":
                return self._place(first, stop, start, "orphans", outer)
            case "orphans":
                # No rule can cut the tracks, and they fit on no page. They get a page of their
                # own, which reaches past its frame.
                if first > start:
                    start = self._cut(start, first, stop)
                self.tall.append(Run(first, stop))
                return start
            case _:
                assert_never(mode)


_Mode = Literal["boundaries", "rows", "orphans"]


def _allows(found: _Break, mode: _Mode) -> bool:
    """Say whether a page may start at *found* in *mode* (`_Tracker._place`)."""
    match mode:
        case "boundaries":
            return found.boundary and not found.orphan
        case "rows":
            return not found.orphan
        case "orphans":
            return not found.heading
        case _:
            assert_never(mode)


def _feet(grid: Grid) -> tuple[Range, ...]:
    """Return each range of *grid* that a page can start at.

    A page can start at a range only when `split()` can cut each glyph
    that the cut would run through. A range can start on the second line
    of a breaker of three poles, when its row has fewer lines than the
    breaker, which the build reports as a mistake. The cut then ends no
    page there, and the breaker goes onto one page whole.
    """
    inside: set[int] = set()
    for glyph in grid.glyphs:
        rows = {track for track, _ in cells_of(glyph)}
        for track in range(min(rows) + 1, max(rows) + 1):
            if split(glyph, (track,)) is None:
                inside.add(track)
    return tuple(stretch for stretch in _whole(grid) if stretch.track not in inside)


def _holder(grid: Grid, track: int) -> Range:
    """Return the innermost block or row that holds both sides of a cut over *track*."""
    holds = [s for s in grid.ranges if s.kind != "end" and s.track < track < s.stop]
    return max(holds, key=lambda s: (s.depth, s.track))


def _range_of(grid: Grid, run: Run) -> Range:
    """Return the stretch that the finding for *run* points at.

    It is the outermost row that starts on the tracks of *run*, or the
    outermost stretch when no row starts there.
    """
    inside = [stretch for stretch in grid.ranges if run.first <= stretch.track < run.stop]
    rows = [stretch for stretch in inside if stretch.kind == "row"]
    return min(rows or inside, key=lambda stretch: (stretch.depth, stretch.track))


# ── Where the columns are cut ──────────────────────────────────────────


def _stops(grid: Grid) -> list[int]:
    """Return each column that a page of *grid* may start at, after the first.

    A page may end right of a column that holds a part or a screw, and
    left of the column where the rows end. It never ends inside a glyph
    that lies across the columns.
    """
    stops: set[int] = set()
    for (_, column), cell in grid.cells.items():
        if cell.token in ("part", "screw") and column < grid.end:
            stops.add(column + 1)
    for glyph in grid.glyphs:
        if glyph.across:
            stops -= set(range(glyph.column + 1, glyph.column + glyph.lines))
    return sorted(stops)


def _columns(
    grid: Grid,
    splicer: _Splicer,
    over: Measure,
    stops: Sequence[int],
    tracks: Sequence[int],
    columns: Sequence[int],
    wide: set[int],
) -> list[int]:
    """Return *columns* with the cuts that the pages of the strips *wide* need.

    *columns* holds the first column of each page after the first, and
    *wide* holds each strip between them with a page that is too long
    along its rows. Each such strip is cut from left to right: a page
    ends right of the last column of *stops* that fits, and right of the
    first one when none fits. The columns from one column up to another
    fit when they fit with the tracks of each page that the cuts over
    *tracks* make. When the whole strip fits by that test, it is cut at
    its last column of *stops*. A strip that holds no column of *stops*
    stays as it is.
    """
    bands = _pieces(len(grid.tracks), tracks)
    # The arrows and the names of a cut print the number of another page. That number is not known
    # yet, so each has room for the longest one that the sheet can have. The first page keeps its
    # own number, because *over* looks up the width of its figures by that number.
    most = (len({stretch.track for stretch in grid.ranges}) + 1) * (len(stops) + 1)
    label = _label(grid.label, most)
    beside: dict[Side, str | None] = dict.fromkeys(("N", "E", "S", "W"), label)

    def fits(start: int, stop: int) -> bool:
        for band in bands:
            if any(start <= column < stop for column, _ in chain(*splicer.rows[slice(*band)])):
                own = label if band[0] or start else grid.label
                if over(splicer.page(band, (start, stop), own, beside, (0, 0))).along:
                    return False
        return True

    cuts = list(columns)
    for index, (left, right) in enumerate(_pieces(grid.columns, columns)):
        inside = [stop for stop in stops if left < stop < right]
        if index not in wide or not inside:
            continue
        start = left
        while not fits(start, right):
            ahead = [stop for stop in inside if stop > start]
            if not ahead:
                break
            end = ahead[0]
            for stop in ahead[1:]:
                if not fits(start, stop):
                    break
                end = stop
            cuts.append(end)
            start = end
        if start == left:
            cuts.append(inside[-1])
    return sorted(cuts)


def _row(grid: Grid, track: int) -> Range | None:
    """Return the innermost row that holds *track*, or the innermost stretch when no row holds it."""
    holds = [stretch for stretch in grid.ranges if stretch.track <= track < stretch.stop]
    rows = [stretch for stretch in holds if stretch.kind == "row"] or holds
    return max(rows, key=lambda stretch: (stretch.depth, stretch.track), default=None)


def _wide(grid: Grid, columns: Sequence[int]) -> list[tuple[Range, int, int]]:
    """Return each row that a cut left of one of *columns* goes through, once for each cut.

    The value holds the row, the track of its line and the column of the
    cut.
    """
    found: dict[tuple[str, int, int], tuple[Range, int, int]] = {}
    for line in _through(grid, None, set(), set(columns)):
        stretch = _row(grid, line.track)
        if stretch is not None:
            key = (stretch.file, stretch.line, line.column + 1)
            found.setdefault(key, (stretch, line.track, line.column + 1))
    return [found[key] for key in sorted(found)]


def _furthest(grid: Grid, top: int, foot: int, left: int, right: int) -> Range | None:
    """Return the row that reaches furthest right on the page of those tracks and columns."""
    inside = [
        (column, -track)
        for track, column in grid.cells
        if top <= track < foot and left <= column < right
    ]
    return _row(grid, -max(inside)[1]) if inside else None
