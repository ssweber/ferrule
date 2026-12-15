"""Checks on points: shorts, earth, pins put on two points, and bypassed parts."""

from __future__ import annotations

from ferrule.checks._common import (
    bond_text,
    connection_at,
    joined,
    shorted,
    source_text,
    target_at,
    target_text,
    what_at,
)
from ferrule.connect import Connection, groups
from ferrule.findings import Finding, Where, finding, site
from ferrule.parts import Through
from ferrule.project import DeviceRec, Element, py_name
from ferrule.resolve import Conflict, Model, ModelPoint


def two_sources(model: Model) -> list[Finding]:
    """Report each point that joins sources that may not be joined."""
    found = []
    for point in model.points:
        if not shorted(model, point):
            continue
        where = _joined_at(model, point)
        texts = [source_text(model, n) for n in point.sources]
        found.append(
            finding(
                "two-sources",
                site(where, f"shorts {joined(texts)}"),
                hint="connect it to one of them only; each source needs its own point",
            )
        )
    return found


def shared_minus(model: Model) -> list[Finding]:
    """Report each point that the minus outputs of two or more supplies share."""
    found = []
    for point in model.points:
        if len(point.sources) < 2 or shorted(model, point):
            continue
        texts = [source_text(model, n) for n in point.sources]
        found.append(
            finding(
                "shared-minus",
                site(_joined_at(model, point), f"{joined(texts)} are one point"),
                hint="if the supplies are not meant to share a minus, remove this connection",
                level="info",
            )
        )
    return found


def _joined_at(model: Model, point: ModelPoint) -> Where:
    """Return the place that joins the first two sources of *point*.

    Of the connections between them, it is the last one in the drawing. A
    join between two Source pins of one source does not count, because the
    device makes it and the drawing does not.
    """
    path = [
        c
        for c in model.path(point.sources[0], point.sources[1])
        if not (c.kind == "join" and model.one_source(c.a, c.b))
    ]
    if path:
        return connection_at(max(path, key=lambda c: c.order))
    return _first_where(model, point.index)


def earth_on_supply(model: Model) -> list[Finding]:
    """Report each earth pin that is not on the earth rail's point.

    Earth pins land on a rail declared with `earth=True`. Without one, each
    earth pin is reported as needing it.
    """
    nodes = model.collected.nodes
    rail = _earth_name(model)
    found = []
    for point in model.points:
        if set(point.nodes) & model.collected.earth:
            continue
        for node in point.nodes:
            if _function(model, node) != "Earth":
                continue
            item = nodes[node]
            first = _first_connection(model, node)
            where = connection_at(first)
            if rail is None:
                found.append(
                    finding(
                        "no-earth-rail",
                        site(where, f"no earth rail for earth pin {item.text}"),
                        hint='declare one, such as PE = Rail("PE", earth=True), and pin earth '
                        "pins to it",
                    )
                )
                continue
            on = (point.as_names or (point.name or point.id,))[0]
            # A .pin() that names the pin by its function says which pin it is.
            by_function = first.decl is not None and first.decl.what == "Earth"
            label = f"earth pin on {on}" if by_function else f"earth pin {item.text} on {on}"
            found.append(
                finding(
                    "earth-on-supply",
                    site(where, label),
                    hint=f"pin it to {rail}",
                )
            )
    return found


def on_earth_rail(model: Model) -> list[Finding]:
    """Report each pin on the earth rail's point that is not an earth or shield pin.

    Such a pin puts a circuit on earth, which is an `earth-rail-circuit`
    error. `two_sources` reports a point that joins sources that may not be
    joined, so this check skips it.
    """
    nodes = model.collected.nodes
    found = []
    for point in model.points:
        earth = set(point.nodes) & model.collected.earth
        if not earth or shorted(model, point):
            continue
        rail = nodes[min(earth)].text
        for node in point.nodes:
            if nodes[node].kind != "pin" or _function(model, node) in ("Earth", "Shield"):
                continue
            pin = nodes[node].text
            first = _first_connection(model, node)
            if first.kind in ("row", "or") and first.a in earth:
                label = f"{pin} fed from the earth rail {rail}"
                hint = "start the row from a supply rail or a supply output"
            else:
                label = f"{pin} on the earth rail {rail}"
                hint = f"connect {pin} to its supply; only earth and shield pins land on {rail}"
            found.append(
                finding("earth-rail-circuit", site(connection_at(first), label), hint=hint)
            )
    return found


