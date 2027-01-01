"""The eight principles of the look, one test each, over each preset (docs/symbols.md).

Each test measures what the preset draws: its sizes, its symbols and the
pages of Tumbler and the pump. `ferrule.principles.broken()` measures the
same sizes for the warnings of the grid, and the tests at the end check
that it finds a principle that a style breaks.
"""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import fields, replace
from functools import cache
from itertools import accumulate, combinations
from typing import Any, cast

import page_checks
import pytest
import test_shapes as shapes
from anchored import astray
from crossed import cross, usual
from test_cable_drawing import DRAWINGS as CABLES
from test_cable_drawing import PLUGS
from test_grid import PUMP, TUMBLER
from test_paper import on
from ways import STYLES, WAYS

import ferrule
from ferrule import figures, fonts, principles, symbols
from ferrule.built import BuiltProject
from ferrule.grid.layers import AtPort, AtSlot
from ferrule.grid.nets import check_pages
from ferrule.grid.overlaps import overlaps
from ferrule.grid.page import Package, draw, package
from ferrule.grid.placed import Placed
from ferrule.scene import Box, Circle, Font, Group, Item, Line, Polyline, Rect, Scene, Shape, Text
from ferrule.strokes import fitted
from ferrule.style import (
    LOOK_SIZES,
    PRESETS,
    STYLE,
    Look,
    Pen,
    Size,
    Style,
    SymbolSizes,
    TextLevel,
    TextLevels,
    Type,
    looked,
    module,
    pen,
)
from ferrule.svg import svg

PRESET_NAMES = tuple(PRESETS)

# The roles of the texts on the drawing. The title band is not the drawing.
DRAWING = principles.DRAWING


@cache
def built(example: str) -> BuiltProject:
    return ferrule.build(ferrule.record(TUMBLER if example == "tumbler" else PUMP))


@cache
def pages(example: str, name: str) -> Package:
    """Return the pages of *example* in the style *name* of `WAYS`, in the direction of the style."""
    return package(built(example), WAYS[name])


def gap_of(style: Style) -> float:
    """Return the line gap of the look of *style*, in points."""
    assert style.look is not None
    return style.look.line_gap * style.pitch.unit


def table(style: Style) -> Sequence[str]:
    return sorted(symbols.SYMBOLS[style.symbol_set])


# ── The presets ───────────────────────────────────────────────────────


def test_each_preset_has_the_look_and_the_default_style_is_the_us_preset() -> None:
    for preset in PRESETS.values():
        assert preset.look == Look()
        assert looked(preset) == preset
    assert [p.symbol_set for p in PRESETS.values()] == ["ansi", "iec"]
    assert STYLE == PRESETS["us"]
    assert Style().look is None


def test_the_look_gives_each_length_of_a_symbol_a_count_of_one_measure() -> None:
    lengths = {f.name for f in fields(SymbolSizes) if f.type == "float"}
    assert set(LOOK_SIZES) == lengths
    # `looked()` sets each length to its count, and to nothing else.
    look = Look()
    per = {
        "M": module(look),
        "U": 1.0,
        "P": pen(look),
        "O": look.open_mark * pen(look),
        "F": look.filled_mark * pen(look),
    }
    for style in PRESETS.values():
        for name, (count, measure) in LOOK_SIZES.items():
            assert getattr(style.symbols, name) == pytest.approx(count * per[measure]), name


def test_a_style_with_no_look_ends_and_joins_every_line_round() -> None:
    text = svg(Scene(10, 10, ()), Style())
    assert 'stroke-linecap="round"' in text and 'stroke-linejoin="round"' in text
    assert "stroke-linecap:" not in text


@pytest.mark.parametrize("name", PRESET_NAMES)
def test_with_the_look_a_wire_ends_square_and_every_other_line_butt(name: str) -> None:
    """A square end fills the outside of a corner and the joint of a wire and a hop."""
    style = PRESETS[name]
    text = svg(Scene(10, 10, ()), style)
    assert 'stroke-linecap="butt"' in text and 'stroke-linejoin="miter"' in text
    rules = [line for line in text.splitlines() if "stroke-linecap:" in line]
    assert rules == [f".line{{stroke-width:{style.pens.line.width:g};stroke-linecap:square}}"]
    dashed = replace(style, pens=replace(style.pens, line=replace(style.pens.line, dash=2)))
    assert "stroke-linecap:" not in svg(Scene(10, 10, ()), dashed)


# ── The table of weights ──────────────────────────────────────────────

SIZES: tuple[Size, ...] = ("small", "middle", "large", "title")

# Each row of the table of texts with another of the four sizes, and with its boldness turned over.
# The row "package" is left out, because only the cover prints it (`test_cover.py`).
ROWS: dict[str, tuple[Font, TextLevel]] = {
    f"{role} {level.size}{' bold' if level.bold else ''}": (role, level)
    for role, row in TextLevels().items()
    if role != "package"
    for level in (
        *(replace(row, size=size) for size in SIZES if size != row.size),
        replace(row, bold=not row.bold),
    )
}


# Long texts side by side. The columns, the stacks and the figures have little room to spare, so
# a part of the layout that measures a text in another size than the page prints shows a fault.
LONG_TEXTS = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Group, Load, Pin, Through

class Card(Device):
    drawn_as = "block"
    part = "CARD-WITH-A-LONG-PART-NUMBER"
    a = Through("V", "A")
    b = Through("V", "B")
    c = Through("W", "C")
    outs = Group("a", "b", common="V")
    more = Group("c", common="W")

class Meter(Device):
    drawn_as = "block"
    west = "A1 WESTSUPPLY1 WESTSUPPLY2"
    east = "A2 EASTSUPPLY1 EASTSUPPLY2"
    power = Load("A1", Return("A2"), default=True)
    w1, w2 = Pin("WESTSUPPLY1"), Pin("WESTSUPPLY2")
    e1, e2 = Pin("EASTSUPPLY1"), Pin("EASTSUPPLY2")

