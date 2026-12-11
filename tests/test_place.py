"""Check the placement and the drawing of a grid (`ferrule.grid.place`, `ferrule.grid.draw`).

`place()` gives each column, each track, each glyph and each layer item of
a grid a place, on a level page and on an upright one. `draw()` turns the
result into a scene. The tests run both over Tumbler, the pump and the
drawings of `tests/test_shapes.py`, and over grids of one cell that hold
each token with each set of open sides.
"""

from __future__ import annotations

import random
from dataclasses import replace
from itertools import combinations, pairwise
from typing import Any, cast, get_args

import pytest
import test_shapes as shapes
from test_build import build_text
from test_grid import PUMP, SHAPES, TUMBLER, carries, flaws, ladders

import ferrule
from ferrule import fonts, symbols
from ferrule.built import BuiltProject
from ferrule.grid.cells import NAME_KINDS, SIDES, Cell, Glyph, Grid, Token, Track
from ferrule.grid.compose import grid as compose
from ferrule.grid.draw import cell, draw
from ferrule.grid.layers import AtCell, AtEnd, AtLead, AtPort, AtRoom, AtSlot, Entry, layers
from ferrule.grid.nets import check
from ferrule.grid.place import Overlap, Placed, overlaps, place, wires
from ferrule.grid.sheet import placed, scene
from ferrule.layout import layout
from ferrule.scene import Box, Group, Line, Text
from ferrule.style import STYLE
from ferrule.svg import svg

WAYS = pytest.mark.parametrize("upright", [False, True], ids=["level", "upright"])


@pytest.fixture(scope="module")
def tumbler() -> BuiltProject:
    return ferrule.build(ferrule.record(TUMBLER))


def sheet_of(built: BuiltProject, number: int, upright: bool = False) -> Placed:
    return placed(built, next(s for s in built.sheets if s.number == number), upright)


def pages(built: BuiltProject, upright: bool) -> list[Placed]:
    return [placed(built, sheet, upright) for sheet in ladders(built)]


def close(a: tuple[float, float], b: tuple[float, float]) -> bool:
    return abs(a[0] - b[0]) < 1e-6 and abs(a[1] - b[1]) < 1e-6


# ── One cell ──────────────────────────────────────────────────────────


def subsets(sides: str) -> list[str]:
    return ["".join(found) for n in range(len(sides) + 1) for found in combinations(sides, n)]


# Each token, with each set of open sides that a cell of that token can have and the glyph
# that the cell holds: its kind and its symbol.
TOKENS = [
    *(("wire", sides, None, None) for sides in subsets("NESW") if len(sides) > 1),
    ("hop", "NESW", None, None),
    *(("part", sides, "part", "contact") for sides in subsets("EW")),
    *(("part", sides, "end", "coil") for sides in subsets("EW")),
    *(("screw", sides, "part", "terminal") for sides in subsets("EW")),
    *(("name", sides, "rail", None) for sides in ("", "E", "W", "EW", "S", "N")),
    *(("name", sides, "return", None) for sides in ("W", "N")),
    *(("arrow", sides, "arrow", None) for sides in ("E", "W", "S", "N")),
    *(("arrow", sides, "onward", None) for sides in ("W", "N")),
    *(("name", sides, "from", None) for sides in ("E", "S")),
]


def one_cell(token: str, sides: str, kind: str | None, symbol: str | None) -> Grid:
    """Return a grid of three tracks and three columns that holds one cell, in its middle."""
    glyphs = () if kind is None else (Glyph(kind, symbol, 1, 1, 1, "K1"),)  # ty: ignore[invalid-argument-type]
    held = Cell(token, sides, 0 if glyphs else None, 0 if glyphs else None)  # ty: ignore[invalid-argument-type]
    return Grid("1", "", (Track("row"),) * 3, 3, {(1, 1): held}, glyphs, 2)


def reached(found: Placed, track: int, column: int) -> list[tuple[float, float]]:
    """Return each place on the edge of a cell that a line of the cell ends at.

    The symbol of the cell's glyph is left out, because the symbol of a
    glyph of several lines is drawn whole in the cell of its first line.
    """
    held = found.grid.cells[track, column]
    own = () if held.glyph is None else found.glyphs[held.glyph].shapes
    box = found.box(track, column)
    ends: list[tuple[float, float]] = []
    for shape in cell(found, track, column):
        if not isinstance(shape, Line) or shape in own:
            continue
        assert shape.role == "line"
        ends += [(shape.x1, shape.y1), (shape.x2, shape.y2)]
    eps = 1e-6
    for x, y in ends:
        assert box.x - eps <= x <= box.x + box.w + eps, (track, column)
        assert box.y - eps <= y <= box.y + box.h + eps, (track, column)
    return [
        (x, y)
        for x, y in ends
        if min(abs(x - box.x), abs(x - box.x - box.w), abs(y - box.y), abs(y - box.y - box.h)) < eps
    ]


