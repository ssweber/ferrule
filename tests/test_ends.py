"""The square cap of each free end of a wire ends where the placement measured the line.

`ferrule.grid.ends` moves each free end back by half a pen. These tests
draw a few lines by hand, and then every page of Tumbler and the pump in
each preset. On a page, each line either draws as the placement put it, or
has a free end that stops half a pen short of the placed end, so that its
cap reaches the placed end and no further.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Sequence
from itertools import pairwise

import pytest
from test_grid import PUMP, TUMBLER

import ferrule
from ferrule import figures
from ferrule.grid.draw import draw as draw_rows
from ferrule.grid.ends import free_ends
from ferrule.grid.page import draw, package
from ferrule.scene import Arc, Circle, Group, Item, Line, Polygon, Polyline, Rect, Shape
from ferrule.style import PRESETS, STYLE, Style

HALF = STYLE.pens["line"].width / 2


def test_a_free_end_stops_half_a_pen_short_and_an_end_on_a_shape_stays() -> None:
    # A wire from the edge of a terminal's circle to the right, ending in the air.
    stub = Line(10, 0, 20, 0, "line")
    ring = Circle(5, 0, 5)
    assert free_ends((ring, stub), STYLE) == (ring, Line(10, 0, 20 - HALF, 0, "line"))


def test_a_corner_a_join_and_a_line_of_a_symbol_keep_their_ends() -> None:
    corner = Polyline(((0, 0), (10, 0), (10, 10)), "line")
    tee = Line(5, 0, 5, -10, "line")
    dot = Circle(10, 10, 1, fill=True)
    lead = Line(0, 0, 0, 5)
    drawn = free_ends((corner, tee, dot, lead), STYLE)
    # The corner's first end is on the tee and on the lead, its last end in the dot. The tee's
    # first end is on the corner, and its last end is free. The lead is a line of a symbol.
    assert drawn == (corner, Line(5, 0, 5, -10 + HALF, "line"), dot, lead)


def test_a_style_with_no_look_moves_no_end() -> None:
    stub = Line(10, 0, 20, 0, "line")
    assert free_ends((stub,), Style()) == (stub,)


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


@pytest.mark.parametrize("preset", sorted(PRESETS))
@pytest.mark.parametrize("path", [TUMBLER, PUMP], ids=["tumbler", "pump"])
def test_each_free_end_of_a_page_stops_half_a_pen_short_of_where_it_was_placed(
    path: str, preset: str
) -> None:
    style = PRESETS[preset]
    half = style.pens["line"].width / 2
    built = ferrule.build(ferrule.record(path))
    moved = 0
    for page in package(built, style).pages:
        placed: list[Item] = [*draw_rows(page.placed, built).items]
        placed += [figures.draw(figure, style) for figure in page.figures]
        drawn = draw(built, page, style).items[1:]
        shapes = list(_lines(placed))
        for index, (before, after) in enumerate(zip(shapes, _lines(drawn), strict=True)):
            if before == after:
                continue
            assert isinstance(before, (Line, Polyline)) and isinstance(after, (Line, Polyline))
            assert before.role == after.role == "line"
            pairs = list(zip(_ends(before), _ends(after), strict=True))
            # Only an end moves, and the points between the ends stay.
            assert all(a == b for a, b in pairs[1:-1]), page.label
            for at, now in (pairs[0], pairs[-1]):
                if at == now:
                    continue
                assert math.dist(at, now) == pytest.approx(half), page.label
                # The end that moved touched no other shape where the page placed it.
                others = (shape for i, shape in enumerate(shapes) if i != index)
                assert min(_far(at, shape) for shape in others) > 0.01, (page.label, at)
            moved += 1
    # Each rail top under its name and each stub of a figure has a free end.
    assert moved
