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
from dataclasses import fields, is_dataclass
from itertools import pairwise
from typing import assert_never

from ferrule import symbols, xref
from ferrule.built import (
    BuiltEnd,
    BuiltItem,
    BuiltLines,
    BuiltPartRef,
    BuiltPinAt,
    BuiltPointRef,
    BuiltPower,
    BuiltProject,
    BuiltRailRef,
    BuiltRow,
    BuiltSheet,
)
from ferrule.fonts import text_box
from ferrule.layout import Placements, SheetPlan
from ferrule.rungs import row_ends, supply_output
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

# A reference names a sheet such as 4, or an extra page such as 4.1 (decisions #156).
CITE = re.compile(r"\((\d+(?:\.\d+)?)-([A-Z])-(\d+)\)")


def in_zone(
    cite: tuple[str, str, int],
    sheet: str,
    box: tuple[float, float, float, float],
    style: Style = STYLE,
) -> bool:
    """Say whether the box (x, y, w, h) on *sheet* touches the zone that *cite* names.

    *sheet* is the sheet's number as it prints, such as "4.1". A row too
    long for the sheet has places right of the frame (design §5). Such a
    place is in the zone of the frame's right column. Nothing is drawn
    above or below the frame (`outside_frame()`), so the y of a place is
    read as it is.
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
    return (
        x0 <= left + col_w + EPS
        and left <= x1 + EPS
        and y <= top + row_h + EPS
        and top <= y + h + EPS
    )


def cites(text: str) -> list[tuple[str, str, int]]:
    """Return each sheet-row-column reference in *text*, with the sheet as it prints."""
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
    drawn: dict[tuple[str, str], list[tuple[str, tuple[float, float, float, float], bool]]] = {}
    for plan in placements.sheets:
        for place in plan.parts:
            if place.kind == "part" and place.ref.part is not None:
                b = place.box
                drawn.setdefault((place.ref.device, place.ref.part), []).append(
                    (plan.label, (b.x, b.y, b.w, b.h), place.ref.nc)
                )

    Box4 = tuple[float, float, float, float]

    def missing(
        targets: list[list[tuple[str, Box4]]], named: list[tuple[str, str, int]], what: str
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
            what = f"{place.name} on sheet {plan.label}"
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


def break_problems(built: BuiltProject, placements: Placements) -> list[str]:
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
                        if any(f.kind == "from" and f.point == m.point for f in p.marks)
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
                    (xref.cite(xref.Spot(page.label, f.x, f.y)), f)
                    for f in page.marks
                    if f.kind == "from" and f.point == m.point
                ]
                under = _refs_near(plan, m.point, m.x, m.y, m.y + NEAR)
                back = xref.cite(xref.Spot(plan.label, m.x, m.y))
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
        found += _start_problems(plans)
        sheet = next(s for s in built.sheets if s.number == number)
        for block in sheet.blocks:
            parts = {(ref.device, ref.part) for ref in _part_refs(block)}
            drawn = [
                k
                for k, plan in enumerate(plans)
                if any((p.ref.device, p.ref.part) in parts for p in plan.parts)
            ]
            if len(drawn) < 2:
                continue

            def lead(item: object) -> str | None:
                match item:
                    case BuiltRailRef():
                        return next((p.id for p in built.points if item.name in p.rails), None)
                    case BuiltPartRef():
                        output = supply_output(item, points)
                        return output.id if output is not None else None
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


def _start_problems(plans: list[SheetPlan]) -> list[str]:
    """Return a line for each arrow over a rail on a later page of a sheet that no arrow explains.

    *plans* holds the pages of one sheet, in order. Each arrow that starts
    a rail under its name on a page after the first prints at least one
    zone. Each zone that names a page of the same sheet names an arrow on
    the rail's point there: an arrow down that cites this arrow back, or
    the arrow of a row's name, which `reference_problems` pairs.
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
            back = xref.cite(xref.Spot(plan.label, f.x, f.y))
            for zone in zones:
                page = by_label.get(zone.strip("()").rsplit("-", 2)[0])
                if page is None:
                    continue
                downs = [
                    m
                    for m in page.marks
                    if m.kind == "down"
                    and m.point == f.point
                    and xref.cite(xref.Spot(page.label, m.x, m.y)) == zone
                    and back in _refs_near(page, m.point, m.x, m.y, m.y + NEAR)
                ]
                names = [
                    m
                    for m in page.marks
                    if m.kind == "to"
                    and m.point == f.point
                    and xref.cite(xref.Spot(page.label, m.x, m.y)) == zone
                ]
                if not downs and not names:
                    found.append(
                        f"{what} cites {zone}, and no arrow down there on its point cites it back"
                    )
    return found


# How far from an arrow the references that belong to it can stand.
NEAR = 4 * STYLE.arrow + 2 * (STYLE.types["xref"].size + STYLE.text_gap)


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
    child: BuiltPower | BuiltRow | BuiltEnd = node
    for parent in reversed(chain[:-1]):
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
    inner = style.margin + style.zone_band
    bottom = style.page_height - inner - style.title_height - style.row_clear
    return lowest > bottom + EPS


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
        for i, line in enumerate(part.ref.pins):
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