def _earth_name(model: Model) -> str | None:
    """Return the name of the first earth rail declared, or None when there is none."""
    nodes = model.collected.nodes
    earth = sorted((nodes[n] for n in model.collected.earth), key=lambda n: n.key)
    return earth[0].text if earth else None


def _function(model: Model, node: int) -> str | None:
    item = model.collected.nodes[node]
    if item.device is None or item.pin is None:
        return None
    return item.device.pins[item.pin].function


def _first_connection(model: Model, node: int) -> Connection:
    """Return the first standing connection to *node*, in source order."""
    # A node on a point has a connection, since a point joins two nodes or more.
    reach = [c for c in model.connections if node in (c.a, c.b)]
    return min(reach, key=lambda c: c.order)


def earth_bonds(model: Model) -> list[Finding]:
    """Report each source that a connection bonds to the earth rail."""
    return [
        finding(
            "earth-bond",
            site(
                connection_at(bond.connection),
                f"{bond_text(model, bond.other_node)} is bonded to {bond_text(model, bond.earth_node)}",
            ),
            hint="if the bond is not meant, remove this connection",
            level="info",
        )
        for bond in model.bonds
    ]


def conflicting_pins(model: Model) -> list[Finding]:
    """Report each `.pin()` that disagrees with something else about where a pin goes.

    `.pin()`s that disagree with each other about one pin make one finding
    for that pin, with a frame for each `.pin()`.
    """
    found = []
    disagree: dict[int, list[Conflict]] = {}
    for conflict in model.conflicts:
        if conflict.cause == "pin" and conflict.kind != "symmetric-fed":
            disagree.setdefault(conflict.pin, []).append(conflict)
        else:
            found.append(_conflict(model, conflict))
    found += [_disagree(model, conflicts) for conflicts in disagree.values()]
    return found


def _disagree(model: Model, conflicts: list[Conflict]) -> Finding:
    """Return the one finding for `.pin()`s that put one pin on different points."""
    pin = model.text(conflicts[0].pin)
    name = model.collected.nodes[conflicts[0].pin].pin or ""
    # Each .pin() is counted once, even when two share a place: without
    # columns, two .pin()s on one line have the same Where.
    pins: dict[object, tuple[Where, str]] = {}
    for conflict in conflicts:
        pins[id(conflict.decl)] = (target_at(conflict.decl), target_text(conflict.decl))
        if conflict.by is not None:
            pins[id(conflict.by)] = (target_at(conflict.by), target_text(conflict.by))
        elif conflict.cause_where is not None:
            pins.setdefault(conflict.cause_where, (conflict.cause_where, conflict.other))
    # Sorted by place, so that the finding does not depend on the order of the file.
    order = sorted(pins.values(), key=lambda p: (p[0].file, p[0].line, p[0].col, p[1]))
    points = list(dict.fromkeys(text for _, text in order))
    count = "Two" if len(order) == 2 else str(len(order))
    on = " and on ".join(points) if len(points) == 2 else joined(points)
    neither = "neither" if len(points) == 2 else "none of them"
    return finding(
        "pin-two-points",
        # Two .pin()s at one place show one frame.
        *dict.fromkeys(where for where, _ in order),
        problem=f"{count} .pin()s put {pin} on {on}, so it is on {neither}.",
        hint=f"keep {name} in one .pin() only",
    )


