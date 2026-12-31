"""A drawing as plain data: lines, arcs, circles, polygons and text, in groups, and pictures.

A renderer, such as the ladder sheet in `ladder.py`, builds a `Scene`. A writer,
such as `svg.py`, turns the scene into a file. The scene holds no sizes, no
colors and no fonts. Each shape names its role instead, such as "line" for
the line of a wire or "tag" for a part's tag. The style in `style.py` gives
each role its stroke or its text size, so an SVG and a PDF of one scene show
the same sheet.

Coordinates are in points (1/72 inch), with x to the right and y down, from
the top left corner of the sheet. An angle is in degrees, clockwise from the
+x direction, as it looks on the sheet.
"""

from __future__ import annotations

import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass, field
from itertools import pairwise
from typing import TYPE_CHECKING, Literal, TypeAlias

if TYPE_CHECKING:
    from ferrule.layouts import Layout
    from ferrule.pictures import Picture

Anchor: TypeAlias = Literal["start", "middle", "end"]

Side: TypeAlias = Literal["left", "right", "top", "bottom"]
"""A side of the page, or of a box on it."""

Stroke: TypeAlias = Literal["line", "symbol", "detail", "link", "location", "outline", "grid"]
"""The role of a drawn line.

- "line": the line of a wire, a rail or a drop between rows, and a dot where lines join.
- "symbol": the outline of a symbol.
- "detail": a mark on a line: the solid capsule of a cable, the slash of a core or a wire, and the triangle of a
  mechanical interlock.
- "link": the dashed link between the poles of one device, or of two with a mechanical interlock, and
  the dashed capsule of a shielded cable.
- "location": the dash-dot box around the devices of a location outside the panel.
- "outline": the outer frame of the sheet, the top of the title band and the line over the word DRAFT.
- "grid": the zone grid, the inner frame and the dividers of the title band.
"""

Font: TypeAlias = Literal[
    "tag",
    "port",
    "cable",
    "description",
    "pin",
    "number",
    "rail",
    "mark",
    "note",
    "zone",
    "title",
    "package",
    "caption",
    "xref",
]
"""The role of a text.

- "tag": a device's tag alone, such as "OL1".
- "port": a device's tag and one of its pins as one text, such as "R3:2".
- "cable": a cable's tag over its capsule, such as "W3".
- "description": a device's description, a rating or the color of a lamp under its symbol, or the name of a location in its box.
- "pin": a pin's name beside a symbol, or a terminal's marking.
- "number": a wire number, or a rail's name on a wire.
- "rail": the name at the top of a rail, or at the end of a line that leaves the sheet.
- "mark": a letter inside a symbol, such as the "M" of a motor.
- "note": a row's comment, or a line of the cover.
- "zone": a zone label of the border.
- "title": the text of the title band, or the description on the cover.
- "package": the name of the package on the cover.
- "caption": a caption of the title band or the cover, such as "PROJECT".
- "xref": a cross-reference to a place on a sheet, such as "(8-E-2)".
"""


@dataclass(frozen=True)
class Line:
    """A straight line from (x1, y1) to (x2, y2)."""

    x1: float
    y1: float
    x2: float
    y2: float
    role: Stroke = "symbol"

    def stopped(self, by: float) -> Line:
        """Return the line with its end at (x2, y2) moved *by* toward (x1, y1), and no further than halfway.

        A free end of a wire stops short so that its cap ends where the line
        was placed (`ferrule.style.Style.free_end`).
        """
        length = math.dist((self.x1, self.y1), (self.x2, self.y2))
        if length == 0 or by == 0:
            return self
        t = min(by, length / 2) / length
        x2 = self.x2 + (self.x1 - self.x2) * t
        y2 = self.y2 + (self.y1 - self.y2) * t
        return Line(self.x1, self.y1, x2, y2, self.role)


@dataclass(frozen=True)
class Polyline:
    """Straight lines through `points`, in order. The last point does not join the first."""

    points: tuple[tuple[float, float], ...]
    role: Stroke = "line"


@dataclass(frozen=True)
class Polygon:
    """A closed shape through `points`. `fill` is True for a solid shape."""

    points: tuple[tuple[float, float], ...]
    role: Stroke = "symbol"
    fill: bool = False


