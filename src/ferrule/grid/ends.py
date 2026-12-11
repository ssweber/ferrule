"""Stop each free end of a wire where the placement measured it.

Under a look, the writer ends each solid wire with a square cap
(`Look.wire_cap`), which reaches half a pen past the end of the line. At a
corner, a join or a hop, the cap closes the outside of the meeting. An end
that touches no other shape is free, such as the top of a rail under its
name, the foot of a rail, or the outer end of the stub of a figure's
terminal. There the cap would reach half a pen into the gap that the
placement kept, such as the gap between a stub and its number.
`free_ends()` moves each free end back along its line by half a pen, so
that the cap ends where the placement measured the line.

An end touches a shape when it lies on one of its lines, on the edge of a
circle or of an arc, or inside a filled circle such as a dot. Texts touch
nothing.
"""

from __future__ import annotations

import math
from collections.abc import Iterator, Sequence
from itertools import pairwise

from ferrule.scene import Arc, Circle, Group, Item, Line, Polygon, Polyline, Rect
from ferrule.style import Style

# How near, in points, an end must be to a shape to touch it.
NEAR = 0.01
# The side of a square of the page that `free_ends()` sorts the shapes into, in points.
BUCKET = 12.0

Point = tuple[float, float]
# A shape with ink that an end can touch: any shape but a text.
Drawn = Line | Polyline | Polygon | Arc | Circle | Rect


def free_ends(items: Sequence[Item], style: Style) -> tuple[Item, ...]:
    """Return *items* with each free end of a solid wire moved back by half a pen.

    Nothing moves when the style has no look, or when its wires do not end
    with a square cap.
    """
    pen = style.pens["line"]
    if style.look is None or style.look.wire_cap != "square" or pen.dash is not None:
        return tuple(items)
    shapes = list(_drawn(items))
    buckets: dict[tuple[int, int], list[int]] = {}
    for index, shape in enumerate(shapes):
        x0, y0, x1, y1 = _bounds(shape)
        for key in _keys(x0 - NEAR, y0 - NEAR, x1 + NEAR, y1 + NEAR):
            buckets.setdefault(key, []).append(index)

    def free(at: Point, own: int) -> bool:
        near = buckets.get(_key(at), [])
        return not any(i != own and _touches(at, shapes[i]) for i in near)

    moved: dict[int, Line | Polyline] = {}
    for index, shape in enumerate(shapes):
        if not isinstance(shape, (Line, Polyline)) or shape.role != "line":
            continue
        points = _points(shape)
        if len(points) < 2:
            continue
        first, last = free(points[0], index), free(points[-1], index)
        if first or last:
            moved[id(shape)] = _shortened(shape, points, first, last, pen.width / 2)
    return tuple(_replaced(items, moved)) if moved else tuple(items)


def _drawn(items: Sequence[Item]) -> Iterator[Drawn]:
    for item in items:
        if isinstance(item, Group):
            yield from _drawn(item.items)
        elif isinstance(item, (Line, Polyline, Polygon, Arc, Circle, Rect)):
            yield item


def _replaced(items: Sequence[Item], moved: dict[int, Line | Polyline]) -> Iterator[Item]:
    for item in items:
        if isinstance(item, Group):
            inner = tuple(_replaced(item.items, moved))
            yield Group(item.classes, inner, item.data, item.box, item.href)
        else:
            yield moved.get(id(item), item)


def _points(shape: Line | Polyline) -> list[Point]:
    if isinstance(shape, Line):
        return [(shape.x1, shape.y1), (shape.x2, shape.y2)]
    return list(shape.points)


def _shortened(
    shape: Line | Polyline, points: list[Point], first: bool, last: bool, by: float
) -> Line | Polyline:
    """Return *shape* with its first end, its last end or both moved back along it by *by*."""
    points = list(points)
    if first:
        points[0] = _back(points[0], points[1], by)
    if last:
        points[-1] = _back(points[-1], points[-2], by)
    if isinstance(shape, Line):
        (x1, y1), (x2, y2) = points
        return Line(x1, y1, x2, y2, shape.role)
    return Polyline(tuple(points), shape.role)


def _back(end: Point, toward: Point, by: float) -> Point:
    """Return *end* moved *by* toward *toward*, or no further than halfway to it."""
    length = math.dist(end, toward)
    if length == 0:
        return end
    t = min(by, length / 2) / length
    return (end[0] + (toward[0] - end[0]) * t, end[1] + (toward[1] - end[1]) * t)


def _bounds(shape: Drawn) -> tuple[float, float, float, float]:
    match shape:
        case Line():
            return (
                min(shape.x1, shape.x2),
                min(shape.y1, shape.y2),
                max(shape.x1, shape.x2),
                max(shape.y1, shape.y2),
            )
        case Polyline() | Polygon():
            xs = [x for x, _ in shape.points]
            ys = [y for _, y in shape.points]
            return min(xs), min(ys), max(xs), max(ys)
        case Circle() | Arc():
            return shape.cx - shape.r, shape.cy - shape.r, shape.cx + shape.r, shape.cy + shape.r
        case Rect():
            return shape.x, shape.y, shape.x + shape.w, shape.y + shape.h


def _key(at: Point) -> tuple[int, int]:
    return math.floor(at[0] / BUCKET), math.floor(at[1] / BUCKET)


def _keys(x0: float, y0: float, x1: float, y1: float) -> Iterator[tuple[int, int]]:
    (k0, j0), (k1, j1) = _key((x0, y0)), _key((x1, y1))
    for k in range(k0, k1 + 1):
        for j in range(j0, j1 + 1):
            yield k, j


def _touches(at: Point, shape: Drawn) -> bool:
    match shape:
        case Circle():
            far = math.dist(at, (shape.cx, shape.cy))
            return far <= shape.r + NEAR if shape.fill else abs(far - shape.r) <= NEAR
        case Arc():
            return abs(math.dist(at, (shape.cx, shape.cy)) - shape.r) <= NEAR
        case Line():
            return _on(at, (shape.x1, shape.y1), (shape.x2, shape.y2))
        case Polyline():
            return any(_on(at, a, b) for a, b in pairwise(shape.points))
        case Polygon():
            ring = [*shape.points, shape.points[0]]
            return any(_on(at, a, b) for a, b in pairwise(ring))
        case Rect():
            x0, y0, x1, y1 = shape.x, shape.y, shape.x + shape.w, shape.y + shape.h
            ring = [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
            return any(_on(at, a, b) for a, b in pairwise(ring))


def _on(at: Point, a: Point, b: Point) -> bool:
    """Say whether *at* lies on the straight line from *a* to *b*."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = dx * dx + dy * dy
    if length == 0:
        return math.dist(at, a) <= NEAR
    t = max(0.0, min(1.0, ((at[0] - a[0]) * dx + (at[1] - a[1]) * dy) / length))
    return math.dist(at, (a[0] + t * dx, a[1] + t * dy)) <= NEAR
