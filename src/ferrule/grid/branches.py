"""Say where rows and the branches of an `Or` start on a jumper bar, and put each terminal in its place.

Each row, and each branch of an `Or`, leaves the rail at a dot and passes
its own terminal. So a line splits before the terminals of a jumper bar,
and no terminal looks as if another one feeds it. A line that comes out of
a part or of another `Or` splits in the same way. The build says which
terminal each branch uses (`starts`).

`branched()` moves the terminals of a header to fit that rule:

- A terminal before an `Or` moves into the first branch that uses it, when
  another branch uses another terminal of its bar. In
  `wire(TB.A, Or(LS1, And(TB.A, LS2)))`, LS1 uses TB:1 and LS2 uses TB:2.
  The page then draws the header as if the row were
  `wire(Or(And(TB[1], LS1), And(TB[2], LS2)))`.
- When every branch uses one terminal, it stands before the split.
- When only some branches use a terminal, it stands in the first of them,
  and the others split off after it.
- A branch can bring a wire into one terminal and go on from another. When
  a second branch goes on from the terminal that the wire comes into, the
  second branch draws the wire. The first branch starts at the terminal
  that it goes on from.

The rows of a body follow the same rule as the branches of an `Or`.
`opened()` moves a terminal at the end of a header into the first item of
the body that uses it, when another item uses another terminal of its bar.
The page then draws `with wire(TB.A):` over the rows of LS1 and
`wire(TB.A, LS2)` as if each of the two rows stood by itself. The branches
of an `Or` that starts a row count as items of the body here.

This module reads the boxes of a header (`ferrule.boxes`) and the wires of
the build. It knows no column and no track. `ferrule.grid.compose` draws
the rows and the boxes that it returns.

A terminal never moves past the window of a sensor (`Box.before`), which
would then stand on its other side. When the lines after a loop start at
several terminals of a bar, the check of the page reports the ones that the
loop misses (`ferrule.grid.nets`, "misplaced").
"""

from __future__ import annotations

from collections.abc import Callable, Collection, Iterable, Mapping, Sequence
from dataclasses import replace
from typing import TYPE_CHECKING

from ferrule.boxes import Box, box, header
from ferrule.built import (
    BuiltBankRef,
    BuiltBranches,
    BuiltEnd,
    BuiltItem,
    BuiltPartRef,
    BuiltPinAt,
    BuiltPower,
    BuiltRef,
    BuiltRow,
    cutting,
    part_refs,
)
from ferrule.grid.joined import branch_line

if TYPE_CHECKING:
    from ferrule.grid.claims import Claims
    from ferrule.grid.screws import Body, Screws
    from ferrule.ids import NodeId

Fars = Callable[[BuiltPinAt], Collection["NodeId"]]
"""A function that returns the other end of each wire into a pin."""


def starts(found: Box, line: int, screws: Screws, fars: Fars) -> set[NodeId | None]:
    """Return the terminal of a jumper bar that line *line* of each branch of *found* uses.

    That is the terminal that the branch names first, or else the terminal
    that the wire into its first part starts at. When the build has a wire
    into the named terminal from another one of its bar, the branch uses
    that other one. None stands for a branch that uses no terminal of a
    bar. A box that is no `Or` has one branch.
    """
    return set().union(*(_start(pin, screws, fars) for pin in _firsts(found, line)))


def _firsts(found: Box, line: int) -> list[BuiltPinAt | None]:
    """Return the pin that line *line* enters each branch of *found* at.

    None stands for an empty branch. A branch that starts at a name has no
    line from the left, so it counts for nothing.
    """
    if not found.fed or line >= found.lines:
        return []
    match found.kind:
        case "series":
            return _firsts(found.boxes[0], line) if found.boxes else [None]
        case "parallel":
            return [
                pin
                for k, each in enumerate(found.boxes)
                for pin in _firsts(each, branch_line(found, k, line))
            ]
        case "group":
            return _firsts(found.boxes[line], 0) if line < len(found.boxes) else []
    pin = _pin(found, line)
    return [] if pin is None else [pin]


def _start(pin: BuiltPinAt | None, screws: Screws, fars: Fars) -> set[NodeId | None]:
    """Return the terminal of a jumper bar that the line into *pin* uses (`starts`)."""
    if pin is None:
        return {None}
    banked: set[NodeId | None] = {far for far in fars(pin) if far in screws.bank_of}
    if pin.pin in screws.bank_of:
        same: set[NodeId | None] = {
            far for far in banked if far and screws.one(far) == screws.one(pin.pin)
        }
        return same or {pin.pin}
    return banked or {None}