def reaches_its_open_sides(found: Placed, track: int, column: int) -> None:
    """Assert that the lines of a cell end on its edge at the middle of each open side, and nowhere else."""
    held = found.grid.cells[track, column]
    box = found.box(track, column)
    ends = reached(found, track, column)
    open_sides = [found.side(track, column, side) for side in SIDES if side in held.sides]
    for end in ends:
        assert any(close(end, side) for side in open_sides), (track, column, held)
    if box.w > 0 and box.h > 0:
        for side in open_sides:
            assert any(close(end, side) for end in ends), (track, column, held)


@WAYS
@pytest.mark.parametrize(("token", "sides", "kind", "symbol"), TOKENS)
def test_the_lines_of_a_cell_reach_exactly_the_middles_of_its_open_sides(
    token: str, sides: str, kind: str | None, symbol: str | None, upright: bool
) -> None:
    found = place(one_cell(token, sides, kind, symbol), (), upright)
    box = found.box(1, 1)
    reaches_its_open_sides(found, 1, 1)
    if (token, sides) == ("wire", "EW"):
        # A column where lines only pass along the rows has no width, so the two sides are
        # one place and the cell draws nothing.
        assert (box.h if upright else box.w) == 0
        assert found.side(1, 1, "W") == found.side(1, 1, "E")
        assert cell(found, 1, 1) == []
    else:
        assert box.w > 0 and box.h > 0
        assert len(reached(found, 1, 1)) == len(sides)


def test_every_token_has_a_cell_among_the_single_cells() -> None:
    assert {token for token, *_ in TOKENS} == set(get_args(Token))


@WAYS
def test_a_wire_cell_joins_its_lines_in_its_middle_and_dots_a_tee(upright: bool) -> None:
    found = place(one_cell("wire", "NEW", None, None), (), upright)
    shapes_ = cell(found, 1, 1)
    middle = found.middle(1, 1)
    lines = [s for s in shapes_ if isinstance(s, Line)]
    assert all(close((line.x2, line.y2), middle) for line in lines)
    assert len(shapes_) == len(lines) + 1
    bend = cell(place(one_cell("wire", "NE", None, None), (), upright), 1, 1)
    assert all(isinstance(s, Line) for s in bend)


@WAYS
def test_the_lines_of_a_part_end_at_the_pins_of_its_symbol(upright: bool) -> None:
    found = place(one_cell("part", "EW", "part", "contact"), (), upright)
    sym = found.glyphs[0]
    first, last = sym.pin("in", 0), sym.pin("out", 0)
    assert first is not None and last is not None
    lines = [s for s in cell(found, 1, 1) if isinstance(s, Line) and s not in sym.shapes]
    ends = {(round(s.x2, 6), round(s.y2, 6)) for s in lines}
    assert ends == {(round(first.x, 6), round(first.y, 6)), (round(last.x, 6), round(last.y, 6))}


# ── Whole sheets ──────────────────────────────────────────────────────


def sound(found: Placed) -> None:
    """Assert the rules of a placed page that hold for every grid."""
    st = found.style
    for bands in (found.columns, found.tracks):
        for band in bands:
            assert min(band.before, band.body, band.after) >= 0
        for one, two in pairwise(bands):
            assert abs(one.end - two.start) < 1e-6
    for at in found.grid.cells:
        reaches_its_open_sides(found, *at)
    for glyph, sym in zip(found.grid.glyphs, found.glyphs, strict=True):
        if glyph.kind in NAME_KINDS:
            continue
        cols = range(glyph.column, glyph.column + (glyph.lines if glyph.across else 1))
        start, end = found.columns[cols[0]].start, found.columns[cols[-1]].end
        box = sym.box
        low, high = (box.y, box.y + box.h) if found.upright else (box.x, box.x + box.w)
        assert start - 1e-6 <= low and high <= end + 1e-6, glyph
    for put in found.puts:
        for text in put.texts:
            box = fonts.text_box(text.x, text.y, text.text, text.role, text.anchor, st)
            assert box.x >= 0 and box.y >= 0, text
            assert box.x + box.w <= found.width and box.y + box.h <= found.height, text
    assert loose(found) == [], found.grid.label
    crowded = [p for p in found.problems if p.kind == "crowded" and " stands on " in p.text]
    assert len(crowded) == len(overlaps(found)) - len(loose(found))


def loose(found: Placed) -> list[Overlap]:
    """Return each text of *found* that stands on a text or on ink, where the page had room to keep them apart.

    An overlap at lines one line gap apart is left out. `place()` records
    a "crowded" problem for it, and `sound()` counts those.
    """
    return [each for each in overlaps(found) if not each.tight]


