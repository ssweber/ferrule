"""Checks on how points are named: rails, numbers in the rows, and the lock."""

from __future__ import annotations

from collections.abc import Sequence
from pathlib import Path

from ferrule.checks._common import connection_at, delete_entry, shorted
from ferrule.checks.lock import lock_miss
from ferrule.findings import Finding, Where, finding, site
from ferrule.model import Model, ModelPoint
from ferrule.numbering import Claim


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


def lock_contradicts(model: Model) -> list[Finding]:
    """Report each number that a person set in the lock for a wire that a rail names."""
    return [
        finding(
            "lock-contradicts",
            site(
                model.lock.where("numbers", x.number),
                f"{x.ends[0]} is on the rail {x.point.name}",
                str(x.ends[0]),
            ),
            hint=delete_entry(model, "numbers", x.number),
        )
        for x in model.claims
        if x.rank == 1 and x.point.origin == "rail"
    ]


def lock_renumbered(model: Model) -> list[Finding]:
    """Report each wire whose number in the lock is not its number in this build.

    This compares the lock with the result, and never asks how the build
    picked the number. Two ends or more of one entry that are on one point are
    a wire that stayed (`ferrule.numbering`). Its markers are wrong when the
    point has another number. The one exception is a number that a person
    wrote for one of these ends, because they know that the marker changes.

    A number that a person wrote for one end is reported too when the point
    has another one. If a rail names the point, `lock_contradicts()` does that.

    Each build reports these wires until `ferrule lock`. Then `[numbers]` fits
    the drawing. An entry with one end
    stays there when a row names the wire, and so does its finding.
    """
    found = []
    for x in model.claims:
        now = model.lock.numbers.get(x.point.name or "", ())
        wanted = len(now) == 1 and now[0] in x.ends
        overruled = x.rank == 1 and x.point.origin != "rail"
        if x.point.name != x.number and (overruled or x.rank == 2 and not wanted):
            found.append(_renumbered(model, x))
    return found


def _renumbered(model: Model, x: Claim) -> Finding:
    """Return the finding for the wire of *x*, with what gave it another number."""
    point, number, name = x.point, x.number, x.point.name
    assert name is not None and point.first_wire is not None, point.id
    listed = _and([str(end) for end in x.ends])
    # The build can still change a number that it picked, until `ferrule lock`. The user reads
    # this in the output of `ferrule lock` too, so it is no order to run the command.
    then = "once `ferrule lock` has run"
    markers = f"change the markers at {listed} from {number} to {name} {then}"
    # An entry with one end stands before every other one, so it sets the number of its wire.
    keep = (
        f'write "{number}" = ["{x.ends[0]}"] under [numbers], in place of any other entry of '
        f"{number} there"
    )
    kept = next((p for p in model.points if p.name == number and p.locked), None)
    where = connection_at(model.wires[point.first_wire].connection)
    if point.origin == "inline":
        where = point.numbers[0].where
        problem = (
            f"The row numbers the point {name}, and the lock numbers it {number}. "
            f"{number} stays {'unused' if kept is None else f'at {kept.locked[0]}'}."
        )
        # The entry stays when a person wrote it with one end.
        by_hand = number in model.unmatched
        rest = delete_entry(model, "numbers", number) if by_hand else markers
        hint = f"to keep {number}, remove {name} from the row; to keep {name}, {rest}"
    elif kept is not None:
        problem = (
            f"The drawing splits the wire {number}. The part at {kept.locked[0]} keeps {number}, "
            f"and the part at {listed} is {name}."
        )
        hint = (
            f"{markers}. Or, to have {number} at these ends, {keep}. The part at "
            f"{kept.locked[0]} then gets another number, and its markers change too"
        )
    elif point.origin == "rail":
        problem = f"The lock has {number} on the wire at {listed}, and that wire is on {name}."
        hint = markers
    elif x.rank == 1 or not {*x.ends}.isdisjoint(model.lock.numbers.get(name, ())):
        problem = (
            f"The lock has two numbers for the wire at {listed}, {number} and {name}. The wire is "
            f"{name}."
        )
        hint = (
            f"if the markers there say {number}, change them to {name} {then}. Or, to have "
            f"{number} on the wire, {keep}"
        )
    else:
        problem = (
            f"The lock has the wires {number} and {name}, and the drawing joins them. The number "
            f"of the wire is {name}."
        )
        hint = f"{markers}. Or, to have {number} on the whole wire, {keep}"
    return finding(
        "lock-renumbered",
        where,
        site(model.lock.where("numbers", number), token=number),
        problem=problem,
        hint=hint,
        level="warning",
    )


def _and(items: Sequence[str]) -> str:
    """Return *items* as a list in a sentence: "A", "A and B", "A, B and C"."""
    return " and ".join([", ".join(items[:-1]), items[-1]] if len(items) > 1 else items)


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
            if point.origin == "lock":
                file = Path(point.where.file).name
                fix = delete_entry(model, "numbers", name)
                hint = (
                    f"the number of this point is in {file}: {fix}. "
                    "The next build then gives the point its own number"
                )
                if keeper.origin == "inline":
                    hint += ". Or write another number in the row"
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
    """Report each number that a person set in the lock for an end with no wire.

    An entry with more ends is one that `ferrule lock` completed. When none of them
    is left, a person deleted the wire, and its entry moves to `[removed]`.
    """
    found = []
    on_wire = {x.number for x in model.claims if x.rank == 1}
    for number in model.unmatched:
        if number in on_wire:
            continue
        (end,) = model.lock.numbers[number]
        what, fix = lock_miss(model, end)
        where = model.lock.where("numbers", number)
        found.append(
            finding(
                "lock-stale",
                site(where, f"{what}, so {number} stays unused", str(end)),
                hint=f"{fix}, or {delete_entry(model, 'numbers', number)}",
                level="warning",
            )
        )
    return found


def _at(model: Model) -> Where:
    return Where(model.project.file or "", 0)