def branched(found: Box, screws: Screws, fars: Fars, table: Claims) -> Box:
    """Return *found* with each terminal of a jumper bar where the line that uses it passes it."""
    boxes = tuple(branched(each, screws, fars, table) for each in found.boxes)
    found = replace(found, boxes=boxes)
    if found.kind == "parallel":
        return _lifted(found, screws, fars, table)
    if found.kind != "series":
        return found
    out: list[Box] = []
    for each in reversed(found.boxes):
        after = out[0] if out else None
        k = _taker(each, after, screws, fars) if after is not None else None
        # A terminal stays on its side of the window of a sensor.
        if after is None or k is None or each.before or after.before:
            out.insert(0, each)
        else:
            # The branch can be an `Or` too, which splits before the terminal as well.
            inner = branched(_before(each, after.boxes[k]), screws, fars, table)
            out[0] = _with(after, k, inner)
    return replace(found, boxes=tuple(out))


def opened(
    item: Body,
    screws: Screws,
    fars: Fars,
    table: Claims,
    rails: Mapping[str, NodeId],
    points: Collection[NodeId | None] = (),
) -> Body:
    """Return *item* with each terminal at the end of a header in the item of the body that uses it.

    A header with an `as` name keeps its terminal, because the row goes on
    from there to the name. *rails* maps the name of each rail to the id of
    its point, and *points* holds the points of the line into *item*. A
    build with an error can lack that line, and the terminal is on another
    point then. It stays, because the rows of the body start at its symbol.

    A terminal also stays when a wire of the build joins it to
    another one of its bar that a row of the body goes to (`_ties`). The
    line from the header to that row draws the wire.
    """
    if isinstance(item, BuiltEnd):
        return item
    if isinstance(item, BuiltRow):
        item = replace(item, items=tuple(_handed(each, table) for each in item.items))
    if isinstance(item, BuiltRow) and not item.points:
        while item.items:
            place = box(item.items[-1], rails)
            k = _user(place, item.body, screws, fars, table, rails)
            named = [pin.pin for pin in _pins_into(part_refs(item.items[-1]))]
            into = _outs(item.items[:-1], rails) if len(item.items) > 1 else points
            if k is None or not set(place.ins) <= set(into):
                break
            if _ties(named, item.body, screws.tied):
                break
            led = _led(item.items[-1], item.body[k])
            body = (*item.body[:k], led, *item.body[k + 1 :])
            item = replace(item, items=item.items[:-1], body=body)
    if isinstance(item, BuiltPower):
        points = [point for source in item.sources for point in _outs([source], rails)]
    elif item.items:
        points = _outs(item.items, rails)
    body = tuple(opened(each, screws, fars, table, rails, points) for each in item.body)
    return replace(item, body=body)


def _handed(item: BuiltItem, table: Claims) -> BuiltItem:
    """Return *item* with each terminal that two branches of an `Or` share in one of them.

    One branch brings the terminal its wire and goes on from another
    terminal. The table gives it no symbol (`ferrule.grid.claims`), so the
    branch starts at that other terminal. The branch that goes on from the
    shared terminal takes the wire.
    """
    if not isinstance(item, BuiltBranches):
        return item
    items = [_handed(each, table) for each in item.items]
    boxes = [box(each, {}) for each in items]
    for k in range(len(items)) if item.kind == "or" else ():
        pin = _pin(_head(boxes[k]), 0)
        if pin is None or pin.wire is None or _draws(boxes[k], table):
            continue
        if not isinstance(items[k], BuiltBranches):
            continue
        for j, other in enumerate(boxes):
            if _pin(_head(other), 0) == replace(pin, wire=None) and _draws(other, table):
                items[j], items[k] = _entered_at(items[j], pin), _entered_at(items[k], None)
                break
    # The composer tells the parts of a row apart by their `id()`, so what stays keeps its object.
    return item if tuple(items) == item.items else replace(item, items=tuple(items))


def _entered_at(branch: BuiltItem, pin: BuiltPinAt | None) -> BuiltItem:
    """Return *branch* with *pin* at its first part, or without that part when *pin* is None."""
    if isinstance(branch, BuiltBranches):
        first = () if pin is None else (_entered_at(branch.items[0], pin),)
        return replace(branch, items=(*first, *branch.items[1:]))
    assert isinstance(branch, BuiltPartRef | BuiltBankRef) and pin is not None
    return replace(branch, pins=((pin, *branch.pins[0][1:]),))


def _outs(items: Sequence[BuiltItem], rails: Mapping[str, NodeId]) -> tuple[NodeId | None, ...]:
    """Return the points of the lines that leave the last of *items*."""
    found = header(items, rails)
    while found.kind == "series" and found.boxes:
        found = found.boxes[-1]
    return found.outs


