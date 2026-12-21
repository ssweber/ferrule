"""Write a scene as SVG text, with the standard library only.

Each `Group` of the scene becomes a `<g>` element with the group's classes
and a `data-` attribute for each pair in its `data`, such as
`data-wire="OL1:96>C1:A1"`. A page that shows the SVG finds a part, a wire
or a point by its id in the built project and changes its class.
The writer gives no element an `id`, because one point or wire can be
drawn on several sheets of one file.

Each shape gets its role as its class, such as `class="line"` or
`class="tag"`. One `<style>` block at the top of the file gives each role
its stroke or its text size from the style. The same scene always gives the
same text, byte for byte. Every line ends and joins round, or as the look
of the style says (`ferrule.style.Look`). With a look, a solid line in
the role "line", such as a wire, ends as `Look.wire_cap` says.

The file names Helvetica and embeds no font. Every PDF reader has Helvetica with
the widths that placed the texts, and a text in it can be searched.

A scene of the grid asks for fitted dashes (`Scene.fit_dashes`). Then the
writer fits the dashes of each dashed line to the length of the line, so
that the line starts and ends on a full dash. `fitted()` returns the dash
and the gap. The writer prints them in the line's own `style` attribute,
which overrides the rule of the line's role. It rounds the gap to two
decimals and then the dash up, from the printed gap, so that the last dash
reaches the end of the line. The writer fits each straight run of a dashed
polyline in the same way, so a dash stands on each side of every corner. A
scene that does not ask for fitted dashes draws each dashed line with the
dash of its pen.
"""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET
from itertools import pairwise

from ferrule.scene import Arc, Circle, Group, Item, Line, Polygon, Polyline, Rect, Scene, Text
from ferrule.style import STYLE, Style

# The page is placed with Helvetica's widths (fonts.py). Nimbus Sans and TeX Gyre
# Heros are copies of Helvetica. Arial, Liberation Sans and Arimo have Helvetica's widths
# for every ASCII character, and differ on a few others, such as ± and µ. A viewer with
# none of them falls back to sans-serif, whose widths can differ.
FONT = "Helvetica, 'Nimbus Sans', 'Nimbus Sans L', 'TeX Gyre Heros', Arial, 'Liberation Sans', Arimo, sans-serif"