P, N = Rail.supply("CONTROLSUPPLY24VDC", "CONTROLSUPPLY0VDC")
with Location("Main"):
    K1 = Card("CONTROLLER101", "Northernmost entrance controller").pin(("V", "W"), P).spare("C")
    M1 = Meter("M1").pin(("WESTSUPPLY1", "EASTSUPPLY1"), P).pin(("WESTSUPPLY2", "EASTSUPPLY2"), N)
    LS1 = LimitSwitch("DOORSWITCH101", "Northernmost entrance closed")
    LS2 = LimitSwitch("DOORSWITCH102", "Southernmost entrance closed")
    LS3 = LimitSwitch("DOORSWITCH103", "Easternmost entrance closed")
    LS4 = LimitSwitch("DOORSWITCH104", "Westernmost entrance closed")
    R1 = ControlRelay("DOORRELAY101", "Northernmost entrances closed").spare("contact")
    R2 = ControlRelay("DOORRELAY102", "Southernmost entrances closed").spare("contact")
    R3 = ControlRelay("DOORRELAY103", "Easternmost entrances closed").spare("contact")
    R4 = ControlRelay("DOORRELAY104", "Westernmost entrances closed").spare("contact")
with Sheet("One"):
    with power(P, ret=N):
        with wire(LS1.no("WIRENUMBER101"), LS2.no("WIRENUMBER102"), LS3.no("WIRENUMBER103")): load(R1)
        with wire(LS4.no) as ENTRANCES: ...
        with wire(K1.a("WIRENUMBER104")): load(R2)
        load(M1)
with Sheet("Two"):
    with power(P, ret=N):
        with wire(K1.b("WIRENUMBER105")): load(R3)
    with power(ENTRANCES, ret=N): load(R4)
"""


# The outer leads of a motor slant from their lines to its circle. So the room beside the name of
# the middle pin depends on the gap between the lines, and on the text that sets the gap.
MOTOR = """\
from ferrule import *
from ferrule.hardware.generic import *
L1, L2, L3 = Rail.supply("L1", "L2", "L3")
with Location("Main"):
    CB1 = Breaker("CB1", poles=3)
    MTR1 = Motor("MTR1")
with Sheet("One"):
    with power(L1, L2, L3):
        with wire(CB1): load(MTR1)
"""


# The note under the figure of sheet "Zero" lists a reference to each of seven sheets. The note is
# the widest part of that figure, so its references need all the room that the figure gives them.
MANY_REFERENCES = """\
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Group, Through

class Card(Device):
    drawn_as = "block"
    west = "V A W C1 C2 C3 C4 C5 C6 C7"
    a = Through("V", "A")
    c1, c2, c3, c4, c5, c6, c7 = (Through("W", f"C{n}") for n in range(1, 8))
    more = Group("c1", "c2", "c3", "c4", "c5", "c6", "c7", common="W")

P, N = Rail.supply("P", "N")
with Location("Main"):
    K1 = Card("K1").pin(("V", "W"), P)
    R = [ControlRelay(f"R{n}").spare("contact") for n in range(8)]
with Sheet("Zero"):
    with power(P, ret=N):
        with wire(K1.a): load(R[0])
""" + "".join(
    f"""\
with Sheet("Sheet {n}"):
    with power(P, ret=N):
        with wire(K1.c{n}): load(R[{n}])