def _conflict(model: Model, conflict: Conflict) -> Finding:
    decl = conflict.decl
    pin = model.text(conflict.pin)
    name = model.collected.nodes[conflict.pin].pin or ""
    target = target_text(decl)
    if conflict.kind == "symmetric-fed":
        row = conflict.row
        assert row is not None and row.element is not None
        return finding(
            "symmetric-fed",
            row.where,
            target_at(decl),
            problem=f"The .pin() feeds {pin} from {target}, and the row feeds it from "
            f"{model.text(row.a)}.",
            hint=f"start the row from {target}, or pin the contact's other side",
        )
    if conflict.cause == "cut":
        return finding(
            "linked-apart",
            site(
                what_at(decl),
                f"{conflict.other} is not on {target}, so the jumper can't reach {pin}",
            ),
            hint=f"jumper {name} to {target} another way, or put {conflict.other} back on {target}",
        )
    # Another .pin()'s point is named as that .pin() writes it.
    other = target_text(conflict.by) if conflict.by is not None else conflict.other
    if conflict.cause == "ret" and conflict.cause_where is not None:
        # Neither place alone is wrong, so the finding shows both.
        run = conflict.kind == "linked-apart"
        asked = pin if conflict.asked is None else model.text(conflict.asked)
        problem = f"The {'jumpered ' if run else ''}.pin() puts {pin} on {target}, and ret= puts "
        if asked == pin:
            problem += f"it on {conflict.other}."
        else:
            problem += f"{asked} on {conflict.other}. {pin} and {asked} are tied together."
        return finding(
            conflict.kind,
            what_at(decl) if run else target_at(decl),
            conflict.cause_where,
            problem=problem,
            hint=f"leave {name} out of the jumpered pins, or change ret= to {target}"
            if run
            else f"remove {name} from the .pin(), or move the row to a power() whose ret= is "
            f"{target}",
        )
    cause, change = _cause(conflict)
    if conflict.kind == "linked-apart":
        return finding(
            "linked-apart",
            site(what_at(decl), f"{cause} puts {pin} on {other}"),
            hint=f"leave {name} out of the jumpered pins, or {change} to {target}",
        )
    return finding(
        "pin-two-points",
        site(target_at(decl), f"{pin} is already on {conflict.other}"),
        hint=f"remove {name} from the .pin(), or change the connection to {conflict.other}",
    )


def _cause(conflict: Conflict) -> tuple[str, str]:
    """Return what put the pin on its other point, and what to change instead."""
    if conflict.cause == "mount":
        return "mounting", "fit the device elsewhere and move the pin"
    if conflict.cause == "jumper":
        return "a device's jumper", "move the jumpered pins"
    if conflict.cause == "supply":
        return "the supply's name", "name the supply output"
    return "a row", "move the row"


def rets_apart(model: Model) -> list[Finding]:
    """Report each Return pin that gets no `ret=` wire.

    Either the `ret=`s name different points, or the pin is tied to another
    source. The finding has a frame at each row that ends on the part.
    """
    found = []
    for apart in model.ret_apart:
        pin = model.text(apart.pin)
        places = [c.element.where for c in apart.connections if c.element is not None]
        places = sorted(dict.fromkeys(places), key=lambda w: (w.file, w.line, w.col))
        points = joined(list(apart.points))
        if apart.source == pin:
            problem = f"ret= puts {pin} on {points}, and {pin} is a source itself."
            hint = f"move the row to a power() without ret=, and connect {pin} in another row"
        elif apart.source:
            problem = f"ret= puts {pin} on {points}, and {pin} is tied to {apart.source}."
            hint = f"set ret= to the source {apart.source}"
        else:
            if len(apart.points) == 2:
                first, second = apart.points
                problem = (
                    f"ret= puts {pin} on {first} in one power() and on {second} in another, "
                    "so it is on neither."
                )
            else:
                problem = (
                    f"ret= puts {pin} on {points} in different power() blocks, so it is on none "
                    "of them."
                )
            hint = "give the blocks the same ret=, or move the rows under one ret="
        found.append(finding("ret-two-points", *places, problem=problem, hint=hint))
    return found


def bypassed(model: Model) -> list[Finding]:
    """Report each pole of a Through part whose two sides are on one point."""
    found = []
    first_use = {}
    for el in sorted(model.collected.uses, key=lambda el: (el.where.file, el.where.line)):
        first_use.setdefault((id(el.device), el.part), el)
    for rec in model.project.devices:
        for part_name, part in rec.parts.items():
            if not isinstance(part, Through):
                continue
            for into, out in part.poles + part.nc:
                a = model.point_of.get(model.collected.pin(rec, into.name))
                b = model.point_of.get(model.collected.pin(rec, out.name))
                if a is None or a != b:
                    continue
                el = first_use.get((id(rec), part_name))
                where = el.where if el is not None else rec.where
                written = (
                    (el.written or el.text) if el is not None else f"{py_name(rec.tag)}.{part_name}"
                )
                point = model.points[a]
                found.append(
                    finding(
                        "bypassed",
                        site(
                            where,
                            f"bypassed: {into.name} and {out.name} are both on "
                            f"{point.name or point.id}",
                        ),
                        hint=f"remove the connection that joins the two sides of {written}, "
                        "often a second row that lands on its far side",
                    )
                )
    return found


