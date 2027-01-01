"""Checks on how points are named: rails and numbers in the rows."""

from __future__ import annotations

from ferrule.checks._common import shorted
from ferrule.findings import Finding, Where, finding, site
from ferrule.model import Model, ModelPoint


def two_names(model: Model) -> list[Finding]:
    """Report each point that two rails, two supply names or two numbers in the rows name."""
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


def _at(model: Model) -> Where:
    return Where(model.project.file or "", 0)
