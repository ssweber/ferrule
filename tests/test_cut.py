"""Cut the grid of each ladder sheet into pages (`ferrule.grid.cut`), and check the pages.

`cut()` returns the pages of a sheet. `check_pages()` reads the nets of
every page from the cells, joins them by the names and arrows of each
point, and compares them with the wires of the build. The tests cut
Tumbler, the pump and the drawings of `tests/test_shapes.py`, on the
page of the style and on a page so small that one sheet in four is cut
both ways. `uncut()` puts the pages together again and must give back
the sheet. `full()` checks that each page fits, that the page before
each cut could hold no more, and that a page reaches past its frame only
where no cut could help.

A test of what the cut reads from the placed page takes the measure of
`ferrule.grid.sheet`. A test of the rules alone takes `counted()`, a
measure that counts the tracks and the columns of a page.

`test_each_drawing_draws_as_pages_that_check_clean` draws the package of
every drawing of the shapes and of `tests/page_drawings.py`, whose pages
print every cross-reference, and checks the pages of each sheet.
"""

from __future__ import annotations

import random
import re
from collections import Counter
from collections.abc import Callable, Collection, Iterable, Sequence
from dataclasses import fields, replace
from functools import cache
from itertools import pairwise, product
from pathlib import Path
from typing import Any

import one_plc_sheet
import page_checks
import page_drawings as pages
import pytest
import test_shapes as shapes
from _pytest.mark import ParameterSet
from crossed import cross
from hypothesis import given, settings
from hypothesis import strategies as st
from once import (
    _spare_cores,
    drawn_twice,
    pieces,
    premade_rules,
    shared_faults,
    span_faults,
    spares_once,
    takes,
    tied_pins,
    undrawn,
    unspanned,
)
from probes import BANK_SIZES, bank, bank_blocks, bank_sheets
from terminal_faults import unexpected
from test_build import build_text
from test_grid import BANK_KNOBS, PUMP, SHAPES, TUMBLER, TURNED, ladders
from test_place import WAYS, permuted, picture, sound
from texts import printed
from ways import directed, sized

import ferrule
from ferrule.built import BuiltProject, BuiltSheet
from ferrule.flow import LEVEL, UPRIGHT, Flow
from ferrule.grid.cells import CAPSULES, CUT_KINDS, Cell, Glyph, Grid, Port, Range, cells_of
from ferrule.grid.compose import _Composer, grid
from ferrule.grid.cut import (
    Cut,
    Edge,
    Measure,
    Over,
    _feet,
    _free_tracks,
    _without,
    cut,
    splice,
    split,
)
from ferrule.grid.layers import layers
from ferrule.grid.nets import check, check_pages, joined
from ferrule.grid.page import Package, package
from ferrule.grid.place import Trial, past, place, settles, trial
from ferrule.grid.sheet import Fitter, composed
from ferrule.grid.symbol import spreads
from ferrule.ids import NodeId, PinId
from ferrule.style import PRESETS, STYLE, Style

# A page that holds a few rows and a few symbols.
SMALL = sized(STYLE, width=420, height=354)
SMALL_UPRIGHT = directed(SMALL, UPRIGHT)
# A page as wide as the usual one, and so short that the deep drawing takes five of them.
SHORT = sized(STYLE, height=600)
# A page that holds two or three rows.
LOW = sized(STYLE, height=250)


def counted(tall: int, wide: int) -> Measure:
    """Return a measure for which a page fits with up to *tall* tracks and *wide* columns."""
    return lambda page, ask="sides": Over(
        along=Edge("wider", larger=True) if page.columns > wide else None,
        across=Edge("taller", larger=True) if len(page.tracks) > tall else None,
    )


# A page of 14 tracks and 12 columns, which holds two rows of three lines and three symbols.
COUNTED = counted(14, 12)

# Hypothesis run n3_2_2. A rail of CB1 goes on over three pages.
DEEP = """\
from ferrule import *
from ferrule.hardware.generic import *

L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
EARTH2 = Rail.earth("EARTH2")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    CB2 = Breaker("CB2", poles=3)
    MTR1 = Motor("MTR1", "BlowerMotorDrive").pin(Earth, PE)
    CB3 = Breaker("CB3", poles=3)
    CB4 = Breaker("CB4", poles=3)
    CB5 = Breaker("CB5", poles=3)
    CB6 = Breaker("CB6", poles=3)
    CB7 = Breaker("CB7", poles=3)
    CB8 = Breaker("CB8", poles=3)
    CB9 = Breaker("CB9", poles=3)
    CB10 = Breaker("CB10", poles=3)
    CB11 = Breaker("CB11", poles=3)
    CB12 = Breaker("CB12", poles=3)
    CB13 = Breaker("CB13", poles=3)
    MTR2 = Motor("MTR2").pin(Earth, PE)
    MTR3 = Motor("MTR3").pin(Earth, PE)
    MTR4 = Motor("MTR4").pin(Earth, EARTH2)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1) as T1: ...
    with power(L1, L2, L3):
        with wire(CB2) as T2: ...
    with power(L1, L2, L3):
        with wire(CB7) as T3: ...
    with power(L1, L2, L3):
        with wire(CB9) as T4: ...
    with power(L1, L2, L3):
        with wire(CB10) as T5: ...
    with power(L1, L2, L3):
        with wire(CB12) as T6: ...
    with power(L1, L2, L3):
        with wire(T1):
            with wire(T2):
                load(MTR1)
                with wire(Or(And(CB3, Or(CB4, And(CB5, CB6), T3)), CB8, And(T4, Or(And(T5, CB11), And(T6, CB13))))):
                    load(MTR2)
            load(MTR3)
            load(MTR4)
"""

SHORT_1_3 = "a short on two poles of a breaker, Hypothesis run n3_1_3"
SHORT_2_1 = "a short on two poles of a breaker, Hypothesis run n3_2_1"
LONG = "a row too long for the sheet, seed 169"
WIDE = "a wire that the build names at two places, seed 529"
HEADER = "a name inside a header, seed 81"
# The shapes with a row that fits on no page of the style. The cut ends a page between two
# columns for each.
COLUMN_CUTS = {
    WIDE,
    "a row set aside on a later page on the 6 pt grid for references that the layout does not print, Hypothesis",
}


def _pieces(size: int, cuts: tuple[int, ...]) -> list[tuple[int, int]]:
    starts = [0, *cuts]
    return list(zip(starts, [*starts[1:], size], strict=True))


def _sides(page: Grid, kind: str) -> set[str]:
    """Return the open sides of the cells of the glyphs of *kind* on *page*."""
    return {page.cells[g.track, g.column].sides for g in page.glyphs if g.kind == kind}


def _point(page: Grid, glyph: Glyph) -> NodeId | None:
    """Return the point that the cell of *glyph*, an arrow or a name, stands for."""
    port = page.cells[glyph.track, glyph.column].w
    assert port is not None
    return port.point


def _held(found: Grid) -> list[set[tuple[str, int, int]]]:
    """Return the blocks, the rows and the ends that hold each track of *found*, by kind, line and depth."""
    held: list[set[tuple[str, int, int]]] = [set() for _ in found.tracks]
    for r in found.ranges:
        for track in range(r.track, r.stop):
            held[track].add((r.kind, r.line, r.depth))
    return held


def placed(found: Cut, whole: Grid) -> list[tuple[Grid, int, int, bool, bool, bool, bool]]:
    """Return each page of *found* with its first track and column on the sheet, and what the cut added.

    The four flags say whether the page has a track of names, a track of
    arrows, a column of names and a column of arrows. The pages side by
    side get the same tracks, and the pages one below the other get the
    same columns.
    """
    bands = _pieces(len(whole.tracks), found.tracks)
    strips = _pieces(whole.columns, found.columns)
    used = sorted(
        {
            (i, j)
            for i, (top, foot) in enumerate(bands)
            for j, (left, right) in enumerate(strips)
            if any(top <= t < foot and left <= c < right for t, c in whole.cells)
        }
        | {(0, 0)}
    )
    assert [page.piece for page in found.pages] == used

    def any_side(kind: str, side: str, axis: int, piece: int) -> bool:
        return any(side in _sides(page, kind) for page in found.pages if page.piece[axis] == piece)

    out = []
    held = _held(whole)
    for page in found.pages:
        i, j = page.piece
        (top, foot), (left, right) = bands[i], strips[j]
        over, under = any_side("from", "S", 0, i), any_side("onward", "N", 0, i)
        before, after = any_side("from", "E", 1, j), any_side("onward", "W", 1, j)
        assert len(page.tracks) == foot - top + over + under
        assert page.columns == right - left + before + after
        assert page.tracks[over : len(page.tracks) - under] == whole.tracks[top:foot]
        # Each track of the page is in the same blocks, rows and ends as on the sheet.
        assert _held(page)[over : len(page.tracks) - under] == held[top:foot]
        assert not over or page.tracks[0].kind == "names"
        assert not under or page.tracks[-1].kind == "arrows"
        out.append((page, top, left, over, under, before, after))
    return out


def uncut(found: Cut, whole: Grid) -> dict[tuple[int, int], tuple[Cell, Glyph | None]]:
    """Return the cells of the sheet that the pages of *found* give without what the cut added.

    Each cell is at its place on the sheet, with its glyph at the glyph's
    place on the sheet. The function asserts that a page adds nothing but
    the arrows and names of the cut, each on a track or in a column that
    holds nothing else, and that it keeps the kind of every other track.
    """
    cells: dict[tuple[int, int], tuple[Cell, Glyph | None]] = {}
    for page, top, left, over, under, before, after in placed(found, whole):
        added = {(g.track, g.column) for g in page.glyphs if g.kind in CUT_KINDS}
        for (track, column), cell in page.cells.items():
            edge = (
                (over and track == 0)
                or (under and track == len(page.tracks) - 1)
                or (before and column == 0)
                or (after and column == page.columns - 1)
            )
            assert edge == ((track, column) in added)
            if edge:
                assert cell.glyph is not None
                glyph = page.glyphs[cell.glyph]
                assert cell.token == ("arrow" if glyph.kind == "onward" else "name")
                # The reader pairs an arrow with its name by the text.
                assert glyph.text
                continue
            glyph = None if cell.glyph is None else page.glyphs[cell.glyph]
            if glyph is not None:
                if glyph.joins is not None:
                    joined_to = page.glyphs[glyph.joins]
                    assert joined_to.device == glyph.device and "earth" in joined_to.stubs
                glyph = replace(
                    glyph, track=glyph.track - over + top, column=glyph.column - before + left
                )
            at = (track - over + top, column - before + left)
            assert at not in cells
            cells[at] = _part_of(replace(cell, glyph=None), glyph)
    return cells


def sheet_cells(whole: Grid) -> dict[tuple[int, int], tuple[Cell, Glyph | None]]:
    """Return each cell of *whole* with its glyph, as `uncut()` returns them."""
    return {
        at: _part_of(
            replace(cell, glyph=None), None if cell.glyph is None else whole.glyphs[cell.glyph]
        )
        for at, cell in whole.cells.items()
    }


def _part_of(cell: Cell, glyph: Glyph | None) -> tuple[Cell, Glyph | None]:
    """Return *cell* of a span as the cell of a part of its own, with that part.

    A cut through a span splits it, so the pages and the
    sheet agree once each line of a span is a part. A cut gives each
    piece of a capsule the spare cores that it draws,
    so the part keeps none. `spares_of()` and `spares_once()` check the
    spares. `joins` is an index into the glyphs of one page, so the part
    has none either. `uncut()` checks which glyph it names.
    """
    if glyph is not None and (glyph.spares or glyph.joins is not None):
        glyph = replace(glyph, spares=(), joins=None)
    if glyph is None or not glyph.parts:
        return cell, glyph
    line = cell.line or 0
    part = replace(
        glyph,
        track=glyph.track + line,
        lines=1,
        pins=(glyph.pins[line],),
        part=glyph.parts[line],
        parts=(),
    )
    return replace(cell, line=0), part


def spares_of(pages: Sequence[Grid]) -> Counter[tuple[str | None, str | None, str]]:
    """Count the spare cores that *pages* draw, by the tag and the class of the cable and the core.

    The pieces of a cut draw the spares of the sheet, each once, so they
    count what the sheet counts.
    """
    return Counter(
        (glyph.device, glyph.cable, spare)
        for page in pages
        for glyph in page.glyphs
        for spare in glyph.spares
    )


def paired(found: Cut) -> list[str]:
    """Return each point that two pages of *found* hold without an arrow on one and a name on the other.

    The lines of a point are the cells whose ports name it. Two pieces of
    a sheet that both hold lines of one point need the arrow on the
    earlier page and the name on the later one, or a chain of them
    through the pages between. A point with a name of its own on each
    page needs none.
    """
    out: list[str] = []
    holds: dict[NodeId, set[int]] = {}
    links: dict[str, set[tuple[int, int]]] = {}
    index = {page.label: k for k, page in enumerate(found.pages)}
    for k, page in enumerate(found.pages):
        for glyph in page.glyphs:
            if glyph.kind not in CUT_KINDS:
                continue
            point = _point(page, glyph)
            assert point is not None and glyph.page is not None
            other = index[glyph.page]
            link = (k, other) if glyph.kind == "onward" else (other, k)
            assert link[0] < link[1], f"{glyph.kind} on {page.label} names {glyph.page}"
            links.setdefault(f"{glyph.kind} {point}", set()).add(link)
            holds.setdefault(point, set()).add(k)
    for key, pairs in sorted(links.items()):
        kind, point = key.split(" ", 1)
        other = "from" if kind == "onward" else "onward"
        if pairs != links.get(f"{other} {point}"):
            out.append(f"{point}: {kind} {sorted(pairs)}")
    return out


def column_stops(whole: Grid) -> set[int]:
    """Return each column of *whole* that a page may start at: right of a part or a screw, and never inside a glyph."""
    stops = {
        column + 1
        for (_, column), cell in whole.cells.items()
        if cell.token in ("part", "screw") and column < whole.end
    }
    for glyph in whole.glyphs:
        if glyph.across:
            stops -= set(range(glyph.column + 1, glyph.column + glyph.lines))
    return stops


def track_stops(whole: Grid) -> set[int]:
    """Return each track of *whole* that the rules let a page start at.

    A block starts a page. So does a row or an end that is not the first
    one in its block or row, because the tracks over the first one go
    with it. The first one in a row starts a page too when it starts
    below the row's header. No page starts inside a glyph, except between
    the lines of a span.
    """
    stops: set[int] = set()
    solid = [glyph for glyph in whole.glyphs if not glyph.parts]
    for stretch in whole.ranges:
        if any(
            min(track for track, _ in cells_of(glyph))
            < stretch.track
            <= max(track for track, _ in cells_of(glyph))
            for glyph in solid
        ):
            continue
        if stretch.depth == 0:
            stops.add(stretch.track)
            continue
        parent = next(
            s
            for s in whole.ranges
            if s.depth == stretch.depth - 1 and s.track <= stretch.track < s.stop
        )
        first = min(
            s.track
            for s in whole.ranges
            if s.depth == stretch.depth and parent.track <= s.track < parent.stop
        )
        if stretch.track > first or (parent.kind == "row" and parent.track < stretch.track):
            stops.add(stretch.track)
    return stops


# The warning of a block or a row that the cut breaks between rows (rule 3 of `rulings()`).
SPLIT = ("block-split-between-rows", "warning")
# The spare cores of a cable go on to the next page.
SPARES_SPLIT = ("cable-spares-split", "warning")


def children(whole: Grid, parent: Range) -> list[Range]:
    """Return the blocks, rows and ends one level inside *parent*, from the top down."""
    return sorted(
        (
            s
            for s in whole.ranges
            if s.depth == parent.depth + 1 and parent.track <= s.track < parent.stop
        ),
        key=lambda s: (s.track, s.stop),
    )


