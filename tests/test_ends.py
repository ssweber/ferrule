"""The square cap of each free end of a wire ends where the placement measured the line.

What draws a line knows whether its end is free, and stops it short by
`Style.free_end` (`ferrule.scene.Line.stopped`). These tests check that
rule against the ink of the page: they draw every page of Tumbler and the
pump in each preset, and every page of the drawings whose sheets run onto
several pages in a sample of the presets (`cross()`), twice, once as the preset draws it and once with wires
that end butt, which stop no end short. Each line either draws the same
both ways, or has one end that stops half a pen short. That end touches
no other shape of the butt page, and each end of a wire that touches no
other shape stops short.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Sequence
from dataclasses import replace
from itertools import pairwise

import pytest
import test_shapes as shapes
import test_unbroken as unbroken
from crossed import cross
from test_grid import PUMP, TUMBLER

import ferrule
from ferrule import symbols
from ferrule.built import BuiltProject
from ferrule.flow import WAY
from ferrule.grid.page import draw, package
from ferrule.scene import Arc, Box, Circle, Group, Item, Line, Polygon, Polyline, Rect, Shape
from ferrule.style import PRESETS, STYLE, Style

HALF = STYLE.pens["line"].width / 2


def test_a_line_stops_short_at_its_end_and_no_further_than_halfway() -> None:
    assert Line(10, 0, 20, 0, "line").stopped(HALF) == Line(10, 0, 20 - HALF, 0, "line")
    assert Line(0, 0, 0, 1, "line").stopped(5) == Line(0, 0, 0, 0.5, "line")
    assert Line(3, 3, 3, 3, "line").stopped(HALF) == Line(3, 3, 3, 3, "line")


def test_a_style_with_no_look_stops_no_end_short() -> None:
    assert STYLE.free_end == HALF
    assert Style().free_end == 0
    assert _butt(STYLE).free_end == 0


def test_a_name_has_bare_pins_and_an_arrow_or_a_return_has_ink_at_them() -> None:
    sides = frozenset({"left"})
    assert all(pin.bare for pin in symbols.name_mark(sides).pins)
    for mark in ("arrow", "return"):
        assert not any(pin.bare for pin in symbols.name_mark(sides, mark=mark).pins)


def test_a_symbol_works_out_whether_each_pin_is_bare_from_its_own_ink() -> None:
    pins = (
        symbols.Pin("in", 0, 0, 0, WAY["left"], bare=True),
        symbols.Pin("out", 0, 9, 0, WAY["right"]),
    )
    sym = symbols.Symbol((Line(0, 0, 5, 0),), Box(0, 0, 5, 0), 9, pins, ())
    assert [pin.bare for pin in sym.pins] == [False, True]
    moved = symbols.place(sym, 10, 20)
    assert [pin.bare for pin in moved.pins] == [False, True]


def test_the_stub_of_a_return_stops_short_and_the_stub_of_an_earth_pin_ends_at_its_mark() -> None:
    ret = symbols.Pin("return", 0, 0, 0, WAY["bottom"])
    earth = symbols.Pin("earth", 0, 0, 0, WAY["bottom"])
    (stub,) = symbols.stub_mark(ret, STYLE)
    assert isinstance(stub, Line) and stub.y2 == STYLE.earth_stub - HALF
    first = symbols.stub_mark(earth, STYLE)[0]
    assert isinstance(first, Line) and first.y2 == STYLE.earth_stub


def _lines(items: Sequence[Item]) -> Iterator[Shape]:
    for item in items:
        if isinstance(item, Group):
            yield from _lines(item.items)
        else:
            yield item


def _ends(shape: Line | Polyline) -> tuple[tuple[float, float], ...]:
    if isinstance(shape, Line):
        return (shape.x1, shape.y1), (shape.x2, shape.y2)
    return shape.points


def _gap(at: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    """Return how far *at* is from the straight line from *a* to *b*."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = dx * dx + dy * dy
    t = 0.0 if length == 0 else ((at[0] - a[0]) * dx + (at[1] - a[1]) * dy) / length
    t = max(0.0, min(1.0, t))
    return math.dist(at, (a[0] + t * dx, a[1] + t * dy))


def _far(at: tuple[float, float], shape: Shape) -> float:
    """Return how far *at* is from the ink of *shape*. A text has none.

    An arc counts as its whole circle, which can only make an end look less free.
    """
    match shape:
        case Circle(fill=True):
            return max(0.0, math.dist(at, (shape.cx, shape.cy)) - shape.r)
        case Circle() | Arc():
            return abs(math.dist(at, (shape.cx, shape.cy)) - shape.r)
        case Line():
            return _gap(at, (shape.x1, shape.y1), (shape.x2, shape.y2))
        case Polyline():
            return min(_gap(at, a, b) for a, b in pairwise(shape.points))
        case Polygon():
            return min(_gap(at, a, b) for a, b in pairwise((*shape.points, shape.points[0])))
        case Rect():
            x0, y0, x1, y1 = shape.x, shape.y, shape.x + shape.w, shape.y + shape.h
            ring = ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0))
            return min(_gap(at, a, b) for a, b in pairwise(ring))
        case _:
            return math.inf


