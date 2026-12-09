"""The rules that every ANSI symbol follows, from docs/symbols.md.

Each rule is one test, run over every symbol of `SYMBOLS` on one to four
lines, in its normally open form and, when it has one, its normally closed
form. `VARIANTS` lists them. A test that names a few symbols checks one
symbol's own drawing.
"""

from __future__ import annotations

import math
from collections.abc import Callable
from dataclasses import astuple, fields, is_dataclass, replace
from itertools import pairwise
from pathlib import Path
from typing import Any

import pytest

import ferrule
from ferrule import symbols
from ferrule.fonts import text_box
from ferrule.layout import layout
from ferrule.scene import Arc, Circle, Line, Polygon, Polyline, Rect, Shape, Text
from ferrule.style import STYLE, Pitch, Style, SymbolSizes
from ferrule.symbols import NAMES, SYMBOLS, Pin, Stub, Symbol

TUMBLER = Path(__file__).parent.parent / "examples" / "tumbler" / "tumbler.py"

LINES = (1, 2, 3, 4)
"""The numbers of lines that each symbol is drawn on."""


def variants() -> list[tuple[str, int, bool]]:
    """Return each symbol, number of lines and normally closed form that the tests draw."""
    return [
        (name, lines, nc)
        for name in sorted(NAMES)
        for lines in LINES
        for nc in ((False, True) if SYMBOLS[name].nc else (False,))
    ]


def params(
    keep: Callable[[str, int, bool], bool] = lambda name, lines, nc: True,
    broken: Callable[[str, int, bool], bool] = lambda name, lines, nc: False,
) -> list[Any]:
    """Return a test's cases: each variant that *keep* accepts.

    Each variant that *broken* accepts is a strict expected failure.
    docs/symbols.md lists each symbol that breaks a rule. When a fix makes
    the symbol follow the rule, its case passes, and pytest fails the run
    until you remove the mark.
    """
    mark = pytest.mark.xfail(strict=True, reason="the symbol breaks the rule (docs/symbols.md)")
    return [
        pytest.param(
            *v, id=f"{v[0]}-{v[1]}" + ("-nc" if v[2] else ""), marks=[mark] if broken(*v) else []
        )
        for v in variants()
        if keep(*v)
    ]


VARIANTS = params()


def unreached(name: str, lines: int, nc: bool) -> bool:
    """Say whether a variant has a pin that no ink reaches.

    The thermocouple has no lead to pin "in". The windings of the transformer
    have no lead to pin "out".
    """
    return name == "thermocouple" or (name == "transformer" and lines > 1)


def touching(name: str, lines: int, nc: bool) -> bool:
    """Say whether a variant's poles run into each other.

    The pole of each of these symbols is taller than the gap between two lines.
    """
    tall = name in ("prox", "temp_switch") or (name == "limit_switch" and not nc)
    return tall and lines > 1


def per_line(name: str, lines: int, nc: bool) -> bool:
    return SYMBOLS[name].per_line


# Each fuse opens alone, and each terminal is a terminal of its own, so no link joins them.
UNLINKED = {"fuse", "terminal"}


def whole_units(size: float, unit: float = STYLE.grid) -> bool:
    """Say whether *size* is a whole number of grid units, but for a rounding error."""
    return abs(size / unit - round(size / unit)) < 1e-9


def bottom_pins(sym: Symbol) -> list[Pin]:
    return [p for p in sym.pins if p.side == "bottom"]


def stub_of(sym: Symbol, pin: Pin) -> Stub | None:
    return sym.earth if pin.name == "earth" else sym.ret


