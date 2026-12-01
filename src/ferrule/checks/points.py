"""Checks on points: shorts, earth, pins put on two points, and bypassed parts."""

from __future__ import annotations

from ferrule.checks._common import bond_text, finding, joined, source_text, target_text
from ferrule.connect import Connection
from ferrule.findings import Finding, Where
from ferrule.parts import Through
from ferrule.project import py_name
from ferrule.resolve import Conflict, Model


def two_sources(model: Model) -> list[Finding]:
    """Report each point that joins two sources, which shorts them."""
    found = []
    for point in model.points:
        if len(point.sources) < 2:
            continue
        path = model.path(point.sources[0], point.sources[1])
        # The connection that the drawing makes last is the one that closes the short.
        where = max(path, key=lambda c: c.order).where if path else _first_where(model, point.index)
        texts = [source_text(model, n) for n in point.sources]
        found.append(
            finding(
                "two-sources",
                where,
                f"This connection joins {joined(texts)} on one point, which shorts them.",
                "Connect it to one of them only. Each source needs its own point.",
            )
        )
    return found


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
            where = _first_connection(model, node).where
            if rail is None:
                found.append(
                    finding(
                        "no-earth-rail",
                        where,
                        f"{item.text} is an earth pin, and the project declares no earth rail.",
                        'Declare one, such as PE = Rail("PE", earth=True), and pin earth pins '
                        "to it.",
                    )
                )
                continue
            found.append(
                finding(
                    "earth-on-supply",
                    where,
                    f"{item.text} is an earth pin, and this connection puts it on "
                    f"{(point.as_names or (point.name or point.id,))[0]}, not on the earth rail {rail}.",
                    f"Pin it to {rail}. To bond a supply to earth, pin the supply's own pin "
                    f'to the earth rail, as in .pin("-", {rail}).',
                )
            )
    return found


def on_earth_rail(model: Model) -> list[Finding]:
    """Report each pin on the earth rail's point that is not an earth or shield pin.

    Such a pin puts a circuit on earth. A point that already joins two
    sources is left to `two_sources`.
    """
    nodes = model.collected.nodes
    found = []
    for point in model.points:
        earth = set(point.nodes) & model.collected.earth
        if not earth or len(point.sources) > 1:
            continue
        rail = nodes[min(earth)].text
        for node in point.nodes:
            if nodes[node].kind != "pin" or _function(model, node) in ("Earth", "Shield"):
                continue
            pin = nodes[node].text
            first = _first_connection(model, node)
            if first.kind in ("row", "or") and first.a in earth:
                message = (
                    f"This row starts from the earth rail {rail} and feeds {pin}. Only earth and "
                    "shield pins land on the earth rail."
                )
                fix = "Start the row from a supply rail or a supply output."
            else:
                message = (
                    f"This connection puts {pin} on the earth rail {rail}, which joins earth to "
                    "a circuit. Only earth and shield pins land on the earth rail."
                )
                fix = (
                    f"Connect {pin} to its supply instead. To bond a supply to earth, pin the "
                    f'supply\'s own pin to the earth rail, as in .pin("-", {rail}).'
                )
            found.append(finding("two-sources", first.where, message, fix))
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
            bond.connection.where,
            f"{bond_text(model, bond.other_node)} is bonded to {bond_text(model, bond.earth_node)}.",
            "Nothing to do if the bond is meant. If it is not, remove this connection.",
            level="info",
        )
        for bond in model.bonds
    ]


def conflicting_pins(model: Model) -> list[Finding]:
    """Report each `.pin()` that the build left out because it puts a pin on another point."""
    return [_conflict(model, c) for c in model.conflicts]


def _conflict(model: Model, conflict: Conflict) -> Finding:
    decl = conflict.decl
    rec = decl.device
    pin = model.text(conflict.pin)
    name = model.collected.nodes[conflict.pin].pin or ""
    device = py_name(rec.tag)
    target = target_text(decl)
    if conflict.kind == "symmetric-fed":
        row = conflict.row
        assert row is not None and row.element is not None
        written = row.element.written or row.element.text
        return finding(
            "symmetric-fed",
            row.where,
            f"{written}: the declaration at {decl.where} feeds {pin} from {target}, and this row "
            f"feeds it from {model.text(row.a)}.",
            f"Start the row from {target}, or pin the contact's other side.",
        )
    if conflict.cause == "cut":
        return finding(
            "linked-apart",
            decl.where,
            f"{device}.pin({decl.what}, ..., jumpered=True) links {pin} to {target} through "
            f"{conflict.other}, and {conflict.other} is not on {target}, so the jumper no longer "
            f"reaches {pin}.",
            f"Jumper {name} to {target} another way, or put {conflict.other} back on {target}.",
        )
    cause, change = _cause(conflict)
    # Another .pin()'s point is named as that .pin() writes it.
    other = target_text(conflict.by) if conflict.by is not None else conflict.other
    if conflict.kind == "linked-apart":
        # Two .pin()s that disagree leave the pin on neither point.
        neither = ", so the build connects it to neither" if conflict.cause == "pin" else ""
        return finding(
            "linked-apart",
            decl.where,
            f"{device}.pin({decl.what}, ..., jumpered=True) links {pin} to {target}, and "
            f"{cause} puts {pin} on {other}{neither}.",
            f"Leave {name} out of the jumpered pins, or {change} to {target}.",
        )
    written = decl.what if name in decl.function_pins else f'"{name}"'
    if conflict.cause == "pin":
        return finding(
            "pin-two-points",
            decl.where,
            f"{device}.pin({written}, ...) puts {pin} on {target}, and the .pin() at "
            f"{conflict.cause_where} puts it on {other}, so the build connects it "
            "to neither.",
            f"Put {pin} on one point: remove {name} from one of the two .pin()s.",
        )
    return finding(
        "pin-two-points",
        decl.where,
        f"{device}.pin({written}, ...) puts {pin} on {target}, and {pin} is already connected "
        f"to {conflict.other}.",
        f"Remove {name} from the .pin(), or change the connection to {conflict.other}.",
    )


def _cause(conflict: Conflict) -> tuple[str, str]:
    """Return what put the pin on its other point, and what to change instead."""
    if conflict.cause == "mount":
        return "mounting", "fit the device elsewhere and move the pin"
    if conflict.cause == "jumper":
        return "the single-phase jumper", "move the jumpered pins"
    if conflict.cause == "pin":
        return f"the .pin() at {conflict.cause_where}", "change that .pin()"
    if conflict.cause == "supply":
        return "the supply's name", "name the supply output"
    return "a row", "move the row"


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
                        where,
                        f"{rec.tag}:{into.name} and {rec.tag}:{out.name} are both on "
                        f"{point.name or point.id}, so {written} is bypassed.",
                        f"Find the connection that joins the two sides of {written} and remove it. "
                        f"It is often a second row that lands on a pin that a row through "
                        f"{written} also reaches.",
                    )
                )
    return found


def _first_where(model: Model, point: int) -> Where:
    connections = [c for c in model.galvanic() if model.point_of.get(c.a) == point]
    return connections[0].where