@WAYS
def test_each_sheet_of_tumbler_and_of_the_pump_places_soundly(tumbler, upright: bool) -> None:
    pump = ferrule.build(ferrule.record(PUMP))
    for built in (tumbler, pump):
        for found in pages(built, upright):
            sound(found)
            if not upright:
                assert found.problems == (), found.grid.label


@WAYS
@pytest.mark.parametrize("name", sorted(SHAPES))
def test_the_shape_places_soundly_and_no_text_stands_on_a_text_or_on_ink(
    name: str, upright: bool
) -> None:
    built = ferrule.build(shapes._record(SHAPES[name]))
    for found in pages(built, upright):
        sound(found)


def permuted(found: Grid, seed: int) -> Grid:
    """Return *found* with its glyphs, its cells and its stubs in another order.

    The cells and the stubs name the same glyphs.
    """
    shuffle = random.Random(seed).shuffle
    order = list(range(len(found.glyphs)))
    shuffle(order)
    new = {old: i for i, old in enumerate(order)}
    places = list(found.cells)
    shuffle(places)
    cells = {}
    for at in places:
        held = found.cells[at]
        cells[at] = replace(held, glyph=None if held.glyph is None else new[held.glyph])
    stubs = [replace(stub, glyph=new[stub.glyph]) for stub in found.stubs]
    shuffle(stubs)
    return replace(
        found,
        glyphs=tuple(found.glyphs[old] for old in order),
        cells=cells,
        stubs=tuple(stubs),
    )


def picture(found: Placed) -> tuple:
    """Return what a page shows, whatever the order of its glyphs, its cells and its entries.

    It holds the bands, each text, the box of each symbol, the box of the
    shapes of each entry, such as a stub, and each line of a cell.
    """

    def rounded(box: Box) -> tuple[float, ...]:
        return tuple(round(n, 3) for n in (box.x, box.y, box.w, box.h))

    bands = tuple((round(b.start, 4), round(b.end, 4)) for b in (*found.columns, *found.tracks))
    texts = sorted(
        (t.text, t.role, round(t.x, 3), round(t.y, 3)) for put in found.puts for t in put.texts
    )
    boxes = sorted(
        (glyph.track, glyph.column, glyph.kind, rounded(sym.box))
        for glyph, sym in zip(found.grid.glyphs, found.glyphs, strict=True)
    )
    inks = sorted(
        (found.entries[put.entry].layer, rounded(symbols.ink(list(put.shapes), found.style)))
        for put in found.puts
        if put.shapes
    )
    lines = sorted((at, rounded(box)) for box, _, at in wires(found))
    size = (round(found.width, 3), round(found.height, 3))
    return bands, tuple(texts), tuple(boxes), tuple(inks), tuple(lines), size


def same_in_any_order(built: BuiltProject, upright: bool) -> None:
    for sheet in ladders(built):
        base = compose(built, sheet, carries)
        want = picture(place(base, layers(base, built, STYLE), upright))
        for seed in (1, 2, 3):
            other = permuted(base, seed)
            got = picture(place(other, layers(other, built, STYLE), upright))
            assert got == want, (base.label, seed)


@WAYS
def test_a_page_of_tumbler_or_of_the_pump_is_the_same_in_any_order_of_its_glyphs(
    tumbler, upright: bool
) -> None:
    same_in_any_order(tumbler, upright)
    same_in_any_order(ferrule.build(ferrule.record(PUMP)), upright)


@WAYS
@pytest.mark.parametrize("name", sorted(SHAPES))
def test_a_page_of_the_shape_is_the_same_in_any_order_of_its_glyphs(
    name: str, upright: bool
) -> None:
    same_in_any_order(ferrule.build(shapes._record(SHAPES[name])), upright)


def test_an_upright_power_sheet_reports_each_pair_of_pin_names_that_overlap(tumbler) -> None:
    """Job 13 places the texts of an upright part of several lines. Until then each pair is a problem."""
    found = sheet_of(tumbler, 2, upright=True)
    tight = [each for each in overlaps(found) if each.tight]
    assert [(each.text.text, each.over.text) for each in tight if each.over] == [("480v-3", "H1")]
    # The name of the pin also stands on the line of the pin beside it.
    (wire,) = [each for each in tight if each.wire is not None]
    assert (wire.text.text, wire.wire) == ("480v-3", (11, 11))
    assert [p.text for p in found.problems] == [
        '"480v-3" stands on "H1": their lines are one line gap apart',
        '"480v-3" stands on a line: their lines are one line gap apart',
    ]
    for number in (6, 8):
        assert sheet_of(tumbler, number, upright=True).problems == ()