def _ties(
    pins: Collection[NodeId], body: Sequence[Body], tied: Collection[frozenset[NodeId]]
) -> bool:
    """Say whether a wire of *tied* joins one of *pins* to a pin that a row of *body* goes to."""
    into = [pin.pin for pin in _pins_into(_entered(body))]
    return any(frozenset((a, b)) in tied for a in pins for b in into)


def _entered(body: Sequence[Body]) -> list[BuiltRef]:
    """Return each part that the line into *body* enters. A block starts at its own source."""
    refs: list[BuiltRef] = []
    for item in body:
        if isinstance(item, BuiltEnd):
            refs += part_refs(item.item)
        elif isinstance(item, BuiltRow):
            refs += _entered_box(header(item.items, {}))
    return refs


def _entered_box(found: Box) -> list[BuiltRef]:
    """Return each part that a line from the left enters *found* at."""
    if found.kind == "part":
        assert isinstance(found.item, BuiltPartRef | BuiltBankRef)
        return [found.item]
    first = found.boxes[:1] if found.kind == "series" else found.boxes
    return [ref for each in first for ref in _entered_box(each)]


def _pins_into(refs: Iterable[BuiltRef]) -> tuple[BuiltPinAt, ...]:
    """Return the pin that each line enters each of *refs* at."""
    return tuple(line[0] for ref in refs for line in ref.pins if line)


def _led(place: BuiltItem, item: Body) -> BuiltRow:
    """Return *item*, a row or an end, as a row with *place* first in its header."""
    if isinstance(item, BuiltRow):
        return replace(item, items=(place, *item.items))
    return BuiltRow((place,), (item,), (), (), None, item.file, item.line)


def _user(
    place: Box,
    body: tuple[Body, ...],
    screws: Screws,
    fars: Fars,
    table: Claims,
    rails: Mapping[str, NodeId],
) -> int | None:
    """Return the item of *body* that takes the terminals of *place*, which ends the header above it, or None."""

    def firsts(item: Body, line: int) -> list[BuiltPinAt | None]:
        """Return the pins that line *line* enters *item* at. A block starts at its own source."""
        match item:
            case BuiltPower():
                return []
            case BuiltEnd():
                return _firsts(box(item.item, rails), line)
            case BuiltRow() if not cutting(item.items):
                return [pin for each in item.body for pin in firsts(each, line)]
            case BuiltRow():
                found = branched(header(item.items, rails), screws, fars, table)
                return _firsts(found, line)

    order = [k for k, item in enumerate(body) if not isinstance(item, BuiltPower)]
    return _first_user(place, order, lambda k, line: firsts(body[k], line), screws, fars)


def _with(found: Box, k: int, branch: Box) -> Box:
    """Return the `Or` *found* with *branch* in the place of its branch *k*."""
    return replace(found, boxes=(*found.boxes[:k], branch, *found.boxes[k + 1 :]))


def _before(place: Box, branch: Box) -> Box:
    """Return *branch* with *place* before its first box."""
    inside = branch.boxes if branch.kind == "series" else (branch,)
    return Box("series", None, max(place.lines, branch.lines), (place, *inside))


def _taker(place: Box, after: Box, screws: Screws, fars: Fars) -> int | None:
    """Return the branch of *after* that takes the terminals of *place*, which stands before it, or None."""
    if after.kind != "parallel" or place.lines != after.lines:
        return None
    fed = [k for k in after.stack if after.boxes[k].fed]

    def firsts(k: int, line: int) -> list[BuiltPinAt | None]:
        return _firsts(after.boxes[k], branch_line(after, k, line))

    return _first_user(place, fed, firsts, screws, fars)


