"""Write a scene as SVG text, with the standard library only.

Each `Group` of the scene becomes a `<g>` element with the group's classes
and a `data-` attribute for each pair in its `data`, such as
`data-wire="OL1:96>C1:A1"`. A page that shows the SVG finds a part, a wire
or a point by its id in the built project and changes its class (decisions
#136). The writer gives no element an `id`, because one point or wire can be
drawn on several sheets of one file.

Each shape gets its role as its class, such as `class="line"` or
`class="tag"`. One `<style>` block at the top of the file gives each role
its stroke or its text size from the style. The same scene always gives the
same text, byte for byte.
"""

from __future__ import annotations

import math
import xml.etree.ElementTree as ET

from ferrule.scene import Arc, Circle, Group, Item, Line, Polygon, Polyline, Rect, Scene, Text
from ferrule.style import STYLE, Style

FONT = "Helvetica, Arial, sans-serif"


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
            "stroke-linecap": "round",
            "stroke-linejoin": "round",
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
        _add(root, item)
    ET.indent(root, space=" ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


def _css(style: Style) -> str:
    """Return the rules of the `<style>` block: one for each stroke role and each text role."""
    rules = ["text{fill:black;stroke:none}", ".fill{fill:black}"]
    for role, pen in style.pens.items():
        dash = "" if pen.dash is None else f";stroke-dasharray:{_num(pen.dash)}"
        rules.append(f".{role}{{stroke-width:{_num(pen.width)}{dash}}}")
    for role, kind in style.types.items():
        bold = ";font-weight:bold" if kind.bold else ""
        rules.append(f"text.{role}{{font-size:{_num(kind.size)}px{bold}}}")
    return "\n" + "\n".join(rules) + "\n"


def _add(parent: ET.Element, item: Item) -> None:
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
                _add(element, child)
        case Line():
            attrs = {
                "class": item.role,
                "x1": _num(item.x1),
                "y1": _num(item.y1),
                "x2": _num(item.x2),
                "y2": _num(item.y2),
            }
            ET.SubElement(parent, "line", attrs)
        case Polyline():
            ET.SubElement(parent, "polyline", {"class": item.role, "points": _points(item.points)})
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