def on_segment(x: float, y: float, a: tuple[float, float], b: tuple[float, float]) -> bool:
    (ax, ay), (bx, by) = a, b
    dx, dy = bx - ax, by - ay
    t = 0.0 if dx == dy == 0 else ((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy)
    t = min(max(t, 0.0), 1.0)
    return math.hypot(ax + t * dx - x, ay + t * dy - y) < 1e-6


def touches(shape: Shape, x: float, y: float) -> bool:
    """Say whether the ink of *shape* passes through (x, y)."""
    match shape:
        case Line():
            return on_segment(x, y, (shape.x1, shape.y1), (shape.x2, shape.y2))
        case Polyline():
            return any(on_segment(x, y, a, b) for a, b in pairwise(shape.points))
        case Polygon():
            ring = (*shape.points, shape.points[0])
            return any(on_segment(x, y, a, b) for a, b in pairwise(ring))
        case Rect():
            corners = [
                (shape.x, shape.y),
                (shape.x + shape.w, shape.y),
                (shape.x + shape.w, shape.y + shape.h),
                (shape.x, shape.y + shape.h),
            ]
            ring = (*corners, corners[0])
            return any(on_segment(x, y, a, b) for a, b in pairwise(ring))
        case Circle():
            return abs(math.hypot(x - shape.cx, y - shape.cy) - shape.r) < 1e-6
        case Arc():
            if abs(math.hypot(x - shape.cx, y - shape.cy) - shape.r) >= 1e-6:
                return False
            angle = math.degrees(math.atan2(y - shape.cy, x - shape.cx)) % 360
            return any(shape.start <= a <= shape.end for a in (angle, angle + 360))
        case Text():
            return False


def scaled_style(style: Style, s: float) -> Style:
    """Return *style* with every size multiplied by *s*: the grid unit, each gap and each text size."""

    def times(record: Style | SymbolSizes) -> dict[str, float]:
        return {f.name: getattr(record, f.name) * s for f in fields(record) if f.type == "float"}

    return replace(
        style,
        **times(style),
        pitch=replace(style.pitch, unit=style.pitch.unit * s),
        symbols=replace(style.symbols, **times(style.symbols)),
        types={role: replace(t, size=t.size * s) for role, t in style.types.items()},
    )


def scaled_shape(shape: Shape, s: float) -> Shape:
    match shape:
        case Line():
            return replace(
                shape, x1=shape.x1 * s, y1=shape.y1 * s, x2=shape.x2 * s, y2=shape.y2 * s
            )
        case Polyline() | Polygon():
            return replace(shape, points=tuple((x * s, y * s) for x, y in shape.points))
        case Arc() | Circle():
            return replace(shape, cx=shape.cx * s, cy=shape.cy * s, r=shape.r * s)
        case Rect():
            return replace(shape, x=shape.x * s, y=shape.y * s, w=shape.w * s, h=shape.h * s)
        case Text():
            return replace(shape, x=shape.x * s, y=shape.y * s)


def scaled_symbol(sym: Symbol, s: float) -> Symbol:
    def stub(found: Stub | None) -> Stub | None:
        if found is None:
            return None
        lead = scaled_shape(found.lead, s)
        assert isinstance(lead, Line)
        name = (
            None
            if found.name is None
            else replace(found.name, x=found.name.x * s, y=found.name.y * s)
        )
        slot = found.description
        return Stub(lead, replace(slot, x=slot.x * s, y=slot.y * s), name)

    box = sym.box
    return Symbol(
        tuple(scaled_shape(shape, s) for shape in sym.shapes),
        replace(box, x=box.x * s, y=box.y * s, w=box.w * s, h=box.h * s),
        sym.width * s,
        tuple(replace(p, x=p.x * s, y=p.y * s) for p in sym.pins),
        tuple(replace(slot, x=slot.x * s, y=slot.y * s) for slot in sym.slots),
        stub(sym.earth),
        stub(sym.ret),
    )


def same(a: object, b: object) -> bool:
    """Say whether *a* and *b* are equal, but for rounding errors in their numbers."""
    if isinstance(a, float | int) and isinstance(b, float | int):
        return math.isclose(a, b, abs_tol=1e-9)
    if isinstance(a, tuple | list) and isinstance(b, tuple | list):
        return len(a) == len(b) and all(same(x, y) for x, y in zip(a, b, strict=True))
    if type(a) is type(b) and is_dataclass(a) and is_dataclass(b):
        assert not isinstance(a, type) and not isinstance(b, type)
        return same(astuple(a), astuple(b))
    return a == b


# ── Pins ───────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("name", "lines", "nc"), VARIANTS)
def test_pin_in_and_pin_out_stand_where_each_line_meets_the_symbol(
    name: str, lines: int, nc: bool
) -> None:
    sym = symbols.symbol(name, lines, nc)
    side = [p for p in sym.pins if p.side != "bottom"]
    expected = [symbols.Pin("in", i, 0, i * STYLE.line_gap, "left") for i in range(lines)]
    if name != "motor":
        expected += [
            symbols.Pin("out", i, sym.width, i * STYLE.line_gap, "right") for i in range(lines)
        ]
    assert same(sorted(side, key=astuple), sorted(expected, key=astuple))


@pytest.mark.parametrize(("name", "lines", "nc"), VARIANTS)
def test_a_pin_on_the_bottom_stands_under_the_middle_below_every_line(
    name: str, lines: int, nc: bool
) -> None:
    sym = symbols.symbol(name, lines, nc)
    for pin in bottom_pins(sym):
        assert (pin.name, pin.line) in (("earth", 0), ("return", 0)), pin
        assert pin.x == sym.width / 2
        assert pin.y >= sym.box.y + sym.box.h > (lines - 1) * STYLE.line_gap


@pytest.mark.parametrize(("name", "lines", "nc"), VARIANTS)
def test_every_pin_is_on_the_grid(name: str, lines: int, nc: bool) -> None:
    for pin in symbols.symbol(name, lines, nc).pins:
        assert whole_units(pin.x) and whole_units(pin.y), pin


@pytest.mark.parametrize(("name", "lines", "nc"), VARIANTS)
def test_the_width_is_a_whole_number_of_grid_units(name: str, lines: int, nc: bool) -> None:
    sym = symbols.symbol(name, lines, nc)
    # A pin under the middle needs half the width on the grid, so the width is even.
    unit = 2 * STYLE.grid if bottom_pins(sym) else STYLE.grid
    assert whole_units(sym.width, unit), sym.width


@pytest.mark.parametrize(("name", "lines", "nc"), params(broken=unreached))
def test_the_ink_of_the_symbol_reaches_every_pin(name: str, lines: int, nc: bool) -> None:
    sym = symbols.symbol(name, lines, nc)
    for pin in sym.pins:
        stub = stub_of(sym, pin) if pin.side == "bottom" else None
        shapes = sym.shapes if stub is None else (stub.lead,)
        assert any(touches(shape, pin.x, pin.y) for shape in shapes), pin


@pytest.mark.parametrize(("name", "lines", "nc"), VARIANTS)
def test_the_ink_stays_between_pin_in_and_pin_out_and_above_a_bottom_pin(
    name: str, lines: int, nc: bool
) -> None:
    sym = symbols.symbol(name, lines, nc)
    box = sym.box
    assert 0 <= box.x and box.x + box.w <= sym.width + 1e-9, box
    for pin in bottom_pins(sym):
        assert box.y + box.h <= pin.y, pin


@pytest.mark.parametrize(("name", "lines", "nc"), VARIANTS)
def test_a_pin_on_the_bottom_has_a_stub_from_the_ink_down_to_it(
    name: str, lines: int, nc: bool
) -> None:
    sym = symbols.symbol(name, lines, nc)
    for pin in bottom_pins(sym):
        stub = stub_of(sym, pin)
        assert stub is not None, pin
        lead = stub.lead
        bottom = sym.box.y + sym.box.h
        assert same((lead.x1, lead.y1, lead.x2, lead.y2), (pin.x, bottom, pin.x, pin.y))
        assert 0 <= pin.y - bottom < STYLE.grid
        # The description moves out of the way of the stub. Beside the ink, when an
        # earth mark ends the stub. Under the end of the stub and the return's name, when
        # the name ends it.
        description = stub.description
        if stub.name is None:
            assert description.x > sym.box.x + sym.box.w, description
        else:
            assert stub.name.y > pin.y + STYLE.earth_stub, stub.name
            size = STYLE.types["description"].size
            assert description.y - size > stub.name.y, description
    # A symbol has a stub only for a pin that it has.
    assert (sym.earth is None) == (sym.pin("earth", 0) is None)
    assert (sym.ret is None) == (sym.pin("return", 0) is None)


# ── Sizes, strokes and text ────────────────────────────────────────────


@pytest.mark.parametrize("s", [0.5, 2])
@pytest.mark.parametrize(("name", "lines", "nc"), VARIANTS)
def test_every_size_of_a_symbol_comes_from_the_style(
    name: str, lines: int, nc: bool, s: float
) -> None:
    # A size typed in symbols.py does not grow or shrink with the style, so the two
    # symbols differ. A size inside max() or min() can win at one scale only, so the
    # test scales both ways.
    found = symbols.symbol(name, lines, nc, scaled_style(STYLE, s))
    assert same(found, scaled_symbol(symbols.symbol(name, lines, nc), s))


@pytest.mark.parametrize("s", [0.5, 2])
@pytest.mark.parametrize("nc", [False, True])
def test_every_size_of_the_small_contact_before_a_reference_comes_from_the_style(
    nc: bool, s: float
) -> None:
    style = scaled_style(STYLE, s)
    found = symbols.ref_mark(1, 2, nc, style)
    expected = [scaled_shape(shape, s) for shape in symbols.ref_mark(1 / s, 2 / s, nc)]
    assert same(found, expected)
    assert same(symbols.ref_mark_width(style), s * symbols.ref_mark_width())


def test_the_scaled_style_scales_every_size_that_a_symbol_reads() -> None:
    big = scaled_style(STYLE, 2)
    assert big.grid == 2 * STYLE.grid and big.line_gap == 2 * STYLE.line_gap
    assert big.earth_stub == 2 * STYLE.earth_stub and big.label_gap == 2 * STYLE.label_gap
    assert big.symbols.width == 2 * STYLE.symbols.width
    assert big.symbols.zigzag_turns == STYLE.symbols.zigzag_turns
    assert big.types["pin"].size == 2 * STYLE.types["pin"].size
    assert isinstance(big.pitch, Pitch) and isinstance(big.symbols, SymbolSizes)


@pytest.mark.parametrize(("name", "lines", "nc"), VARIANTS)
def test_a_symbol_draws_in_the_symbol_stroke_and_its_link_in_the_link_stroke(
    name: str, lines: int, nc: bool
) -> None:
    sym = symbols.symbol(name, lines, nc)
    leads = [s.lead for s in (sym.earth, sym.ret) if s is not None]
    for shape in (*sym.shapes, *leads):
        if isinstance(shape, Text):
            assert shape.role == "mark", shape
        elif shape.role == "link":
            assert isinstance(shape, Line) and shape.x1 == shape.x2, shape
        else:
            assert shape.role == "symbol", shape


@pytest.mark.parametrize(("name", "lines", "nc"), VARIANTS)
def test_no_text_of_a_symbol_is_turned(name: str, lines: int, nc: bool) -> None:
    for shape in symbols.symbol(name, lines, nc).shapes:
        if isinstance(shape, Text):
            assert shape.angle == 0, shape


# ── Lines and poles ────────────────────────────────────────────────────


@pytest.mark.parametrize(("name", "lines", "nc"), VARIANTS)
def test_the_ink_reaches_the_first_and_the_last_line(name: str, lines: int, nc: bool) -> None:
    sym = symbols.symbol(name, lines, nc)
    assert sym.box.y <= 0 and sym.box.y + sym.box.h >= (lines - 1) * STYLE.line_gap


@pytest.mark.parametrize(("name", "lines", "nc"), params(per_line))
def test_a_symbol_of_poles_repeats_its_pole_on_each_line_with_one_link(
    name: str, lines: int, nc: bool
) -> None:
    pole = symbols.symbol(name, 1, nc)
    shapes = list(symbols.symbol(name, lines, nc).shapes)
    copies = [
        shape for i in range(lines) for shape in symbols.place(pole, 0, i * STYLE.line_gap).shapes
    ]
    assert same(shapes[: len(copies)], copies)
    rest = shapes[len(copies) :]
    if lines == 1 or name in UNLINKED:
        assert rest == []
        return
    (link,) = rest
    c, reach = symbols.symbol(name, lines, nc).width / 2, STYLE.symbols.link_reach
    expected = Line(c, -reach, c, (lines - 1) * STYLE.line_gap + reach, "link")
    assert same(link, expected)


@pytest.mark.parametrize(
    ("name", "lines", "nc"),
    params(lambda name, lines, nc: per_line(name, lines, nc) and lines > 1, touching),
)
def test_the_poles_of_a_symbol_do_not_touch(name: str, lines: int, nc: bool) -> None:
    # Each pole is the one-line symbol, a line gap below the pole before it.
    box = symbols.symbol(name, 1, nc).box
    assert box.h < STYLE.line_gap, box


# ── Text slots ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(("name", "lines", "nc"), VARIANTS)
def test_the_tag_stands_over_the_ink_and_the_description_under_it_both_centred(
    name: str, lines: int, nc: bool
) -> None:
    sym = symbols.symbol(name, lines, nc)
    box = sym.box
    if name == "terminal":
        # A terminal has one slot, over it, for its marking.
        (marking,) = sym.slots
        assert (marking.role, marking.pin, marking.anchor) == ("pin", None, "middle")
        assert marking.x == sym.width / 2 and marking.y < box.y
        return
    (tag,) = [s for s in sym.slots if s.role == "tag"]
    assert (tag.x, tag.anchor) == (sym.width / 2, "middle") and tag.y < box.y
    descriptions = [s for s in sym.slots if s.role == "description"]
    if SYMBOLS[name].box:
        assert descriptions == []
        return
    (description,) = descriptions
    assert (description.x, description.anchor) == (sym.width / 2, "middle")
    size = STYLE.types["description"].size
    assert description.y - size > box.y + box.h
    for slot in sym.slots:
        if slot.role == "pin":
            assert description.y - size > slot.y, slot


@pytest.mark.parametrize(("name", "lines", "nc"), VARIANTS)
def test_each_pin_name_stands_under_its_line_outside_its_pin_or_inside_a_box(
    name: str, lines: int, nc: bool
) -> None:
    sym = symbols.symbol(name, lines, nc)
    if name == "terminal":
        return
    inside = SYMBOLS[name].box
    named = {(s.pin, s.line): s for s in sym.slots if s.role == "pin" and s.pin is not None}
    side = [p for p in sym.pins if p.side != "bottom"]
    assert set(named) == {(p.name, p.line) for p in side}
    for pin in side:
        slot = named[pin.name, pin.line]
        left = pin.side == "left"
        if inside:
            assert 0 < slot.x < sym.width
            assert slot.anchor == ("start" if left else "end")
        else:
            assert slot.x < 0 if left else slot.x > sym.width
            assert slot.anchor == ("end" if left else "start")
            assert slot.y > pin.y
    middles = [s for s in sym.slots if s.role == "pin" and s.pin is None]
    if inside:
        # Each line of a box has a slot in the middle, for a line whose pins have one name.
        expected = [(sym.width / 2, i, "middle") for i in range(lines)]
        assert [(s.x, s.line, s.anchor) for s in middles] == expected
    else:
        assert middles == []


@pytest.mark.parametrize(("name", "lines", "nc"), params(lambda name, lines, nc: lines > 1))
def test_a_pin_name_keeps_line_clear_from_the_other_lines_of_its_symbol(
    name: str, lines: int, nc: bool
) -> None:
    sym = symbols.symbol(name, lines, nc)
    ys = sorted({pin.y for pin in sym.pins if pin.side != "bottom"})
    for slot in sym.slots:
        if slot.role != "pin":
            continue
        box = text_box(slot.x, slot.y, "8", "pin", slot.anchor)
        for line, y in enumerate(ys):
            if line != slot.line:
                assert max(box.y - y, y - (box.y + box.h)) >= STYLE.line_clear, (slot, y)


# ── The set ────────────────────────────────────────────────────────────


def test_the_variants_hold_every_symbol_that_tumbler_draws() -> None:
    built = ferrule.build(ferrule.record(TUMBLER))
    drawn = {
        (part.symbol, len(part.ys), part.ref.nc and symbols.entry(part.symbol).nc)
        for plan in layout(built).sheets
        for part in plan.parts
    }
    assert drawn <= set(variants())


def test_a_name_that_the_set_does_not_have_draws_a_box() -> None:
    assert symbols.entry("lmit_switch") is symbols.entry("plc_input")
    assert symbols.symbol("lmit_switch", 2, nc=True) == symbols.symbol("plc_input", 2)


def test_only_a_symbol_with_a_normally_closed_form_draws_one() -> None:
    for name, entry in symbols.SYMBOLS.items():
        closed = symbols.symbol(name, nc=True)
        assert (closed != symbols.symbol(name)) == entry.nc, name


def test_place_moves_the_shapes_the_pins_and_the_slots() -> None:
    sym = symbols.symbol("coil")
    moved = symbols.place(sym, 50, 100)
    assert moved.pin("in", 0) == symbols.Pin("in", 0, 50, 100, "left")
    assert (moved.box.x, moved.box.y) == (sym.box.x + 50, sym.box.y + 100)
    assert [(s.x, s.y) for s in moved.slots] == [(s.x + 50, s.y + 100) for s in sym.slots]
    circle = next(s for s in moved.shapes if isinstance(s, Circle))
    assert (circle.cx, circle.cy) == (sym.width / 2 + 50, 100)


def test_a_symbol_has_a_slot_for_its_tag_each_pin_name_and_its_description() -> None:
    contact = symbols.symbol("contact", 2)
    pins = {(s.pin, s.line): s for s in contact.slots if s.role == "pin"}
    # A pin's name goes outside the symbol, under its line, anchored away from it.
    assert (pins["in", 1].x < 0, pins["in", 1].y > STYLE.line_gap) == (True, True)
    assert (pins["in", 1].anchor, pins["out", 1].anchor) == ("end", "start")
    # A box puts each pin's name inside, and has no description.
    box = symbols.symbol("plc_input")
    assert {s.role for s in box.slots} == {"tag", "pin"}
    # A transformer on one line is drawn as a box, but it is not a module.
    transformer = symbols.symbol("transformer")
    assert "description" in {s.role for s in transformer.slots}
    assert all(s.x < 0 or s.x > transformer.width for s in transformer.slots if s.role == "pin")


def test_an_actuator_mark_hangs_under_the_contact() -> None:
    k = STYLE.symbols
    contact = symbols.symbol("contact")
    for name in ("limit_switch", "temp_switch"):
        sym = symbols.symbol(name)
        assert sym.box.y + sym.box.h > k.hang, name
    # The temperature mark hangs below the contact's plates, and it is about as tall.
    temp = symbols.symbol("temp_switch")
    mark = temp.box.y + temp.box.h - (contact.box.y + contact.box.h) - k.hang
    assert contact.box.h / 2 <= mark <= contact.box.h
    assert symbols.symbol("speed_switch") == contact


@pytest.mark.parametrize("lines", [1, 2, 3])
def test_a_motor_has_an_earth_pin_under_its_ring_and_a_coil_has_none(lines: int) -> None:
    motor = symbols.symbol("motor", lines)
    assert motor.earth is not None and motor.pin("earth", 0) is not None
    # The description goes right of the ring, where a motor has no pin.
    assert motor.earth.description.x > motor.box.x + motor.box.w
    for name in ("coil", "contact"):
        assert symbols.symbol(name).earth is None
        assert symbols.symbol(name).pin("earth", 0) is None


def test_a_prox_on_one_line_has_a_return_pin_and_on_two_lines_none() -> None:
    one, two = symbols.symbol("prox", 1), symbols.symbol("prox", 2)
    assert one.ret is not None and one.ret.name is not None
    assert two.ret is None and two.pin("return", 0) is None