def svg(scene: Scene, style: Style = STYLE) -> str:
    """Return *scene* as the text of an SVG file, with the sizes of *style*."""
    root = ET.Element(
        "svg",
        {
            "xmlns": "http://www.w3.org/2000/svg",
            "width": f"{_num(scene.width / 72)}in",
            "height": f"{_num(scene.height / 72)}in",
            "viewBox": f"0 0 {_num(scene.width)} {_num(scene.height)}",
            "fill": "none",
            "stroke": "black",
            "stroke-linecap": style.look.cap if style.look else "round",
            "stroke-linejoin": style.look.join if style.look else "round",
            "font-family": FONT,
        },
    )
    ET.SubElement(root, "style").text = _css(style)
    # A white sheet, so that the drawing reads the same on a dark page.
    ET.SubElement(
        root,
        "rect",
        {
            "x": "0",
            "y": "0",
            "width": _num(scene.width),
            "height": _num(scene.height),
            "fill": "white",
            "stroke": "none",
        },
    )
    for item in scene.items:
        _add(root, item, style if scene.fit_dashes else None)
    ET.indent(root, space=" ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def _css(style: Style) -> str:
    """Return the rules of the `<style>` block: one for each stroke role and each text role."""
    rules = ["text{fill:black;stroke:none}", ".fill{fill:black}"]
    for role, pen in style.pens.items():
        dash = "" if pen.dash is None else f";stroke-dasharray:{_num(pen.dash)}"
        if role == "line" and pen.dash is None and style.look is not None:
            dash = f";stroke-linecap:{style.look.wire_cap}"
        rules.append(f".{role}{{stroke-width:{_num(pen.width)}{dash}}}")
    for role, kind in style.types.items():
        bold = ";font-weight:bold" if kind.bold else ""
        rules.append(f"text.{role}{{font-size:{_num(kind.size)}px{bold}}}")
    return "\n" + "\n".join(rules) + "\n"


def fitted(length: float, dash: float) -> tuple[float, float]:
    """Return the dash and the gap that fill *length* with whole dashes.

    *dash* is the dash of a pen, and the pen leaves a gap as long. The
    count of dashes is `round((length + dash) / (2 * dash))`, and at least
    1. The gap stays *dash*. The dash stretches or shrinks so that the
    dashes and the gaps between them fill *length* exactly. When the count
    is 1, one dash fills the whole length.
    """
    count = max(1, round((length + dash) / (2 * dash)))
    return (length - (count - 1) * dash) / count, dash


def _dashes(points: str, dash: float) -> list[float]:
    """Return the dashes and the gaps, in turn, that fit the path through *points*, as the file prints it.

    For a path with no corner, that is one dash and one gap, because SVG repeats
    them. At a corner, the last dash of one straight run and the first dash of
    the next make one dash.
    """
    corners = [tuple(float(v) for v in point.split(",")) for point in points.split(" ")]
    rule: list[float] = []
    for (x1, y1), (x2, y2) in pairwise(corners):
        length = math.hypot(x2 - x1, y2 - y1)
        if length == 0:
            continue
        on, off = fitted(length, dash)
        count = round((length + off) / (on + off))
        gap = round(off, 2)
        up = math.ceil((length - (count - 1) * gap) / count * 100 - 1e-6) / 100
        if len(corners) == 2:
            return [up, gap]
        run = [up, gap] * (count - 1) + [up]
        rule = [*rule[:-1], rule[-1] + run[0], *run[1:]] if rule else run
    return rule


def _add(parent: ET.Element, item: Item, fit: Style | None) -> None:
    """Add *item* to *parent*, and fit the dashes of each dashed line to the pens of *fit* unless it is None."""
    match item:
        case Group():
            if item.href is not None:
                parent = ET.SubElement(parent, "a", {"href": item.href})
            attrs: dict[str, str] = {}
            if item.classes:
                attrs["class"] = " ".join(item.classes)
            for key, value in item.data:
                attrs[f"data-{key}"] = value
            element = ET.SubElement(parent, "g", attrs)
            if item.box is not None:
                # An invisible rectangle that takes the clicks on the group.
                box = item.box
                ET.SubElement(
                    element,
                    "rect",
                    {
                        "x": _num(box.x),
                        "y": _num(box.y),
                        "width": _num(box.w),
                        "height": _num(box.h),
                        "stroke": "none",
                        "pointer-events": "all",
                    },
                )
            for child in item.items:
                _add(element, child, fit)
        case Line():
            attrs = {
                "class": item.role,
                "x1": _num(item.x1),
                "y1": _num(item.y1),
                "x2": _num(item.x2),
                "y2": _num(item.y2),
            }
            dash = None if fit is None else fit.pens[item.role].dash
            _fit(attrs, _points(((item.x1, item.y1), (item.x2, item.y2))), dash)
            ET.SubElement(parent, "line", attrs)
        case Polyline():
            attrs = {"class": item.role, "points": _points(item.points)}
            _fit(attrs, attrs["points"], None if fit is None else fit.pens[item.role].dash)
            ET.SubElement(parent, "polyline", attrs)
        case Polygon():
            role = f"{item.role} fill" if item.fill else item.role
            ET.SubElement(parent, "polygon", {"class": role, "points": _points(item.points)})
        case Arc():
            ET.SubElement(parent, "path", {"class": item.role, "d": _arc(item)})
        case Circle():
            attrs = {
                "class": f"{item.role} fill" if item.fill else item.role,
                "cx": _num(item.cx),
                "cy": _num(item.cy),
                "r": _num(item.r),
            }
            ET.SubElement(parent, "circle", attrs)
        case Rect():
            attrs = {
                "class": item.role,
                "x": _num(item.x),
                "y": _num(item.y),
                "width": _num(item.w),
                "height": _num(item.h),
            }
            ET.SubElement(parent, "rect", attrs)
        case Text():
            attrs = {"class": item.role, "x": _num(item.x), "y": _num(item.y)}
            if item.anchor != "start":
                attrs["text-anchor"] = item.anchor
            if item.angle:
                attrs["transform"] = f"rotate({_num(item.angle)} {_num(item.x)} {_num(item.y)})"
            ET.SubElement(parent, "text", attrs).text = item.text


def _fit(attrs: dict[str, str], points: str, dash: float | None) -> None:
    """Add to *attrs* the dashes that fit the path through *points*, unless *dash* is None."""
    rule = [] if dash is None else _dashes(points, dash)
    if rule:
        attrs["style"] = f"stroke-dasharray:{' '.join(_num(v) for v in rule)}"


def _arc(arc: Arc) -> str:
    def at(angle: float) -> tuple[float, float]:
        rad = math.radians(angle)
        return arc.cx + arc.r * math.cos(rad), arc.cy + arc.r * math.sin(rad)

    (x1, y1), (x2, y2) = at(arc.start), at(arc.end)
    large = 1 if arc.end - arc.start > 180 else 0
    r = _num(arc.r)
    return f"M {_num(x1)} {_num(y1)} A {r} {r} 0 {large} 1 {_num(x2)} {_num(y2)}"


def _points(points: tuple[tuple[float, float], ...]) -> str:
    return " ".join(f"{_num(x)},{_num(y)}" for x, y in points)


def _num(value: float) -> str:
    """Return *value* with at most two decimals and no trailing zeros, such as "12.5"."""
    text = f"{value:.2f}".rstrip("0").rstrip(".")
    return "0" if text in ("-0", "") else text
