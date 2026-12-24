"""The checks on how the `Or` of a wire header is written: one point twice, or a branch that is always closed."""

from __future__ import annotations

from collections.abc import Iterator

from ferrule.declare import Rail
from ferrule.findings import Finding, finding, site
from ferrule.grammar import And, Or
from ferrule.parts import Terminal
from ferrule.project import Element, Endpoint, Lines, Point, PowerBlock, Windows, WireBlock
from ferrule.resolve import Model


def _ors(model: Model) -> Iterator[Or]:
    """Yield each `Or` of each wire header, also one inside another `Or` or an `And`."""

    def group(item: object) -> Iterator[Or]:
        if isinstance(item, And):
            for inner in item.items:
                yield from group(inner)
        elif isinstance(item, Or):
            yield item
            for branch in item.branches:
                yield from group(branch)

    def block(item: PowerBlock | WireBlock | Endpoint) -> Iterator[Or]:
        if isinstance(item, Endpoint):
            return
        if isinstance(item, WireBlock):
            for head in item.header:
                yield from group(head)
        for inner in item.body:
            yield from block(inner)

    for sheet in model.project.sheets:
        for power in sheet.body:
            yield from block(power)


def branch_twice(model: Model) -> list[Finding]:
    """Warn about each `Or` that lists the same rail or named point as two of its branches.

    `Or(T1, T1)` is allowed, and the sheet draws both branches. The second
    adds no path, so it is often a slip. A part listed twice is a
    `contact-twice` error instead.
    """
    found: list[Finding] = []
    for group in _ors(model):
        seen: list[Rail | Point] = []
        for branch in group.branches:
            if not isinstance(branch, Rail | Point):
                continue
            if any(branch is other for other in seen):
                name = branch.name or "an unnamed point"
                found.append(
                    finding(
                        "branch-twice",
                        site(group.where, f"{name} is two branches of this Or"),
                        hint=f"if you meant another branch, write it in place of one {name}. "
                        "The second copy adds no path",
                        level="warning",
                    )
                )
            else:
                seen.append(branch)
    return found


def _closed(item: object) -> bool:
    """Say whether *item* is made only of terminals and cable cores, so that it never opens."""
    match item:
        case Element():
            return item.part is not None and isinstance(item.device.parts.get(item.part), Terminal)
        case Lines():
            return all(_closed(place) for place in item.places)
        case And():
            return bool(item.items) and all(_closed(inner) for inner in item.items)
        case Or():
            return bool(item.branches) and all(_closed(branch) for branch in item.branches)
    return False


def _text(item: Element | Lines | Windows | Rail | Point | Or | And) -> str:
    """Return *item* as the row wrote it."""
    match item:
        case Element():
            return item.text
        case Lines():
            return "(" + ", ".join(place.text for place in item.places) + ")"
        case Windows():
            return repr(item)
        case Rail() | Point():
            return item.name or "an unnamed point"
        case Or():
            return "Or(" + ", ".join(_text(inner) for inner in item.branches) + ")"
        case And():
            return "And(" + ", ".join(_text(inner) for inner in item.items) + ")"


def or_always_closed(model: Model) -> list[Finding]:
    """Warn about each `Or` whose every branch is only terminals or cable cores.

    No branch has a contact, so the `Or` never opens, as in
    `Or(TB[1, 2, 3], TB[4, 5, 6])`. The build joins the branches and the
    sheet draws the `Or` as written. A branch of terminals beside a branch
    with a part is the error `bypassed` instead, and a
    branch from a rail or a named point brings in another point, so an
    `Or` with either gets no warning. An `Or` inside another one that
    gets the warning is part of that warning.
    """
    found: list[Finding] = []
    inner: set[int] = set()
    for group in _ors(model):
        if id(group) in inner or not _closed(group):
            continue
        inner |= {id(other) for branch in group.branches for other in _nested(branch)}
        names = list(dict.fromkeys(_text(branch) for branch in group.branches))
        listed = names[0] if len(names) == 1 else ", ".join(names[:-1]) + " and " + names[-1]
        verb = "is" if len(names) == 1 else "are"
        found.append(
            finding(
                "or-always-closed",
                site(group.where, f"{listed} {verb} always closed, so this Or never opens"),
                hint="a branch of terminals or cores has no contact to open it. Put a contact "
                "in each branch, or write the terminals once, before or after the Or",
                level="warning",
            )
        )
    return found


def _nested(item: object) -> Iterator[Or]:
    """Yield each `Or` inside *item*, at any depth."""
    if isinstance(item, Or):
        yield item
        for branch in item.branches:
            yield from _nested(branch)
    elif isinstance(item, And):
        for inner in item.items:
            yield from _nested(inner)
