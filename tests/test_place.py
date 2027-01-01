"""Check the placement and the drawing of a grid (`ferrule.grid.place`, `ferrule.grid.draw`).

`place()` gives each column, each track, each glyph and each layer item of
a grid a place, on a level page and on an upright one. `draw()` turns the
result into a scene. The tests run both over Tumbler, the pump and the
drawings of `tests/test_shapes.py`, and over grids of one cell that hold
each token with each set of open sides.

`make test` runs the tests of the shapes on a fixed sample of the shapes
(`SAMPLED_SHAPES` of tests/test_grid.py). A test that also runs each
direction, or each text setting, takes a sample of the combinations. It
takes each shape of the sample at least once, and each pair of a direction
and a text setting. `make test-hypothesis` runs the rest.
"""

from __future__ import annotations

import random
from collections.abc import Callable, Iterable
from dataclasses import replace
from itertools import combinations, pairwise
from typing import Any, cast, get_args

import page_drawings
import pytest
import test_shapes as shapes
from crossed import cross
from page_checks import line_faults
from terminal_faults import unexpected
from test_build import build_text
from test_cables import MISTAKE_DRAWINGS
from test_grid import PUMP, SAMPLED_SHAPES, SHAPES, TUMBLER, flaws, ladders
from ways import directed, reading

import ferrule
from ferrule import fonts, symbols
from ferrule.built import BuiltProject
from ferrule.flow import FOOT, LEVEL, UPRIGHT, Flow
from ferrule.grid.cells import (
    CUT_KINDS,
    NAME_KINDS,
    SIDES,
    Cell,
    Glyph,
    Grid,
    Token,
    Track,
    fixed_tracks,
    renumbered,
)
from ferrule.grid.compose import grid as compose
from ferrule.grid.draw import cell, draw
from ferrule.grid.layers import (
    AtCell,
    AtComment,
    AtLead,
    AtList,
    AtPort,
    AtRoom,
    AtSlot,
    Entry,
    layers,
)
from ferrule.grid.nets import check
from ferrule.grid.overlaps import overlaps
from ferrule.grid.place import _spaced, place, reworded
from ferrule.grid.placed import Placed, wires
from ferrule.grid.sheet import placed, scene
from ferrule.grid.symbol import NAME_MARKS, name_mark
from ferrule.scene import Arc, Box, Circle, Group, Line, Text
from ferrule.style import PRESETS, STYLE, LabelStyle, Style
from ferrule.svg import svg

FLOWS = {"level": LEVEL, "upright": UPRIGHT}
WAYS = pytest.mark.parametrize("flow", list(FLOWS.values()), ids=list(FLOWS))


@pytest.fixture(scope="module")
def tumbler() -> BuiltProject:
    return ferrule.build(ferrule.record(TUMBLER))


def sheet_of(built: BuiltProject, number: int, flow: Flow = LEVEL, style: Style = STYLE) -> Placed:
    return placed(built, next(s for s in built.sheets if s.number == number), directed(style, flow))


def pages(built: BuiltProject, flow: Flow, style: Style = STYLE) -> list[Placed]:
    return [placed(built, sheet, directed(style, flow)) for sheet in ladders(built)]


def texts(**settings: str) -> Style:
    """Return the default style with *settings* as its text settings."""
    return replace(STYLE, labels=LabelStyle(**cast(Any, settings)))


SETTINGS: dict[str, Style] = {
    "level texts": reading(STYLE, number=False, pin=False, rail=False),
    "turned pins": reading(STYLE, pin=True),
    "pins right": texts(upright_pins="right"),
    "split": texts(terminals="split"),
    "both leads": texts(leads="both"),
    "every other value": reading(
        texts(upright_pins="right", terminals="split", leads="pin"),
        number=False,
        pin=True,
        rail=False,
    ),
    "iec": PRESETS["iec"],
}
"""A style for each value of a text setting that the default style does not have.

The iec preset is one more.
"""

STYLES = pytest.mark.parametrize("style", SETTINGS.values(), ids=list(SETTINGS))


def close(a: tuple[float, float], b: tuple[float, float]) -> bool:
    return abs(a[0] - b[0]) < 1e-6 and abs(a[1] - b[1]) < 1e-6


# ── One cell ──────────────────────────────────────────────────────────


def subsets(sides: str) -> list[str]:
    return ["".join(found) for n in range(len(sides) + 1) for found in combinations(sides, n)]


# Each token, with each set of open sides that a cell of that token can have and the glyph
# that the cell holds: its kind and its symbol.
TOKENS = [
    *(("wire", sides, None, None) for sides in subsets("NESW") if len(sides) > 1),
    ("crossing", "NESW", None, None),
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
    return Grid("1", "", (Track("row"),) * 3, 3, {(1, 1): held}, glyphs, 2, 2)


def reached(found: Placed, track: int, column: int) -> list[tuple[float, float]]:
    """Return each place on the edge of a cell that a line of the cell ends at.

    The symbol of the cell's glyph is left out, because the symbol of a
    glyph of several lines is drawn whole in the cell of its first line.
    The slant of a link of a `chain()` is left out too, with both of its ends
    (`Cell.slant`). It runs on over the lead of the symbol in the next cell.
    """
    held = found.grid.cells[track, column]
    own = () if held.glyph is None else found.glyphs[held.glyph].shapes
    box = found.box(track, column)
    ends: list[tuple[float, float]] = []
    bends: list[tuple[float, float]] = []
    for shape in cell(found, track, column):
        if not isinstance(shape, Line) or shape in own:
            continue
        if held.slant and shape.x1 != shape.x2 and shape.y1 != shape.y2:
            bends += [(shape.x1, shape.y1), (shape.x2, shape.y2)]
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
        if (x, y) not in bends
        and min(abs(x - box.x), abs(x - box.x - box.w), abs(y - box.y), abs(y - box.y - box.h))
        < eps
    ]