def rule_breaks(whole: Grid) -> tuple[dict[int, int], set[int]]:
    """Return the tracks inside a block or a row where rules 2 and 5 of `rulings()` let a page start, with their levels, and the orphans.

    A boundary is the start of a nested block, the start of what follows
    one, or the start of a child that draws a group sharing none with the
    nearest child before it that draws a group. Its level is the depth of
    the block or the row whose children it falls between. An orphan is
    the first child below a heading, or a track of a block after its
    heading, down to the start of its second child, when its first child
    is a row or an end. The ground row of the symbol above it, on a track of
    kind "close", is no such second child. Only a track that a page can
    start at counts.
    """
    feet = {s.track for s in _feet(whole)}
    bounds: dict[int, int] = {}
    orphans: set[int] = set()
    for parent in whole.ranges:
        found = children(whole, parent)
        for k, child in enumerate(found):
            grouped = [c.groups for c in found[:k] if c.groups]
            if child.track <= parent.track:
                continue
            if k == 0:
                orphans.add(child.track)
            elif (
                child.kind == "block"
                or found[k - 1].kind == "block"
                or (child.groups and grouped and not child.groups & grouped[-1])
            ):
                bounds[child.track] = min(bounds.get(child.track, parent.depth), parent.depth)
    starts = {s.track for s in whole.ranges}
    grounds = {
        s for s in whole.ranges if s.kind == "block" and whole.tracks[s.track].kind == "close"
    }
    for parent in whole.ranges:
        found = [child for child in children(whole, parent) if child not in grounds]
        if parent.kind == "block" and len(found) > 1 and found[0].kind != "block":
            orphans |= {t for t in starts if parent.track < t <= found[1].track}
    usable = {t: level for t, level in bounds.items() if t not in orphans and t in feet}
    return usable, orphans


def innermost(whole: Grid, track: int) -> Range:
    """Return the innermost block or row that holds the tracks on both sides of a cut over *track*."""
    return max(
        (s for s in whole.ranges if s.kind != "end" and s.track < track < s.stop),
        key=lambda s: (s.depth, s.track),
    )


def spare_tracks(whole: Grid, built: BuiltProject) -> dict[int, str]:
    """Return the tag of the cable of each track of *whole* that holds a spare core of the build.

    The spares of a field cable are its cores that no wire ends at. A
    capsule draws them on its last lines, so each capsule
    that draws spares draws the spares of its cable that the build names.
    A pre-made cable draws no spare (`premade_rules`).
    """
    known: dict[tuple[str, str | None], set[str]] = {
        (tag, None): set(cores) for tag, cores in _spare_cores(built).items()
    }
    out: dict[int, str] = {}
    for glyph in whole.glyphs:
        if not glyph.spares:
            continue
        assert glyph.device is not None
        spares = known.get((glyph.device, glyph.cable), set())
        assert set(glyph.spares) == spares, (
            f"the capsule of {glyph.device} draws the spares {sorted(glyph.spares)},"
            f" and the build names {sorted(spares)}"
        )
        stop = glyph.track + glyph.lines
        out.update(dict.fromkeys(range(stop - len(spares), stop), glyph.device))
    return out


def rulings(
    found: Cut, whole: Grid, built: BuiltProject, over: Measure, style: Style = STYLE
) -> None:
    """Assert that the pages of *found* keep the rules of the cut.

    The numbers are those of this list, and the comments of this file
    cite them.

    A top-level block that fits on a page is never split (rule 1). A
    page ends inside a block at the boundaries of the largest pieces
    that do not fit (rule 2), and else between rows, with the warning
    of rule 3 at the innermost block or row that holds the cut. The
    hint names the child of that block or row where the page ends, and
    the text speaks of the piece between boundaries when the block or the
    row holds one. A page that ends at a boundary could not have run on
    to the next boundary of the same level or a larger one (rule 4).
    No page before a cut could run on to the end of a block or a row
    around the cut where a page may end, or to the end of the sheet,
    because a page that ends there can lack some of the arrows at the
    cut. No page ends after a heading alone or after a heading and a
    first row alone, unless no other end fits on the page (rule 5).
    A page that ends among the spare cores of a cable needs the warning
    `cable-spares-split` instead.

    The warning of rule 3 speaks only of the rows that the author wrote.
    *author* is the sheet without the free pins of its
    ZIPLink cables. A piece that fits on a page there gets no warning. In
    another piece, the warning names the pages of the author's rows around
    the cut, and the hint names the author's next row.
    """
    bounds, orphans = rule_breaks(whole)
    count = len(whole.tracks)
    feet = {s.track for s in _feet(whole)}
    (sheet,) = [s for s in built.sheets if str(s.number) == whole.label]
    # What the composer draws when the build lists no free pin on the sheet. A free pin of another
    # sheet can need an arrow here (`ferrule.grid.uses`).
    others = [each for each in built.free_pins if each.sheet != sheet.number]
    author = composed(replace(built, free_pins=others), sheet, style) if built.free_pins else whole
    deepest = max((s.depth for s in whole.ranges), default=0) + 1
    warnings = {
        (f.where.file, f.where.line): f for f in found.findings if f.code == SPLIT[0] if f.where
    }
    labels = {page.piece[0]: page.label for page in reversed(found.pages)}
    tops = [0, *found.tracks, count]
    split: set[tuple[str, int]] = set()

    def fits(first: int, stop: int) -> bool:
        """Say whether a page from *first* up to *stop*, after the cuts of *found* above *first*, fits."""
        above = [t for t in found.tracks if t < first]
        tracks = [*above, *(t for t in (first, stop) if 0 < t < count)]
        piece = len(above) + (first > 0)
        return not any(
            any(over(page))
            for page in splice(whole, built, tracks, found.columns)
            if page.piece[0] == piece
        )

    def pieces_around(group: Range, track: int) -> Iterable[tuple[int, int]]:
        """Each piece around a possible cut between the boundaries of a larger level."""
        level = bounds.get(track, deepest)
        for larger in range(level):
            first = max(
                [
                    group.track,
                    *(t for t, v in bounds.items() if v <= larger and group.track < t < track),
                ]
            )
            stop = min(
                [
                    group.stop,
                    *(t for t, v in bounds.items() if v <= larger and track < t < group.stop),
                ]
            )
            yield first, stop

    def splits_a_piece_that_fits(track: int) -> bool:
        """A later end is not allowed if it would split a block or piece that fits on one page."""
        return any(
            fits(group.track, group.stop)
            or any(fits(first, stop) for first, stop in pieces_around(group, track))
            for group in whole.ranges
            if group.depth == 0 and group.track < track < group.stop
        )

    spares = spare_tracks(whole, built)
    free = tied_pins(built)
    tied = {
        track
        for (track, _), cell in whole.cells.items()
        if cell.glyph is not None
        and whole.glyphs[cell.glyph].cable is not None
        and cell.w is not None
        and cell.w.pin in free
    }
    assert len(author.tracks) == count - len(tied)

    def author_fits(first: int, stop: int) -> bool:
        """Say whether the author's rows from *first* up to *stop* of *whole* fit on one page."""
        here, end = (t - sum(f < t for f in tied) for t in (first, stop))
        pages = [t for t in (here, end) if 0 < t < len(author.tracks)]
        return bool(tied) and not any(
            any(over(page))
            for page in splice(author, built, pages, found.columns)
            if page.piece[0] == (here > 0)
        )

    def label(track: int) -> str:
        return labels[sum(t <= track for t in found.tracks)]

    for k, track in enumerate(found.tracks, start=1):
        top = tops[k - 1]
        if track in spares:
            # The spare cores of a cable go on to the next page with their own warning,
            # and a long ZIPLink cable has many.
            goes = f"from sheet {labels[k - 1]} to sheet {labels[k]}"
            assert any(
                f.code == "cable-spares-split" and goes in f.problem and spares[track] in f.problem
                for f in found.findings
            ), f"the spares of {spares[track]} go on at track {track} with no warning"
            continue
        groups = [g for g in whole.ranges if g.depth == 0 and g.track < track < g.stop]
        own = next(g for g in whole.ranges if g.depth == 0 and g.track <= track < g.stop)
        if groups:
            (group,) = groups
            # The group is split, so it does not fit on a page of its own.
            assert not fits(group.track, group.stop), (
                f"the block of line {group.line} fits on a page, and a page ends inside it"
            )
            level = bounds.get(track)
            around = {group.stop, count}
            first, stop = group.track, group.stop
            # Each piece around the cut, between the boundaries of a larger level, does not fit.
            for first, stop in pieces_around(group, track):
                assert not fits(first, stop), (
                    f"a page ends at track {track} inside the piece from track {first} up to"
                    f" {stop}, which fits on a page"
                )
                around.add(stop)
            before, after = track - 1, track
            while before in tied or before in spares:
                before -= 1
            while after in tied or after in spares:
                after += 1
            goes = f"from sheet {label(before)} to sheet {label(min(after, count - 1))}"
            if level is None and (after >= stop or any(author_fits(first, end) for end in around)):
                assert not any(f.code == SPLIT[0] and goes in f.problem for f in found.findings), (
                    f"a page ends at track {track}, the author's rows fit on one, and it warns"
                )
            elif level is None:
                holder = innermost(whole, after)
                key = (holder.file, holder.line)
                assert key in warnings, f"a page ends between rows at track {track} with no warning"
                split.add(key)
                warning = warnings[key]
                assert goes in warning.problem
                (child,) = [c for c in children(whole, holder) if c.track == after]
                assert str(child.line) in re.findall(r"\d+", warning.hint), (
                    f"the hint names no line {child.line}: {warning.hint}"
                )
                if any(holder.track < t < holder.stop for t in bounds):
                    assert warning.problem.startswith(f"the rows of this {holder.kind}")
                else:
                    assert warning.problem.startswith(
                        f"this {holder.kind} doesn't fit on one sheet"
                    )
        else:
            level = -1
        if level is not None:
            # The page before the cut could not run on to the next boundary that the page
            # after it reaches, of the level of the cut or a larger one.
            while level <= deepest:
                stop = (
                    min(
                        [
                            own.stop,
                            *(t for t, v in bounds.items() if v <= level and track < t < own.stop),
                        ]
                    )
                    if level >= 0
                    else own.stop
                )
                if fits(track, stop):
                    assert not (top < track and fits(top, stop)), (
                        f"the page from track {top} up to {track} could run on to track {stop}"
                    )
                    break
                level += 1
        # A page that runs on to the end of a block or a row around the cut, or to the end of
        # the sheet, can lack some arrows that the page before the cut has at its foot. So
        # the page before the cut could not run on to any of those ends where a page may end.
        later = sorted(
            {
                s.stop
                for s in whole.ranges
                if s.track < track < s.stop and s.stop in feet and s.stop not in orphans
            }
            | {count}
        )
        for stop in later:
            # Rule 2 still applies at the proposed later end: the next page may hold
            # a boundary-delimited piece that fits, so it must not be split to fill this one.
            assert not (top < track and fits(top, stop) and not splits_a_piece_that_fits(stop)), (
                f"the page from track {top} up to {track} could run on to track {stop}"
            )
        if track in orphans:
            # Only when no page ends at a later end that leaves no orphan: neither this page
            # nor one that starts at the last place above the block or the row of the orphan
            # where a page may start with no orphan. A later end is the next place that
            # leaves no orphan, the end of a block or a row around the orphan, or the end of
            # the sheet.
            (parent,) = [
                s
                for s in whole.ranges
                if s.track < track and any(c.track == track for c in children(whole, s))
            ]
            starts = {s.track for s in whole.ranges} | {count}
            fresh = max(top, max(t for t in starts - orphans if t <= parent.track))
            tidy = min(t for t in starts - orphans if t > track)
            prefix = [*found.tracks[: k - 1], *([fresh] if fresh > top else [])]
            for stop in sorted({tidy, *(t for t in later if t not in orphans)}):
                ends = [stop] if stop < count else []
                assert any(
                    any(over(page))
                    for page in splice(whole, built, [*prefix, *ends], found.columns)
                    if page.piece[0] == len(prefix)
                ), (
                    f"a page ends after an orphan at track {track}, and the page could run on to {stop}"
                )
    assert set(warnings) <= split


def band(found: Cut, whole: Grid, built: BuiltProject, k: int, stop: int) -> list[Grid]:
    """Return the pages that the pages after cut *k* of *found* would be, had they ended before track *stop*."""
    tracks = [*found.tracks[:k], *([stop] if stop < len(whole.tracks) else [])]
    return [page for page in splice(whole, built, tracks, found.columns) if page.piece[0] == k]


def full(found: Cut, whole: Grid, built: BuiltProject, over: Measure) -> None:
    """Assert that each page of *found* fits or has an error, that each page before a cut is full, and that no cut could help a page with an error.

    A page before a cut is full when it does not fit with the block, the
    row or the end that the cut refused. No cut helps a page that is too
    long along its rows when the page may end after none of its columns.
    No cut helps the pages that are too long across their rows when they
    fit with none of the ends that the rules allow.
    """
    past = [over(page) for page in found.pages]
    errors = [f.code for f in found.findings if f.level == "error"]
    wide = [page for page, o in zip(found.pages, past, strict=True) if o.along]
    tall = {page.piece[0] for page, o in zip(found.pages, past, strict=True) if o.across}
    assert errors.count("row-too-wide") == len(wide)
    assert len(errors) - len(wide) == len(tall)
    lefts = [0, *found.columns, whole.columns]
    for page in wide:
        left, right = lefts[page.piece[1]], lefts[page.piece[1] + 1]
        assert not {stop for stop in column_stops(whole) if left < stop < right}
    tops = [0, *found.tracks, len(whole.tracks)]
    for k in tall:
        for stop in sorted(track_stops(whole)):
            if tops[k] < stop < tops[k + 1]:
                assert any(any(over(page)) for page in band(found, whole, built, k, stop))
    assert len(found.refused) == len(found.tracks)
    for k, stop in enumerate(found.refused):
        here = [any(o) for page, o in zip(found.pages, past, strict=True) if page.piece[0] == k]
        if stop is None:
            assert any(here)
        else:
            assert not any(here)
            assert any(any(over(page)) for page in band(found, whole, built, k, stop))


def cut_clean(
    built: BuiltProject,
    sheet: BuiltSheet,
    style: Style = STYLE,
    over: Measure | None = None,
) -> Cut:
    """Cut *sheet*, and assert that the pages check clean, give back the sheet and are full.

    The measure is *over*, or else the one of the page of *style*. Each
    wire into a shared pin of a block device is drawn once on the
    pages, by the topmost line that brings it in, and the pages give
    back the sheet. The spans of the sheet are where `unspanned()` asks for
    them, and the cut splits a span only where a page ends.
    """
    over = over or Fitter(built, style)
    whole = composed(built, sheet, style)
    found = cut(whole, built, over)
    assert unexpected(found.pages, built, sheet) == []
    assert undrawn(found.pages, built, sheet) == []
    assert drawn_twice(found.pages, built, sheet) == []
    assert shared_faults(found.pages, built, sheet) == []
    for page in found.pages:
        assert span_faults(page) == []
    assert unspanned(whole, built, sheet, lambda name: spreads(name, style)) == []
    assert pieces(found.pages, whole) == []
    full(found, whole, built, over)
    rulings(found, whole, built, over, style)
    assert uncut(found, whole) == sheet_cells(whole)
    # What stands once in the package can stand on a page of another sheet.
    every = [*found.pages, *(composed(built, s, style) for s in ladders(built) if s is not sheet)]
    assert spares_once(every, built) == []
    assert premade_rules(every, built) == []
    assert spares_of(found.pages) == spares_of([whole])
    assert paired(found) == []
    # A page ends only where a block, a row or an end starts.
    assert set(found.tracks) <= {stretch.track for stretch in whole.ranges}
    assert [page.label for page in found.pages] == [
        f"{whole.label}.{k}" if k else whole.label for k in range(len(found.pages))
    ]
    if len(found.pages) == 1:
        assert found.pages[0] == whole
    return found


@pytest.fixture(scope="module")
def tumbler() -> BuiltProject:
    return ferrule.build(ferrule.record(TUMBLER))