def test_a_text_on_a_line_of_a_cell_is_an_overlap(tumbler) -> None:
    """A text that the test moves onto a bare wire is an overlap that names the cell of the wire."""
    found = sheet_of(tumbler, 6)
    assert [each for each in overlaps(found) if each.wire is not None] == []
    at = next(at for at, held in found.grid.cells.items() if held.glyph is None and held.sides)
    x, y = found.middle(*at)
    index, put = next((i, p) for i, p in enumerate(found.puts) if len(p.texts) == 1)
    moved = replace(put, texts=(replace(put.texts[0], x=x, y=y + 1),))
    puts = (*found.puts[:index], moved, *found.puts[index + 1 :])
    hit = [each for each in overlaps(replace(found, puts=puts)) if each.wire is not None]
    assert [(each.entry, each.tight) for each in hit] == [(put.entry, False)]
    assert found.grid.cells[cast(tuple[int, int], hit[0].wire)].glyph is None


def test_the_upright_page_with_a_number_on_a_line_reports_it() -> None:
    """A wire number of an upright row of three lines stands on the line beside its own. No code places this number clear of the line yet."""
    built = ferrule.build(shapes._record(SHAPES["terminals and a supply, rows of three lines"]))
    (found,) = pages(built, True)
    on_line = [p.text for p in found.problems if " stands on a line: " in p.text]
    assert on_line == ['"24vdc" stands on a line: their lines are one line gap apart'] * 2
    (level,) = pages(built, False)
    assert [each for each in overlaps(level) if each.wire is not None] == []


CROWDED = "one-line or after a three-line part"


@WAYS
def test_a_part_that_starts_on_a_line_under_another_part_is_a_problem(upright: bool) -> None:
    built = ferrule.build(shapes._record(SHAPES[CROWDED]))
    (found,) = pages(built, upright)
    starts = [p for p in found.problems if " starts on a line " in p.text]
    assert starts and all(p.kind == "crowded" for p in starts)
    fixed = {t for g in found.grid.glyphs for t in range(g.track + 1, g.track + g.lines)}
    assert {p.track for p in starts} <= fixed | {
        t for t, track in enumerate(found.grid.tracks) if track.kind == "line"
    }
    # The lines of one glyph stay one line gap apart, whatever stands between them.
    gap = found.style.line_gap
    for glyph in found.grid.glyphs:
        if not glyph.across:
            lines = [found.tracks[glyph.track + i].at for i in range(glyph.lines)]
            assert [round(b - a, 6) for a, b in pairwise(lines)] == [gap] * (glyph.lines - 1)


def test_what_hangs_under_lines_one_gap_apart_gets_its_room_after_the_last_of_them() -> None:
    built = ferrule.build(shapes._record(SHAPES[CROWDED]))
    (found,) = pages(built, False)
    for put in found.puts:
        entry = found.entries[put.entry]
        if entry.layer == "stubs" and put.shapes:
            ink = symbols.ink(list(put.shapes), found.style)
            assert ink.y + ink.h <= max(
                row.end for row in found.tracks if row.start <= ink.y + ink.h
            )
            below = [row for row in found.tracks if row.start < ink.y + ink.h <= row.end]
            assert below and below[0].end >= ink.y + ink.h


@WAYS
def test_a_sheet_draws_each_cell_and_each_layer_item(tumbler, upright: bool) -> None:
    found = sheet_of(tumbler, 8, upright)
    drawn = draw(found)
    groups = [item for item in drawn.items if isinstance(item, Group)]
    cells_ = [g for g in groups if g.classes[0] == "cell"]
    assert {dict(g.data)["cell"] for g in cells_} == {
        f"{t},{c}" for t, c in found.grid.cells if cell(found, t, c)
    }
    for (t, c), held in found.grid.cells.items():
        assert cell(found, t, c) or (held.token, held.sides) == ("wire", "EW")
    # A terminal on a level page prints its strip and its screw as one text.
    joined = 0 if upright else sum(1 for g in found.grid.glyphs if g.symbol == "terminal")
    assert sum(1 for g in groups if g.classes[0] == "layer") == len(found.entries) - joined
    eight = next(s for s in tumbler.sheets if s.number == 8)
    assert scene(tumbler, eight, upright) == drawn
    assert "<svg" in svg(drawn)


def test_a_level_sheet_and_an_upright_sheet_hold_the_same_texts(tumbler) -> None:
    def words(found: Placed) -> list[str]:
        """Return each word of the page. A terminal prints "TB4-1" on a level page, so it is left out."""
        return sorted(
            word
            for put in found.puts
            if getattr(found.entries[put.entry].at, "name", None) not in ("strip", "screw")
            for text in put.texts
            for word in text.text.split()
        )

    for number in (2, 6, 8):
        level, upright = sheet_of(tumbler, number), sheet_of(tumbler, number, upright=True)
        assert level.grid == upright.grid
        assert words(level) == words(upright)


# ── Where an upright page prints (answer 7) ───────────────────────────


