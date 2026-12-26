"""What specimen.py and pages.py share: the files of a commit, and two drawings on top of each other."""

from __future__ import annotations

import io
import re
import subprocess
import sys
import tarfile
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SVG_NS = "http://www.w3.org/2000/svg"

# The marks that an overlay of two symbols draws once, in their own colors.
GUIDES = (".specimen-grid", ".specimen-anchor", ".specimen-caption")

# What an SVG says about its size, and the elements that draw nothing themselves.
SIZE = ("width", "height", "viewBox")
INKLESS = {f"{{{SVG_NS}}}{tag}" for tag in ("svg", "g", "style")}

# The gray of a shape that is in both copies of an overlay. The copy of the commit hides it.
SAME_CSS = """
.before .same{display:none}
.after .same{stroke:#a0a0a0}
.after .same.fill{fill:#a0a0a0}
.after text.same{fill:#a0a0a0;stroke:none}
"""


def unpack(ref: str, paths: tuple[str, ...], folder: Path) -> bool:
    """Write the files that *paths* had at commit *ref* to *folder*, and say whether git found them.

    If git does not find them, the function prints why.
    """
    commit = subprocess.run(
        ["git", "-C", str(ROOT), "rev-parse", "--verify", "--quiet", "--end-of-options"]
        + [f"{ref}^{{commit}}"],
        capture_output=True,
        text=True,
    )
    if commit.returncode != 0:
        print(f"git does not know the commit {ref}.", file=sys.stderr)
        return False
    found = subprocess.run(
        ["git", "-C", str(ROOT), "archive", "--format=tar", commit.stdout.strip(), *paths],
        capture_output=True,
    )
    if found.returncode != 0:
        print(f"git could not read {', '.join(paths)} at {ref}:", file=sys.stderr)
        print(found.stderr.decode(errors="replace"), file=sys.stderr)
        return False
    with tarfile.open(fileobj=io.BytesIO(found.stdout)) as tar:
        tar.extractall(folder, filter="data")
    return True


def scoped(css: str, scope: str, color: str) -> str:
    """Return the rules of *css* for the group of class *scope* only, with each color *color*.

    Every `<style>` block of an SVG applies to the whole file. So each copy
    in an overlay keeps its rules inside its own group.
    """
    rules = []
    for rule in css.split("\n"):
        if "{" not in rule:
            continue
        selectors, body = rule.split("{", 1)
        if selectors.startswith(GUIDES):
            # The grid, the anchor crosses and the caption are the same in both
            # copies: the copy of the commit hides them, and this tree's keeps its colors.
            body = "display:none}" if scope == "before" else body
        else:
            body = re.sub(r"#[0-9a-fA-F]{6}|black", color, body)
        rules.append(",".join(f".{scope} {s.strip()}" for s in selectors.split(",")) + "{" + body)
    return "\n" + "\n".join(rules) + "\n"


def overlay(before: str, after: str) -> str:
    """Return one SVG that draws the shapes of *before* in red and the shapes of *after* in green.

    A shape that is in both is gray. Where a red shape and a green one
    cover each other, the ink is black. The SVG is as wide as the wider of
    the two and as high as the higher.
    """
    ET.register_namespace("", SVG_NS)
    old, new = ET.fromstring(before), ET.fromstring(after)
    both = shapes(old).keys() & shapes(new).keys()
    width, height = map(max, size(before), size(after))
    paper = (f"{width / 72:g}in", f"{height / 72:g}in", f"0 0 {width:g} {height:g}")
    root = ET.Element(f"{{{SVG_NS}}}svg", dict(zip(SIZE, paper, strict=True)))
    ET.SubElement(root, f"{{{SVG_NS}}}rect", {"width": "100%", "height": "100%", "fill": "white"})
    css = ET.SubElement(root, f"{{{SVG_NS}}}style")
    css.text = ""
    for svg, scope, color in ((old, "before", "#d00000"), (new, "after", "#008000")):
        for key, found in shapes(svg).items():
            if key in both:
                for shape in found:
                    shape.set("class", f"{shape.get('class', '')} same")
        attrs = {k: v for k, v in svg.attrib.items() if k not in (*SIZE, "data-row")}
        attrs.update({"class": scope, "stroke": color, "style": "mix-blend-mode:multiply"})
        group = ET.SubElement(root, f"{{{SVG_NS}}}g", attrs)
        for child in svg:
            if child.tag == f"{{{SVG_NS}}}style":
                css.text += scoped(child.text or "", scope, color)
            elif child.get("fill") != "white":
                # Each copy leaves out its white sheet, so that the copy under it shows.
                group.append(child)
    css.text += SAME_CSS
    return ET.tostring(root, encoding="unicode") + "\n"


def size(svg: str) -> tuple[float, float]:
    """Return the width and the height of *svg* in points."""
    _, _, width, height = ET.fromstring(svg).attrib["viewBox"].split()
    return float(width), float(height)


Shape = tuple[object, ...]
"""What decides how one shape of an SVG looks. Two shapes with the same `Shape` draw the same ink."""


def shapes(svg: ET.Element) -> dict[Shape, list[ET.Element]]:
    """Return the lines, curves and texts of *svg* that have ink, by what decides how each looks."""
    around = tuple(sorted((k, v) for k, v in svg.items() if k not in (*SIZE, "data-row")))
    css = (svg.findtext(f"{{{SVG_NS}}}style") or "").split("\n")
    found: dict[Shape, list[ET.Element]] = {}
    for shape in svg.iter():
        if len(shape) or shape.tag in INKLESS or shape.get("stroke") == "none":
            continue
        roles = shape.get("class", "").split()
        # The rule of a role sets the width of its lines, or the size of its texts.
        rules = tuple(r for r in css if r.split("{")[0].rpartition(".")[2] in roles)
        key = (shape.tag, shape.text, tuple(sorted(shape.items())), rules, around)
        found.setdefault(key, []).append(shape)
    return found


def changed(before: str, after: str) -> list[tuple[float, float]]:
    """Return the ends and centers of the shapes that are in only one of two SVGs."""
    old, new = shapes(ET.fromstring(before)), shapes(ET.fromstring(after))
    return [
        point
        for key in old.keys() ^ new.keys()
        for shape in (old.get(key) or new[key])
        for point in _points(shape)
    ]


def _points(shape: ET.Element) -> list[tuple[float, float]]:
    """Return points that say where *shape* is: its ends, its corners or its center."""
    at = {k: float(shape.get(k, 0)) for k in ("x", "y", "width", "height", "x1", "y1", "x2", "y2")}
    match shape.tag.rpartition("}")[2]:
        case "line":
            return [(at["x1"], at["y1"]), (at["x2"], at["y2"])]
        case "polyline" | "polygon":
            pairs = (pair.split(",") for pair in shape.get("points", "").split())
            return [(float(x), float(y)) for x, y in pairs]
        case "path":
            # `ferrule.svg` writes an arc as "M x y A r r 0 large 1 x y".
            words = shape.get("d", "").split()
            return [(float(words[1]), float(words[2])), (float(words[-2]), float(words[-1]))]
        case "circle":
            return [(float(shape.get("cx", 0)), float(shape.get("cy", 0)))]
        case _:
            return [(at["x"], at["y"]), (at["x"] + at["width"], at["y"] + at["height"])]