@pytest.fixture(scope="module")
def tumbler_with_one_plc_sheet() -> BuiltProject:
    return ferrule.build(ferrule.record(TUMBLER, source=one_plc_sheet.tumbler_with_one_plc_sheet()))


def _shape(name: str) -> tuple[BuiltProject, BuiltSheet]:
    built = ferrule.build(shapes._record(SHAPES[name]))
    (sheet,) = ladders(built)
    return built, sheet


def _text(text: str) -> tuple[BuiltProject, BuiltSheet]:
    built = ferrule.build(shapes._record(text))
    (sheet,) = ladders(built)
    return built, sheet


def _each(text: str) -> list[tuple[BuiltProject, BuiltSheet]]:
    """Return the build of *text* with each of its ladder sheets, for a shape of several sheets."""
    built = ferrule.build(shapes._record(text))
    return [(built, sheet) for sheet in ladders(built)]


# The shapes with contacts on the return side of a load.
ODD_RETURNS = {"odd return to a terminal", "odd return to the right rail"}
# Shapes where terminals keep the point that they are on, where a part of one pole stands on
# a row of three lines, and where a point and a terminal share an Or.
TANGLES = {
    "an Or whose branches are all terminals, with its name started again by a later block, Hypothesis",
    "an Or of three lines with a one-pole branch beside a branch that ends at terminals, Hypothesis",
    "an Or with a branch from a named point through a terminal, over a row that starts at a "
    "terminal, Hypothesis",
}
# The usual run cuts the drawings of `USUAL`: the ones that a test here names, the shapes of
# `TANGLES` and `ODD_RETURNS`, and one shape in 12. `make test-hypothesis` cuts every shape.
USUAL = {
    SHORT_1_3,
    SHORT_2_1,
    LONG,
    WIDE,
    HEADER,
    *TANGLES,
    *ODD_RETURNS,
    *sorted(SHAPES)[::12],
}


def sweep(names: Iterable[str], usual: Collection[str]) -> list[ParameterSet]:
    """Return a test case for each of *names*. The usual run takes only those in *usual*."""
    return [
        pytest.param(name, marks=() if name in usual else pytest.mark.hypothesis)
        for name in sorted(names)
    ]


# ── Every drawing ─────────────────────────────────────────────────────


@WAYS
def test_each_sheet_of_tumbler_fits_on_one_page(tumbler, flow: Flow) -> None:
    for sheet in ladders(tumbler):
        assert len(cut_clean(tumbler, sheet, directed(STYLE, flow)).pages) == 1


@WAYS
def test_each_sheet_of_tumbler_and_the_pump_cuts_to_small_pages_that_check_clean(
    tumbler, flow: Flow
) -> None:
    counts = [
        len(cut_clean(tumbler, sheet, directed(SMALL, flow)).pages) for sheet in ladders(tumbler)
    ]
    assert max(counts) > 1
    pump = ferrule.build(ferrule.record(PUMP))
    counts = [len(cut_clean(pump, sheet, directed(LOW, flow)).pages) for sheet in ladders(pump)]
    assert max(counts) > 1


@pytest.fixture(scope="module")
def tumbler_from_pws1() -> BuiltProject:
    """Return Tumbler with the rows of sheet 4 fed from PWS1, and not from the terminals of TB2.

    No row has a core of a cable. Its rows are shorter, so each one fits on a small page.
    """
    head, sheet, rest = pages.tumbler_without_cores().partition(
        'with Sheet("PLC", show=[PLC1, R5_8]):'
    )
    fed = head.replace('("V1", "V2"):        TB2.P', '("V1", "V2"):        DC_24V')
    rows = rest.replace("with power(TB2.P):", "with power(DC_24V):", 1)
    assert fed != head and rows != rest
    return ferrule.build(ferrule.record(TUMBLER, source=fed + sheet + rows))


@WAYS
def test_a_cut_between_the_rows_of_a_span_gives_each_page_its_own_span(
    tumbler_from_pws1: BuiltProject, flow: Flow
) -> None:
    # A low level page and the small upright page break the outputs of PLC1 on Tumbler sheet 4,
    # Y1 to Y4, over two pages: the outputs are one Group, too tall for the page, so the cut
    # breaks them between rows. Each page draws its outputs as one box, or as a part when one
    # is left. One wire runs into V1, so the first box draws V1 and the box on the next page
    # draws no V1. The level page is a little taller than LOW, so that two rows of outputs fit
    # with the ends of their box. The page has no box around a location, because that box takes
    # some of the room.
    tumbler = replace(tumbler_from_pws1, panels=())
    low = sized(LOW, height=264)
    (sheet,) = [s for s in tumbler.sheets if s.number == 4]
    found = cut_clean(tumbler, sheet, directed(SMALL if flow == UPRIGHT else low, flow))
    outputs = [
        [
            (g.parts or (g.part or "",), g.pins)
            for g in page.glyphs
            if (g.part or "").startswith("y")
        ]
        for page in found.pages
    ]
    held = [boxes for boxes in outputs if boxes]
    assert len(held) == 2
    ins = [w for boxes in held for _, pins in boxes for w, _ in pins]
    assert ins[0] == "V1"
    assert all(w is None for w in ins[1:])
    assert sorted(p for boxes in held for parts, _ in boxes for p in parts) == [
        f"y[{n}]" for n in range(1, 5)
    ]


@pytest.mark.parametrize(
    ("children", "spans"),
    [
        (
            "with wire(PLC1.y[1]): load(R1)\nwith wire(PLC1.y[2]): load(R2)\n"
            "with wire(PLC1.y[1]): load(R3)\n",
            [("y[1]", "y[2]")],
        ),
        ("sense(PLC1.x[1])\nsense(PLC1.x[2])\nsense(PLC1.x[1])\n", [("x[1]", "x[2]")]),
        (
            "with wire(PLC1.y[1]): load(R1)\nwith wire(PLC1.y[2]): load(R2)\n"
            "with wire(PLC1.y[1]): load(R3)\nwith wire(PLC1.y[2]): load(R4)\n",
            [("y[1]", "y[2]"), ("y[1]", "y[2]")],
        ),
    ],
)
def test_a_run_of_a_span_ends_where_a_part_would_appear_twice(
    children: str, spans: list[tuple[str, ...]]
) -> None:
    # The run Y1, Y2 ends at the second Y1, which starts a run of its own.
    built, sheet = _text(bank(children))
    whole = composed(built, sheet)
    assert [g.parts for g in whole.glyphs if g.parts] == spans
    cut_clean(built, sheet)
    # A span taken apart, and a span that runs on over the repeated part, are both faults.
    index = next(i for i, g in enumerate(whole.glyphs) if g.parts)
    glyph = whole.glyphs[index]
    longer = replace(glyph, parts=(*glyph.parts, glyph.parts[0]), lines=glyph.lines + 1)
    apart = split(glyph, (glyph.track + 1,))
    assert apart is not None
    for wrong in (apart, (longer,)):
        glyphs = (*whole.glyphs[:index], *wrong, *whole.glyphs[index + 1 :])
        assert unspanned(replace(whole, glyphs=glyphs), built, sheet, _spreads)


def _spreads(name: str) -> bool:
    return spreads(name, STYLE)


def test_the_check_reports_a_span_split_on_its_page(tumbler) -> None:
    # Sheet 4 of Tumbler draws X1 to X6 of PLC1 as one span on one page.
    (sheet,) = [s for s in tumbler.sheets if s.number == 4]
    whole = composed(tumbler, sheet)
    (index,) = [i for i, g in enumerate(whole.glyphs) if g.parts and g.part == "x[1]"]
    glyph = whole.glyphs[index]
    halved = split(glyph, (glyph.track + 2,))
    assert halved is not None
    top, rest = halved
    halves = (*whole.glyphs[:index], top, *whole.glyphs[index + 1 :], rest)
    assert pieces([whole], whole) == []
    assert pieces([replace(whole, glyphs=halves)], whole)


# Hypothesis found a drawing like this one. The row of CB2 has one line, so the build reports
# a line-count error, and the grid still draws the breaker on three.
UNSPLIT = """\
from ferrule import *
from ferrule.hardware.generic import *

P, N1 = Rail.supply("P", "N1")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    CB2 = Breaker("CB2", poles=3)
    LS1 = LimitSwitch("LS1")
    TB = Strip("TB", T=Terminals(2))
with Sheet("S"):
    with power(P, ret=N1):
        with wire(CB1):
            with wire(CB2):
                with wire(LS1.no):
                    feed(TB[1])
                    feed(TB[2])
"""