def _box(shape: Shape) -> tuple[float, float, float, float] | None:
    """Return the box of the ink of *shape*, or None for a text."""
    match shape:
        case Line():
            xs, ys = (shape.x1, shape.x2), (shape.y1, shape.y2)
        case Polyline() | Polygon():
            xs, ys = tuple(x for x, _ in shape.points), tuple(y for _, y in shape.points)
        case Circle() | Arc():
            xs, ys = (
                (shape.cx - shape.r, shape.cx + shape.r),
                (shape.cy - shape.r, shape.cy + shape.r),
            )
        case Rect():
            xs, ys = (shape.x, shape.x + shape.w), (shape.y, shape.y + shape.h)
        case _:
            return None
    return min(xs), min(ys), max(xs), max(ys)


class _Near:
    """The shapes of a page sorted into squares, to find the shapes near a place."""

    SIDE = 12.0

    def __init__(self, shapes: Sequence[Shape]) -> None:
        self.shapes = shapes
        self.squares: dict[tuple[int, int], list[int]] = {}
        for index, shape in enumerate(shapes):
            box = _box(shape)
            if box is None:
                continue
            x0, y0, x1, y1 = (v / self.SIDE for v in box)
            for i in range(math.floor(x0 - 0.01), math.floor(x1 + 0.01) + 1):
                for j in range(math.floor(y0 - 0.01), math.floor(y1 + 0.01) + 1):
                    self.squares.setdefault((i, j), []).append(index)

    def alone(self, at: tuple[float, float], own: int) -> bool:
        """Say whether *at* touches no shape but the one at index *own*."""
        key = (math.floor(at[0] / self.SIDE), math.floor(at[1] / self.SIDE))
        near = self.squares.get(key, [])
        return all(_far(at, self.shapes[i]) > 0.01 for i in near if i != own)


def _butt(style: Style) -> Style:
    """Return *style* with wires that end butt, so that no end stops short."""
    return (
        style if style.look is None else replace(style, look=replace(style.look, wire_cap="butt"))
    )


@pytest.mark.parametrize("preset", sorted(PRESETS))
@pytest.mark.parametrize("path", [TUMBLER, PUMP], ids=["tumbler", "pump"])
def test_each_free_end_of_a_page_and_no_other_stops_half_a_pen_short(
    path: str, preset: str
) -> None:
    moved = _stopped(ferrule.build(ferrule.record(path)), PRESETS[preset])
    # Each rail top under its name and each stub of a figure has a free end.
    assert moved or not PRESETS[preset].free_end


# The drawings of `tests/test_shapes.py` whose sheets run onto several pages, which
# `tests/unbroken_pages.json` leaves out of the `us` preset. The usual run draws each of them in
# one preset.
CUT = {
    name: text for name, text in unbroken.texts_by_id.items() if name not in unbroken.PAGES["us"]
}


@pytest.mark.parametrize(("text", "preset"), cross(CUT, {name: name for name in sorted(PRESETS)}))
def test_each_free_end_of_a_page_of_a_cut_sheet_stops_half_a_pen_short(
    text: str, preset: str
) -> None:
    _stopped(ferrule.build(shapes._record(text)), PRESETS[preset])


@pytest.mark.parametrize("preset", sorted(PRESETS))
def test_the_line_past_a_core_that_the_card_has_no_pin_for_stops_half_a_pen_short(
    preset: str,
) -> None:
    """The line of ZL1:P1-11 ends free at the card's side, on a page of one sheet too (decisions #235)."""
    name = "a row that only names its point, for a free pin of a ZIPLink"
    assert _stopped(ferrule.build(shapes._record(unbroken.texts_by_id[name])), PRESETS[preset])


def _stopped(built: BuiltProject, style: Style) -> int:
    """Assert the rule of the module docstring on each page of *built* in *style*, and return the lines that moved."""
    half = style.free_end
    moved = 0
    butt = _butt(style)
    pages = zip(package(built, butt).pages, package(built, style).pages, strict=True)
    for plain, page in pages:
        placed = list(_lines(draw(built, plain, butt).items[1:]))
        drawn = list(_lines(draw(built, page, style).items[1:]))
        assert len(placed) == len(drawn), page.label
        near = _Near(placed)
        for index, (before, after) in enumerate(zip(placed, drawn, strict=True)):
            free: list[bool] = []
            if isinstance(before, (Line, Polyline)) and before.role == "line" and half:
                free = [near.alone(at, index) for at in _ends(before)]
            if before == after:
                assert not any(free), (page.label, before)
                continue
            assert isinstance(before, (Line, Polyline)) and isinstance(after, (Line, Polyline))
            assert before.role == after.role == "line"
            pairs = list(zip(_ends(before), _ends(after), strict=True))
            # Only an end moves, and the points between the ends stay.
            assert all(a == b for a, b in pairs[1:-1]), page.label
            for (at, now), alone in zip((pairs[0], pairs[-1]), (free[0], free[-1]), strict=True):
                # An end moves when it touches no other shape where the page placed it.
                assert alone == (at != now), (page.label, at)
                if at != now:
                    assert math.dist(at, now) == pytest.approx(half), page.label
            moved += 1
    return moved