def put_of(found: Placed, glyph: int, name: str) -> Text:
    for put in found.puts:
        at = found.entries[put.entry].at
        if isinstance(at, AtSlot) and (at.glyph, at.name) == (glyph, name) and put.texts:
            return put.texts[0]
    raise AssertionError(name)


def test_an_upright_part_prints_its_tag_left_and_its_pins_right(tumbler) -> None:
    found = sheet_of(tumbler, 8, upright=True)
    index = next(i for i, g in enumerate(found.grid.glyphs) if g.text == "TS2")
    line = found.tracks[found.grid.glyphs[index].track].at
    tag, description, pin = (put_of(found, index, n) for n in ("tag", "description", "pin"))
    assert tag.anchor == description.anchor == "end"
    assert tag.x < line and description.x < line and tag.y < description.y
    assert pin.anchor == "start" and pin.x > line
    number = next(
        put.texts[0] for put in found.puts if found.entries[put.entry].at == AtLead(index, 0)
    )
    assert number.anchor == "end" and number.x < line


def test_an_upright_terminal_prints_its_strip_left_and_its_screw_right(tumbler) -> None:
    found = sheet_of(tumbler, 8, upright=True)
    index = next(i for i, g in enumerate(found.grid.glyphs) if g.symbol == "terminal")
    line = found.tracks[found.grid.glyphs[index].track].at
    strip, screw = put_of(found, index, "strip"), put_of(found, index, "screw")
    assert strip.x < line < screw.x and (strip.anchor, screw.anchor) == ("end", "start")


# ── Wrapping ──────────────────────────────────────────────────────────


def described(text: str, upright: bool) -> tuple[Placed, Placed]:
    """Return one coil between two wires, placed without a description and with *text* as one."""
    held = one_cell("part", "EW", "end", "coil")
    bare = place(held, (), upright)
    return bare, place(held, (Entry("labels", AtSlot(0, "description"), text, wrap=True),), upright)


def sizes(found: Placed, upright: bool) -> list[float]:
    """Return the size of each band that a line of text runs along."""
    return [band.end - band.start for band in (found.tracks if upright else found.columns)]


@WAYS
def test_a_long_description_wraps_and_widens_nothing_along_its_lines(upright: bool) -> None:
    bare, found = described("pump that fills the tank on the north side of the yard", upright)
    (put,) = found.puts
    assert len(put.texts) > 2
    assert " ".join(t.text for t in put.texts) == found.entries[0].text
    assert sizes(found, upright) == sizes(bare, upright)
    assert overlaps(found) == []


@WAYS
def test_a_single_long_word_widens_its_band(upright: bool) -> None:
    word = "Counterclockwiserotationinterlock"
    bare, found = described(f"a {word} b", upright)
    (put,) = found.puts
    assert any(word in t.text.split() for t in put.texts)
    wide = fonts.text_width(word, put.texts[0].role, STYLE)
    assert sizes(bare, upright)[1] < wide <= sizes(found, upright)[1]


def test_a_text_that_may_not_wrap_stays_on_one_line() -> None:
    held = one_cell("part", "EW", "end", "coil")
    text = "pump that fills the tank on the north side"
    found = place(held, (Entry("labels", AtSlot(0, "description"), text),))
    assert [t.text for t in found.puts[0].texts] == [text]
    assert sizes(found, False)[1] >= fonts.text_width(text, "note", STYLE)


def lines_of(found: Placed, glyph: int, name: str) -> list[str]:
    return [
        t.text
        for put in found.puts
        if found.entries[put.entry].at == AtSlot(glyph, cast(Any, name))
        for t in put.texts
    ]


def test_a_description_stays_on_one_line_when_the_room_beside_its_glyph_is_free(tumbler) -> None:
    found = sheet_of(tumbler, 8)
    for index, glyph in enumerate(found.grid.glyphs):
        if glyph.description and glyph.kind != "source":
            assert lines_of(found, index, "description") == [glyph.description]
    ts2 = next(i for i, g in enumerate(found.grid.glyphs) if g.text == "TS2")
    column = found.columns[found.grid.glyphs[ts2].column]
    wide = fonts.text_width("Burner Loop Overheat", "description", STYLE)
    assert wide > column.end - column.start


def row(parts: int, symbol: str = "coil") -> Grid:
    """Return a grid of one row that holds *parts* parts side by side, between two wires."""
    glyphs = tuple(Glyph("end", symbol, 1, c, 1, f"K{c}") for c in range(1, parts + 1))
    cells = {(1, c): Cell("part", "EW", c - 1, 0) for c in range(1, parts + 1)}
    return Grid("1", "", (Track("row"),) * 3, parts + 2, cells, glyphs, parts + 1)


LONG = "pump that fills the tank on the north side of the yard"


