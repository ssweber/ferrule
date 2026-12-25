"""Draw every symbol of the ANSI set on one page, and compare the set with a git commit.

    uv run python devtools/specimen.py [--ref REF] [--out DIR]

The script draws each symbol of the ANSI set with the code in
`src/ferrule/symbols.py`, on one to four lines, in its normally open form
and, when it has one, its normally closed form. A symbol with a pin on its
bottom is drawn once more with the stub that the sheet draws when that pin
is used. Each of these drawings is made on a level path and again on an
upright path. Each pin is marked with a red dot. Each text slot is marked
with a blue cross at its anchor, and its text names the slot. A gray grid
of 0.1 inch sits behind each symbol, with pin "in" of line 0 on a grid
line.

The script writes `symbols.svg`, the whole set on one page, and one SVG for
each drawing in `cells/`. With `--ref`, it also draws the set with the code
of that commit, and writes `compare.html`. The page shows each drawing that
differs: the commit's, this tree's, and both on top of each other, the
commit's in red and this tree's in green. The output goes to `dist/specimen`,
which git ignores.
"""

from __future__ import annotations

import argparse
import html
import inspect
import io
import json
import re
import subprocess
import sys
import tarfile
import tempfile
import xml.etree.ElementTree as ET
from dataclasses import dataclass, fields, replace
from pathlib import Path
from typing import Any

ROOT = Path(__file__).resolve().parent.parent
OUT = ROOT / "dist" / "specimen"
SVG_NS = "http://www.w3.org/2000/svg"

# The size of one drawing, and the place of pin "in" of line 0 in it, in grid units. An
# upright drawing leaves more room on the left, for the texts that stack there.
CELL_W, CELL_H = 14, 18
LEFT, TOP = 4, 5
UPRIGHT_LEFT, UPRIGHT_TOP = 7, 4
# The page: a column for each number of lines, normally open then normally closed, then
# a column for each stub, on a level path and then on an upright path. A row heading over
# each row of drawings.
LINES = (1, 2, 3, 4)
HEADING = 3

# Colors of the marks. They are not in the style, because no sheet draws them.
MARKS_CSS = """
.specimen-grid line{stroke:#d8d8d8;stroke-width:0.3}
.specimen-pin circle{stroke:none;fill:#d00000}
.specimen-pin text{fill:#d00000}
.specimen-anchor line{stroke:#0050d0;stroke-width:0.4}
.specimen-caption text{fill:#606060}
"""

# The marks that an overlay draws once, in their own colors.
GUIDES = (".specimen-grid", ".specimen-anchor", ".specimen-caption")


@dataclass(frozen=True)
class Cell:
    """One drawing of the specimen: its name and its SVG text, and where it goes on the page."""

    name: str
    row: int
    column: int
    svg: str


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n", 1)[0])
    parser.add_argument("--ref", help="also draw the set at this git commit, and compare")
    parser.add_argument(
        "--out", type=Path, default=OUT, help=f"the folder to write (default {OUT})"
    )
    # Used by the script itself to draw the set of a commit, from that commit's src folder.
    parser.add_argument("--src", type=Path, help=argparse.SUPPRESS)
    args = parser.parse_args()
    if args.src is not None:
        sys.path.insert(0, str(args.src))
        import ferrule

        cells = [cell.__dict__ for cell in draw()]
        json.dump({"file": ferrule.__file__, "cells": cells}, sys.stdout)
        return 0
    after = draw()
    out: Path = args.out
    write(after, out)
    print(f"Wrote {out / 'symbols.svg'}")
    if args.ref is not None:
        before = draw_at(args.ref)
        if before is None:
            return 1
        write(before, out / "before")
        changed = compare(before, after, args.ref, out)
        print(f"{changed} drawings differ from {args.ref}. Wrote {out / 'compare.html'}")
    return 0


# ── Drawing ────────────────────────────────────────────────────────────


