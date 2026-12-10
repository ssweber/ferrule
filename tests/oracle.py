"""Check a laid-out sheet against the built project, without trusting the layout's own labels.

The layout labels each line with a point, and `Board` checks the lines
against those labels. This check reads where the lines are and which point
the built project has each pin on. It also reads the point of each rail's
name and of each mark at the end of a line: an arrow to or from another
sheet, or the terminal that ends a Return pin. It groups the lines that
touch, and reports five kinds of problem:

- "join": a group of lines touches pins, rail names or marks of two points;
- "label": a line's label differs from the point of the pins, rail names
  and marks that its group touches;
- "open": a line touches a pin that the build left on no point;
- "loose": no line touches a pin that a row draws a wire to;
- "false": a line is on no point of the build, or it names a wire that the
  build does not have or has on another point.

A drawing with an error finding may have a "loose" pin, because the build
leaves some pins open. It may have none of the other problems.
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Mapping
from dataclasses import dataclass, fields, is_dataclass
from itertools import pairwise
from typing import assert_never

from ferrule import symbols, xref
from ferrule.built import (
    BuiltEnd,
    BuiltItem,
    BuiltLines,
    BuiltPartRef,
    BuiltPinAt,
    BuiltPoint,
    BuiltPointRef,
    BuiltPower,
    BuiltProject,
    BuiltRailRef,
    BuiltRow,
    BuiltSheet,
)
from ferrule.fonts import text_box
from ferrule.layout import MarkPlace, PartPlace, Placements, SheetPlan
from ferrule.rungs import row_ends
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


def on_straight(p: Place, a: Place, b: Place) -> bool:
    """Say whether *p* lies on the level or upright line from *a* to *b*."""
    return (
        min(a[0], b[0]) - EPS <= p[0] <= max(a[0], b[0]) + EPS
        and min(a[1], b[1]) - EPS <= p[1] <= max(a[1], b[1]) + EPS
        and (abs(a[0] - b[0]) < EPS or abs(a[1] - b[1]) < EPS)
    )


def loads(built: BuiltProject) -> set[int]:
    """Return the `id()` of each part reference that ends a row as a load."""
    found: set[int] = set()

    def walk(item: BuiltPower | BuiltRow | BuiltEnd) -> None:
        if isinstance(item, BuiltEnd):
            if item.kind == "load":
                found.add(id(item.item))
            return
        for child in item.body:
            walk(child)

    for sheet in built.sheets:
        for block in sheet.blocks:
            walk(block)
    return found


def pin_points(ref: BuiltPartRef, load: bool) -> dict[tuple[str, int], tuple[str | None, bool]]:
    """Return the built point of each drawn pin of *ref*, and whether a row draws a wire to it.

    The key is the pin's side, "in" or "out", and its line. A load's "out"
    pins are its Return pins in the order that the built project lists them.
    """
    out: dict[tuple[str, int], tuple[str | None, bool]] = {}
    returns: dict[str, BuiltPinAt] = {}
    for i, pins in enumerate(ref.pins):
        if not pins:
            continue
        out["in", i] = (pins[0].point, pins[0].wire is not None)
        if load:
            for pin in pins[1:]:
                returns.setdefault(pin.pin, pin)
        else:
            out["out", i] = (pins[-1].point, False)
    for j, pin in enumerate(returns.values()):
        out["out", j] = (pin.point, pin.wire is not None)
    return out


def problems(built: BuiltProject, plan: SheetPlan) -> list[tuple[str, str]]:
    """Return each problem of *plan* as its kind and a sentence that describes it."""
    ends = loads(built)
    lines = list(plan.wires)
    straights = [list(pairwise(line.points)) for line in lines]
    parent = list(range(len(lines)))

    def group(i: int) -> int:
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    def touches(i: int, j: int) -> bool:
        tips = (lines[i].points[0], lines[i].points[-1])
        return any(on_straight(tip, a, b) for tip in tips for a, b in straights[j])

    for i in range(len(lines)):
        for j in range(i + 1, len(lines)):
            if touches(i, j) or touches(j, i):
                parent[group(i)] = group(j)
    truth: dict[int, set[str]] = {}
    where: dict[int, set[str]] = {}
    found: list[tuple[str, str]] = []
    points = {p.id for p in built.points}
    wires = {w.id: w.point for w in built.wires}
    for line in lines:
        at = f"from {line.points[0]} to {line.points[-1]}"
        if line.point not in points:
            found.append(("false", f"the line {at} is on {line.point}, no point of the build"))
        if line.wire is not None and line.wire not in wires:
            found.append(("false", f"the line {at} names {line.wire}, no wire of the build"))
        elif line.wire is not None and wires[line.wire] != line.point:
            found.append(
                ("false", f"the line {at} of {line.wire} is on {line.point}, not on its point")
            )
    earth_rails = {rail.name for rail in built.rails if rail.earth}
    for part in plan.parts:
        sym = symbols.symbol(part.symbol, len(part.ys), part.ref.nc)
        known = pin_points(part.ref, id(part.ref) in ends)
        placed = symbols.place(sym, part.x, part.ys[0])
        if part.earth:
            # The stub to the earth mark starts at the pin that the device's `.pin()` puts
            # on an earth rail. The build says which point that pin is on.
            earth = placed.pin("earth", 0)
            assert earth is not None
            device = next(d for d in built.devices if d.tag == part.ref.device)
            pins = [
                f"{device.tag}:{pin}"
                for entry in device.pinned
                if getattr(entry.target, "name", None) in earth_rails
                and getattr(entry.target, "kind", None) == "rail"
                for pin in entry.pins
            ]
            on = [p.id for p in built.points if pins and pins[0] in p.pins]
            hit = [
                i
                for i in range(len(lines))
                if any(on_straight((earth.x, earth.y), a, b) for a, b in straights[i])
            ]
            if not hit or not on:
                found.append(("loose", f"no line touches the earth pin of {part.name}"))
            for i in hit:
                for point in on:
                    truth.setdefault(group(i), set()).add(point)
                    where.setdefault(group(i), set()).add(f"{pins[0]} on {point}")
        if part.ret:
            # The stub to the name of a return starts at the Return pins that no part of the
            # device holds. The build says which point they are on (decisions #175).
            ret = placed.pin("return", 0)
            assert ret is not None
            device = next(d for d in built.devices if d.tag == part.ref.device)
            first = f"{device.tag}:{device.returns[0]}"
            on = [p.id for p in built.points if first in p.pins]
            hit = [
                i
                for i in range(len(lines))
                if any(on_straight((ret.x, ret.y), a, b) for a, b in straights[i])
            ]
            if not hit or not on:
                found.append(("loose", f"no line touches the return pin of {part.name}"))
            for i in hit:
                for point in on:
                    truth.setdefault(group(i), set()).add(point)
                    where.setdefault(group(i), set()).add(f"{first} on {point}")
        for p in placed.pins:
            if (p.name == "earth" and part.earth) or (p.name == "return" and part.ret):
                continue
            pin = f"{part.name} {p.name} {p.line}"
            point, wired = known.get((p.name, p.line), (None, False))
            hit = [
                i
                for i in range(len(lines))
                if any(on_straight((p.x, p.y), a, b) for a, b in straights[i])
            ]
            if not hit and wired and point is not None:
                found.append(("loose", f"no line touches {pin}, which is on {point}"))
            for i in hit:
                if point is None:
                    found.append(("open", f"a line touches {pin}, which is on no point"))
                    continue
                truth.setdefault(group(i), set()).add(point)
                where.setdefault(group(i), set()).add(f"{pin} on {point}")
    # An arrow to or from another sheet, or the terminal that ends a Return pin, sits at the
    # end of the lines of its point.
    for mark in plan.marks:
        if mark.kind == "dot" or mark.point is None:
            continue
        for i, line in enumerate(lines):
            tips = (line.points[0], line.points[-1])
            if any(abs(t[0] - mark.x) < EPS and abs(t[1] - mark.y) < EPS for t in tips):
                truth.setdefault(group(i), set()).add(mark.point)
                where.setdefault(group(i), set()).add(f"{mark.kind} mark on {mark.point}")
    # The name of a rail stands over the top end of the rail's upright line. The layout puts
    # its baseline 3 pt over that end, or 13 pt when an arrow from another sheet sits there
    # (`label_gap` and `arrow` in `style.py`). This test assumes that no other upright line
    # starts within 20 pt under a rail's name.
    for label in plan.labels:
        if label.role != "rail" or label.point is None:
            continue
        for i, line in enumerate(lines):
            top = min((line.points[0], line.points[-1]), key=lambda q: q[1])
            upright = abs(line.points[0][0] - line.points[-1][0]) < EPS
            if upright and abs(top[0] - label.x) < EPS and 0 <= top[1] - label.y <= 20:
                truth.setdefault(group(i), set()).add(label.point)
                where.setdefault(group(i), set()).add(f"rail {label.text} on {label.point}")
    for root, points in truth.items():
        if len(points) > 1:
            found.append(("join", f"lines join {sorted(points)}: {sorted(where[root])[:6]}"))
    for i, line in enumerate(lines):
        points = truth.get(group(i), set())
        if len(points) == 1 and line.point not in points:
            found.append(("label", f"a line of {line.point} is on {next(iter(points))}"))
    return found


# ── Cross-references (decisions #155) ─────────────────────────────────

# A reference names a sheet such as 4, or an extra page such as 4.1 (decisions #156), then a
# zone row and column, or a line (decisions #180).
CITE = re.compile(r"\((\d+(?:\.\d+)?)-(?:([A-Z])-)?(\d+)\)")


def line_y(number: int, style: Style = STYLE) -> float:
    """Return the y of grid line *number*. Line 1 is the first grid line inside the inner frame (decisions #180)."""
    unit = style.pitch.unit
    inner = style.margin + style.zone_band
    first = 0
    while first * unit < inner - EPS:
        first += 1
    return (first + number - 1) * unit


def in_zone(
    cite: tuple[str, str, int],
    sheet: str,
    box: tuple[float, float, float, float],
    style: Style = STYLE,
) -> bool:
    """Say whether the box (x, y, w, h) on *sheet* touches the zone or the line that *cite* names.

    *sheet* is the sheet's number as it prints, such as "4.1". A cite with
    no row, such as ("4", "", 6), names line 6. The box touches it when the
    line's y is within the box. A row too
    long for the sheet has places right of the frame (design §5). Such a
    place is in the zone of the frame's right column. Nothing is drawn
    above or below the frame (`outside_frame()`), so the y of a place is
    read as it is.
    """
    number, row, column = cite
    if number != sheet:
        return False
    if not row:
        y, h = box[1], box[3]
        return y - EPS <= line_y(column, style) <= y + h + EPS
    m = style.margin
    right, bottom = style.page_width - m, style.page_height - m
    col_w = (right - m) / style.zone_columns
    row_h = (bottom - m) / len(style.zone_rows)
    left = m + (column - 1) * col_w
    top = m + style.zone_rows.index(row) * row_h
    x, y, w, h = box
    x0, x1 = min(max(x, m), right), min(max(x + w, m), right)
    return (
        x0 <= left + col_w + EPS
        and left <= x1 + EPS
        and y <= top + row_h + EPS
        and top <= y + h + EPS
    )


def cites(text: str) -> list[tuple[str, str, int]]:
    """Return each reference in *text* as (sheet, row, column), with the sheet as it prints.

    A reference to a line has the row "" and the line's number for the column.
    """
    return [(s, r, int(c)) for s, r, c in CITE.findall(text)]


def outside_frame(scene: Scene, style: Style = STYLE) -> list[str]:
    """Return each shape of *scene* that reaches above the frame or below the top of the title band.

    The border and the title band are left out. A row too long for the
    sheet may still reach past the right side of the frame (design §5), so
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
    The check reads the numbers as a reader does: the two-digit texts of
    the border, in the middle of the left band when `Border.rows` is
    "lines", and in the middle of the column inside the frame when
    `Border.rail_lines` is set. It reports a number that does not stand
    on its line, and a line that a reference on any page names and that
    is not numbered in each of those places. With `rail_lines`, it also
    reports a shape that is not part of the border and that reaches into
    the column (decisions #180).
    """
    border = style.border
    inner = style.margin + style.zone_band
    places: list[float] = []
    if border.rows == "lines":
        places.append(style.margin + style.zone_band / 2)
    if border.rail_lines:
        places.append(inner + style.zone_band / 2)
    size = style.types["zone"].size
    named: dict[str, set[int]] = {}
    found: list[str] = []
    for page, scene in scenes.items():
        for shape in _flat(scene.items):
            if isinstance(shape, Text):
                for sheet, row, number in cites(shape.text):
                    if not row:
                        named.setdefault(sheet, set()).add(number)
        if not border.rail_lines:
            continue
        for item in scene.items:
            if isinstance(item, Group) and item.classes == ("border",):
                continue
            for shape in _flat((item,)):
                left = _box(shape, style)[0]
                if left < inner + style.zone_band - EPS:
                    found.append(f"{shape} on sheet {page} reaches into the column of line numbers")
    for page, scene in scenes.items():
        borders = [i for i in scene.items if isinstance(i, Group) and i.classes == ("border",)]
        texts = [s for g in borders for s in _flat(g.items) if isinstance(s, Text)]
        for x in places:
            printed: set[int] = set()
            for t in texts:
                if abs(t.x - x) > EPS or not re.fullmatch(r"\d\d", t.text):
                    continue
                number = int(t.text)
                printed.add(number)
                if abs(t.y - size / 3 - line_y(number, style)) > EPS:
                    found.append(f"line {t.text} on sheet {page} prints at y {t.y}, off its line")
            for number in sorted(named.get(page, set()) - printed):
                found.append(f"line {number:02d} of sheet {page} is named and not numbered")
    return found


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


def reference_problems(
    built: BuiltProject, placements: Placements, style: Style = STYLE
) -> list[str]:
    """Return each reference of *placements* that names no place where its target is drawn.

    The check reads which part moves which from the built devices, and where
    each part and each arrow is drawn from the places of the parts and the
    marks. It reports a reference whose zone holds no drawing of its
    target, and a drawing of a target that no reference names. On a layout
    that set no block aside, of a build with no error finding, it also
    reports a wrong count of "spare" and
    of "(not drawn)". It counts a part as spare when none of its pins is on
    a point of the build, and as not drawn when a pin is on a point and no
    sheet draws the part.
    """
    found: list[str] = []
    # A build with an error finding leaves some pins on no point by mistake, so the counts of
    # "spare" and "(not drawn)" hold only for a build with none and with no block set aside.
    errors = any(f.level == "error" for f in built.findings)
    aside = errors or any(plan.asides for plan in placements.sheets)
    movers: dict[tuple[str, str], tuple[str, ...]] = {}
    mover_of: dict[tuple[str, str], str] = {}
    # Each part with no pin on a point. With no error finding, a pin on no point is unused.
    free: set[tuple[str, str]] = set()
    for device in built.devices:
        for mover, moved in device.moves.items():
            movers[device.tag, mover] = moved
            for part in moved:
                mover_of[device.tag, part] = mover
        for part in device.parts:
            if all(device.points.get(pin) is None for pin in part.pins):
                free.add((device.tag, part.name))
    # Every place where a sheet draws each part: the sheet, the box and whether it is NC.
    drawn: dict[tuple[str, str], list[tuple[str, tuple[float, float, float, float], bool]]] = {}
    for plan in placements.sheets:
        for place in plan.parts:
            if place.kind == "part" and place.ref.part is not None:
                b = place.box
                drawn.setdefault((place.ref.device, place.ref.part), []).append(
                    (plan.label, (b.x, b.y, b.w, b.h), place.ref.nc)
                )

    def missing(
        targets: list[list[tuple[str, Box4]]], named: list[tuple[str, str, int]], what: str
    ) -> None:
        """Report a cite in no zone of a target, and a target with no cite in any of its zones.

        A target is drawn at one place or more, such as a name over the
        arrows of several lines. A cite of any of them names the target.
        """
        for cite in named:
            if not any(in_zone(cite, s, box, style) for group in targets for s, box in group):
                found.append(f"{what} names {cite}, where its target is not drawn")
        for group in targets:
            if not any(in_zone(cite, s, box, style) for cite in named for s, box in group):
                found.append(f"{what} names no zone of its target on sheet {group[0][0]}")

    for plan in placements.sheets:
        for place in plan.parts:
            if place.kind != "part" or place.ref.part is None:
                continue
            key = (place.ref.device, place.ref.part)
            what = f"{place.name} on sheet {plan.label}"
            # `figure_problems` checks the line that points to a figure (decisions #158).
            lines = [r for r in place.refs if not r.figure]
            texts = [r.text for r in lines]
            # With no block set aside, a part reads "(not drawn)" only for a wired part that no
            # sheet draws: the part that moves it, or a part that it moves.
            unmoved = key in mover_of and (key[0], mover_of[key]) not in drawn
            hidden = [
                part
                for part in movers.get(key, ())
                if (key[0], part) not in drawn and (key[0], part) not in free
            ]
            if not unmoved:
                count = sum(1 for t in texts if "not drawn" in t)
                if not aside and count != len(hidden):
                    found.append(f"{what} reads (not drawn) {count} times, not {len(hidden)}")
            if key in movers:
                targets = [t for part in movers[key] for t in drawn.get((key[0], part), [])]
                named = [c for t in texts for c in cites(t)]
                missing([[(s, box)] for s, box, _ in targets], named, what)
                for ref in lines:
                    for cite in cites(ref.text):
                        if not any(
                            in_zone(cite, s, box, style) and (ref.contact == "nc") == nc
                            for s, box, nc in targets
                        ):
                            found.append(f"{what} draws {cite} with the wrong contact")
                spare = sum(
                    1
                    for part in movers[key]
                    if (key[0], part) not in drawn and (key[0], part) in free
                )
                if not aside and texts.count("spare") != spare:
                    found.append(f"{what} reads spare {texts.count('spare')} times, not {spare}")
            elif key in mover_of:
                targets = drawn.get((key[0], mover_of[key]), [])
                named = [c for t in texts for c in cites(t)]
                missing([[(s, box)] for s, box, _ in targets], named, what)
            elif texts:
                found.append(f"{what} moves nothing and is moved by nothing, yet has references")
        # Each name at an arrow: the arrows on the other side of its points. These checks read
        # the layout's own pairs. `break_problems` checks the arrows of a page break against the
        # order of the pages. The arrow down under a rail prints no name, so its label is the
        # references alone. A rail under an arrow prints its references on a line under its
        # name, centred on the rail (decisions #157).
        refs = [label for label in plan.labels if label.role == "xref"]
        under = STYLE.types["xref"].size + STYLE.text_gap
        for label in plan.labels:
            if label.arrow is None:
                continue
            side = label.arrow.side
            points = label.arrow.points
            pairs = label.arrow.pairs

            def other(end: xref.End, side: str = side) -> str:
                # A rail under an arrow answers both names and arrows down (decisions #157).
                return "from" if side == "to" else ("down" if end.pair is not None else "to")

            # Each name on the other side of a shared point, drawn at the marks of its arrows.
            groups = [
                [
                    (p.label, (m.x, m.y, 0.0, 0.0))
                    for m in p.marks
                    if m.kind == other(o.arrow) and m.point in o.arrow.points
                ]
                for p in placements.sheets
                for o in p.labels
                if o.arrow is not None
                and o.arrow.side != side
                and o.arrow.points & points
                and o.arrow.pairs & pairs
            ]
            targets = [group for group in groups if group]
            if label.role == "xref":
                after = [label]
            elif label.role == "rail" and side == "from":
                after = [
                    r
                    for r in refs
                    if r.point == label.point
                    and abs(r.x - label.x) < EPS
                    and abs(r.y - label.y - under) < EPS
                ]
            else:
                after = [
                    r for r in refs if r.y == label.y and r.x > label.x and r.point == label.point
                ]
            if not targets and not after:
                continue
            what = f"the name {label.text!r} on sheet {plan.label}"
            if len(after) != 1:
                found.append(f"{what} has {len(after)} labels of references after it")
                continue
            if not aside and "not drawn" in after[0].text:
                found.append(f"{what} reads (not drawn) with no block set aside")
            missing(targets, cites(after[0].text), what)
    return found


# ── Rail arrows at a page break (decisions #157) ──────────────────────


def _drawn_for_a_name(place: PartPlace, starts: set[str | None]) -> bool:
    """Say whether *place* is a terminal or a core that a page draws again for a block.

    A page that starts a block from a name draws a terminal or a core on the
    name's point again, where the wires of the block start. That drawing
    belongs to the block that the name starts, *starts* being the points of
    the page's arrows that start one.
    """
    return place.kind in ("terminal", "core") and any(
        pin.point in starts for pins in place.ref.pins for pin in pins
    )


def break_problems(built: BuiltProject, placements: Placements, style: Style = STYLE) -> list[str]:
    """Return a line for each rail arrow at a page break that the order of the pages contradicts.

    This check reads only the pages, their order and the build. It does not
    read which break the layout says that an arrow belongs to. These must
    hold:

    - An arrow down under a rail stands at the lowest y that the lines of
      its point reach on its page.
    - The references under it cite one arrow: an arrow that starts a rail
      of the same point on the first later page of the sheet that draws one.
      That page can draw two such arrows, one where a row that a break
      split goes on and one where the rest of its block goes on. Then the
      arrow down can cite either one, and no other arrow down cites it.
      An arrow under the bracket of a name of several points does not
      count. That name prints its zones once, beside its bracket. The
      arrow down cites the next start of the rail (decisions #157).
    - The references over the arrow that it cites, under the rail's name,
      cite the arrow down back. When that arrow is the arrow of a row's
      name, the same references also cite the row's arrows, and
      `reference_problems` checks those.
    - Each arrow that starts a rail under its name on a later page of the
      sheet prints a zone, and each zone that names a page of the sheet
      names an arrow down that cites it back, or the arrow of a row's name.
    - A block on the sheet's top level that draws parts on several pages
      is split by a break. The block's first page holds its first piece.
      Each later page holds another piece when the page prints, over the
      block's highest part on it, the name of a rail that the block starts
      from. A later block on the page can name
      the same rails lower down, and such a name heads no piece. A
      rail that the block starts from, or that its `ret=` names, goes on
      from one piece to the next when the earlier piece draws lines of its
      point and the later piece prints its name. The `ret=` rail goes on
      only when a part of the earlier piece has a pin on its point, outside
      a nested block with a `ret=` of its own: otherwise the earlier piece
      draws no right rail of its own. It then ends at an arrow
      down on the earlier piece and starts under an arrow on the later one.
      Where the break falls inside a row, the rail ends instead at an arrow
      of #156 on the earlier piece.
    """

    points = {p.id: p for p in built.points}
    found: list[str] = []
    by_sheet: dict[int, list[SheetPlan]] = {}
    for plan in placements.sheets:
        by_sheet.setdefault(plan.number, []).append(plan)
    for number, plans in by_sheet.items():
        # Each arrow that starts a rail and that an arrow down pairs with, by its page and place.
        taken: set[tuple[str, float, float]] = set()
        for k, plan in enumerate(plans):
            for m in plan.marks:
                if m.kind != "down":
                    continue
                what = f"the arrow down on {m.point} on sheet {plan.label}"
                low = max(
                    (y for w in plan.wires if w.point == m.point for _, y in w.points),
                    default=m.y,
                )
                if low > m.y + EPS:
                    found.append(f"{what} stands above the foot of its rail, at {low}")
                page = next(
                    (
                        p
                        for p in plans[k + 1 :]
                        if any(
                            f.kind == "from" and f.point == m.point and not _bracketed(p, f)
                            for f in p.marks
                        )
                    ),
                    None,
                )
                if page is None:
                    found.append(f"{what} starts no rail on a later page of its sheet")
                    continue
                # A page can start a rail of one point twice: once where a row that a break
                # split goes on, and once where the rest of its block goes on. Either one
                # can pair with this arrow, but each pairs with one arrow down only.
                starts = [
                    (_cite(page.label, f.x, f.y, style), f)
                    for f in page.marks
                    if f.kind == "from" and f.point == m.point and not _bracketed(page, f)
                ]
                under = _refs_near(plan, m.point, m.x, m.y, m.y + NEAR)
                back = _cite(plan.label, m.x, m.y, style)
                # The arrows that this one's zone names, and that name this one back.
                pairs = [
                    f
                    for cite, f in starts
                    if under == [cite] and back in _refs_near(page, m.point, f.x, f.y - NEAR, f.y)
                ]
                if not pairs:
                    found.append(
                        f"{what} prints {under}, and no arrow on sheet {page.label} that starts"
                        f" its rail prints {back} back, of {[cite for cite, _ in starts]}"
                    )
                    continue
                top = pairs[0]
                if (page.label, top.x, top.y) in taken:
                    found.append(f"{what} cites {under[0]}, which another arrow down cites too")
                taken.add((page.label, top.x, top.y))
        found += _start_problems(plans, style)
        sheet = next(s for s in built.sheets if s.number == number)
        starts = [{m.point for m in plan.marks if m.kind == "from"} for plan in plans]

        for block in sheet.blocks:
            parts = {(ref.device, ref.part) for ref in _part_refs(block)}
            drawn = [
                k
                for k, plan in enumerate(plans)
                if any(
                    (p.ref.device, p.ref.part) in parts and not _drawn_for_a_name(p, starts[k])
                    for p in plan.parts
                )
            ]
            if len(drawn) < 2:
                continue

            def lead(item: object) -> str | None:
                match item:
                    case BuiltRailRef():
                        return next((p.id for p in built.points if item.name in p.rails), None)
                    case BuiltPartRef():
                        return _supply_output(item, points)
                return None

            sources = {p for p in map(lead, block.sources) if p is not None}
            rails = sources | ({p} if (p := lead(block.ret)) is not None else set())

            def named(
                plan: SheetPlan, parts: set[tuple[str, str | None]] = parts
            ) -> set[str | None]:
                # Only the names over the block's highest part on the page head its piece.
                # A later block on the page can name the same rails lower down.
                top = min(min(p.ys) for p in plan.parts if (p.ref.device, p.ref.part) in parts)
                return {lab.point for lab in plan.labels if lab.role == "rail" and lab.y < top}

            own = {(ref.device, ref.part) for ref in _own_part_refs(block)}

            def reaches(
                plan: SheetPlan, point: str, own: set[tuple[str, str | None]] = own
            ) -> bool:
                # Whether a part of the block on the page has a pin on the point. A nested
                # block with a `ret=` of its own draws its own right rail, so its parts
                # start none of this block's.
                devices = {p.ref.device for p in plan.parts if (p.ref.device, p.ref.part) in own}
                return any(pin.split(":")[0] in devices for pin in points[point].pins)

            pieces = [drawn[0]] + [k for k in drawn[1:] if named(plans[k]) & sources]
            for a, b in pairwise(pieces):
                before, after = plans[a], plans[b]
                for point in sorted(rails):
                    if point not in named(after):
                        continue
                    if not any(w.point == point for w in before.wires):
                        continue
                    if point not in sources and not reaches(before, point):
                        # The `ret=` rail starts at the first Return pin that reaches it. An
                        # earlier piece whose parts reach none draws no right rail of its own,
                        # so the later piece starts it as a new rail, under its name.
                        continue
                    # A break inside a row ends the row's points at arrows of #156 instead,
                    # and `reference_problems` pairs those.
                    if not any(m.kind in ("down", "to") and m.point == point for m in before.marks):
                        found.append(
                            f"the rail {point} goes on from sheet {before.label} to sheet"
                            f" {after.label}, and sheet {before.label} has no arrow down on it"
                        )
                    if not any(m.kind == "from" and m.point == point for m in after.marks):
                        found.append(
                            f"the rail {point} goes on from sheet {before.label} to sheet"
                            f" {after.label}, and sheet {after.label} has no arrow over it"
                        )
    return found


def _bracketed(plan: SheetPlan, mark: MarkPlace) -> bool:
    """Say whether the arrow *mark* stands under the bracket of a name of several points.

    Such a name prints its zones once, beside its bracket. No arrow down
    pairs with a rail under it (decisions #157).
    """
    for bracket in plan.brackets:
        xs = [x for x, _ in bracket.points]
        ys = {y for _, y in bracket.points}
        if len(ys) != 1:
            # An upright bracket stands right of the arrows where a row ends. It is not over
            # rails.
            continue
        (y,) = ys
        if min(xs) - EPS <= mark.x <= max(xs) + EPS and y < mark.y < y + NEAR:
            return True
    return False


def _one_name(plan: SheetPlan, mark: MarkPlace, point: str | None) -> bool:
    """Say whether *mark* is the first arrow of a name whose bracket stands beside an arrow on *point*.

    A reference to a name of several points cites the zone of the name's
    first arrow, the topmost one beside its bracket (`xref.End.spot`).
    That arrow can be on another point.
    """
    for bracket in plan.brackets:
        xs = [x for x, _ in bracket.points]
        ys = [y for _, y in bracket.points]
        if min(ys) == max(ys):
            # A level bracket stands over rails, not beside arrows.
            continue

        def beside(m: MarkPlace, xs: list[float] = xs, ys: list[float] = ys) -> bool:
            return m.x < min(xs) and min(ys) - EPS <= m.y <= max(ys) + EPS and min(xs) - m.x < NEAR

        arrows = [o for o in plan.marks if o.kind == "to" and beside(o)]
        if not any(o.point == point for o in arrows):
            continue
        first = min(arrows, key=lambda o: o.y)
        if (mark.x, mark.y) == (first.x, first.y):
            return True
    return False


def _start_problems(plans: list[SheetPlan], style: Style = STYLE) -> list[str]:
    """Return a line for each arrow over a rail on a later page of a sheet that no arrow explains.

    *plans* holds the pages of one sheet, in order. Each arrow that starts
    a rail under its name on a page after the first prints at least one
    zone. Each zone that names a page of the same sheet names an arrow on
    the rail's point there: an arrow down that cites this arrow back, or
    the arrow of a row's name, which `reference_problems` pairs. When that
    name has several points, the zone can name the first arrow of the name,
    on another point beside the same bracket.
    """
    found: list[str] = []
    by_label = {plan.label: plan for plan in plans}
    for plan in plans[1:]:
        for f in plan.marks:
            # A rail on no point, which a drawing with an error finding can have, pairs with
            # nothing.
            if (
                f.kind != "from"
                or f.point is None
                or not any(
                    lab.role == "rail"
                    and lab.arrow is not None
                    and lab.arrow.side == "from"
                    and lab.point == f.point
                    and abs(lab.x - f.x) < EPS
                    and f.y - NEAR < lab.y < f.y
                    for lab in plan.labels
                )
            ):
                continue
            what = f"the arrow over the rail {f.point} on sheet {plan.label}"
            zones = _refs_near(plan, f.point, f.x, f.y - NEAR, f.y)
            if not zones:
                found.append(f"{what} prints no zone")
                continue
            back = _cite(plan.label, f.x, f.y, style)
            for zone in zones:
                page = by_label.get(zone.strip("()").rsplit("-", 2)[0])
                if page is None:
                    continue
                downs = [
                    m
                    for m in page.marks
                    if m.kind == "down"
                    and m.point == f.point
                    and _cite(page.label, m.x, m.y, style) == zone
                    and back in _refs_near(page, m.point, m.x, m.y, m.y + NEAR)
                ]
                names = [
                    m
                    for m in page.marks
                    if m.kind == "to"
                    and _cite(page.label, m.x, m.y, style) == zone
                    and (m.point == f.point or _one_name(page, m, f.point))
                ]
                if not downs and not names:
                    found.append(
                        f"{what} cites {zone}, and no arrow down there on its point cites it back"
                    )
    return found


# How far from an arrow the references that belong to it can stand.
NEAR = 4 * STYLE.arrow + 2 * (STYLE.types["xref"].size + STYLE.text_gap)


def _cite(page: str, x: float, y: float, style: Style = STYLE) -> str:
    """Return the reference that page *page* prints for (x, y), such as "(4.1-B-7)" or "(4.1-06)".

    The zones split the page inside the margin into `zone_columns` columns
    and one row for each letter of `zone_rows`. A place past the last
    column or row is in that column or row. A reference by line names the
    grid line at *y*, which is the line of an arrow.
    """
    if style.border.cites == "line":
        number = 1
        while line_y(number, style) < y - EPS:
            number += 1
        return f"({page}-{number:02d})"
    m = style.margin
    col_w = (style.page_width - 2 * m) / style.zone_columns
    row_h = (style.page_height - 2 * m) / len(style.zone_rows)
    column = min(max(int((x - m) // col_w), 0), style.zone_columns - 1)
    row = min(max(int((y - m) // row_h), 0), len(style.zone_rows) - 1)
    return f"({page}-{style.zone_rows[row]}-{column + 1})"


def _supply_output(ref: BuiltPartRef, points: Mapping[str, BuiltPoint]) -> str | None:
    """Return the id of the point of a named rail that the supply output *ref* starts, or None.

    A supply output has one pin on each line, and its first pin is on a
    point that a rail names. A part with a pin on each side of a line, such
    as a fuse fed from a rail, starts no rail.
    """
    first = ref.pins[0] if ref.pins else ()
    if len(first) != 1 or first[0].point is None:
        return None
    point = points.get(first[0].point)
    if point is None or point.origin != "rail" or not point.name:
        return None
    return point.id


def _refs_near(plan: SheetPlan, point: str | None, x: float, low: float, high: float) -> list[str]:
    """Return each reference on *point* centred on *x* that *plan* prints between *low* and *high*."""
    return [
        ref
        for lab in plan.labels
        if lab.role == "xref" and lab.point == point and abs(lab.x - x) < EPS and low < lab.y < high
        for ref in re.findall(r"\([^)]*\)", lab.text)
    ]


def _part_refs(item: object) -> list[BuiltPartRef]:
    """Return every part that *item* names, at any depth of its rows and blocks."""
    if isinstance(item, BuiltPartRef):
        return [item]
    if isinstance(item, tuple | list):
        return [ref for one in item for ref in _part_refs(one)]
    if is_dataclass(item) and not isinstance(item, type):
        return [ref for f in fields(item) for ref in _part_refs(getattr(item, f.name))]
    return []


def _own_part_refs(block: BuiltPower) -> list[BuiltPartRef]:
    """Return the parts of *block* that end on its `ret=` rail, past nested blocks with their own."""

    def walk(item: object) -> list[BuiltPartRef]:
        if isinstance(item, BuiltPower) and item.ret is not None:
            return []
        if isinstance(item, tuple | list):
            return [ref for one in item for ref in walk(one)]
        if is_dataclass(item) and not isinstance(item, type):
            return [ref for f in fields(item) for ref in walk(getattr(item, f.name))]
        return _part_refs(item)

    return [ref for f in fields(block) for ref in walk(getattr(block, f.name))]


# ── Rows taller than a page (decisions #156) ──────────────────────────


def taller_than_a_page(built: BuiltProject, file: str, line: int, style: Style = STYLE) -> bool:
    """Say whether what the layout set aside at *file*:*line* is taller than a page.

    A `row-not-drawn` error points at a row whose header is too tall. A
    `block-too-tall` error points at a block whose sources, with the first
    load below them, are too tall, or at the first item of a block that a
    page break makes. This measures each one at the top of a page, with no
    more around it than a page break leaves:

    - A row goes on from the lines of the row that it is in, or under the
      block that it is the first item of. Its body moves to a block on
      another sheet, so the row ends at arrows below its header.
    - A block keeps its sources and the load that its body starts with.
    - A load goes on from the lines of the row that it is in.
    - When the block or the row that holds the item has more items after
      it, a page break splits that block below the item, and its rails end
      at arrows down (decisions #157). The measurement adds the room for
      those arrows below the lowest shape.

    That block goes on a sheet of its own. The sheet's other blocks, and
    the block that held the item, go on another sheet, so every name from
    them reaches it by an arrow. The measurement lays this package out with
    `layout()` on pages 100 times as tall, so it uses none of the layout's
    page height. The item is too tall when the lowest shape of its sheet
    outside the border falls below `row_clear` above the title band.

    It raises AssertionError when it finds no item at *file*:*line*, and
    when the tall layout sets a block aside, because then it measured
    nothing.
    """
    from dataclasses import replace

    from ferrule.ladder import draw_sheet
    from ferrule.layout import layout

    found = _item_at(built, file, line)
    assert found is not None, f"no block, row or load starts at {file}:{line}"
    sheet, k, chain = found
    node = chain[-1]
    later: list[BuiltPower] = []
    ret = next((p.ret for p in reversed(chain) if isinstance(p, BuiltPower) and p.ret), None)
    match node:
        case BuiltRow() if node.body:
            # The body goes on from the points of the lines that leave the header, so the row
            # ends at arrows below its header.
            names = _names(row_ends(built, sheet)[id(node)])
            later.append(BuiltPower(names, ret, node.body, None, node.file, node.line))
            piece: BuiltPower | BuiltRow | BuiltEnd = replace(node, body=(), points=names)
        case BuiltPower():
            first = node.body[:1] if node.body and isinstance(node.body[0], BuiltEnd) else ()
            piece = replace(node, body=first)
        case _:
            piece = node
    # The block or row that the measured block stands for, and the item of its body that holds
    # *node*, or None when the measured block is *node* itself.
    top: BuiltPower | BuiltRow | BuiltEnd = node
    under: BuiltPower | BuiltRow | BuiltEnd | None = None
    child: BuiltPower | BuiltRow | BuiltEnd = node
    for parent in reversed(chain[:-1]):
        top, under = parent, child
        if isinstance(parent, BuiltRow):
            names = _names(row_ends(built, sheet)[id(parent)])
            piece = BuiltPower(names, ret, (piece,), None, node.file, node.line)
            break
        assert isinstance(parent, BuiltPower)
        if parent.body[0] is child:
            piece = replace(parent, body=(piece,))
            child = parent
            continue
        piece = replace(parent, sources=_again(built, parent.sources), body=(piece,))
        break
    assert isinstance(piece, BuiltPower)
    # When more of that block or row comes after the measured piece, a page break splits the
    # block below the piece, and its rails end at arrows down (decisions #157).
    if under is None:
        goes_on = len(piece.body) < len(node.body) if isinstance(node, BuiltPower) else False
    else:
        assert not isinstance(top, BuiltEnd)
        goes_on = next(i for i, item in enumerate(top.body) if item is under) < len(top.body) - 1
    # Give the moved blocks sheet numbers that no sheet of the package uses.
    free = max(s.number for s in built.sheets) + 1
    alone = replace(sheet, number=free + 1, blocks=(piece,))
    moved = [
        replace(sheet, number=n, blocks=blocks)
        for n, blocks in (
            (sheet.number, sheet.blocks[:k]),
            (free + 2, (*later, *sheet.blocks[k:])),
        )
        if blocks
    ]
    others = [s for s in built.sheets if s is not sheet]
    apart = replace(built, sheets=(*others, *moved, alone))
    tall = replace(style, page_height=style.page_height * 100)
    placed = layout(apart, tall)
    assert not placed.findings, [f.concise() for f in placed.findings]
    plan = next(p for p in placed.sheets if p.number == alone.number)
    assert plan.parts or plan.wires, f"the tall layout draws nothing of {file}:{line}"
    lowest = max(_ys(shape, tall)[1] for shape in _flat(draw_sheet(apart, plan, tall).items))
    if goes_on:
        lowest = _arrows_down(plan, lowest, style)
    inner = style.margin + style.zone_band
    bottom = style.page_height - inner - style.title_height - style.row_clear
    return lowest > bottom + EPS


def _arrows_down(plan: SheetPlan, lowest: float, style: Style) -> float:
    """Return the lowest y of *plan* with arrows down under its rails, as a page break draws them.

    *lowest* is the lowest y that the page prints without the arrows. The
    arrows stand on the first grid line that is `row_clear` below that, and
    at least two poles below the lowest level line (decisions #157). The
    zones of the other page stand under each arrow, `label_gap` below its
    tip.
    """
    unit = style.pitch.unit
    level = max(
        a[1] for wire in plan.wires for a, b in pairwise(wire.points) if abs(a[1] - b[1]) < EPS
    )
    y = max(
        level + style.pitch.pole * unit,
        math.ceil(round((lowest + style.row_clear) / unit, 9)) * unit,
    )
    ascent = -text_box(0, 0, "", "xref", style=style).y
    zone = text_box(
        0, y + 2 * style.arrow + style.label_gap + ascent, "(1-A-1)", "xref", style=style
    )
    return max(lowest, zone.y + zone.h)


def _names(points: tuple[str | None, ...]) -> tuple[BuiltPointRef, ...]:
    """Return a name with no text for each point that a line leaves a header on."""
    return tuple(BuiltPointRef(None, (p,) if p else ()) for p in points)


def _again(built: BuiltProject, sources: tuple[BuiltItem, ...]) -> tuple[BuiltItem, ...]:
    """Return *sources* with each part, other than a supply's output, put back by its points.

    A page break leaves a part on the page before, so the next page goes
    on from the points where the part's lines leave it.
    """
    rails = {p.id for p in built.points if p.origin == "rail" and p.name}
    out: list[BuiltItem] = []
    for source in sources:
        places = (
            [source]
            if isinstance(source, BuiltPartRef)
            else list(source.places)
            if isinstance(source, BuiltLines)
            else []
        )
        if not places:
            out.append(source)
            continue
        for place in places:
            pins = place.pins or ((),)
            first = pins[0][0] if pins[0] and len(pins[0]) == 1 else None
            if first is not None and first.point in rails:
                out.append(place)
                continue
            out += [BuiltPointRef(None, (p[-1].point,) if p and p[-1].point else ()) for p in pins]
    return tuple(out)


def _flat(items: tuple[Item, ...]) -> list[Shape]:
    """Return every shape of *items*, at any depth of their groups, except the border's."""
    found: list[Shape] = []
    for item in items:
        if isinstance(item, Group):
            found += [] if item.classes == ("border",) else _shapes(item)
        else:
            found.append(item)
    return found


def _item_at(
    built: BuiltProject, file: str, line: int
) -> tuple[BuiltSheet, int, list[BuiltPower | BuiltRow | BuiltEnd]] | None:
    """Return the sheet, the index of the top-level block, and the path to the item at *file*:*line*.

    The path runs from the top-level block down to the first block, row or
    load that starts at *file*:*line*. The result is None when none does.
    """

    def visit(
        item: BuiltPower | BuiltRow | BuiltEnd,
    ) -> list[BuiltPower | BuiltRow | BuiltEnd] | None:
        if (item.file, item.line) == (file, line):
            return [item]
        if isinstance(item, BuiltEnd):
            return None
        for child in item.body:
            path = visit(child)
            if path is not None:
                return [item, *path]
        return None

    for sheet in built.sheets:
        for k, block in enumerate(sheet.blocks):
            path = visit(block)
            if path is not None:
                return sheet, k, path
    return None


def _shapes(group: Group) -> list[Shape]:
    """Return every shape inside *group*, at any depth."""
    found: list[Shape] = []
    for item in group.items:
        if isinstance(item, Group):
            found += _shapes(item)
        else:
            found.append(item)
    return found


# ── Wires that a page break splits (decisions #156) ───────────────────


def split_wire_problems(built: BuiltProject, placements: Placements) -> list[str]:
    """Return a line for each wire that is not drawn whole on each page.

    The lines of a wire on one page must be one piece, as on any sheet. A
    page break splits a wire when the sheet on one page joins its two pins
    by lines of its point, and no page of the sheet draws both pins. The
    sheet on one page is the layout on pages 100 times as tall, where no
    sheet needs another page. A wire whose pins only a name joins, such as
    the name of an `as` point inside a header, is not split by a break. A
    wire that two pages of a sheet draw lines of is split too. On each page
    of the sheet that draws a pin or a line of a split wire, the wire must
    reach the arrow of the break: an arrow to or from another page whose
    point is the wire's point. It may reach the arrow along other lines of
    that point, such as a rail that runs down from the arrow, or the line
    from a pin to the arrow on the page where the row breaks. A wire that
    reaches no such arrow ends in the air.
    """
    from dataclasses import replace

    from ferrule.layout import layout

    tall = replace(STYLE, page_height=STYLE.page_height * 100)
    one = {plan.number: plan for plan in layout(built, tall).sheets}
    by_sheet: dict[int, list[SheetPlan]] = {}
    for plan in placements.sheets:
        by_sheet.setdefault(plan.number, []).append(plan)
    found: list[str] = []
    for number, plans in by_sheet.items():
        drawn = [_wire_lines(plan) for plan in plans]
        pins = [_pin_places(built, plan) for plan in plans]
        whole_sheet = one.get(number)
        whole_pins = _pin_places(built, whole_sheet) if whole_sheet is not None else {}
        for wire in built.wires:
            ends = (wire.start, wire.end)
            holding = [k for k, places in enumerate(pins) if any(e in places for e in ends)]
            lined = [k for k, lines in enumerate(drawn) if wire.id in lines]
            whole = any(all(e in places for e in ends) for places in pins)
            joined = whole_sheet is not None and _joined(
                whole_sheet,
                whole_pins.get(wire.start, []),
                whole_pins.get(wire.end, []),
                wire.point,
            )
            split = (joined and len(holding) > 1 and not whole) or len(lined) > 1
            for k, plan in enumerate(plans):
                lines = drawn[k].get(wire.id, [])
                if lines and not _one_piece(lines):
                    found.append(f"{wire.id} is drawn in more than one piece on sheet {plan.label}")
                    continue
                if not split or (k not in holding and k not in lined):
                    continue
                starts = lines + [((x, y),) for e in ends for x, y in pins[k].get(e, [])]
                if not _reaches_arrow(plan, starts, wire.point):
                    found.append(
                        f"{wire.id} goes on over another page, and on sheet {plan.label}"
                        " it reaches no arrow of its point"
                    )
    return found


def _joined(plan: SheetPlan, starts: list[Place], ends: list[Place], point: str) -> bool:
    """Say whether lines of *point* on *plan* join a place of *starts* to a place of *ends*."""
    if not starts or not ends:
        return False
    lines = [place.points for place in plan.wires if place.point == point]
    goals = [(p,) for p in ends]
    reached: list[tuple[Place, ...]] = [(p,) for p in starts]
    todo = list(reached)
    while todo:
        line = todo.pop()
        if any(_touches(line, goal) for goal in goals):
            return True
        for other in lines:
            if other not in reached and _touches(line, other):
                reached.append(other)
                todo.append(other)
    return False


def _wire_lines(plan: SheetPlan) -> dict[str, list[tuple[Place, ...]]]:
    """Return the lines of each wire that *plan* draws, by the wire's id."""
    drawn: dict[str, list[tuple[Place, ...]]] = {}
    for place in plan.wires:
        if place.wire is not None:
            drawn.setdefault(place.wire, []).append(place.points)
    return drawn


def _pin_places(built: BuiltProject, plan: SheetPlan) -> dict[str, list[Place]]:
    """Return where *plan* draws each pin of a part, such as "FU1:2T1", from the symbols."""
    ends = loads(built)
    found: dict[str, list[Place]] = {}
    for part in plan.parts:
        sym = symbols.symbol(part.symbol, len(part.ys), part.ref.nc)
        placed = symbols.place(sym, part.x, part.ys[0])
        names: dict[tuple[str, int], str] = {}
        returns: list[str] = []
        if part.kind != "part":
            # A terminal or a core prints its own name, such as TB-1, and both sides of it
            # are that screw. A bank lists more terminals, and the symbol names only the first.
            names["in", 0] = names["out", 0] = part.name
        for i, line in enumerate(part.ref.pins if part.kind == "part" else ()):
            if not line:
                continue
            names["in", i] = line[0].pin
            if id(part.ref) in ends:
                returns += [pin.pin for pin in line[1:] if pin.pin not in returns]
            else:
                names["out", i] = line[-1].pin
        for j, pin in enumerate(returns):
            names["out", j] = pin
        for p in placed.pins:
            name = names.get((p.name, p.line))
            if name is not None:
                found.setdefault(name, []).append((p.x, p.y))
    return found


def _out_places(plan: SheetPlan) -> dict[str, list[Place]]:
    """Return where *plan* draws the right side of each terminal or core, such as "TB:1"."""
    found: dict[str, list[Place]] = {}
    for part in plan.parts:
        if part.kind == "part":
            continue
        sym = symbols.symbol(part.symbol, len(part.ys), part.ref.nc)
        out = symbols.place(sym, part.x, part.ys[0]).pin("out", 0)
        if out is not None:
            found.setdefault(part.name, []).append((out.x, out.y))
    return found


def _return_places(built: BuiltProject, plan: SheetPlan) -> dict[str, list[Place]]:
    """Return where *plan* draws each Return pin that a stub to a return's name stands for.

    The stub starts at the Return pins that no part of the device holds
    (decisions #175).
    """
    found: dict[str, list[Place]] = {}
    for part in plan.parts:
        if not part.ret:
            continue
        sym = symbols.symbol(part.symbol, len(part.ys), part.ref.nc)
        ret = symbols.place(sym, part.x, part.ys[0]).pin("return", 0)
        if ret is None:
            continue
        device = next(d for d in built.devices if d.tag == part.ref.device)
        for pin in device.returns:
            found.setdefault(f"{device.tag}:{pin}", []).append((ret.x, ret.y))
    return found


def _touches(a: tuple[Place, ...], b: tuple[Place, ...]) -> bool:
    """Say whether an end of one line lies on the other line. Every piece is level or upright."""

    def on(p: Place, line: tuple[Place, ...]) -> bool:
        if len(line) == 1:
            return abs(p[0] - line[0][0]) < EPS and abs(p[1] - line[0][1]) < EPS
        return any(on_straight(p, s, e) for s, e in pairwise(line))

    return any(on(p, b) for p in (a[0], a[-1])) or any(on(p, a) for p in (b[0], b[-1]))


def _one_piece(lines: list[tuple[Place, ...]]) -> bool:
    """Say whether *lines* join into one piece."""
    reached, todo = {0}, [0]
    while todo:
        i = todo.pop()
        for j, line in enumerate(lines):
            if j not in reached and _touches(lines[i], line):
                reached.add(j)
                todo.append(j)
    return len(reached) == len(lines)


def _reaches_arrow(plan: SheetPlan, lines: list[tuple[Place, ...]], point: str | None) -> bool:
    """Say whether *lines* reach an arrow of *point* on *plan*, along lines of that point."""
    kinds = ("from", "to", "down")
    arrows = [((m.x, m.y),) for m in plan.marks if m.kind in kinds and m.point == point]
    if point is None or not arrows:
        return False
    others = [place.points for place in plan.wires if place.point == point]
    reached, todo = list(lines), list(lines)
    while todo:
        line = todo.pop()
        if any(_touches(line, arrow) for arrow in arrows):
            return True
        for other in others:
            if other not in reached and _touches(line, other):
                reached.append(other)
                todo.append(other)
    return False


# ── The figures of devices drawn as blocks (decisions #158) ───────────


def _overlap(a: Box4, b: Box4) -> bool:
    """Say whether the boxes *a* and *b*, each (x, y, w, h), share more than an edge."""
    return (
        a[0] < b[0] + b[2] - EPS
        and b[0] < a[0] + a[2] - EPS
        and a[1] < b[1] + b[3] - EPS
        and b[1] < a[1] + a[3] - EPS
    )


@dataclass(frozen=True)
class DrawnPin:
    """One terminal of a figure, read from the shapes that the scene draws for it.

    `pin` is the pin's id, such as "PLC1:X1", and `point` the point that
    the group names, or None. `at` is the middle of the terminal's circle.
    `zone` is the text of its reference, or None. `here` is True when the
    second line inside the face runs beside it. `stubs` are the lines that
    leave the terminal through the face.
    """

    pin: str
    point: str | None
    at: Place
    zone: str | None
    here: bool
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

    `box` holds every shape of the group. `note` is the line that names
    the terminals on the device's other figures, or None.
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
        body = next(child for child in item.items if isinstance(child, Rect))
        pins: list[DrawnPin] = []
        jumpers: list[DrawnJumper] = []
        note: str | None = None
        for child in item.items:
            if isinstance(child, Text) and child.text.startswith("rest: "):
                note = child.text
            if not isinstance(child, Group):
                continue
            data = dict(child.data)
            shapes = _shapes(child)
            lines = [shape for shape in shapes if isinstance(shape, Line)]
            circles = [shape for shape in shapes if isinstance(shape, Circle)]
            if child.classes == ("pin",):
                (circle,) = circles
                texts = [shape.text for shape in shapes if isinstance(shape, Text)]
                # The second line stands inside the body. The lines of an earth mark do not.
                here = any(
                    line.role != "line"
                    and body.x < (line.x1 + line.x2) / 2 < body.x + body.w
                    and body.y < (line.y1 + line.y2) / 2 < body.y + body.h
                    for line in lines
                )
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
                        here,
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


def _meet(a: tuple[Place, Place], b: tuple[Place, Place]) -> bool:
    """Say whether two lines, each level or upright, touch or cross."""
    (ax1, ay1), (ax2, ay2) = a
    (bx1, by1), (bx2, by2) = b
    return (
        min(ax1, ax2) <= max(bx1, bx2) + EPS
        and min(bx1, bx2) <= max(ax1, ax2) + EPS
        and min(ay1, ay2) <= max(by1, by2) + EPS
        and min(by1, by2) <= max(ay1, ay2) + EPS
    )


def figure_problems(
    built: BuiltProject,
    placements: Placements,
    style: Style = STYLE,
    scenes: Mapping[str, Scene] | None = None,
) -> list[str]:
    """Return what is wrong with the figures of *placements* and with the references to them.

    The check reads which devices are drawn as blocks, the point of each
    pin, the supply outputs and the fitted links from the built project.
    It reads where the rows draw each pin from the places of the parts. It
    reads each figure from the shapes of its group in the drawing: its
    box, each terminal's place, stub and zone, and each jumper. *scenes*
    holds the drawing of each page by its label. Without it, the check
    draws the pages itself. It reports:

    - a figure that reaches past the frame or into the title band, and two
      figures of one page that overlap;
    - a block that a row draws or a `show=` lists with a pin on no figure,
      and a pin on two figures;
    - a terminal whose stub is not on the point of its pin, and a pin on a
      point with no stub;
    - a terminal whose mark for the rows of its own page is wrong;
    - a terminal whose zone names no place where a row draws its pin, and a
      terminal with no zone whose pin a row draws;
    - a jumper with a dot on the stub of a pin of another point, a jumper
      that joins a pin that no fitted link joins, and a jumper whose link
      touches the stub of a pin that it does not join;
    - a note that does not name the first terminal of each run of
      terminals on the device's other figures;
    - a box of a block in a row, or a slice, whose line names no zone of a
      terminal of one of its pins, and a part of a block with a wrong
      number of such lines;
    - a rail's name that stands for a supply output, such as
      "PWS1 / 24vdc", and does not print the zone of that output's
      terminal, and a rail's name that prints a zone of anything else.
    """
    st = style
    if scenes is None:
        from ferrule.ladder import draw_sheet

        scenes = {plan.label: draw_sheet(built, plan, st) for plan in placements.sheets}
    found: list[str] = []
    inner = st.margin + st.zone_band
    frame = (inner, inner, st.page_width - 2 * inner, st.page_height - 2 * inner - st.title_height)
    blocks = {d.tag: d for d in built.devices if d.drawn_as == "block"}
    ids = {f"{tag}:{pin}": (tag, pin) for tag, d in blocks.items() for pin in d.points}
    aside = any(plan.asides for plan in placements.sheets)
    drawn = {label: drawn_figures(scene, st) for label, scene in scenes.items()}

    # Where the rows draw each pin of a block, and where a figure draws it.
    rows: dict[tuple[str, str], list[tuple[str, Box4]]] = {}
    figs: dict[tuple[str, str], list[tuple[str, Box4]]] = {}
    for plan in placements.sheets:
        for place in plan.parts:
            b = place.box
            for line in place.ref.pins:
                for at in line:
                    if at.pin in ids:
                        rows.setdefault(ids[at.pin], []).append((plan.label, (b.x, b.y, b.w, b.h)))
        for figure in drawn.get(plan.label, []):
            for pin in figure.pins:
                if pin.pin not in ids or ids[pin.pin][0] != figure.device:
                    found.append(
                        f"the figure of {figure.device} on sheet {plan.label} draws {pin.pin}, "
                        "which is no pin of the device"
                    )
                    continue
                figs.setdefault(ids[pin.pin], []).append((plan.label, (*pin.at, 0, 0)))

    def names(text: str, places: list[tuple[str, Box4]]) -> bool:
        """Say whether *text* is one reference, to the zone of one of *places*."""
        named = cites(text)
        return len(named) == 1 and any(in_zone(named[0], s, box, st) for s, box in places)

    # Each block that a row draws or a show= lists has every pin on one figure.
    shown = {item.partition(".")[0] for sheet in built.sheets for item in sheet.show}
    for tag, device in blocks.items():
        used = tag in shown or any(key[0] == tag for key in rows)
        for pin in device.points:
            count = len(figs.get((tag, pin), []))
            if count > 1:
                found.append(f"{tag}:{pin} is on {count} figures")
            if count == 0 and used and not aside:
                found.append(f"{tag}:{pin} is on no figure")

    for plan in placements.sheets:
        figures = [f for f in drawn.get(plan.label, []) if f.device in blocks]
        for figure in figures:
            x, y, w, h = figure.box
            fx, fy, fw, fh = frame
            if x < fx - EPS or y < fy - EPS or x + w > fx + fw + EPS or y + h > fy + fh + EPS:
                found.append(
                    f"the figure of {figure.device} on sheet {plan.label} reaches past the frame"
                )
        for i, figure in enumerate(figures):
            for other in figures[i + 1 :]:
                if _overlap(figure.box, other.box):
                    found.append(
                        f"the figures of {figure.device} and {other.device} on {plan.label} overlap"
                    )
        for figure in figures:
            device = blocks[figure.device]
            mine = [
                pin for pin in figure.pins if pin.pin in ids and ids[pin.pin][0] == figure.device
            ]
            point_of = {pin.pin: device.points[ids[pin.pin][1]] for pin in mine}
            for pin in mine:
                what = f"{pin.pin} on the figure on sheet {plan.label}"
                places = rows.get(ids[pin.pin], [])
                on = point_of[pin.pin]
                if pin.point != on:
                    found.append(f"{what} is drawn on {pin.point}, and the build has it on {on}")
                if (on is None) == bool(pin.stubs):
                    found.append(f"{what} is on {on} and has {len(pin.stubs)} stubs")
                # The mark is set before the layout knows which blocks it sets aside.
                if not plan.asides and pin.here != any(s == plan.label for s, _ in places):
                    found.append(f"{what} is marked wrong for the rows of its page")
                if pin.zone is None:
                    if places and on is not None:
                        found.append(f"{what} has no zone, and a row draws the pin")
                elif places:
                    if not names(pin.zone, places):
                        found.append(f"{what} reads {pin.zone}, where no row draws the pin")
                elif pin.zone != xref.NOT_DRAWN:
                    found.append(f"{what} reads {pin.zone}, and no row draws the pin")
            for jumper in figure.jumpers:
                what = f"a jumper of {figure.device} on sheet {plan.label}"
                joined = [
                    pin
                    for pin in mine
                    if any(on_straight(dot, a, b) for dot in jumper.dots for a, b in pin.stubs)
                ]
                if len(joined) < 2 or len(joined) != len(jumper.dots):
                    found.append(f"{what} has {len(jumper.dots)} dots on {len(joined)} stubs")
                for pin in joined:
                    if point_of[pin.pin] is None or point_of[pin.pin] != jumper.point:
                        found.append(
                            f"{what} is on {jumper.point} and has a dot on {pin.pin}, "
                            f"which is on {point_of[pin.pin]}"
                        )
                together = {ids[pin.pin][1] for pin in joined}
                for name in sorted(together):
                    if not any(
                        link.device == figure.device
                        and link.fitted
                        and name in link.pins
                        and set(link.pins) <= together
                        for link in built.links
                    ):
                        found.append(f"{what} joins {name}, and no fitted link does")
                for pin in mine:
                    if pin not in joined and any(
                        _meet(link, stub) for link in jumper.links for stub in pin.stubs
                    ):
                        found.append(
                            f"{what} touches the stub of {pin.pin}, which it does not join"
                        )
            # The note names the first terminal of each run that another figure draws.
            have = {ids[pin.pin][1] for pin in mine}
            firsts: list[str] = []
            inside = True
            for name in device.points:
                if name not in have and inside:
                    firsts.append(name)
                inside = name in have
            if firsts:
                starts = [figs.get((figure.device, first), []) for first in firsts]
                named = cites(figure.note or "")
                if len(named) != len(starts) or not all(
                    any(in_zone(cite, s, box, st) for s, box in places)
                    for cite, places in zip(named, starts, strict=False)
                ):
                    found.append(
                        f"the note of {figure.device} on sheet {plan.label} reads {figure.note}"
                    )
            elif figure.note is not None:
                found.append(f"the figure of {figure.device} on {plan.label} has a wrong note")
        # The line under a box of a block, or under a slice, that points to the figure.
        sliced: set[int] = set()
        for cut in plan.slices:
            c = cut.box
            members = [
                place
                for place in plan.parts
                if place.kind == "part"
                and place.ref.device == cut.device
                and c.x - EPS <= place.box.x
                and place.box.x + place.box.w <= c.x + c.w + EPS
                and c.y - EPS <= place.box.y
                and place.box.y + place.box.h <= c.y + c.h + EPS
            ]
            sliced |= {id(place) for place in members}
            what = f"the slice of {cut.device} on sheet {plan.label}"
            if len(members) < 2 or tuple(place.name for place in members) != cut.names:
                found.append(f"{what} names {cut.names}, and holds {len(members)} boxes")
            if any(place.refs for place in members):
                found.append(f"{what} holds a box with a line of its own")
            if cut.ref is None or not cut.ref.figure:
                found.append(f"{what} has no line to its figure")
                continue
            # The one line under the slice is true for each of its boxes.
            for place in members:
                targets = [
                    where
                    for line in place.ref.pins
                    for at in line
                    if at.pin in ids
                    for where in figs.get(ids[at.pin], [])
                ]
                pages = {cited[0] for cited in cites(cut.ref.text)}
                if targets and not any(s in pages for s, _ in targets):
                    found.append(
                        f"{what} reads {cut.ref.text}, and the figure on that page draws no pin "
                        f"of {place.name}"
                    )
            targets = [
                where
                for place in members
                for line in place.ref.pins
                for at in line
                if at.pin in ids
                for where in figs.get(ids[at.pin], [])
            ]
            if targets and not names(cut.ref.text, targets):
                found.append(f"{what} reads {cut.ref.text}, where no figure draws a pin of it")
        for place in plan.parts:
            if place.kind != "part":
                continue
            what = f"{place.name} on sheet {plan.label}"
            lines = [r for r in place.refs if r.figure]
            plain = [r for r in place.refs if not r.figure]
            if place.ref.device not in blocks or id(place) in sliced:
                if lines:
                    found.append(f"{what} has a line to a figure")
                continue
            if len(lines) != (0 if plain else 1):
                found.append(f"{what} has {len(lines)} lines to its figure")
                continue
            if not lines:
                continue
            targets = [
                where
                for line in place.ref.pins
                for at in line
                if at.pin in ids
                for where in figs.get(ids[at.pin], [])
            ]
            if targets:
                if not names(lines[0].text, targets):
                    found.append(f"{what} reads {lines[0].text}, where no figure draws a pin of it")
            elif lines[0].text != xref.NOT_DRAWN:
                found.append(f"{what} reads {lines[0].text}, and no figure draws a pin of it")
        # The name of a rail that stands for a supply output, such as "PWS1 / 24vdc", is
        # followed by the zone of that output's terminal. The check reads the device from the
        # name and the output from the built project. It does not read the layout's own mark.
        for label in plan.labels:
            if label.role != "rail":
                continue
            tags = [tag for tag in blocks if label.text.startswith(f"{tag} / ")]
            outputs: list[tuple[str, Box4]] = []
            # A rail under an arrow prints the zones of its arrows on a line of their own.
            if tags and label.point is not None and label.arrow is None:
                supply = blocks[max(tags, key=len)]
                outputs = [
                    where
                    for part in supply.parts
                    if part.role == "Source"
                    for pin in part.pins
                    if supply.points.get(pin) == label.point
                    for where in figs.get((supply.tag, pin), [])
                ]
            if outputs and not names(label.text, outputs):
                found.append(
                    f"{label.text} on sheet {plan.label} names no zone of its supply output"
                )
            if not outputs and cites(label.text):
                found.append(f"{label.text} on sheet {plan.label} names a zone of no figure")
    return found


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


def figure_overlaps(scene: Scene, plan: SheetPlan, style: Style = STYLE) -> list[str]:
    """Return each shape of the rows of *scene* that reaches into a figure that *scene* draws.

    *scene* is the drawing of *plan*. The box of a figure is measured from
    the shapes of its group. The rows of a page with figures end left of
    them, by the room that a page with none leaves right of its right
    rail. A row too long for that still runs on to the right (design §5),
    and the check reports nothing for a page with such a row. That is a
    page where a line reaches right of the place where the last right rail
    may stand. Only this place is read from the layout: it is left of the
    room that the layout keeps for the figures (`FigurePlace.ink`).
    """
    st = style
    figures = drawn_figures(scene, st)
    if not figures:
        return []
    last = min(f.ink.x for f in plan.figures) - st.figure_gap - st.right_inset
    if any(x > last + EPS for wire in plan.wires for x, _ in wire.points):
        return []
    found: list[str] = []
    shapes: list[Shape] = []
    for item in scene.items:
        if isinstance(item, Group):
            if item.classes not in (("border",), ("figure",)):
                shapes += _shapes(item)
        else:
            shapes.append(item)
    for shape in shapes:
        box = _box(shape, st)
        for figure in figures:
            if _overlap(box, figure.box):
                found.append(
                    f"{shape} reaches into the figure of {figure.device} on sheet {plan.label}"
                )
    return found


# ── Every wire of the build is drawn ──────────────────────────────────

# A name stands this far at most from the line end, the arrow or the mark that it names.
NAME_REACH = 16.0
NAME_DROP = 5.0


def _name_words(text: str) -> list[str]:
    """Return the name that a printed label gives its point, such as ["HORN"] for "HORN 16".

    The zones in brackets name places, not points. In "PWS1 / 24vdc" the
    part before the slash names the supply, and only "24vdc" names the point.
    A wire number after a name repeats the number of the point. It joins
    nothing, so that a label at an arrow does not join every line of the
    point that prints the same number.
    """
    bare = re.sub(r"\([^)]*\)", "", text)
    return bare.rsplit(" / ", 1)[-1].split()[:1]


class _Joins:
    """Sets of drawn things that join, kept as a forest of parents.

    A screw joins no set. `screws` lists the drawn things that each screw
    touches, so that a path through a screw can count only at the ends of
    one wire.
    """

    def __init__(self) -> None:
        self.parent: dict[object, object] = {}
        self.screws: dict[str, set[object]] = {}

    def land(self, pin: str, node: object | None = None) -> None:
        """Record that a page draws *pin*, and that it touches *node* when one is given."""
        touched = self.screws.setdefault(pin, set())
        if node is not None:
            self.add(node)
            touched.add(node)

    def add(self, node: object) -> None:
        self.parent.setdefault(node, node)

    def find(self, node: object) -> object:
        self.add(node)
        while self.parent[node] != node:
            self.parent[node] = self.parent[self.parent[node]]
            node = self.parent[node]
        return node

    def join(self, a: object, b: object) -> None:
        self.parent[self.find(a)] = self.find(b)


def _rows_and_blocks(item: object) -> list[BuiltRow | BuiltPower]:
    """Return every row and block in *item*, at any depth."""
    found: list[BuiltRow | BuiltPower] = []
    if isinstance(item, BuiltRow | BuiltPower):
        found.append(item)
    if isinstance(item, tuple | list):
        return [one for each in item for one in _rows_and_blocks(each)]
    if is_dataclass(item) and not isinstance(item, type):
        found += [one for f in fields(item) for one in _rows_and_blocks(getattr(item, f.name))]
    return found


def _block_sources(built: BuiltProject) -> list[BuiltPinAt]:
    """Return the first pin of each line of each part that a block starts from or returns to."""

    def walk(item: object) -> list[BuiltPinAt]:
        found: list[BuiltPinAt] = []
        if isinstance(item, BuiltPower):
            for ref in _part_refs((item.sources, item.ret)):
                found += [line[0] for line in ref.pins if line]
        if isinstance(item, tuple | list):
            return [pin for one in item for pin in walk(one)]
        if is_dataclass(item) and not isinstance(item, type):
            found += [pin for f in fields(item) for pin in walk(getattr(item, f.name))]
        return found

    return walk(built.sheets)


def _lines_by_number(built: BuiltProject) -> dict[tuple[str, str], int]:
    """Return the index of each line of each name of several lines, by the name and the line's number.

    `as` gives a name to the points of a row's lines in order. The number
    of a line is the name of its point, which the sheet prints on the line.
    """
    names = {p.id: p.name for p in built.points if p.name is not None}
    found: dict[tuple[str, str], int] = {}
    for item in _rows_and_blocks(built.sheets):
        if not isinstance(item, BuiltRow):
            continue
        for ref in item.points:
            if ref.name is None or len(ref.points) < 2:
                continue
            for k, point in enumerate(ref.points):
                if point in names:
                    found[(ref.name, names[point])] = k
    return found


def undrawn_wires(
    built: BuiltProject,
    placements: Placements,
    scenes: Mapping[str, Scene] | None = None,
    style: Style = STYLE,
) -> list[str]:
    """Return a line for each wire of *built* that no drawn path joins from one end to the other.

    The check reads the drawing as a reader does. It joins the drawn things
    below into sets, and a wire is drawn when both of its ends are in one
    set:

    - Two lines of a page join where an end of one lies on the other.
    - A screw touches each line that passes over a place where a page
      draws it. The places of a part's pins come from its symbol, and the
      pin of each place from the build. An earth stub touches the pins that
      the sheet prints beside it. A terminal of a figure touches its stubs.
      Every drawing of one screw, on any page, is one screw. A path may
      pass through the screws at the two ends of the wire, and through no
      other screw.
    - A printed name joins every drawing of the same name, on any page,
      where the name stands for a line that leaves the drawing: the name of
      a rail over the top of an upright line, a name beside an arrow or a
      mark at the end of a line, a name in a header, and a name at the end
      of a stub of a figure. Only the first word of a name counts. A wire
      number joins nothing. A name of several points, such as T1 of a
      breaker's three poles, stands for one line at each drawing. A bracket
      gives its k-th arrow the k-th point of the name. A name in a header
      gives its line the point whose wire number its branch prints. A
      header can also be read as giving the bare name to each of its lines,
      as it was before names were read by line, and a wire is drawn when
      either reading draws it. The bare reading never joins a header to a
      bracket. So a line into a terminal stays apart from a line that shows
      another terminal of the point through the name. An earth mark with
      no name is the name of the project's earth rail, when the project
      has one.
    - A name such as "R1 / P" touches the pin of R1 on the point P, when
      R1 has one pin there. "T1 / 24vac-A" also joins the name 24vac-A,
      when the build has a wire from that pin of T1 to the name. When the
      device has two pins on the point, the name touches neither. The tag
      of a strip or a cable alone, such as "TB / N1", touches no screw,
      because the sheet gives a terminal or a core whenever it means one.
    - A name such as "TB-8 / N1" or "R2 A2, TB-3 / N1" gives screws
      (decisions #179). The check finds each screw in the strips, cables
      and devices of the build. A wire from one of those screws is drawn
      when the lines at the name reach its other end.
    - The upright line of a rail joins none of the lines that meet it,
      whatever the rail's name. A wire to a rail by its name is drawn when
      the line at its pin meets the rail. Two pins whose lines meet only at
      the rail are joined only when the build has a wire from the rail's
      point to each, as in a ring of returns that all land on the rail. A
      rail under an arrow joins the arrow's name. A wire may pass from the
      line that the name stands for to a line that meets the rail.
    - The lines on both sides of a terminal or core symbol count as the
      screw that the symbol prints, such as TB-1 for the first terminal of
      a bank. A line that leaves the right side of the symbol shows that
      screw. A wire from another terminal or core of the same strip or
      cable and point is not drawn on a line that shows only other screws
      of that point. The join of an `Or` whose branches end at two
      terminals shows both.

    The check also reports a name that gives a screw on another point
    than the name's. It reports a name whose screw is not an end of a wire
    to a line under the name. Each line under the name must be reached by
    a wire from the screw, or touch another terminal or core of the name's
    point, and at least one line must be reached. A line that reaches the
    screw only through another part does not count. Such a report starts
    with the name.

    A wire's ends are its pins, terminals or rails, or for a wire of a chain
    the ends that the rows draw it between (decisions #112). A rail's end is
    its name. The check never reads the point or the wire that the layout
    gives a line, a mark, a label or a group. It reads the pin that the
    group of a figure's terminal names, and the part that the layout puts at
    each place. It skips a wire that a row of a block that the layout set
    aside asks for. It skips a wire with an end that no page draws too, when
    a wire of a block set aside has that end, because the outline stands for
    the parts of the block.
    """
    # The check reads the drawing twice and reports a missing path only when both readings
    # miss it. By line, the name of several points at a header gives each of its lines its
    # own point, so the line into TB-1 does not meet a line that shows TB-4. A block that
    # starts from that name elsewhere is still read by the bare name, so in this reading it
    # meets no line of the header. The bare reading joins every line of the name and misses
    # the screw rule's split instead. Keying those blocks by line too broke the check of the
    # screw rule (tests/test_drawn.py, "or"), so both readings stay until it is redone.
    found = _undrawn(built, placements, scenes, style, by_line=True)
    if not any(_NO_PATH in line for line in found):
        return found
    bare = set(_undrawn(built, placements, scenes, style, by_line=False))
    return [line for line in found if _NO_PATH not in line or line in bare]


_NO_PATH = ": no drawn path joins "


def _undrawn(
    built: BuiltProject,
    placements: Placements,
    scenes: Mapping[str, Scene] | None,
    style: Style,
    *,
    by_line: bool,
) -> list[str]:
    """Return what `undrawn_wires` reports, reading each name in a header by line or bare."""
    if scenes is None:
        from ferrule.ladder import draw_sheet

        scenes = {plan.label: draw_sheet(built, plan, style) for plan in placements.sheets}
    joins = _Joins()
    earths = [rail.name for rail in built.rails if rail.earth]
    points = {p.id: p for p in built.points}
    sources = _block_sources(built)
    wires = {wire.id: wire for wire in built.wires}
    stack = style.types["xref"].size + style.text_gap
    rail_gaps = (style.label_gap, style.label_gap + 2 * style.arrow + stack)
    # The lines that touch, and nothing else: no name and no screw joins them.
    shapes = _Joins()
    # The wire number over each line. For each name in a header: its text, the number that its
    # branch prints, and the lines under it.
    numbered: list[tuple[str, object]] = []
    heads: list[tuple[str, str, list[object]]] = []
    # The lines under each name that stands for a rail and completes only a wire to the rail.
    rail_ends: dict[str, set[object]] = {}
    # Each rail under an arrow: the name that the arrow joins, and the lines that meet the rail.
    passes: list[tuple[object, list[object]]] = []
    # The terminals and cores whose right side each line touches.
    leaving: dict[object, set[str]] = {}
    # The lines at each name that gives a screw, by the screw. Each completes only a wire from
    # the screw to a pin that those lines reach.
    labelled: dict[str, set[object]] = {}
    # Each name that gives a screw: its text, the screw, the lines at the name and the ids of
    # the name's points. And a line for each name that gives a screw on another point than the
    # name's.
    claims: list[tuple[str, str, list[object], set[str]]] = []
    wrong: list[str] = []
    # The line of each name of several lines, by the name and the number of the line's point.
    # A bracket joins its k-th arrow to ("name", name, k), and a name in a header joins the
    # same, found by the wire number that its branch prints.
    line_of = _lines_by_number(built) if by_line else {}
    for plan in placements.sheets:
        lines = [line.points for line in plan.wires]
        nodes: list[object] = [("line", plan.label, i) for i in range(len(lines))]
        for node in nodes:
            joins.add(node)
        # The lines that touch. They join after the names of the page are read, because a rail
        # whose name gives a screw joins no line to another (see below).
        touching: list[tuple[int, int]] = []
        for i in range(len(lines)):
            for j in range(i + 1, len(lines)):
                if _touches(lines[i], lines[j]):
                    touching.append((i, j))
                    shapes.join(nodes[i], nodes[j])
        # The lines of each rail under a name, each with the first line of its rail. A line
        # joins only the lines of its own rail, or lines of no rail.
        cut: dict[int, int] = {}

        pieces = list(zip(nodes, lines, strict=True))

        def over(place: Place, pieces: list[tuple[object, tuple[Place, ...]]] = pieces) -> list:
            """Return the lines of the page that pass over *place*."""
            return [
                node
                for node, line in pieces
                if any(on_straight(place, a, b) for a, b in pairwise(line))
                or (len(line) == 1 and line[0] == place)
            ]

        def ending(place: Place, pieces: list[tuple[object, tuple[Place, ...]]] = pieces) -> list:
            """Return the lines of the page that end at *place*."""
            return [
                node
                for node, line in pieces
                if any(
                    abs(t[0] - place[0]) < EPS and abs(t[1] - place[1]) < EPS
                    for t in (line[0], line[-1])
                )
            ]

        returns = _return_places(built, plan)
        for pin, places in [*_pin_places(built, plan).items(), *returns.items()]:
            joins.land(pin)
            for place in places:
                for node in over(place):
                    joins.land(pin, node)
        for screw, places in _out_places(plan).items():
            for place in places:
                for node in over(place):
                    leaving.setdefault(node, set()).add(screw)
        scene = scenes[plan.label]
        texts = [
            shape
            for item in scene.items
            if not isinstance(item, Group) or item.classes not in (("border",), ("figure",))
            for shape in (_shapes(item) if isinstance(item, Group) else [item])
            if isinstance(shape, Text)
        ]
        for part in plan.parts:
            if not part.earth:
                continue
            sym = symbols.symbol(part.symbol, len(part.ys), part.ref.nc)
            earth = symbols.place(sym, part.x, part.ys[0]).pin("earth", 0)
            assert earth is not None
            # The pins that the stub stands for are printed left of it, just under the symbol.
            printed = [
                text
                for text in texts
                if text.role == "pin"
                and text.anchor == "end"
                and 0 < earth.x - text.x <= NAME_DROP
                and 0 < text.y - earth.y <= NAME_REACH
            ]
            for text in printed[:1]:
                for name in text.text.split(", "):
                    joins.land(f"{part.ref.device}:{name}")
                    for node in over((earth.x, earth.y)):
                        joins.land(f"{part.ref.device}:{name}", node)
        marks = [m for m in plan.marks if m.kind != "dot"]
        for m in marks:
            if m.kind == "earth" and len(earths) == 1:
                for node in ending((m.x, m.y)):
                    joins.join(("name", earths[0]), node)

        def under(text: Text, pieces: list[tuple[object, tuple[Place, ...]]] = pieces) -> list:
            """Return the lines of the page with a level run just under *text*."""
            return [
                node
                for node, line in pieces
                if any(
                    abs(a[1] - b[1]) < EPS
                    and 0 < a[1] - text.y <= NAME_DROP
                    and min(a[0], b[0]) - EPS <= text.x <= max(a[0], b[0]) + EPS
                    for a, b in pairwise(line)
                )
            ]

        for text in texts:
            if text.role == "tag":
                _join_bracket(joins, plan, text, ending, style)
            if text.role not in ("rail", "number"):
                continue
            words = _name_words(text.text)
            top = False
            # The line of a name of several lines that a name in a header stands for.
            line: int | None = None
            if text.role == "number" and text.anchor == "middle":
                # A wire number, centred over its line, joins only through a branch that starts
                # from a name. See below.
                numbered += [(text.text, node) for node in under(text)]
                continue
            if text.role == "number":
                # A name in a header stands just over its level line. The branch prints the
                # number of the name's point next along that line.
                named = under(text)
                rail_only = False
                after = [
                    other
                    for other in texts
                    if other.role == "number"
                    and other.anchor == "middle"
                    and abs(other.y - text.y) < EPS
                    and other.x > text.x
                ]
                if after:
                    number = min(after, key=lambda other: other.x).text
                    heads.append((words[0] if words else text.text, number, named))
                    # A name of several lines prints on each of its lines in a header. The
                    # number after it says which line it stands for.
                    line = line_of.get((words[0], number)) if words else None
            elif text.anchor == "middle" and (stub := _stub_over(marks, text)) is not None:
                # The name of a return stands centred under the stub from its Return pin.
                named = ending(stub)
                rail_only = True
            elif text.anchor == "middle":
                # The name of a rail stands `label_gap` over the top end of the rail's upright
                # line, or over the arrow at that end and the line of references under it.
                tops = {
                    gap: [
                        node
                        for node, line in zip(nodes, lines, strict=True)
                        if abs(line[0][0] - line[-1][0]) < EPS
                        and abs(min(line[0], line[-1], key=lambda q: q[1])[0] - text.x) < EPS
                        and abs(min(line[0][1], line[-1][1]) - text.y - gap) < EPS
                    ]
                    for gap in rail_gaps
                }
                named = [node for found in tops.values() for node in found]
                rail_only = not tops[rail_gaps[1]]
                top = True
            else:
                # A name beside an arrow or a mark at the end of a line stands right of it.
                near = [
                    (text.x - m.x, m)
                    for m in marks
                    if 0 <= text.x - m.x <= NAME_REACH and abs(text.y - m.y) <= NAME_DROP
                ]
                mark = min(near, key=lambda pair: pair[0])[1] if near else None
                named = ending((mark.x, mark.y)) if mark is not None else []
                rail_only = mark is not None and mark.kind not in ("from", "to", "down")
            device, slash, _ = text.text.partition(" / ")
            # The lines that meet the rail under a name at the top of a rail. The rail joins
            # none of them to another, whether its name is plain or gives a screw, so two lines
            # that meet only at the rail are not joined. The upright lines of the rail join
            # each other.
            meets: list[object] = []
            if top:
                rail = _rail_column(lines, touching, {nodes.index(node) for node in named}, text.x)
                for k in rail:
                    cut[k] = min(rail)
                meets = [
                    nodes[k]
                    for i, j in touching
                    for k, other in ((i, j), (j, i))
                    if other in rail and k not in rail
                ]
            if not slash and rail_only:
                # The name of a rail at the top of the rail, at the end of a return or under a
                # stub stands for the rail. It completes only a wire with the rail as one end, so
                # that two lines under copies of the name never join each other through it.
                for word in words:
                    rail_ends.setdefault(word, set()).update(named, meets)
                continue
            if not slash:
                # A name at an arrow stands for the line that goes on at the arrow with that name.
                # A rail under the arrow goes on from that line. A wire may pass the rail from
                # that line to each line that meets the rail, and a wire from the rail's name may
                # end on each. No wire passes the rail from one of those lines to another.
                for node in named:
                    for word in words:
                        joins.join(("name", word) if line is None else ("name", word, line), node)
                for word in words:
                    rail_ends.setdefault(word, set()).update(meets)
                    passes.append((("name", word), meets))
                continue
            screws = _screw_pins(built, device)
            if screws is not None:
                # "TB-8 / neutral" names the screw TB-8 on the point neutral, and "R5 1, R5 2 / N1"
                # names two pins of R5 (decisions #179). Each screw must be on that point. Each
                # ends a wire to each line at the name, and joins nothing else to them.
                at = meets if top else named
                name = words[0] if words else "?"
                on = {p.id for p in built.points if p.name == name or name in p.rails}
                for screw in screws:
                    if _screw_point(built, screw) not in on:
                        wrong.append(f"{text.text}: gives {screw}, which is not on {name}")
                        continue
                    labelled.setdefault(screw, set()).update(at)
                    claims.append((text.text, screw, list(at), on))
                continue
            if device in {s.tag for s in (*built.strips, *built.cables)}:
                # A strip or a cable always gives its terminal or core (decisions #179), so its
                # tag alone, such as "TB / N1" for a bank, names no screw.
                continue
            # "R1 / P" names the pin of R1 on the point P, when R1 has one pin there, and the lines
            # under it start at that pin. "T1 / 24vac-A" names the supply output of T1 too, and
            # the wire from that output to the name 24vac-A. When the device has two pins on that
            # point, such as two terminals of a bank, the name says neither (decisions #179).
            on = {
                pin
                for point in points.values()
                if any(word == point.name or word in point.rails for word in words)
                for pin in _pins_on(built, device, point)
            }
            starts = {
                source.pin: source
                for source in sources
                if source.pin in on and len(on) == 1 and source.point in points
            }
            for pin in on if len(on) == 1 else ():
                for node in [*named, *meets]:
                    joins.land(pin, node)
            for source in starts.values():
                output = wires.get(source.wire) if source.wire is not None else None
                if output is not None and output.start == source.pin and output.end in words:
                    for node in named:
                        joins.join(("name", output.end), node)
                    # The rail stands for the name too, so each line that meets the rail ends
                    # a wire from the name, such as 24vdc>FU1:1L1 under "PWS1 / 24vdc".
                    rail_ends.setdefault(output.end, set()).update(meets)
        for i, j in touching:
            if cut.get(i) == cut.get(j):
                joins.join(nodes[i], nodes[j])
        _join_figures(joins, scene, plan.label, earths)
    # A branch that starts from a name in a header, such as an Or branch from X2, prints the
    # name and the wire number of the point. The sheet prints the name nowhere else, so the
    # reader finds the point by its number. Each such name gives its own branch a hub, as a
    # screw is: the branch is the lines that touch the line under the name, and no name joins
    # them. A wire with one end on the branch may cross the hub to any line with the number.
    # A wire may also go in at one name of a branch and out at a name of another text on the
    # same branch, such as X2 and X3 of `Or(X2, X3)`. It never goes in and out at one name, or
    # at two names of one text, so the lines with a number never join each other through a
    # hub. Other wire numbers join nothing, because a wire number names a point and not a line.
    numbered_lines: dict[str, set[object]] = {}
    for number, node in numbered:
        numbered_lines.setdefault(number, set()).add(shapes.find(node))
    # Each hub: the branch, the text of its name, and the lines with its number.
    hubs = [
        (branch, text, numbered_lines.get(number, set()))
        for text, number, named in heads
        for branch in {shapes.find(node) for node in named}
    ]

    def crosses(a: set[object], b: set[object]) -> bool:
        """Say whether a wire whose ends touch the branches *a* and *b* crosses a hub."""
        for branch, text, lines in hubs:
            if (branch in a and b & lines) or (branch in b and a & lines):
                return True
            for other, other_text, other_lines in hubs:
                if other == branch and other_text != text and a & lines and b & other_lines:
                    return True
        return False

    # A block that the layout set aside is drawn as an outline, with none of its wires. The
    # outline stands for the ends of those wires and for the pins of the parts in it.
    asides = [aside for plan in placements.sheets for aside in plan.asides]
    earth_rails = {rail.name for rail in built.rails if rail.earth}
    hidden = {
        end
        for wire in built.wires
        if any(a.file == wire.file and a.line <= wire.line <= a.last for a in asides)
        for end in (wire.drawn or (wire.start, wire.end))
    }
    # The points that a row of such a block names with `as`. The outline stands for the path
    # through the row to the name.
    named: set[str] = set()
    outlined: set[str] = set()
    for item in _rows_and_blocks(built.sheets):
        if any(a.file == item.file and a.line <= item.line <= a.last for a in asides):
            refs = _part_refs(item)
            outlined |= {pin.pin for ref in refs for line in ref.pins for pin in line}
            # The outline stands for the stubs of its parts too: the pin that a `.pin()` puts on
            # an earth rail (#150) and a Return pin drawn as a stub (#175).
            for device in built.devices:
                if any(ref.device == device.tag for ref in refs):
                    outlined |= {
                        f"{device.tag}:{pin}"
                        for entry in device.pinned
                        if getattr(entry.target, "kind", None) == "rail"
                        and getattr(entry.target, "name", None) in earth_rails
                        for pin in entry.pins
                    }
                    outlined |= {f"{device.tag}:{pin}" for pin in device.returns}
            if isinstance(item, BuiltRow):
                named |= {point for ref in item.points for point in ref.points if point}

    def reaches(end: str) -> set[object]:
        """Return the sets that the drawings of *end*, a pin, a terminal or a rail, touch."""
        touched = set(joins.screws.get(end, ()))
        if ("name", end) in joins.parent:
            touched.add(("name", end))
        touched |= rail_ends.get(end, set())
        return {joins.find(n) for n in touched}

    found: list[str] = list(wrong)
    cables = {cable.tag for cable in built.cables}
    # A name gives a screw only when a line at the name reaches the other end of a wire from
    # the screw, and each other line there does too. A path never passes through a screw, so a
    # line that reaches the screw only through another part, such as a second coil fed from the
    # same rail, does not count. A line that draws another terminal or core of the name's point
    # lands there instead, such as a return through TB-5 into the rail "TB-4 / N1".
    for text, screw, at, on in claims:
        reached: set[object] = set()
        for wire in built.wires:
            ends = wire.drawn or (wire.start, wire.end)
            if screw in ends:
                for other in ends:
                    if other != screw:
                        reached |= reaches(other)
        terminals = {
            f"{strip.tag}:{t.marking}"
            for strip in built.strips
            for t in strip.terminals
            if t.point in on
        } | {
            pin
            for point in built.points
            if point.id in on
            for pin in point.pins
            if pin.partition(":")[0] in cables
        }
        landed = {
            joins.find(node)
            for terminal in terminals - {screw}
            for node in joins.screws.get(terminal, ())
        }
        there = {joins.find(node) for node in at}
        if not there & reached or not there <= reached | landed:
            found.append(f"{text}: gives {screw}, and no wire from it reaches a line there")
    # The sets of the lines that meet each rail under an arrow, with the arrow's name. The sets
    # of the lines at each rail by its name, and the pins that a wire from the rail ends at.
    on_rails = [(name, {joins.find(node) for node in lines}) for name, lines in passes]
    at_rails = {word: {joins.find(node) for node in lines} for word, lines in rail_ends.items()}
    from_rail: dict[str, set[str]] = {word: set() for word in rail_ends}
    for wire in built.wires:
        ends = wire.drawn or (wire.start, wire.end)
        for end, other in (ends, ends[::-1]):
            if end in from_rail:
                from_rail[end].add(other)
    # The terminals and cores whose right side each set of lines touches, each with its point.
    shown: dict[object, set[str]] = {}
    for node, screws in leaving.items():
        shown.setdefault(joins.find(node), set()).update(screws)
    point_of = {screw: _screw_point(built, screw) for found in shown.values() for screw in found}
    tags = {strip.tag for strip in built.strips} | cables
    for wire in built.wires:
        if any(a.file == wire.file and a.line <= wire.line <= a.last for a in asides):
            continue
        ends = wire.drawn or (wire.start, wire.end)
        # A path may pass through the screws at the wire's own ends, and through no other screw.
        # A wire of a ring of wires therefore needs a line of its own.
        sets = [reaches(end) for end in ends]
        common = sets[0] & sets[1]
        # A line that leaves the right side of a terminal or a core shows that screw, such as
        # the line down from TB-1 at the top of a block. A reader lands a pin on that line on
        # the screw that it shows. So a wire from another terminal of the same point to the pin
        # is not drawn on a line that shows only other screws of the point. The join of an `Or`
        # whose branches end at two terminals shows both. A wire between two screws is drawn on
        # the line between them.
        screws_at = [end for end in ends if end.partition(":")[0] in tags]
        if len(screws_at) == 1:
            own = screws_at[0]
            tag, at_point = own.partition(":")[0], _screw_point(built, own)
            common = {
                found
                for found in common
                if own in shown.get(found, ())
                or not any(
                    other.partition(":")[0] == tag and point_of[other] == at_point
                    for other in shown.get(found, ())
                )
            }
        drawn = [
            end in joins.screws
            or ("name", end) in joins.parent
            or end in rail_ends
            or end in labelled
            for end in ends
        ]
        # A name that gives the screw at one end stands for the wire when its lines reach the
        # other end.
        given = any(
            joins.find(node) in other
            for end, other in ((ends[0], sets[1]), (ends[1], sets[0]))
            for node in labelled.get(end, ())
        )
        # A wire may pass a rail under an arrow from the line that the arrow's name stands for
        # to a line that meets the rail.
        passed = any(
            (sets[0] & lines and joins.find(name) in sets[1])
            or (sets[1] & lines and joins.find(name) in sets[0])
            for name, lines in on_rails
        )
        # Two pins whose lines meet only at a rail are joined when the build has a wire from
        # the rail to each, as in a ring of returns that all land on the rail.
        ringed = any(
            set(ends) <= from_rail[word] and sets[0] & lines and sets[1] & lines
            for word, lines in at_rails.items()
        )
        if not all(drawn):
            missing = [end for end, seen in zip(ends, drawn, strict=True) if not seen]
            # A wire to a pin of a part in an outline belongs to the block set aside. The rail
            # at its other end may have no other row to draw it.
            if all(end in hidden for end in missing) or any(end in outlined for end in ends):
                continue
            found.append(f"{wire.id}: no page draws {' or '.join(missing)}")
        elif (
            not common
            and not given
            and not passed
            and not ringed
            and not crosses(*({shapes.find(n) for n in joins.screws.get(end, ())} for end in ends))
            and wire.point not in named
        ):
            found.append(f"{wire.id}{_NO_PATH}{ends[0]} to {ends[1]}")
    return found


def _screw_pins(built: BuiltProject, text: str) -> list[str] | None:
    """Return the screws that *text* names, such as ["TB:8"] for "TB-8", or None for a bare tag.

    *text* is the part of a name before " / ". A terminal or a core is
    written as its strip or cable and its marking, joined by "-". A pin of
    a device is written as the tag, a space and the pin. A comma separates
    several screws. The check reads the strips, cables and devices of the
    build, and never the layout's own code.
    """
    found: list[str] = []
    for name in text.split(", "):
        tag, space, pin = name.partition(" ")
        device = next((d for d in built.devices if d.tag == tag), None)
        if space:
            if device is None or pin not in device.points:
                return None
            found.append(f"{tag}:{pin}")
            continue
        screw = None
        for strip in built.strips:
            mark = name.removeprefix(f"{strip.tag}-")
            if mark != name and (
                not strip.terminals or any(t.marking == mark for t in strip.terminals)
            ):
                screw = f"{strip.tag}:{mark}"
        for cable in built.cables:
            mark = name.removeprefix(f"{cable.tag}-")
            if mark != name and mark in cable.cores:
                screw = f"{cable.tag}:{mark}"
        if screw is None:
            return None
        found.append(screw)
    return found


def _rail_column(
    lines: list[tuple[Place, ...]], touching: list[tuple[int, int]], tops: set[int], x: float
) -> set[int]:
    """Return the lines of a rail: the upright lines at *x* that touch its top lines *tops*."""
    found = set(tops)
    upright = {
        k for k, line in enumerate(lines) if all(abs(p[0] - x) < EPS for p in (line[0], line[-1]))
    }
    grown = True
    while grown:
        grown = False
        for i, j in touching:
            for k, other in ((i, j), (j, i)):
                if k in found and other in upright and other not in found:
                    found.add(other)
                    grown = True
    return found


def _screw_point(built: BuiltProject, screw: str) -> str | None:
    """Return the id of the point that *screw* is on, from the build alone, or None."""
    tag, _, name = screw.partition(":")
    for device in built.devices:
        if device.tag == tag:
            return device.points.get(name)
    for strip in built.strips:
        for terminal in strip.terminals:
            if strip.tag == tag and terminal.marking == name:
                return terminal.point
    return next((p.id for p in built.points if screw in p.pins), None)


def _pins_on(built: BuiltProject, tag: str, point: BuiltPoint) -> set[str]:
    """Return the screws of device, strip or cable *tag* on *point*. A bank counts each terminal."""
    found = {
        f"{tag}:{pin}"
        for device in built.devices
        if device.tag == tag
        for pin, at in device.points.items()
        if at == point.id
    }
    for strip in built.strips:
        if strip.tag == tag:
            found |= {f"{tag}:{t.marking}" for t in strip.terminals if t.point == point.id}
            banks = {t.bank for t in strip.terminals}
            found |= {
                p for p in point.pins if p.startswith(f"{tag}:") and p[len(tag) + 1 :] not in banks
            }
    found |= {
        p
        for p in point.pins
        if any(p.startswith(f"{c.tag}:") for c in built.cables if c.tag == tag)
    }
    return found


def _stub_over(marks: list[MarkPlace], text: Text) -> Place | None:
    """Return the end of the stub from a Return pin that *text* stands centred under, if any."""
    for m in marks:
        if m.kind == "stub" and abs(m.x - text.x) < EPS and 0 < text.y - m.y <= NAME_REACH:
            return (m.x, m.y)
    return None


def _join_bracket(
    joins: _Joins,
    plan: SheetPlan,
    text: Text,
    ending: Callable[[Place], list],
    style: Style = STYLE,
) -> None:
    """Join the lines at the arrows under a bracket with the name of several points beside it.

    A bracket right of the arrows at the ends of a row's lines has its name
    right of it. The first arrow from the top is the name's first point. A
    bar over the arrows at the tops of rails has its name over it. The
    first arrow from the left is the name's first point. Each line joins
    the point of the name in the same place on every page.
    """
    reach = 2 * style.arrow + style.label_gap + EPS
    for bracket in plan.brackets:
        xs = [p[0] for p in bracket.points]
        ys = [p[1] for p in bracket.points]
        if len(bracket.points) == 2:
            # A bar over the arrows onto rails, with the name centred over it.
            if abs(text.x - (min(xs) + max(xs)) / 2) > EPS or not 0 < ys[0] - text.y <= reach:
                continue
            arrows = sorted(
                (m.x, m.y)
                for m in plan.marks
                if m.kind == "from" and min(xs) <= m.x <= max(xs) and 0 < m.y - ys[0] <= reach
            )
        else:
            # A bracket right of the arrows at the ends of lines, with the name right of it.
            if text.anchor != "start" or not 0 < text.x - max(xs) <= reach:
                continue
            if not min(ys) <= text.y <= max(ys) + style.types["tag"].size:
                continue
            arrows = sorted(
                (
                    (m.x, m.y)
                    for m in plan.marks
                    if m.kind == "to" and min(ys) <= m.y <= max(ys) and 0 < min(xs) - m.x <= reach
                ),
                key=lambda p: p[1],
            )
        for k, arrow in enumerate(arrows):
            for node in ending(arrow):
                joins.join(("name", text.text, k), node)
        return


def _join_figures(joins: _Joins, scene: Scene, page: str, earths: list[str]) -> None:
    """Join each terminal of each figure in *scene* to its stubs, and each stub to its name.

    The name of a stub stands just past its far end. An earth mark at the far
    end is the name of the project's earth rail.
    """
    for k, item in enumerate(scene.items):
        if not isinstance(item, Group) or item.classes != ("figure",):
            continue
        texts = [t for t in item.items if isinstance(t, Text) and t.role == "number"]
        for child in item.items:
            if not isinstance(child, Group) or child.classes != ("pin",):
                continue
            screw = dict(child.data)["pin"]
            joins.land(screw)
            shapes = _shapes(child)
            (circle,) = [s for s in shapes if isinstance(s, Circle)]
            for n, stub in enumerate(s for s in shapes if isinstance(s, Line) and s.role == "line"):
                node = ("stub", page, k, child.data, n)
                joins.land(screw, node)
                near = (stub.x1, stub.y1), (stub.x2, stub.y2)
                far = max(near, key=lambda p: abs(p[0] - circle.cx) + abs(p[1] - circle.cy))
                for text in texts:
                    # A name stands beside the end of a level stub, and under or over the end
                    # of an upright one.
                    drop = NAME_REACH if text.anchor == "middle" else NAME_DROP
                    if abs(text.x - far[0]) <= NAME_DROP and abs(text.y - far[1]) <= drop:
                        for word in _name_words(text.text):
                            joins.join(("name", word), node)
                marked = any(
                    isinstance(s, Line)
                    and s.role != "line"
                    and on_straight(far, (s.x1, s.y1), (s.x2, s.y2))
                    for s in shapes
                )
                if marked and len(earths) == 1:
                    joins.join(("name", earths[0]), node)
