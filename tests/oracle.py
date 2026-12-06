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

from itertools import pairwise

from ferrule import symbols
from ferrule.built import BuiltEnd, BuiltPartRef, BuiltPinAt, BuiltPower, BuiltProject, BuiltRow
from ferrule.layout import SheetPlan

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