def draw() -> list[Cell]:
    """Return a drawing of every symbol of the set, and of every stub and small contact."""
    from ferrule import symbols
    from ferrule.style import STYLE

    cells: list[Cell] = []
    # The code of a commit before the symbol sets has one table, and no upright path.
    entries: Any = getattr(symbols, "ANSI", None) or symbols.SYMBOLS
    paths = (False, True) if hasattr(symbols, "ANSI") else (False,)
    # An upright path comes from the style. The code of an older commit takes
    # a flow, and before that a flag.
    turned: dict[str, Any] = {"upright": True}
    if "direction" in {field.name for field in fields(STYLE)}:
        from ferrule.flow import UPRIGHT
        from ferrule.style import PRESETS

        # An upright style can't have the border of the us preset, which counts lines. A
        # symbol does not read the border.
        border = PRESETS["iec"].border
        turned = {"style": replace(STYLE, direction=UPRIGHT, border=border)}
    elif "flow" in inspect.signature(symbols.symbol).parameters:
        from ferrule.flow import UPRIGHT

        turned = {"flow": UPRIGHT}
    # Symbols that share an entry draw the same. They share a row, named after them all.
    rows: dict[int, list[str]] = {}
    for name in sorted(entries):
        rows.setdefault(id(entries[name]), []).append(name)
    for row, names in enumerate(rows.values()):
        entry = entries[names[0]]
        label = " = ".join(names)
        column = 0
        for upright in paths:
            up = "-up" if upright else ""
            way = ", upright" if upright else ""
            kw = turned if upright else {}
            for nc in (False, True) if entry.nc else (False,):
                for lines in LINES:
                    sym = symbols.symbol(names[0], lines, nc, **kw)
                    name = f"{names[0]}-{lines}" + ("-nc" if nc else "") + up
                    caption = f"{lines} line" + ("s" if lines > 1 else "") + (", NC" if nc else "")
                    svg = _cell(sym, caption + way, label, None, STYLE, upright)
                    cells.append(Cell(name, row, column, svg))
                    column += 1
            for stub in ("earth", "ret"):
                for lines in LINES:
                    sym = symbols.symbol(names[0], lines, **kw)
                    if getattr(sym, stub, None) is None:
                        continue
                    name = f"{names[0]}-{lines}-{stub}{up}"
                    caption = f"{lines} line" + ("s" if lines > 1 else "") + f", {stub} stub"
                    svg = _cell(sym, caption + way, label, stub, STYLE, upright)
                    cells.append(Cell(name, row, column, svg))
                    column += 1
            # An older commit that this script draws has no `Entry.through`.
            for lines in LINES if getattr(entry, "through", None) else ():
                sym = symbols.symbol(names[0], lines, through=True, **kw)
                caption = f"{lines} line" + ("s" if lines > 1 else "") + ", with a return"
                svg = _cell(sym, caption + way, label, None, STYLE, upright)
                cells.append(Cell(f"{names[0]}-{lines}-through{up}", row, column, svg))
                column += 1
    row = len(rows)
    for column, nc in enumerate((False, True)):
        shapes = symbols.ref_mark(0, 0, nc)
        caption = "reference mark" + (", NC" if nc else "")
        cells.append(Cell(f"ref_mark{'-nc' if nc else ''}", row, column, _mark(shapes, caption)))
    return cells


