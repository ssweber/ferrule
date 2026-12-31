"""Write a scene as SVG text, with the standard library only.

Each `Group` of the scene becomes a `<g>` element with the group's classes
and a `data-` attribute for each pair in its `data`, such as
`data-wire="OL1:96>C1:A1"`. A page that shows the SVG finds a part, a wire
or a point by its id in the built project and changes its class.
The writer gives no element an `id`, because one point or wire can be
drawn on several sheets of one file.

A click on a cross-reference opens the file of its page (`Group.href`). The
link is an area over the text with no ink, so the page looks the same with
and without it. `svg()` writes a link only to a page in *files*.

Each shape gets its role as its class, such as `class="line"` or
`class="tag"`. One `<style>` block at the top of the file gives each role
its stroke or its text size from the style. The same scene always gives the
same text, byte for byte.

`ferrule.strokes` says how each line ends and joins, and it fits the dashes
of a dashed line to its length. The writer prints fitted dashes in the
line's own `style` attribute, which overrides the rule of the line's role.

A picture is in the file, so the page needs no other file. The writer turns
a picture that is not stored upright, because the embedded picture doesn't
say that a viewer has to (`ferrule.pictures`). The SVG text of a layout is in
the file as the other tool wrote it, in an `<svg>` element that scales it
(`ferrule.layouts`).

The file names Helvetica and embeds no font. A browser without Helvetica uses
the next font of `FONT` that it has. The texts can be searched.
"""

from __future__ import annotations

import base64
import math
import xml.etree.ElementTree as ET
from collections.abc import Mapping, Set
from urllib.parse import quote

from ferrule.layouts import Layout
from ferrule.pictures import Picture
from ferrule.scene import (
    Arc,
    Circle,
    Group,
    Image,
    Item,
    Line,
    Polygon,
    Polyline,
    Rect,
    Scene,
    Text,
)
from ferrule.strokes import cap, dashes, join, num
from ferrule.style import STYLE, Pen, Style

# The page is placed with Helvetica's widths (fonts.py). Nimbus Sans and TeX Gyre
# Heros are copies of Helvetica. Arial, Liberation Sans and Arimo have Helvetica's widths
# for every ASCII character, and differ on a few others, such as ± and µ. A viewer with
# none of them falls back to sans-serif, whose widths can differ.
FONT = "Helvetica, 'Nimbus Sans', 'Nimbus Sans L', 'TeX Gyre Heros', Arial, 'Liberation Sans', Arimo, sans-serif"


def svg(scene: Scene, style: Style = STYLE, files: Mapping[str, str] | None = None) -> str:
    """Return *scene* as the text of an SVG file, with the sizes of *style*.

    *files* holds the name of the file of each page that a link can open,
    by the number of the page. The files stand in one folder. Without
    *files*, the text has no links.
    """
    root = ET.Element(
        "svg",
        {
            "xmlns": "http://www.w3.org/2000/svg",
            "width": f"{num(scene.width / 72)}in",
            "height": f"{num(scene.height / 72)}in",
            "viewBox": f"0 0 {num(scene.width)} {num(scene.height)}",
            "fill": "none",
            "stroke": "black",
            "stroke-linecap": cap(style),
            "stroke-linejoin": join(style),
            "font-family": FONT,
        },
    )
    rules = ET.SubElement(root, "style")
    # A white sheet, so that the drawing reads the same on a dark page.
    ET.SubElement(
        root,
        "rect",
        {
            "x": "0",
            "y": "0",
            "width": num(scene.width),
            "height": num(scene.height),
            "fill": "white",
            "stroke": "none",
        },
    )
    for item in scene.items:
        _add(root, item, style if scene.fit_dashes else None, files or {})
    layouts = ""
    for image in scene.pictures:
        if isinstance(image.picture, Layout):
            layouts += _layout(image, image.picture)
        else:
            ET.SubElement(root, "image", _picture(image, image.picture))
    rules.text = _css(style, {text.get("class") for text in root.iter("text")})
    ET.indent(root, space=" ")
    # The tree can't hold the text of a layout without parsing it.
    text = ET.tostring(root, encoding="unicode").removesuffix("</svg>")
    return f'<?xml version="1.0" encoding="UTF-8"?>\n{text}{layouts}</svg>\n'


def _css(style: Style, drawn: Set[str | None]) -> str:
    """Return the rules of the `<style>` block: one for each stroke role and each text role.

    *drawn* holds the roles of the texts of the page. Only the cover has a
    text of the role "package", so the other pages have no rule for it.
    """
    rules = ["text{fill:black;stroke:none}", ".fill{fill:black}"]
    for role, pen in style.pens.items():
        rule = [] if pen.dash is None else [pen.dash, *pen.between]
        dash = f";stroke-dasharray:{' '.join(map(num, rule))}" if rule else ""
        if (own := cap(style, role)) != cap(style):
            dash = f";stroke-linecap:{own}"
        rules.append(f".{role}{{stroke-width:{num(pen.width)}{dash}}}")
    for role, kind in style.types.items():
        if role == "package" and role not in drawn:
            continue
        bold = ";font-weight:bold" if kind.bold else ""
        rules.append(f"text.{role}{{font-size:{num(kind.size)}px{bold}}}")
    return "\n" + "\n".join(rules) + "\n"