@dataclass(frozen=True)
class Arc:
    """Part of a circle centered on (cx, cy), from angle `start` clockwise to angle `end`.

    `end` is greater than `start`, and the two differ by less than 360.
    """

    cx: float
    cy: float
    r: float
    start: float
    end: float
    role: Stroke = "symbol"


@dataclass(frozen=True)
class Circle:
    """A circle centered on (cx, cy). `fill` is True for a solid dot."""

    cx: float
    cy: float
    r: float
    role: Stroke = "symbol"
    fill: bool = False


@dataclass(frozen=True)
class Rect:
    """A rectangle with its top left corner at (x, y)."""

    x: float
    y: float
    w: float
    h: float
    role: Stroke = "symbol"


def inked(shapes: Iterable[object], x: float, y: float) -> bool:
    """Say whether a shape of *shapes* puts ink at (x, y): on its outline, or inside it when it is filled.

    What draws the end of a line asks this of its own shapes, to know
    whether the end is free (`Style.free_end`). A text puts no ink.
    """
    at = (x, y)
    for shape in shapes:
        match shape:
            case Line():
                if _gap(at, (shape.x1, shape.y1), (shape.x2, shape.y2)) < _EPS:
                    return True
            case Polyline():
                if any(_gap(at, a, b) < _EPS for a, b in pairwise(shape.points)):
                    return True
            case Polygon():
                ring = (*shape.points, shape.points[0])
                if any(_gap(at, a, b) < _EPS for a, b in pairwise(ring)):
                    return True
                if shape.fill and _inside(at, shape.points):
                    return True
            case Circle() | Arc():
                gap = math.dist(at, (shape.cx, shape.cy)) - shape.r
                if abs(gap) < _EPS or (isinstance(shape, Circle) and shape.fill and gap < 0):
                    return True
            case Rect():
                x0, y0, x1, y1 = shape.x, shape.y, shape.x + shape.w, shape.y + shape.h
                ring = ((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0))
                if any(_gap(at, a, b) < _EPS for a, b in pairwise(ring)):
                    return True
    return False


_EPS = 1e-6


def _gap(at: tuple[float, float], a: tuple[float, float], b: tuple[float, float]) -> float:
    """Return how far *at* is from the straight line from *a* to *b*."""
    dx, dy = b[0] - a[0], b[1] - a[1]
    length = dx * dx + dy * dy
    t = 0.0 if length == 0 else ((at[0] - a[0]) * dx + (at[1] - a[1]) * dy) / length
    t = max(0.0, min(1.0, t))
    return math.dist(at, (a[0] + t * dx, a[1] + t * dy))


def _inside(at: tuple[float, float], points: Sequence[tuple[float, float]]) -> bool:
    """Say whether *at* is inside the polygon through *points*."""
    x, y = at
    found = False
    for (x1, y1), (x2, y2) in pairwise((*points, points[0])):
        if (y1 > y) != (y2 > y) and x < x1 + (y - y1) * (x2 - x1) / (y2 - y1):
            found = not found
    return found


def struck(shapes: Iterable[object], box: Box) -> bool:
    """Say whether a stroke of *shapes* runs through the inside of *box*.

    A stroke along the edge of the box does not. A round shape counts as
    24 straight strokes. A text has no stroke.
    """
    return any(_through(box, a, b) for shape in shapes for a, b in pairwise(_path(shape)))


def _path(shape: object) -> list[tuple[float, float]]:
    """Return the corners of the line that the pen draws for *shape*, in order."""
    match shape:
        case Line():
            return [(shape.x1, shape.y1), (shape.x2, shape.y2)]
        case Polyline():
            return list(shape.points)
        case Polygon():
            return [*shape.points, shape.points[0]]
        case Rect():
            x0, y0, x1, y1 = shape.x, shape.y, shape.x + shape.w, shape.y + shape.h
            return [(x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)]
        case Circle() | Arc():
            start, end = (shape.start, shape.end) if isinstance(shape, Arc) else (0, 360)
            turns = [math.radians(start + (end - start) * i / 24) for i in range(25)]
            return [
                (shape.cx + shape.r * math.cos(a), shape.cy + shape.r * math.sin(a)) for a in turns
            ]
        case _:
            return []


