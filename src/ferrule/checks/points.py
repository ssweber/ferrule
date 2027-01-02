"""Checks on points: shorts, earth, pins put on two points, and bypassed parts."""

from __future__ import annotations

from ferrule.bonds import groundable
from ferrule.checks._common import (
    bond_text,
    connection_at,
    earthed,
    joined,
    shorted,
    source_text,
    sources_at,
    target_at,
    target_text,
    what_at,
)
from ferrule.checks.grounding import (
    ONE_FEED,
    screws,
    shorted_bonds,
)
from ferrule.collected import Connection, Node
from ferrule.findings import Finding, Where, finding, site
from ferrule.grammar import code_of
from ferrule.groups import groups
from ferrule.hints import Hint, Words
from ferrule.model import Bond, Conflict, Model, ModelPoint
from ferrule.parts import Through
from ferrule.project import (
    DECLARE_EARTH,
    Element,
    Point,
    Switched,
    earth_rails,
    labeled_code,
    name_order,
)


def two_sources(model: Model) -> list[Finding]:
    """Report each point that joins sources that may not be joined."""
    found = []
    for point in model.points:
        if not shorted(model, point):
            continue
        texts = [source_text(model, n) for n in point.sources]
        pin = _grounding_pin(model, point)
        if pin is None:
            where, hint = _joined_at(model, point), _short_hint(model, point)
        else:
            where, hint = connection_at(pin), ONE_FEED
        found.append(finding("two-sources", site(where, f"shorts {joined(texts)}"), hint=hint))
    return found


def _grounding_pin(model: Model, point: ModelPoint) -> Connection | None:
    """Return the `.pin()` that connects a groundable output to a terminal of a ground row, or None.

    The terminal also serves a load, or the `.pin()` would be a bond
    (bonds.py). The current of the load would return through earth.
    """
    col = model.collected
    others = [n for n in point.sources if n not in col.earth]
    if len(others) != 1 or not groundable(col.nodes[others[0]]):
        return None
    # The pins that a `Joins` puts on the output are the output too.
    screw = screws(model)
    output = screw(others[0])
    links = model.galvanic()
    past = groups([(c.a, c.b) for c in links if output not in (screw(c.a), screw(c.b))])
    earth = {past(n) for n in point.sources if n in col.earth}
    pins = (
        c
        for c in links
        if c.kind == "pin" and c.a in col.terminals and screw(c.b) == output and past(c.a) in earth
    )
    return min(pins, key=lambda c: c.order, default=None)


def _short_hint(model: Model, point: ModelPoint) -> str:
    """Return the hint for *point*, which joins sources that may not be joined."""
    earth = model.collected.earth
    others = [model.collected.nodes[n] for n in point.sources if n not in earth]
    by = _joined_by(model, point)
    if by is None or earth.isdisjoint((by.a, by.b)):
        return "connect it to one of them only; each source needs its own point"
    if not others:
        return "connect the wire to one of them only; each earth rail is a point of its own"
    if any(node.rail is not None for node in others):
        return (
            "ground only the neutral or the 0 V of a supply, which Rail.supply() declares with "
            "neutral="
        )
    return (
        "remove this connection. Only an output of a type that says groundable = True may be "
        "grounded, such as one of a transformer or a power supply"
    )


def both_grounded(model: Model) -> list[Finding]:
    """Report each supply with two outputs that are bonded to earth, which shorts the supply.

    `ferrule.checks.grounding` says which outputs those are. Outputs on two
    different earth rails count too, because the rails meet at the ground of
    the building.
    """
    found = []
    for bonds in shorted_bonds(model):
        rails = joined(list(dict.fromkeys(bond_text(model, b.earth_node) for b in bonds)))
        texts = joined(list(dict.fromkeys(_bonded_text(model, b) for b in bonds)))
        last = max((bond.connection for bond in bonds), key=lambda c: c.order)
        found.append(
            finding(
                "two-sources",
                site(connection_at(last), f"shorts {texts} through {rails}"),
                hint="ground only one of them, and remove the other connection to earth",
            )
        )
    return found


def _bonded_text(model: Model, bond: Bond) -> str:
    """Return the name of the source that *bond* grounds, also at a terminal or a second screw."""
    source = bond.other_node
    if not model.collected.nodes[source].source:
        source = next(iter(model.points[bond.other].sources), source)
    return bond_text(model, source)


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
    """Return the place that joins the first two sources of *point*."""
    by = _joined_by(model, point)
    return connection_at(by) if by is not None else _first_where(model, point.index)


