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

import re
from itertools import pairwise

from ferrule import symbols
from ferrule.built import BuiltEnd, BuiltPartRef, BuiltPinAt, BuiltPower, BuiltProject, BuiltRow
from ferrule.layout import Placements, SheetPlan
from ferrule.style import STYLE, Style

Place = tuple[float, float]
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
        for p in placed.pins:
            if p.name == "earth" and part.earth:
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

CITE = re.compile(r"\((\d+)-([A-Z])-(\d+)\)")


def in_zone(
    cite: tuple[int, str, int],
    sheet: int,
    box: tuple[float, float, float, float],
    style: Style = STYLE,
) -> bool:
    """Say whether the box (x, y, w, h) on *sheet* touches the zone that *cite* names.

    A drawing too big for the frame has places past it. Such a place is in
    the zone at the edge of the frame nearest to it.
    """
    number, row, column = cite
    if number != sheet:
        return False
    m = style.margin
    right, bottom = style.page_width - m, style.page_height - m
    col_w = (right - m) / style.zone_columns
    row_h = (bottom - m) / len(style.zone_rows)
    left = m + (column - 1) * col_w
    top = m + style.zone_rows.index(row) * row_h
    x, y, w, h = box
    x0, x1 = min(max(x, m), right), min(max(x + w, m), right)
    y0, y1 = min(max(y, m), bottom), min(max(y + h, m), bottom)
    return (
        x0 <= left + col_w + EPS
        and left <= x1 + EPS
        and y0 <= top + row_h + EPS
        and top <= y1 + EPS
    )


def cites(text: str) -> list[tuple[int, str, int]]:
    """Return each sheet-row-column reference in *text*."""
    return [(int(s), r, int(c)) for s, r, c in CITE.findall(text)]


def reference_problems(built: BuiltProject, placements: Placements) -> list[str]:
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
    drawn: dict[tuple[str, str], list[tuple[int, tuple[float, float, float, float], bool]]] = {}
    for plan in placements.sheets:
        for place in plan.parts:
            if place.kind == "part" and place.ref.part is not None:
                b = place.box
                drawn.setdefault((place.ref.device, place.ref.part), []).append(
                    (plan.number, (b.x, b.y, b.w, b.h), place.ref.nc)
                )

    Box4 = tuple[float, float, float, float]

    def missing(
        targets: list[list[tuple[int, Box4]]], named: list[tuple[int, str, int]], what: str
    ) -> None:
        """Report a cite in no zone of a target, and a target with no cite in any of its zones.

        A target is drawn at one place or more, such as a name over the
        arrows of several lines. A cite of any of them names the target.
        """
        for cite in named:
            if not any(in_zone(cite, s, box) for group in targets for s, box in group):
                found.append(f"{what} names {cite}, where its target is not drawn")
        for group in targets:
            if not any(in_zone(cite, s, box) for cite in named for s, box in group):
                found.append(f"{what} names no zone of its target on sheet {group[0][0]}")

    for plan in placements.sheets:
        for place in plan.parts:
            if place.kind != "part" or place.ref.part is None:
                continue
            key = (place.ref.device, place.ref.part)
            what = f"{place.name} on sheet {plan.number}"
            texts = [r.text for r in place.refs]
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
                for ref in place.refs:
                    for cite in cites(ref.text):
                        if not any(
                            in_zone(cite, s, box) and (ref.contact == "nc") == nc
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
        # Each name at an arrow: the arrows on the other side of its points.
        refs = [label for label in plan.labels if label.role == "xref"]
        for label in plan.labels:
            if label.arrow is None:
                continue
            side = label.arrow.side
            points = label.arrow.points
            # Each name on the other side of a shared point, drawn at the marks of its arrows.
            groups = [
                [
                    (p.number, (m.x, m.y, 0.0, 0.0))
                    for m in p.marks
                    if m.kind == ("from" if side == "to" else "to") and m.point in o.arrow.points
                ]
                for p in placements.sheets
                for o in p.labels
                if o.arrow is not None and o.arrow.side != side and o.arrow.points & points
            ]
            targets = [group for group in groups if group]
            after = [r for r in refs if r.y == label.y and r.x > label.x and r.point == label.point]
            if not targets and not after:
                continue
            what = f"the name {label.text!r} on sheet {plan.number}"
            if len(after) != 1:
                found.append(f"{what} has {len(after)} labels of references after it")
                continue
            if not aside and "not drawn" in after[0].text:
                found.append(f"{what} reads (not drawn) with no block set aside")
            missing(targets, cites(after[0].text), what)
    return found
