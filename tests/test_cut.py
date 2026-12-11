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

`test_the_cut_puts_each_part_on_the_page_of_the_layout` compares the
pages of `ferrule.grid.page`, which print every cross-reference, with
those of `ferrule.layout`, on every drawing of the shapes and on the
drawings of `tests/test_pages.py`. `DIFFERS` lists each drawing
that the two break at another place, with the cause.
"""

from __future__ import annotations

from collections.abc import Collection, Iterable, Sequence
from dataclasses import replace
from functools import cache
from pathlib import Path

import pytest
import test_pages as pages
import test_shapes as shapes
from _pytest.mark import ParameterSet
from test_build import build_text
from test_grid import PUMP, SHAPES, TUMBLER, TURNED, _strips, ladders
from test_place import WAYS, permuted, picture, sound

import ferrule
from ferrule.built import BuiltProject, BuiltSheet
from ferrule.grid.cells import CUT_KINDS, Cell, Glyph, Grid, Port
from ferrule.grid.compose import grid
from ferrule.grid.cut import Cut, Measure, Over, cut, kept, splice
from ferrule.grid.layers import layers
from ferrule.grid.nets import check, check_pages, joined
from ferrule.grid.page import package
from ferrule.grid.place import place
from ferrule.grid.sheet import composed, measure
from ferrule.layout import Placements, layout
from ferrule.style import STYLE, Style

# A page that holds a few rows and a few symbols.
SMALL = replace(STYLE, page_width=420, page_height=354)
# A page as wide as the usual one, and so short that the deep drawing takes five of them.
SHORT = replace(STYLE, page_height=600)
# A page that holds two or three rows.
LOW = replace(STYLE, page_height=250)


def counted(tall: int, wide: int) -> Measure:
    """Return a measure for which a page fits with up to *tall* tracks and *wide* columns."""
    return lambda page: Over(along=page.columns > wide, across=len(page.tracks) > tall)


# A page of 14 tracks and 12 columns, which holds two rows of three lines and three symbols.
COUNTED = counted(14, 12)

# Hypothesis run n3_2_2. The layout of today draws a line from the rail of CB1 to nowhere on
# its third page.
DEEP = """\
from ferrule import *
from ferrule.hardware.generic import *

L1, L2, L3 = Rail("L1"), Rail("L2"), Rail("L3")
PE = Rail("PE", earth=True)
EARTH2 = Rail("EARTH2", earth=True)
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
# The shapes with a row that fits on no page of the style, besides the rows that the layout
# of today draws past its frame. The cut ends a page between two columns for each.
COLUMN_CUTS = {
    WIDE,
    "a row set aside on a later page on the 6 pt grid for references that the layout does not print, Hypothesis",
    "a row with no body that does not fit below the rows around it, from Hypothesis",
}


def _pieces(size: int, cuts: tuple[int, ...]) -> list[tuple[int, int]]:
    starts = [0, *cuts]
    return list(zip(starts, [*starts[1:], size], strict=True))


def _sides(page: Grid, kind: str) -> set[str]:
    """Return the open sides of the cells of the glyphs of *kind* on *page*."""
    return {page.cells[g.track, g.column].sides for g in page.glyphs if g.kind == kind}


def _point(page: Grid, glyph: Glyph) -> str | None:
    """Return the point that the cell of *glyph*, an arrow or a name, stands for."""
    port = page.cells[glyph.track, glyph.column].w
    assert port is not None
    return port.point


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
    for page in found.pages:
        i, j = page.piece
        (top, foot), (left, right) = bands[i], strips[j]
        over, under = any_side("from", "S", 0, i), any_side("onward", "N", 0, i)
        before, after = any_side("from", "E", 1, j), any_side("onward", "W", 1, j)
        assert len(page.tracks) == foot - top + over + under
        assert page.columns == right - left + before + after
        assert page.tracks[over : len(page.tracks) - under] == whole.tracks[top:foot]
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
                glyph = replace(
                    glyph, track=glyph.track - over + top, column=glyph.column - before + left
                )
            at = (track - over + top, column - before + left)
            assert at not in cells
            cells[at] = (replace(cell, glyph=None), glyph)
    return cells