def _cell(
    sym: Any, caption: str, label: str, stub: str | None, style: Any, upright: bool = False
) -> str:
    """Return the SVG of one symbol, with its slots filled and its pins and anchors marked."""
    from ferrule import symbols
    from ferrule.scene import Group, Line, Text

    unit = style.grid
    left, top = (UPRIGHT_LEFT, UPRIGHT_TOP) if upright else (LEFT, TOP)
    placed = symbols.place(sym, left * unit, top * unit)
    shapes: list[Any] = list(placed.shapes)
    found = getattr(placed, stub) if stub else None
    if hasattr(placed, "slots_for"):
        # The sheet moves the texts out of the stub's way, as ladder.py does.
        slots: list[Any] = list(placed.slots_for(found))
    else:
        slots = list(placed.slots)
        if found is not None:
            slots = [s for s in slots if _name(s) != "description"] + [found.description]
            if getattr(found, "name", None) is not None:
                slots.append(found.name)
    if found is not None:
        shapes.append(found.lead)
    texts: list[Any] = []
    anchors: list[Any] = []
    a = 1.5
    named = any(_name(s) == "pin" and s.pin is not None for s in slots)
    # A slot of a stack stands under one line of each slot above it. A box prints "port" in
    # place of "tag", and the specimen shows the tag.
    slots = [slot for slot in slots if _name(slot) != "port"]
    one: dict[Any, int] = {_name(slot): 1 for slot in slots}
    for slot in slots:
        y = placed.baseline(slot, one, style) if hasattr(placed, "baseline") else slot.y
        text = _slot_text(slot, named)
        if text:
            font = getattr(slot, "font", None) or slot.role
            texts.append(Text(slot.x, y, text, font, slot.anchor))
        anchors += [
            Line(slot.x - a, y - a, slot.x + a, y + a),
            Line(slot.x - a, y + a, slot.x + a, y - a),
        ]
    pins = [_pin(pin) for pin in placed.pins]
    items = [
        Group(("specimen-grid",), tuple(_grid(unit))),
        Group(("symbol",), tuple(shapes) + tuple(texts)),
        Group(("specimen-anchor",), tuple(anchors)),
        Group(("specimen-pin",), tuple(p for pair in pins for p in pair)),
        Group(("specimen-caption",), (Text(unit, 1.5 * unit, caption, "caption"),)),
    ]
    return _svg(items, label)


def _mark(shapes: list[Any], caption: str) -> str:
    """Return the SVG of the small contact under a coil, before a cross-reference."""
    from ferrule.scene import Group, Line, Text
    from ferrule.style import STYLE

    unit = STYLE.grid
    x0, y0 = LEFT * unit, TOP * unit
    moved = []
    for shape in shapes:
        assert isinstance(shape, Line)
        moved.append(Line(shape.x1 + x0, shape.y1 + y0, shape.x2 + x0, shape.y2 + y0, shape.role))
    items = [
        Group(("specimen-grid",), tuple(_grid(unit))),
        Group(("symbol",), tuple(moved)),
        Group(("specimen-caption",), (Text(unit, 1.5 * unit, caption, "caption"),)),
    ]
    return _svg(items, "ref_mark")


def _name(slot: Any) -> str:
    """Return the name of a slot. The code of a commit before the slot names calls it the role."""
    return getattr(slot, "name", None) or slot.role


def _slot_text(slot: Any, named: bool) -> str:
    """Return the text that names a slot: its name, or for a pin's name, the pin and the line.

    *named* is True for a symbol with a slot for each pin's name. Its slots
    with no pin are the middles of the lines of a box, and they get no text,
    so that they do not cover the names of the pins. A slot whose text
    another slot prints, such as the strip of a level terminal, gets none.
    """
    if getattr(slot, "into", None) is not None:
        return ""
    name = _name(slot)
    if name == "pin":
        if slot.pin is None:
            return "" if named else "mark"
        return f"{slot.pin}{slot.line}"
    return {"tag": "TAG", "rail": "RAIL"}.get(name, name)


def _pin(pin: Any) -> tuple[Any, ...]:
    from ferrule.scene import Circle, Text

    dot = Circle(pin.x, pin.y, 1.2, "symbol", fill=True)
    if pin.name in ("in", "out"):
        return (dot,)
    # Pin "earth" and pin "return" have no slot for their names, so the mark names them.
    return dot, Text(pin.x + 3, pin.y + 2, pin.name, "pin")


def _grid(unit: float) -> list[Any]:
    from ferrule.scene import Line

    w, h = CELL_W * unit, CELL_H * unit
    lines = [Line(i * unit, 2 * unit, i * unit, h, "grid") for i in range(CELL_W + 1)]
    lines += [Line(0, j * unit, w, j * unit, "grid") for j in range(2, CELL_H + 1)]
    return lines


