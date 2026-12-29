"""Read a drawn page as a reader does: its references, its line numbers and its frame.

The checks here read the shapes of a scene alone, and no code of the
pages that placed them. `outside_frame()` reports a shape that reaches
above the frame or into the title band. `line_number_problems()` reports a
line that a reference names and that the border does not number.
`drawn_figures()` measures each figure from the shapes of its group.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass
from typing import assert_never

from ferrule.fonts import text_box
from ferrule.scene import (
    Arc,
    Circle,
    Group,
    Item,
    Line,
    Polygon,
    Polyline,
    Rect,
    Scene,
    Shape,
    Text,
)
from ferrule.style import STYLE, Style

Place = tuple[float, float]
Box4 = tuple[float, float, float, float]
EPS = 1e-6

# A reference names a sheet such as 4, or an extra page such as 4.1, then a
# zone row and column, or a line.
CITE = re.compile(r"\((\d+(?:\.\d+)?)-(?:([A-Z])-)?(\d+)\)")
# By hundreds, the last two digits are the line, and the rest is the page. A line past 99
# stands after a dash.
HUNDREDS = re.compile(r"\((\d+(?:\.\d+)?)()(\d\d|-\d{3,})\)")


def line_y(number: int, style: Style = STYLE) -> float:
    """Return the y of grid line *number*. Line 1 is the first grid line inside the inner frame."""
    unit = style.pitch.unit
    inner = style.margin + style.zone_band
    first = 0
    while first * unit < inner - EPS:
        first += 1
    return (first + number - 1) * unit


def cite_form(style: Style) -> re.Pattern[str]:
    """Return the pattern of a reference in *style*."""
    return HUNDREDS if style.border == "hundreds" else CITE


def cites(text: str, style: Style = STYLE) -> list[tuple[str, str, int]]:
    """Return each reference in *text* as (sheet, row, column), with the sheet as it prints.

    A reference to a line has the row "" and the line's number for the column.
    """
    return [(s, r, int(c.lstrip("-"))) for s, r, c in cite_form(style).findall(text)]


def outside_frame(scene: Scene, style: Style = STYLE) -> list[str]:
    """Return each shape of *scene* that reaches above the frame or below the top of the title band.

    The border and the title band are left out. A row too long for the
    sheet may still reach past the right side of the frame, so
    the check reads only the ys.
    """
    inner = style.margin + style.zone_band
    top, bottom = inner, style.page_height - inner - style.title_height
    found: list[str] = []

    def visit(item: Item) -> None:
        if isinstance(item, Group):
            if item.classes != ("border",):
                for child in item.items:
                    visit(child)
            return
        lo, hi = _ys(item, style)
        if lo < top - EPS or hi > bottom + EPS:
            found.append(f"{item} reaches from y {lo:.1f} to {hi:.1f}, past {top} to {bottom}")

    for item in scene.items:
        visit(item)
    return found


def line_number_problems(scenes: Mapping[str, Scene], style: Style = STYLE) -> list[str]:
    """Return each problem with the line numbers that the border of each page of *scenes* prints.

    *scenes* holds each page's scene by the page's number as it prints.
    The check reads the numbers as a reader does: the texts in the middle of
    the column beside the left rail. Each is the number of the line. By
    hundreds, it is what a reference to the line prints in its parentheses.
    The check reports a number that does not stand on its line, and a line
    that a reference on any page names and that is not numbered. It also
    reports a number that touches a tick or an edge of the column, and a
    shape that is not part of the border and that reaches into the column.
    A border with zones alone has no numbers, so it has no problems. A page
    with a table of a strip or the drawing of a cable can have no column. It then numbers no line.
    The check reports any other page that has no column.
    """
    if style.border == "zones":
        return []
    inner = style.margin + style.zone_band
    size = style.types["zone"].size
    named: dict[str, set[int]] = {}
    found: list[str] = []
    for page, scene in scenes.items():
        for shape in _flat(scene.items):
            if isinstance(shape, Text):
                for sheet, row, number in cites(shape.text, style):
                    if not row:
                        named.setdefault(sheet, set()).add(number)
        for item in scene.items:
            if isinstance(item, Group) and item.classes == ("border",):
                continue
            for shape in _flat((item,)):
                left = _box(shape, style)[0]
                if (edge := column_edge(scene, style)) is not None and left < edge - EPS:
                    found.append(f"{shape} on sheet {page} reaches into the column of line numbers")
    for page, scene in scenes.items():
        borders = [i for i in scene.items if isinstance(i, Group) and i.classes == ("border",)]
        shapes = [s for g in borders for s in _flat(g.items)]
        edge = column_edge(scene, style)
        tables = any(
            isinstance(i, Group) and i.classes in (("strip",), ("cable",)) for i in scene.items
        )
        if edge is None and not tables:
            found.append(f"sheet {page} has no column of line numbers")
        printed: set[int] = set()
        for t in shapes:
            if edge is None or not isinstance(t, Text) or abs(t.x - (inner + edge) / 2) > EPS:
                continue
            if style.border == "hundreds":
                number = next(
                    (n for sheet, _, n in cites(f"({t.text})", style) if sheet == page), 0
                )
            else:
                number = int(t.text) if re.fullmatch(r"\d\d+", t.text) else 0
            if not number:
                found.append(f"{t.text} on sheet {page} is no line number")
                continue
            printed.add(number)
            y = line_y(number, style)
            box = text_box(t.x, t.y, t.text, t.role, t.anchor, style)
            ticks = [
                min(s.x1, s.x2)
                for s in shapes
                if isinstance(s, Line) and abs(s.y1 - y) < EPS and abs(s.y2 - y) < EPS
            ]
            if box.x < inner or box.x + box.w >= min([edge, *(x for x in ticks if x < edge)]):
                found.append(f"{t.text} on sheet {page} is too wide for its column")
            if abs(t.y - size / 3 - y) > EPS:
                found.append(f"line {t.text} on sheet {page} prints at y {t.y}, off its line")
        for number in sorted(named.get(page, set()) - printed):
            found.append(f"line {number:02d} of sheet {page} is named and not numbered")
    return found


def column_edge(scene: Scene, style: Style) -> float | None:
    """Return the x of the line at the right of the column of line numbers inside the frame, or None.

    It is the first upright line of the border that starts at the top of the inner frame.
    """
    inner = style.margin + style.zone_band
    edges = (
        line.x1
        for group in scene.items
        if isinstance(group, Group) and group.classes == ("border",)
        for line in _flat(group.items)
        if isinstance(line, Line) and line.x1 == line.x2 > inner + EPS and line.y1 == inner
    )
    return min(edges, default=None)


def _ys(shape: Shape, style: Style) -> tuple[float, float]:
    """Return the highest and the lowest y that *shape* reaches."""
    match shape:
        case Line():
            return min(shape.y1, shape.y2), max(shape.y1, shape.y2)
        case Polyline() | Polygon():
            ys = [y for _, y in shape.points]
            return min(ys), max(ys)
        case Arc() | Circle():
            return shape.cy - shape.r, shape.cy + shape.r
        case Rect():
            return shape.y, shape.y + shape.h
        case Text():
            box = text_box(shape.x, shape.y, shape.text, shape.role, shape.anchor, style)
            if shape.angle:
                # A text turned a quarter turn reaches up or down from its baseline by its width.
                return shape.y - box.w, shape.y + box.w
            return box.y, box.y + box.h
    assert_never(shape)


def _box(shape: Shape, style: Style) -> Box4:
    """Return the box (x, y, w, h) that *shape* reaches."""
    lo, hi = _ys(shape, style)
    match shape:
        case Line():
            xs = [shape.x1, shape.x2]
        case Polyline() | Polygon():
            xs = [x for x, _ in shape.points]
        case Arc() | Circle():
            xs = [shape.cx - shape.r, shape.cx + shape.r]
        case Rect():
            xs = [shape.x, shape.x + shape.w]
        case Text():
            box = text_box(shape.x, shape.y, shape.text, shape.role, shape.anchor, style)
            # A text turned a quarter turn is as wide as it is tall when it is level.
            xs = [shape.x - box.h, shape.x + box.h] if shape.angle else [box.x, box.x + box.w]
        case _:
            assert_never(shape)
    return min(xs), lo, max(xs) - min(xs), hi - lo


def _flat(items: tuple[Item, ...]) -> list[Shape]:
    """Return every shape of *items*, at any depth of their groups, except the border's."""
    found: list[Shape] = []
    for item in items:
        if isinstance(item, Group):
            found += [] if item.classes == ("border",) else _shapes(item)
        else:
            found.append(item)
    return found