def reaches_its_open_sides(found: Placed, track: int, column: int) -> None:
    """Assert that the lines of a cell end on its edge at the middle of each open side, and nowhere else.

    A core of a ZIPLink cable that the card has no pin for is open on one
    side only. Its line runs to the other side too, past its marking.
    It ends free there, so it stops short of the middle
    of that side by `Style.free_end`.

    The lines of a wire cell meet in the middle of the cell. When a lane has
    given up its room on one side, that middle is on the edge of the cell,
    so a line may end there too.
    """
    held = found.grid.cells[track, column]
    box = found.box(track, column)
    ends = reached(found, track, column)
    cabled = held.glyph is not None and found.grid.glyphs[held.glyph].cable is not None
    open_sides = [found.side(track, column, side) for side in SIDES if side in held.sides]
    if cabled and held.sides in ("E", "W"):
        free = found.side(track, column, "E" if held.sides == "W" else "W")
        stop = Line(*open_sides[0], *free).stopped(found.style.free_end)
        lines = [shape for shape in cell(found, track, column) if isinstance(shape, Line)]
        drawn = [at for line in lines for at in ((line.x1, line.y1), (line.x2, line.y2))]
        assert any(close(at, (stop.x2, stop.y2)) for at in drawn), (track, column, held)
        if found.style.free_end == 0:
            open_sides.append(free)
    middle = found.middle(track, column)
    # A lane gives up its room along the lines only, so at its W or its E side.
    tight = held.token == "wire" and any(close(middle, found.side(track, column, s)) for s in "WE")
    for end in ends:
        at_side = any(close(end, side) for side in open_sides)
        assert at_side or (tight and close(end, middle)), (track, column, held)
    pins = () if held.glyph is None else found.glyphs[held.glyph].pins
    for side in open_sides:
        if any(close(side, (pin.x, pin.y)) for pin in pins):
            # The lane of a `chain()` can stand right at the pin, so the line between has no length.
            continue
        # A line that runs from the middle to a side at the same place has no length.
        if (box.w > 0 and box.h > 0) or (tight and not close(side, middle)):
            assert any(close(end, side) for end in ends), (track, column, held)


@WAYS
@pytest.mark.parametrize(("token", "sides", "kind", "symbol"), TOKENS)
def test_the_lines_of_a_cell_reach_exactly_the_middles_of_its_open_sides(
    token: str, sides: str, kind: str | None, symbol: str | None, flow: Flow
) -> None:
    found = place(one_cell(token, sides, kind, symbol), (), directed(STYLE, flow))
    box = found.box(1, 1)
    reaches_its_open_sides(found, 1, 1)
    if (token, sides) == ("wire", "EW"):
        # A column where lines only pass along the rows has no width, so the two sides are
        # one place and the cell draws nothing.
        assert found.flow.along(box.w, box.h) == 0
        assert found.side(1, 1, "W") == found.side(1, 1, "E")
        assert cell(found, 1, 1) == []
    else:
        assert box.w > 0 and box.h > 0
        assert len(reached(found, 1, 1)) == len(sides)


@WAYS
@pytest.mark.parametrize(("preset", "arcs"), [("us", 1), ("iec", 0)])
def test_a_crossing_hops_or_crosses_plain_as_the_style_says(
    preset: str, arcs: int, flow: Flow
) -> None:
    # `us` hops, `iec` crosses plain. Neither draws a dot.
    found = place(one_cell("crossing", "NESW", None, None), (), directed(PRESETS[preset], flow))
    shapes = cell(found, 1, 1)
    assert sum(isinstance(shape, Arc) for shape in shapes) == arcs
    assert not any(isinstance(shape, Circle) for shape in shapes)
    reaches_its_open_sides(found, 1, 1)


@WAYS
@pytest.mark.parametrize("beside", [0, 2])
def test_a_lane_with_a_crossing_keeps_the_room_of_its_hop(beside: int, flow: Flow) -> None:
    """Place a crossing with closer lanes, beside a contact on another track, and check its lines."""
    glyph = Glyph("part", "contact", 0, beside, 1, "K1")
    cells = {
        (0, beside): Cell("part", "EW", 0, 0),
        (1, 1): Cell("wire", "NS"),
        (2, 0): Cell("wire", "EW"),
        (2, 1): Cell("crossing", "NESW"),
        (2, 2): Cell("wire", "EW"),
    }
    page = Grid("1", "", (Track("row"),) * 4, 3, cells, (glyph,), 2, 2)
    _, found = _spaced(page, (), directed(STYLE, flow), None, "sides", close=True)
    assert found is not None
    for at in cells:
        reaches_its_open_sides(found, *at)


def test_every_token_has_a_cell_among_the_single_cells() -> None:
    assert {token for token, *_ in TOKENS} == set(get_args(Token))


@WAYS
def test_a_wire_cell_joins_its_lines_in_its_middle_and_dots_a_tee(flow: Flow) -> None:
    found = place(one_cell("wire", "NEW", None, None), (), directed(STYLE, flow))
    shapes_ = cell(found, 1, 1)
    middle = found.middle(1, 1)
    lines = [s for s in shapes_ if isinstance(s, Line)]
    assert all(close((line.x2, line.y2), middle) for line in lines)
    assert len(shapes_) == len(lines) + 1
    bend = cell(place(one_cell("wire", "NE", None, None), (), directed(STYLE, flow)), 1, 1)
    assert all(isinstance(s, Line) for s in bend)


@WAYS
def test_the_lines_of_a_part_end_at_the_pins_of_its_symbol(flow: Flow) -> None:
    found = place(one_cell("part", "EW", "part", "contact"), (), directed(STYLE, flow))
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
    assert shapes.slanted(found) == [], found.grid.label
    for glyph, sym in zip(found.grid.glyphs, found.glyphs, strict=True):
        if glyph.kind in NAME_KINDS:
            continue
        cols = range(glyph.column, glyph.column + (glyph.lines if glyph.across else 1))
        start, end = found.columns[cols[0]].start, found.columns[cols[-1]].end
        box = sym.box
        low, high, _, _ = found.flow.spans(box)
        assert start - 1e-6 <= low and high <= end + 1e-6, glyph
    for put in found.puts:
        for text in put.texts:
            box = fonts.box(text, st)
            assert box.x >= 0 and box.y >= 0, text
            assert box.x + box.w <= found.width and box.y + box.h <= found.height, text
    assert overlaps(found) == [], found.grid.label
    assert line_faults(found) == []


@WAYS
def test_each_sheet_of_tumbler_and_of_the_pump_places_soundly(tumbler, flow: Flow) -> None:
    pump = ferrule.build(ferrule.record(PUMP))
    for built in (tumbler, pump):
        for found in pages(built, flow):
            sound(found)
            if flow == LEVEL:
                assert found.problems == (), found.grid.label


@pytest.mark.parametrize(("name", "flow"), cross(SAMPLED_SHAPES, FLOWS))
def test_the_shape_places_soundly_and_no_text_stands_on_a_text_or_on_ink(
    name: str, flow: Flow
) -> None:
    built = ferrule.build(shapes._record(SHAPES[name]))
    for found in pages(built, flow):
        sound(found)


@STYLES
@WAYS
def test_each_sheet_of_tumbler_and_of_the_pump_places_soundly_with_each_text_setting(
    tumbler, flow: Flow, style: Style
) -> None:
    pump = ferrule.build(ferrule.record(PUMP))
    for built in (tumbler, pump):
        for found in pages(built, flow, style):
            sound(found)
            if flow == LEVEL:
                assert found.problems == (), found.grid.label