@WAYS
def test_two_texts_that_wrap_side_by_side_share_the_room_between_them(upright: bool) -> None:
    held = row(3)
    entries = tuple(Entry("labels", AtSlot(g, "description"), LONG, wrap=True) for g in range(3))
    found = place(held, entries, upright)
    assert overlaps(found) == []
    assert all(len(put.texts) > 1 for put in found.puts)
    assert all(" ".join(t.text for t in put.texts) == LONG for put in found.puts)


WORD = "Counterclockwiserotationinterlockswitchassembly"
BESIDE = [
    (WORD, LONG, WORD),
    (LONG, WORD, ""),
    (WORD, LONG, ""),
    (LONG, f"{WORD} x", ""),
    ("BlowerMotorOverload", "Burner loop limit switch on the north wall", "BlowerMotorOverload"),
    ("RotateMotorOverloadRelay", "Cabinet high limit thermostat", "RotateMotorOverloadRelay"),
    (LONG, "", LONG),
    (LONG, "north side tank", ""),
]


@WAYS
@pytest.mark.parametrize("symbol", ["contact", "coil"])
@pytest.mark.parametrize("texts", BESIDE)
def test_a_text_that_wraps_beside_a_wide_text_stands_on_nothing(
    texts: tuple[str, ...], symbol: str, upright: bool
) -> None:
    held = row(3, symbol)
    entries = tuple(
        Entry("labels", AtSlot(g, "description"), text, wrap=True)
        for g, text in enumerate(texts)
        if text
    )
    found = place(held, entries, upright)
    assert overlaps(found) == []
    assert found.problems == ()
    assert [" ".join(t.text for t in put.texts) for put in found.puts] == [t for t in texts if t]


def test_a_text_wraps_less_when_the_glyphs_beside_it_print_nothing_there() -> None:
    held = row(3)
    alone = place(held, (Entry("labels", AtSlot(1, "description"), LONG, wrap=True),))
    crowded = place(
        held, tuple(Entry("labels", AtSlot(g, "description"), LONG, wrap=True) for g in range(3))
    )
    assert overlaps(alone) == []
    assert len(alone.puts[0].texts) < len(crowded.puts[1].texts)
    # The free room changes no column.
    assert sizes(alone, False) == sizes(place(held), False)


# ── The look of a row ─────────────────────────────────────────────────


def test_the_loads_stand_at_the_return_rail_halfway_along_the_page(tumbler) -> None:
    found = sheet_of(tumbler, 6)
    end = found.columns[found.grid.end]
    half = STYLE.page_width / 2
    assert half - 1e-6 <= end.end < half + STYLE.grid
    loads = [i for i, g in enumerate(found.grid.glyphs) if g.column == found.grid.end]
    assert sorted(found.grid.glyphs[i].text for i in loads) == ["C1", "C2", "CALL_HEAT", "HORN"]
    # The lead into the column of the loads is the long one.
    assert end.before > 10 * max(c.before for c in found.columns[: found.grid.end])
    upright = sheet_of(tumbler, 6, upright=True)
    assert upright.columns[upright.grid.end].end >= STYLE.page_height / 2 - 1e-6


@WAYS
def test_a_wire_number_stands_at_the_middle_of_its_run(tumbler, upright: bool) -> None:
    found = sheet_of(tumbler, 6, upright)
    glyphs = found.grid.glyphs
    ol1 = next(i for i, g in enumerate(glyphs) if g.text == "OL1")
    c1 = next(i for i, g in enumerate(glyphs) if g.text == "C1")
    start, end = found.glyphs[ol1].pin("out", 0), found.glyphs[c1].pin("in", 0)
    assert start is not None and end is not None
    (number,) = (put.texts[0] for put in found.puts if found.entries[put.entry].at == AtLead(c1, 0))
    assert number.text == "17"
    x, y = found.at(AtLead(c1, 0))
    assert (number.x, number.y) == (x, y)
    box = fonts.text_box(x, y, "17", "number", number.anchor, STYLE)
    if upright:
        assert box.y + box.h / 2 == pytest.approx((start.y + end.y) / 2, abs=1.0)
        assert box.x + box.w < start.x
    else:
        assert x == pytest.approx((start.x + end.x) / 2)
        assert box.y + box.h <= start.y


def test_the_numbers_of_the_lines_of_one_glyph_stand_one_over_the_other(tumbler) -> None:
    found = sheet_of(tumbler, 2)
    t1 = next(i for i, g in enumerate(found.grid.glyphs) if g.text == "T1")
    (first, x), (second, same) = (
        (put.texts[0].text, put.texts[0].x)
        for put in found.puts
        if found.entries[put.entry].at in (AtLead(t1, 0), AtLead(t1, 1))
    )
    assert (first, second) == ("L10", "L11")
    assert x == same


