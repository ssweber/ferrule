"""Checks on how points are named: rails, numbers in the rows, and the lock."""

from __future__ import annotations

from ferrule.checks._common import shorted
from ferrule.findings import Finding, Where, finding, site
from ferrule.ids import PinId
from ferrule.lock import lock_path, unlock_command
from ferrule.resolve import Model, ModelPoint, lock_miss


def two_names(model: Model) -> list[Finding]:
    """Report each point that two rails, two supply names, two numbers or two lock entries name."""
    found = []
    nodes = model.collected.nodes
    for point in model.points:
        if point.origin == "rail":
            if shorted(model, point):
                continue  # two-sources reports the short.
            rails = sorted((nodes[n] for n in point.rails), key=lambda n: (n.kind != "rail", n.key))
            first = rails[0]
            for other in rails[1:]:
                if other.text != first.text:
                    found.append(
                        finding(
                            "two-numbers",
                            other.where or _at(model),
                            first.where or _at(model),
                            problem=f"One point has two names, {other.text} and {first.text}.",
                            hint=f"give the point one name: write {first.text} at both places",
                        )
                    )
        elif point.origin == "inline":
            first = point.numbers[0]
            reported: set[str] = set()
            for label in point.numbers[1:]:
                if label.text != first.text and label.text not in reported:
                    reported.add(label.text)
                    found.append(
                        finding(
                            "two-numbers",
                            label.where,
                            first.where,
                            problem=f"One point is numbered {label.text} and {first.text}.",
                            hint=f"keep one number: write {first.text} at both places, or "
                            "remove one",
                        )
                    )
        elif point.origin == "lock":
            key, number = point.hits[0]
            for other, other_number in point.hits[1:]:
                if other_number != number:
                    found.append(
                        finding(
                            "two-numbers",
                            site(model.lock.where(other), token=str(other)),
                            site(model.lock.where(key), token=str(key)),
                            problem=f"The lock numbers one point {other_number} and {number}.",
                            hint=f"keep one entry for the point: {_delete(model, other)}, or "
                            f"{_delete(model, key)}",
                        )
                    )
    return found


def number_on_rail(model: Model) -> list[Finding]:
    """Report each number written on a point that a rail names."""
    return [
        finding(
            "number-on-rail",
            site(
                label.where,
                f"{label.text} on a point of the rail {point.name}",
                f'"{label.text}"',
            ),
            hint=f"remove the number {label.text}; every wire on the point carries {point.name}",
            level="warning",
        )
        for point in model.points
        if point.origin == "rail"
        for label in point.numbers
    ]


def lock_contradicts(model: Model) -> list[Finding]:
    """Report each lock entry that numbers a pin on a rail's point."""
    return [
        finding(
            "lock-contradicts",
            site(model.lock.where(key), f"{key} is on the rail {point.name}", str(key)),
            hint=_delete(model, key),
        )
        for point in model.points
        if point.origin == "rail"
        for key, number in point.hits
    ]


def lock_renumbered(model: Model) -> list[Finding]:
    """Report each lock entry on a point that a number in its rows already names."""
    found = []
    for point in model.points:
        if point.origin != "inline":
            continue
        first = point.numbers[0]
        for key, number in point.hits:
            if number == first.text:
                continue
            # The number in the row names the point. The lock's number stays reserved.
            found.append(
                finding(
                    "lock-renumbered",
                    first.where,
                    site(model.lock.where(key), token=str(key)),
                    problem=f"The row numbers the point {first.text}, and the lock numbers it "
                    f"{number}. {number} stays unused.",
                    hint=f"to keep {number}, remove {first.text} from the row; to keep {first.text}, "
                    f"{_delete(model, key)}",
                    level="warning",
                )
            )
    return found


def name_two_points(model: Model) -> list[Finding]:
    """Report each name that two points carry: a number, a rail's name or a supply's name.

    A rail or supply output keeps its name, and the finding goes to the
    number written on the other point. Between two numbers, the first point
    keeps it. Two points at the ends of rows that the build left out have a
    `rows-joined` or `contact-twice` finding, which covers them.
    """
    met = [{model.point_of[n] for n in meet.ends if n in model.point_of} for meet in model.meets]
    found = []
    named: dict[str, list[ModelPoint]] = {}
    for point in model.points:
        if point.name is not None and point.where is not None:
            named.setdefault(point.name, []).append(point)
    for name, points in named.items():
        rails = [p for p in points if p.origin == "rail"]
        keeper = (rails or points)[0]
        for point in points:
            if point is keeper or any({point.index, keeper.index} <= ends for ends in met):
                continue
            assert point.where is not None and keeper.where is not None
            if point.origin == "rail":
                problem = f"The name {name} is on two points."
                hint = "give each rail and supply output its own name, or join the two points"
            elif keeper.origin == "rail":
                problem = f"The number {name} is also the name of a rail or supply output."
                hint = "give this point a number that no rail or supply output uses"
            else:
                problem = f"The number {name} is on two points."
                hint = "give each point its own number, or join the two points"
            found.append(
                finding("number-two-points", point.where, keeper.where, problem=problem, hint=hint)
            )
    return found


def number_no_wire(model: Model) -> list[Finding]:
    """Report each number written on a point that has no wire.

    A point whose wires the build left out has another finding.
    """
    return [
        finding(
            "number-no-wire",
            site(point.where, f"{point.name} names a point that has no wire"),
            hint="remove the number",
            level="warning",
        )
        for point in model.points
        if point.origin == "inline"
        and not point.wired
        and point.where is not None
        and not model.unresolved.intersection(point.nodes)
    ]


def lock_stale(model: Model) -> list[Finding]:
    """Report each lock entry whose key is not a pin as the wire list prints it."""
    found = []
    for key, node in model.lock_nodes.items():
        if node is not None:
            continue
        what, fix = lock_miss(model.project, key)
        number = model.lock.numbers[key]
        found.append(
            finding(
                "lock-stale",
                site(model.lock.where(key), f"{what}, so {number} stays unused", str(key)),
                hint=f"{fix}, or {_delete(model, key)}",
                level="warning",
            )
        )
    return found


def numbering(model: Model) -> list[Finding]:
    """Report a numbering format that the build does not derive numbers for yet."""
    project = model.project
    if project.numbering == "sequential":
        return []
    return [
        finding(
            "numbering",
            site(
                project.declared_at or _at(model),
                "not built yet, so no point gets a new number",
                "numbering=",
            ),
            hint='use numbering="sequential" for now',
        )
    ]


def _delete(model: Model, key: PinId) -> str:
    """Return how to delete the number at *key* from the lock, as a hint says it.

    The hint gives the command where it can. A number that a person deletes
    by hand can be used again, because only the command records it. The
    command reads the lock beside the drawing, so it is no help when a
    script gave the build another lock.
    """
    file, path = model.project.file or "", model.lock.path
    command = unlock_command(file, "numbers", str(key))
    if command is None or path is None or path.resolve() != lock_path(file):
        return f'delete the entry "{key}"'
    return f"delete the entry with {command}"


def _at(model: Model) -> Where:
    return Where(model.project.file or "", 0)
