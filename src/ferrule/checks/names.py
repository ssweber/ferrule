"""Checks on how points are named: rails, numbers in the rows, and the lock."""

from __future__ import annotations

from ferrule.checks._common import finding
from ferrule.findings import Finding, Where
from ferrule.resolve import Model, ModelPoint


def two_names(model: Model) -> list[Finding]:
    """Report each point that two rails, two supply names, two numbers or two lock entries name."""
    found = []
    nodes = model.collected.nodes
    for point in model.points:
        if point.origin == "rail":
            if len(point.sources) > 1:
                continue  # two-sources reports the short.
            rails = sorted((nodes[n] for n in point.rails), key=lambda n: (n.kind != "rail", n.key))
            first = rails[0]
            for other in rails[1:]:
                if other.text != first.text:
                    found.append(
                        finding(
                            "two-numbers",
                            other.where or _at(model),
                            f"This names the point {other.text}, and the point is already "
                            f"{first.text} ({first.where}).",
                            f"Give the point one name: write {first.text} at both places.",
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
                            f"The number {label.text} is written on a point that is already "
                            f"numbered {first.text} ({first.where}).",
                            f"Keep one number for the point: write {first.text} at both places, "
                            "or remove one.",
                        )
                    )
        elif point.origin == "lock":
            key, number = point.hits[0]
            for other, other_number in point.hits[1:]:
                if other_number != number:
                    found.append(
                        finding(
                            "two-numbers",
                            model.lock.where(other),
                            f"The lock gives {other} the number {other_number}, and {other} is "
                            f"on the same point as {key}, which the lock numbers {number}.",
                            f'Keep one entry for the point: delete "{other}" or "{key}".',
                        )
                    )
    return found


def number_on_rail(model: Model) -> list[Finding]:
    """Report each number written on a point that a rail names."""
    return [
        finding(
            "number-on-rail",
            label.where,
            f"The number {label.text} is written on a point of the rail {point.name}, and "
            "every wire on a rail's point carries the rail's name.",
            f"Remove the number {label.text}.",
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
            model.lock.where(key),
            f"The lock gives {key} the number {number}, and {key} is on the rail {point.name}.",
            f'Delete the entry "{key}" from the lock.',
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
                    f"This row numbers the point {first.text}, and the lock numbers it {number} "
                    f"({model.lock.where(key)}). The point is {first.text}, and {number} stays "
                    "unused.",
                    f"To keep {number}, remove {first.text} from the row. To free {number}, "
                    f'delete the entry "{key}" from the lock.',
                    level="warning",
                )
            )
    return found


def name_two_points(model: Model) -> list[Finding]:
    """Report each name that two points carry: a number, a rail's name or a supply's name.

    A rail or supply output keeps its name, and the finding goes to the
    number written on the other point. Between two numbers, the first point
    keeps it.
    """
    found = []
    named: dict[str, list[ModelPoint]] = {}
    for point in model.points:
        if point.name is not None and point.where is not None:
            named.setdefault(point.name, []).append(point)
    for name, points in named.items():
        rails = [p for p in points if p.origin == "rail"]
        keeper = (rails or points)[0]
        for point in points:
            if point is keeper:
                continue
            assert point.where is not None
            if point.origin == "rail":
                message = f"The name {name} is already on another point ({keeper.where})."
                fix = "Give each rail and supply output its own name. If the two are one point, join them."
            elif keeper.origin == "rail":
                message = (
                    f"The number {name} is the name of a rail or supply output on another "
                    f"point ({keeper.where}), so it names two points."
                )
                fix = "Give this point a number that no rail or supply output uses as its name."
            else:
                message = (
                    f"The number {name} is already on another point ({keeper.where}), "
                    "so it names two points."
                )
                fix = "Give each point its own number. If the two are one point, join them."
            found.append(finding("number-two-points", point.where, message, fix))
    return found


def number_no_wire(model: Model) -> list[Finding]:
    """Report each number written on a point that has no wire."""
    return [
        finding(
            "number-no-wire",
            point.where,
            f"The number {point.name} names a point that has no wire, such as the point "
            "that mounting an overload on its contactor makes.",
            "Remove the number.",
            level="warning",
        )
        for point in model.points
        if point.origin == "inline" and not point.wired and point.where is not None
    ]


def lock_stale(model: Model) -> list[Finding]:
    """Report each lock entry keyed by a pin that no device declares."""
    found = []
    for key, node in model.lock_nodes.items():
        if node is not None:
            continue
        tag, _, name = key.rpartition(":")
        declared = any(d.tag == tag for d in model.project.devices)
        what = f"{tag} has no pin {name}" if declared else f"no device {tag} is declared"
        number = model.lock.numbers[key]
        found.append(
            finding(
                "lock-stale",
                model.lock.where(key),
                f"The lock numbers {key}, and {what}. The number {number} stays unused.",
                f'Correct the pin, or delete the entry "{key}" to free the number.',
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
            project.declared_at or _at(model),
            f'numbering="{project.numbering}" is not built yet, so the build gives no point a '
            "new number.",
            'Use numbering="sequential" for now.',
        )
    ]


def _at(model: Model) -> Where:
    return Where(model.project.file or "", 0)