@pytest.mark.parametrize(("name", "flow", "style"), cross(SAMPLED_SHAPES, FLOWS, SETTINGS))
def test_the_shape_places_soundly_with_each_text_setting(
    name: str, flow: Flow, style: Style
) -> None:
    built = ferrule.build(shapes._record(SHAPES[name]))
    for found in pages(built, flow, style):
        sound(found)


def permuted(found: Grid, seed: int) -> Grid:
    """Return *found* with its glyphs, its cells and its stubs in another order.

    The cells, the stubs and the joined glyphs name the same glyphs.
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
        glyphs=renumbered((found.glyphs[old] for old in order), new),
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
        (t.text, t.role, round(t.x, 3), round(t.y, 3), t.anchor, t.angle)
        for put in found.puts
        for t in put.texts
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


def same_in_any_order(built: BuiltProject, flow: Flow, style: Style = STYLE) -> None:
    for sheet in ladders(built):
        base = compose(built, sheet, lambda name, lines: symbols.stubs(name, lines, style))
        want = picture(place(base, layers(base, built, style), style))
        for seed in (1, 2, 3):
            other = permuted(base, seed)
            got = picture(place(other, layers(other, built, style), style))
            assert got == want, (base.label, seed)


@WAYS
def test_a_page_of_tumbler_or_of_the_pump_is_the_same_in_any_order_of_its_glyphs(
    tumbler, flow: Flow
) -> None:
    same_in_any_order(tumbler, flow)
    same_in_any_order(ferrule.build(ferrule.record(PUMP)), flow)


@STYLES
@WAYS
def test_a_page_is_the_same_in_any_order_of_its_glyphs_with_each_text_setting(
    tumbler, flow: Flow, style: Style
) -> None:
    same_in_any_order(tumbler, flow, style)
    same_in_any_order(ferrule.build(ferrule.record(PUMP)), flow, style)


@pytest.mark.parametrize(("name", "flow"), cross(SAMPLED_SHAPES, FLOWS))
def test_a_page_of_the_shape_is_the_same_in_any_order_of_its_glyphs(name: str, flow: Flow) -> None:
    same_in_any_order(ferrule.build(shapes._record(SHAPES[name])), flow)


LONG_PINS = """
from ferrule import *
from ferrule.hardware.generic import *


class Hammond(Transformer):
    labels = {LABELS}


L1, L2 = Rail.supply("L1", "L2", volts="480vac")
with Location("Main"):
    T1 = Hammond("T1", primary="480vac", secondary="240vac").spare("X1", "X2")
with Sheet("Power"):
    with power(L1, L2): load(T1)