def fed_by_itself(model: Model) -> list[Finding]:
    """Report each ring of fed parts that no source feeds.

    No rail or Source pin leads to any part of such a ring. Each ring
    is one finding. A part that the ring feeds has no finding of its own.
    """
    col = model.collected
    after: dict[int, set[int]] = {}

    def step(a: int, b: int) -> None:
        after.setdefault(a, set()).add(b)

    for c in col.connections:
        step(c.a, c.b)
        if c.kind not in ("row", "or", "pin", "feed"):
            # These run both ways. A row runs from its source to its end.
            step(c.b, c.a)
    for _, start, end in col.passes:
        step(start, end)
    live = _reach(after, {n.index for n in col.nodes if n.source} | col.unresolved)
    starts = {id(el) for el in col.starts}
    dead = [(el, a, b) for el, a, b in col.passes if id(el) in starts and a not in live]
    feeds = [_reach(after, {b}) for _, _, b in dead]
    rings: list[tuple[int, int]] = []
    own: dict[int, int] = {}
    for i, (el, start, _) in enumerate(dead):
        above = [j for j, reach in enumerate(feeds) if start in reach]
        # Any part above that this one does not feed is nearer the cause.
        if i not in above or any(dead[j][1] not in feeds[i] for j in above):
            continue
        rings += [(i, j) for j in above] + [(own.setdefault(id(el), i), i)]
    ring = groups(rings)
    members: dict[int, list[Element]] = {}
    for i in {i for pair in rings for i in pair}:
        members.setdefault(ring(i), []).append(dead[i][0])
    found = []
    for elements in members.values():
        # One element for each part, however many poles it has. Two on one line stay apart.
        each = {id(el): el for el in elements}.values()
        listed = sorted(each, key=lambda el: (el.where.file, el.where.line, el.where.col, el.text))
        first = listed[0]
        found.append(
            finding(
                "not-fed",
                site(first.where, f"no source reaches the row that feeds {first.text}"),
                *(el.where for el in listed[1:]),
                hint="start one of these rows from a rail or a supply output",
            )
        )
    return found


def _reach(after: dict[int, set[int]], start: set[int]) -> set[int]:
    """Return the nodes that the steps in *after* lead to from *start*, with *start*."""
    seen = set(start)
    queue = list(start)
    while queue:
        for node in after.get(queue.pop(), ()):
            if node not in seen:
                seen.add(node)
                queue.append(node)
    return seen


def _first_where(model: Model, point: int) -> Where:
    connections = [c for c in model.galvanic() if model.point_of.get(c.a) == point]
    return connections[0].where


def joined_apart(model: Model) -> list[Finding]:
    """Report each group of tied pins with a `Joins` that other connections put on two points.

    A group inside one device names its pins as the type does. A group that
    mounting or a jumper ties across devices names each pin with its device.
    """
    found = []
    col = model.collected
    for apart in model.apart:
        sites = []
        names: list[str] = []
        for node in apart.nodes:
            touching = [c for c in model.connections if node in (c.a, c.b) and c.kind != "join"]
            if touching:
                first = min(touching, key=lambda c: (c.where.file, c.where.line, c.order))
                sites.append(connection_at(first))
            else:
                rec = col.nodes[node].device
                assert rec is not None
                sites.append(rec.where)
            point = model.points[model.point_of[node]] if node in model.point_of else None
            name = (point.name or point.id) if point is not None else model.text(node)
            if name not in names:
                names.append(name)
        if len(apart.devices) == 1:
            pins = joined([col.nodes[n].pin or "" for n in apart.nodes])
            problem = f"{apart.devices[0].tag} joins {pins} inside"
        else:
            pins = joined([model.text(n) for n in apart.nodes])
            problem = f"{_fitted(apart.devices)} tie {pins} together"
        found.append(
            finding(
                "linked-apart",
                *sites,
                problem=f"{problem}, and they are on {joined(names)}.",
                hint=f"connect {pins} to one point",
            )
        )
    return found


def _fitted(devices: tuple[DeviceRec, ...]) -> str:
    """Return how a finding names *devices*, which fitting ties together, host first."""
    host, *rest = devices
    if not all(any(h is host for h in rec.hosts) for rec in rest):
        return f"{joined([rec.tag for rec in devices])}, which are fitted together,"
    if len(rest) == 1:
        return f"{host.tag} and {rest[0].tag}, which is fitted to it,"
    return f"{host.tag} and the devices fitted to it, {joined([rec.tag for rec in rest])},"
