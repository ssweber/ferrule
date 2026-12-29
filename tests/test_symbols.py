"""The rules that every symbol of every set follows.

Each rule is one test, run over every symbol of each set on one to four
lines, in its normally open form and, when it has one, its normally closed
form. `VARIANTS` lists them. A test that names a few symbols checks one
symbol's own drawing.

`make test` runs each rule on a fixed sample of the variants, and `make
test-hypothesis` runs it on the rest. `params()` says what the sample
has.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import astuple, fields, is_dataclass, replace
from importlib import import_module
from itertools import pairwise
from pathlib import Path
from types import MappingProxyType
from typing import Any, Literal, cast

import pytest
from crossed import HYPOTHESIS, covering
from ways import directed, reading

import ferrule
from ferrule import symbols
from ferrule.drawing import FONTS, Drawing, finish
from ferrule.flow import FLOWS, LEVEL, UPRIGHT, WAY, Flow
from ferrule.fonts import text_box, text_width
from ferrule.grid.cells import Glyph, GlyphKind
from ferrule.grid.page import draw, package
from ferrule.grid.symbol import spreads
from ferrule.grid.symbol import symbol as of_glyph
from ferrule.labels import LABELS
from ferrule.scene import Arc, Box, Circle, Group, Line, Polygon, Polyline, Rect, Scene, Shape, Text
from ferrule.style import (
    PRESETS,
    STYLE,
    LabelStyle,
    Look,
    Pitch,
    Style,
    SymbolSet,
    SymbolSizes,
    module,
)
from ferrule.style import looked as with_look
from ferrule.symbols import NAMES, Entry, Pin, Slot, Stub, Symbol

TUMBLER = Path(__file__).parent.parent / "examples" / "tumbler" / "tumbler.py"

LINES = (1, 2, 3, 4)
"""The numbers of lines that each symbol is drawn on."""


SETS: tuple[SymbolSet, ...] = tuple(symbols.SYMBOLS)
"""Every set of symbols."""


def styled(symbol_set: SymbolSet, **texts: str) -> Style:
    """Return the default style with *symbol_set* as its symbols and *texts* as its text settings."""
    return replace(STYLE, symbol_set=symbol_set, labels=LabelStyle(**cast(Any, texts)))


Variant = tuple[SymbolSet, str, int, bool]
Pick = Callable[[SymbolSet, str, int, bool], bool]


def variants() -> list[Variant]:
    """Return each set, symbol, number of lines and normally closed form that the tests draw."""
    return [
        (symbol_set, name, lines, nc)
        for symbol_set in SETS
        for name in sorted(NAMES)
        for lines in LINES
        for nc in ((False, True) if symbols.entry(name, symbol_set).nc else (False,))
    ]


def params(
    keep: Pick = lambda symbol_set, name, lines, nc: True,
    *extras: Mapping[str, Any],
) -> list[Any]:
    """Return a test's cases: each variant that *keep* accepts, with each value of *extras*.

    Each of *extras* maps the id of each value of one more argument to the
    value.

    `covering()` picks the sample of the cases that the usual run takes. The
    sample has each symbol of each set in each of its forms at least once.
    It has each pair of values of the set, the number of lines and each of
    *extras*. Every other case has the `hypothesis` mark.
    """
    kept = {v for v in variants() if keep(*v)}
    tails: list[tuple[int, tuple[str, ...]]] = [
        (lines, keys) for lines in LINES for keys in itertools.product(*extras)
    ]
    assert tails, "each of *extras* needs at least one value"
    forms = list(dict.fromkeys((v[0], v[1], v[3]) for v in variants()))
    # Each symbol tries the numbers of lines and the extras from its own place in the list,
    # so that the sample does not draw most symbols on one line.
    candidates = [
        (form, form[0], lines, *keys)
        for f, form in enumerate(forms)
        for lines, keys in tails[f % len(tails) :] + tails[: f % len(tails)]
        if (v := _variant(form, lines)) in kept
    ]
    sample = set(covering(candidates, long={0}))
    cases = []
    for v in variants():
        if v not in kept:
            continue
        for keys in itertools.product(*extras):
            ids = "-".join([f"{v[0]}-{v[1]}-{v[2]}" + ("-nc" if v[3] else ""), *keys])
            values = [extra[key] for extra, key in zip(extras, keys, strict=True)]
            taken = ((v[0], v[1], v[3]), v[0], v[2], *keys) in sample
            marks = [] if taken else [HYPOTHESIS]
            cases.append(pytest.param(*v, *values, id=ids, marks=marks))
    return cases


def _variant(form: tuple[SymbolSet, str, bool], lines: int) -> Variant:
    symbol_set, name, nc = form
    return symbol_set, name, lines, nc


ANY: Pick = lambda symbol_set, name, lines, nc: True

VARIANTS = params()


def per_line(symbol_set: SymbolSet, name: str, lines: int, nc: bool) -> bool:
    return symbols.entry(name, symbol_set).per_line


# Each fuse opens alone, and each terminal is a terminal of its own, so no link joins them.
# Each core drawn alone is a core of its own too. Nothing moves in the last four.
UNLINKED = {"fuse", "terminal", "core", "resistor", "reactor", "capacitor", "heating_element"}

# The link of these shows only between the poles, from the ink of one to the ink of the next.
BETWEEN = {
    ("ansi", "contact"),
    ("ansi", "power_contact"),
    ("ansi", "overload_contact"),
    ("ansi", "overload"),
    ("ansi", "prox"),
    ("iec", "overload"),
}

# A terminal prints its strip and its screw, and no pin name. A cable's capsule prints the
# marking of each core in its middle instead.
UNNAMED = {"marking", "cable"}
BOXED = {"inside", "card"}

MOTORS = {"motor", "motor_1ph", "motor_3ph"}


def whole_units(size: float, unit: float = STYLE.grid) -> bool:
    """Say whether *size* is a whole number of grid units, but for a rounding error."""
    return abs(size / unit - round(size / unit)) < 1e-9


def bottom_pins(sym: Symbol) -> list[Pin]:
    return [p for p in sym.pins if p.step == WAY["bottom"]]


def stub_of(sym: Symbol, pin: Pin) -> Stub | None:
    return sym.earth if pin.name == "earth" else sym.ret


def line_pins(name: str, lines: int, width: float, gap: float) -> list[Pin]:
    """Return the pins that symbol *name* has on its lines, *gap* apart."""
    found: list[Pin] = []
    if name != "thermocouple":
        found += [symbols.Pin("in", i, 0, i * gap, WAY["left"]) for i in range(lines)]
    if name not in MOTORS:
        found += [symbols.Pin("out", i, width, i * gap, WAY["right"]) for i in range(lines)]
    return found


def off_middle(symbol_set: SymbolSet, name: str, lines: int) -> bool:
    """Say whether the earth stub of the symbol leaves the core of a US transformer.

    The core stands left of the middle of the width, so the pin is off the grid along the lines.
    """
    return (symbol_set, name) == ("ansi", "transformer") and lines > 1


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
            # An end of the arc, computed back from x and y, can miss it by a rounding error.
            return any(shape.start - 1e-9 <= a <= shape.end + 1e-9 for a in (angle, angle + 360))
        case Text():
            return False


def scaled_style(style: Style, s: float) -> Style:
    """Return *style* with every size multiplied by *s*: the grid unit, each gap and each text size.

    The sizes of the symbols are in grid units, so the unit scales them.
    """
    return replace(
        style,
        **{f.name: getattr(style, f.name) * s for f in fields(style) if f.type == "float"},
        pitch=replace(style.pitch, unit=style.pitch.unit * s),
        types=replace(
            style.types, **{role: replace(t, size=t.size * s) for role, t in style.types.items()}
        ),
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
    def slot(found: Slot) -> Slot:
        return replace(found, x=found.x * s, y=found.y * s, lift=found.lift * s)

    def stub(found: Stub | None) -> Stub | None:
        if found is None:
            return None
        lead = scaled_shape(found.lead, s)
        assert isinstance(lead, Line)
        described = None if found.description is None else slot(found.description)
        rest = (
            None if each is None else slot(each) for each in (found.name, found.pin, found.mark)
        )
        return Stub(lead, described, slot(found.refs), *rest)

    box = sym.box
    return replace(
        sym,
        shapes=tuple(scaled_shape(shape, s) for shape in sym.shapes),
        box=replace(box, x=box.x * s, y=box.y * s, w=box.w * s, h=box.h * s),
        width=sym.width * s,
        pins=tuple(replace(p, x=p.x * s, y=p.y * s) for p in sym.pins),
        slots=tuple(slot(found) for found in sym.slots),
        earth=stub(sym.earth),
        ret=stub(sym.ret),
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


@pytest.mark.parametrize(("symbol_set", "name", "lines", "nc"), VARIANTS)
def test_pin_in_and_pin_out_stand_where_each_line_meets_the_symbol(
    symbol_set: SymbolSet, name: str, lines: int, nc: bool
) -> None:
    sym = symbols.symbol(name, lines, nc, styled(symbol_set))
    side = [p for p in sym.pins if p.step != WAY["bottom"]]
    expected = line_pins(name, lines, sym.width, STYLE.line_gap)
    assert same(sorted(side, key=astuple), sorted(expected, key=astuple))


@pytest.mark.parametrize(("symbol_set", "name", "lines", "nc"), VARIANTS)
def test_a_pin_on_the_bottom_stands_under_the_middle_below_every_line(
    symbol_set: SymbolSet, name: str, lines: int, nc: bool
) -> None:
    sym = symbols.symbol(name, lines, nc, styled(symbol_set))
    for pin in bottom_pins(sym):
        assert (pin.name, pin.line) in (("earth", 0), ("return", 0)), pin
        assert off_middle(symbol_set, name, lines) or pin.x == sym.width / 2
        assert pin.y + 1e-9 >= sym.box.y + sym.box.h
        assert pin.y > (lines - 1) * STYLE.line_gap


@pytest.mark.parametrize(("symbol_set", "name", "lines", "nc"), VARIANTS)
def test_every_pin_is_on_the_grid(symbol_set: SymbolSet, name: str, lines: int, nc: bool) -> None:
    for pin in symbols.symbol(name, lines, nc, styled(symbol_set)).pins:
        off = pin.name == "earth" and off_middle(symbol_set, name, lines)
        assert (off or whole_units(pin.x)) and whole_units(pin.y), pin


@pytest.mark.parametrize(("symbol_set", "name", "lines", "nc"), VARIANTS)
def test_the_width_is_a_whole_number_of_grid_units(
    symbol_set: SymbolSet, name: str, lines: int, nc: bool
) -> None:
    sym = symbols.symbol(name, lines, nc, styled(symbol_set))
    # A pin under the middle needs half the width on the grid, so the width is even.
    unit = 2 * STYLE.grid if bottom_pins(sym) else STYLE.grid
    assert whole_units(sym.width, unit), sym.width


@pytest.mark.parametrize(("symbol_set", "name", "lines", "nc"), VARIANTS)
def test_the_ink_of_the_symbol_reaches_every_pin(
    symbol_set: SymbolSet, name: str, lines: int, nc: bool
) -> None:
    sym = symbols.symbol(name, lines, nc, styled(symbol_set))
    for pin in sym.pins:
        stub = stub_of(sym, pin) if pin.step == WAY["bottom"] else None
        shapes = sym.shapes if stub is None else (stub.lead,)
        assert any(touches(shape, pin.x, pin.y) for shape in shapes), pin


@pytest.mark.parametrize(("symbol_set", "name", "lines", "nc"), VARIANTS)
def test_the_ink_stays_between_pin_in_and_pin_out_and_above_a_bottom_pin(
    symbol_set: SymbolSet, name: str, lines: int, nc: bool
) -> None:
    sym = symbols.symbol(name, lines, nc, styled(symbol_set))
    box = sym.box
    assert 0 <= box.x and box.x + box.w <= sym.width + 1e-9, box
    for pin in bottom_pins(sym):
        assert box.y + box.h <= pin.y + 1e-9, pin


@pytest.mark.parametrize(("symbol_set", "name", "lines", "nc"), VARIANTS)
def test_a_pin_on_the_bottom_has_a_stub_from_the_ink_down_to_it(
    symbol_set: SymbolSet, name: str, lines: int, nc: bool
) -> None:
    style = styled(symbol_set)
    sym = symbols.symbol(name, lines, nc, style)
    for pin in bottom_pins(sym):
        stub = stub_of(sym, pin)
        assert stub is not None, pin
        lead = stub.lead
        bottom = sym.box.y + sym.box.h
        # The stub of an IEC transformer starts higher, where its two rings cross.
        start = lead.y1 if (symbol_set, name) == ("iec", "transformer") else bottom
        assert same((lead.x1, lead.y1, lead.x2, lead.y2), (pin.x, start, pin.x, pin.y))
        # The earth pin of a transformer stands one full grid unit below its last line (#586).
        below = pin.y - bottom
        assert -1e-9 <= below < style.grid + (1e-9 if name == "transformer" else 0)
        # The description moves out of the way of the stub. Beside the ink, when an
        # earth mark ends the stub and no pin is there. Under the mark, or under the
        # return's name, in any other case.
        description = stub.description
        assert description is not None
        size = style.types["description"].size
        if stub.name is None and sym.pin("out", 0) is not None:
            # The line and the name of pin "out" are beside the ink.
            end = pin.y + style.earth_stub + style.earth_extent[0]
            assert description.x == pin.x and description.y - size > end, description
        elif stub.name is None:
            assert description.x > sym.box.x + sym.box.w, description
        else:
            assert stub.name.y > pin.y + style.earth_stub, stub.name
            assert description.y - size > stub.name.y, description
    # A symbol has a stub only for a pin that it has.
    assert (sym.earth is None) == (sym.pin("earth", 0) is None)
    assert (sym.ret is None) == (sym.pin("return", 0) is None)


# ── Sizes, strokes and text ────────────────────────────────────────────


@pytest.mark.parametrize(
    ("symbol_set", "name", "lines", "nc", "s", "look"),
    params(ANY, {"0.5": 0.5, "2": 2}, {"no look": False, "look": True}),
)
def test_every_size_of_a_symbol_comes_from_the_style(
    symbol_set: SymbolSet, name: str, lines: int, nc: bool, s: float, look: bool
) -> None:
    # A size typed in symbols.py does not grow or shrink with the style, so the two
    # symbols differ. A size inside max() or min() can win at one scale only, so the
    # test scales both ways. It runs with the style that has no look and with the preset of
    # the look, which draws some symbols with code of its own.
    style = looked(symbol_set) if look else replace(Style(), symbol_set=symbol_set)
    found = symbols.symbol(name, lines, nc, scaled_style(style, s))
    assert same(found, scaled_symbol(symbols.symbol(name, lines, nc, style), s))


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
    # The symbols' sizes are in grid units, so a style with another unit scales the bodies.
    assert big.symbols == STYLE.symbols
    assert big.sizes.width == 2 * STYLE.sizes.width
    assert big.sizes.winding_loops == STYLE.sizes.winding_loops
    assert big.types["pin"].size == 2 * STYLE.types["pin"].size
    assert isinstance(big.pitch, Pitch) and isinstance(big.symbols, SymbolSizes)


def handle_link(sym: Symbol) -> Polyline:
    """Return the link that *sym*, a level US fused disconnect, draws around the fuse of its first line."""
    fuse = next(s for s in sym.shapes if isinstance(s, Rect))
    blades = [s for s in sym.shapes if isinstance(s, Polyline) and s.role == "symbol"]
    middles = []
    for blade in blades[-2:]:
        (x1, y1), (x2, y2) = blade.points[1:]
        middles.append(((x1 + x2) / 2, (y1 + y2) / 2))
    # The top of the box is the link, which stands outside the fuse.
    top = sym.box.y
    assert top < fuse.y
    (left, foot), (right, _) = middles
    return Polyline(((left, foot), (left, top), (right, top), (right, foot)), "link")


def dashed(shape: Shape, sym: Symbol) -> bool:
    """Say whether *shape* is a dashed line that *sym* may draw: the link between its poles.

    The link stands upright, or it is the path that joins the two blades of
    each pole of a US fused disconnect. The capsule of a shielded cable is
    dashed too.
    """
    if isinstance(shape, Polyline):
        return same(shape, handle_link(sym))
    if sym.names == "cable":
        return in_capsule(shape, sym)
    return isinstance(shape, Line) and shape.x1 == shape.x2


def in_capsule(shape: Shape, sym: Symbol) -> bool:
    """Say whether *shape* is a side, an end or a corner of the capsule of the cable *sym*, and not a core."""
    if isinstance(shape, Line):
        ys = {pin.y for pin in sym.pins}
        return shape.x1 == shape.x2 or (shape.y1 == shape.y2 and shape.y1 not in ys)
    return isinstance(shape, Arc)


def marks_a_wire(shape: Shape, name: str, sym: Symbol) -> bool:
    """Say whether *shape* is a mark around lines or across them: a cable's, or a sensor's window.

    A line itself is level, and it keeps the stroke of a symbol. Around one line, the window of an
    IEC current transformer is an empty circle with its middle on the line. Around several lines, it
    is two arcs and two strokes.
    """
    if sym.names == "cable":
        return in_capsule(shape, sym)
    if name not in ("core", "current_transformer"):
        return False
    if isinstance(shape, Circle):
        return name == "current_transformer" and shape.cy == 0 and not shape.fill
    return isinstance(shape, Arc) or (isinstance(shape, Line) and shape.y1 != shape.y2)


@pytest.mark.parametrize(("symbol_set", "name", "lines", "nc"), VARIANTS)
def test_a_symbol_draws_in_the_symbol_stroke_and_its_link_in_the_link_stroke(
    symbol_set: SymbolSet, name: str, lines: int, nc: bool
) -> None:
    sym = symbols.symbol(name, lines, nc, styled(symbol_set))
    leads = [s.lead for s in (sym.earth, sym.ret) if s is not None]
    for shape in (*sym.shapes, *leads):
        if isinstance(shape, Text):
            assert shape.role == "mark", shape
        elif shape.role == "link":
            assert dashed(shape, sym), shape
        elif shape.role == "detail":
            assert marks_a_wire(shape, name, sym), shape
        else:
            assert shape.role == "symbol", shape


@pytest.mark.parametrize("lines", [1, 2, 3])
def test_the_window_of_an_iec_current_transformer_is_a_mark_around_its_lines(lines: int) -> None:
    """Around one line the window is a circle, and around several lines it is not (issue #525)."""
    sym = symbols.symbol("current_transformer", lines, False, styled("iec"))
    marks = [shape for shape in sym.shapes if shape.role == "detail"]
    assert all(marks_a_wire(shape, "current_transformer", sym) for shape in marks)
    assert [type(shape) for shape in marks if isinstance(shape, Circle | Arc)] == (
        [Circle] if lines == 1 else [Arc, Arc]
    )


@pytest.mark.parametrize(("symbol_set", "name", "lines", "nc"), VARIANTS)
def test_no_text_of_a_symbol_is_turned(
    symbol_set: SymbolSet, name: str, lines: int, nc: bool
) -> None:
    for shape in symbols.symbol(name, lines, nc, styled(symbol_set)).shapes:
        if isinstance(shape, Text):
            assert shape.angle == 0, shape


# ── Lines and poles ────────────────────────────────────────────────────


@pytest.mark.parametrize(("symbol_set", "name", "lines", "nc"), VARIANTS)
def test_the_ink_reaches_the_first_and_the_last_line(
    symbol_set: SymbolSet, name: str, lines: int, nc: bool
) -> None:
    sym = symbols.symbol(name, lines, nc, styled(symbol_set))
    # The box adds up floats, so its bottom can miss the last line by a rounding error.
    assert sym.box.y <= 0 and sym.box.y + sym.box.h + 1e-9 >= (lines - 1) * STYLE.line_gap


@pytest.mark.parametrize(("symbol_set", "name", "lines", "nc"), params(per_line))
def test_a_symbol_of_poles_repeats_its_pole_on_each_line_with_its_links(
    symbol_set: SymbolSet, name: str, lines: int, nc: bool
) -> None:
    pole = symbols.symbol(name, 1, nc, styled(symbol_set))
    sym = symbols.symbol(name, lines, nc, styled(symbol_set))
    shapes = list(sym.shapes)
    if (symbol_set, name) == ("ansi", "prox") and lines > 1:
        # The pole is smaller on several lines, and the same on each of them.
        assert [type(s) for s in shapes[: len(pole.shapes)]] == [type(s) for s in pole.shapes]
        pole = replace(pole, shapes=tuple(shapes[: len(pole.shapes)]))
    if (symbol_set, name) == ("ansi", "fused_disconnect"):
        # One handle moves both blades of a pole, so one line has the link too.
        assert same(shapes.pop(), handle_link(sym))
        pole = replace(pole, shapes=pole.shapes[:-1])
    copies = [
        shape for i in range(lines) for shape in symbols.place(pole, 0, i * STYLE.line_gap).shapes
    ]
    assert same(shapes[: len(copies)], copies)
    rest = shapes[len(copies) :]
    if lines == 1 or name in UNLINKED or (symbol_set, name) == ("ansi", "fused_disconnect"):
        assert rest == []
        return
    if name in ("disconnect", "fused_disconnect"):
        # The link ends on each outer blade, or at the edge of the IEC fuse.
        count = 1 if name == "disconnect" else lines - 1
        assert len(rest) == count
        for stroke in rest:
            assert isinstance(stroke, Line) and stroke.role == "link"
            assert stroke.x1 == stroke.x2 and stroke.y1 < stroke.y2
            for y in (stroke.y1, stroke.y2):
                assert any(touches(s, stroke.x1, y) for s in copies)
        return
    c, reach = sym.width / 2, STYLE.sizes.link_reach
    if (symbol_set, name) in BETWEEN:
        box, gap = symbols.ink(pole.shapes, STYLE), STYLE.line_gap
        ends = [(i * gap + box.y + box.h, (i + 1) * gap + box.y) for i in range(lines - 1)]
        assert same(rest, [Line(c, top, c, foot, "link") for top, foot in ends])
        return
    (link,) = rest
    expected = Line(c, -reach, c, (lines - 1) * STYLE.line_gap + reach, "link")
    assert same(link, expected)


def pole_height(name: str, lines: int, nc: bool, style: Style) -> float:
    """Return how tall the first pole of symbol *name* is on *lines* lines, without the link that joins the poles."""
    solid = [s for s in symbols.symbol(name, lines, nc, style).shapes if s.role != "link"]
    return symbols.ink(solid[: len(solid) // lines], style).h


@pytest.mark.parametrize(
    ("symbol_set", "name", "lines", "nc"),
    params(lambda *v: per_line(*v) and v[2] > 1),
)
def test_the_poles_of_a_symbol_do_not_touch(
    symbol_set: SymbolSet, name: str, lines: int, nc: bool
) -> None:
    # The sizes are those of the style with no look. "The look" tests the poles of the presets.
    assert pole_height(name, lines, nc, replace(Style(), symbol_set=symbol_set)) < STYLE.line_gap


# ── Text slots ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(("symbol_set", "name", "lines", "nc"), VARIANTS)
def test_the_tag_stands_over_the_ink_and_the_description_and_references_under_it_all_centered(
    symbol_set: SymbolSet, name: str, lines: int, nc: bool
) -> None:
    sym = symbols.symbol(name, lines, nc, styled(symbol_set))
    box = sym.box
    (refs,) = [s for s in sym.slots if s.name == "refs"]
    size = STYLE.types["description"].size
    assert (refs.x, refs.anchor) == (sym.width / 2, "middle")
    assert refs.y - size > box.y + box.h
    tags = [s for s in sym.slots if s.name in ("tag", "cable")]
    descriptions = [s for s in sym.slots if s.name == "description"]
    if sym.names == "cable":
        # A cable's description stands between its tag and its capsule.
        (tag,), (description,) = tags, descriptions
        assert (description.x, description.anchor, description.grow) == (
            sym.width / 2,
            "middle",
            "up",
        )
        assert (tag.x, tag.anchor, tag.grow, tag.after) == (
            sym.width / 2,
            "middle",
            "up",
            "description",
        )
        assert description.y < box.y and refs.after is None
        return
    if sym.names in ("card", "marking"):
        # A PLC card and a terminal print no description, so they have no slot for one, and
        # their references start under the ink. A terminal prints no tag either.
        assert (len(tags), descriptions) == (int(sym.names in BOXED), [])
        assert refs.after is None
        if not tags:
            return
    (tag,) = tags
    assert (tag.x, tag.anchor, tag.grow) == (sym.width / 2, "middle", "up") and tag.y < box.y
    if sym.names == "card":
        return
    (description,) = descriptions
    assert (description.x, description.anchor) == (sym.width / 2, "middle")
    # The stack stands by the ink, however low the names of the pins are. A stub moves it, so the
    # pin of a stub does not count here.
    lines_of = [pin.y for pin in sym.pins if pin.name not in ("earth", "return")]
    foot = max(box.y + box.h, *lines_of)
    assert text_box(0, description.y, "", "description").y == pytest.approx(foot + STYLE.label_gap)
    # The references follow the lines of the description.
    assert refs.after == "description"
    assert refs.y == description.y
    # A box prints its pin names inside, so the texts under it have no pin name to clear.
    clear = {()} if sym.names == "inside" else {("pin",)}
    assert {slot.clear for slot in (description, refs)} == clear


@pytest.mark.parametrize(("symbol_set", "name", "lines", "nc"), VARIANTS)
def test_the_stack_under_a_level_symbol_stands_under_the_names_of_the_pins(
    symbol_set: SymbolSet, name: str, lines: int, nc: bool
) -> None:
    sym = symbols.symbol(name, lines, nc, styled(symbol_set))
    description = sym.slot("description")
    if sym.names != "outside" or description is None:
        return
    pins = [text_box(s.x, s.y, "2T1", s.font, s.anchor) for s in sym.slots if s.name == "pin"]
    middle = [description.x, description.y]

    def under(width: float) -> Symbol:
        return sym.cleared(
            {"pin": pins, "description": [Box(middle[0] - width / 2, middle[1], width, 5)]}
        )

    assert sym.cleared({"pin": pins}).slots == sym.slots
    # A short description stands at the same height as a long one.
    moved = under(3 * sym.width)
    assert under(0.5).slots == moved.slots
    after, refs = moved.slot("description"), moved.slot("refs")
    assert after is not None and refs is not None
    lowest = max(box.y + box.h for box in pins)
    top = text_box(0, after.y, "", "description").y
    before = text_box(0, description.y, "", "description").y
    assert top == pytest.approx(max(before, lowest + STYLE.text_gap))
    assert refs.y == after.y


@pytest.mark.parametrize("symbol_set", SETS)
@pytest.mark.parametrize("lines", LINES)
def test_a_terminal_prints_its_strip_and_its_screw_as_one_marking_over_it(
    lines: int, symbol_set: SymbolSet
) -> None:
    sym = symbols.symbol("terminal", lines, style=styled(symbol_set))
    (screw,) = [s for s in sym.slots if s.name == "screw"]
    (strip,) = [s for s in sym.slots if s.name == "strip"]
    assert (screw.x, screw.anchor, screw.into) == (sym.width / 2, "middle", None)
    assert screw.y < sym.box.y
    # The strip prints with the screw, such as "TB4-1".
    assert (strip.x, strip.y, strip.into) == (screw.x, screw.y, "screw")


@pytest.mark.parametrize("symbol_set", SETS)
@pytest.mark.parametrize("lines", LINES)
def test_a_split_terminal_prints_its_strip_over_it_and_its_screw_under_it(
    lines: int, symbol_set: SymbolSet
) -> None:
    joined = symbols.symbol("terminal", lines, style=styled(symbol_set))
    split = styled(symbol_set, terminals="split")
    sym = symbols.symbol("terminal", lines, style=split, labels=split.labels)
    # A caller that passes no texts gets the default slots, whatever its style holds.
    assert symbols.symbol("terminal", lines, style=split).slots == joined.slots
    (screw,) = [s for s in sym.slots if s.name == "screw"]
    (strip,) = [s for s in sym.slots if s.name == "strip"]
    assert (strip.x, strip.anchor, strip.into) == (sym.width / 2, "middle", None)
    assert (screw.x, screw.anchor, screw.into) == (sym.width / 2, "middle", None)
    size = STYLE.types["pin"].size
    assert strip.y < sym.box.y and screw.y - size > sym.box.y + sym.box.h
    # The references start under the screw, one line of pin text lower than under a joined terminal.
    refs, before = sym.slot("refs"), joined.slot("refs")
    assert refs is not None and before is not None
    assert refs.y - before.y == pytest.approx(size + STYLE.pin_gap)
    assert refs.y - STYLE.types["xref"].size > screw.y
    assert (sym.shapes, sym.pins) == (joined.shapes, joined.pins)


@pytest.mark.parametrize(("symbol_set", "name", "lines", "nc"), VARIANTS)
def test_each_pin_name_stands_under_its_line_outside_its_pin_or_inside_a_box(
    symbol_set: SymbolSet, name: str, lines: int, nc: bool
) -> None:
    sym = symbols.symbol(name, lines, nc, styled(symbol_set))
    inside = sym.names in BOXED
    named = {(s.pin, s.line): s for s in sym.slots if s.name == "pin" and s.pin is not None}
    # A terminal prints its strip and its screw, and no pin name.
    side = [p for p in sym.pins if p.step != WAY["bottom"] and sym.names not in UNNAMED]
    assert set(named) == {(p.name, p.line) for p in side}
    for pin in side:
        slot = named[pin.name, pin.line]
        left = pin.step == WAY["left"]
        if inside:
            assert 0 < slot.x < sym.width
            assert slot.anchor == ("start" if left else "end")
        else:
            assert slot.x < 0 if left else slot.x > sym.width
            assert slot.anchor == ("end" if left else "start")
            assert slot.y > pin.y
    middles = [s for s in sym.slots if s.name == "pin" and s.pin is None]
    if sym.names == "inside":
        # Each line of a box has a slot in the middle, for a line whose pins have one name.
        expected = [(sym.width / 2, i, "middle") for i in range(lines)]
        assert [(s.x, s.line, s.anchor) for s in middles] == expected
    elif sym.names == "cable":
        # The marking of each core stands over its line, in the middle of the capsule.
        ys = {p.line: p.y for p in sym.pins if p.name == "in"}
        assert [s.line for s in middles] == list(range(lines))
        for slot in middles:
            assert slot.x == sym.width / 2 and slot.y < ys[slot.line] and slot.anchor == "middle"
    else:
        assert middles == []


@pytest.mark.parametrize(("symbol_set", "name", "lines", "nc"), params(lambda *v: v[2] > 1))
def test_a_pin_name_keeps_line_clear_from_the_other_lines_of_its_symbol(
    symbol_set: SymbolSet, name: str, lines: int, nc: bool
) -> None:
    sym = symbols.symbol(name, lines, nc, styled(symbol_set))
    ys = sorted({pin.y for pin in sym.pins if pin.step != WAY["bottom"]})
    for slot in sym.slots:
        if slot.name != "pin":
            continue
        box = text_box(slot.x, slot.y, "8", "pin", slot.anchor)
        for line, y in enumerate(ys):
            if line != slot.line:
                assert max(box.y - y, y - (box.y + box.h)) >= STYLE.line_clear, (slot, y)


# ── The set ────────────────────────────────────────────────────────────


@pytest.mark.parametrize("symbol_set", SETS)
def test_the_variants_hold_every_symbol_that_tumbler_draws(symbol_set: SymbolSet) -> None:
    built = ferrule.build(ferrule.record(TUMBLER))
    drawn = {
        (
            symbol_set,
            glyph.symbol,
            glyph.lines,
            glyph.nc and symbols.entry(glyph.symbol, symbol_set).nc,
        )
        for page in package(built, styled(symbol_set)).pages
        for glyph in page.placed.grid.glyphs
        # A span draws a box over the rows of several parts (`symbols.spread`).
        if glyph.symbol is not None and not glyph.parts
    }
    assert drawn
    assert drawn <= set(variants())


def test_a_name_that_the_set_does_not_have_draws_a_box() -> None:
    assert symbols.entry("lmit_switch") is symbols.entry("box")
    assert symbols.symbol("lmit_switch", 2, nc=True) == symbols.symbol("box", 2)


@pytest.mark.parametrize("symbol_set", SETS)
def test_only_a_symbol_with_a_normally_closed_form_draws_one(symbol_set: SymbolSet) -> None:
    style = styled(symbol_set)
    for name, entry in symbols.SYMBOLS[symbol_set].items():
        closed = symbols.symbol(name, nc=True, style=style)
        assert (closed != symbols.symbol(name, style=style)) == entry.nc, name


@pytest.mark.parametrize("symbol_set", SETS)
def test_a_symbol_that_prints_a_rating_has_a_slot_for_it(symbol_set: SymbolSet) -> None:
    # The rating prints in the slot of the description, above the description.
    style = styled(symbol_set)
    rated = {name for name, entry in symbols.SYMBOLS[symbol_set].items() if entry.rated}
    assert {"fuse", "breaker", "overload"} <= rated
    for name in rated:
        for flow in (LEVEL, UPRIGHT):
            assert symbols.symbol(name, style=directed(style, flow)).slot("description"), name


@pytest.mark.parametrize("symbol_set", SETS)
@pytest.mark.parametrize("lines", LINES)
def test_a_symbol_that_spreads_over_rows_one_line_gap_apart_is_its_own_symbol(
    symbol_set: SymbolSet, lines: int
) -> None:
    style = styled(symbol_set)
    ys = tuple(i * style.line_gap for i in range(lines))
    for name, entry in symbols.SYMBOLS[symbol_set].items():
        if entry.spread is None:
            with pytest.raises(LookupError):
                symbols.spread(name, ys, style)
            continue
        for flow in (LEVEL, UPRIGHT):
            found = symbols.spread(name, ys, directed(style, flow))
            assert found == symbols.symbol(name, lines, style=directed(style, flow)), name


def test_place_moves_the_shapes_the_pins_and_the_slots() -> None:
    sym = symbols.symbol("coil")
    moved = symbols.place(sym, 50, 100)
    assert moved.pin("in", 0) == symbols.Pin("in", 0, 50, 100, WAY["left"])
    assert (moved.box.x, moved.box.y) == (sym.box.x + 50, sym.box.y + 100)
    assert [(s.x, s.y) for s in moved.slots] == [(s.x + 50, s.y + 100) for s in sym.slots]
    circle = next(s for s in moved.shapes if isinstance(s, Circle))
    assert (circle.cx, circle.cy) == (sym.width / 2 + 50, 100)


def test_a_symbol_has_a_slot_for_its_tag_each_pin_name_and_its_description() -> None:
    contact = symbols.symbol("contact", 2)
    pins = {(s.pin, s.line): s for s in contact.slots if s.name == "pin"}
    # A pin's name goes outside the symbol, under its line, anchored away from it.
    assert (pins["in", 1].x < 0, pins["in", 1].y > STYLE.line_gap) == (True, True)
    assert (pins["in", 1].anchor, pins["out", 1].anchor) == ("end", "start")
    # A box puts each pin's name inside.
    box = symbols.symbol("hmi")
    assert {s.name for s in box.slots} == {"tag", "port", "pin", "description", "refs"}
    assert box.names == "inside"
    # The box of a PLC card prints the address of each line too.
    card = symbols.symbol("plc_input", 2)
    assert {s.name for s in card.slots} == {"tag", "pin", "address", "refs"}
    assert [s.line for s in card.slots if s.name == "address"] == [0, 1]
    assert card.names == "card"
    # A transformer on one line is drawn as a box, but it is not a module.
    transformer = symbols.symbol("transformer")
    assert transformer.names == "outside"
    assert all(s.x < 0 or s.x > transformer.width for s in transformer.slots if s.name == "pin")


@pytest.mark.parametrize("nc", [False, True], ids=["held closed", "held open"])
def test_a_held_us_limit_switch_is_closed_when_no_and_open_when_nc(nc: bool) -> None:
    """The blade of a closed switch touches the post, and that of an open one ends clear of it."""
    style = looked("ansi")
    k = style.sizes
    shapes = symbols.symbol("limit_switch_held", 1, nc, style).shapes
    blade = next(s for s in shapes if isinstance(s, Line) and s.y1 != s.y2)
    post = (style.sizes.width / 2 + k.post, 0.0)
    off = nearest(*post, (blade.x1, blade.y1), (blade.x2, blade.y2)) - k.post_radius
    assert off > style.pens.symbol.width if nc else abs(off) < 1e-6


MOVED_BY: dict[str, Literal["person", "machine"]] = {
    **dict.fromkeys(("pushbutton", "maintained_pushbutton", "mushroom", "foot_switch"), "person"),
    **{
        f"selector{way}{end}": "person"
        for way in ("", "_left", "_right")
        for end in ("", "_closed")
    },
    **dict.fromkeys(("limit_switch", "limit_switch_held", "float_switch"), "machine"),
    **dict.fromkeys(("pressure_switch", "flow_switch", "temp_switch"), "machine"),
    **dict.fromkeys(("speed_switch", "prox", "overload_contact"), "machine"),
    **dict.fromkeys(("on_delay_contact", "off_delay_contact"), "machine"),
    # A coil moves this one. Its arc says that it is a main contact.
    "power_contact": "machine",
}
"""Who operates each contact that has a mark: a person, or the machine or the process (docs/symbols.md)."""

ELSEWHERE: dict[tuple[SymbolSet, str, bool], str] = {
    **{("ansi", "prox", nc): "The diamond stands around the contact." for nc in (False, True)},
    **{("iec", "prox", nc): "The third wire of a sensor starts at it." for nc in (False, True)},
    **{("ansi", "speed_switch", nc): "The rod runs through the blade." for nc in (False, True)},
}
"""Each contact whose mark is not on the side of the rule, as (set, symbol, normally closed), with the reason."""


@pytest.mark.parametrize("preset", ["us", "iec"])
def test_the_side_of_the_mark_on_a_contact_says_who_operates_it(preset: str) -> None:
    style = directed(PRESETS[preset], LEVEL)
    drawings = symbols.SYMBOLS[style.symbol_set]
    plain = [symbols.symbol("contact", 1, nc, style).shapes for nc in (False, True)]
    marked = {n for n, each in drawings.items() if each.nc and each is not drawings["contact"]}
    assert marked <= MOVED_BY.keys(), "add the symbol to MOVED_BY, and say who operates it"
    for name, nc in itertools.product(sorted(marked), (False, True)):
        shapes = symbols.symbol(name, 1, nc, style).shapes
        mark = symbols.ink([s for s in shapes if not any(s in each for each in plain)], style)
        # A mark stands on the side to which its ink reaches further from the line.
        over, under = -mark.y, mark.y + mark.h
        if name.startswith("limit_switch"):
            # The wedge moves with the blade, so its side is the side of the blade that it is on.
            (wedge,) = [s.points for s in shapes if isinstance(s, Polyline)]
            hinge, tip, foot = wedge
            assert any((s.x1, s.y1) == hinge for s in shapes if isinstance(s, Line))
            blade = hinge[1] + (tip[0] - hinge[0]) * (foot[1] - hinge[1]) / (foot[0] - hinge[0])
            over, under = blade - tip[1], tip[1] - blade
        above = preset == "iec" or MOVED_BY[name] == "person"
        right = over > under + 1e-9 if above else under > over + 1e-9
        assert right != ((style.symbol_set, name, nc) in ELSEWHERE), (name, nc, over, under)


@pytest.mark.parametrize("nc", [False, True])
def test_a_held_iec_limit_switch_is_drawn_as_an_ordinary_one(nc: bool) -> None:
    style = PRESETS["iec"]
    held, plain = (symbols.symbol(f"limit_switch{end}", 1, nc, style) for end in ("_held", ""))
    assert held.shapes == plain.shapes


@pytest.mark.parametrize("nc", [False, True])
@pytest.mark.parametrize("name", ["foot_switch", "pushbutton", "selector", "temp_switch", "prox"])
def test_the_link_of_an_iec_head_has_two_dashes_wherever_it_stands(name: str, nc: bool) -> None:
    style = PRESETS["iec"]
    shapes = symbols.symbol(name, 1, nc, style).shapes
    (link,) = [s for s in shapes if isinstance(s, Line) and s.role == "link"]
    dash = style.pens.link.dash
    assert dash is not None
    # A link of two dash lengths is at the limit where the page draws one dash or two.
    assert 2.1 * dash < math.dist((link.x1, link.y1), (link.x2, link.y2)) < 3.9 * dash


@pytest.mark.parametrize("symbol_set", SETS)
def test_the_arrow_of_a_potentiometer_touches_the_middle_of_its_resistor(
    symbol_set: SymbolSet,
) -> None:
    style = looked(symbol_set)
    drawing = symbols.symbol("potentiometer", 2, False, style)
    (head,) = [s for s in drawing.shapes if isinstance(s, Polygon)]
    tip = min(head.points, key=lambda point: point[1])
    resistor = symbols.symbol("resistor", 1, False, style)
    (body,) = [s for s in resistor.shapes if isinstance(s, Rect)]
    assert tip == pytest.approx((style.sizes.width / 2, body.y + body.h))


@pytest.mark.parametrize("lines", [1, 2, 3])
def test_a_motor_has_an_earth_pin_under_its_ring_and_a_coil_has_none(lines: int) -> None:
    motor = symbols.symbol("motor", lines)
    assert motor.earth is not None and motor.pin("earth", 0) is not None
    # The description goes right of the ring, where a motor has no pin.
    described = motor.earth.description
    assert described is not None and described.x > motor.box.x + motor.box.w
    for name in ("coil", "contact"):
        assert symbols.symbol(name).earth is None
        assert symbols.symbol(name).pin("earth", 0) is None


def test_a_box_with_an_earth_stub_has_its_description_beside_the_stub_on_both_paths(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A symbol of a type's own can be a box with an earth pin, such as a drive with PE. Its
    # description moves clear of the stub, as at a motor.
    def draw(lines: int, nc: bool, style: Style) -> Drawing:
        box = symbols.entry("box").draw(lines, nc, style)
        motor = symbols.entry("motor").draw(lines, nc, style)
        return replace(box, pins=(*box.pins, motor.pins[-1]), leads=motor.leads)

    earthed = {**symbols.ANSI, "drive": Entry(draw, per_line=False)}
    sets = MappingProxyType({**symbols.SYMBOLS, "earthed": MappingProxyType(earthed)})
    monkeypatch.setattr(symbols, "SYMBOLS", sets)
    style = replace(STYLE, symbol_set=cast(SymbolSet, "earthed"))
    level = symbols.symbol("drive", style=style)
    upright = symbols.symbol("drive", style=directed(style, UPRIGHT))
    assert contract(level) == contract(upright)
    for sym in (level, upright):
        assert sym.earth is not None and sym.earth.description is not None
        assert "description" in {slot.name for slot in sym.slots_at("earth")}


def test_a_prox_on_one_line_has_a_return_pin_and_on_two_lines_none() -> None:
    one, two = symbols.symbol("prox", 1), symbols.symbol("prox", 2)
    assert one.ret is not None and one.ret.name is not None
    assert two.ret is None and two.pin("return", 0) is None


# ── The registry and the two paths ─────────────────────────────────────

REQUIRED: dict[str, set[str]] = {
    "outside": {"tag", "description", "refs", "pin"},
    "inside": {"tag", "port", "description", "refs", "pin"},
    "card": {"tag", "refs", "pin", "address"},
    "marking": {"refs", "strip", "screw"},
    "cable": {"cable", "description", "refs", "pin"},
}
"""The slots of a symbol of every set, by where it prints its pins' names, on a level path and on an upright path.

A symbol has a slot for each text that a sheet prints with it, and no other.
A selector switch has the slots of `SELECTED` too.
"""

SELECTED = {"position", "spring"}
"""The slots that only the contact of a selector switch has."""


def required(name: str, sym: Symbol) -> set[str]:
    """Return the slots of symbol *name*, which a set draws as *sym*."""
    turned = name.startswith("selector") and sym.names == "outside"
    return REQUIRED[sym.names] | (SELECTED if turned else set())


def boxed(name: str, style: Style) -> bool:
    """Say whether the set of *style* draws symbol *name* as a box, with each pin's name inside."""
    return symbols.symbol(name, style=style).names in BOXED


FLIPPED: dict[str, Entry] = {
    name: symbols.entry("coil") if boxed(name, STYLE) else symbols.entry("plc_input")
    for name in symbols.ANSI
}
"""A second set for the tests: each ANSI symbol drawn as a box is a coil, and each other symbol a box."""


def use_flipped(monkeypatch: pytest.MonkeyPatch) -> Style:
    """List the set `FLIPPED` beside the ANSI set for one test, and return a style that draws with it."""
    sets = MappingProxyType({**symbols.SYMBOLS, "flipped": MappingProxyType(FLIPPED)})
    monkeypatch.setattr(symbols, "SYMBOLS", sets)
    return replace(STYLE, symbol_set=cast(SymbolSet, "flipped"))


@pytest.fixture
def flipped(monkeypatch: pytest.MonkeyPatch) -> Style:
    return use_flipped(monkeypatch)


def contract(sym: Symbol) -> tuple[object, ...]:
    """Return what both paths agree on: the pins, the slots and the stubs' slots."""

    def stub(found: Stub | None) -> object:
        if found is None:
            return None
        named = (found.description, found.refs, found.name)
        return sorted(slot.name for slot in named if slot is not None)

    return (
        sorted((p.name, p.line) for p in sym.pins),
        sorted((s.name, s.pin or "", s.line) for s in sym.slots),
        stub(sym.earth),
        stub(sym.ret),
    )


def test_every_set_lists_the_same_symbols() -> None:
    for set_name, entries in symbols.SYMBOLS.items():
        assert set(entries) == NAMES, set_name


def test_the_sets_are_read_only_so_a_drawn_symbol_matches_its_entry() -> None:
    with pytest.raises(TypeError):
        symbols.SYMBOLS["ansi"]["coil"] = symbols.entry("plc_input")  # ty: ignore[invalid-assignment]
    with pytest.raises(TypeError):
        symbols.SYMBOLS["iec"] = {}  # ty: ignore[invalid-assignment]


FLIPPED_VARIANTS = [
    pytest.param(
        "flipped", *case.values[1:], id=f"flipped-{case.id[len('ansi-') :]}", marks=case.marks
    )
    for case in params(lambda symbol_set, name, lines, nc: symbol_set == "ansi")
]
"""The cases of the set `FLIPPED`: the names, lines and forms of the ANSI set."""


@pytest.mark.parametrize(("symbol_set", "name", "lines", "nc"), VARIANTS + FLIPPED_VARIANTS)
def test_every_symbol_of_every_set_has_the_same_pins_and_slots_on_both_paths(
    symbol_set: str, name: str, lines: int, nc: bool, monkeypatch: pytest.MonkeyPatch
) -> None:
    if symbol_set == "flipped":
        style = use_flipped(monkeypatch)
    else:
        style = styled(cast(SymbolSet, symbol_set))
    level = symbols.symbol(name, lines, nc, style)
    upright = symbols.symbol(name, lines, nc, directed(style, UPRIGHT))
    assert contract(level) == contract(upright)
    for sym in (level, upright):
        assert {slot.name for slot in sym.slots} == required(name, sym)


def test_the_style_picks_the_set_that_draws_each_symbol(flipped: Style) -> None:
    for name in NAMES:
        assert boxed(name, flipped) != boxed(name, STYLE), name


@pytest.mark.parametrize("symbol_set", [*SETS, "flipped"])
def test_a_symbol_spreads_over_the_rows_of_a_span_only_when_it_draws_as_a_box(
    symbol_set: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Only a part whose symbol draws as a box joins a span. A cable's
    # capsule spreads over the rows of its cores too.
    if symbol_set == "flipped":
        style = use_flipped(monkeypatch)
    else:
        style = styled(cast(SymbolSet, symbol_set))
    for name, entry in symbols.SYMBOLS[style.symbol_set].items():
        spanned = boxed(name, style) or symbols.symbol(name, style=style).names == "cable"
        assert (entry.spread is not None) == spanned, name
        assert spreads(name, style) == spanned, name


def test_the_flipped_set_spreads_the_symbols_that_it_draws_as_a_box(flipped: Style) -> None:
    # The flipped set draws a limit switch as a box and a PLC input as a coil.
    assert (spreads("limit_switch", flipped), spreads("plc_input", flipped)) == (True, False)
    assert (spreads("limit_switch", STYLE), spreads("plc_input", STYLE)) == (False, True)


def swapped(x: float, y: float) -> tuple[float, float]:
    return y, x


def ink_points(shape: Shape) -> list[tuple[float, float]]:
    """Return points that the ink of *shape* passes through: its ends, and points on a curve."""
    match shape:
        case Line():
            return [(shape.x1, shape.y1), (shape.x2, shape.y2)]
        case Polyline() | Polygon():
            return list(shape.points)
        case Circle():
            return [(shape.cx + shape.r, shape.cy), (shape.cx, shape.cy - shape.r)]
        case Arc():
            return [
                (
                    shape.cx + shape.r * math.cos(math.radians(a)),
                    shape.cy + shape.r * math.sin(math.radians(a)),
                )
                for a in (shape.start, (shape.start + shape.end) / 2, shape.end)
            ]
        case Rect():
            return [(shape.x, shape.y), (shape.x + shape.w, shape.y + shape.h)]
        case Text():
            return []


@pytest.mark.parametrize(("symbol_set", "name", "lines", "nc"), VARIANTS)
def test_an_upright_symbol_is_the_level_symbol_with_x_and_y_swapped(
    symbol_set: SymbolSet, name: str, lines: int, nc: bool
) -> None:
    level = symbols.symbol(name, lines, nc, styled(symbol_set))
    upright = symbols.symbol(name, lines, nc, directed(styled(symbol_set), UPRIGHT))
    assert upright.width == level.width
    expected = [replace(p, x=p.y, y=p.x, step=p.step[::-1]) for p in level.pins]
    assert same(list(upright.pins), expected)
    if level.names == "cable":
        # The capsule has the size of its texts, which are level on both pages. `test_cablesheet.py`
        # checks its size in each direction.
        cores, turned = (
            [s for s in sym.shapes if isinstance(s, Line) and s.role == "symbol"]
            for sym in (level, upright)
        )
        assert len(cores) == lines
        assert [(s.x1, s.y1, s.x2, s.y2) for s in turned] == [
            (*swapped(s.x1, s.y1), *swapped(s.x2, s.y2)) for s in cores
        ]
        return
    box = level.box
    assert same(upright.box, replace(box, x=box.y, y=box.x, w=box.h, h=box.w))
    for a, b in zip(level.shapes, upright.shapes, strict=True):
        assert type(a) is type(b) and a.role == b.role
        for x, y in ink_points(a):
            assert touches(b, *swapped(x, y)), (a, b)
    for a, b in ((level.earth, upright.earth), (level.ret, upright.ret)):
        assert (a is None) == (b is None)
        if a is not None and b is not None:
            lead = a.lead
            assert same(b.lead, replace(lead, x1=lead.y1, y1=lead.x1, x2=lead.y2, y2=lead.x2))


def test_the_mark_of_a_motor_stays_in_the_middle_of_its_ring_upright() -> None:
    level, upright = (
        symbols.symbol("motor"),
        symbols.symbol("motor", style=directed(STYLE, UPRIGHT)),
    )
    (a,) = [s for s in level.shapes if isinstance(s, Text)]
    (b,) = [s for s in upright.shapes if isinstance(s, Text)]
    third = STYLE.types["mark"].size / 3
    assert (a.anchor, b.anchor, b.text) == ("middle", "middle", "M")
    assert same((b.x, b.y - third), swapped(a.x, a.y - third))


STACKED = ("tag", "spring", "port", "cable", "description", "refs")
"""The slots of the stack of an upright symbol, from the top down.

A symbol has "tag" or "cable", and a box has "port" too.
"""


@pytest.mark.parametrize(("symbol_set", "name", "lines", "nc"), VARIANTS)
def test_upright_the_tag_the_description_and_the_references_stack_left_of_the_ink(
    symbol_set: SymbolSet, name: str, lines: int, nc: bool
) -> None:
    sym = symbols.symbol(name, lines, nc, directed(styled(symbol_set), UPRIGHT))
    stack = {s.name: s for s in sym.slots if s.name in STACKED}
    # Each slot of the stack follows the slot above it that the symbol has.
    order = [s.name for s in sym.slots if s.name in stack]
    assert [stack[n].after for n in order] == [None, *order[:-1]]
    assert order == [n for n in STACKED if n in stack]
    for slot in stack.values():
        # Right-aligned to the line: each text ends left of the ink, and more lines go down.
        assert (slot.anchor, slot.grow) == ("end", "down")
        assert slot.x < sym.box.x and sym.box.y < slot.y
    for stub in (sym.earth, sym.ret):
        if stub is not None:
            # A stub leaves the right side, so the stack stays where it is.
            assert (stub.description, stub.refs) == (stack.get("description"), stack["refs"])


SIDES = pytest.mark.parametrize("side", ["left", "right"])
"""Each value of `Style.labels.upright_pins`."""

TURNS = {"turned": True, "level": False}
"""Each value of `along` for the pin names, by its id. The presets keep them level, and a file can turn them."""

TURNED = pytest.mark.parametrize("along", TURNS.values(), ids=TURNS)


def upright_style(symbol_set: SymbolSet, along: bool, **texts: str) -> Style:
    """Return `styled()` for upright pages, whose pin names read along their lines when *along* is True."""
    return directed(reading(styled(symbol_set, **texts), pin=along), UPRIGHT)


def pin_names(sym: Symbol) -> tuple[dict[tuple[str, int], Slot], list[Pin]]:
    """Return the slot of the name of each pin of an upright symbol, and those pins."""
    named = {(s.pin, s.line): s for s in sym.slots if s.name == "pin" and s.pin is not None}
    # A terminal prints its strip and its screw, and no pin name.
    ends = [
        p for p in sym.pins if p.step in (WAY["top"], WAY["bottom"]) and sym.names not in UNNAMED
    ]
    assert set(named) == {(p.name, p.line) for p in ends}
    return cast(Any, named), ends


@pytest.mark.parametrize(
    ("symbol_set", "name", "lines", "nc", "side"),
    params(ANY, {"left": "left", "right": "right"}),
)
def test_upright_pin_names_read_along_their_lines(
    symbol_set: SymbolSet, name: str, lines: int, nc: bool, side: str
) -> None:
    """A name reads from the bottom up. It starts or ends at its pin, clear of the line that it is about."""
    style = upright_style(symbol_set, True, upright_pins=side)
    sym = symbols.symbol(name, lines, nc, style, style.labels)
    named, ends = pin_names(sym)
    assert {s.angle for s in sym.slots if s.name == "pin"} <= {-90}
    # The middle of a text is a third of its size over its baseline, which is left of it here.
    third = style.types["pin"].size / 3
    if sym.names == "inside":
        # A one-ended box, such as a drive input, uses its middle slots.
        for slot in sym.slots:
            if slot.name == "pin" and slot.pin is None:
                assert slot.anchor == "middle" and slot.x == named["in", slot.line].x
    for pin in ends:
        slot = named[pin.name, pin.line]
        box = text_box(slot.x, slot.y, "2T1/L1", "pin", slot.anchor, style, slot.angle)
        top = pin.step == WAY["top"]
        if sym.names in BOXED:
            # Nothing runs through the box. Keep the name on its wire with either setting.
            assert slot.x == pytest.approx(pin.x + third)
            # The name stands inside the box, and it reads away from its pin.
            assert slot.anchor == ("end" if top else "start")
            assert box.y > pin.y if top else box.y + box.h < pin.y
            continue
        # Beside the line, on the side of the setting.
        if side == "left":
            assert box.x + box.w == pytest.approx(pin.x - style.pin_gap)
        else:
            assert box.x == pytest.approx(pin.x + style.pin_gap)
        # Outside the symbol: over pin "in", and under pin "out".
        assert slot.anchor == ("start" if top else "end")
        if top:
            assert box.y + box.h == pytest.approx(pin.y - style.pin_gap)
        else:
            assert box.y == pytest.approx(pin.y + style.pin_gap)


@pytest.mark.parametrize(
    ("symbol_set", "name", "lines", "nc", "side"),
    params(ANY, {"left": "left", "right": "right"}),
)
def test_level_pin_names_of_an_upright_symbol_center_in_boxes_and_stand_beside_exposed_pins(
    symbol_set: SymbolSet, name: str, lines: int, nc: bool, side: str
) -> None:
    style = upright_style(symbol_set, False, upright_pins=side)
    sym = symbols.symbol(name, lines, nc, style, style.labels)
    named, ends = pin_names(sym)
    assert {s.angle for s in sym.slots if s.name == "pin"} <= {0}
    size = STYLE.types["pin"].size
    # A one-ended box, such as a drive input, uses its middle slots.
    if sym.names == "inside":
        for slot in sym.slots:
            if slot.name == "pin" and slot.pin is None:
                assert slot.anchor == "middle" and slot.x == named["in", slot.line].x
    for pin in ends:
        slot = named[pin.name, pin.line]
        top = pin.step == WAY["top"]
        if sym.names in BOXED:
            # Nothing runs through the box. Keep the name on its wire with either setting.
            assert slot.anchor == "middle" and slot.x == pin.x
            assert pin.y < slot.y - size if top else slot.y < pin.y
            assert sym.box.y < slot.y - size and slot.y < sym.box.y + sym.box.h
            continue
        if side == "left":
            assert slot.anchor == "end" and slot.x < pin.x
        else:
            assert slot.anchor == "start" and slot.x > pin.x
        # Outside the symbol: over pin "in", and under pin "out".
        assert slot.y < pin.y if top else slot.y - size > pin.y


def test_the_default_style_prints_upright_pin_names_level_and_on_the_left() -> None:
    assert STYLE.labels.upright_pins == "left"
    slots = symbols.symbol("contact", style=directed(STYLE, UPRIGHT)).slots
    assert {(s.anchor, s.angle) for s in slots if s.name == "pin"} == {("end", 0)}
    turned = symbols.symbol("contact", style=upright_style("ansi", True)).slots
    names = {s.pin: s for s in turned if s.name == "pin"}
    assert {pin: (s.anchor, s.angle) for pin, s in names.items()} == {
        "in": ("start", -90),
        "out": ("end", -90),
    }
    assert all(s.x < 0 for s in names.values())


@pytest.mark.parametrize(
    ("symbol_set", "name", "lines", "nc", "side", "along"),
    params(ANY, {"left": "left", "right": "right"}, TURNS),
)
def test_upright_the_stack_stands_clear_of_the_pin_names_on_its_side(
    symbol_set: SymbolSet, name: str, lines: int, nc: bool, side: str, along: bool
) -> None:
    """The stack names the pin slots only when the pin names stand between the stack and the symbol.

    `cleared()` then moves the stack left of them. The names of a box stand
    inside it, so its stack names no slot on either side. A terminal
    prints no pin name. Its stack names the screw when that text is turned,
    because it then reaches past the first lines of the stack.
    """
    style = upright_style(symbol_set, along, upright_pins=side)
    sym = symbols.symbol(name, lines, nc, style, style.labels)
    stack = [s for s in sym.slots if s.name in STACKED]
    named = sym.names in ("outside", "cable")
    assert {s.clear for s in sym.slots if s not in stack} == {()}
    words = ("position",) if any(s.name == "position" for s in sym.slots) else ()
    beside = ("pin",) if named else ("screw",) if sym.names == "marking" and along else ()
    assert {s.clear for s in stack} == {(beside if side == "left" else ()) + words}
    wide = [
        text_box(s.x, s.y, "2T1/L1", s.font, s.anchor, style, s.angle)
        for s in sym.slots
        if s.name == "pin"
    ]
    assert bool(wide) == (sym.names != "marking")
    moved = sym.cleared({"pin": wide})
    if side == "right" or not named:
        assert moved == sym
        return
    # A level name can read as one text with the tag, so it stands further from it.
    edge = min(box.x for box in wide) - (style.text_gap if along else style.label_gap)
    for before, after in zip(sym.slots, moved.slots, strict=True):
        if before in stack:
            assert after == replace(before, x=min(before.x, edge))
        else:
            assert after == before
    kept = {s.name: s for s in moved.slots}
    for found, was in ((moved.earth, sym.earth), (moved.ret, sym.ret)):
        assert (found is None) == (was is None)
        if found is not None:
            assert (found.description, found.refs) == (kept.get("description"), kept["refs"])
    # With no pin name on the page, no slot moves.
    assert sym.cleared({}) == sym
    # Only a slot that is anchored at its end has a `clear`.
    assert {s.anchor for s in stack} == {"end"}
    other = replace(sym, slots=(replace(stack[0], anchor="start"), *sym.slots[1:]))
    if side == "left":
        with pytest.raises(AssertionError):
            other.cleared({"pin": wide})


@SIDES
@TURNED
@pytest.mark.parametrize("symbol_set", SETS)
@pytest.mark.parametrize("lines", LINES)
def test_upright_a_terminal_prints_one_text_on_the_side_of_the_pin_names(
    lines: int, symbol_set: SymbolSet, along: bool, side: str
) -> None:
    style = upright_style(symbol_set, along, upright_pins=side)
    sym = symbols.symbol("terminal", lines, style=style, labels=style.labels)
    (strip,) = [s for s in sym.slots if s.name == "strip"]
    (screw,) = [s for s in sym.slots if s.name == "screw"]
    # The strip prints with the screw, such as "TB4-1".
    assert screw.into is None and strip == replace(screw, name="strip", into="screw")
    # The stack of a terminal holds only its references.
    refs = sym.slot("refs")
    assert refs is not None
    assert refs.clear == (("screw",) if along and side == "left" else ())
    if along:
        # The text is centered on the terminal and reads along the line. The references start
        # level with the terminal, clear of the text.
        assert (screw.anchor, screw.angle, screw.y) == ("middle", -90, sym.width / 2)
        box = text_box(screw.x, screw.y, "TB4-1", "pin", screw.anchor, style, screw.angle)
        assert refs.y - style.types["xref"].size == pytest.approx(sym.box.y)
        (moved,) = [s for s in sym.cleared({"screw": [box]}, style).slots if s.name == "refs"]
        if side == "left":
            assert box.x + box.w == pytest.approx(sym.box.x - style.pin_gap)
            assert moved.x == pytest.approx(min(refs.x, box.x - style.text_gap))
        else:
            assert box.x == pytest.approx(sym.box.x + sym.box.w + style.pin_gap)
            assert moved == refs
        return
    # A level text stands over the references, so they name no slot to stand clear of.
    if side == "left":
        assert screw.anchor == "end" and screw.x < sym.box.x
        # The stack starts under the text.
        assert refs.y - STYLE.types["xref"].size > screw.y
    else:
        assert screw.anchor == "start" and screw.x > sym.box.x + sym.box.w
        assert refs.y - STYLE.types["xref"].size == pytest.approx(sym.box.y)


@SIDES
@TURNED
@pytest.mark.parametrize("symbol_set", SETS)
@pytest.mark.parametrize("lines", LINES)
def test_upright_a_split_terminal_has_its_strip_left_and_its_screw_right(
    lines: int, symbol_set: SymbolSet, along: bool, side: str
) -> None:
    """The strip names a part, so it stays level. The screw is a point on the line, so it turns."""
    style = upright_style(symbol_set, along, terminals="split", upright_pins=side)
    sym = symbols.symbol("terminal", lines, style=style, labels=style.labels)
    (strip,) = [s for s in sym.slots if s.name == "strip"]
    (screw,) = [s for s in sym.slots if s.name == "screw"]
    assert (strip.anchor, strip.into, strip.angle, screw.into) == ("end", None, 0, None)
    # Both are centered on the terminal along the line.
    middle = sym.width / 2
    assert strip.y == pytest.approx(middle + style.types["pin"].size / 3)
    if along:
        assert (screw.anchor, screw.angle, screw.y) == ("middle", -90, middle)
        box = text_box(screw.x, screw.y, "12", "pin", screw.anchor, style, screw.angle)
        assert box.x == pytest.approx(sym.box.x + sym.box.w + style.pin_gap)
    else:
        assert (screw.anchor, screw.angle, screw.y) == ("start", 0, strip.y)
    assert strip.x < sym.box.x and screw.x > sym.box.x + sym.box.w
    refs = sym.slot("refs")
    assert refs is not None and refs.y - STYLE.types["xref"].size > strip.y


@pytest.mark.parametrize("nc", [False, True])
@pytest.mark.parametrize("symbol_set", SETS)
def test_upright_the_name_of_a_return_stands_right_of_the_end_of_its_stub(
    symbol_set: SymbolSet, nc: bool
) -> None:
    sym = symbols.symbol("prox", nc=nc, style=directed(styled(symbol_set), UPRIGHT))
    pin = sym.pin("return", 0)
    assert pin is not None and pin.step == WAY["right"] and sym.ret is not None
    name = sym.ret.name
    assert name is not None and (name.name, name.anchor) == ("rail", "start")
    assert name.x > pin.x + STYLE.earth_stub


@pytest.mark.parametrize("symbol_set", SETS)
def test_the_references_follow_the_lines_of_the_slots_above_them(symbol_set: SymbolSet) -> None:
    style = styled(symbol_set)
    step = STYLE.types["description"].size + STYLE.text_gap
    coil = symbols.symbol("coil", style=style)
    refs = coil.slot("refs")
    assert refs is not None
    assert coil.baseline(refs, {"description": 2}) == refs.y + 2 * step
    # Upright, the references follow the tag and the description.
    upright = symbols.symbol("coil", style=directed(style, UPRIGHT))
    refs = upright.slot("refs")
    assert refs is not None
    tag = STYLE.types["tag"].size + STYLE.text_gap
    found = upright.baseline(refs, {"tag": 1, "description": 2})
    assert found == pytest.approx(refs.y + tag + 2 * step)


def test_a_stub_moves_the_description_and_the_references() -> None:
    motor = symbols.symbol("motor")
    assert motor.earth is not None
    moved = [s for s in motor.slots_for(motor.earth) if s.name in ("description", "refs")]
    assert moved == [motor.earth.description, motor.earth.refs]
    assert motor.slots_for(None) == motor.slots


@pytest.mark.parametrize(("dx", "dy"), [(0, 1), (0, -1), (1, 0), (-1, 0)])
def test_the_earth_mark_is_three_bars_across_its_stub_each_shorter(dx: int, dy: int) -> None:
    bars = symbols.earth_mark(10, 20, STYLE, dx, dy)
    assert len(bars) == 3
    half, step = STYLE.earth_half, STYLE.earth_step
    for i, bar in enumerate(bars):
        assert isinstance(bar, Line)
        # Across the stub, i steps on from its end, and `earth_step` shorter at each end.
        middle = ((bar.x1 + bar.x2) / 2, (bar.y1 + bar.y2) / 2)
        assert same(middle, (10 + dx * i * step, 20 + dy * i * step))
        assert same(math.hypot(bar.x2 - bar.x1, bar.y2 - bar.y1), 2 * (half - i * step))
        assert same((bar.x2 - bar.x1) * dx + (bar.y2 - bar.y1) * dy, 0)


def test_a_symbol_is_drawn_once_for_each_style() -> None:
    # The style is frozen and hashable, so an equal style finds the symbol already drawn.
    first = symbols.symbol("coil", 2, False, STYLE)
    assert symbols.symbol("coil", 2, False, replace(STYLE)) is first


SAMPLES = {
    "tag": "CR10",
    "cable": "W10",
    "description": "Door open",
    "refs": "4.12",
    "pin": "13",
    "address": "X001",
    "position": "HAND",
    "spring": "spring return from HAND",
    "strip": "TB10",
    "screw": "12",
    "rail": "0V",
}
"""A text of a usual length for each slot."""


def filled(sym: Symbol, stub: Stub | None) -> list[tuple[Slot, Any]]:
    """Return each slot of *sym* that prints, with *stub*, and the box of its sample text.

    A slot that stands clear of the names of the pins, of a screw or of the positions
    (`Slot.clear`) is where `Symbol.cleared()` moves it for the sample
    texts. A slot beside its tag starts past the end of it. The symbol
    has a slot only for each text that it prints. So a terminal prints
    its strip and its screw, and no tag, pin name or description. Every
    symbol prints its references.
    """
    between = {
        name: [
            text_box(slot.x, slot.y, SAMPLES[name], slot.font, slot.anchor, STYLE, slot.angle)
            for slot in sym.slots_for(stub)
            if slot.name == name
        ]
        for name in ("pin", "screw", "position", "description", "refs")
    }
    moved = sym.cleared(cast(Any, between))
    if stub is not None:
        stub = moved.earth if stub == sym.earth else moved.ret
    sym = moved
    slots = sym.slots_for(stub)
    named = any(s.name == "pin" and s.pin is not None for s in slots)
    one: dict[Any, int] = {s.name: 1 for s in slots if s.name != "port"}
    found = []
    for slot in slots:
        if slot.name == "port":
            # A box prints this text in place of its tag.
            continue
        if slot.name == "address" and slot.line:
            # A part has one address, on its first line. In a span each line is a part of its
            # own, and the page leaves room for the addresses between the lines.
            continue
        if slot.into is not None or (slot.name == "pin" and slot.pin is None and named):
            # The strip of a level terminal prints in its screw. The middle of a line of a
            # box holds a name in place of the names of its two pins.
            continue
        y = sym.baseline(slot, one)
        x = slot.x
        if slot.beside:
            assert (slot.name, slot.after) == ("spring", "tag")
            x += text_width(SAMPLES["tag"], "tag") / 2 + STYLE.label_gap
        text = SAMPLES[slot.name]
        found.append((slot, text_box(x, y, text, slot.font, slot.anchor, STYLE, slot.angle)))
    return found


TEXTS: tuple[dict[str, str], ...] = (
    {},
    {"upright_pins": "right"},
    {"terminals": "split"},
    {"terminals": "split", "upright_pins": "right"},
)
"""The text settings that change where a slot stands."""

READS: dict[str, tuple[Flow, bool]] = {
    "level": (LEVEL, True),
    "upright": (UPRIGHT, True),
    "upright-level-names": (UPRIGHT, False),
}
"""Each way that a page runs, and whether its pin names read along an upright line."""


@pytest.mark.parametrize(
    ("symbol_set", "name", "lines", "nc", "reads", "texts"),
    params(
        ANY,
        READS,
        {" ".join(texts.values()) or "default": texts for texts in TEXTS},
    ),
)
def test_no_two_slots_of_a_symbol_overlap_when_each_prints(
    symbol_set: SymbolSet,
    name: str,
    lines: int,
    nc: bool,
    reads: tuple[Flow, bool],
    texts: dict[str, str],
) -> None:
    flow, along = reads
    style = directed(reading(styled(symbol_set, **texts), pin=along), flow)
    sym = symbols.symbol(name, lines, nc, style, style.labels)
    if sym.names == "card":
        # A page draws a card as long as its texts need.
        name_box, address_box = (
            flow.spans(text_box(0, 0, SAMPLES[slot.name], slot.font, "start", style, slot.angle))
            for slot in (sym.slot("pin"), sym.slot("address"))
            if slot is not None
        )
        one, address = name_box[1] - name_box[0], address_box[1] - address_box[0]
        length = LABELS[flow].card_length(one, one, address, style)
        style = replace(style, symbols=replace(style.symbols, width=math.ceil(length / style.grid)))
        sym = symbols.symbol(name, lines, nc, style, style.labels)
    for stub in (None, sym.earth, sym.ret):
        if stub is None and sym.slots_for(stub) != sym.slots:
            continue
        for (a, box_a), (b, box_b) in itertools.combinations(filled(sym, stub), 2):
            apart = (
                box_a.x + box_a.w <= box_b.x
                or box_b.x + box_b.w <= box_a.x
                or box_a.y + box_a.h <= box_b.y
                or box_b.y + box_b.h <= box_a.y
            )
            assert apart, (a, b)


# ── Stubs and names ───────────────────────────────────────────────────


def test_the_earth_mark_has_its_size_in_grid_units() -> None:
    reach, half = STYLE.earth_extent
    assert (reach, half) == (2 * STYLE.earth_step, STYLE.earth_half)
    wide = replace(STYLE, pitch=replace(STYLE.pitch, unit=2 * STYLE.pitch.unit))
    assert wide.earth_extent == (2 * reach, 2 * half)
    bars = [s for s in symbols.earth_mark(0, 0, STYLE, 1, 0) if isinstance(s, Line)]
    assert max(s.x1 for s in bars) == pytest.approx(reach)
    assert max(abs(s.y1) for s in bars) == pytest.approx(half)


@pytest.mark.parametrize("symbol_set", SETS)
@pytest.mark.parametrize("flow", [LEVEL, UPRIGHT], ids=["level", "upright"])
def test_a_stub_has_a_slot_for_the_names_of_its_pins_and_an_earth_stub_one_beside_its_mark(
    flow: Flow, symbol_set: SymbolSet
) -> None:
    style = styled(symbol_set)
    motor = symbols.symbol("motor", 3, style=directed(style, flow))
    assert motor.earth is not None and motor.earth.pin is not None and motor.earth.mark is not None
    pin = motor.pin("earth", 0)
    assert pin is not None
    assert (motor.earth.pin.name, motor.earth.pin.pin) == ("pin", "earth")
    assert motor.earth.mark.name == "rail"
    reach, half = style.earth_extent
    dx, dy = (0, 1) if pin.step == WAY["bottom"] else (1, 0)
    end = pin.x + dx * style.earth_stub, pin.y + dy * style.earth_stub
    mark = symbols.ink(symbols.earth_mark(*end, style, dx, dy), style)
    for slot in (motor.earth.pin, motor.earth.mark):
        box = text_box(slot.x, slot.y, "PE", slot.font, slot.anchor, style)
        assert not (
            box.x < mark.x + mark.w
            and mark.x < box.x + box.w
            and box.y < mark.y + mark.h
            and mark.y < box.y + box.h
        )
    for nc in (False, True):
        prox = symbols.symbol("prox", 1, nc, directed(style, flow))
        assert prox.ret is not None and prox.ret.pin is not None and prox.ret.mark is None
        assert prox.ret.pin.pin == "return"


@pytest.mark.parametrize("symbol_set", SETS)
def test_stubs_names_the_stubs_that_a_symbol_has_a_pin_for(symbol_set: SymbolSet) -> None:
    style = styled(symbol_set)
    assert symbols.stubs("motor", 3, style) == {"earth"}
    assert symbols.stubs("prox", 1, style) == {"return"}
    assert symbols.stubs("contact", 1, style) == frozenset()
    for name, lines in itertools.product(NAMES, LINES):
        try:
            found = symbols.symbol(name, lines, style=style)
        except ValueError:
            continue
        has = {n for n, stub in (("earth", found.earth), ("return", found.ret)) if stub}
        assert symbols.stubs(name, lines, style) == has


@pytest.mark.parametrize("flow", [LEVEL, UPRIGHT], ids=["level", "upright"])
@pytest.mark.parametrize("symbol_set", SETS)
def test_every_symbol_of_a_part_with_a_pin_on_its_right_has_that_pin_on_each_line(
    symbol_set: SymbolSet, flow: Flow
) -> None:
    # The page prints the name of each pin at the pin, so a missing pin stops the drawing.
    style = directed(styled(symbol_set), flow)
    for name, lines in itertools.product(NAMES, LINES):
        for nc in (False, True):
            sym = symbols.symbol(name, lines, nc, style, through=True)
            for pin, line in itertools.product(("in", "out"), range(lines)):
                place = sym.pin(pin, line)
                assert place is not None, (name, lines, pin, line)
                assert any(touches(shape, place.x, place.y) for shape in sym.shapes), (name, place)
                if sym.names in {"outside", *BOXED}:
                    slots = [s for s in sym.slots if (s.name, s.pin, s.line) == ("pin", pin, line)]
                    assert len(slots) == 1, (name, lines, pin, line)


@pytest.mark.parametrize("looks", [False, True], ids=["plain", "look"])
@pytest.mark.parametrize("lines", LINES)
def test_a_motor_with_a_return_is_the_motor_with_its_leads_mirrored(
    lines: int, looks: bool
) -> None:
    style = STYLE if looks else replace(STYLE, look=None)
    plain = symbols.symbol("motor", lines, style=style)
    through = symbols.symbol("motor", lines, style=style, through=True)
    assert set(plain.shapes) < set(through.shapes)
    assert through.width == plain.width and through.stub("return") is None
    assert (through.pin("earth", 0), plain.pin("out", 0)) == (plain.pin("earth", 0), None)

    def points(lead: Shape) -> list[tuple[float, float]]:
        assert isinstance(lead, Line | Polyline)
        if isinstance(lead, Line):
            return [(lead.x1, lead.y1), (lead.x2, lead.y2)]
        return list(lead.points)

    left = [points(s) for s in plain.shapes if isinstance(s, Line | Polyline)]
    right = [points(s) for s in through.shapes if s not in plain.shapes]
    assert len(left) == len(right) == lines
    for lead, other in zip(left, right, strict=True):
        assert [(plain.width - x, y) for x, y in reversed(other)] == [
            pytest.approx(point) for point in lead
        ]


NAME_SIDES = [
    ((), "top"),
    (("bottom",), "top"),
    (("left", "right"), "top"),
    (("left",), "right"),
    (("right",), "left"),
    (("top",), "left"),
    (("top", "bottom"), "left"),
    (("top", "left"), "right"),
    (("top", "left", "right"), "bottom"),
]


@pytest.mark.parametrize(("sides", "text"), NAME_SIDES)
@pytest.mark.parametrize("mark", ["name", "arrow", "return"])
@pytest.mark.parametrize("beside", [False, True])
def test_the_text_of_a_name_stands_clear_of_its_lines_and_its_mark(
    sides: tuple[symbols.Side, ...], text: str, mark: symbols.Mark, beside: bool
) -> None:
    found = symbols.name_mark(frozenset(sides), mark=mark, beside=beside)
    assert {s.name for s in found.slots} == {"rail", "refs"}
    (pin,) = found.pins
    assert (pin.name, pin.x, pin.y) == ("in", 0.0, 0.0)
    counts: dict[symbols.SlotName, int] = {"rail": 1, "refs": 2}
    boxes = []
    for slot in found.slots:
        y = found.baseline(slot, counts, STYLE)
        step = STYLE.types[slot.font].size + STYLE.text_gap
        rows = counts[slot.name]
        x = slot.x
        # Beside a line, the references stand past the end of the name, away from the line.
        assert slot.beside == (beside and slot.name == "refs" and text in ("left", "right"))
        if slot.beside:
            assert slot.after == "rail"
            wide = text_width("2.4", "rail", STYLE) + STYLE.label_gap
            x += wide if slot.anchor == "start" else -wide
        for k in range(rows):
            at = y - (rows - 1 - k) * step if slot.grow == "up" else y + k * step
            boxes.append(text_box(x, at, "2.4", slot.font, slot.anchor, STYLE))
    for box in boxes:
        match text:
            case "top":
                assert box.y + box.h <= found.box.y
            case "bottom":
                assert box.y >= found.box.y + found.box.h
            case "left":
                assert box.x + box.w <= found.box.x
            case "right":
                assert box.x >= found.box.x + found.box.w
    for a, b in itertools.combinations(boxes, 2):
        apart_x = a.x + a.w <= b.x + 1e-6 or b.x + b.w <= a.x + 1e-6
        assert apart_x or a.y + a.h <= b.y + 1e-6 or b.y + b.h <= a.y + 1e-6


def test_an_arrow_at_a_name_points_right_or_down() -> None:
    def arrow(sides: tuple[symbols.Side, ...]) -> tuple[tuple[float, float], ...]:
        (found,) = symbols.name_mark(frozenset(sides), mark="arrow").shapes
        assert isinstance(found, Polygon)
        return found.points

    length, width = STYLE.arrow_length, STYLE.arrow_width
    assert arrow(("left",))[-1] == (length, 0)
    assert arrow(("right",))[-1] == (0, 0)
    assert arrow(("top",))[-1] == (0, length)
    assert arrow(("bottom",))[-1] == (0, 0)
    for sides in (("left",), ("right",), ("top",), ("bottom",)):
        first, second, end = arrow(sides)
        middle = ((first[0] + second[0]) / 2, (first[1] + second[1]) / 2)
        assert (end[0] - middle[0], end[1] - middle[1]) in ((length, 0), (0, length))
        assert math.dist(first, second) == width


def test_a_name_of_three_lines_side_by_side_has_a_bracket() -> None:
    ends = ((0.0, 0.0), (14.4, 0.0), (28.8, 0.0))
    found = symbols.name_mark(frozenset({"bottom"}), ends)
    (bracket,) = found.shapes
    assert isinstance(bracket, Polyline)
    assert [x for x, _ in bracket.points] == [0.0, 0.0, 28.8, 28.8]
    assert all(y < 0 for _, y in bracket.points)
    assert [(p.line, p.x) for p in found.pins] == [(0, 0.0), (1, 14.4), (2, 28.8)]
    assert all(slot.x == 14.4 for slot in found.slots)
    assert len(symbols.name_mark(frozenset({"right"}), ((0.0, 0.0), (0.0, 14.4))).shapes) == 1


def test_a_symbol_returns_its_stub_and_the_slots_of_a_sheet_that_draws_it() -> None:
    motor = symbols.symbol("motor", 3)
    assert motor.stub("earth") is motor.earth and motor.stub("return") is None
    assert motor.earth is not None
    assert motor.slots_at(None) == motor.slots
    assert motor.slots_at("return") == motor.slots
    beside = (motor.earth.pin, motor.earth.mark)
    assert motor.slots_at("earth") == motor.slots_for(motor.earth) + beside
    prox = symbols.symbol("prox", 1)
    assert prox.stub("return") is prox.ret and prox.ret is not None
    assert prox.slots_at("return") == (*prox.slots_for(prox.ret), prox.ret.pin)


@pytest.mark.parametrize("flow", [LEVEL, UPRIGHT], ids=["level", "upright"])
def test_stub_mark_draws_the_stub_from_a_pin_and_an_earth_mark_only_at_an_earth_pin(
    flow: Flow,
) -> None:
    motor = symbols.symbol("motor", 3, style=directed(STYLE, flow))
    pin = motor.pin("earth", 0)
    assert pin is not None
    dx, dy = (0, 1) if pin.step == WAY["bottom"] else (1, 0)
    end = pin.x + dx * STYLE.earth_stub, pin.y + dy * STYLE.earth_stub
    line, *mark = symbols.stub_mark(pin, STYLE)
    assert line == Line(pin.x, pin.y, *end, "line")
    assert mark == symbols.earth_mark(*end, STYLE, dx, dy)
    prox = symbols.symbol("prox", 1, style=directed(STYLE, flow))
    back = prox.pin("return", 0)
    assert back is not None
    (only,) = symbols.stub_mark(back, STYLE)
    assert isinstance(only, Line) and (only.x1, only.y1) == (back.x, back.y)


# ── The IEC set ────────────────────────────────────────────────────────

IEC = styled("iec")

REUSED = {name for name in symbols.ANSI if boxed(name, STYLE)} | {
    *MOTORS,
    "horn",
    "thermocouple",
    "core",
    "cable",
    "shielded_cable",
}
"""The symbols that the IEC set draws as the ANSI set does. A comment in `symbols.IEC` says why."""


def nearest(x: float, y: float, a: tuple[float, float], b: tuple[float, float]) -> float:
    """Return the distance from (x, y) to the segment from *a* to *b*."""
    (ax, ay), (bx, by) = a, b
    dx, dy = bx - ax, by - ay
    t = min(max(((x - ax) * dx + (y - ay) * dy) / (dx * dx + dy * dy), 0), 1)
    return math.hypot(ax + t * dx - x, ay + t * dy - y)


# Principle 3 allows a pen from 3 % to 4 % of the line gap: 33 to 25 strokes.
@pytest.mark.parametrize("strokes", [25, 30, 33])
@pytest.mark.parametrize("flow", FLOWS.values(), ids=FLOWS)
@pytest.mark.parametrize("lines", [1, 2, 3])
@pytest.mark.parametrize("name", ["disconnect", "fused_disconnect"])
def test_the_circle_of_an_iec_disconnect_touches_its_bar_and_stays_clear_of_every_blade(
    name: str, lines: int, flow: Flow, strokes: int
) -> None:
    style = replace(with_look(PRESETS["iec"], Look(strokes=strokes)), circuits=flow)
    sym = symbols.symbol(name, lines, False, style)
    circles = [s for s in sym.shapes if isinstance(s, Circle)]
    assert len(circles) == lines
    pen = style.pens.symbol.width
    ink: list[tuple[tuple[float, float], tuple[float, float]]] = []
    for shape in sym.shapes:
        if isinstance(shape, Polyline):
            ink += pairwise(shape.points)
        elif isinstance(shape, Polygon):
            ink += pairwise((*shape.points, shape.points[0]))
        elif isinstance(shape, Line) and shape.role == "link":
            ink.append(((shape.x1, shape.y1), (shape.x2, shape.y2)))
    solid = [s for s in sym.shapes if isinstance(s, Line) and s.role == "symbol"]
    for c in circles:
        # The bar and the fixed lead end at the circle.
        ends = [nearest(c.cx, c.cy, (s.x1, s.y1), (s.x2, s.y2)) for s in solid]
        assert sum(math.isclose(d, c.r) for d in ends) == 2
        # At least one pen of white stands between the circle and everything else.
        assert min(nearest(c.cx, c.cy, a, b) for a, b in ink) - c.r - pen >= pen


def apart(
    a: tuple[tuple[float, float], tuple[float, float]],
    b: tuple[tuple[float, float], tuple[float, float]],
) -> float:
    """Return the distance between two segments that do not cross."""
    return min(*(nearest(x, y, *b) for x, y in a), *(nearest(x, y, *a) for x, y in b))


@pytest.mark.parametrize("strokes", [25, 30, 33, None])
@pytest.mark.parametrize("flow", FLOWS.values(), ids=FLOWS)
@pytest.mark.parametrize("lines", [1, 2, 3])
def test_the_link_of_a_us_fused_disconnect_stays_clear_of_all_that_it_does_not_move(
    lines: int, flow: Flow, strokes: int | None
) -> None:
    """None is the style with no look."""
    style = Style() if strokes is None else with_look(PRESETS["us"], Look(strokes=strokes))
    style = directed(style, flow)
    sym = symbols.symbol("fused_disconnect", lines, False, style)
    (link,) = [s for s in sym.shapes if s.role == "link"]
    assert isinstance(link, Polyline)
    sides = list(pairwise(link.points))
    pen, dash = style.pens.symbol.width, style.pens.link.width
    white = (pen + dash) / 2 + pen
    seen = 0
    for shape in sym.shapes:
        if shape is link:
            continue
        # The link meets each blade, which it moves.
        if isinstance(shape, Polyline):
            lead, _ = pairwise(shape.points)
            ink = [lead]
        elif isinstance(shape, Rect):
            x0, y0, x1, y1 = shape.x, shape.y, shape.x + shape.w, shape.y + shape.h
            ink = list(pairwise([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]))
        else:
            assert isinstance(shape, Line)
            ink = [((shape.x1, shape.y1), (shape.x2, shape.y2))]
        for part in ink:
            assert min(apart(part, side) for side in sides) >= white, shape
            seen += 1
    assert seen
    # Each text is wider than the symbol, so it reaches over the link where its slot allows it.
    for slot in sym.slots:
        text = "DS100 100 A" if slot.name != "pin" else "6"
        box = text_box(slot.x, slot.y, text, FONTS[slot.name], slot.anchor, style, slot.angle)
        x0, y0, x1, y1 = box.x, box.y, box.x + box.w, box.y + box.h
        edges = list(pairwise([(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]))
        gap = min(apart(edge, side) for edge in edges for side in sides)
        assert gap >= dash / 2 + pen, (slot, gap)


def test_the_iec_set_draws_the_ansi_drawing_only_of_the_reused_symbols() -> None:
    for name in NAMES:
        same_drawing = symbols.entry(name, "iec") is symbols.entry(name, "ansi")
        assert same_drawing == (name in REUSED), name


@pytest.mark.parametrize("look", [False, True], ids=["no look", "look"])
@pytest.mark.parametrize("nc", [False, True])
@pytest.mark.parametrize("lines", LINES)
@pytest.mark.parametrize("name", ["speed_switch", "overload_contact"])
def test_an_iec_speed_switch_and_overload_contact_are_a_contact_with_a_mark_over_it(
    name: str, lines: int, nc: bool, look: bool
) -> None:
    style = looked("iec") if look else IEC
    contact = symbols.symbol("contact", 1, nc, style)
    sym = symbols.symbol(name, lines, nc, style)
    for line in range(lines):
        for shape in symbols.place(contact, 0, line * style.line_gap, style).shapes:
            assert any(same(shape, each) for each in sym.shapes), shape
    solid = [s for s in sym.shapes if s.role == "symbol"]
    mark = symbols.ink(solid[lines * len(contact.shapes) :], style)
    # One mark works every contact, clear of the first one.
    assert mark.y + mark.h < contact.box.y
    kinds = [type(s) for s in solid[lines * len(contact.shapes) :]]
    assert kinds == ([Polyline] if name == "overload_contact" else [Polyline, Circle, Circle])


def test_the_step_of_an_iec_overload_goes_down_as_the_mark_of_its_contact_does() -> None:
    def steps(name: str) -> list[tuple[float, float]]:
        (step,) = [s for s in symbols.symbol(name, style=IEC).shapes if isinstance(s, Polyline)]
        _, *middle, _ = step.points
        x, y = middle[1]
        return [(a - x, b - y) for a, b in middle]

    assert same(steps("overload"), steps("overload_contact"))
    # The step starts on the line and ends under it.
    assert steps("overload")[0][1] == -STYLE.sizes.thermal_step


@pytest.mark.parametrize("nc", [False, True])
def test_an_iec_contact_is_a_blade_that_leans_off_the_line(nc: bool) -> None:
    k = STYLE.sizes
    sym = symbols.symbol("contact", nc=nc, style=IEC)
    fixed, moving = sym.width / 2 - k.post, sym.width / 2 + k.post
    *_, blade = sym.shapes
    assert isinstance(blade, Line) and (blade.x1, blade.y1) == (moving, 0)
    if nc:
        # The blade rests across the end of the hook at the fixed end, and past it.
        assert any(touches(shape, fixed, k.blade_tilt) for shape in sym.shapes[:-1])
        assert touches(blade, fixed, k.blade_tilt) and blade.x2 < fixed and blade.y2 > 0
    else:
        assert (blade.x2, blade.y2) == (fixed, -k.blade_tilt)


@pytest.mark.parametrize("nc", [False, True])
@pytest.mark.parametrize("name", ["contact", "limit_switch", "prox", "breaker"])
def test_an_iec_contact_takes_the_room_of_an_ansi_one(name: str, nc: bool) -> None:
    for lines in LINES:
        iec = symbols.symbol(name, lines, nc, IEC)
        ansi = symbols.symbol(name, lines, nc)
        assert iec.width == ansi.width
        assert [p for p in iec.pins if p.step != WAY["bottom"]] == [
            p for p in ansi.pins if p.step != WAY["bottom"]
        ]


def test_the_ink_of_a_text_is_its_box_in_the_font() -> None:
    text = Text(10, 20, "M", "mark", "middle")
    assert same(symbols.ink([text], STYLE), text_box(10, 20, "M", "mark", "middle"))


@pytest.mark.parametrize("lines", LINES)
def test_an_iec_coil_is_a_box_as_tall_as_the_ring_of_an_ansi_coil(lines: int) -> None:
    iec, ansi = symbols.symbol("coil", lines, style=IEC), symbols.symbol("coil", lines)
    (box,) = [s for s in iec.shapes if isinstance(s, Rect)]
    (ring,) = [s for s in ansi.shapes if isinstance(s, Circle)]
    assert same((box.y, box.h), (ring.cy - ring.r, 2 * ring.r))
    assert box.w == 2 * STYLE.sizes.coil_half_along


def test_an_iec_transformer_is_two_rings_that_overlap_and_keep_their_size() -> None:
    k = STYLE.sizes
    for lines in LINES:
        sym = symbols.symbol("transformer", lines, style=IEC)
        a, b = [s for s in sym.shapes if isinstance(s, Circle)]
        assert a.r == b.r == k.transformer_radius and a.cy == b.cy
        assert same(2 * a.r - (b.cx - a.cx), k.transformer_overlap)
        # As wide as the ANSI transformer, and a lead from each pin ends on a ring.
        assert sym.width == symbols.symbol("transformer", lines).width
        # The earth stub starts at the lower crossing of the rings.
        assert sym.earth is not None
        lead = sym.earth.lead
        assert lead.y1 > a.cy
        assert all(same(math.hypot(lead.x1 - r.cx, lead.y1 - r.cy), r.r) for r in (a, b))
        for pin in sym.pins:
            if pin.name == "earth":
                continue
            ring = a if pin.step == WAY["left"] else b
            (end,) = [far_end(shape, (pin.x, pin.y)) for shape in sym.shapes if starts(shape, pin)]
            assert same(math.hypot(end[0] - ring.cx, end[1] - ring.cy), ring.r), pin


@pytest.mark.parametrize("lines", [2, 3, 4])
def test_the_earth_stub_of_a_us_transformer_leaves_the_middle_of_its_core(lines: int) -> None:
    sym = symbols.symbol("transformer", lines)
    assert sym.earth is not None
    lead = sym.earth.lead
    core = [s for s in sym.shapes if isinstance(s, Line) and s.x1 == s.x2]
    assert len(core) == 2
    assert same(lead.x1, (core[0].x1 + core[1].x1) / 2)
    assert same([line.y2 for line in core], [lead.y1, lead.y1])


@pytest.mark.parametrize("kind", ["source", "end"])
def test_a_thermocouple_has_pin_in_only_where_a_line_comes_to_it(kind: GlyphKind) -> None:
    sym = of_glyph(
        Glyph(kind, "thermocouple", 1, 1, 2, "TC1", pins=(("+", None), ("-", None))), STYLE
    )
    assert (sym.pin("in", 1) is None) == (kind == "source")


@pytest.mark.parametrize("style", [Style(), PRESETS["us"]], ids=["no look", "look"])
@pytest.mark.parametrize("lines", [2, 3, 4])
def test_the_leads_of_a_us_transformer_meet_the_ends_of_its_windings(
    lines: int, style: Style
) -> None:
    sym = symbols.symbol("transformer", lines, style=style)
    loops = [s for s in sym.shapes if isinstance(s, Arc)]
    for winding in (min(s.cx for s in loops), max(s.cx for s in loops)):
        mine = [s for s in loops if s.cx == winding]
        ends = (min(s.cy - s.r for s in mine), max(s.cy + s.r for s in mine))
        leads = [
            s.y1
            for s in sym.shapes
            if isinstance(s, Line) and s.y1 == s.y2 and winding in (s.x1, s.x2)
        ]
        assert same(ends, (min(leads), max(leads)))


@pytest.mark.parametrize("last", [1, 2])
def test_a_winding_with_fewer_leads_than_lines_ends_at_its_own_last_lead(last: int) -> None:
    # The primary has two leads, and the secondary has three.
    pins = frozenset({("in", 0), ("in", last), ("out", 0), ("out", 1), ("out", 2)})
    sym = symbols.symbol("transformer", 3, style=PRESETS["us"], terminals=pins)
    middle = sym.width / 2
    for side, line in (("in", last), ("out", 2)):
        loops = [s for s in sym.shapes if isinstance(s, Arc) and (s.cx < middle) == (side == "in")]
        foot = sym.pin(side, line)
        assert foot is not None
        assert max(s.cy + s.r for s in loops) == pytest.approx(foot.y)


@pytest.mark.parametrize("nc", [False, True])
def test_the_return_of_an_iec_prox_crosses_no_blade(nc: bool) -> None:
    sym = symbols.symbol("prox", 1, nc, IEC)
    (diamond,) = [s for s in sym.shapes if isinstance(s, Polygon)]
    assert sym.ret is not None
    assert sym.ret.lead.y1 == pytest.approx(max(y for _, y in diamond.points))
    assert min(y for _, y in diamond.points) > 0


def ends(shape: Shape) -> list[tuple[float, float]]:
    """Return the two ends of a line or a polyline, or nothing for another shape."""
    match shape:
        case Line():
            return [(shape.x1, shape.y1), (shape.x2, shape.y2)]
        case Polyline():
            return [shape.points[0], shape.points[-1]]
    return []


def starts(shape: Shape, pin: Pin) -> bool:
    return (pin.x, pin.y) in ends(shape)


def far_end(shape: Shape, near: tuple[float, float]) -> tuple[float, float]:
    """Return the end of *shape* that is not *near*."""
    (far,) = [end for end in ends(shape) if end != near]
    return far


@pytest.mark.parametrize("example", ["tumbler", "pump"])
def test_every_sheet_of_the_examples_draws_with_the_iec_set(example: str) -> None:
    style = replace(STYLE, symbol_set="iec")
    path = TUMBLER.parent.parent / example / f"{example}.py"
    built = ferrule.build(ferrule.record(path))
    ansi = [draw(built, page) for page in package(built).pages]
    scenes = [draw(built, page) for page in package(built, style).pages]
    assert scenes and scenes != ansi
    circles = [shape for shape in leaves(scenes, "terminal") if isinstance(shape, Circle)]
    # The pump draws no terminal on its rows.
    assert bool(circles) == (example == "tumbler")
    lines = [shape for shape in leaves(scenes, "terminal") if isinstance(shape, Line)]
    for circle in circles:
        # An IEC terminal is a circle with no slash through its middle.
        assert not any(touches(line, circle.cx, circle.cy) for line in lines), circle


def leaves(items: Sequence[Scene | Group | Shape], kind: str, inside: bool = False) -> list[Shape]:
    """Return the shapes in *items* that a group of class *kind* holds."""
    found: list[Shape] = []
    for item in items:
        if isinstance(item, Scene | Group):
            held = inside or (isinstance(item, Group) and kind in item.classes)
            found += leaves(item.items, kind, held)
        elif inside:
            found.append(item)
    return found


# ── The look ───────────────────────────────────────────────────────────
# The presets draw each symbol with the sizes of the look. The rules
# below are those of the sections above that the look could break. Each runs over every
# symbol of each set, with the preset of the set.


def looked(symbol_set: SymbolSet) -> Style:
    """Return the preset that draws *symbol_set*, for level pages."""
    return directed(PRESETS["us" if symbol_set == "ansi" else "iec"], LEVEL)


@pytest.mark.parametrize(("symbol_set", "name", "lines", "nc"), VARIANTS)
def test_with_the_look_every_pin_is_on_the_grid_where_its_line_meets_the_symbol(
    symbol_set: SymbolSet, name: str, lines: int, nc: bool
) -> None:
    style = looked(symbol_set)
    sym = symbols.symbol(name, lines, nc, style)
    unit = 2 * style.grid if bottom_pins(sym) else style.grid
    assert whole_units(sym.width, unit), sym.width
    for pin in sym.pins:
        off = pin.name == "earth" and off_middle(symbol_set, name, lines)
        assert (off or whole_units(pin.x)) and whole_units(pin.y), pin
    side = [p for p in sym.pins if p.step != WAY["bottom"]]
    expected = line_pins(name, lines, sym.width, style.line_gap)
    assert same(sorted(side, key=astuple), sorted(expected, key=astuple))


@pytest.mark.parametrize(("symbol_set", "name", "lines", "nc"), VARIANTS)
def test_with_the_look_the_ink_reaches_every_pin_and_stays_between_them(
    symbol_set: SymbolSet, name: str, lines: int, nc: bool
) -> None:
    sym = symbols.symbol(name, lines, nc, looked(symbol_set))
    for pin in sym.pins:
        stub = stub_of(sym, pin) if pin.step == WAY["bottom"] else None
        shapes = sym.shapes if stub is None else (stub.lead,)
        assert any(touches(shape, pin.x, pin.y) for shape in shapes), pin
    assert 0 <= sym.box.x and sym.box.x + sym.box.w <= sym.width + 1e-9, sym.box


@pytest.mark.parametrize(("symbol_set", "name", "lines", "nc"), VARIANTS)
def test_with_the_look_a_symbol_draws_in_the_symbol_stroke_and_its_link_in_the_link_stroke(
    symbol_set: SymbolSet, name: str, lines: int, nc: bool
) -> None:
    """The look draws a lead in the symbol's own stroke, as the style with no look does."""
    sym = symbols.symbol(name, lines, nc, looked(symbol_set))
    leads = [s.lead for s in (sym.earth, sym.ret) if s is not None]
    for shape in (*sym.shapes, *leads):
        if isinstance(shape, Text):
            assert shape.role == "mark", shape
        elif shape.role == "link":
            assert dashed(shape, sym), shape
        elif shape.role == "detail":
            assert marks_a_wire(shape, name, sym), shape
        else:
            assert shape.role == "symbol", shape


@pytest.mark.parametrize(
    ("symbol_set", "name", "lines", "nc"),
    params(lambda *v: per_line(*v) and v[2] > 1),
)
def test_with_the_look_the_poles_of_a_symbol_do_not_touch(
    symbol_set: SymbolSet, name: str, lines: int, nc: bool
) -> None:
    style = looked(symbol_set)
    assert pole_height(name, lines, nc, style) < style.line_gap


@pytest.mark.parametrize("nc", [False, True])
@pytest.mark.parametrize("lines", [2, 3, 4])
@pytest.mark.parametrize("look", [False, True], ids=["no look", "look"])
def test_a_us_prox_on_several_lines_is_smaller_only_where_its_poles_would_touch(
    look: bool, lines: int, nc: bool
) -> None:
    style = looked("ansi") if look else Style()
    one = symbols.symbol("prox", 1, nc, style)
    k = style.sizes
    white = style.line_gap - pole_height("prox", lines, nc, style)
    assert white == pytest.approx(k.link_reach)
    # Where a page spreads the lines, the diamonds have the size that they have on one line.
    wide = replace(style, pitch=replace(style.pitch, pole=2 * style.pitch.pole))
    assert pole_height("prox", lines, nc, wide) == pytest.approx(one.box.h)


@pytest.mark.parametrize("symbol_set", SETS)
@pytest.mark.parametrize("pole", [2, 3, 4])
def test_with_the_look_a_motor_of_up_to_three_lines_keeps_six_modules_and_no_lead_bends_by_less_than_a_pen(
    symbol_set: SymbolSet, pole: int
) -> None:
    # A page can spread the lines to 3 grid units or more, and the ring keeps its size there too.
    style = looked(symbol_set)
    style = replace(style, pitch=replace(style.pitch, pole=pole))
    assert style.look is not None
    m = module(style.look) * style.pitch.unit
    for lines in (1, 2, 3):
        sym = symbols.symbol("motor", lines, False, style)
        (ring,) = [s for s in sym.shapes if isinstance(s, Circle)]
        assert same(2 * ring.r, 6 * m)
        leads = [s for s in sym.shapes if isinstance(s, Line | Polyline)]
        assert len(leads) == lines
        for lead in leads:
            # Each lead ends on the ring, at most 65 degrees above or below its middle. It runs
            # straight, or it bends by more than a pen.
            (_, start), (x, y) = (
                ((lead.x1, lead.y1), (lead.x2, lead.y2))
                if isinstance(lead, Line)
                else (lead.points[0], lead.points[-1])
            )
            assert same(math.hypot(x - ring.cx, y - ring.cy), ring.r)
            assert abs(y - ring.cy) <= ring.r * math.sin(math.radians(65)) + 1e-9
            assert same(y, start) or abs(y - start) > style.pens["symbol"].width


@pytest.mark.parametrize("symbol_set", SETS)
def test_with_the_look_the_ring_of_a_motor_of_four_lines_reaches_past_every_line(
    symbol_set: SymbolSet,
) -> None:
    style = looked(symbol_set)
    sym = symbols.symbol("motor", 4, False, style)
    (ring,) = [s for s in sym.shapes if isinstance(s, Circle)]
    assert ring.cy - ring.r < 0 and ring.cy + ring.r > 3 * style.line_gap
    leads = [s for s in sym.shapes if isinstance(s, Line)]
    assert [lead.y1 for lead in leads] == [lead.y2 for lead in leads]
    assert same([lead.y1 for lead in leads], [i * style.line_gap for i in range(4)])


@pytest.mark.parametrize("pole", [2, 3, 6, 20])
@pytest.mark.parametrize("lines", [*LINES, 6])
@pytest.mark.parametrize("symbol_set", SETS)
def test_with_the_look_a_spread_motor_keeps_its_ring_and_its_earth_pin_stands_below_every_line(
    symbol_set: SymbolSet, lines: int, pole: int
) -> None:
    """A page spreads the lines of a motor for its long pin names, and the ring doesn't grow with them."""
    normal = looked(symbol_set)
    style = replace(normal, pitch=replace(normal.pitch, pole=pole))
    sym = symbols.symbol("motor", lines, False, style)
    (ring,) = [s for s in sym.shapes if isinstance(s, Circle)]
    (usual,) = [
        s for s in symbols.symbol("motor", lines, False, normal).shapes if isinstance(s, Circle)
    ]
    assert same(ring.r, usual.r)
    pin = sym.pin("earth", 0)
    assert pin is not None
    assert pin.y > (lines - 1) * style.line_gap and pin.y > ring.cy + ring.r


@pytest.mark.parametrize("symbol_set", SETS)
def test_with_the_look_a_fuse_is_two_units_long_and_one_module_high(symbol_set: SymbolSet) -> None:
    style = looked(symbol_set)
    assert style.look is not None
    m = module(style.look) * style.pitch.unit
    sym = symbols.symbol("fuse", 1, False, style)
    (body,) = [s for s in sym.shapes if isinstance(s, Rect)]
    assert same((body.w, body.h), (2 * style.grid, m))
    lines = [s for s in sym.shapes if isinstance(s, Line)]
    level = sorted((s.x1, s.x2) for s in lines if s.y1 == s.y2)
    if symbol_set == "ansi":
        # A capped box: the line stops at the body, and a bar crosses it a third of a unit in
        # from each end.
        assert same(level, [(0, body.x), (body.x + body.w, sym.width)])
        bars = sorted(s.x1 for s in lines if s.x1 == s.x2)
        assert same(bars, [body.x + style.grid / 3, body.x + body.w - style.grid / 3])
        assert len(lines) == 4
    else:
        # The IEC fuse is a box with the line through it.
        assert same(level, [(0, sym.width)])
        assert len(lines) == 1


# ── The example of docs/symbols.md ─────────────────────────────────────

RULES: list[Callable[[SymbolSet, str, int, bool], None]] = [
    test_pin_in_and_pin_out_stand_where_each_line_meets_the_symbol,
    test_a_pin_on_the_bottom_stands_under_the_middle_below_every_line,
    test_every_pin_is_on_the_grid,
    test_the_width_is_a_whole_number_of_grid_units,
    test_the_ink_of_the_symbol_reaches_every_pin,
    test_the_ink_stays_between_pin_in_and_pin_out_and_above_a_bottom_pin,
    test_a_pin_on_the_bottom_has_a_stub_from_the_ink_down_to_it,
    test_the_ink_reaches_the_first_and_the_last_line,
    test_the_tag_stands_over_the_ink_and_the_description_and_references_under_it_all_centered,
    test_each_pin_name_stands_under_its_line_outside_its_pin_or_inside_a_box,
    test_an_upright_symbol_is_the_level_symbol_with_x_and_y_swapped,
    test_upright_the_tag_the_description_and_the_references_stack_left_of_the_ink,
]


@pytest.fixture
def heater(monkeypatch: pytest.MonkeyPatch) -> None:
    """Run the code of "How to write a symbol", and add its heater to each set."""
    text = (Path(__file__).parent.parent / "docs" / "symbols.md").read_text(encoding="utf-8")
    section = text.split("## How to write a symbol\n")[1].split("\n## ")[0]
    code = "\n".join(part.split("```")[0] for part in section.split("```python\n")[1:])
    made: dict[str, Any] = {}
    exec(code, made)
    sets = {key: {**symbols.SYMBOLS[key], "heater": made["HEATER"]} for key in SETS}
    monkeypatch.setattr(symbols, "SYMBOLS", sets)
    for module_name in ("ferrule.build", "ferrule.checks.sheets"):
        # `ferrule.build` is the function, so the module comes by its name.
        monkeypatch.setattr(import_module(module_name), "NAMES", NAMES | {"heater"})


@pytest.mark.usefixtures("heater")
@pytest.mark.parametrize("rule", RULES, ids=lambda rule: rule.__name__)
@pytest.mark.parametrize("symbol_set", SETS)
@pytest.mark.parametrize("lines", LINES)
def test_the_symbol_that_the_docs_write_follows_the_rules(
    lines: int, symbol_set: SymbolSet, rule: Callable[[SymbolSet, str, int, bool], None]
) -> None:
    assert symbols.stubs("heater", lines, styled(symbol_set)) == {"earth"}
    rule(symbol_set, "heater", lines, False)


@pytest.mark.usefixtures("heater")
@pytest.mark.parametrize("texts", TEXTS, ids=lambda texts: " ".join(texts.values()) or "default")
@pytest.mark.parametrize("reads", READS.values(), ids=READS)
@pytest.mark.parametrize("symbol_set", SETS)
@pytest.mark.parametrize("lines", LINES)
def test_no_two_slots_of_the_symbol_that_the_docs_write_overlap(
    lines: int, symbol_set: SymbolSet, reads: tuple[Flow, bool], texts: dict[str, str]
) -> None:
    test_no_two_slots_of_a_symbol_overlap_when_each_prints(
        symbol_set, "heater", lines, False, reads, texts
    )


HEATED = """\
from dataclasses import dataclass
from ferrule import *
from ferrule.device import Device
from ferrule.hardware.generic import *
from ferrule.parts import Load


@dataclass(kw_only=True)
class Heater(Device):
    element = Load("13", Return("14"), symbol="heater", default=True)
    earth = Earth("PE")


L, N = Rail.supply("L", "N")
PE = Rail.earth("PE")
TE = Rail.earth("TE")
with Location("Main"):
    HTR1 = Heater("HTR1", "Tank heater").pin(Earth, TE)
    HTR2 = Heater("HTR2", "Tank heater").pin(Earth, PE)
with Sheet("S"):
    with power(L, ret=N):
        load(HTR1)
        load(HTR2)
"""


@pytest.mark.usefixtures("heater")
@pytest.mark.parametrize("flow", [LEVEL, UPRIGHT], ids=["level", "upright"])
@pytest.mark.parametrize("preset", sorted(PRESETS))
def test_no_two_texts_overlap_on_a_page_with_the_symbol_that_the_docs_write(
    preset: str, flow: Flow, tmp_path: Path
) -> None:
    path = tmp_path / "panel.py"
    path.write_text(HEATED, encoding="utf-8")
    built = ferrule.build(ferrule.record(path))
    assert [f for f in built.findings if f.level == "error"] == []
    style = directed(PRESETS[preset], flow)
    (page,) = package(built, style).pages

    def texts(items: Sequence[Any]) -> list[Text]:
        found = [each for each in items if isinstance(each, Text)]
        return found + [t for g in items if isinstance(g, Group) for t in texts(g.items)]

    printed = texts(draw(built, page).items)
    words = " ".join(each.text for each in printed)
    for word in ("HTR1", "HTR2", "Tank", "heater", "13", "14", "TE"):
        assert word in words, word
    boxes = [
        (t.text, text_box(t.x, t.y, t.text, t.role, t.anchor, style, t.angle)) for t in printed
    ]
    for (a, p), (b, q) in itertools.combinations(boxes, 2):
        apart = p.x + p.w <= q.x or q.x + q.w <= p.x or p.y + p.h <= q.y or q.y + q.h <= p.y
        assert apart, (a, b, p, q)


def test_a_drawing_that_lists_the_pin_of_a_stub_says_how_to_add_the_stub() -> None:
    pin = Pin("earth", 0, 14.4, 14.4, WAY["bottom"])
    with pytest.raises(ValueError, match=r"Add its stub with stubbed\(\) instead"):
        finish([Line(0, 0, 28.8, 0)], 28.8, [pin], STYLE)


def test_a_drawing_takes_only_a_text_with_the_anchor_middle() -> None:
    with pytest.raises(ValueError, match="the text 'M' of a symbol needs the anchor 'middle'"):
        finish([Text(0, 0, "M", "mark")], 28.8, [], STYLE)


def test_the_arc_of_a_breaker_stands_a_pen_clear_of_its_posts() -> None:
    style = looked("ansi")
    shapes = symbols.symbol("breaker", style=style).shapes
    (arc,) = [shape for shape in shapes if isinstance(shape, Arc)]
    pen = style.pens["symbol"].width
    for post in (shape for shape in shapes if isinstance(shape, Circle)):
        ends = [math.radians(angle) for angle in (arc.start, arc.end)]
        gap = min(
            math.hypot(
                arc.cx + arc.r * math.cos(a) - post.cx, arc.cy + arc.r * math.sin(a) - post.cy
            )
            for a in ends
        )
        assert gap - post.r - pen > pen