def _through(box: Box, a: tuple[float, float], b: tuple[float, float]) -> bool:
    """Say whether the line from *a* to *b* runs through the inside of *box*."""
    low, high = 0.0, 1.0
    for start, step, first, size in (
        (a[0], b[0] - a[0], box.x, box.w),
        (a[1], b[1] - a[1], box.y, box.h),
    ):
        if abs(step) < _EPS:
            if not first + _EPS < start < first + size - _EPS:
                return False
            continue
        one, two = sorted(((first - start) / step, (first + size - start) / step))
        low, high = max(low, one), min(high, two)
    return high - low > _EPS


@dataclass(frozen=True)
class Text:
    """One line of text with its baseline at y.

    `anchor` says whether x is the start, the middle or the end of the
    text. `angle` turns the text about (x, y), clockwise. An angle of -90
    reads from the bottom up.
    """

    x: float
    y: float
    text: str
    role: Font
    anchor: Anchor = "start"
    angle: float = 0


@dataclass(frozen=True)
class Box:
    """A rectangle with its top left corner at (x, y), such as the area that a click on a group lands in."""

    x: float
    y: float
    w: float
    h: float

    def meets(self, other: Box) -> bool:
        """Say whether the two boxes overlap. Two boxes that only touch do not."""
        return (
            self.x + TOUCH < other.x + other.w
            and other.x + TOUCH < self.x + self.w
            and self.y + TOUCH < other.y + other.h
            and other.y + TOUCH < self.y + self.h
        )


# Two boxes that overlap by no more than this, in points, only touch.
TOUCH = 0.01


@dataclass(frozen=True)
class Image:
    """A picture of a `show=`, upright, with its top left corner at (x, y). It fills the whole rectangle."""

    x: float
    y: float
    w: float
    h: float
    picture: Picture | Layout


@dataclass(frozen=True)
class Group:
    """Shapes and groups that belong together, such as the symbol and labels of one part.

    `classes` name the kind of thing that the group draws, such as "part",
    "terminal", "wire" or "point". `data` names what the group draws in the
    built project, as pairs such as ("part", "OL1.trip") or ("wire",
    "OL1:96>C1:A1"). A writer writes each pair as an attribute, such as
    `data-part` in an SVG. One point or one wire can have a group on each of
    several sheets. `box` is the area that a click on the group lands in,
    or None.

    `href` is the number of the page that a click on the group opens, such
    as "4.1" (`Scene.page`), or None. A group with an `href` has a `box`
    too, because a link in a PDF is a rectangle. A cross-reference is such
    a group, with no shapes, over the text of the reference. A writer that
    does not write that page writes no link.
    """

    classes: tuple[str, ...]
    items: tuple[Item, ...]
    data: tuple[tuple[str, str], ...] = ()
    box: Box | None = None
    href: str | None = None


Shape: TypeAlias = Line | Polyline | Polygon | Arc | Circle | Rect | Text
Item: TypeAlias = Shape | Group


@dataclass(frozen=True)
class Scene:
    """One sheet: its size in points and what is drawn on it, in drawing order.

    `fit_dashes` is True when the writer fits the dashes of each dashed line
    to the length of the line, so that the line starts and ends on a dash
    (`ferrule.strokes`). The grid of `ferrule.grid` sets it.

    `page` is the number of the page as it prints, such as "4.1", which a
    link to the page names (`Group.href`). It is "" for a scene that is no
    page of a package. `pictures` holds the pictures of the page, which a
    writer draws after the items.
    """

    width: float
    height: float
    items: tuple[Item, ...] = field(default_factory=tuple)
    fit_dashes: bool = False
    page: str = ""
    pictures: tuple[Image, ...] = ()


def refs(item: Scene | Group) -> list[tuple[str, str]]:
    """Return the `data` pairs of every group in *item*, in drawing order, groups inside groups included."""
    found: list[tuple[str, str]] = []
    for child in item.items:
        if isinstance(child, Group):
            found.extend(child.data)
            found.extend(refs(child))
    return found