def _first_user(
    place: Box,
    order: list[int],
    firsts: Callable[[int, int], list[BuiltPinAt | None]],
    screws: Screws,
    fars: Fars,
) -> int | None:
    """Return the first of the rows or branches *order* that uses the terminals of *place*, or None.

    *firsts* returns the pins that a line of a row or a branch enters. A
    branch uses the bar of *place* when its wire starts at a terminal of
    the bar, or when it has no terminal of its own. When none of them uses
    the very terminal of *place*, the first that uses its bar takes it,
    because the line passes it on the way. The value is None when they all
    use one terminal of the bar, when none uses the bar, and when *place*
    is no terminal of a bar.
    """

    def used(pin: BuiltPinAt | None, place: NodeId) -> set[NodeId]:
        """Return the terminals of the bar of *place* that the line into *pin* uses."""
        bar = screws.one(place)
        own = {place if each is None else each for each in _start(pin, screws, fars)}
        on = {each for each in own if screws.one(each) == bar}
        if on or pin is None:
            return on
        # The wire into a terminal of another bar can start on this one.
        return {far for far in fars(pin) if screws.one(far) == bar}

    if place.kind not in ("part", "group") or (place.kind == "group" and not place.boxes):
        # The build reports a header with an empty group, as in `wire(())`.
        return None
    takers: list[int] = []
    for i in range(place.lines):
        at = place.boxes[i] if place.kind == "group" else place
        pin = _pin(at, 0 if place.kind == "group" else i)
        if pin is None or pin.pin not in screws.bank_of:
            return None
        uses = {k: [used(each, pin.pin) for each in firsts(k, i)] for k in order}
        every = [on for each in uses.values() for on in each]
        users = [k for k, each in uses.items() if any(each)]
        if not users or (all(every) and len(set().union(*every)) < 2):
            return None
        takers.append(next((k for k in users if any(pin.pin in on for on in uses[k])), users[0]))
    return min(takers, key=order.index) if takers else None


def _lifted(found: Box, screws: Screws, fars: Fars, table: Claims) -> Box:
    """Return the `Or` *found* with each terminal that a branch names where its first user passes it.

    LS1 of `Or(LS1, And(TB[1], LS2))` can use TB:1 too. The two branches
    then split after the terminal. When every branch uses the terminal, it
    stands before the `Or`. When only some do, it stands in the first of
    those. A branch that is only the terminal keeps it.

    Several branches can start at one terminal. Only the one that draws it
    in *table* gives it up, or the first when another item draws it.
    """
    if found.lines != 1:
        return found
    used = {k: starts(found.boxes[k], 0, screws, fars) for k in found.stack if found.boxes[k].fed}
    whole = set().union(*used.values())
    # The branch that gives up each terminal that a branch starts at. The branches that draw their
    # terminal come first.
    givers: dict[NodeId, int] = {}
    for k in sorted(used, key=lambda k: not _draws(found.boxes[k], table)):
        if (pin := _pin(_head(found.boxes[k]), 0)) is not None:
            givers.setdefault(pin.pin, k)
    for k in used:
        branch = found.boxes[k]
        place = _head(branch)
        pin = _pin(place, 0)
        if pin is None or givers[pin.pin] != k:
            continue
        # A window before the terminal is around the line of this branch alone.
        if place is branch or len(branch.boxes) < 2 or used[k] != {pin.pin} or place.before:
            continue
        rest = replace(branch, boxes=branch.boxes[1:])
        if whole == {pin.pin}:
            return Box("series", None, 1, (place, _with(found, k, rest)))
        for upper in used:
            if upper == k:
                break
            above = found.boxes[upper]
            inside = above.boxes if above.kind == "series" else (above,)
            n = next((n for n, each in enumerate(inside) if not _banked(each, screws)), None)
            # A branch that names the terminal draws it, and needs no second symbol for it.
            named = {at.pin for each in inside[:n] if (at := _pin(each, 0)) is not None}
            if pin.pin in named:
                break
            # A terminal behind another one gets its line from that one. So a terminal that a wire
            # from off the bar comes into stays at the start of its branch.
            fed = pin.wire is None or named.intersection(fars(pin))
            if n is not None and starts(inside[n], 0, screws, fars) == {pin.pin} and (fed or not n):
                found = _with(found, k, rest)
                taken = Box("series", None, 1, (*inside[:n], place, *inside[n:]))
                found = _with(found, upper, taken)
                break
    return found


def _head(branch: Box) -> Box:
    """Return the box that *branch* starts with."""
    return branch.boxes[0] if branch.kind == "series" and branch.boxes else branch


def _draws(branch: Box, table: Claims) -> bool:
    """Say whether *branch* starts at a terminal that it draws in *table*."""
    ref = _head(branch).item
    claim = table.at(ref, 0) if isinstance(ref, BuiltPartRef | BuiltBankRef) else None
    return claim is not None and claim.draws


def _banked(found: Box, screws: Screws) -> bool:
    """Say whether *found* is a terminal of a jumper bar."""
    pin = _pin(found, 0) if found.kind == "part" else None
    return pin is not None and pin.pin in screws.bank_of


def _pin(found: Box, line: int) -> BuiltPinAt | None:
    """Return the pin that line *line* enters the part *found* at, or None."""
    ref = found.item
    if not isinstance(ref, BuiltPartRef | BuiltBankRef) or line >= len(ref.pins):
        return None
    return ref.pins[line][0] if ref.pins[line] else None