"""
    for n in range(1, 8)
)


@cache
def drawn_with_rows() -> dict[str, BuiltProject]:
    """Return the builds of drawings that print every kind of text between them, by name."""
    texts = {
        "cable": CABLES["two of four cores, and two spares"],
        "ziplink": PLUGS,
        "long texts": LONG_TEXTS,
        "many references": MANY_REFERENCES,
        "motor": MOTOR,
    }
    composed = {name: ferrule.build(shapes._record(text)) for name, text in texts.items()}
    return {"tumbler": built("tumbler"), "pump": built("pump"), **composed}


@cache
def faults(style: Style) -> tuple[dict[str, list[str]], set[Font]]:
    """Return the faults of each drawing of `drawn_with_rows()` in *style*, and the role of each text that they print."""
    found: dict[str, list[str]] = {}
    roles: set[Font] = set()
    for name, each in drawn_with_rows().items():
        drawn = package(each, style)
        found[name] = [
            *page_checks.package_faults(each, drawn, style),
            *(f.problem for f in drawn.findings if f.code == "look-principle"),
            *(warned(f.problem) for f in drawn.findings if f.code == "page-crowded"),
        ]
        for page in drawn.pages:
            items = draw(each, page).items
            found[name] += [*stood_on(page.placed), *close_lines(page.placed, style)]
            found[name] += figure_texts(items, style)
            roles |= {s.role for _, s in leaves(items) if isinstance(s, Text)}
    return found, roles


def warned(problem: str) -> str:
    """Return the words of the `page-crowded` warning *problem* that name the texts."""
    return f"page-crowded: {problem.partition(', ')[2].partition(':')[0]}"


def stood_on(placed: Placed) -> list[str]:
    """Return what each text of *placed* stands on, with the places where no room can grow."""
    return [
        f'"{o.text.text}" stands on '
        + (f'"{o.over.text}"' if o.over else "a line" if o.wire else "a symbol")
        for o in overlaps(placed)
    ]


def close_lines(placed: Placed, style: Style) -> list[str]:
    """Return each two lines of text of one entry of *placed* that stand closer than a line of text and the text gap."""
    return [
        f"{a.text} close to {b.text}"
        for put in placed.puts
        for a, b in combinations(put.texts, 2)
        if a.role == b.role
        and a.x == b.x
        and abs(a.y - b.y) < style.types[a.role].size + style.text_gap - 1e-6
    ]


def figure_texts(items: Sequence[Item], style: Style) -> list[str]:
    """Return each text of a figure in *items* that stands on another, or outside the room of the figure."""
    found: list[str] = []
    for item in items:
        if not isinstance(item, Group):
            continue
        if item.classes[0] != "figure":
            found += figure_texts(item.items, style)
            continue
        assert item.box is not None
        room = item.box
        texts = [(s.text, fonts.box(s, style)) for _, s in leaves([item]) if isinstance(s, Text)]
        for text, box in texts:
            wide = room.x - 1e-6 <= box.x and box.x + box.w <= room.x + room.w + 1e-6
            high = room.y - 1e-6 <= box.y and box.y + box.h <= room.y + room.h + 1e-6
            if not (wide and high):
                found.append(f"{text} outside its figure")
        for (one, a), (two, b) in combinations(texts, 2):
            across = min(a.x + a.w, b.x + b.w) - max(a.x, b.x)
            down = min(a.y + a.h, b.y + b.h) - max(a.y, b.y)
            if across > 1e-6 and down > 1e-6:
                found.append(f"{one} on {two} in a figure")
    return found


@pytest.mark.parametrize(
    ("role", "level", "name"),
    cross([pytest.param(*row, id=key) for key, row in ROWS.items()], {n: n for n in STYLES}),
)
def test_one_row_of_the_table_changes_the_look_of_one_kind_of_text(
    role: Font,
    level: TextLevel,
    name: str,
) -> None:
    """Sam: "this centralizes the decision so we can tweak later".

    The pages draw with the changed row and have no fault that they lack
    without the change. The style still keeps every principle of the look.

    The test fails when the placement measures the room of the name of a
    pin or a rail, a wire number or a reference in the size of the unchanged
    row. It fails too when the placement measures the step between two
    lines of one text that way. It also fails when a figure measures its
    texts that way, or its references. The iec styles show the last one,
    because their references name a zone. It can't show these three faults:

    - A wrong width of a tag. A tag already has the largest size and is
      bold, so each change makes it narrower and leaves more room.
    - A wrong step from one text of a symbol to a text of another kind.
      The gap between the two takes up the difference of one size.
    - A wrong room for a description, a cable's tag or the name of a pin
      with its device. The columns have room to spare for it.
    """
    before = STYLES[name]
    known, _ = faults(before)
    table = replace(before.text, **{role: level})
    style = looked(replace(before, text=table))
    look = Look()
    size = (*look.texts, look.title)[SIZES.index(level.size)]
    assert style == replace(
        before,
        text=table,
        types=replace(before.types, **{role: Type(size, level.bold, level.along)}),
    )
    found, roles = faults(style)
    # The drawings print every kind of text but the name on the cover.
    assert roles == {role for role, _ in TextLevels().items()} - {"package"}
    added = {
        each: dict(new)
        for each, faults_of in found.items()
        if (new := Counter(faults_of) - Counter(known[each]))
    }
    if level.size == "title":
        # A fourth text size in the drawing breaks principles 3 and 6, and each page says so.
        added = {
            each: rest
            for each, new in added.items()
            if (rest := [words for words in new if "breaks principle" not in words])
        }
    assert added == {}


@pytest.mark.parametrize("name", STYLES)
@pytest.mark.parametrize("row", [key for key, (_, level) in ROWS.items() if level.size != "title"])
def test_no_row_of_the_table_with_a_size_of_the_drawing_breaks_a_principle(
    row: str, name: str
) -> None:
    """A symbol that grows with a text, such as the loop of a cable, still fits its line (#656).

    The test above asks the same of whole pages, and the usual run takes only a sample of its cases.
    """
    role, level = ROWS[row]
    before = STYLES[name]
    style = looked(replace(before, text=replace(before.text, **{role: level})))
    assert principles.broken(style) == []


@pytest.mark.parametrize("name", STYLES)
@pytest.mark.parametrize("size", [9, 9.5, 10, 11])
def test_every_text_has_room_when_the_look_has_larger_texts(size: float, name: str) -> None:
    """`Look.texts` can hold any size, and no page that draws at that size has a text with no room."""
    style = STYLES[name]
    assert style.look is not None
    large = looked(style, replace(style.look, texts=(size, size, size)))
    for each in ("motor", "cable", "pump"):
        drawn = package(drawn_with_rows()[each], large)
        assert [f.problem for f in drawn.findings if f.code == "page-crowded"] == [], each
        assert page_checks.room_faults(drawn_with_rows()[each], drawn) == [], each


def test_the_page_names_a_text_of_a_row_that_stands_on_a_text_of_a_figure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A row that is too wide for its page can run into the figure beside it, and the page says so.

    `page_checks.unsaid()` finds such a place when the search of the build
    finds none.
    """
    style = STYLES["us"]
    assert style.look is not None
    small = on(looked(style, replace(style.look, texts=(6, 6, 6))), "letter", "landscape")
    long = ferrule.build(
        shapes._record(LONG_TEXTS.replace('Sheet("Two"', 'Sheet("Two", show=[K1]'))
    )
    drawn = package(long, small)
    said = [f.problem for f in drawn.findings if f.code == "page-crowded"]
    assert said == ['on page 3, in the figure of CONTROLLER101, "(3.1-08)" stands on "(3-08)"']
    assert page_checks.room_faults(long, drawn) == []
    monkeypatch.setattr(figures, "crowded", lambda *found: [])
    assert page_checks.room_faults(long, package(long, small)) == [
        "'(3.1-08)' stands on '(3-08)' on page 3, and no finding names them"
    ]


def test_page_check_distinguishes_blank_descent_from_real_text_collisions(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A font's empty descent is not ink, but the required clear gap still counts."""
    role, level = ROWS["number large"]
    style = STYLES["iec"]
    style = looked(replace(style, text=replace(style.text, **{role: level})))
    motor = drawn_with_rows()["motor"]
    pages = package(motor, style)
    page = pages.pages[0]
    # The disputed pair is an upright wire number beside a level pin number.
    number = Text(60, 60, "L1", "number", "middle", -90)
    pin = Text(0, 0, "3", "pin")
    first, other = fonts.ink(number, style), fonts.ink(pin, style)

    for gap in (1.32 * style.clear_gap, 0.5 * style.clear_gap, -0.5 * style.clear_gap):
        placed = replace(pin, x=first.x + first.w + gap - other.x, y=first.y - other.y)
        scene = Scene(100, 100, (number, placed))
        monkeypatch.setattr(page_checks, "draw", lambda *_, scene=scene: scene)
        # All three pairs overlap their full font boxes, including the separated pair.
        assert fonts.box(number, style).meets(fonts.box(placed, style))
        assert fonts.ink(number, style).meets(fonts.ink(placed, style)) == (gap < 0)
        found = page_checks.unsaid(motor, page, pages)
        assert bool(found) == (gap < style.clear_gap), (gap, found)


# ── Principle 1: one module on a ladder ───────────────────────────────


@pytest.mark.parametrize("name", STYLES)
def test_principle_1_a_contact_gap_a_plate_a_coil_and_the_line_gap_are_1_2_3_and_4_modules(
    name: str,
) -> None:
    style = STYLES[name]
    m = module(style.look) * style.pitch.unit if style.look else 0
    k = style.sizes
    assert math.isclose(gap_of(style), 4 * m)
    assert math.isclose(2 * k.plate_half_gap, m)
    assert math.isclose(2 * k.plate_half_height, 2 * m)
    coil = symbols.symbol("coil", 1, False, style)
    rings = [s for s in coil.shapes if isinstance(s, Circle)]
    boxes = [s for s in coil.shapes if isinstance(s, Rect)]
    # An ANSI coil is a ring 3 modules across, and an IEC coil a box as long across the line.
    assert [r.r * 2 for r in rings] == pytest.approx([3 * m]) or [
        style.circuits.across(b.w, b.h) for b in boxes
    ] == pytest.approx([3 * m])


# ── Principle 2: a symbol leaves a quarter of its line gap empty ──────


def _forms(style: Style) -> Iterator[tuple[str, bool]]:
    for name in table(style):
        for nc in (False, True) if symbols.entry(name, style.symbol_set).nc else (False,):
            yield name, nc


@pytest.mark.parametrize("name", STYLES)
def test_principle_2_no_symbol_on_one_line_is_taller_than_0_85_of_the_line_gap(name: str) -> None:
    """A motor is the one exception: it reaches across the three lines of its phases.

    A symbol is as tall as it is long across its line, which is its width on an upright page.
    """
    style = STYLES[name]
    for symbol, nc in _forms(style):
        box = symbols.symbol(symbol, 1, nc, style).box
        high = style.circuits.across(box.w, box.h)
        if symbol in {"motor", "motor_1ph", "motor_3ph"}:
            assert style.look is not None
            assert math.isclose(high, 6 * module(style.look) * style.pitch.unit)
        else:
            assert high <= 0.85 * gap_of(style) + 1e-9, (symbol, nc, high)


# ── Principle 3: one stroke ───────────────────────────────────────────


@pytest.mark.parametrize("name", PRESET_NAMES)
def test_principle_3_the_pen_is_a_thirtieth_of_the_line_gap_and_a_letter_is_one_pen(
    name: str,
) -> None:
    style = PRESETS[name]
    width = style.pens.line.width
    assert 0.03 <= width / gap_of(style) <= 0.04
    for role in DRAWING:
        letter = fonts.stem(role, style)
        assert letter is not None
        if style.types[role].bold:
            continue
        assert 0.75 <= letter / width <= 1.1, role


# ── Principle 4: a connected line keeps one pen ───────────────────────


@pytest.mark.parametrize("name", STYLES)
def test_principle_4_every_wire_and_symbol_line_takes_one_pen_and_only_a_device_tag_is_bold(
    name: str,
) -> None:
    style = STYLES[name]
    pens = style.pens
    assert pens.symbol == pens.line
    # Only the outer frame of the border draws heavier than the pen of a wire.
    assert [role for role, each in pens.items() if each.width > pens.line.width] == ["outline"]
    # A mark around a line or across it draws in two thirds of that pen.
    assert pens.detail.width == pens.link.width == pytest.approx(2 / 3 * pens.line.width)
    assert (pens.detail.dash, pens.link.dash is None) == (None, False)
    assert [role for role in DRAWING if style.types[role].bold] == ["tag"]
    text = svg(Scene(10, 10, ()), style)
    # The title of the title band is bold too, and the title band is not the drawing.
    assert [line for line in text.splitlines() if "font-weight" in line] == [
        "text.tag{font-size:8px;font-weight:bold}",
        "text.title{font-size:10px;font-weight:bold}",
    ]
    # On the pages of Tumbler, every line but those of the border draws in one pen or less.
    found = built("tumbler")
    for page in pages("tumbler", name).pages:
        for kind, shape in leaves(draw(found, page).items):
            if kind != "border" and not isinstance(shape, Text):
                assert pens[shape.role].width <= pens.line.width, (kind, shape)


# The drawings that the generator and the reviews made, and the drawings of cables and plugs.
COMPOSED: list[Any] = [
    *(case for case in cast(list[Any], shapes._cases()) if usual(case)),
    *(pytest.param(text, id=name) for name, text in {**CABLES, "a ZIPLink": PLUGS}.items()),
]


@pytest.mark.parametrize(
    ("text", "name"),
    cross(COMPOSED, {n: n for n in STYLES}),
)
def test_principle_4_a_connected_line_never_changes_its_pen(text: str, name: str) -> None:
    """Sam: "we never make step changes on Connected lines, that makes things look cheap"."""
    found = ferrule.build(shapes._record(text))
    style = STYLES[name]
    assert page_checks.weight_faults(found, package(found, style), style) == []


@pytest.mark.parametrize("name", WAYS)
def test_principle_4_a_connected_line_of_the_examples_never_changes_its_pen(name: str) -> None:
    for example in ("tumbler", "pump"):
        drawn = pages(example, name)
        assert page_checks.weight_faults(built(example), drawn, WAYS[name]) == []


@pytest.mark.parametrize("what", ["a symbol", "the cores of a cable", "the spares", "a wire"])
def test_the_check_of_connected_lines_finds_a_line_that_changes_its_pen(what: str) -> None:
    style = PRESETS["us"]
    found = ferrule.build(shapes._record(CABLES["two of four cores, and two spares"]))
    drawn = package(found, style)
    assert page_checks.weight_faults(found, drawn, style) == []
    if what == "a wire":
        # Every line of a symbol keeps its pen, and the wires take a finer one.
        style = replace(style, pens=replace(style.pens, line=style.pens.detail))
        assert page_checks.weight_faults(found, drawn, style)
        return
    (page,) = drawn.pages
    put = page.placed
    changed = []
    for glyph, sym in zip(put.grid.glyphs, put.glyphs, strict=True):
        spare = {pin.y for pin in sym.pins if pin.name == "spare"}

        def thinner(shape: Shape, spare: set[float] = spare, cable: bool = glyph.device == "W1"):
            level = isinstance(shape, Line) and shape.y1 == shape.y2
            hit = {
                "a symbol": not cable,
                "the cores of a cable": cable and level and shape.y1 not in spare,
                "the spares": cable and level and shape.y1 in spare,
            }[what]
            return replace(shape, role="detail") if hit and not isinstance(shape, Text) else shape

        changed.append(replace(sym, shapes=tuple(thinner(shape) for shape in sym.shapes)))
    drawn = replace(drawn, pages=(replace(page, placed=replace(put, glyphs=tuple(changed))),))
    assert page_checks.weight_faults(found, drawn, style)


def leaves(items: Sequence[Item]) -> Iterator[tuple[str, Shape]]:
    """Yield each shape of *items* with the first class of the group that holds it."""
    for item in items:
        if isinstance(item, Group):
            for kind, shape in leaves(item.items):
                yield kind or item.classes[0], shape
        elif isinstance(item, Scene):
            yield from leaves(item.items)
        else:
            yield "", item


def test_the_check_of_connected_lines_finds_a_wire_that_draws_dashed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def dashed(item: Item) -> Item:
        if isinstance(item, Group):
            return replace(item, items=tuple(dashed(each) for each in item.items))
        return item if isinstance(item, Text) or item.role != "line" else replace(item, role="link")

    def drawn(*args: Any) -> Scene:
        scene = draw(*args)
        return replace(scene, items=tuple(dashed(item) for item in scene.items))

    found = pages("tumbler", "us")
    assert page_checks.weight_faults(built("tumbler"), found) == []
    monkeypatch.setattr(page_checks, "draw", drawn)
    assert any(
        "draws dashed" in text for text in page_checks.weight_faults(built("tumbler"), found)
    )


# ── Principle 5: a filled mark is four pens across, an open mark five ──


def along(line: Line, style: Style) -> bool:
    """Return whether *line* runs the way of the lines of the pages of *style*."""
    return style.circuits.across(line.x2 - line.x1, line.y2 - line.y1) == 0


def slashes(sym: symbols.Symbol, style: Style) -> list[Line]:
    """Return each line of *sym* that does not run along the page's lines: the slash of a terminal."""
    return [s for s in sym.shapes if isinstance(s, Line) and not along(s, style)]


@pytest.mark.parametrize("name", PRESET_NAMES)
def test_principle_5_a_filled_mark_is_four_pens_across_and_an_open_mark_five(
    name: str,
) -> None:
    style = PRESETS[name]
    assert style.look is not None
    p = pen(style.look) * style.pitch.unit
    for size in (2 * style.dot, 2 * style.sizes.junction_radius):
        assert size / p == pytest.approx(4), size / p
    for size in (2 * style.sizes.post_radius, 2 * style.sizes.terminal_radius):
        assert size / p == pytest.approx(5), size / p


@pytest.mark.parametrize("name", STYLES)
def test_principle_5_a_terminal_with_the_look_is_an_open_circle_with_no_slash(name: str) -> None:
    """A style with no look keeps the slash of an ANSI terminal."""
    style = STYLES[name]
    terminal = symbols.symbol("terminal", 1, False, style)
    assert slashes(terminal, style) == []
    assert [type(s) for s in terminal.shapes if not isinstance(s, Line)] == [Circle]
    assert slashes(symbols.symbol("terminal", 1, False, Style()), Style())


# ── Principle 6: at most three text sizes, close together ────────────


@pytest.mark.parametrize("name", PRESET_NAMES)
def test_principle_6_the_drawing_has_three_text_sizes_and_the_largest_is_at_most_1_4_times_the_smallest(
    name: str,
) -> None:
    style = PRESETS[name]
    sizes = {style.types[role].size for role in DRAWING}
    assert len(sizes) <= 3
    assert max(sizes) <= 1.4 * min(sizes)


# ── Principle 7: a text belongs to one symbol ─────────────────────────


def gap(a: Box, b: Box) -> float:
    """Return the distance between two boxes, 0 when they overlap."""
    dx = max(b.x - (a.x + a.w), a.x - (b.x + b.w), 0)
    dy = max(b.y - (a.y + a.h), a.y - (b.y + b.h), 0)
    return math.hypot(dx, dy)


@pytest.mark.parametrize("name", STYLES)
def test_principle_7_the_tag_and_each_pin_name_of_a_symbol_stand_at_most_half_their_size_off_its_ink(
    name: str,
) -> None:
    style = STYLES[name]
    for symbol, nc in _forms(style):
        sym = symbols.symbol(symbol, 1, nc, style)
        # A terminal prints its marking in the slot "strip", and has no slot for a tag.
        for slot in sym.slots:
            if slot.name not in ("tag", "port", "strip", "pin", "position"):
                continue
            role = "tag" if slot.name == "strip" else slot.font
            text = Text(slot.x, slot.y, "X1", role, slot.anchor)
            size = style.types[role].size
            # A pin name belongs to its pin, which can stand off the ink, as on a thermocouple.
            near = [sym.box]
            if slot.name == "tag":
                # The tag of a selector switch stands over the words by its lever.
                words = [s for s in sym.slots if s.name == "position"]
                near += [fonts.box(Text(s.x, s.y, "H", s.font, s.anchor), style) for s in words]
            at = sym.pin(slot.pin, slot.line) if slot.pin else None
            if at is not None:
                near.append(Box(at.x, at.y, 0, 0))
            own = min(gap(fonts.box(text, style), box) for box in near)
            assert own <= size / 2 + 1e-9, (symbol, slot)


def around(boxes: Sequence[Box]) -> Box:
    """Return the box around *boxes*."""
    x, y = min(b.x for b in boxes), min(b.y for b in boxes)
    return Box(x, y, max(b.x + b.w for b in boxes) - x, max(b.y + b.h for b in boxes) - y)


def strays(name: str, slots: frozenset[str]) -> list[str]:
    """Return each text in a slot of *slots* that principle 7 finds out of place on a page.

    The pages are the grid pages of Tumbler and the pump, in the style
    *name* of `STYLES` and in its direction. A text is out of place when
    it stands more than half its size from its own symbol and from the
    other texts of that symbol. A description and a reference stand under
    the names of the pins (Sam, 2026-12-24), so for them the symbol and the
    names of its pins are one box. The name of a return and the names of the
    pins that a stub draws belong to the stub, so they can stand by it.
    It is out of place too when another symbol, or a text of another symbol,
    stands less than twice that distance from it. A wire number is left out.
    It belongs to its wire, and principle 8 tests it.
    """
    return [
        each
        for example in ("tumbler", "pump")
        for each in strays_of(example, pages(example, name), name, slots)
    ]


def strays_of(example: str, drawn: Package, name: str, slots: frozenset[str]) -> list[str]:
    """Return each text out of place on the pages of *drawn*, as `strays()` does."""
    style = STYLES[name]
    found = []
    for page in drawn.pages:
        put = page.placed
        # A wire number hangs on its symbol's lead, as an `AtLead`, and is not in here.
        owned = [
            (fonts.box(t, style), at, t)
            for p in put.puts
            if isinstance(at := put.entries[p.entry].at, AtSlot | AtPort)
            for t in p.texts
        ]
        ink = [(i, sym.box) for i, sym in enumerate(put.glyphs)]
        ink += [
            (at.glyph, symbols.ink(list(p.shapes), style))
            for p in put.puts
            if p.shapes and isinstance(at := put.entries[p.entry].at, AtPort)
        ]
        for box, at, text in owned:
            if not isinstance(at, AtSlot) or at.name not in slots:
                continue
            glyph = at.glyph
            mine = [gap(box, put.glyphs[glyph].box)]
            if at.name == "rail" or at.pin in ("earth", "return"):
                mine += [gap(box, b) for i, b in ink if i == glyph]
            mine += [gap(box, b) for b, a, t in owned if a.glyph == glyph and t is not text]
            if at.name in ("description", "refs"):
                pins = [
                    b
                    for b, a, _ in owned
                    if isinstance(a, AtSlot) and a.glyph == glyph and a.name == "pin"
                ]
                mine.append(gap(box, around([put.glyphs[glyph].box, *pins])))
            own = min(mine)
            others = [gap(box, b) for i, b in ink if i != glyph]
            others += [gap(box, b) for b, a, _ in owned if a.glyph != glyph]
            where = f"{example} page {page.label}: {text.role} {text.text!r}"
            if own > style.types[text.role].size / 2 + 1e-9:
                found.append(f"{where} stands {own:.1f} pt from its symbol")
            elif min(others, default=math.inf) < 2 * own - 1e-9:
                found.append(f"{where} stands nearer another symbol than twice {own:.1f} pt")
    return found


def between_pins(drawn: Package, style: Style) -> list[str]:
    """Return each description of a level page that doesn't stand under all pin names of its symbol."""
    found = []
    for page in drawn.pages:
        boxes: dict[tuple[int, str], list[Box]] = {}
        for put in page.placed.puts:
            at = page.placed.entries[put.entry].at
            if isinstance(at, AtSlot):
                for text in put.texts:
                    boxes.setdefault((at.glyph, at.name), []).append(fonts.box(text, style))
        for (glyph, name), own in boxes.items():
            pins = boxes.get((glyph, "pin"), [])
            if name == "description" and any(p.y + p.h > b.y + 1e-9 for p in pins for b in own):
                found.append(f"page {page.label}: {page.placed.grid.glyphs[glyph].text}")
    return found


BESIDE = frozenset({"refs", "description", "pin"})
STANDS_BY = frozenset({"tag", "port", "rail", "strip", "screw"})


KNOWN = pytest.mark.xfail(
    strict=True, reason="issue #626: a level IEC page prints a marking between two terminals"
)


@pytest.mark.parametrize(
    "name", [pytest.param(name, marks=KNOWN if name == "iec-level" else ()) for name in STYLES]
)
def test_principle_7_on_a_page_each_tag_rail_name_and_terminal_marking_stands_by_its_symbol(
    name: str,
) -> None:
    assert strays(name, STANDS_BY) == []


@pytest.mark.parametrize("name", WAYS)
def test_principle_7_on_a_page_each_reference_stands_by_the_glyph_that_prints_it(
    name: str,
) -> None:
    # A motor's references stand beside it and not under its earth mark. An arrow's references
    # stand beside its name, and any other name's references under it.
    found = [
        f"{example}: {each}"
        for example in ("tumbler", "pump")
        for page in pages(example, name).pages
        for each in astray(page.placed)
    ]
    assert found == []


@pytest.mark.parametrize("name", STYLES)
def test_principle_7_on_a_page_each_reference_description_and_pin_name_stands_by_its_symbol(
    name: str,
) -> None:
    assert strays(name, BESIDE) == []


SHORT_AND_LONG = """
from ferrule import *
from ferrule.hardware.generic import *
L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
P, N = Rail.supply("P", neutral="N", volts="120vac")
with Location("Main"):
    CB1 = Breaker("CB1", "Fan", poles=3)
    CB2 = Breaker("CB2", "Fan and heater supply", poles=3)
    M1 = Contactor("M1", "Fan starter", aux="NO")
    M2 = Contactor("M2", "Heat")
    MTR1, MTR2 = Motor("MTR1"), Motor("MTR2")
    LS1 = LimitSwitch("LS1", "Door")
    LS2 = LimitSwitch("LS2", "Door is closed and latched")
with Sheet("One"):
    with power(L1, L2, L3):
        with wire(CB1, M1): load(MTR1)
        with wire(CB2, M2): load(MTR2)
with Sheet("Two"):
    with power(P, ret=N):
        with wire(LS1.no): load(M1)
        with wire(M1, LS2.no): load(M2)
"""
"""Parts of one line and of three, each with a short description and a long one."""


@pytest.mark.parametrize("name", STYLES)
def test_principle_7_a_short_or_a_long_description_stands_by_its_symbol_and_on_no_pin_name(
    name: str,
) -> None:
    drawn = package(ferrule.build(shapes._record(SHORT_AND_LONG)), STYLES[name])
    assert strays_of("drawing", drawn, name, BESIDE) == []
    if name in ("us", "iec-level"):
        assert between_pins(drawn, STYLES[name]) == []
    assert [overlaps(page.placed) for page in drawn.pages] == [[] for _ in drawn.pages]


# ── Principle 8: a line breaks only at a device ───────────────────────


def crosses(box: Box, a: tuple[float, float], b: tuple[float, float]) -> bool:
    """Say whether the segment from *a* to *b* runs through the inside of *box*."""
    (x1, y1), (x2, y2) = a, b
    t0, t1 = 0.0, 1.0
    for p, q in (
        (-(x2 - x1), x1 - box.x),
        (x2 - x1, box.x + box.w - x1),
        (-(y2 - y1), y1 - box.y),
        (y2 - y1, box.y + box.h - y1),
    ):
        if p == 0:
            if q <= 0:
                return False
            continue
        t = q / p
        if p < 0:
            t0 = max(t0, t)
        else:
            t1 = min(t1, t)
    return t1 - t0 > 1e-9


@pytest.mark.parametrize("name", WAYS)
def test_principle_8_every_wire_runs_whole_between_its_pins_and_no_text_stands_on_it(
    name: str,
) -> None:
    style = WAYS[name]
    for example in ("tumbler", "pump"):
        found = built(example)
        drawn = pages(example, name)
        for sheet in found.sheets:
            sheet_pages = [p.placed.grid for p in drawn.pages if p.number == sheet.number]
            assert check_pages(sheet_pages, found, sheet) == []
        for page in drawn.pages:
            shapes = list(leaves(draw(found, page).items))
            wires = [
                (s.x1, s.y1, s.x2, s.y2)
                for kind, s in shapes
                if kind == "cell" and isinstance(s, Line) and s.role == "line"
            ]
            texts = [s for kind, s in shapes if kind == "layer" and isinstance(s, Text)]
            for text in texts:
                box = fonts.box(text, style)
                for x1, y1, x2, y2 in wires:
                    assert not crosses(box, (x1, y1), (x2, y2)), (page.label, text.text)


# ── Fitted dashes ─────────────────────────────────────────────────────
# On the grid, each dashed line starts and ends on a full dash (Sam, 2026-12-11). The
# SVG writer fits the dashes of each line to its length. A scene that does not ask keeps the dash
# of its pen.

SVG = "{http://www.w3.org/2000/svg}"

GRID_STYLES = {**STYLES, "us without the look": Style()}
"""Each style of `STYLES`, and the style with no look."""


@pytest.mark.parametrize("length", [0.5, 2, 3.2, 7.2, 21.6, 30, 43.2, 100])
def test_fitted_fills_the_length_with_whole_dashes(length: float) -> None:
    for dash in (0.5, 2.7, 3):
        fit, gap = fitted(length, dash)
        count = (length + gap) / (fit + gap)
        assert fit > 0 and gap == dash
        assert count >= 1 and math.isclose(count, round(count))
        assert count == pytest.approx(max(1, round((length + dash) / (2 * dash))))


@pytest.mark.parametrize("name", GRID_STYLES)
def test_every_dashed_line_that_the_grid_draws_starts_and_ends_on_a_dash(name: str) -> None:
    style = GRID_STYLES[name]
    dashed = {role for role, each in style.pens.items() if each.dash is not None}
    seen = 0
    for example in ("tumbler", "pump"):
        found = built(example)
        for page in package(found, style).pages:
            root = ET.fromstring(svg(draw(found, page), style))
            for element in root.iter():
                if element.get("class", "").split(" ")[0] not in dashed:
                    continue
                if element.tag == f"{SVG}polyline":
                    # The sides of a box have corners. `test_locations.py` checks their dashes.
                    assert element.attrib["class"] == "location"
                    continue
                assert element.tag == f"{SVG}line", element.attrib
                x1, y1, x2, y2 = (float(element.attrib[k]) for k in ("x1", "y1", "x2", "y2"))
                length = math.hypot(x2 - x1, y2 - y1)
                rule = element.attrib["style"].removeprefix("stroke-dasharray:")
                dash, gap = (float(v) for v in rule.split(" "))
                # A dash, then a gap and a dash each time, fill the line to its end. The
                # writer prints the dash rounded up and the gap rounded down, to two decimals,
                # so the last dash starts inside the line and reaches its end.
                count = round((length + gap) / (dash + gap))
                assert count >= 1
                assert (count - 1) * (dash + gap) < length
                assert length - 1e-9 <= count * dash + (count - 1) * gap <= length + 0.01 * count
                seen += 1
    assert seen


def test_only_a_scene_that_asks_for_fitted_dashes_gets_them() -> None:
    """A scene that does not ask draws each dashed line with the dash of its pen.

    A line of 13 pt holds three dashes of 2.533 pt, which the writer rounds up to 2.54.
    """
    line = Line(0, 0, 0, 13, "link")
    for fit, expected in ((False, None), (True, "stroke-dasharray:2.54 2.7")):
        scene = Scene(20, 20, (line,), fit_dashes=fit)
        (drawn,) = ET.fromstring(svg(scene, PRESETS["us"])).iter(f"{SVG}line")
        assert drawn.get("style") == expected


@pytest.mark.parametrize("side", [13, 1])
def test_the_dashes_of_a_path_fit_each_side_and_a_dash_goes_around_each_corner(side: int) -> None:
    """The path goes up a side, 20 pt across and down a side. The pen of a link has a dash of 2.7 pt.

    A side of 1 pt is shorter than a dash, so the dash at the corner covers all of it.
    """
    points = ((0, side), (0, 0), (20, 0), (20, side))
    scene = Scene(20, 20, (Polyline(points, "link"),), fit_dashes=True)
    (drawn,) = ET.fromstring(svg(scene, PRESETS["us"])).iter(f"{SVG}polyline")
    rule = [float(v) for v in drawn.attrib["style"].removeprefix("stroke-dasharray:").split()]
    assert len(rule) % 2 == 1
    ends = list(accumulate(rule))
    spans = list(zip([0.0, *ends[1::2]], ends[::2], strict=True))
    reach, whole = min(side, 2), 20 + 2 * side
    for corner in (side, side + 20):
        (dash,) = [(a, b) for a, b in spans if a < corner < b]
        assert corner - dash[0] >= reach and dash[1] - corner >= reach
    assert ends[-1] == pytest.approx(whole, abs=0.1) and ends[-1] >= whole


# ── The warnings ──────────────────────────────────────────────────────


@pytest.mark.parametrize("name", STYLES)
def test_a_grid_preset_breaks_no_principle_and_the_pages_warn_of_none(name: str) -> None:
    assert principles.broken(STYLES[name]) == []
    codes = {f.code for f in pages("pump", name).findings}
    assert "look-principle" not in codes


def test_a_style_with_no_look_promises_nothing_and_gets_no_warning() -> None:
    assert principles.broken(Style()) == []
    assert "look-principle" not in {f.code for f in package(built("pump"), Style()).findings}


OVERRIDES = {
    1: lambda s: replace(s, symbols=replace(s.symbols, coil_radius=2.0)),
    2: lambda s: replace(s, symbols=replace(s.symbols, plate_half_height=2.0)),
    3: lambda s: replace(s, pens=replace(s.pens, line=replace(s.pens.line, width=1.2))),
    4: lambda s: replace(s, types=replace(s.types, xref=Type(7, bold=True))),
    5: lambda s: replace(s, dot=2.5 * s.dot),
    6: lambda s: replace(s, types=replace(s.types, note=Type(12))),
    7: lambda s: replace(s, label_gap=5),
}
"""For each principle, a project's change to a preset that breaks it."""


@pytest.mark.parametrize(
    "change",
    [
        {"symbol": Pen(0.5)},
        {"detail": Pen(1)},
        {"link": Pen(1, 2.7)},
    ],
)
def test_principle_4_fails_for_a_symbol_off_the_pen_of_a_wire_and_a_mark_heavier_than_it(
    change: dict[str, Pen],
) -> None:
    style = PRESETS["us"]
    found = principles.broken(replace(style, pens=replace(style.pens, **change)))
    assert [b.principle for b in found] == [4]


@pytest.mark.parametrize("principle", OVERRIDES)
def test_a_change_that_breaks_a_principle_draws_with_a_warning_that_names_it(
    principle: int,
) -> None:
    style = OVERRIDES[principle](PRESETS["us"])
    assert principle in {b.principle for b in principles.broken(style)}
    found = package(built("pump"), style)
    assert found.pages
    warned = [f for f in found.findings if f.code == "look-principle"]
    assert warned and all(f.level == "warning" for f in warned)
    assert any(f"principle {principle} " in f.problem for f in warned)


BOXES = """from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Input, Load, Supply

class Fan(Device):
    motor = Load("+", Return("-"), symbol="box")

class Tap(Device):
    pigtail = True
    supply = Load(Supply("BN"), Return("BU"), symbol="box", default=True)
    test = Input("WH")

class Eye(Device):
    pigtail = True
    sees = Input("BK", symbol="box", default=True)
    test = Input("WH")

with Location("Panel"):
    L1, L2, L3 = Rail.supply("L1", "L2", "L3", volts="480vac")
    P, N = Rail.supply("24V", neutral="0V", volts="24vdc")
    PE = Rail.earth("PE")
    FAN1 = Fan("FAN1", "Cabinet fan")
    TP1 = Tap("TP1", "Level tap").spare("WH", note="cap the test lead")
    EY1 = Eye("EY1", "Door eye").spare("WH", note="tape the test lead")
    PS1 = PowerSupply("PS1", "Supply of the valves", phases=3).pin(Earth, PE).spare("+", "-")
with Sheet("Fan"):
    with power(P, ret=N):
        load(FAN1)
        load(TP1)
        sense(EY1)
    with power(L1, L2, L3): load(PS1)
"""


@pytest.mark.parametrize("way", sorted(WAYS))
def test_a_box_prints_its_description_once_by_the_box_or_in_its_figure(way: str) -> None:
    """A plain box prints its description, and the box of a device with a figure leaves it to the figure."""
    built = ferrule.build(shapes._record(BOXES))
    assert [f.code for f in built.findings if f.level == "error"] == []
    found = package(built, WAYS[way])
    printed = [
        (glyph.device, entry.text)
        for page in found.pages
        for entry in page.placed.entries
        if isinstance(entry.at, AtSlot) and entry.at.name == "description"
        for glyph in [page.placed.grid.glyphs[entry.at.glyph]]
    ]
    assert sorted(printed) == [
        ("EY1", "Door eye"),
        ("EY1", "WH tape the test lead"),
        ("FAN1", "Cabinet fan"),
        ("TP1", "Level tap"),
        ("TP1", "WH cap the test lead"),
    ]
    drawn = "".join(svg(draw(built, page)) for page in found.pages)
    assert drawn.count("Supply of the valves") == 1