"""


WINDINGS = {
    "primary": '{"H1": "480v-1", "H2": "480v-3"}',
    "secondary": '{"X1": "240v-1", "X2": "240v-3"}',
}


@pytest.mark.parametrize("along", [True, False], ids=["turned", "level"])
@pytest.mark.parametrize("side", ["left", "right"])
@pytest.mark.parametrize("winding", WINDINGS)
def test_an_upright_power_sheet_gives_each_long_pin_name_room(
    tumbler, winding: str, side: str, along: bool
) -> None:
    """A long level pin name stands between its line and the next one, so it spreads those two lines.

    One winding of the transformer has two names such as "480v-1" and
    "480v-3". They don't fit in one line gap, on the left of their lines or on
    the right. A name that reads along its line is narrower, so it spreads no
    line. The outputs have no wire here, because a long name at the arrow of
    an output spreads the lines too.
    """
    style = reading(texts(upright_pins=side), pin=along)
    for number in (2, 7, 9):
        found = sheet_of(tumbler, number, UPRIGHT, style)
        assert overlaps(found) == [] and found.problems == ()
    text = LONG_PINS.replace("{LABELS}", WINDINGS[winding])
    found = sheet_of(ferrule.build(shapes._record(text)), 2, UPRIGHT, style)
    (glyph,) = [g for g in found.grid.glyphs if g.device == "T1"]
    first, second = (found.tracks[glyph.track + line].at for line in (0, 1))
    if along:
        assert second - first == pytest.approx(style.line_gap)
    else:
        assert second - first > style.line_gap + 1
    # On sheet 2 of Tumbler, a pin name that fits leaves its lines one line gap apart.
    gaps = [b.at - a.at for a, b in pairwise(sheet_of(tumbler, 2, UPRIGHT, style).tracks)]
    assert min(gaps) == pytest.approx(style.line_gap)


def test_a_text_on_a_line_of_a_cell_is_an_overlap(tumbler) -> None:
    """A text that the test moves onto a bare wire is an overlap that names the cell of the wire."""
    found = sheet_of(tumbler, 7)
    assert [each for each in overlaps(found) if each.wire is not None] == []
    at = next(at for at, held in found.grid.cells.items() if held.glyph is None and held.sides)
    x, y = found.middle(*at)
    index, put = next((i, p) for i, p in enumerate(found.puts) if len(p.texts) == 1)
    moved = replace(put, texts=(replace(put.texts[0], x=x, y=y + 1),))
    puts = (*found.puts[:index], moved, *found.puts[index + 1 :])
    hit = [each for each in overlaps(replace(found, puts=puts)) if each.wire is not None]
    assert [(each.entry, each.lacks) for each in hit] == [(put.entry, {})]
    assert found.grid.cells[cast(tuple[int, int], hit[0].wire)].glyph is None


def test_the_upright_page_gives_a_level_number_room_from_the_line_beside_its_own() -> None:
    """A level wire number of an upright row of three lines spreads the lines that it stands between.

    With the pin names on the right, the number stands left of its line,
    where the first line of the row is. With the pin names on the left, the
    number of this row has room on its right. A turned number is narrower,
    so it spreads none of these lines.
    """
    built = ferrule.build(shapes._record(SHAPES["terminals and a supply, rows of three lines"]))
    for side in ("left", "right"):
        spread = []
        for along in (False, True):
            style = reading(texts(upright_pins=side), number=along)
            (found,) = pages(built, UPRIGHT, style)
            assert overlaps(found) == [], (side, along)
            at = [track.at for track in found.tracks]
            fixed = fixed_tracks(found.grid)
            spread.append(sum(at[t] - at[t - 1] for t in range(1, len(at)) if fixed[t]))
        assert (spread[0] > spread[1] + 1) == (side == "right"), (side, spread)
    (level,) = pages(built, LEVEL)
    assert [each for each in overlaps(level) if each.wire is not None] == []


ONE_LINE_OR = "one-line or after a three-line part"


@WAYS
def test_a_branch_beside_a_part_of_three_lines_starts_after_its_last_line(flow: Flow) -> None:
    """LS2 stands under LS1. No tag stands between two lines of CB1, and its lines stay close."""
    built = ferrule.build(shapes._record(SHAPES[ONE_LINE_OR]))
    (found,) = pages(built, flow)
    assert found.problems == ()
    glyphs = {glyph.device: glyph for glyph in found.grid.glyphs if glyph.device}
    assert glyphs["LS1"].track == glyphs["CB1"].track
    assert glyphs["LS2"].track == glyphs["CB1"].track + glyphs["CB1"].lines
    gap = found.style.line_gap
    for glyph in found.grid.glyphs:
        if not glyph.across:
            lines = [found.tracks[glyph.track + i].at for i in range(glyph.lines)]
            assert [round(b - a, 6) for a, b in pairwise(lines)] == [gap] * (glyph.lines - 1)


@WAYS
def test_a_part_right_under_another_of_its_group_has_room(flow: Flow) -> None:
    """The build rejects a switch in a group of terminals. The page draws it on the line of its place, with room for its tag."""
    built = ferrule.build(shapes._record(MISTAKE_DRAWINGS["group, a device"]))
    (found,) = pages(built, flow)
    assert found.problems == ()


def test_what_hangs_under_lines_one_gap_apart_gets_its_room_after_the_last_of_them() -> None:
    built = ferrule.build(shapes._record(SHAPES[ONE_LINE_OR]))
    (found,) = pages(built, LEVEL)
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
def test_a_sheet_draws_each_cell_and_each_layer_item(tumbler, flow: Flow) -> None:
    found = sheet_of(tumbler, 9, flow)
    drawn = draw(found, tumbler)
    groups = nested(drawn.items)
    cells_ = [g for g in groups if g.classes[0] == "cell"]
    assert {dict(g.data)["cell"] for g in cells_} == {
        f"{t},{c}" for t, c in found.grid.cells if cell(found, t, c)
    }
    for (t, c), held in found.grid.cells.items():
        assert cell(found, t, c) or (held.token, held.sides) == ("wire", "EW")
    # Each cell draws its shapes once, in the groups of what they draw.
    for t, c in found.grid.cells:
        shapes = [s for g in cells_ if dict(g.data)["cell"] == f"{t},{c}" for s in g.items]
        assert sorted(map(repr, shapes)) == sorted(map(repr, cell(found, t, c))), (t, c)
    # A terminal prints its strip and its screw as one text.
    joined = sum(1 for g in found.grid.glyphs if g.symbol == "terminal")
    assert joined
    assert sum(1 for g in groups if g.classes[0] == "layer") == len(found.entries) - joined
    split = draw(sheet_of(tumbler, 9, flow, SETTINGS["split"]), tumbler)
    layer = [g for g in nested(split.items) if g.classes[0] == "layer"]
    assert len(layer) == len(found.entries)
    burner = next(s for s in tumbler.sheets if s.number == 9)
    assert scene(tumbler, burner, directed(STYLE, flow)) == drawn
    assert "<svg" in svg(drawn)


def nested(items: Iterable[object]) -> list[Group]:
    """Return every group of *items*, groups inside groups included."""
    found: list[Group] = []
    for item in items:
        if isinstance(item, Group):
            found.append(item)
            found += nested(item.items)
    return found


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

    for number in (2, 7, 9):
        level, upright = sheet_of(tumbler, number), sheet_of(tumbler, number, UPRIGHT)
        # The gaps between the lines differ, because the texts reach other lines.
        bare = [Track(track.kind) for track in level.grid.tracks]
        assert [Track(track.kind) for track in upright.grid.tracks] == bare
        # The foot of the page decides where a return ends, and it goes with the flow (`ways.directed`).
        # R3 returns on a core and not on the rail of its block. So the grids have one foot here.
        same = sheet_of(tumbler, number, style=replace(STYLE, foot=FOOT[UPRIGHT]))
        assert replace(same.grid, tracks=()) == replace(upright.grid, tracks=())
        assert words(level) == words(upright)


# ── Where an upright page prints ──────────────────────────────────────


def put_of(found: Placed, glyph: int, name: str) -> Text:
    for put in found.puts:
        at = found.entries[put.entry].at
        if isinstance(at, AtSlot) and (at.glyph, at.name) == (glyph, name) and put.texts:
            return put.texts[0]
    raise AssertionError(name)


def number_of(found: Placed, glyph: int, line: int = 0) -> Text:
    (number,) = (
        put.texts[0] for put in found.puts if found.entries[put.entry].at == AtLead(glyph, line)
    )
    return number


@pytest.mark.parametrize("along", [True, False], ids=["turned", "level"])
def test_an_upright_part_prints_its_tag_then_its_pins_then_its_line_then_its_number(
    tumbler, along: bool
) -> None:
    found = sheet_of(tumbler, 9, UPRIGHT, reading(STYLE, pin=along))
    st = found.style
    index = next(i for i, g in enumerate(found.grid.glyphs) if g.text == "TS2")
    line = found.tracks[found.grid.glyphs[index].track].at
    tag, description, pin = (put_of(found, index, n) for n in ("tag", "description", "pin"))
    assert tag.anchor == description.anchor == "end"
    assert (tag.angle, description.angle, pin.angle) == (0, 0, -90 if along else 0)
    assert tag.y < description.y
    # The stack ends one label gap left of the ink. It ends as far left of the widest level pin
    # name, and one text gap left of the turned ones. Each pin name ends left of the line.
    names = [
        fonts.box(put.texts[0], st)
        for put in found.puts
        for at in [found.entries[put.entry].at]
        if isinstance(at, AtSlot) and (at.glyph, at.name) == (index, "pin") and put.texts
    ]
    assert len(names) == 2 and fonts.box(pin, st) in names
    beside = st.text_gap if along else st.label_gap
    left = min(found.glyphs[index].box.x - st.label_gap, *(b.x - beside for b in names))
    assert tag.x == description.x == pytest.approx(left)
    assert all(name.x + name.w < line for name in names)
    # The number reads up the line, one label gap right of it.
    number = number_of(found, index)
    box = fonts.box(number, st)
    assert (number.anchor, number.angle) == ("middle", -90)
    assert box.x == pytest.approx(line + st.label_gap)
    assert (box.w, box.h) == pytest.approx(
        (fonts.text_box(0, 0, "", "number").h, fonts.text_width(number.text, "number"))
    )


def test_an_upright_part_with_its_pins_on_the_right_prints_its_number_on_the_left(tumbler) -> None:
    found = sheet_of(tumbler, 9, UPRIGHT, SETTINGS["pins right"])
    st = found.style
    index = next(i for i, g in enumerate(found.grid.glyphs) if g.text == "TS2")
    line = found.tracks[found.grid.glyphs[index].track].at
    tag, description, pin = (put_of(found, index, n) for n in ("tag", "description", "pin"))
    assert tag.anchor == description.anchor == "end"
    assert tag.x < line and description.x < line and tag.y < description.y
    # No pin name stands between the stack and the symbol, so the stack ends at the ink.
    assert tag.x == pytest.approx(found.glyphs[index].box.x - st.label_gap)
    assert (pin.anchor, pin.angle) == ("start", 0) and pin.x > line
    number = number_of(found, index)
    box = fonts.box(number, st)
    assert (number.anchor, number.angle) == ("middle", -90)
    assert box.x + box.w == pytest.approx(line - st.label_gap)


@pytest.mark.parametrize("side", ["left", "right"])
def test_a_level_number_of_an_upright_line_stands_on_the_side_that_the_pins_are_not_on(
    tumbler, side: str
) -> None:
    style = reading(texts(upright_pins=side), number=False)
    found = sheet_of(tumbler, 9, UPRIGHT, style)
    index = next(i for i, g in enumerate(found.grid.glyphs) if g.text == "TS2")
    line = found.tracks[found.grid.glyphs[index].track].at
    number = number_of(found, index)
    assert number.angle == 0
    if side == "left":
        assert (number.anchor, number.x) == ("start", pytest.approx(line + style.label_gap))
    else:
        assert (number.anchor, number.x) == ("end", pytest.approx(line - style.label_gap))


@pytest.mark.parametrize("along", [True, False], ids=["turned", "level"])
def test_an_upright_terminal_prints_one_text_on_the_side_of_the_pin_names(
    tumbler, along: bool
) -> None:
    for side, style in (("left", STYLE), ("right", SETTINGS["pins right"])):
        style = reading(style, pin=along)
        found = sheet_of(tumbler, 9, UPRIGHT, style)
        index = next(i for i, g in enumerate(found.grid.glyphs) if g.symbol == "terminal")
        line = found.tracks[found.grid.glyphs[index].track].at
        one = put_of(found, index, "screw")
        assert one.text == "TB4-1"
        assert (one.x < line) == (side == "left")
        level = "end" if side == "left" else "start"
        assert (one.anchor, one.angle) == (("middle", -90) if along else (level, 0))
        with pytest.raises(AssertionError):
            put_of(found, index, "strip")


@pytest.mark.parametrize("along", [True, False], ids=["turned", "level"])
def test_an_upright_split_terminal_prints_its_strip_left_and_its_screw_right(
    tumbler, along: bool
) -> None:
    found = sheet_of(tumbler, 9, UPRIGHT, reading(SETTINGS["split"], pin=along))
    index = next(i for i, g in enumerate(found.grid.glyphs) if g.symbol == "terminal")
    line = found.tracks[found.grid.glyphs[index].track].at
    strip, screw = put_of(found, index, "strip"), put_of(found, index, "screw")
    assert (strip.text, screw.text) == ("TB4", "1")
    assert strip.x < line < screw.x and (strip.anchor, strip.angle) == ("end", 0)
    assert (screw.anchor, screw.angle) == (("middle", -90) if along else ("start", 0))


def test_a_level_split_terminal_prints_its_strip_over_it_and_its_screw_under_it(tumbler) -> None:
    found = sheet_of(tumbler, 9, style=SETTINGS["split"])
    st = found.style
    index = next(i for i, g in enumerate(found.grid.glyphs) if g.symbol == "terminal")
    ink = found.glyphs[index].box
    strip, screw = (fonts.box(put_of(found, index, n), st) for n in ("strip", "screw"))
    assert (put_of(found, index, "strip").text, put_of(found, index, "screw").text) == ("TB4", "1")
    # The strip stands on the line that the joined text stands on, and the screw under the ink.
    assert put_of(found, index, "strip").y < ink.y and screw.y >= ink.y + ink.h
    middle = ink.x + ink.w / 2
    assert strip.x + strip.w / 2 == pytest.approx(middle) == screw.x + screw.w / 2
    joined = sheet_of(tumbler, 9)
    assert put_of(joined, index, "screw").text == "TB4-1"


def test_the_presets_set_the_symbol_set_and_the_text_settings() -> None:
    us, iec = PRESETS["us"], PRESETS["iec"]
    assert us == STYLE
    assert us.labels == LabelStyle("left", "joined")
    assert (iec.symbol_set, iec.labels) == ("iec", LabelStyle("left", "split"))


# ── Turned text ───────────────────────────────────────────────────────


def test_the_box_of_a_turned_text_is_the_level_box_turned_about_its_anchor() -> None:
    level = fonts.text_box(0, 0, "L10", "number", "middle")
    up = fonts.text_box(100, 50, "L10", "number", "middle", STYLE, -90)
    # The text runs up from its anchor, with its ascent on the left of the baseline.
    assert (up.x, up.y) == pytest.approx((100 + level.y, 50 - level.w / 2))
    assert (up.w, up.h) == pytest.approx((level.h, level.w))
    start = fonts.text_box(100, 50, "L10", "number", "start", STYLE, -90)
    assert (start.y, start.y + start.h) == pytest.approx((50 - level.w, 50))
    down = fonts.text_box(100, 50, "L10", "number", "start", STYLE, 90)
    assert (down.x + down.w, down.y) == pytest.approx((100 - level.y, 50))
    text = Text(100, 50, "L10", "number", "middle", -90)
    assert fonts.box(text) == up
    inked = symbols.ink([text], STYLE)
    assert (inked.x, inked.y, inked.w, inked.h) == pytest.approx((up.x, up.y, up.w, up.h))
    assert fonts.box(replace(text, angle=0)) == fonts.text_box(100, 50, "L10", "number", "middle")
    # The level box is the box that every sheet of today measures.
    moved = fonts.text_box(100, 50, "L10", "number", "middle", STYLE, 0)
    assert (moved.x, moved.y, moved.w, moved.h) == pytest.approx(
        (level.x + 100, level.y + 50, level.w, level.h)
    )


def test_a_turned_number_is_measured_as_turned(tumbler) -> None:
    """The run is as long as the turned number needs, and the overlaps read the turned box."""
    built = ferrule.build(shapes._record(SHAPES["terminals and a supply, rows of three lines"]))
    (found,) = pages(built, UPRIGHT)
    st = found.style
    turned = [
        (k, put.texts[0])
        for k, put in enumerate(found.puts)
        if isinstance(found.entries[put.entry].at, AtLead) and put.texts
    ]
    assert turned and all(text.angle == -90 for _, text in turned)
    drawn = [box for box, _, _ in wires(found)]
    for _, text in turned:
        box = fonts.box(text, st)
        # The line beside the number is longer than the number, by a label gap at each end.
        beside = [
            line for line in drawn if line.w < 1e-6 and 0 < box.x - line.x <= st.label_gap + 1e-6
        ]
        low, high = min(b.y for b in beside), max(b.y + b.h for b in beside)
        assert low <= box.y - st.label_gap + 1e-6 and box.y + box.h + st.label_gap <= high + 1e-6
    assert overlaps(found) == []
    # The same text as a level box would stand on its own line.
    k, text = next((k, text) for k, text in turned if text.text == "24vdc")
    level = replace(found.puts[k], texts=(replace(text, angle=0),))
    moved = replace(found, puts=(*found.puts[:k], level, *found.puts[k + 1 :]))
    assert [each.text.text for each in overlaps(moved) if each.wire is not None] == ["24vdc"]


# ── Another text for an entry ─────────────────────────────────────────


def test_a_turned_number_stays_turned_when_it_gets_another_text(tumbler) -> None:
    found = sheet_of(tumbler, 9, UPRIGHT)
    index, put = next(
        (k, put)
        for k, put in enumerate(found.puts)
        if isinstance(found.entries[put.entry].at, AtLead) and put.texts
    )
    entry = found.entries[put.entry]
    (old,) = put.texts
    again = reworded(found, {put.entry: replace(entry, text="L123456")})
    (new,) = again.puts[index].texts
    assert new == replace(old, text="L123456") and new.angle == -90
    with pytest.raises(ValueError, match="a turned text takes no mark"):
        reworded(found, {put.entry: replace(entry, mark="figure")})


# ── Wrapping ──────────────────────────────────────────────────────────


def described(text: str, flow: Flow) -> tuple[Placed, Placed]:
    """Return one coil between two wires, placed without a description and with *text* as one."""
    held = one_cell("part", "EW", "end", "coil")
    bare = place(held, (), directed(STYLE, flow))
    return bare, place(
        held, (Entry("labels", AtSlot(0, "description"), text, wrap=True),), directed(STYLE, flow)
    )


def sizes(found: Placed, flow: Flow) -> list[float]:
    """Return the size of each band that a line of text runs along."""
    return [band.end - band.start for band in (found.columns if flow == LEVEL else found.tracks)]


@WAYS
def test_a_long_description_wraps_and_widens_nothing_along_its_lines(flow: Flow) -> None:
    bare, found = described("pump that fills the tank on the north side of the yard", flow)
    (put,) = found.puts
    assert len(put.texts) > 2
    assert " ".join(t.text for t in put.texts) == found.entries[0].text
    assert sizes(found, flow) == sizes(bare, flow)
    assert overlaps(found) == []


@WAYS
def test_a_single_long_word_widens_its_band(flow: Flow) -> None:
    word = "Counterclockwiserotationinterlock"
    bare, found = described(f"a {word} b", flow)
    (put,) = found.puts
    assert any(word in t.text.split() for t in put.texts)
    wide = fonts.text_width(word, put.texts[0].role, STYLE)
    assert sizes(bare, flow)[1] < wide <= sizes(found, flow)[1]


def test_a_text_that_may_not_wrap_stays_on_one_line() -> None:
    held = one_cell("part", "EW", "end", "coil")
    text = "pump that fills the tank on the north side"
    found = place(held, (Entry("labels", AtSlot(0, "description"), text),), STYLE)
    assert [t.text for t in found.puts[0].texts] == [text]
    assert sizes(found, LEVEL)[1] >= fonts.text_width(text, "note", STYLE)


def lines_of(found: Placed, glyph: int, name: str) -> list[str]:
    return [
        t.text
        for put in found.puts
        if found.entries[put.entry].at == AtSlot(glyph, cast(Any, name))
        for t in put.texts
    ]


def test_a_description_stays_on_one_line_when_the_room_beside_its_glyph_is_free() -> None:
    """With the sizes of the style with no look, sheet 8 has room for each description on one line.

    That is so without the capsules of cbl1, which take the room beside TS2
    and R3. The test draws no box around a location, because the side of a
    box takes some of that room. The presets print a description at 7 pt,
    where this style prints it at 6.5 pt, and R3's description then wraps
    onto two lines.
    """
    style = Style()
    source = page_drawings.tumbler_without_cores()
    tumbler = ferrule.build(ferrule.record(TUMBLER, source=source))
    found = sheet_of(replace(tumbler, panels=()), 8, style=style)
    for index, glyph in enumerate(found.grid.glyphs):
        if glyph.description and glyph.kind != "source":
            assert lines_of(found, index, "description") == [glyph.description]
    ts2 = next(i for i, g in enumerate(found.grid.glyphs) if g.text == "TS2")
    column = found.columns[found.grid.glyphs[ts2].column]
    wide = fonts.text_width("Burner Loop Overheat", "description", style)
    assert wide > column.end - column.start


def row(parts: int, symbol: str = "coil") -> Grid:
    """Return a grid of one row that holds *parts* parts side by side, between two wires."""
    glyphs = tuple(Glyph("end", symbol, 1, c, 1, f"K{c}") for c in range(1, parts + 1))
    cells = {(1, c): Cell("part", "EW", c - 1, 0) for c in range(1, parts + 1)}
    return Grid("1", "", (Track("row"),) * 3, parts + 2, cells, glyphs, parts + 1, parts + 1)


LONG = "pump that fills the tank on the north side of the yard"


@WAYS
def test_two_texts_that_wrap_side_by_side_share_the_room_between_them(flow: Flow) -> None:
    held = row(3)
    entries = tuple(Entry("labels", AtSlot(g, "description"), LONG, wrap=True) for g in range(3))
    found = place(held, entries, directed(STYLE, flow))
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
    texts: tuple[str, ...], symbol: str, flow: Flow
) -> None:
    held = row(3, symbol)
    entries = tuple(
        Entry("labels", AtSlot(g, "description"), text, wrap=True)
        for g, text in enumerate(texts)
        if text
    )
    found = place(held, entries, directed(STYLE, flow))
    assert overlaps(found) == []
    assert found.problems == ()
    assert [" ".join(t.text for t in put.texts) for put in found.puts] == [t for t in texts if t]


def test_a_text_wraps_less_when_the_glyphs_beside_it_print_nothing_there() -> None:
    held = row(3)
    alone = place(held, (Entry("labels", AtSlot(1, "description"), LONG, wrap=True),), STYLE)
    crowded = place(
        held,
        tuple(Entry("labels", AtSlot(g, "description"), LONG, wrap=True) for g in range(3)),
        STYLE,
    )
    assert overlaps(alone) == []
    assert len(alone.puts[0].texts) < len(crowded.puts[1].texts)
    # The free room changes no column.
    assert sizes(alone, LEVEL) == sizes(place(held, (), STYLE), LEVEL)


# ── The look of a row ─────────────────────────────────────────────────


def test_the_loads_stand_at_the_return_rail_halfway_along_the_page(tumbler) -> None:
    found = sheet_of(tumbler, 7)
    end = found.columns[found.grid.end]
    half = STYLE.page_width / 2
    assert half - 1e-6 <= end.end < half + STYLE.grid
    loads = [i for i, g in enumerate(found.grid.glyphs) if g.column == found.grid.end]
    assert sorted(found.grid.glyphs[i].text for i in loads) == ["C1", "C2", "CALL_HEAT", "HORN"]
    # The lead into the column of the loads is the long one.
    assert end.before > 10 * max(c.before for c in found.columns[: found.grid.end])
    upright = sheet_of(tumbler, 7, UPRIGHT)
    assert upright.columns[upright.grid.end].end >= STYLE.page_height / 2 - 1e-6


def test_the_numbers_of_the_lines_of_one_glyph_stand_one_over_the_other(tumbler) -> None:
    found = sheet_of(tumbler, 2)
    t1 = next(i for i, g in enumerate(found.grid.glyphs) if g.text == "T1")
    (first, x), (second, same) = (
        (put.texts[0].text, put.texts[0].x)
        for put in found.puts
        if found.entries[put.entry].at in (AtLead(t1, 0), AtLead(t1, 1))
    )
    assert (first, second) == ("L10", "L12")
    assert x == same


def test_the_name_at_an_arrow_keeps_its_wire_number(tumbler) -> None:
    found = sheet_of(tumbler, 7)
    names = {e.text for e in found.entries if e.at in [AtSlot(i, "rail") for i in range(17)]}
    assert {"CALL_HEAT 15", "HORN 16", "TB3 / 24vac-A"} <= names
    assert {"15", "16"} <= {e.text for e in found.entries if e.layer == "numbers"}


def _without(slot_name: str, monkeypatch: pytest.MonkeyPatch) -> None:
    """Make `ferrule.symbols` return each symbol with no slots named *slot_name*."""

    def bare(draw: Callable[..., symbols.Symbol]) -> Callable[..., symbols.Symbol]:
        def drawn(*args: Any, **kw: Any) -> symbols.Symbol:
            sym = draw(*args, **kw)
            return replace(sym, slots=tuple(s for s in sym.slots if s.name != slot_name))

        return drawn

    monkeypatch.setattr(symbols, "symbol", bare(symbols.symbol))
    monkeypatch.setattr(symbols, "spread", bare(symbols.spread))


def test_a_symbol_with_no_slot_for_a_tag_prints_none(tumbler, monkeypatch) -> None:
    # A symbol may leave out its tag by design. Its pages still place.
    _without("tag", monkeypatch)
    for page in pages(tumbler, LEVEL, STYLE):
        tags = [e for e in page.entries if isinstance(e.at, AtSlot) and e.at.name == "tag"]
        assert tags == []
        assert [e for e in page.entries if e.layer == "pins"]


def test_a_symbol_with_no_slot_for_a_pin_name_that_its_glyph_prints_raises(
    tumbler, monkeypatch
) -> None:
    # A missing pin slot is a mismatch between the symbol and its glyph, not a choice.
    _without("pin", monkeypatch)
    with pytest.raises(LookupError, match="has no such slot"):
        pages(tumbler, LEVEL, STYLE)


def test_each_kind_of_name_states_its_mark_and_where_its_references_stand() -> None:
    assert set(NAME_MARKS) == NAME_KINDS
    # Each end of a page cut keeps its references beside its name, as an arrow does.
    assert {kind for kind, mark in NAME_MARKS.items() if mark.beside} == CUT_KINDS | {"arrow"}
    # An arrow prints the number of its line after its words, as "CALL_HEAT 15".
    assert {kind for kind, mark in NAME_MARKS.items() if mark.numbered} == {"arrow"}
    sides: frozenset[symbols.Side] = frozenset({"left"})
    for kind, mark in NAME_MARKS.items():
        glyph = Glyph(kind, None, 0, 0, 1, "N1")
        drawn = name_mark(glyph, sides, ((0.0, 0.0),), STYLE)
        assert drawn == symbols.name_mark(sides, ((0.0, 0.0),), mark.mark, STYLE, mark.beside)
        refs = drawn.slot("refs")
        assert refs is not None and refs.beside == mark.beside, kind


# ── Stub slots ────────────────────────────────────────────────────────

TWO_EARTHS = """\
from ferrule import *
from ferrule.hardware.generic import *