def _svg(items: list[Any], label: str) -> str:
    from ferrule.scene import Scene
    from ferrule.style import STYLE
    from ferrule.svg import svg

    unit = STYLE.grid
    text = svg(Scene(CELL_W * unit, CELL_H * unit, tuple(items)))
    root = ET.fromstring(text)
    style = root.find(f"{{{SVG_NS}}}style")
    assert style is not None
    style.text = (style.text or "") + MARKS_CSS
    root.set("data-row", label)
    ET.register_namespace("", SVG_NS)
    return ET.tostring(root, encoding="unicode") + "\n"


# ── Writing ────────────────────────────────────────────────────────────


def write(cells: list[Cell], out: Path) -> None:
    """Write each cell's SVG to `cells/`, and every cell on one page as `symbols.svg`."""
    (out / "cells").mkdir(parents=True, exist_ok=True)
    for old in (out / "cells").glob("*.svg"):
        old.unlink()
    for cell in cells:
        (out / "cells" / f"{cell.name}.svg").write_text(cell.svg, encoding="utf-8")
    (out / "symbols.svg").write_text(page(cells), encoding="utf-8")


def page(cells: list[Cell]) -> str:
    """Return one SVG with every cell, a row for each entry of the set under its names."""
    from ferrule.svg import FONT

    ET.register_namespace("", SVG_NS)
    unit = 7.2
    w, h = CELL_W * unit, (CELL_H + HEADING) * unit
    columns = max(c.column for c in cells) + 1
    rows = max(c.row for c in cells) + 1
    width, height = columns * w, rows * h
    root = ET.Element(
        f"{{{SVG_NS}}}svg",
        {
            "width": f"{width / 72:.2f}in",
            "height": f"{height / 72:.2f}in",
            "viewBox": f"0 0 {width:.2f} {height:.2f}",
            "font-family": FONT,
        },
    )
    ET.SubElement(root, f"{{{SVG_NS}}}rect", {"width": "100%", "height": "100%", "fill": "white"})
    labels: dict[int, str] = {}
    for cell in cells:
        child = ET.fromstring(cell.svg)
        labels[cell.row] = child.get("data-row", "")
        child.set("x", f"{cell.column * w:.2f}")
        child.set("y", f"{cell.row * h + HEADING * unit:.2f}")
        child.set("width", f"{w:.2f}")
        child.set("height", f"{CELL_H * unit:.2f}")
        root.append(child)
    for row, label in labels.items():
        heading = ET.SubElement(
            root,
            f"{{{SVG_NS}}}text",
            {"x": f"{unit:.2f}", "y": f"{row * h + 2 * unit:.2f}", "font-size": "10"},
        )
        heading.text = label
    ET.indent(root, space=" ")
    return '<?xml version="1.0" encoding="UTF-8"?>\n' + ET.tostring(root, encoding="unicode") + "\n"


# ── Comparing with a commit ────────────────────────────────────────────