def _shapes(group: Group) -> list[Shape]:
    """Return every shape inside *group*, at any depth."""
    found: list[Shape] = []
    for item in group.items:
        if isinstance(item, Group):
            found += _shapes(item)
        else:
            found.append(item)
    return found


@dataclass(frozen=True)
class DrawnPin:
    """One terminal of a figure, read from the shapes that the scene draws for it.

    `pin` is the pin's id, such as "PLC1:X1", and `point` the point that
    the group names, or None. `at` is the middle of the terminal's circle.
    `zone` is the text of its reference, or None. `stubs` are the lines that
    leave the terminal through the face.
    """

    pin: str
    point: str | None
    at: Place
    zone: str | None
    stubs: tuple[tuple[Place, Place], ...]


@dataclass(frozen=True)
class DrawnJumper:
    """One jumper of a figure, read from its shapes: its point, its dots and the lines of its link."""

    point: str | None
    dots: tuple[Place, ...]
    links: tuple[tuple[Place, Place], ...]


@dataclass(frozen=True)
class DrawnFigure:
    """One figure, read from its group in the scene.

    `box` holds every shape of the group. `note` is the text that names
    the terminals on the device's other figures, with a space between two
    of its lines, or None.
    """

    device: str
    box: Box4
    pins: tuple[DrawnPin, ...]
    jumpers: tuple[DrawnJumper, ...]
    note: str | None