L1, L2, L3 = Rail.supply("L1", "L2", "L3")
PE = Rail.earth("PE")
TE = Rail.earth("TE")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    MTR1 = Motor("MTR1").pin(Earth, TE)
with Sheet("S"):
    with power(L1, L2, L3):
        with wire(CB1): load(MTR1)
"""


# Where the earth stub of a motor prints its pin's name and its rail's name, from the end of
# the stub, in the default style: (x, y, anchor).
STUB_TEXTS = {("PE", "pin"): (-3.0, -7.4, "end"), ("TE", "rail"): (8.4, 4.1333, "start")}


def test_the_slots_of_a_stub_print_the_pin_and_the_rail_beside_its_end(tmp_path) -> None:
    built = build_text(tmp_path, TWO_EARTHS, "panel.py")[1]
    (found,) = pages(built, LEVEL)
    index = next(i for i, g in enumerate(found.grid.glyphs) if g.text == "MTR1")
    pin = found.glyphs[index].pin("earth", 0)
    assert pin is not None
    end = (pin.x, pin.y + STYLE.earth_stub)
    grid_path: dict[tuple[str, str], tuple[float, float, str]] = {
        (t.text, t.role): (t.x - end[0], t.y - end[1], t.anchor)
        for put in found.puts
        if getattr(found.entries[put.entry].at, "glyph", None) == index
        for t in put.texts
        if t.text in ("PE", "TE")
    }
    assert set(grid_path) == set(STUB_TEXTS)
    for key, (x, y, anchor) in STUB_TEXTS.items():
        assert grid_path[key] == (pytest.approx(x, abs=1e-3), pytest.approx(y, abs=1e-3), anchor), (
            key
        )
    # The stub draws a line down to that end.
    (stub,) = (put for put in found.puts if found.entries[put.entry].at == AtPort(index, "earth"))
    assert any(isinstance(s, Line) and (s.x2, s.y2) == pytest.approx(end) for s in stub.shapes)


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
        AtComment(-1),
    ],
    ids=str,
)
def test_an_item_on_an_anchor_that_the_page_lacks_raises(at) -> None:
    held = one_cell("part", "EW", "part", "contact")
    layer = "stubs" if isinstance(at, AtPort) else "labels"
    with pytest.raises(LookupError):
        place(held, (Entry(layer, at, "K1"),), STYLE)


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
def test_an_item_at_a_slot_a_room_or_an_end_gets_a_place(flow: Flow) -> None:
    held = one_cell("part", "EW", "part", "contact")
    items = (
        Entry("references", AtSlot(0, "refs"), "3.2", mark="nc"),
        Entry("labels", AtRoom(1), "a note under the row"),
        Entry("labels", AtRoom(1), "a second note"),
        Entry("comments", AtComment(1), "2.4"),
        Entry("comments", AtComment(1), "3.6"),
    )
    found = place(held, items, directed(STYLE, flow))
    reference, note, note2, end, end2 = found.puts
    assert reference.shapes and reference.texts[0].text == "3.2"
    # The notes stand past the line of their track and inside the track, and the comments stand
    # past the last column.
    row, last = found.tracks[1], found.columns[-1]
    for put in (note, note2):
        _, _, top, bottom = flow.spans(fonts.box(put.texts[0], STYLE))
        assert row.at < top and bottom <= row.end, put
    for put in (end, end2):
        start, _, _, _ = flow.spans(fonts.box(put.texts[0], STYLE))
        assert start >= last.end, put
    # The entries of one anchor stand one under the other.
    for first, second in ((note, note2), (end, end2)):
        assert first.texts[0].y < second.texts[0].y
    assert overlaps(found) == []
    bare = place(held, (), directed(STYLE, flow))
    assert found.tracks[1].after > bare.tracks[1].after


@WAYS
def test_at_returns_the_place_of_each_kind_of_anchor(tumbler, flow: Flow) -> None:
    found = sheet_of(tumbler, 2, flow)
    index = next(i for i, g in enumerate(found.grid.glyphs) if g.text == "MTR1")
    sym = found.glyphs[index]
    tag = sym.slot("tag")
    earth = sym.pin("earth", 0)
    assert tag is not None and earth is not None and sym.earth is not None
    assert found.at(AtSlot(index, "tag")) == (tag.x, tag.y)
    assert found.at(AtPort(index, "earth")) == (earth.x, earth.y)
    # A motor with an earth stub has its description where the stub puts it.
    described = sym.earth.description
    assert described is not None
    assert found.at(AtSlot(index, "description")) == (described.x, described.y)
    glyph = found.grid.glyphs[index]
    assert found.at(AtCell(glyph.track, glyph.column)) == found.middle(glyph.track, glyph.column)
    end = found.xy(found.columns[-1].end, found.tracks[glyph.track].at)
    assert found.at(AtList(index)) == end
    with pytest.raises(LookupError):
        found.at(AtComment(glyph.track))
    assert flow.across(*found.at(AtRoom(0))) >= found.tracks[0].end
    with pytest.raises(LookupError):
        found.at(AtSlot(index, "strip"))
    with pytest.raises(LookupError):
        found.at(AtLead(index, 7))


def test_the_group_of_a_layer_entry_names_its_glyph_and_its_device(tumbler) -> None:
    found = sheet_of(tumbler, 9)
    groups = [g for g in nested(draw(found, tumbler).items) if g.classes[0] == "layer"]
    held = [dict(g.data) for g in groups]
    assert all(("glyph" in data) != ("location" in data) for data in held)
    assert {"LS3", "R4", "SV1", "TB4"} <= {data.get("device") for data in held}


# ── Stubs ─────────────────────────────────────────────────────────────


def test_a_glyph_lists_the_stubs_that_its_symbol_has_a_pin_for(tumbler) -> None:
    seen = set()
    for found in pages(tumbler, LEVEL):
        for glyph, sym in zip(found.grid.glyphs, found.glyphs, strict=True):
            has = {n for n, stub in (("earth", sym.earth), ("return", sym.ret)) if stub}
            strip = glyph.kind in NAME_KINDS or glyph.symbol == "terminal"
            assert glyph.stubs == (frozenset() if strip else has), glyph
            seen |= glyph.stubs
        for stub in found.grid.stubs:
            assert stub.name in found.grid.glyphs[stub.glyph].stubs
    assert "earth" in seen


def test_a_stub_hangs_only_under_a_symbol_that_has_a_pin_for_it(tumbler) -> None:
    burner = sheet_of(tumbler, 9)
    assert burner.grid.stubs == ()
    assert not [item for item in burner.entries if item.layer == "stubs"]
    two = sheet_of(tumbler, 2)
    assert sorted(two.grid.glyphs[s.glyph].text for s in two.grid.stubs) == ["MTR1", "MTR2"]
    for stub in two.grid.stubs:
        assert two.grid.glyphs[stub.glyph].symbol == "motor_3ph"


@pytest.mark.parametrize("name", [pytest.param("tumbler"), pytest.param("pump"), *SAMPLED_SHAPES])
def test_the_check_agrees_with_the_stubs_that_the_symbols_carry(name: str) -> None:
    if name in SHAPES:
        built = ferrule.build(shapes._record(SHAPES[name]))
    else:
        built = ferrule.build(ferrule.record({"tumbler": TUMBLER, "pump": PUMP}[name]))
    for sheet in ladders(built):
        found = placed(built, sheet, STYLE).grid
        assert unexpected([found], built, sheet) == []
        assert flaws(found, built, sheet) == []


def test_the_check_misses_a_stub_that_a_symbol_carries(tumbler) -> None:
    sheet = next(s for s in tumbler.sheets if s.number == 2)
    found = sheet_of(tumbler, 2).grid
    assert check(replace(found, stubs=found.stubs[1:]), tumbler, sheet)


@WAYS
def test_an_earth_stub_draws_its_mark_and_prints_the_name_of_its_pin(tumbler, flow: Flow) -> None:
    found = sheet_of(tumbler, 2, flow)
    stubs = [put for put in found.puts if found.entries[put.entry].layer == "stubs"]
    assert len(stubs) == 2
    assert all(len(put.shapes) > 2 for put in stubs)
    assert sum(1 for put in found.puts for t in put.texts if t.text == "E") == 2


def test_two_stubs_under_one_symbol_are_a_problem() -> None:
    held = one_cell("part", "EW", "end", "motor")
    items = (Entry("stubs", AtPort(0, "earth"), stub=0), Entry("stubs", AtPort(0, "earth"), stub=1))
    assert [p.kind for p in place(held, items, STYLE).problems] == ["crowded"]


def test_the_layers_of_a_sheet_hold_each_number_of_a_lead(tumbler) -> None:
    found = sheet_of(tumbler, 9)
    numbers = {item.text for item in found.entries if item.layer == "numbers"}
    assert {"15", "24", "25", "26", "27", "8"} <= numbers
    assert layers(found.grid, tumbler, STYLE) == found.entries