def test_the_name_at_an_arrow_keeps_its_wire_number(tumbler) -> None:
    found = sheet_of(tumbler, 6)
    names = {e.text for e in found.entries if e.at in [AtSlot(i, "rail") for i in range(13)]}
    assert {"CALL_HEAT 15", "HORN 16", "T1 / 24vac-A"} <= names
    assert {"15", "16"} <= {e.text for e in found.entries if e.layer == "numbers"}


# ── Stub slots and today's layout ─────────────────────────────────────

TWO_EARTHS = """\
from ferrule import *
from ferrule.hardware.generic import *

L1, L2, L3 = Rail("L1"), Rail("L2"), Rail("L3")
PE, TE = Rail("PE", earth=True), Rail("TE", earth=True)
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    MTR1 = Motor("MTR1").pin(Earth, TE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1): load(MTR1)
"""


def test_the_slots_of_a_stub_are_where_the_layout_of_today_prints(tmp_path) -> None:
    built = build_text(tmp_path, TWO_EARTHS, "panel.py")[1]
    (plan,) = layout(built).sheets
    (mark,) = (m for m in plan.marks if m.kind == "earth")
    today = {
        (label.text, label.role): (label.x - mark.x, label.y - mark.y, label.anchor)
        for label in plan.labels
        if label.role in ("pin", "rail") and label.text in ("E", "TE")
    }
    assert set(today) == {("E", "pin"), ("TE", "rail")}
    (found,) = pages(built, False)
    index = next(i for i, g in enumerate(found.grid.glyphs) if g.text == "MTR1")
    pin = found.glyphs[index].pin("earth", 0)
    assert pin is not None
    end = (pin.x, pin.y + STYLE.earth_stub)
    grid_path = {
        (t.text, t.role): (t.x - end[0], t.y - end[1], t.anchor)
        for put in found.puts
        if getattr(found.entries[put.entry].at, "glyph", None) == index
        for t in put.texts
        if t.text in ("E", "TE")
    }
    assert set(grid_path) == set(today)
    for key, (x, y, anchor) in today.items():
        assert grid_path[key] == (pytest.approx(x), pytest.approx(y), anchor), key
    # The stub of the grid path ends where today's earth mark stands.
    (stub,) = (put for put in found.puts if found.entries[put.entry].at == AtPort(index, "earth"))
    assert any(isinstance(s, Line) and (s.x2, s.y2) == end for s in stub.shapes)


# ── Anchors ───────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "at",
    [
        AtSlot(0, cast(Any, "nowhere")),
        AtSlot(0, "pin", cast(Any, "sideways")),
        AtSlot(3, "tag"),
        AtPort(0, "earth"),
        AtLead(0, 2),
        AtCell(0, 0),
        AtRoom(7),
        AtEnd(-1),
    ],
    ids=str,
)
def test_an_item_on_an_anchor_that_the_page_lacks_raises(at) -> None:
    held = one_cell("part", "EW", "part", "contact")
    layer = "stubs" if isinstance(at, AtPort) else "labels"
    with pytest.raises(LookupError):
        place(held, (Entry(layer, at, "K1"),))


def test_every_slot_that_a_layer_names_is_a_slot_of_the_symbol(tumbler) -> None:
    found = sheet_of(tumbler, 2)
    names = set()
    for index, sym in enumerate(found.glyphs):
        slots = {s.name for s in sym.slots}
        for stub in (sym.earth, sym.ret):
            if stub is not None:
                slots |= {s.name for s in (*sym.slots_for(stub), stub.pin, stub.mark) if s}
        for item in found.entries:
            if isinstance(item.at, AtSlot) and item.at.glyph == index:
                assert item.at.name in slots, (found.grid.glyphs[index], item)
                names.add(item.at.name)
    assert {"tag", "pin", "description", "rail"} <= names


@WAYS
def test_an_item_at_a_cell_a_room_or_an_end_gets_a_place(upright: bool) -> None:
    held = one_cell("part", "EW", "part", "contact")
    items = (
        Entry("references", AtSlot(0, "refs"), "3.2", mark="nc"),
        Entry("labels", AtRoom(1), "a note under the row"),
        Entry("references", AtEnd(1), "2.4"),
        Entry("links", AtCell(1, 1), to=AtCell(1, 1)),
    )
    found = place(held, items, upright)
    reference, note, end, link = found.puts
    assert reference.shapes and reference.texts[0].text == "3.2"
    assert note.texts and end.texts
    assert [type(s) for s in link.shapes] == [Line]
    assert overlaps(found) == []
    bare = place(held, (), upright)
    assert found.tracks[1].after > bare.tracks[1].after