def _joined_by(model: Model, point: ModelPoint) -> Connection | None:
    """Return the connection that joins the first two sources of *point*, or None.

    Of the connections between them, it is the last one in the drawing. A
    join between two Source pins of one source does not count, because the
    device makes it and the drawing does not. Any other join counts only when
    nothing in the drawing joins the two sources.
    """
    path = [
        c
        for c in model.path(point.sources[0], point.sources[1])
        if not (c.kind == "join" and model.one_source(c.a, c.b))
    ]
    return max(path, key=lambda c: (c.kind != "join", c.order), default=None)


def earth_on_supply(model: Model) -> list[Finding]:
    """Report each earth pin that is not on the earth rail's point.

    Earth pins land on a rail that `Rail.earth()` declares. Without one, each
    earth pin is reported as needing it. An earth pin that the rail feeds
    through a part, such as a fuse, gets no finding of its own, because
    `on_earth_rail` reports the part. Neither does one that a row from the
    rail would reach, had the build not left the row out (`rows_joined`).
    """
    nodes = model.collected.nodes
    rail = next(iter(earth_rails(model.project)), None)
    past = earthed(model) | {
        model.point_of.get(row.b)
        for meet in model.meets
        for row in meet.rows
        if sources_at(model, row.a) & model.collected.earth
    }
    found = []
    for point in model.points:
        if point.index in past:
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
                        site(where, f"no earth rail for earth pin {item.shown}"),
                        hint=Hint(
                            "declare one, such as ", DECLARE_EARTH, ", and pin earth pins to it"
                        ),
                    )
                )
                continue
            on = (point.as_names or (point.name or str(point.id),))[0]
            # A .pin() that names the pin by its function says which pin it is.
            by_function = first.decl is not None and first.decl.what == "Earth"
            label = f"earth pin on {on}" if by_function else f"earth pin {item.shown} on {on}"
            found.append(
                finding(
                    "earth-on-supply",
                    site(where, label),
                    hint=Hint("start the row from ", rail.code)
                    if first.kind == "row"
                    else Hint("pin it to ", rail.code),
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
            pin = nodes[node].shown
            first = _first_connection(model, node)
            fed = first.kind in ("row", "or") and first.a in earth
            label = f"{pin} {'fed from' if fed else 'on'} the earth rail {rail}"
            hint = (
                f"take {pin} off {rail}. A ground line takes only terminals, cores, earth pins "
                "and shield pins"
            )
            found.append(
                finding("earth-rail-circuit", site(connection_at(first), label), hint=hint)
            )
    return found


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
    """Report each source that a connection bonds to the earth rail.

    `both_grounded` reports the bonds of a supply that they short.
    """
    shorts = [bond for bonds in shorted_bonds(model) for bond in bonds]
    return [
        finding(
            "earth-bond",
            site(
                connection_at(bond.connection),
                f"{_bonded_text(model, bond)} is bonded to {bond_text(model, bond.earth_node)}",
            ),
            hint="if the bond is not meant, remove this connection",
            level="info",
        )
        for bond in model.bonds
        if bond not in shorts
    ]


def conflicting_pins(model: Model) -> list[Finding]:
    """Report each `.pin()` that disagrees with something else about where a pin goes.

    `.pin()`s that disagree with each other about one pin, or about pins
    that are tied together, make one finding, with a frame for each `.pin()`.
    """
    found = []
    disagree: dict[int, list[Conflict]] = {}
    for conflict in model.conflicts:
        if conflict.tied is not None:
            disagree.setdefault(conflict.tied, []).append(conflict)
        else:
            found.append(_conflict(model, conflict))
    found += [_disagree(model, conflicts) for conflicts in disagree.values()]
    return found


def pin_fed_twice(model: Model) -> list[Finding]:
    """Warn about each pin that a `.pin()` feeds from one place and a row from another (`Model.fed_twice`).

    The wire list has every wire. A pin gets one warning, at the first such row in the file.
    A supplied jumper also feeds the pins beside it. So the hint for such a pin changes the row and
    not the `.pin()`, unless the row passes through a sensor, which the jumper would bypass.
    """
    nodes = model.collected.nodes
    rows: dict[int, list[Connection]] = {}
    pinned: dict[int, Connection] = {}
    for pin, row, by in sorted(model.fed_twice, key=lambda each: each[1].order):
        rows.setdefault(pin, []).append(row)
        pinned[pin] = by
    found = []
    for pin, by in pinned.items():
        assert by.decl is not None
        starts = sorted({str(Hint(_point_code(model, nodes[row.a]))) for row in rows[pin]})
        hint: Words = (
            f"feed {model.text(pin)} in one place: take {_written(model, pin)} out of the "
            ".pin(), or start the row at the strip or the rail that feeds the .pin()"
        )
        window = next((el for row in rows[pin] for el in row.windows), None)
        if by.b != pin and window is not None:
            hint = (
                f"take {_written(model, pin)} out of the jumpered .pin(), because the jumper feeds "
                f"it past {window.device.part_text(window.part or '')}"
            )
        elif by.b != pin:
            start = _point_code(model, nodes[by.a])
            words: list[Words] = [
                f"let the jumper alone feed {model.text(pin)}: start the row with power(",
                start,
                "), and name nothing between that point and the pin",
            ]
            if nodes[by.a].kind == "terminal":
                words += [". If nothing else feeds ", start, ", add a row that ends with feed("]
                words += [start, ")"]
            elif nodes[by.a].kind == "pin" and not nodes[by.a].source:
                words += [". If nothing else feeds ", start]
                words += [", add a row that ends on that part with feed()"]
            hint = Hint(*words)
        found.append(
            finding(
                "pin-fed-twice",
                connection_at(rows[pin][0]),
                target_at(by.decl),
                problem=f"{model.text(pin)} is fed from more than one place. Its .pin() feeds it "
                f"from {target_text(by.decl)}, and the drawing also feeds it from {joined(starts)}.",
                hint=hint,
                level="warning",
            )
        )
    return found


def _written(model: Model, index: int) -> str:
    """Return the name that a `.pin()` writes for the pin at node *index* (`DeviceRec.written`)."""
    node = model.collected.nodes[index]
    if node.device is None or node.pin is None:
        return node.pin or ""
    return node.device.written(node.pin)


def _disagree(model: Model, conflicts: list[Conflict]) -> Finding:
    """Return the finding for the `.pin()`s that put one pin on different points.

    They can also name different pins that a jumper or mounting ties into
    one point. The finding then names each of those pins. *conflicts* has one
    conflict for each `.pin()`.
    """
    nodes = model.collected.nodes
    here = conflicts[0].pin
    # Each entry of a .pin() is listed once, with its place, its point and the pins that it
    # names. Two can share a place: without columns, two .pin()s on one line have the same Where.
    entries = [(target_at(c.decl), target_text(c.decl), c.named) for c in conflicts]
    # One .pin({...}) can put the pin on several points, with "14" and 14, or "1..3" and "2".
    # The entries of one call share the object that is its place.
    calls = {id(c.decl.where) for c in conflicts}
    # Sorted by place, so that the finding does not depend on the order of the file.
    order = sorted(entries, key=lambda e: (e[0].file, e[0].line, e[0].col, e[1]))
    points = list(dict.fromkeys(text for _, text, _ in order))
    # The pins stand in the order of their points: "joins 3 and A2 ... on N1 and on N2".
    ends = list(dict.fromkeys(end for *_, named in order for end in named))
    one = len(calls) == 1
    put = "one .pin() puts" if one else f"{'two' if len(calls) == 2 else len(calls)} .pin()s put"
    on = " and on ".join(points) if len(points) == 2 else joined(points)
    neither = "neither" if len(points) == 2 else "none of them"
    problem = f"{put[0].upper()}{put[1:]} {model.text(here)} on {on}, so it is on {neither}."
    name = _written(model, here)
    hint = f"write {name} once in the .pin()" if one else f"keep {name} in one .pin() only"
    if len(ends) > 1:
        rec = nodes[here].device
        if rec is not None and all(nodes[end].device is rec for end in ends):
            pins = joined([_written(model, end) for end in ends])
            problem = f"{rec.tag} joins {pins} inside"
        else:
            pins = joined([model.text(end) for end in ends])
            problem = f"{pins} are tied together"
        problem += f", and {put} them on {on}, so they are on {neither}."
        hint = f"connect {pins} to one point"
    # Two .pin()s at one place show one frame.
    frames = dict.fromkeys(where for where, *_ in order)
    return finding("pin-two-points", *frames, problem=problem, hint=hint)


def _point_code(model: Model, at: Node | Point) -> Words:
    """Return the point that *at* names in a hint, as a `.pin()` writes it."""
    if isinstance(at, Point):
        return at.code
    if at.rail is not None:
        return at.rail.code
    node = at.index if at.supply_of is None else at.supply_of
    project = model.project
    placed = [each._rec for each in (*project.strips, *project.cables)]
    recs = {id(rec): rec for rec in [*project.devices, *placed]}
    for (owner, name), pin in model.collected.pins.items():
        if pin != node or (rec := recs.get(owner)) is None:
            continue
        if at.kind == "terminal":
            holds = (key for key, part in rec.parts.items() if name in (key, *part.pin_names))
            return rec.part_code(next(holds))
        outputs = [key for key, part in rec.parts.items() if part.pin_names == (name,)]
        if at.supply_of is None or not outputs:
            # One line of an output with several, such as a drive's, is its screw.
            return rec.screw_code(name)
        return labeled_code(rec, outputs[0], rec.part_code(outputs[0]), (at.text,))
    return at.text


def _conflict(model: Model, conflict: Conflict) -> Finding:
    decl = conflict.decl
    to = decl.target.end if isinstance(decl.target, Switched) else decl.target
    # The point of the .pin() in the code of a hint.
    point = "its point" if to is None else code_of(to)
    pin = model.text(conflict.pin)
    name = _written(model, conflict.pin)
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
            hint=Hint("start the row from ", point, ", or pin the contact's other side"),
        )
    if conflict.cause == "cut":
        return finding(
            "linked-apart",
            site(
                what_at(decl),
                f"{conflict.other} is not on {target}, so the jumper can't reach {pin}",
            ),
            hint=Hint(
                f"jumper {name} to ",
                point,
                f" another way, or put {conflict.other} back on ",
                point,
            ),
        )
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
            hint=Hint(f"leave {name} out of the jumpered pins, or change ret= to ", point)
            if run
            else Hint(
                f"remove {name} from the .pin(), or move the row to a power() whose ret= is ", point
            ),
        )
    cause, change = _cause(conflict)
    if conflict.kind == "linked-apart":
        return finding(
            "linked-apart",
            site(what_at(decl), f"{cause} puts {pin} on {conflict.other}"),
            hint=Hint(f"leave {name} out of the jumpered pins, or {change} to ", point),
        )
    return finding(
        "pin-two-points",
        site(target_at(decl), f"{pin} is already on {conflict.other}"),
        hint=Hint(
            f"remove {name} from the .pin(), or change the connection to ",
            conflict.other if conflict.at is None else _point_code(model, conflict.at),
        ),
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
        hint: Words = "give the blocks the same ret=, or move the rows under one ret="
        if apart.source == apart.pin:
            problem = f"ret= puts {pin} on {points}, and {pin} is a source itself."
            hint = f"move the row to a power() without ret=, and connect {pin} in another row"
        elif apart.source is not None:
            source = model.collected.nodes[apart.source]
            assert source.device is not None and source.pin is not None
            problem = (
                f"ret= puts {pin} on {points}, and {pin} is tied to {model.text(apart.source)}."
            )
            hint = Hint("set ret= to the source ", source.device.screw_code(source.pin))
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
                point = model.points[a]
                found.append(
                    finding(
                        "bypassed",
                        site(
                            where,
                            f"bypassed: {into.name} and {out.name} are both on "
                            f"{point.name or point.id}",
                        ),
                        hint=Hint(
                            "remove the connection that joins the two sides of ",
                            rec.part_code(part_name) if el is None else el.words,
                            ", often a second row that lands on its far side",
                        ),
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
    It does not say how the devices are mounted, because the mounting that
    ties the pins can run through devices that own none of them.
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
            name = (point.name or str(point.id)) if point is not None else model.text(node)
            if name not in names:
                names.append(name)
        if apart.inside is not None:
            pins = joined([col.nodes[n].pin or "" for n in apart.nodes])
            problem = f"{apart.inside.tag} joins {pins} inside"
        else:
            pins = joined([model.text(n) for n in apart.nodes])
            problem = f"{pins} are tied together"
        found.append(
            finding(
                "linked-apart",
                *sites,
                problem=f"{problem}, and they are on {joined(sorted(names, key=name_order))}.",
                hint=f"connect {pins} to one point",
            )
        )
    return found