def test_the_cut_ends_no_page_inside_a_glyph_that_cannot_split(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # The composer starts the feed to TB:2 after the last line of the breaker. The test turns that
    # rule off, so that the feed starts on the second line.
    monkeypatch.setattr(_Composer, "_free", lambda self, item, at, column: at)
    built, sheet = _text(UNSPLIT)
    assert "line-count" in {f.code for f in built.findings}
    whole = composed(built, sheet)
    (breaker,) = [g for g in whole.glyphs if g.text == "CB2"]
    (second,) = [s for s in whole.ranges if s.kind == "end" and s.track > breaker.track]
    assert second.track < breaker.track + breaker.lines
    assert split(breaker, (second.track,)) is None
    # A page of three tracks would end above TB:2, through the breaker. The cut keeps the block
    # on one page, and reports it as too tall.
    found = cut_clean(built, sheet, over=counted(3, 99))
    assert found.tracks == ()
    assert "row-not-drawn" in {f.code for f in found.findings}


def test_a_cut_under_a_name_of_several_points_leaves_it_whole() -> None:
    # The name T1 stands once over the three rails of the block below. Its lines stand side
    # by side on one track, so a cut over a later track runs below it.
    built, sheet = _text(
        shapes.drawing(
            "    with power(L1, L2, L3):\n"
            "        with wire(CB1) as T1: ...\n"
            "    with power(T1): load(MTR1)\n"
        )
    )
    (name,) = [g for g in composed(built, sheet).glyphs if g.across and g.text == "T1"]
    assert name.lines == 3
    assert split(name, range(name.track + 1, name.track + name.lines + 1)) == (name,)


# Two blocks from a bank that Hypothesis found, each with the style that cut it the wrong way
# when the composer decided from the pages of an earlier cut where each shared pin is drawn.
# On the short "us" page, upright, a row of PLC1's outputs at the top of a page drew no line
# into V1, and the row below it drew V1. On the small page, a cut between two columns
# made pages that the composer had not seen.
SHORT_US = sized(PRESETS["us"], height=0.6 * PRESETS["us"].page_height)
BANKS = {
    "the outputs of a PLC on a short upright page": (
        bank(
            "with power(TB.P, ret=N2):\n"
            "    sense(PLC1.x[1])\n"
            "with power(TB.P):\n"
            "    load(R1)\n"
            "    load(R2)\n"
            "    with wire(LS1.no): load(R3)\n"
            "with power(TB.P):\n"
            "    with wire(Or(And(LS2.no, LS3.no), LS4.no, LS5.no)): load(R4)\n"
            "    load(R5)\n"
            "    load(R6)\n"
            "load(R7)\n"
            "sense(PLC1.x[2])\n"
            "sense(PLC1.x[3])\n"
            "sense(PLC1.x[4])\n"
            "feed(TB2[1])\n"
            "with power(TB.P, ret=N2):\n"
            "    sense(PLC1.x[5])\n"
            "sense(PLC1.x[6])\n"
            "sense(PLC1.x[7])\n"
            "load(R8)\n"
            "with wire(PLC1.y[1]): load(R9)\n"
            "sense(PLC1.x[8])\n"
            "with power(TB.P):\n"
            "    feed(TB2[2])\n"
            "feed(TB2[3])\n"
            "with wire(Or(And(LS6.no, LS7.no), LS8.no, And(LS9.no, LS10.no))): load(R10)\n"
            "feed(TB2[4])\n"
            "with power(TB.P, ret=N2):\n"
            "    with wire(LS11.no): load(R11)\n"
            "    load(R12)\n"
            "    with wire(Or(LS12.no, And(LS13.no, LS14.no), And(LS15.no, LS16.no))): load(R13)\n"
            "with power(TB.P):\n"
            "    load(R14)\n"
            "    with power(TB.P, ret=N2):\n"
            "        load(R15)\n"
            "        with wire(Or(And(LS17.no, LS18.no), LS19.no, LS20.no)): load(R16)\n"
            "    with wire(PLC1.y[2]): load(R17)\n"
            "with wire(Or(LS21.no, And(LS22.no, LS23.no), LS24.no)): load(R18)\n"
            "with wire(PLC1.y[3]): load(R19)\n"
            "load(R20)\n"
            "with power(TB.P, ret=N2):\n"
            "    feed(TB2[5])\n"
            "    with power(TB.P):\n"
            "        with wire(PLC1.y[4]): load(R21)\n"
            "    with power(TB.P):\n"
            "        with wire(Or(LS25.no, LS26.no)): load(R22)\n"
            "        load(R23)\n"
            "with wire(LS27.no): load(R24)\n"
            "with wire(PLC1.y[5]): load(R25)\n"
            "load(R26)\n"
            "with wire(LS28.no): load(R27)\n"
            "with power(TB.P):\n"
            "    feed(TB2[6])\n"
            "    with power(TB.P):\n"
            "        with wire(Or(LS29.no, LS30.no, And(LS31.no, LS32.no))): load(R28)\n"
            "        with wire(PLC1.y[6]): load(R29)\n"
            "        with wire(Or(LS33.no, And(LS34.no, LS35.no), LS36.no)): load(R30)\n"
            "with wire(Or(And(LS37.no, LS38.no), LS39.no, LS40.no)): load(R31)\n"
        ),
        SHORT_US,
        UPRIGHT,
    ),
    "a bank cut between two columns of a small page": (
        bank(
            "sense(PLC1.x[1])\n"
            "load(R1)\n"
            "with wire(PLC1.y[1]): load(R2)\n"
            "with wire(LS1.no): load(R3)\n"
            "with power(TB.P, ret=N2):\n"
            "    feed(TB2[1])\n"
            "    sense(PLC1.x[2])\n"
            "with wire(Or(And(LS2.no, LS3.no), LS4.no, And(LS5.no, LS6.no))): load(R4)\n"
            "with wire(LS7.no): load(R5)\n"
            "with wire(Or(LS8.no, And(LS9.no, LS10.no), And(LS11.no, LS12.no))): load(R6)\n"
            "with power(TB.P):\n"
            "    with power(TB.P, ret=N2):\n"
            "        load(R7)\n"
            "load(R8)\n"
            "with wire(Or(LS13.no, LS14.no)): load(R9)\n"
            "with wire(Or(And(LS15.no, LS16.no), LS17.no)): load(R10)\n"
            "with power(TB.P):\n"
            "    feed(TB2[2])\n"
            "with wire(LS18.no): load(R11)\n"
            "feed(TB2[3])\n"
            "with wire(PLC1.y[2]): load(R12)\n"
            "load(R13)\n"
            "with power(TB.P):\n"
            "    with wire(Or(And(LS19.no, LS20.no), And(LS21.no, LS22.no))): load(R14)\n"
            "    with power(TB.P):\n"
            "        load(R15)\n"
            "        feed(TB2[4])\n"
            "    feed(TB2[5])\n"
            "with power(TB.P):\n"
            "    with wire(LS23.no): load(R16)\n"
            "with power(TB.P):\n"
            "    with wire(PLC1.y[3]): load(R17)\n"
            "with wire(PLC1.y[4]): load(R18)\n"
            "with wire(LS24.no): load(R19)\n"
            "with power(TB.P, ret=N2):\n"
            "    with power(TB.P, ret=N2):\n"
            "        sense(PLC1.x[3])\n"
            "    sense(PLC1.x[4])\n"
            "with wire(LS25.no): load(R20)\n"
            "sense(PLC1.x[5])\n"
            "with power(TB.P, ret=N2):\n"
            "    with wire(PLC1.y[5]): load(R21)\n"
            "    with power(TB.P):\n"
            "        with wire(PLC1.y[6]): load(R22)\n"
            "        with wire(LS26.no): load(R23)\n"
            "    load(R24)\n"
            "with wire(Or(And(LS27.no, LS28.no), LS29.no, And(LS30.no, LS31.no))): load(R25)\n"
            "load(R26)\n"
        ),
        SMALL,
        LEVEL,
    ),
}


@pytest.mark.parametrize("name", BANKS)
def test_the_pages_of_a_block_from_a_bank_draw_its_shared_pin_once(name: str) -> None:
    text, page, flow = BANKS[name]
    style = directed(page, flow)
    built = ferrule.build(shapes._record(text))
    (sheet,) = ladders(built)
    found = cut_clean(built, sheet, style)
    assert len(found.pages) > 1
    pages = [page.placed.grid for page in package(built, style).pages]
    assert shared_faults(pages, built, sheet) == []
    assert drawn_twice(pages, built, sheet) == []
    assert undrawn(pages, built, sheet) == []


@WAYS
def test_a_lower_output_fed_by_a_wire_of_its_own_keeps_its_shared_pin(flow: Flow) -> None:
    # V1 of PLC1 takes two wires: one from the bank to Y1's row, and one from TB2-1 to Y2's
    # row. Both are conductors, so the pages draw both lines into V1. The small upright page
    # puts the two rows on two pages, and every other page holds both. It is a little taller
    # than SMALL, so that a whole upright row fits, with the terminals and the address of PLC1.
    small = sized(SMALL, height=368)
    text = bank("with wire(PLC1.y[1]): load(R1)\nwith wire(TB2[1], PLC1.y[2]): load(R2)\n")
    built = ferrule.build(shapes._record(text))
    (sheet,) = ladders(built)
    into = sorted(w.id for w in built.wires if w.end == PinId("PLC1", "V1"))
    assert printed(into) == ["TB2:1>PLC1:V1", "TB:1>PLC1:V1"]
    for style in (STYLE, small):
        found = cut_clean(built, sheet, directed(style, flow))
        drawn = {
            (glyph.part, str(cell.w.pin))
            for page in found.pages
            for cell in page.cells.values()
            if cell.glyph is not None and cell.w is not None and "W" in cell.sides
            for glyph in [page.glyphs[cell.glyph]]
            if glyph.device == "PLC1"
        }
        assert drawn == {("y[1]", "PLC1:V1"), ("y[2]", "PLC1:V1")}
        assert len(found.pages) == (2 if style is small and flow == UPRIGHT else 1)


# Blocks where several outputs of PLC1 take a line in at V1. Some rows bring in the wire from
# the block's rail, and some bring in a wire of their own from a terminal of TB2.
INTO_V1 = {
    "a rail and a terminal": bank(
        "with wire(PLC1.y[1]): load(R1)\n"
        "with wire(TB2[1], PLC1.y[2]): load(R2)\n"
        "with wire(PLC1.y[3]): load(R3)\n"
        "with wire(TB2[2], PLC1.y[4]): load(R4)\n"
    ).replace("with power(TB.P, ret=N1):", "with power(P, ret=N1):"),
    "three terminals": bank(
        "".join(f"with wire(TB2[{k}], PLC1.y[{k}]): load(R{k})\n" for k in (1, 2, 3))
    ),
    "the bank": bank("".join(f"with wire(PLC1.y[{k}]): load(R{k})\n" for k in (1, 2, 3))),
}


@pytest.mark.parametrize("name", INTO_V1)
@pytest.mark.parametrize("style", [STYLE, SMALL], ids=["page", "small"])
def test_the_checks_catch_a_missing_or_an_extra_line_into_a_shared_pin(
    name: str, style: Style
) -> None:
    # Each wire into V1 is drawn by the topmost row that brings it in. Taking that row's line
    # away undraws the wire. Giving a lower row that brings in the same wire a pin or a line of
    # its own draws the wire twice. The checks read the wires, so they catch both, on one
    # page or on many.
    built = ferrule.build(shapes._record(INTO_V1[name]))
    (sheet,) = ladders(built)
    found = cut_clean(built, sheet, style).pages
    lines = takes(built, sheet).lines
    owners = 0
    others = 0
    for k, page in enumerate(found):
        for at, cell in sorted(page.cells.items()):
            glyph = None if cell.glyph is None else page.glyphs[cell.glyph]
            if glyph is None or glyph.device != "PLC1" or glyph.kind != "part":
                continue
            if cell.w is not None and cell.w.pin == PinId("PLC1", "V1"):
                owners += 1
                assert cell.w.wire is not None
                cut_off = replace(cell, sides=cell.sides.replace("W", ""))
                fewer = _changed(found, k, at, cut_off)
                assert any(str(cell.w.wire) in f for f in undrawn(fewer, built, sheet)), at
                assert shared_faults(fewer, built, sheet) == []
                continue
            others += 1
            part = glyph.parts[cell.line or 0] if glyph.parts else glyph.part
            # The wire that the row brings into V1, which a row above draws.
            ((_, wire),) = lines["PLC1", part, 0]
            for extra in (
                replace(cell, w=Port(PinId("PLC1", "V1"), None, wire=wire), sides="W" + cell.sides),
                replace(cell, sides="W" + cell.sides),
            ):
                more = _changed(found, k, at, extra)
                assert shared_faults(more, built, sheet), (at, extra)
                if extra.w is not None:
                    assert drawn_twice(more, built, sheet), (at, extra)
    wires = {w.id for w in built.wires if w.end == PinId("PLC1", "V1")}
    assert owners == len(wires)
    assert others == 3 + (name == "a rail and a terminal") - len(wires)


def _changed(found: Sequence[Grid], k: int, at: tuple[int, int], cell: Cell) -> list[Grid]:
    """Return *found* with *cell* at *at* of page *k*."""
    cells = dict(found[k].cells)
    cells[at] = cell
    return [*found[:k], replace(found[k], cells=cells), *found[k + 1 :]]


# Issue #512: a boundary inside a row separates two groups of the PLC.
BANK_BOUNDARY = """\
from ferrule.hardware.automationdirect import *
from ferrule import *
from ferrule.hardware.generic import *
MAIN = Location("Main")
with MAIN:
    P, N1 = Rail.supply("P", neutral="N1", volts="24vdc")
    P2, N2 = Rail.supply("P2", neutral="N2", volts="24vdc")
with MAIN:
    TB = Strip("TB", P=Bank(1), N=Bank(1))
    PLC1 = C0_10DD2E_D("PLC1", "PLC").spare()
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    R3 = ControlRelay("R3").spare("contact")
    R4 = ControlRelay("R4").spare("contact")
    R5 = ControlRelay("R5").spare("contact")
    R6 = ControlRelay("R6").spare("contact")
    R7 = ControlRelay("R7").spare("contact")
    R8 = ControlRelay("R8").spare("contact")
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    LS3 = LimitSwitch("LS3")
    LS4 = LimitSwitch("LS4")
    LS5 = LimitSwitch("LS5")
with Sheet("S"):
    with power(TB.P, ret=N1):
        load(R1)
        load(R2)
        with wire(LS1.no, LS2.no, LS3.no): load(R3)
        sense(PLC1.x[1])
        with wire(LS4.no):
            load(R4)
            sense(PLC1.x[2])
            load(R5)
            sense(PLC1.x[3])
        load(R6)
        with wire(LS5.no):
            load(R7)
            sense(PLC1.x[4])
            sense(PLC1.x[5])
            load(R8)
        sense(PLC1.x[6])
"""


def test_a_piece_that_fits_on_its_own_keeps_the_earlier_boundary() -> None:
    built, sheet = _text(BANK_BOUNDARY)
    found = cut_clean(built, sheet, SMALL)
    # The page from track 10 could end at 14, but this would split the whole piece
    # from 12 to 15, which fits on one page (rule 2).
    assert found.tracks[-2:] == (10, 12)
    whole = composed(built, sheet, SMALL)
    over = Fitter(built, SMALL)
    assert all(not any(over(page)) for page in band(found, whole, built, len(found.tracks) - 1, 14))
    tracks = (*found.tracks[:-1], 14)
    later = replace(found, tracks=tracks, pages=splice(whole, built, tracks, found.columns))
    with pytest.raises(AssertionError, match="inside the piece from track 12 up to 15"):
        rulings(later, whole, built, over, SMALL)


def test_a_fixed_set_of_blocks_from_a_bank_cuts_to_small_pages_that_check_clean() -> None:
    # Hypothesis's pytest plugin puts the `hypothesis` marker on every test that `given`
    # decorates, and the usual run leaves that marker out. So `given` decorates a function
    # inside this test.
    @settings(
        max_examples=6,
        derandomize=True,
        database=None,
        deadline=None,
        suppress_health_check=shapes.SLOW,
    )
    @given(bank_blocks())
    def run(text: str) -> None:
        built = ferrule.build(shapes._record(text))
        for style in (SMALL, SMALL_UPRIGHT, directed(SHORT_US, UPRIGHT)):
            for sheet in ladders(built):
                cut_clean(built, sheet, style)

    run()


@pytest.mark.parametrize(("fed", "size", "back", "two", "later"), BANK_KNOBS)
def test_a_fixed_set_of_sheets_from_a_bank_cuts_to_small_pages_that_check_clean(
    fed: bool, size: int, back: bool, two: bool, later: bool
) -> None:
    # A bank that is full, or that nothing feeds, cuts as cleanly as one with room.
    # `given` decorates a function inside the test, as above.
    @settings(
        max_examples=3,
        derandomize=True,
        database=None,
        deadline=None,
        suppress_health_check=shapes.SLOW,
    )
    @given(bank_sheets(fed, size, back, two, later))
    def run(text: str) -> None:
        built = ferrule.build(shapes._record(text))
        for sheet in ladders(built):
            cut_clean(built, sheet, SMALL)

    run()


@settings(max_examples=100, deadline=None, suppress_health_check=shapes.SLOW)
@given(
    text=st.tuples(
        st.booleans(), st.sampled_from(BANK_SIZES), st.booleans(), st.booleans(), st.booleans()
    ).flatmap(lambda knobs: bank_sheets(*knobs))
)
def test_every_sheet_from_a_bank_cuts_to_small_pages_that_check_clean(text: str) -> None:
    built = ferrule.build(shapes._record(text))
    for sheet in ladders(built):
        cut_clean(built, sheet, SMALL)


def _long(rails: str, strips: str, relays: int, switches: int, rows: str) -> str:
    """Return a drawing with relays R1 up and switches LS1 up, whose sheets are *rows*."""
    return (
        "from ferrule import *\n"
        "from ferrule.hardware.automationdirect import *\n"
        "from ferrule.hardware.generic import *\n"
        f'{rails}\nwith Location("Main"):\n{strips}'
        '    PLC1 = C0_10DD2E_D("PLC1", "PLC").spare()\n'
        + "".join(
            f'    R{n} = ControlRelay("R{n}").spare("contact")\n' for n in range(1, relays + 1)
        )
        + "".join(f'    LS{n} = LimitSwitch("LS{n}")\n' for n in range(1, switches + 1))
        + rows
    )


# Sheets that Hypothesis runs of the test over every sheet from a bank found (#205). `cut_clean()`
# said that a page of each could run on by one track. In three of them, that longer page would
# split a piece that fits on one page, so the page has to end where it does (`rulings()`).
LONG_SHEETS = {
    "a nested bank with another nested in it": _long(
        'P, N1, N2 = Rail("P"), Rail("N1"), Rail("N2")',
        """\
    TB = Strip("TB", P=Bank(1), N=Bank(1))
    TC = Strip("TC", P=Bank(1))
""",
        19,
        32,
        """\
with Sheet("S"):
    with power(P): feed(TB.P)
    with power(P): feed(TC.P)
    with power(N1): feed(TB.N)
    with power(TB.P, ret=TB.N):
        with wire(LS7.no):
            load(R1)
            load(R2)
            with wire(LS6.no):
                load(R3)
                load(R4)
                load(R5)
                with wire(LS1.no, LS2.no, LS3.no, LS4.no, LS5.no): load(R6)
        load(R7)
        with power(TC.P):
            with wire(LS18.no):
                load(R8)
                with wire(Or(And(LS8.no, LS9.no), LS10.no, LS11.no, And(LS12.no, LS13.no))): load(R9)
                with wire(LS14.no): sense(PLC1.x[1])
                with wire(Or(And(LS15.no, LS16.no), LS17.no)): load(R10)
            with power(TB.P, ret=N2):
                with power(TB.P):
                    sense(PLC1.x[2])
                    sense(PLC1.x[3])
                    load(R11)
                    with wire(LS19.no): load(R12)
                with wire(LS21.no):
                    load(R13)
                    with wire(LS20.no): load(R14)
        with wire(LS22.no, LS23.no, LS24.no): load(R15)
        with wire(LS27.no):
            load(R16)
            with wire(LS25.no): sense(PLC1.x[4])
            with wire(LS26.no): sense(PLC1.x[5])
        with wire(LS28.no, LS29.no, LS30.no, LS31.no): load(R17)
        with wire(LS32.no): load(R18)
with Sheet("S2"):
    with power(TB.P, ret=TB.N):
        load(R19)
""",
    ),
    "one strip and a block for each of two returns": """\
from ferrule import *
from ferrule.hardware.automationdirect import *
from ferrule.hardware.generic import *
P, N2, N1 = Rail.supply("P", "N2", neutral="N1", volts="24vdc")
with Location("Main"):
    TB = Strip("TB", P=Bank(1), N=Bank(1))
    PLC1 = C0_10DD2E_D("PLC1", "PLC").spare()
    R = [ControlRelay(f"R{n}").spare("contact") for n in range(14)]
    LS = [LimitSwitch(f"LS{n}") for n in range(39)]
with Sheet("S"):
    with power(TB.P, ret=N1):
        with wire(LS[7].no):
            load(R[1])
            with wire(LS[1].no, LS[2].no): load(R[2])
            with wire(Or(And(LS[3].no, LS[4].no), And(LS[5].no, LS[6].no))): load(R[3])
        with wire(LS[8].no): load(R[4])
    with power(TB.P, ret=N1):
        with wire(LS[9].no): load(R[5])
        with wire(LS[10].no): load(R[6])
        with wire(LS[12].no):
            with wire(LS[11].no): load(R[7])
        with wire(LS[13].no): sense(PLC1.x[3])
        with wire(LS[22].no):
            with wire(LS[21].no):
                with wire(Or(And(LS[14].no, LS[15].no), LS[16].no, LS[17].no, LS[18].no, And(LS[19].no, LS[20].no))): load(R[8])
                sense(PLC1.x[4])
            sense(PLC1.x[5])
        with wire(LS[27].no):
            with wire(LS[23].no): sense(PLC1.x[6])
            with wire(LS[24].no, LS[25].no, LS[26].no): load(R[9])
        with power(TB.P, ret=N2):
            with wire(LS[36].no):
                with wire(LS[28].no, LS[29].no, LS[30].no, LS[31].no, LS[32].no): load(R[10])
                with wire(LS[33].no): sense(PLC1.x[7])
                with wire(LS[34].no, LS[35].no): load(R[11])
        with wire(LS[37].no): load(R[12])
        with wire(LS[38].no): load(R[13])
""",
    "two strips, each fed first": _long(
        """\
P, N1 = Rail.supply("P", neutral="N1", volts="24vdc")
P2, N2 = Rail.supply("P2", neutral="N2", volts="24vdc")""",
        """\
    TB = Strip("TB", P=Bank(1), N=Bank(1))
    TC = Strip("TC", P=Bank(1))
""",
        18,
        28,
        """\
with Sheet("S"):
    with power(P): feed(TB.P)
    with power(P): feed(TC.P)
    with power(TC.P, ret=N1):
        load(R1)
        load(R2)
        with power(TC.P):
            with power(TB.P):
                load(R3)
                with wire(Or(And(LS1.no, LS2.no), And(LS3.no, LS4.no), And(LS5.no, LS6.no))): load(R4)
                with wire(Or(LS7.no, LS8.no)): load(R5)
                with wire(Or(And(LS9.no, LS10.no), LS11.no)): load(R6)
            with wire(LS12.no):
                load(R7)
                sense(PLC1.x[1])
                sense(PLC1.x[2])
            with wire(LS13.no): sense(PLC1.x[3])
        with wire(LS14.no, LS15.no): load(R8)
        with wire(LS19.no):
            load(R9)
            load(R10)
            with wire(LS16.no, LS17.no, LS18.no): load(R11)
        with wire(LS23.no):
            load(R12)
            load(R13)
            with wire(LS20.no): load(R14)
            with wire(LS22.no):
                load(R15)
                with wire(LS21.no): sense(PLC1.x[4])
                sense(PLC1.x[5])
        with wire(LS24.no, LS25.no, LS26.no): load(R16)
        with wire(LS27.no): load(R17)
    with power(TB.P, ret=N1):
        with wire(LS28.no): load(R18)
""",
    ),
    "five blocks from one strip": _long(
        """\
P, N1 = Rail.supply("P", neutral="N1", volts="24vdc")
P2, N2 = Rail.supply("P2", neutral="N2", volts="24vdc")""",
        """\
    TB = Strip("TB", P=Bank(1), N=Bank(1))
""",
        17,
        41,
        """\
with Sheet("S"):
    with power(P): feed(TB.P)
    with power(TB.P, ret=N1):
        with wire(LS1.no, LS2.no): load(R1)
        with wire(LS3.no): sense(PLC1.x[1])
        with wire(Or(And(LS4.no, LS5.no), LS6.no, LS7.no, LS8.no, And(LS9.no, LS10.no))): load(R2)
        with wire(LS11.no):
            load(R3)
            load(R4)
        load(R5)
        with wire(Or(And(LS12.no, LS13.no), LS14.no, LS15.no, And(LS16.no, LS17.no))): load(R6)
    with power(TB.P, ret=N1):
        with wire(Or(LS18.no, LS19.no, And(LS20.no, LS21.no))): load(R7)
        sense(PLC1.x[2])
        load(R8)
        with wire(LS22.no, LS23.no): load(R9)
    with power(TB.P, ret=N1):
        with wire(LS24.no): load(R10)
        with wire(LS25.no): load(R11)
    with power(TB.P, ret=N1):
        with wire(PLC1.y[1]): load(R12)
        with wire(LS26.no, LS27.no, LS28.no, LS29.no, LS30.no): load(R13)
        with wire(LS31.no): load(R14)
        sense(PLC1.x[3])
        with wire(LS32.no):
            load(R15)
            sense(PLC1.x[4])
            sense(PLC1.x[5])
        with wire(LS33.no, LS34.no, LS35.no, LS36.no, LS37.no): load(R16)
        with wire(Or(And(LS38.no, LS39.no), And(LS40.no, LS41.no))): load(R17)
""",
    ),
}


@pytest.mark.parametrize("name", LONG_SHEETS)
def test_a_long_sheet_from_a_bank_cuts_to_small_pages_that_check_clean(name: str) -> None:
    for built, sheet in _each(LONG_SHEETS[name]):
        cut_clean(built, sheet, SMALL)


@pytest.mark.parametrize("name", sweep(SHAPES, USUAL))
def test_the_shape_cuts_to_pages_that_check_clean(name: str) -> None:
    for built, sheet in _each(SHAPES[name]):
        found = cut_clean(built, sheet)
        # Only a row drawn past the frame is cut between two columns, and a few rows besides.
        if "past the frame" not in name and "too long for the sheet" not in name:
            assert bool(found.columns) == (name in COLUMN_CUTS)
        # No row and no block is taller or wider than a sheet. A row gets an info when a cut
        # between two columns goes through it.
        # A block taller than a sheet that the cut breaks between rows gets a warning,
        # which `cut_clean` checks.
        assert {(f.code, f.level) for f in found.findings} - {SPLIT, SPARES_SPLIT} == (
            {("row-too-wide", "info")} if found.columns else set()
        )
        small = cut_clean(built, sheet, SMALL)
        codes = {(f.code, f.level) for f in small.findings}
        assert codes <= {
            SPLIT,
            SPARES_SPLIT,
            ("row-not-drawn", "error"),
            ("block-too-tall", "error"),
            ("row-too-wide", "info"),
            ("row-too-wide", "error"),
        }
        assert (("row-too-wide", "info") in codes) == bool(small.columns)


def test_the_small_page_cuts_many_shapes_both_ways() -> None:
    both = 0
    for name in sorted(SHAPES)[::12]:
        cuts = [
            cut(composed(built, sheet), built, Fitter(built, SMALL))
            for built, sheet in _each(SHAPES[name])
        ]
        both += any(found.tracks and found.columns for found in cuts)
    assert both >= 10


# ── Drawings that need more than one page ─────────────────────────────


def test_the_rail_of_the_deep_drawing_has_its_arrow_down_on_the_third_page() -> None:
    built, sheet = _text(DEEP)
    assert len(cut_clean(built, sheet).pages) == 3
    found = cut_clean(built, sheet, SHORT)
    # The last block starts below the one before it, since no page keeps its heading from
    # its first row. Its one row holds no nested block, so it breaks
    # between rows, with a warning at each row that holds a cut.
    assert [page.label for page in found.pages] == ["2", "2.1", "2.2", "2.3"]
    assert {(f.code, f.level) for f in found.findings} == {SPLIT}
    held = [DEEP.splitlines()[f.where.line - 1].strip() for f in found.findings if f.where]
    assert held == ["with wire(T2):", "with wire(T1):"]
    third = found.pages[2]
    down = {
        str(_point(third, g)): (g.track, g.text, g.page) for g in third.glyphs if g.kind == "onward"
    }
    last = len(third.tracks) - 1
    assert down["L1"] == (last, "L1", "2.3")
    assert set(down) == {"L1", "L2", "L3"}
    first = {
        g.text: (g.track, g.page) for g in found.pages[3].glyphs if g.kind == "from" and g.text
    }
    assert first == {"L1": (0, "2.2"), "L2": (0, "2.2"), "L3": (0, "2.2")}


@pytest.mark.parametrize("name", [SHORT_1_3, SHORT_2_1])
def test_a_drawing_with_a_short_on_two_poles_cuts_to_pages_with_no_finding(name: str) -> None:
    built, sheet = _shape(name)
    found = cut_clean(built, sheet)
    assert len(found.pages) > 1
    assert found.findings == ()
    assert found.columns == ()


@pytest.mark.parametrize("name", sorted(TANGLES))
def test_a_tangled_shape_cuts_to_pages_that_check_clean(name: str) -> None:
    built, sheet = _shape(name)
    assert cut_clean(built, sheet).findings == ()
    cut_clean(built, sheet, over=COUNTED)


# ── What a cut adds ───────────────────────────────────────────────────


def _four_rows(tmp_path: Path) -> tuple[BuiltProject, BuiltSheet, Grid, int]:
    """Return a block of four rows, with the track of its third row."""
    built = build_text(tmp_path, pages.panel(pages.block(1, 4)), "panel.py")[1]
    (sheet,) = ladders(built)
    whole = composed(built, sheet)
    third = sorted(stretch.track for stretch in whole.ranges if stretch.depth == 1)[2]
    return built, sheet, whole, third


def test_a_cut_between_two_rows_adds_an_arrow_and_a_name_for_each_rail(tmp_path: Path) -> None:
    built, sheet, whole, third = _four_rows(tmp_path)
    first, last = splice(whole, built, [third])
    assert (first.label, last.label) == ("2", "2.1")
    arrows = [(g.text, g.page, first.cells[g.track, g.column].sides) for g in first.glyphs[-2:]]
    names = [(g.text, g.page, last.cells[g.track, g.column].sides) for g in last.glyphs[-2:]]
    assert sorted(arrows) == [("N1", "2.1", "N"), ("P", "2.1", "N")]
    assert sorted(names) == [("N1", "2", "S"), ("P", "2", "S")]
    assert {g.kind for g in first.glyphs[-2:]} == {"onward"}
    assert {g.kind for g in last.glyphs[-2:]} == {"from"}
    assert {first.cells[g.track, g.column].token for g in first.glyphs[-2:]} == {"arrow"}
    assert {last.cells[g.track, g.column].token for g in last.glyphs[-2:]} == {"name"}
    assert (first.tracks[-1].kind, last.tracks[0].kind) == ("arrows", "names")
    assert (first.piece, last.piece) == ((0, 0), (1, 0))
    assert len(first.tracks) + len(last.tracks) == len(whole.tracks) + 2
    assert unexpected((first, last), built, sheet) == []


def test_a_cut_that_no_line_goes_through_adds_nothing() -> None:
    text = shapes.RAILS + (
        'with Location("Main"):\n'
        '    CB1 = Breaker("CB1", poles=3)\n'
        '    CB2 = Breaker("CB2", poles=3)\n'
        '    MTR1 = Motor("MTR1").pin(Earth, PE)\n'
        '    MTR2 = Motor("MTR2").pin(Earth, PE)\n'
        'with Sheet("S"):\n'
        "    with power(L1, L2, L3):\n"
        "        with wire(CB1) as T1: ...\n"
        "        with wire(CB2) as T2: ...\n"
        "    with power(T1): load(MTR1)\n"
        "    with power(T2): load(MTR2)\n"
    )
    built, sheet = _text(text)
    whole = grid(built, sheet)
    tracks = [stretch.track for stretch in whole.ranges if stretch.depth == 0][1:]
    found = splice(whole, built, tracks)
    assert len(found) == 3
    assert not [g for page in found for g in page.glyphs if g.kind in CUT_KINDS]
    assert sum(len(page.tracks) for page in found) == len(whole.tracks)
    assert unexpected(found, built, sheet) == []


def test_a_cut_through_a_glyph_is_refused() -> None:
    # The block from T1 starts under one glyph that names its three lines.
    rows = (
        "    with power(L1, L2, L3):\n        with wire(CB1) as T1: ...\n"
        "    with power(T1): load(MTR1)\n"
    )
    built, sheet = _text(shapes.drawing(rows))
    whole = grid(built, sheet)
    glyph = next(g for g in whole.glyphs if g.across and g.lines > 1)
    with pytest.raises(ValueError, match="a cut runs through"):
        splice(whole, built, columns=[glyph.column + 1])


def _drawn(found: Cut) -> tuple[list[object], set[frozenset[NodeId]]]:
    """Return what the pages of *found* draw and join, with no place and no wire number.

    The arrows and names of the cut are left out, because their number
    follows the place of each block on the sheet. The capsule of a cable
    counts by its cores, because only rows that follow each other share one.
    """
    glyphs = sorted(
        str((g.kind, g.symbol, lines, pins, g.nc))
        for page in found.pages
        for g in page.glyphs
        if g.kind not in CUT_KINDS
        for lines, pins in (
            [(1, pin) for pin in g.pins] if g.symbol in CAPSULES else [(g.lines, g.pins)]
        )
    )
    nets = {
        frozenset(name for p in net.ports for name in (p.pin, *p.names) if name is not None)
        for net in joined(found.pages)
    }
    return list(glyphs), {net for net in nets if net}


@pytest.mark.parametrize("name", sweep(TURNED, sorted(TURNED)[::8]))
def test_the_pages_draw_and_join_the_same_with_the_blocks_in_reverse_order(name: str) -> None:
    built, sheet = _shape(name)
    other, turned = _text(TURNED[name])
    for over in (None, COUNTED):
        one = cut_clean(built, sheet, over=over)
        two = cut_clean(other, turned, over=over)
        assert _drawn(one) == _drawn(two)
        assert sorted(f.code for f in one.findings) == sorted(f.code for f in two.findings)


# One page of this drawing fits only when a lane gives up its room on one side.
CLOSE = "a name of several points, a nested and and or, on the block, 1 lines"


@pytest.mark.parametrize("name", sweep(["DEEP", *SHAPES], ["DEEP", CLOSE, *sorted(SHAPES)[::45]]))
def test_each_page_of_a_cut_places_with_room_for_its_arrows_and_prints_the_other_page(
    name: str,
) -> None:
    for (built, sheet), style in product(
        _each(SHAPES.get(name, DEEP)), (directed(SHORT, UPRIGHT), SMALL)
    ):
        found = cut(composed(built, sheet), built, Fitter(built, style))
        assert unexpected(found.pages, built, sheet) == []
        for page in found.pages:
            put = place(page, layers(page, built, style), style)
            # The rules of a placed page hold, and the page is the same in another
            # order of its glyphs.
            sound(put)
            other = permuted(page, 1)
            assert picture(place(other, layers(other, built, style), style)) == (picture(put))
            texts = {text.text for each in put.puts for text in each.texts}
            assert {g.page for g in page.glyphs if g.kind in CUT_KINDS} <= texts


# ── What the check demands of a cut ───────────────────────────────────


def _without_glyph(page: Grid, index: int) -> Grid:
    """Return *page* without the cell of glyph *index*, which leaves its line loose."""
    glyph = page.glyphs[index]
    cells = dict(page.cells)
    del cells[glyph.track, glyph.column]
    return replace(page, cells=cells)


@pytest.mark.parametrize(
    ("style", "fits"),
    [(sized(STYLE, height=3000), True), (SMALL, False), (SMALL_UPRIGHT, False)],
    ids=["fits", "level", "upright"],
)
def test_each_page_that_the_cut_keeps_is_placed_to_the_end_once(
    style: Style, fits: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    ended: list[Grid] = []

    def noted(page: Grid, *args: Any) -> Trial:
        found = trial(page, *args)
        if found.page is not None:
            ended.append(page)
        return found

    monkeypatch.setattr("ferrule.grid.sheet.trial", noted)
    built, sheet = _text(DEEP)
    fitter = Fitter(built, style)
    pages = cut(composed(built, sheet, style), built, fitter).pages
    for page in pages:
        put = fitter.placed(page)
        assert picture(put) == picture(place(page, layers(page, built, style), style))
    assert [ended.count(page) for page in pages] == [1] * len(pages)
    assert (len(pages) == 1) == fits


def _switches(rows: Sequence[Sequence[str]], named: Collection[int]) -> str:
    """Return a drawing with a row of limit switches for each of *rows*, which lists their descriptions.

    Each row ends at a relay. A row whose index is in *named* ends at an
    `as` name, and a second sheet loads the relay from that name.
    """
    devices, one, two, n = "", "", "", 0
    for i, row in enumerate(rows):
        contacts = []
        for said in row:
            n += 1
            contacts.append(f"LS{n}.no")
            devices += f'    LS{n} = LimitSwitch("LS{n}"{said and f", {said!r}"})\n'
        devices += f'    R{i} = ControlRelay("R{i}").spare("contact")\n'
        header = f"        with wire({', '.join(contacts)})"
        if i in named:
            one += f"{header} as W{i}_CALL_FOR_HEAT: ...\n"
            two += f"    with power(W{i}_CALL_FOR_HEAT, ret=N): load(R{i})\n"
        else:
            one += f"{header}: load(R{i})\n"
    return (
        "from ferrule import *\nfrom ferrule.hardware.generic import *\n\n"
        f'P, N = Rail.supply("P", "N")\nwith Location("Main"):\n{devices}'
        f'with Sheet("One"):\n    with power(P, ret=N):\n{one}with Sheet("Two"):\n{two}'
    )


def _compared(
    text: str, style: Style, monkeypatch: pytest.MonkeyPatch
) -> tuple[Package, Counter[str]]:
    """Return the pages of *text*, and how often each question ended a placement early.

    Each such answer must be the answer of a placement that goes to its end.
    """
    early: Counter[str] = Counter()
    asked = Fitter.__call__

    def checked(self: Fitter, page: Grid, /, *ask: Any) -> Over:
        found = asked(self, page, *ask)
        if ask and settles(*ask, *found):
            early[str(*ask)] += 1
            whole = asked(Fitter(self.built, self.style, self.room, self.taken), page)
            too_long = whole.along or (ask[0] == "fits" and whole.across)
            assert too_long, f"{ask[0]}: {found} and {whole} on {page.label}"
        return found

    monkeypatch.setattr(Fitter, "__call__", checked)
    return package(ferrule.build(shapes._record(text)), style), early


# The page breaks of the next two tests depend on how this text wraps.
LONG_TEXT = "runs overtemperature on overtemperature runs on overtemperature fan overtemperature while while"


def test_an_early_answer_moves_no_page_break_beside_an_arrow_over_its_text(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """The first page holds all three rows.

    Its second way is too long both ways. A placement that ends early sees only
    that it is too long across the rows.
    """
    text = _switches([[""], ["", "", LONG_TEXT, ""], [""]], {0})
    found, early = _compared(text, sized(PRESETS["iec"], 360, 470), monkeypatch)
    sizes = [(len(p.placed.grid.tracks), p.placed.grid.columns) for p in found.pages]
    assert sizes == [(4, 7), (4, 8), (2, 5)]
    assert early["fits"] and early["along"]


def test_a_sheet_that_fits_only_with_closer_lanes_is_one_page() -> None:
    """The question "fits" refuses this sheet (`ferrule.grid.place.trial`), so the cut doesn't ask it first."""
    switches = "".join(f'    LS{n} = LimitSwitch("LS{n}")\n' for n in (*range(1, 10), 11))
    built, sheet = _each(f"""\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Input

class Meter(Device):
    current = Input("I1", "I2")

P, N = Rail.supply("P", "N")
with Location("Main"):
{switches}
    LS10 = LimitSwitch("LS10", "{LONG_TEXT}")
    CT1 = CurrentTransformer("CT1")
    PM1 = Meter("PM1")
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
with Sheet("One"):
    with power(P, ret=N):
        with wire(LS1.no, LS2.no, Or(LS3.no, LS4.no), Or(LS5.no, LS6.no)): load(R1)
        with wire(Or(LS7.no, LS8.no), CT1, LS9.no, LS10.no, LS11.no) as CALL_FOR_HEAT: ...
with Sheet("Two"):
    with power(CALL_FOR_HEAT, ret=N): load(R2)
    with power(CT1): sense(PM1.current)
""")[0]
    style = sized(PRESETS["iec"], 432, 663)
    whole = composed(built, sheet, style)
    assert cut(whole, built, Fitter(built, style)).pages == (whole,)


def test_a_page_that_closer_lanes_shorten_by_more_than_they_spare_fits_its_frame() -> None:
    """Closer lanes move a wire number of the long row, and the description beside it takes fewer lines.

    With the whole length of the page before, ferrule doesn't expect closer
    lanes to save enough, and the page would reach past its frame.
    """
    said = {9: "on house water the is in circulation boiler the", 14: "and on a the house stop"}
    switches = "".join(
        f'    LS{n} = LimitSwitch("LS{n}", "{said.get(n, "")}")\n' for n in range(1, 28)
    )
    relays = "".join(f'    R{n} = ControlRelay("R{n}").spare("contact")\n' for n in range(12))
    below = "".join(f"        with wire(LS{n + 16}.no): load(R{n})\n" for n in range(3, 12))
    built, _ = _text(f"""\
from ferrule import *
from ferrule.hardware.generic import *

P, N = Rail.supply("P", "N")
with Location("Main"):
{switches}{relays}
with Sheet("One"):
    with power(P, ret=N):
        with wire(LS1.no): load(R0)
        with wire(
            Or(LS2.no, LS3.no), Or(LS4.no, LS5.no), LS6.no, Or(LS7.no, LS8.no), LS9.no,
            Or(LS10.no, LS11.no), Or(LS12.no, LS13.no), LS14.no, Or(LS15.no, LS16.no), LS17.no,
        ): load(R1)
        with wire(LS18.no): load(R2)
    with power(P, ret=N):
{below}""")
    style = sized(directed(PRESETS["iec"], UPRIGHT), 800, 1036.58)
    fitter = Fitter(built, style)
    for page in package(built, style).pages:
        size = page.placed.width, page.placed.height
        assert past(size, fitter.rows(page.placed.grid), style) == (False, False), page.label


WORDS = "fan runs while the old boiler house is on and water has overtemperature".split()


def _random_rows(seed: int) -> str:
    """Return a drawing of 4 to 6 rows with up to 8 switches, made from *seed*. The first row ends at a name."""
    rng = random.Random(seed)
    rows = [
        [" ".join(rng.choices(WORDS, k=rng.choice((0, 0, 1, 5, 12)))) for _ in range(switches)]
        for switches in rng.choices(range(1, 9), k=rng.randint(4, 6))
    ]
    return _switches(rows, {i for i in range(len(rows)) if i == 0 or rng.random() < 0.5})


def _texts(style: Style, times: float) -> Style:
    """Return *style* with each text of the rows *times* as large."""
    types = {role.name: getattr(style.types, role.name) for role in fields(style.types)}
    for role in ("zone", "title", "package", "caption"):
        del types[role]
    larger = {role: replace(own, size=times * own.size) for role, own in types.items()}
    return replace(style, types=replace(style.types, **larger))


@pytest.mark.parametrize(
    ("seed", "times", "paper"),
    cross(
        [
            pytest.param(seed, id=str(seed), marks=() if seed < 24 else pytest.mark.hypothesis)
            for seed in range(16, 40)
        ],
        {f"texts x {times}": times for times in (1, 1.5, 2)},
        {f"{w} x {h}": (w, h) for w, h in ((380, 524), (560, 480))},
    ),
)
def test_an_early_answer_of_an_upright_page_is_the_answer_of_the_whole_placement(
    seed: int, times: float, paper: tuple[float, float], monkeypatch: pytest.MonkeyPatch
) -> None:
    """A page with an arrow over its text is placed in several ways, and an early end can pick another way.

    The drawings 17 and 19 have pages where a placement that ended early on
    the side across the rows would pick another way. So no question of the cut
    lets a placement end early for that side alone.
    """
    style = sized(PRESETS["iec"], *paper)
    _, early = _compared(_random_rows(seed), _texts(style, times), monkeypatch)
    assert early


@cache
def deep(short: bool = True) -> tuple[BuiltProject, BuiltSheet, tuple[Grid, ...]]:
    """Return the deep drawing and its pages, for the short page or for the counted one."""
    built, sheet = _text(DEEP)
    over = Fitter(built, SHORT) if short else COUNTED
    return built, sheet, cut(composed(built, sheet), built, over).pages


@pytest.mark.parametrize("short", [True, False], ids=["short", "counted"])
def test_the_check_reports_each_missing_arrow_and_name_of_a_cut(short: bool) -> None:
    built, sheet, found = deep(short)
    count = 0
    for k, page in enumerate(found):
        for index, glyph in enumerate(page.glyphs):
            if glyph.kind not in CUT_KINDS:
                continue
            count += 1
            fewer = (*found[:k], _without_glyph(page, index), *found[k + 1 :])
            faults = check_pages(fewer, built, sheet)
            assert faults, f"{glyph.kind} {glyph.text} on {page.label}"
            # The other end of the line has no partner, and it says so.
            assert [f for f in faults if f.kind == "continued" and f.page == glyph.page]
    assert count > 10


def _renamed(found: tuple[Grid, ...], k: int, index: int, to: str | None) -> tuple[Grid, ...]:
    """Return *found* with glyph *index* of page *k* naming the page *to*."""
    page = found[k]
    glyphs = list(page.glyphs)
    glyphs[index] = replace(glyphs[index], page=to)
    return (*found[:k], replace(page, glyphs=tuple(glyphs)), *found[k + 1 :])


def test_the_check_reports_an_arrow_that_names_the_wrong_page() -> None:
    built, sheet, found = deep()
    index = next(i for i, g in enumerate(found[0].glyphs) if g.kind == "onward")
    # The line ends at the arrow, so the wire through the cut is not drawn either.
    faults = check_pages(_renamed(found, 0, index, "2.3"), built, sheet)
    assert {f.page for f in faults if f.kind == "continued"} == {"2", "2.1"}
    assert {f.kind for f in faults} <= {"continued", "undrawn", "false"}
    faults = check_pages(_renamed(found, 0, index, None), built, sheet)
    assert {f.page for f in faults if f.kind == "continued"} == {"2", "2.1"}


def test_the_check_reports_an_arrow_and_a_name_that_pair_two_pages_not_side_by_side() -> None:
    built, sheet, found = deep()
    # A rail goes down through the first three pages in one column. Its arrow on the first
    # page and its name on the third name each other, and the two stand in facing places.
    arrow = next(i for i, g in enumerate(found[0].glyphs) if g.kind == "onward")
    column = found[0].glyphs[arrow].column
    name = next(i for i, g in enumerate(found[2].glyphs) if g.kind == "from" and g.column == column)
    wrong = _renamed(_renamed(found, 0, arrow, "2.2"), 2, name, "2")
    faults = check_pages(wrong, built, sheet)
    assert {"2", "2.2"} <= {f.page for f in faults if f.kind == "continued"}
    (first,) = [f for f in faults if f.kind == "continued" and f.page == "2"]
    assert "goes on to page 2.1, and its arrow names page 2.2" in first.text


def _marked(page: Grid, at: tuple[int, int], port: Port) -> Grid:
    """Return *page* with *port* on the cell at *at*, which is a name or an arrow."""
    cells = dict(page.cells)
    cells[at] = replace(cells[at], w=port)
    return replace(page, cells=cells)


@pytest.mark.parametrize("name", sweep(["DEEP", "tumbler", *SHAPES], ["DEEP", "tumbler"]))
def test_the_pages_report_a_blanked_name_or_arrow_when_the_sheet_does(name: str, tumbler) -> None:
    # A name or an arrow of the sheet loses its point, its names or both. The arrows and
    # names of the cut stay, and they must not stand in for what the sheet lost.
    built = tumbler if name == "tumbler" else ferrule.build(shapes._record(SHAPES.get(name, DEEP)))
    tried = 0
    for sheet in ladders(built):
        whole = composed(built, sheet)
        for measured in (Fitter(built, SHORT), COUNTED, counted(30, 40)):
            found = cut(whole, built, measured)
            if len(found.pages) < 2:
                continue
            assert unexpected(found.pages, built, sheet) == []
            for k, (page, top, left, over, _, before, _) in enumerate(placed(found, whole)):
                for at, cell in sorted(page.cells.items()):
                    glyph = None if cell.glyph is None else page.glyphs[cell.glyph]
                    if cell.token not in ("name", "arrow") or cell.w is None:
                        continue
                    if glyph is not None and glyph.kind in CUT_KINDS:
                        continue
                    on = (at[0] - over + top, at[1] - before + left)
                    for port in (
                        Port(None, None, cell.w.names),
                        Port(None, cell.w.point, ()),
                        Port(None, None, ()),
                    ):
                        if port == cell.w:
                            continue
                        tried += 1
                        one = check(_marked(whole, on, port), built, sheet)
                        pages = (*found.pages[:k], _marked(page, at, port), *found.pages[k + 1 :])
                        many = check_pages(pages, built, sheet)
                        assert sorted((f.kind, f.text) for f in one) == sorted(
                            (f.kind, f.text) for f in many
                        ), f"{port} at {at} of page {page.label}"
    assert tried or name not in ("DEEP", "tumbler")


def test_the_check_reports_an_arrow_and_a_name_that_stand_for_a_point_off_their_line() -> None:
    built, sheet, found = deep()
    # The arrow and the name answer each other, and both stand for the point of another rail.
    arrow = next(g for g in found[0].glyphs if g.kind == "onward")
    other = next(
        _point(found[0], g)
        for g in found[0].glyphs
        if g.kind == "onward" and _point(found[0], g) != _point(found[0], arrow)
    )
    assert other is not None
    first = _marked(found[0], (arrow.track, arrow.column), Port(None, other))
    second = _marked(found[1], (0, arrow.column), Port(None, other))
    faults = check_pages((first, second, *found[2:]), built, sheet)
    assert {f.kind for f in faults} == {"continued"}
    assert {f.page for f in faults} == {"2", "2.1"}
    assert all(f"stands for {other}" in f.text for f in faults)


@pytest.mark.parametrize(
    "name", sweep(["DEEP", "tumbler", *SHAPES], ["DEEP", "tumbler", *sorted(SHAPES)[::80]])
)
def test_the_cut_ends_and_its_cuts_rise_at_any_size_of_page(name: str, tumbler) -> None:
    built = tumbler if name == "tumbler" else ferrule.build(shapes._record(SHAPES.get(name, DEEP)))
    for sheet in ladders(built):
        whole = composed(built, sheet)
        ways = [counted(tall, wide) for tall in (0, 3, 7, 12, 20, 33) for wide in (200, 30, 6)]
        # The first page has no room above its title band, and the last is a strip.
        for wide, tall in [(1224, 54), (300, 250), (90, 792)]:
            style = sized(STYLE, width=wide, height=tall)
            ways += [Fitter(built, directed(style, flow)) for flow in (LEVEL, UPRIGHT)]
        for over in ways:
            found = cut(whole, built, over)
            assert list(found.tracks) == sorted(set(found.tracks))
            assert list(found.columns) == sorted(set(found.columns))
            assert unexpected(found.pages, built, sheet) == []
            full(found, whole, built, over)


def test_the_check_reports_a_name_of_a_cut_for_another_point() -> None:
    built, sheet, found = deep()
    page = found[1]
    index = next(i for i, g in enumerate(page.glyphs) if g.kind == "from")
    glyph = page.glyphs[index]
    cell = page.cells[glyph.track, glyph.column]
    other = next(
        _point(page, g)
        for g in page.glyphs
        if g.kind == "from" and _point(page, g) != _point(page, glyph)
    )
    cells = dict(page.cells)
    assert cell.w is not None
    cells[glyph.track, glyph.column] = replace(cell, w=replace(cell.w, point=other))
    faults = check_pages((found[0], replace(page, cells=cells), *found[2:]), built, sheet)
    # The name is no name of its point to the check, so it shorts nothing. It answers no arrow.
    assert {f.page for f in faults if f.kind == "continued"} == {found[0].label, page.label}
    assert "short" not in {f.kind for f in faults}


def test_two_pages_of_a_point_with_no_arrow_and_no_name_are_reported(tmp_path: Path) -> None:
    built, sheet, whole, third = _four_rows(tmp_path)
    first, last = splice(whole, built, [third])
    bare = tuple(
        replace(
            page,
            cells={
                at: cell
                for at, cell in page.cells.items()
                if cell.glyph is None or page.glyphs[cell.glyph].kind not in CUT_KINDS
            },
        )
        for page in (first, last)
    )
    assert "loose" in {f.kind for f in check_pages(bare, built, sheet)}


# ── Where the pages end ───────────────────────────────────────────────


def _coils(page: Grid) -> list[str]:
    return [g.device for g in page.glyphs if g.kind == "end" and g.device]


_RET = "    with power(P, ret=N1):\n"

# The drawings of tests/page_drawings.py, and a few blocks of plain rows around the size of a page.
PAGE_CASES = {
    "three rows": pages.panel(pages.block(1, 3)),
    "nine rows": pages.panel(pages.block(1, 9)),
    "ten rows": pages.panel(pages.block(1, 10)),
    "eleven rows": pages.panel(pages.block(1, 11)),
    "twelve rows": pages.panel(pages.block(1, 12)),
    "seventeen rows": pages.panel(pages.block(1, 17)),
    "eighteen rows": pages.panel(pages.block(1, 18)),
    "thirty rows": pages.panel(pages.block(1, 30)),
    "blocks of 6 and 8 rows": pages.panel(pages.block(1, 6) + pages.block(7, 8)),
    "blocks of 8 and 8 rows": pages.panel(pages.block(1, 8) + pages.block(9, 8)),
    "blocks of 2 and 15 rows": pages.panel(pages.block(1, 2) + pages.block(3, 15)),
    "blocks of 3 and 10 rows": pages.panel(pages.block(1, 3) + pages.block(4, 10)),
    "blocks of 3 and 14 rows": pages.panel(pages.block(1, 3) + pages.block(4, 14)),
    "blocks of 8 and 10 rows": pages.panel(pages.block(1, 8) + pages.block(9, 10)),
    "blocks of 20 and 20 rows": pages.panel(pages.block(1, 20) + pages.block(21, 20)),
    "return rows, 29 named and 10 wired": pages.ret_rows(range(1, 30), range(30, 40)),
    "return rows, 34 named and 5 wired": pages.ret_rows(range(6, 40), range(1, 6)),
    "twelve motors": pages.motors(12),
    "three motors": pages.motors(3),
    "sixteen rows under a fuse": pages.panel(
        _RET + "        with wire(FU1):\n" + pages.rows(1, 16, 12)
    ),
    "sixteen rows from a fuse that a feed lands on": pages.panel(
        '    with power(P): feed(FU1)\n    with power(FU1["2"], ret=N1):\n' + pages.rows(1, 16)
    ),
    "a block from a name of the sheet before": pages.panel(
        "    with power(P):\n        with wire(LS40.no) as X: ...\n",
        "    with power(X, ret=N1):\n" + pages.rows(1, 16),
    ),
    "an or of thirty switches": pages.panel(
        _RET
        + f"        with wire(Or({', '.join(f'LS{n}.no' for n in range(1, 31))})): load(R1)\n"
        + pages.block(31, 2)
    ),
    "an or of nine switches": pages.panel(
        _RET + f"        with wire(Or({', '.join(f'LS{n}.no' for n in range(1, 10))})): load(R1)\n"
    ),
    "the guards of Tumbler and 14 more": pages.tumbler_guards(14),
    # A reference beside a part of a block lists the figure on each page whose rows draw the part.
    "a block on two sheets": pages.TWO_SHEETS,
    "a block whose groups run over pages and sheets": pages.card(20),
    # A cable's capsule splits where a page ends, and its spares stand on the last page.
    "a cable of 32 cores on 30 rows": pages.long_cable(30),
}
DRAWINGS = SHAPES | {f"page case: {name}": text for name, text in PAGE_CASES.items()}
# The drawings with a row whose header alone is taller than a page.
TOO_TALL_ROWS = {"page case: an or of thirty switches"}


# The usual run checks the drawings of the page tests and the shapes of `USUAL`.
@pytest.mark.parametrize("name", sweep(DRAWINGS, {*USUAL, *set(DRAWINGS) - set(SHAPES)}))
def test_each_drawing_draws_as_pages_that_check_clean(tmp_path: Path, name: str) -> None:
    if name in SHAPES:
        built = ferrule.build(shapes._record(SHAPES[name]))
    else:
        built = build_text(tmp_path, DRAWINGS[name], "panel.py")[1]
    # The pages of the package print every reference and leave room for the figures.
    whole = package(built, Style())
    # Only the Or of thirty switches has a row taller than a page.
    errors = [f.code for f in whole.findings if f.level == "error"]
    assert errors == (["row-not-drawn"] if name in TOO_TALL_ROWS else [])
    for sheet in ladders(built):
        grids = [page.placed.grid for page in whole.pages if page.number == sheet.number]
        assert grids
        assert unexpected(grids, built, sheet) == []
    assert page_checks.package_faults(built, whole, Style()) == []


@pytest.mark.parametrize("count", [12, 13, 14, 15, 26, 27, 28])
def test_a_row_added_below_a_block_moves_only_rows_of_its_last_page(
    tmp_path: Path, count: int
) -> None:
    coils = []
    for rows in (count, count + 1):
        built = build_text(tmp_path, pages.panel(pages.block(1, rows)), f"panel{rows}.py")[1]
        (sheet,) = ladders(built)
        found = cut_clean(built, sheet)
        coils.append({coil: k for k, page in enumerate(found.pages) for coil in _coils(page)})
    fewer, more = coils
    # The last page ends at no arrow. With one more row below it, the page may end at the
    # arrows of a cut, and they take the room of its last row.
    last = max(fewer.values())
    ends = [coil for coil, k in fewer.items() if k == last]
    moved = [coil for coil, k in fewer.items() if more[coil] != k]
    # The rows that move are the last rows of the last page, and they start the next page.
    assert moved == ends[len(ends) - len(moved) :]
    assert all(more[coil] == last + 1 for coil in moved)


def test_a_block_taller_than_a_page_with_no_boundary_breaks_between_rows_and_says_so(
    tmp_path: Path,
) -> None:
    # Rule 3: a block of thirty rows holds no nested block and no Group,
    # so the cut breaks it between rows, and warns at the block with the row to split at.
    text = pages.panel(pages.block(1, 30))
    built = build_text(tmp_path, text, "panel.py")[1]
    (sheet,) = ladders(built)
    found = cut_clean(built, sheet)
    assert len(found.pages) > 1
    (warning,) = found.findings
    assert (warning.code, warning.level) == SPLIT
    lines = text.splitlines()
    assert warning.where is not None
    assert lines[warning.where.line - 1].strip() == "with power(P, ret=N1):"
    goes = [f"from sheet {a.label} to sheet {b.label}" for a, b in pairwise(found.pages)]
    assert warning.problem == (
        "this block doesn't fit on one sheet, and it holds no nested power() block and no Group"
        f" of a device to break at, so it goes on between two rows {_words(goes)}"
    )
    rows = [
        next(s for s in composed(built, sheet).ranges if s.track == track and s.kind == "row")
        for track in found.tracks
    ]
    assert all(lines[row.line - 1].strip().startswith("with wire(") for row in rows)
    at = ("line " if len(rows) == 1 else "lines ") + _words([str(row.line) for row in rows])
    assert warning.hint == (
        f"split the block into power() blocks at {at}, or nest its rows in power() blocks, so"
        " that a page can end between two blocks"
    )
    coils = [_coils(page) for page in found.pages]
    assert sum(coils, []) == [f"R{n}" for n in range(1, 31)]
    # Each later page starts with the names of both rails, and each earlier one ends with arrows.
    for page in found.pages[1:]:
        assert sorted(g.text for g in page.glyphs if g.kind == "from") == ["N1", "P"]
    for page in found.pages[:-1]:
        assert sorted(g.text for g in page.glyphs if g.kind == "onward") == ["N1", "P"]


def _words(items: Sequence[str]) -> str:
    """Return *items* as a list in words, such as "a, b and c"."""
    return ", ".join(items[:-1]) + " and " + items[-1] if len(items) > 1 else items[0]


def test_a_row_ends_at_arrows_below_its_header_when_its_body_does_not_fit_there() -> None:
    built, sheet = _shape(HEADER)
    whole = composed(built, sheet)
    found = cut_clean(built, sheet, SHORT)
    assert {(f.code, f.level) for f in found.findings} == {SPLIT}
    # The first thing in the body of a row starts below the row's header, and a page ends there.
    below: set[int] = set()
    for row in whole.ranges:
        body = [
            stretch.track
            for stretch in whole.ranges
            if stretch.depth == row.depth + 1 and row.track <= stretch.track < row.stop
        ]
        if row.kind == "row" and body and min(body) > row.track:
            below.add(min(body))
    assert below & set(found.tracks)


# ── The rules of the cut ──────────────────────────────────────────────


def _loads(first: int, stop: int, indent: str = "") -> str:
    return "".join(f"{indent}load(R{n})\n" for n in range(first, stop))


# A block from a bank: R1, then three nested blocks of four loads each.
NESTED = bank(
    "load(R1)\n"
    + "".join(
        "with power(TB.P, ret=N2):\n" + _loads(first, first + 4, "    ") for first in (2, 6, 10)
    )
)
# A block from a bank: R1, then a nested block that holds R2 and two nested blocks of three
# loads, then a nested block of four loads.
TREE = bank(
    "load(R1)\n"
    "with power(TB.P, ret=N2):\n"
    "    load(R2)\n"
    "    with power(TB.P, ret=N2):\n" + _loads(3, 6, "        ") + "    with power(TB.P, ret=N2):\n"
    "" + _loads(6, 9, "        ") + "with power(TB.P, ret=N2):\n" + _loads(9, 13, "    ")
)
# A block from a bank of twelve loads, with no nested block and no Group.
FLAT = bank(_loads(1, 13))
# A sheet from a bank that a Hypothesis run of the test of every sheet from a bank found. On the
# small page the last block fits on no page. The page that starts at the row of R5 is too wide
# when it ends above R7, because the arrow of rail N1 at its foot reaches past the right edge.
# The same page fits when it runs on to the end of the sheet, where it has no arrows.
FOOT = """\
from ferrule import *
from ferrule.hardware.generic import *
MAIN = Location("Main")
P, N1 = Rail.supply("P", "N1")
with MAIN:
    TB = Strip("TB", P=Bank(1), N=Bank(1))
    TC = Strip("TC", P=Bank(1))
    R1 = ControlRelay("R1").spare("contact")
    R2 = ControlRelay("R2").spare("contact")
    R3 = ControlRelay("R3").spare("contact")
    R4 = ControlRelay("R4").spare("contact")
    R5 = ControlRelay("R5").spare("contact")
    R6 = ControlRelay("R6").spare("contact")
    R7 = ControlRelay("R7").spare("contact")
    LS1 = LimitSwitch("LS1")
    LS2 = LimitSwitch("LS2")
    LS3 = LimitSwitch("LS3")
    LS4 = LimitSwitch("LS4")
    LS5 = LimitSwitch("LS5")
    LS6 = LimitSwitch("LS6")
    LS7 = LimitSwitch("LS7")
    LS8 = LimitSwitch("LS8")
with Sheet("S"):
    with power(TB.P, ret=N1):
        with power(TB.P):
            load(R1)
            load(R2)
    with power(TC.P, ret=N1):
        with wire(LS1.no, LS2.no): load(R3)
    with power(TB.P, ret=N1):
        with wire(LS8.no):
            load(R4)
            with wire(LS3.no): load(R5)
            with wire(Or(And(LS4.no, LS5.no), And(LS6.no, LS7.no))): load(R6)
        load(R7)
"""
# FOOT with one more block after the wide one. The rows of R3 and R8 share the terminal TC-1, so
# a line runs down from it past the wide block. The page that ends before the block of R8 has
# the arrow of that line at its foot.
_R7 = '    R7 = ControlRelay("R7").spare("contact")\n'
TAIL = (
    FOOT.replace(_R7, _R7 + _R7.replace("R7", "R8"))
    .replace('Strip("TC", P=Bank(1))', 'Strip("TC", T=Terminals(1, wires=3))')
    .replace("power(TC.P, ret=N1)", "power(P, ret=N1)")
    .replace("wire(LS1.no, LS2.no)", "wire(TC[1], LS1.no, LS2.no)")
    + "    with power(P, ret=N1):\n        with wire(TC[1]): load(R8)\n"
)
RULED = {"NESTED": NESTED, "TREE": TREE, "FLAT": FLAT, "DEEP": DEEP, "FOOT": FOOT, "TAIL": TAIL}


def _ruled(name: str) -> tuple[BuiltProject, BuiltSheet, Grid]:
    built, sheet = _text(RULED[name])
    return built, sheet, grid(built, sheet)


def _blocks(whole: Grid, depth: int) -> list[Range]:
    return sorted(
        (s for s in whole.ranges if s.kind == "block" and s.depth == depth), key=lambda s: s.track
    )


def test_a_block_that_fits_on_a_page_of_its_own_is_never_split() -> None:
    # Rule 1: the block from the bank does not fit below the first block, and fits on a
    # page of its own, so it starts the next page whole.
    built, sheet, whole = _ruled("NESTED")
    (_, block) = _blocks(whole, 0)
    found = cut_clean(built, sheet, over=counted(len(whole.tracks) - 1, 999))
    assert found.tracks == (block.track,)
    assert found.findings == ()


@pytest.mark.parametrize("tall", range(8, 17))
def test_a_block_taller_than_a_page_breaks_only_before_or_after_a_nested_block(tall: int) -> None:
    # Rule 2: the block from the bank breaks only where one of its nested blocks starts,
    # and the pieces fill the pages in order (rule 4).
    built, sheet, whole = _ruled("NESTED")
    starts = {s.track for s in _blocks(whole, 1)}
    found = cut_clean(built, sheet, over=counted(tall, 999))
    group = _blocks(whole, 0)[1]
    inside = [t for t in found.tracks if group.track < t]
    assert inside
    assert set(inside) <= starts
    assert found.findings == ()


def test_a_block_breaks_at_its_largest_boundary_into_the_fewest_pieces() -> None:
    # Rule 2, with rule 4. A page of 12 tracks holds the first block, the bank's
    # heading, R1 and the first nested block, and then the second and the third nested
    # blocks together. The last page is not balanced against the first.
    built, sheet, whole = _ruled("NESTED")
    nested = _blocks(whole, 1)
    found = cut_clean(built, sheet, over=counted(12, 999))
    assert found.tracks == (nested[1].track,)
    # A boundary of the bank's own nested blocks comes before a boundary inside one of them.
    built, sheet, whole = _ruled("TREE")
    outer = [s.track for s in _blocks(whole, 1)]
    inner = [s.track for s in _blocks(whole, 2)]
    assert cut_clean(built, sheet, over=counted(15, 999)).tracks == (outer[1],)
    # When the piece before that boundary does not fit, it breaks at its own boundary.
    assert cut_clean(built, sheet, over=counted(12, 999)).tracks == (inner[1],)


def test_a_block_breaks_between_the_groups_of_a_device(tumbler_with_one_plc_sheet) -> None:
    tumbler = tumbler_with_one_plc_sheet
    # Rule 2: sheet 4 draws the inputs and then the outputs of PLC1, each a Group
    # of the type. The short page holds the inputs, and the outputs start the next page.
    (sheet,) = [s for s in tumbler.sheets if s.number == 4]
    whole = composed(tumbler, sheet, SHORT)
    found = cut_clean(tumbler, sheet, SHORT)
    outputs = min(s.track for s in whole.ranges if s.groups == {"PLC1.outputs"})
    assert found.tracks == (outputs,)
    assert found.findings == ()


def test_a_row_with_no_group_between_two_groups_keeps_the_boundary() -> None:
    # Rule 2: the outputs are compared with the inputs, the nearest child before them that
    # draws a group, so the row of LS1 between them does not hide the boundary.
    text = bank(
        "".join(f"sense(PLC1.x[{n}])\n" for n in range(1, 5))
        + "with wire(LS1.no): load(R5)\n"
        + "".join(f"with wire(PLC1.y[{n}]): load(R{n})\n" for n in range(1, 5))
    )
    built, sheet = _text(text)
    whole = grid(built, sheet)
    (_, block) = _blocks(whole, 0)
    outputs = min(s.track for s in whole.ranges if s.groups == {"PLC1.outputs"})
    found = cut_clean(built, sheet, over=counted(8, 999))
    assert found.tracks == (block.track, outputs)
    assert found.findings == ()


def test_the_warning_speaks_of_the_rows_between_boundaries_and_lists_every_page(
    tumbler_from_pws1: BuiltProject,
) -> None:
    # Rule 3: the inputs of PLC1 on Tumbler sheet 4 fit on no small page, and the block
    # holds the boundary before the outputs. So the warning speaks of the rows between the
    # boundaries, not of the block, and it lists each page that the rows go on to between
    # two rows, in one warning. A box around a location takes some of the room, so the page
    # has none.
    tumbler = replace(tumbler_from_pws1, panels=())
    (sheet,) = [s for s in tumbler.sheets if s.number == 4]
    whole = composed(tumbler, sheet, SMALL)
    found = cut_clean(tumbler, sheet, SMALL_UPRIGHT)
    (warning,) = found.findings
    (block,) = _blocks(whole, 0)
    assert warning.where is not None
    assert warning.where.line == block.line
    assert warning.problem.startswith("the rows of this block from line ")
    assert ", between its boundaries, don't fit on one sheet" in warning.problem
    bounds, _ = rule_breaks(whole)
    inside = [k for k, t in enumerate(found.tracks, start=1) if block.track < t and t not in bounds]
    assert len(inside) > 1
    goes = [
        f"from sheet {found.pages[k - 1].label} to sheet {found.pages[k].label}" for k in inside
    ]
    assert warning.problem.endswith(f"so they go on between two rows {_words(goes)}")
    assert warning.hint.startswith("split the block into power() blocks at lines ")


def test_no_page_ends_after_a_heading_and_a_first_row_alone() -> None:
    # Rule 5: a page of 5 tracks holds the first block, the heading of the block from the
    # bank and R1. It does not end there: the block from the bank starts the next page.
    built, sheet, whole = _ruled("FLAT")
    (_, block) = _blocks(whole, 0)
    first, second = sorted(s.track for s in whole.ranges if s.depth == 1)[:2]
    found = cut_clean(built, sheet, over=counted(5, 999))
    assert found.tracks[0] == block.track
    assert first not in found.tracks
    assert second not in found.tracks


def test_a_page_runs_on_to_a_later_stop_when_the_arrows_at_its_foot_do_not_fit() -> None:
    # Rules 4 and 5: the page that starts at the row of R5 runs on to the end of the sheet. A
    # cut that tests the page only up to the stop of each piece ends it after R5 alone, a part of
    # the first row of the block, and puts R6 and R7 on a page of their own.
    built, sheet = _text(FOOT)
    found = cut_clean(built, sheet, SMALL)
    assert [sorted(_coils(page)) for page in found.pages] == [
        ["R1", "R2", "R3"],
        ["R4"],
        ["R5", "R6", "R7"],
    ]


def _narrow(built: BuiltProject, sheet: BuiltSheet, tracks: tuple[int, ...], stop: int) -> Style:
    """Return a level page 400 points high that the pages of *sheet* cut at *tracks* fit.

    The last page does not fit when it ends before track *stop*, because of
    an arrow at its foot. The width depends on the widths of the symbols,
    so the function tries one width after the other.
    """
    for width in range(400, 500):
        style = sized(SMALL, width=width, height=400)
        over, whole = Fitter(built, style), composed(built, sheet, style)
        ended = splice(whole, built, (*tracks, stop))[len(tracks)]
        if any(over(ended)) and not any(any(over(page)) for page in splice(whole, built, tracks)):
            return style
    raise AssertionError("no width fits the sheet and is too narrow for the shorter page")


def test_a_page_runs_on_to_the_end_of_the_sheet_past_a_later_block() -> None:
    # The same with a block of R8 after the wide one. The page that starts at the row of R5 does
    # not fit when it ends before the block of R8, because of the arrow of the line from TC-1 at
    # its foot. The page fits when it runs on to the end of the sheet.
    built, sheet, whole = _ruled("TAIL")
    found = cut_clean(built, sheet, _narrow(built, sheet, (5, 7), _blocks(whole, 0)[-1].track))
    assert found.tracks == (5, 7)
    assert [sorted(_coils(page)) for page in found.pages] == [
        ["R1", "R2", "R3"],
        ["R4"],
        ["R5", "R6", "R7", "R8"],
    ]


def test_an_extra_page_numbers_as_before_and_the_next_sheet_keeps_its_number(
    tmp_path: Path,
) -> None:
    # The extra pages of sheet 2 print as 2.1 and 2.2, and sheet 3 keeps its number.
    text = pages.panel(pages.block(1, 40), pages.block(41, 2))
    built = build_text(tmp_path, text, "panel.py")[1]
    labels = [page.label for page in package(built).pages]
    assert labels[0] == "2"
    assert labels[1] == "2.1"
    assert labels[-1] == "3"
    assert all(label.startswith("2.") for label in labels[1:-1])


# The page of each size: its style, and a measure of the page for a built project.
_SIZES: dict[str, tuple[Style, Callable[[BuiltProject], Measure]]] = {
    "6 tracks": (STYLE, lambda _: counted(6, 999)),
    "11 tracks": (STYLE, lambda _: counted(11, 999)),
    "17 tracks": (STYLE, lambda _: counted(17, 12)),
    "short": (SHORT, lambda built: Fitter(built, SHORT)),
    "low": (LOW, lambda built: Fitter(built, LOW)),
    "small upright": (SMALL, lambda built: Fitter(built, SMALL_UPRIGHT)),
}
# The level small pages, on which FOOT ends a page after an orphan when the cut tries no later
# end. Only the drawings of RULED are cut on them.
_RULED_SIZES: dict[str, tuple[Style, Callable[[BuiltProject], Measure]]] = {
    "small": (SMALL, lambda built: Fitter(built, SMALL)),
    "small 400": (
        sized(SMALL, height=400),
        lambda built: Fitter(built, sized(SMALL, height=400)),
    ),
}


@pytest.mark.parametrize(
    ("name", "size"),
    [
        *cross(
            sweep([*SHAPES, *RULED, "tumbler"], {*USUAL, *RULED, "tumbler"}),
            {size: size for size in _SIZES},
        ),
        *((name, size) for name in RULED for size in _RULED_SIZES),
    ],
)
def test_no_page_ends_after_an_orphan_and_no_block_that_fits_is_split(
    name: str, size: str, tumbler
) -> None:
    # The shapes, the drawings above and Tumbler, each cut on pages of several sizes, and the
    # drawings above on the level small pages too. `rulings()` checks rules 1 to 5 on the pages.
    if name == "tumbler":
        built = tumbler
    else:
        built = ferrule.build(shapes._record(RULED[name] if name in RULED else SHAPES[name]))
    style, measured = {**_SIZES, **_RULED_SIZES}[size]
    over = measured(built)
    for sheet in ladders(built):
        whole = composed(built, sheet, style)
        found = cut(whole, built, over)
        rulings(found, whole, built, over, style)
        assert unexpected(found.pages, built, sheet) == []


@pytest.mark.parametrize("name", shapes.SHEETS)
def test_a_drawing_of_several_sheets_cuts_clean(name: str) -> None:
    built = ferrule.build(shapes._record(shapes.drawing(shapes.SHEETS[name])))
    assert len(ladders(built)) > 1
    for sheet in ladders(built):
        for style in (STYLE, SMALL, SHORT, LOW):
            cut_clean(built, sheet, style)


_INPUT = "        with wire(LS1.no): sense(PLC1.x[1])\n"
_REST = '    PLC1.pin("C1", N1)\n' + shapes.spare("PLC1", shapes.PLC1_PINS, "C1 X1")
_THIRTY = "thirty rows after the free pins"
# The rows around a ZIPLink input. Its 19 free pins stand under its row.
FREE_PINS = {
    "a row after the free pins": _INPUT + "        with wire(LS2.no): load(R1)\n",
    "a row on each side of the free pins": (
        "        with wire(LS2.no): load(R1)\n" + _INPUT + "        with wire(LS3.no): load(R2)\n"
    ),
    _THIRTY: _INPUT
    + "".join(f"        with wire(LS{n % 7 + 2}.no): load(R{n % 8 + 1})\n" for n in range(30)),
}


@pytest.mark.parametrize(
    ("rows", "tall"), cross(FREE_PINS, {str(tall): tall for tall in range(7, 24)})
)
def test_a_split_among_free_pins_warns_only_of_the_rows_that_the_author_wrote(
    rows: str, tall: int
) -> None:
    """`rulings()` checks each warning. A block whose own rows fit on a page gets none."""
    built, sheet = _text(shapes.drawing(_RET + rows + _REST))
    found = cut_clean(built, sheet, over=counted(tall, 999))
    warnings = [f for f in found.findings if f.code == SPLIT[0]]
    assert len(found.pages) > 1 or tall > 20
    assert bool(warnings) == (rows == FREE_PINS[_THIRTY])


# The rows of this drawing draw one core of a ZIPLink cable, so without the free pins it is a
# lone core with no capsule.
ONE_CORE = "a row from a limit switch to a ZIPLink's terminal beside the free pins"


def test_a_block_that_fits_with_a_lone_core_and_no_free_pins_gets_no_warning() -> None:
    built, sheet = _shape(ONE_CORE)
    # The author's rows fit on one page of this height. SMALL_UPRIGHT is lower, and there each
    # of them goes on to a second page.
    style = sized(SMALL_UPRIGHT, height=396)
    over = Fitter(built, style)
    whole = composed(built, sheet, style)
    assert not any(over(_without(whole, _free_tracks(whole, built))))
    found = cut(whole, built, over)
    assert len(found.tracks) > 1
    assert [f.code for f in found.findings if f.code == SPLIT[0]] == []


@pytest.mark.parametrize("name", sweep([*SHAPES, *FREE_PINS], {*USUAL, *FREE_PINS, ONE_CORE}))
def test_a_sheet_without_its_free_pins_is_the_sheet_that_the_composer_draws_without_them(
    name: str,
) -> None:
    # The warning of a split asks whether the author's rows alone would fit on a page. So the
    # grid that the cut makes of them draws what the composer draws.
    text = SHAPES[name] if name in SHAPES else shapes.drawing(_RET + FREE_PINS[name] + _REST)
    built = ferrule.build(shapes._record(text))
    for sheet in ladders(built):
        for style in PRESETS.values():
            whole = composed(built, sheet, style)
            free = _free_tracks(whole, built)
            if free:
                author = composed(replace(built, free_pins=[]), sheet, style)
                # A run counts the links of the sheet that a wire is drawn on.
                assert replace(_without(whole, free), runs=author.runs) == author


def test_a_split_among_free_pins_names_the_next_row_that_the_author_wrote() -> None:
    built, sheet = _text(shapes.drawing(_RET + FREE_PINS[_THIRTY] + _REST))
    whole = composed(built, sheet, STYLE)
    free = {at[0] for at, c in whole.cells.items() for p in c.ports if p.pin in tied_pins(built)}
    found = cut_clean(built, sheet, over=counted(9, 999))
    assert len(set(found.tracks) & free) > 1
    (warning,) = [f for f in found.findings if f.code == SPLIT[0]]
    line = min(r.line for r in whole.ranges if r.track == max(free) + 1)
    assert re.search(rf"\blines {line}\b", warning.hint), warning.hint
    # The free pins fill a page of their own, so the author's next row is two pages on.
    last = sum(t <= max(free) + 1 for t in found.tracks)
    assert last > 1
    assert f"from sheet 2 to sheet 2.{last}" in warning.problem


def _breakers(count: int) -> str:
    """Return a drawing whose one row is an `Or` of *count* breakers of three poles."""
    tags = [f"CB{n}" for n in range(1, count + 1)]
    return shapes.RAILS + (
        'with Location("Main"):\n'
        + "".join(f'    {tag} = Breaker("{tag}", poles=3)\n' for tag in tags)
        + '    MTR1 = Motor("MTR1").pin(Earth, PE)\n'
        + 'with Sheet("S"):\n'
        + "    with power(L1, L2, L3):\n"
        + f"        with wire(Or({', '.join(tags)})): load(MTR1)\n"
    )


def test_an_or_taller_than_a_page_is_a_row_that_is_not_drawn() -> None:
    built, sheet = _text(_breakers(12))
    found = cut_clean(built, sheet)
    (finding,) = found.findings
    assert (finding.code, finding.level) == ("row-not-drawn", "error")
    assert finding.problem.startswith("not all of this row fits on sheet ")
    assert finding.hint.startswith("split the row into shorter rows")
    text = _breakers(12).splitlines()
    assert finding.where is not None
    assert "with wire(Or(CB1" in text[finding.where.line - 1]
    # The row is on one page whole.
    assert len(found.pages) == 1


def test_no_hint_says_to_split_the_lines_of_one_symbol() -> None:
    # The row is one breaker and one motor, each on three lines.
    built, sheet = _text(pages.motors(1))
    found = cut(composed(built, sheet), built, counted(2, 999))
    errors = [f for f in found.findings if f.level == "error"]
    assert errors
    assert all(f.hint.startswith("choose a taller sheet") for f in errors)


def test_an_or_that_fits_a_page_has_no_finding() -> None:
    built, sheet = _text(_breakers(9))
    assert cut_clean(built, sheet).findings == ()


def test_a_row_too_wide_for_the_sheet_is_cut_between_two_columns() -> None:
    built, sheet = _shape(LONG)
    whole = composed(built, sheet)
    found = cut_clean(built, sheet)
    (column,) = found.columns
    assert 0 < column <= whole.end
    assert found.findings
    for finding in found.findings:
        if (finding.code, finding.level) == SPLIT:
            continue
        assert (finding.code, finding.level) == ("row-too-wide", "info")
        assert "`as`" in finding.hint
    left = [page for page in found.pages if "W" in _sides(page, "onward")]
    right = [page for page in found.pages if "E" in _sides(page, "from")]
    assert left and len(left) == len(right)
    for page in left:
        ends = [g for g in page.glyphs if g.kind == "onward" and g.column == page.columns - 1]
        assert ends
        assert all(page.cells[g.track, g.column].sides == "W" for g in ends)


def test_a_page_too_wide_with_no_symbol_to_end_after_is_an_error(tmp_path: Path) -> None:
    built, sheet, whole, _ = _four_rows(tmp_path)
    found = cut(whole, built, counted(200, 4))
    wide = [f for f in found.findings if f.level == "error"]
    assert wide
    assert {f.code for f in wide} == {"row-too-wide"}
    assert all("not all of the stretch fits on sheet " in f.problem for f in wide)
    # A name in the row does not help, because the cut can already end a page after each symbol.
    assert all("`as`" not in f.hint for f in wide)
    assert unexpected(found.pages, built, sheet) == []


def test_no_sheet_of_tumbler_is_cut_between_columns(tumbler) -> None:
    for sheet in ladders(tumbler):
        assert cut(composed(tumbler, sheet), tumbler, Fitter(tumbler, STYLE)).columns == ()


def _said(found: Cut) -> tuple[object, ...]:
    """Return where *found* cuts, what each page draws and what the cut reports, in no order."""
    drawn = [
        sorted(str((g.kind, g.symbol, g.text, g.page, g.track, g.column)) for g in page.glyphs)
        for page in found.pages
    ]
    findings = sorted(str((f.code, f.level, f.where, f.problem)) for f in found.findings)
    return found.tracks, found.columns, found.refused, drawn, findings


# The usual run shuffles one shape in 12, and a shape that is cut between two columns.
@pytest.mark.parametrize("name", sweep(SHAPES, {LONG, *sorted(SHAPES)[::12]}))
def test_the_cut_is_the_same_in_another_order_of_the_glyphs(name: str) -> None:
    for built, sheet in _each(SHAPES[name]):
        whole = composed(built, sheet)
        upright = Fitter(built, SMALL_UPRIGHT)
        for over in (Fitter(built, STYLE), upright, COUNTED):
            assert _said(cut(permuted(whole, 1), built, over)) == _said(cut(whole, built, over))


def test_a_page_that_the_second_cut_of_the_tracks_makes_too_wide_ends_at_another_column() -> None:
    # The first cut of the columns ends a page left of column 4 only. The tracks are then cut
    # again, and the names and arrows of those cuts make the page right of column 4 too wide.
    built, sheet = _shape("a name of several points as a nested source")
    # An arrow prints its reference beside its name, so the page is wide enough for the
    # widest arrow and its reference, and narrow enough that the first cut ends at column 4.
    style = sized(STYLE, width=315, height=250 + STYLE.row_clear)
    found = cut_clean(built, sheet, style)
    assert found.columns == (4, 8)
    assert "row-too-wide" not in {f.code for f in found.findings if f.level == "error"}


def test_a_line_of_no_point_through_a_cut_prints_the_first_pin_of_its_wires(tumbler) -> None:
    from ferrule.grid.cells import Link
    from ferrule.grid.cut import _through

    wire = next(w for w in tumbler.wires if w.start != w.end)
    cells = {(t, 0): Cell("wire", "NS", south=Link(None, (wire.id,))) for t in range(4)}
    found = Grid(label="1", title="", tracks=(), columns=1, cells=cells, glyphs=(), end=0, rail=0)
    (line,) = _through(found, tumbler, {2}, set())
    assert (line.point, line.text) == (None, str(min(wire.start, wire.end)))
    # A line that carries no wire either prints "?".
    bare = {at: replace(cell, south=Link(None)) for at, cell in cells.items()}
    (line,) = _through(replace(found, cells=bare), tumbler, {2}, set())
    assert line.text == "?"