@WAYS
def test_at_returns_the_place_of_each_kind_of_anchor(tumbler, upright: bool) -> None:
    found = sheet_of(tumbler, 2, upright)
    index = next(i for i, g in enumerate(found.grid.glyphs) if g.text == "MTR1")
    sym = found.glyphs[index]
    tag = sym.slot("tag")
    earth = sym.pin("earth", 0)
    assert tag is not None and earth is not None and sym.earth is not None
    assert found.at(AtSlot(index, "tag")) == (tag.x, tag.y)
    assert found.at(AtPort(index, "earth")) == (earth.x, earth.y)
    # A motor with an earth stub has its description where the stub puts it.
    described = sym.earth.description
    assert found.at(AtSlot(index, "description")) == (described.x, described.y)
    glyph = found.grid.glyphs[index]
    assert found.at(AtCell(glyph.track, glyph.column)) == found.middle(glyph.track, glyph.column)
    assert found.at(AtEnd(0)) == found.xy(found.columns[-1].end, found.tracks[0].at)
    assert found.at(AtRoom(0))[0 if upright else 1] >= found.tracks[0].end
    with pytest.raises(LookupError):
        found.at(AtSlot(index, "strip"))
    with pytest.raises(LookupError):
        found.at(AtLead(index, 7))


def test_the_group_of_a_layer_entry_names_its_glyph_and_its_device(tumbler) -> None:
    found = sheet_of(tumbler, 8)
    groups = [g for g in draw(found).items if isinstance(g, Group) and g.classes[0] == "layer"]
    held = [dict(g.data) for g in groups]
    assert all("glyph" in data for data in held)
    assert {"LS3", "R4", "SV1", "TB4"} <= {data.get("device") for data in held}


# ── Stubs ─────────────────────────────────────────────────────────────


def test_a_glyph_lists_the_stubs_that_its_symbol_has_a_pin_for(tumbler) -> None:
    seen = set()
    for found in pages(tumbler, False):
        for glyph, sym in zip(found.grid.glyphs, found.glyphs, strict=True):
            has = {n for n, stub in (("earth", sym.earth), ("return", sym.ret)) if stub}
            strip = glyph.kind in NAME_KINDS or glyph.symbol == "terminal"
            assert glyph.stubs == (frozenset() if strip else has), glyph
            seen |= glyph.stubs
        for stub in found.grid.stubs:
            assert stub.name in found.grid.glyphs[stub.glyph].stubs
    assert "earth" in seen


def test_a_stub_hangs_only_under_a_symbol_that_has_a_pin_for_it(tumbler) -> None:
    eight = sheet_of(tumbler, 8)
    assert eight.grid.stubs == ()
    assert not [item for item in eight.entries if item.layer == "stubs"]
    two = sheet_of(tumbler, 2)
    assert sorted(two.grid.glyphs[s.glyph].text for s in two.grid.stubs) == ["MTR1", "MTR2"]
    for stub in two.grid.stubs:
        assert two.grid.glyphs[stub.glyph].symbol == "motor"


@pytest.mark.parametrize("name", ["tumbler", "pump", *sorted(SHAPES)])
def test_the_check_agrees_with_the_stubs_that_the_symbols_carry(name: str) -> None:
    if name in SHAPES:
        built = ferrule.build(shapes._record(SHAPES[name]))
    else:
        built = ferrule.build(ferrule.record({"tumbler": TUMBLER, "pump": PUMP}[name]))
    for sheet in ladders(built):
        found = placed(built, sheet).grid
        assert check(found, built, sheet) == []
        assert flaws(found, built, sheet) == []


def test_the_check_misses_a_stub_that_a_symbol_carries(tumbler) -> None:
    sheet = next(s for s in tumbler.sheets if s.number == 2)
    found = sheet_of(tumbler, 2).grid
    assert check(replace(found, stubs=found.stubs[1:]), tumbler, sheet)


@WAYS
def test_an_earth_stub_draws_its_mark_and_prints_the_name_of_its_pin(
    tumbler, upright: bool
) -> None:
    found = sheet_of(tumbler, 2, upright)
    stubs = [put for put in found.puts if found.entries[put.entry].layer == "stubs"]
    assert len(stubs) == 2
    assert all(len(put.shapes) > 2 for put in stubs)
    assert sum(1 for put in found.puts for t in put.texts if t.text == "E") == 2


def test_two_stubs_under_one_symbol_are_a_problem() -> None:
    held = one_cell("part", "EW", "end", "motor")
    items = (Entry("stubs", AtPort(0, "earth"), stub=0), Entry("stubs", AtPort(0, "earth"), stub=1))
    assert [p.kind for p in place(held, items).problems] == ["crowded"]


def test_the_layers_of_a_sheet_hold_each_number_of_a_lead(tumbler) -> None:
    found = sheet_of(tumbler, 8)
    numbers = {item.text for item in found.entries if item.layer == "numbers"}
    assert {"15", "24", "25", "26", "27", "8"} <= numbers
    assert layers(found.grid, tumbler, STYLE) == found.entries