def drawn_figures(scene: Scene, style: Style = STYLE) -> list[DrawnFigure]:
    """Return each figure that *scene* draws, measured from the shapes of its group."""
    found: list[DrawnFigure] = []
    for item in scene.items:
        if not isinstance(item, Group) or item.classes != ("figure",):
            continue
        boxes = [_box(shape, style) for shape in _shapes(item)]
        x0, y0 = min(b[0] for b in boxes), min(b[1] for b in boxes)
        x1, y1 = max(b[0] + b[2] for b in boxes), max(b[1] + b[3] for b in boxes)
        pins: list[DrawnPin] = []
        jumpers: list[DrawnJumper] = []
        note: str | None = None
        for child in item.items:
            if isinstance(child, Text) and (note or child.text.startswith("rest: ")):
                # The lines of the note are the last texts of the figure.
                note = f"{note} {child.text}" if note else child.text
            if not isinstance(child, Group):
                continue
            data = dict(child.data)
            shapes = _shapes(child)
            lines = [shape for shape in shapes if isinstance(shape, Line)]
            circles = [shape for shape in shapes if isinstance(shape, Circle)]
            if child.classes == ("pin",):
                (circle,) = circles
                texts = [shape.text for shape in shapes if isinstance(shape, Text)]
                stubs = tuple(
                    ((line.x1, line.y1), (line.x2, line.y2))
                    for line in lines
                    if line.role == "line"
                )
                pins.append(
                    DrawnPin(
                        data["pin"],
                        data.get("point"),
                        (circle.cx, circle.cy),
                        texts[0] if texts else None,
                        stubs,
                    )
                )
            elif child.classes == ("jumper",):
                jumpers.append(
                    DrawnJumper(
                        data.get("point"),
                        tuple((circle.cx, circle.cy) for circle in circles),
                        tuple(((line.x1, line.y1), (line.x2, line.y2)) for line in lines),
                    )
                )
        found.append(
            DrawnFigure(
                dict(item.data)["figure"],
                (x0, y0, x1 - x0, y1 - y0),
                tuple(pins),
                tuple(jumpers),
                note,
            )
        )
    return found