def _add(parent: ET.Element, item: Item, fit: Style | None, files: Mapping[str, str]) -> None:
    """Add *item* to *parent*, with a link to each page that has a file in *files*.

    The dashes of each dashed line fit the pens of *fit*, unless *fit* is None.
    """
    match item:
        case Group():
            file = None if item.href is None else files.get(item.href)
            if file is not None:
                # In an address, a "#" would cut the name of the file.
                parent = ET.SubElement(parent, "a", {"href": quote(file)})
            elif item.href is not None and not item.items:
                # The page has no file, so a click on this area would open nothing.
                return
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
                        "x": num(box.x),
                        "y": num(box.y),
                        "width": num(box.w),
                        "height": num(box.h),
                        "stroke": "none",
                        "pointer-events": "all",
                    },
                )
            for child in item.items:
                _add(element, child, fit, files)
        case Line():
            attrs = {
                "class": item.role,
                "x1": num(item.x1),
                "y1": num(item.y1),
                "x2": num(item.x2),
                "y2": num(item.y2),
            }
            pen = None if fit is None else fit.pens[item.role]
            _fit(attrs, ((item.x1, item.y1), (item.x2, item.y2)), pen)
            ET.SubElement(parent, "line", attrs)
        case Polyline():
            attrs = {"class": item.role, "points": _points(item.points)}
            _fit(attrs, item.points, None if fit is None else fit.pens[item.role])
            ET.SubElement(parent, "polyline", attrs)
        case Polygon():
            role = f"{item.role} fill" if item.fill else item.role
            ET.SubElement(parent, "polygon", {"class": role, "points": _points(item.points)})
        case Arc():
            ET.SubElement(parent, "path", {"class": item.role, "d": _arc(item)})
        case Circle():
            attrs = {
                "class": f"{item.role} fill" if item.fill else item.role,
                "cx": num(item.cx),
                "cy": num(item.cy),
                "r": num(item.r),
            }
            ET.SubElement(parent, "circle", attrs)
        case Rect():
            attrs = {
                "class": item.role,
                "x": num(item.x),
                "y": num(item.y),
                "width": num(item.w),
                "height": num(item.h),
            }
            ET.SubElement(parent, "rect", attrs)
        case Text():
            attrs = {"class": item.role, "x": num(item.x), "y": num(item.y)}
            if item.anchor != "start":
                attrs["text-anchor"] = item.anchor
            if item.angle:
                attrs["transform"] = f"rotate({num(item.angle)} {num(item.x)} {num(item.y)})"
            ET.SubElement(parent, "text", attrs).text = item.text


def _layout(image: Image, layout: Layout) -> str:
    """Return the element that draws *layout* on the rectangle of *image*."""
    # Two decimals would round the height of a long and flat layout to 0.
    wide, high = num(image.w, 4), num(image.h, 4)
    place = f'x="{num(image.x)}" y="{num(image.y)}" width="{wide}" height="{high}"'
    size = f"0 0 {num(layout.width, 3)} {num(layout.height, 3)}"
    return f' <svg {place} viewBox="{size}">\n{layout.svg}\n </svg>\n'


def _picture(image: Image, picture: Picture) -> dict[str, str]:
    """Return the attributes of the element that draws *picture* on the rectangle of *image*."""
    a, b, c, d, e, f = picture.matrix
    x, y, wide, tall, turn = image.x, image.y, image.w, image.h, {}
    if picture.turn != 1:
        moved = (num(x + wide * e), num(y + tall * f))
        turn = {"transform": f"matrix({a} {b} {c} {d} {' '.join(moved)})"}
        x, y = 0.0, 0.0
        if picture.sideways:
            wide, tall = tall, wide
    return {
        "x": num(x),
        "y": num(y),
        "width": num(wide),
        "height": num(tall),
        **turn,
        # The rectangle has the shape of the picture. Without this, a viewer would fit the picture
        # to the rounded numbers and leave a thin line of paper beside it.
        "preserveAspectRatio": "none",
        "href": f"data:image/{picture.kind};base64,{base64.b64encode(picture.file).decode()}",
    }


def _fit(attrs: dict[str, str], points: tuple[tuple[float, float], ...], pen: Pen | None) -> None:
    """Add to *attrs* the dashes of *pen* that fit the path through *points*, unless *pen* is None."""
    rule = [] if pen is None else dashes(points, pen)
    if rule:
        attrs["style"] = f"stroke-dasharray:{' '.join(num(v) for v in rule)}"


def _arc(arc: Arc) -> str:
    def at(angle: float) -> tuple[float, float]:
        rad = math.radians(angle)
        return arc.cx + arc.r * math.cos(rad), arc.cy + arc.r * math.sin(rad)

    (x1, y1), (x2, y2) = at(arc.start), at(arc.end)
    large = 1 if arc.end - arc.start > 180 else 0
    r = num(arc.r)
    return f"M {num(x1)} {num(y1)} A {r} {r} 0 {large} 1 {num(x2)} {num(y2)}"


def _points(points: tuple[tuple[float, float], ...]) -> str:
    return " ".join(f"{num(x)},{num(y)}" for x, y in points)