def sheet_cells(whole: Grid) -> dict[tuple[int, int], tuple[Cell, Glyph | None]]:
    """Return each cell of *whole* with its glyph, as `uncut()` returns them."""
    return {
        at: (replace(cell, glyph=None), None if cell.glyph is None else whole.glyphs[cell.glyph])
        for at, cell in whole.cells.items()
    }


def paired(found: Cut) -> list[str]:
    """Return each point that two pages of *found* hold without an arrow on one and a name on the other.

    The lines of a point are the cells whose ports name it. Two pieces of
    a sheet that both hold lines of one point need the arrow on the
    earlier page and the name on the later one, or a chain of them
    through the pages between. A point with a name of its own on each
    page needs none.
    """
    out: list[str] = []
    holds: dict[str, set[int]] = {}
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
    below the row's header.
    """
    stops: set[int] = set()
    for span in whole.spans:
        if span.depth == 0:
            stops.add(span.track)
            continue
        parent = next(
            s for s in whole.spans if s.depth == span.depth - 1 and s.track <= span.track < s.stop
        )
        first = min(
            s.track
            for s in whole.spans
            if s.depth == span.depth and parent.track <= s.track < parent.stop
        )
        if span.track > first or (parent.kind == "row" and parent.track < span.track):
            stops.add(span.track)
    return stops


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
    upright: bool = False,
    over: Measure | None = None,
) -> Cut:
    """Cut *sheet*, and assert that the pages check clean, give back the sheet and are full.

    The measure is *over*, or else the one of the page of *style*.
    """
    whole = composed(built, sheet, style)
    over = kept(over or measure(built, upright, style))
    found = cut(whole, built, over)
    assert check_pages(found.pages, built, sheet) == []
    full(found, whole, built, over)
    assert uncut(found, whole) == sheet_cells(whole)
    assert paired(found) == []
    # A page ends only where a block, a row or an end starts.
    assert set(found.tracks) <= {span.track for span in whole.spans}
    assert [page.label for page in found.pages] == [
        f"{whole.label}.{k}" if k else whole.label for k in range(len(found.pages))
    ]
    if len(found.pages) == 1:
        assert found.pages[0] is whole
    return found


@pytest.fixture(scope="module")
def tumbler() -> BuiltProject:
    return ferrule.build(ferrule.record(TUMBLER))


def _shape(name: str) -> tuple[BuiltProject, BuiltSheet]:
    built = ferrule.build(shapes._record(SHAPES[name]))
    (sheet,) = ladders(built)
    return built, sheet


def _text(text: str) -> tuple[BuiltProject, BuiltSheet]:
    built = ferrule.build(shapes._record(text))
    (sheet,) = ladders(built)
    return built, sheet


# The shapes with contacts on the return side of a load (decisions #166).
ODD_RETURNS = {"odd return to a terminal", "odd return to the right rail"}
# The usual run cuts the drawings of `USUAL`: the ones that a test here names, the shapes
# that the layout cannot draw, the shapes of `ODD_RETURNS` and one shape in 12. `make
# test-hypothesis` cuts every shape.
USUAL = {
    SHORT_1_3,
    SHORT_2_1,
    LONG,
    WIDE,
    HEADER,
    *shapes.CANNOT,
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
def test_each_sheet_of_tumbler_fits_on_one_page(tumbler, upright: bool) -> None:
    for sheet in ladders(tumbler):
        assert len(cut_clean(tumbler, sheet, STYLE, upright).pages) == 1


@WAYS
def test_each_sheet_of_tumbler_and_the_pump_cuts_to_small_pages_that_check_clean(
    tumbler, upright: bool
) -> None:
    counts = [len(cut_clean(tumbler, sheet, SMALL, upright).pages) for sheet in ladders(tumbler)]
    assert max(counts) > 1
    pump = ferrule.build(ferrule.record(PUMP))
    counts = [len(cut_clean(pump, sheet, LOW, upright).pages) for sheet in ladders(pump)]
    assert max(counts) > 1


@pytest.mark.parametrize("name", sweep(SHAPES, USUAL))
def test_the_shape_cuts_to_pages_that_check_clean(name: str) -> None:
    built, sheet = _shape(name)
    found = cut_clean(built, sheet)
    # Only a row drawn past the frame is cut between two columns, and a few rows besides.
    if "past the frame" not in name and "too long for the sheet" not in name:
        assert bool(found.columns) == (name in COLUMN_CUTS)
    # No row and no block is taller or wider than a sheet. A row gets an info when a cut
    # between two columns goes through it.
    assert {(f.code, f.level) for f in found.findings} == (
        {("row-too-wide", "info")} if found.columns else set()
    )
    small = cut_clean(built, sheet, SMALL)
    codes = {(f.code, f.level) for f in small.findings}
    assert codes <= {
        ("row-not-drawn", "error"),
        ("block-too-tall", "error"),
        ("row-too-wide", "info"),
        ("row-too-wide", "error"),
    }
    assert (("row-too-wide", "info") in codes) == bool(small.columns)


def test_the_small_page_cuts_many_shapes_both_ways() -> None:
    both = 0
    for name in sorted(SHAPES)[::12]:
        built, sheet = _shape(name)
        found = cut(composed(built, sheet), built, measure(built, style=SMALL))
        both += bool(found.tracks and found.columns)
    assert both >= 10


# ── The drawings that the layout of today cannot draw ─────────────────


def test_the_rail_of_the_deep_drawing_has_its_arrow_down_on_the_third_page() -> None:
    built, sheet = _text(DEEP)
    assert len(cut_clean(built, sheet).pages) == 3
    found = cut_clean(built, sheet, SHORT)
    assert [page.label for page in found.pages] == ["2", "2.1", "2.2", "2.3", "2.4"]
    assert found.findings == ()
    third = found.pages[2]
    down = {_point(third, g): (g.track, g.text, g.page) for g in third.glyphs if g.kind == "onward"}
    last = len(third.tracks) - 1
    assert down["CB1:1L1"] == (last, "L1", "2.3")
    assert set(down) == {"CB1:1L1", "CB1:3L2", "CB1:5L3"}
    first = {
        g.text: (g.track, g.page) for g in found.pages[3].glyphs if g.kind == "from" and g.text
    }
    assert first == {"L1": (0, "2.2"), "L2": (0, "2.2"), "L3": (0, "2.2")}


@pytest.mark.parametrize("name", [SHORT_1_3, SHORT_2_1])
def test_a_drawing_that_the_layout_sets_a_block_of_aside_cuts_to_pages_with_no_finding(
    name: str,
) -> None:
    built, sheet = _shape(name)
    assert [f.code for f in layout(built).findings] == ["block-not-drawn"]
    found = cut_clean(built, sheet)
    assert len(found.pages) > 1
    assert found.findings == ()
    assert found.columns == ()


@pytest.mark.parametrize("name", sorted(shapes.CANNOT))
def test_a_shape_that_the_layout_cannot_draw_cuts_to_pages_that_check_clean(name: str) -> None:
    built, sheet = _shape(name)
    assert cut_clean(built, sheet).findings == ()
    cut_clean(built, sheet, over=COUNTED)


# ── What a cut adds ───────────────────────────────────────────────────


def _four_rows(tmp_path: Path) -> tuple[BuiltProject, BuiltSheet, Grid, int]:
    """Return a block of four rows, with the track of its third row."""
    built = build_text(tmp_path, pages.panel(pages.block(1, 4)), "panel.py")[1]
    (sheet,) = ladders(built)
    whole = composed(built, sheet)
    third = sorted(span.track for span in whole.spans if span.depth == 1)[2]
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
    assert check_pages((first, last), built, sheet) == []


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
    tracks = [span.track for span in whole.spans if span.depth == 0][1:]
    found = splice(whole, built, tracks)
    assert len(found) == 3
    assert not [g for page in found for g in page.glyphs if g.kind in CUT_KINDS]
    assert sum(len(page.tracks) for page in found) == len(whole.tracks)
    assert check_pages(found, built, sheet) == []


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


def _drawn(found: Cut) -> tuple[list[object], set[frozenset[str]]]:
    """Return what the pages of *found* draw and join, with no place and no wire number.

    The arrows and names of the cut are left out, because their number
    follows the place of each block on the sheet.
    """
    glyphs = sorted(
        str((g.kind, g.symbol, g.lines, g.pins, g.nc))
        for page in found.pages
        for g in page.glyphs
        if g.kind not in CUT_KINDS
    )
    nets = {
        frozenset(name for p in net.ports for name in (p.pin, *p.names) if name)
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


@pytest.mark.parametrize("name", sweep(["DEEP", *SHAPES], ["DEEP", *sorted(SHAPES)[::45]]))
def test_each_page_of_a_cut_places_with_room_for_its_arrows_and_prints_the_other_page(
    name: str,
) -> None:
    built, sheet = _text(SHAPES.get(name, DEEP))
    for style, upright in ((SHORT, True), (SMALL, False)):
        found = cut(composed(built, sheet), built, measure(built, upright, style))
        assert check_pages(found.pages, built, sheet) == []
        for page in found.pages:
            put = place(page, layers(page, built, style), upright, style)
            # The rules of a placed page hold, and the page is the same in another
            # order of its glyphs.
            sound(put)
            other = permuted(page, 1)
            assert picture(place(other, layers(other, built, style), upright, style)) == (
                picture(put)
            )
            texts = {text.text for each in put.puts for text in each.texts}
            assert {g.page for g in page.glyphs if g.kind in CUT_KINDS} <= texts


# ── What the check demands of a cut ───────────────────────────────────


def _without(page: Grid, index: int) -> Grid:
    """Return *page* without the cell of glyph *index*, which leaves its line loose."""
    glyph = page.glyphs[index]
    cells = dict(page.cells)
    del cells[glyph.track, glyph.column]
    return replace(page, cells=cells)


@cache
def deep(short: bool = True) -> tuple[BuiltProject, BuiltSheet, tuple[Grid, ...]]:
    """Return the deep drawing and its pages, for the short page or for the counted one."""
    built, sheet = _text(DEEP)
    over = measure(built, style=SHORT) if short else COUNTED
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
            fewer = (*found[:k], _without(page, index), *found[k + 1 :])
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
        for measured in (measure(built, style=SHORT), COUNTED, counted(30, 40)):
            found = cut(whole, built, measured)
            if len(found.pages) < 2:
                continue
            assert check_pages(found.pages, built, sheet) == []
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
            style = replace(STYLE, page_width=wide, page_height=tall)
            ways += [measure(built, upright, style) for upright in (False, True)]
        for way in ways:
            over = kept(way)
            found = cut(whole, built, over)
            assert list(found.tracks) == sorted(set(found.tracks))
            assert list(found.columns) == sorted(set(found.columns))
            assert check_pages(found.pages, built, sheet) == []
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


def today(built: BuiltProject, sheet: BuiltSheet, drawn: Placements) -> list[list[str]]:
    """Return the devices that *drawn*, the layout of *built*, draws a part of on each page of *sheet*.

    A strip and a cable are left out, because the layout draws a
    terminal again on each page that a line of it reaches.
    """
    strips = _strips(built)
    found = [
        sorted({p.ref.device for p in plan.parts if p.kind == "part"} - strips)
        for plan in drawn.sheets
        if plan.number == sheet.number
    ]
    return [page for page in found if page]


def mine(built: BuiltProject, found: Sequence[Grid]) -> list[list[str]]:
    """Return the devices that the pages *found* draw a part of, as `today()` does.

    The pages side by side count as one, because the layout draws a row
    that is too wide past the frame of its page.
    """
    strips = _strips(built)
    bands: dict[int, set[str]] = {}
    for page in found:
        bands.setdefault(page.piece[0], set()).update(
            g.device for g in page.glyphs if g.kind in ("part", "end", "source") and g.device
        )
    return [sorted(band - strips) for _, band in sorted(bands.items()) if band - strips]


_RET = "    with power(P, ret=N1):\n"

# The drawings of tests/test_pages.py, and a few blocks of plain rows around the size of a page.
PAGE_CASES = {
    "three rows": pages.panel(pages.block(1, 3)),
    "nine rows": pages.panel(pages.block(1, 9)),
    "ten rows": pages.panel(pages.block(1, 10)),
    "eleven rows": pages.panel(pages.block(1, 11)),
    "twelve rows": pages.panel(pages.block(1, 12)),
    "thirty rows": pages.panel(pages.block(1, 30)),
    "blocks of 6 and 8 rows": pages.panel(pages.block(1, 6) + pages.block(7, 8)),
    "blocks of 8 and 8 rows": pages.panel(pages.block(1, 8) + pages.block(9, 8)),
    "blocks of 2 and 15 rows": pages.panel(pages.block(1, 2) + pages.block(3, 15)),
    "blocks of 3 and 10 rows": pages.panel(pages.block(1, 3) + pages.block(4, 10)),
    "blocks of 20 and 20 rows": pages.panel(pages.block(1, 20) + pages.block(21, 20)),
    "return rows, 29 named and 10 wired": pages.ret_rows(range(1, 30), range(30, 40)),
    "return rows, 34 named and 5 wired": pages.ret_rows(range(6, 40), range(1, 6)),
    "twelve motors": pages.motors(12),
    "three motors": pages.motors(3),
    "sixteen rows under a fuse": pages.panel(
        _RET + "        with wire(FU1):\n" + pages.rows(1, 16, 12)
    ),
    "sixteen rows from a fuse that a feed lands on": pages.panel(
        '    with power(P): feed(FU1)\n    with power(FU1["2T1"], ret=N1):\n' + pages.rows(1, 16)
    ),
    "a block from a name of the sheet before": pages.panel(
        "    with power(P):\n        with wire(LS40) as X: ...\n",
        "    with power(X, ret=N1):\n" + pages.rows(1, 16),
    ),
    "an or of thirty switches": pages.panel(
        _RET
        + f"        with wire(Or({', '.join(f'LS{n}' for n in range(1, 31))})): load(R1)\n"
        + pages.block(31, 2)
    ),
    "an or of nine switches": pages.panel(
        _RET + f"        with wire(Or({', '.join(f'LS{n}' for n in range(1, 10))})): load(R1)\n"
    ),
    "the guards of Tumbler and 14 more": pages.tumbler_guards(14),
}
DRAWINGS = SHAPES | {f"page case: {name}": text for name, text in PAGE_CASES.items()}

# Why a drawing breaks at another place here than in `ferrule.layout`. Each cause is about
# the first page that differs.
#
# PITCH: the layout puts the rows of a block a whole number of grid lines apart, with the
# clear lines of `Style.pitch` between them, and it starts the first row lower below the
# names of the rails. The grid makes each track as tall as what the track prints. With the
# references printed on both, the rows of the grid still stand closer, and the page holds
# more of them.
PITCH = "pitch"
# NAMES: the grid draws the names of the rails on a track above each block, and the name
# of a row's point on a track below the row. The layout draws both on the lines of the
# row. A block of one named row is taller here, so the page holds fewer of them.
NAMES = "names"
# COLUMNS: a row is too long for the page. The layout draws it past the frame. The cut
# ends the page between two columns, and the arrows there take tracks of their own, so
# the page holds fewer rows.
COLUMNS = "columns"
# NOT_DRAWN: the layout leaves a row or a block out, and returns a finding for it.
NOT_DRAWN = "not drawn"
DIFFERS = {
    "a down arrow toward a page that sets the rest of its block aside, Hypothesis": NOT_DRAWN,
    "a name inside a header, seed 13": NAMES,
    "a name inside a header, seed 61": PITCH,
    "a name inside a header, seed 81": NAMES,
    "a numbered line from an Or below a break that ends in the air, Hypothesis": NAMES,
    "a rail chains past a page that draws it only under names, Hypothesis": NAMES,
    "a rail chains past a page that starts it only under a bracket, Hypothesis": NAMES,
    "a rail that cites the first arrow of a name of three points, Hypothesis": PITCH,
    "a ret= rail that only a nested block reaches before a break, Hypothesis": PITCH,
    "a ret= rail that the head of its block never reaches, Hypothesis": PITCH,
    "a right rail in a row drawn on the rail of its block, which ends at an arrow down below its last tap, Hypothesis": PITCH,
    "a right rail on a pin of a row past the frame that ends at an arrow, from Hypothesis": COLUMNS,
    "a row set aside on a later page on the 6 pt grid for references that the layout does not print, Hypothesis": NOT_DRAWN,
    "a row set aside on the 6 pt grid for references that the layout does not print, Hypothesis": NOT_DRAWN,
    "a row too long for the sheet, seed 169": COLUMNS,
    "a row too long for the sheet, seed 470": NAMES,
    "a row with no body that does not fit below the rows around it, from Hypothesis": COLUMNS,
    "a short on two poles of a breaker, Hypothesis run n3_1_3": NOT_DRAWN,
    "a short on two poles of a breaker, Hypothesis run n3_2_1": NOT_DRAWN,
    "a supply output and screws, a nested and and or with a name, first, 3 lines": PITCH,
    "a supply output and screws, a nested and and or with a name, later, 3 lines": PITCH,
    "a supply output and screws, a nested and and or with a name, on the block, 3 lines": PITCH,
    "a wire that the build names at two places, seed 361": PITCH,
    "a wire that the build names at two places, seed 529": PITCH,
    "a wire that the build names at two places, seed 865": PITCH,
    "an Or of three lines with a one-pole branch beside a branch that ends at terminals, Hypothesis": NOT_DRAWN,
    "an Or that fits a page with no room for the motor below it, from Hypothesis": PITCH,
    "an Or that starts from a name of three points, which the oracle joined to no arrow of the name, Hypothesis": PITCH,
    "an Or whose branches are all terminals, with its name started again by a later block, Hypothesis": NOT_DRAWN,
    "an Or with a branch of no pins before an Or that takes its line in on no branch": PITCH,
    "an arrow down skips the rails under a bracket for the rest of its block on that page, Hypothesis": PITCH,
    "an or of names after a part, seed 640": PITCH,
    "page case: a block from a name of the sheet before": PITCH,
    "page case: an or of thirty switches": NOT_DRAWN,
    "page case: blocks of 20 and 20 rows": PITCH,
    "page case: blocks of 3 and 10 rows": NAMES,
    "page case: eleven rows": PITCH,
    "page case: return rows, 29 named and 10 wired": PITCH,
    "page case: return rows, 34 named and 5 wired": PITCH,
    "page case: sixteen rows from a fuse that a feed lands on": PITCH,
    "page case: sixteen rows under a fuse": PITCH,
    "page case: ten rows": PITCH,
    "page case: thirty rows": PITCH,
    "page case: twelve rows": PITCH,
    "rows in rows that end at one place, seed 11": PITCH,
    "rows in rows that end at one place, seed 112": NAMES,
    "rows in rows that end at one place, seed 412": PITCH,
}


def test_each_drawing_that_differs_is_a_drawing() -> None:
    assert set(DIFFERS) <= set(DRAWINGS)


# The usual run compares the drawings of the page tests, each drawing of `DIFFERS` and the
# shapes of `USUAL`.
@pytest.mark.parametrize("name", sweep(DRAWINGS, {*USUAL, *DIFFERS, *set(DRAWINGS) - set(SHAPES)}))
def test_the_cut_puts_each_part_on_the_page_of_the_layout(tmp_path: Path, name: str) -> None:
    if name in SHAPES:
        built = ferrule.build(shapes._record(SHAPES[name]))
    else:
        built = build_text(tmp_path, DRAWINGS[name], "panel.py")[1]
    cause = DIFFERS.get(name)
    drawn = layout(built)
    assert bool(drawn.findings) == (cause == NOT_DRAWN)
    if cause == NOT_DRAWN:
        return
    # The pages of the package print every reference and leave room for the figures.
    whole = package(built)
    # The layout draws the drawing, so no row and no block is taller than a sheet here.
    assert [f for f in whole.findings if f.level == "error"] == []
    there: list[list[str]] = []
    here: list[list[str]] = []
    columns = False
    for sheet in ladders(built):
        grids = [page.placed.grid for page in whole.pages if page.number == sheet.number]
        assert check_pages(grids, built, sheet) == []
        there += today(built, sheet, drawn)
        here += mine(built, grids)
        columns |= any(grid.piece[1] for grid in grids)
    if cause is None:
        assert here == there
        return
    assert here != there
    one, other = next((set(a), set(b)) for a, b in zip(there, here, strict=False) if a != b)
    if cause == PITCH:
        assert one < other
    else:
        assert other < one
        assert columns == (cause == COLUMNS)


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


def test_a_block_taller_than_a_page_ends_the_page_between_two_rows(tmp_path: Path) -> None:
    built = build_text(tmp_path, pages.panel(pages.block(1, 30)), "panel.py")[1]
    (sheet,) = ladders(built)
    found = cut_clean(built, sheet)
    assert found.findings == ()
    assert len(found.pages) > 1
    coils = [_coils(page) for page in found.pages]
    assert sum(coils, []) == [f"R{n}" for n in range(1, 31)]
    # Each later page starts with the names of both rails, and each earlier one ends with arrows.
    for page in found.pages[1:]:
        assert sorted(g.text for g in page.glyphs if g.kind == "from") == ["N1", "P"]
    for page in found.pages[:-1]:
        assert sorted(g.text for g in page.glyphs if g.kind == "onward") == ["N1", "P"]


def test_a_row_ends_at_arrows_below_its_header_when_its_body_does_not_fit_there() -> None:
    built, sheet = _shape(HEADER)
    assert layout(built).findings == ()
    whole = composed(built, sheet)
    found = cut_clean(built, sheet, SHORT)
    assert found.findings == ()
    # The first thing in the body of a row starts below the row's header, and a page ends there.
    below: set[int] = set()
    for row in whole.spans:
        body = [
            span.track
            for span in whole.spans
            if span.depth == row.depth + 1 and row.track <= span.track < row.stop
        ]
        if row.kind == "row" and body and min(body) > row.track:
            below.add(min(body))
    assert below & set(found.tracks)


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
    assert "taller than a sheet" in finding.problem
    text = _breakers(12).splitlines()
    assert finding.where is not None
    assert "with wire(Or(CB1" in text[finding.where.line - 1]
    # The row is on one page whole.
    assert len(found.pages) == 1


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
    assert all("past the right edge" in f.problem for f in wide)
    assert check_pages(found.pages, built, sheet) == []


def test_no_sheet_of_tumbler_is_cut_between_columns(tumbler) -> None:
    for sheet in ladders(tumbler):
        assert cut(composed(tumbler, sheet), tumbler, measure(tumbler)).columns == ()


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
    built, sheet = _shape(name)
    whole = composed(built, sheet)
    upright = kept(measure(built, upright=True, style=SMALL))
    for over in (kept(measure(built)), upright, COUNTED):
        assert _said(cut(permuted(whole, 1), built, over)) == _said(cut(whole, built, over))


def test_a_page_that_the_second_cut_of_the_tracks_makes_too_wide_ends_at_another_column() -> None:
    # The first cut of the columns ends a page left of column 4 only. The tracks are then cut
    # again, and the names and arrows of those cuts make the page right of column 4 too wide.
    built, sheet = _shape("a name of several points as a nested source")
    style = replace(STYLE, page_width=300, page_height=250 + STYLE.row_clear)
    found = cut_clean(built, sheet, style)
    assert found.columns == (4, 8)
    assert "row-too-wide" not in {f.code for f in found.findings if f.level == "error"}