def draw_at(ref: str) -> list[Cell] | None:
    """Return the cells that the code of commit *ref* draws, or None if that code cannot draw them."""
    commit = subprocess.run(
        ["git", "-C", str(ROOT), "rev-parse", "--verify", "--quiet", "--end-of-options"]
        + [f"{ref}^{{commit}}"],
        capture_output=True,
        text=True,
    )
    if commit.returncode != 0:
        print(f"git does not know the commit {ref}.", file=sys.stderr)
        return None
    found = subprocess.run(
        ["git", "-C", str(ROOT), "archive", "--format=tar", commit.stdout.strip(), "src/ferrule"],
        capture_output=True,
    )
    if found.returncode != 0:
        print(f"git could not read src/ferrule at {ref}:", file=sys.stderr)
        print(found.stderr.decode(errors="replace"), file=sys.stderr)
        return None
    with tempfile.TemporaryDirectory() as folder:
        src = Path(folder).resolve() / "src"
        with tarfile.open(fileobj=io.BytesIO(found.stdout)) as tar:
            tar.extractall(folder, filter="data")
        drawn = subprocess.run(
            [sys.executable, "-I", __file__, "--src", str(src)],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
    if drawn.returncode != 0:
        print(f"The code at {ref} could not draw the set:", file=sys.stderr)
        print(drawn.stderr, file=sys.stderr)
        return None
    report = json.loads(drawn.stdout)
    # The installed ferrule must not stand in for the code of the commit.
    if not Path(report["file"]).resolve().is_relative_to(src):
        print(f"The drawing of {ref} imported {report['file']}.", file=sys.stderr)
        return None
    return [Cell(**cell) for cell in report["cells"]]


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
    """Return one SVG that draws *before* in red and *after* in green, each at half opacity."""
    ET.register_namespace("", SVG_NS)
    new = ET.fromstring(after)
    keep = ("width", "height", "viewBox")
    root = ET.Element(f"{{{SVG_NS}}}svg", {k: new.attrib[k] for k in keep})
    ET.SubElement(root, f"{{{SVG_NS}}}rect", {"width": "100%", "height": "100%", "fill": "white"})
    css = ET.SubElement(root, f"{{{SVG_NS}}}style")
    css.text = ""
    for text, scope, color in ((before, "before", "#d00000"), (after, "after", "#008000")):
        svg = ET.fromstring(text)
        attrs = {k: v for k, v in svg.attrib.items() if k not in (*keep, "data-row")}
        attrs.update({"class": scope, "stroke": color, "opacity": "0.5"})
        group = ET.SubElement(root, f"{{{SVG_NS}}}g", attrs)
        for child in svg:
            if child.tag == f"{{{SVG_NS}}}style":
                css.text += scoped(child.text or "", scope, color)
            elif child.get("fill") != "white":
                # Each copy leaves out its white sheet, so that the copy under it shows.
                group.append(child)
    return ET.tostring(root, encoding="unicode") + "\n"


def compare(before: list[Cell], after: list[Cell], ref: str, out: Path) -> int:
    """Write `compare.html`, with each drawing that differs from *ref*, and return how many differ."""
    old = {cell.name: cell.svg for cell in before}
    new = {cell.name: cell.svg for cell in after}
    (out / "overlay").mkdir(parents=True, exist_ok=True)
    for stale in (out / "overlay").glob("*.svg"):
        stale.unlink()
    changed = [n for n in new if n in old and old[n] != new[n]]
    added = [n for n in new if n not in old]
    gone = [n for n in old if n not in new]
    r = html.escape(ref)
    parts = [
        "<!doctype html><meta charset='utf-8'>",
        f"<title>Symbols against {r}</title>",
        "<style>body{font-family:sans-serif}section{margin:1em 0}"
        "img{border:1px solid #ccc;width:300px;margin-right:8px}</style>",
        f"<h1>Symbols against {r}</h1>",
        f"<p>{len(changed)} changed, {len(added)} new, {len(gone)} gone, "
        f"{len(new) - len(changed) - len(added)} the same. "
        f"<a href='symbols.svg'>This tree</a>, <a href='before/symbols.svg'>{r}</a>.</p>",
    ]
    for name in changed:
        (out / "overlay" / f"{name}.svg").write_text(overlay(old[name], new[name]), "utf-8")
        n = html.escape(name)
        parts.append(
            f"<section><h2>{n}</h2>"
            f"<img src='before/cells/{n}.svg' title='{r}'>"
            f"<img src='cells/{n}.svg' title='this tree'>"
            f"<img src='overlay/{n}.svg' title='{r} in red, this tree in green'></section>"
        )
    for title, names, folder in (("New", added, "cells"), ("Gone", gone, "before/cells")):
        if names:
            parts.append(f"<h2>{title}</h2>")
            parts += [f"<img src='{folder}/{html.escape(n)}.svg'>" for n in names]
    (out / "compare.html").write_text("\n".join(parts) + "\n", encoding="utf-8")
    return len(changed)


if __name__ == "__main__":
    sys.exit(main())
