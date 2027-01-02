"""Name each point of a model, from its rails, its rows and the lock.

The names come in this order:

1. A point with a rail or a supply output has that name. Else it has the first
   number that its rows write.
2. The build goes through the lines of the lock, in the order of the file. When
   both ends of a line are on one point with no name, the point takes the number
   of the line. That wire is still in the panel, with its marker. So when an edit
   joins two wires, the number that comes first in the file stays. When an edit
   splits a wire, the part with its first line keeps the number.
3. The build goes through the lines once more. One end on a point is enough now. So
   a wire keeps its number when one of its devices is replaced.
4. Every other point with a wire gets the next number, in source order. When the caller
   says where the pages print the numbers, the point gets a number that names its place
   (`ferrule.wirestarts`).

Two points never get one number from the lock. The name of a rail, in the drawing
or in the lock, goes to no other point. This module reports nothing.
`checks.lock.lock_renumbered()` compares the lines of the lock with the result.
"""

from __future__ import annotations

from collections import Counter
from collections.abc import Callable, Container, Mapping, Sequence
from itertools import count
from typing import TYPE_CHECKING, TypeAlias

from ferrule.ids import NodeId
from ferrule.lock import counted
from ferrule.terminals import bank_terminals

if TYPE_CHECKING:
    from ferrule.model import Model, ModelPoint

Starts: TypeAlias = Mapping[NodeId, Callable[[int], str]]
"""How to number the wires of a point, by the id of the point: the number from a count."""


def name_points(
    model: Model, entries: Sequence[tuple[str, tuple[str, ...]]], starts: Starts | None = None
) -> None:
    """Name each point of *model*, and set `highest_used` of *model*.

    *entries* has each number of the lock with ends of its wires (`lock.locked_wires`). A
    number that the build derives does not count for `highest_used` until the lock can hold it.

    With *starts*, a new number is the first one that its entry makes from 1, 2, 3 and so on,
    and that neither the drawing nor the lock has. The points are numbered in the order of
    *starts*. Then each point without an entry gets the lowest plain number that neither has.
    """
    nodes = model.collected.nodes
    for point in model.points:
        rails = [nodes[n] for n in point.rails]
        if rails:
            first = min(rails, key=lambda n: (n.kind != "rail", n.key))
            point.name, point.origin, point.where = first.text, "rail", first.where
        elif point.numbers:
            label = point.numbers[0]
            point.name, point.origin, point.where = label.text, "inline", label.where
    # The page prints the name of a rail and of a supply output on its wires, as it prints a
    # number. The lock has a line from the rail with the name of the rail as its number.
    names = {node.text for node in nodes if node.kind in ("rail", "supply")}
    names |= {number for number, ends in entries if number in ends}
    taken = names | {point.name for point in model.points if point.name is not None}
    at = _points_at(model)
    for least in (2, 1):
        for number, ends in entries:
            on = Counter(at[end].index for end in ends if end in at)
            found = (model.points[i] for i, n in on.items() if n >= min(least, len(ends)))
            point = next((p for p in found if p.name is None), None)
            if point is not None and number not in taken:
                point.name, point.origin = number, "lock"
                taken.add(number)
    # A number is never used again, and a gap is never filled. Otherwise one number could
    # stand on the markers of two wires in the history of one panel. The lock has the highest
    # number that was in use, because a row or a line may not have it any more.
    old = () if model.lock.old is None else model.lock.old.removed
    used = {label.text for label in model.collected.labels}.union(old, (n for n, _ in entries))
    highest = max(map(counted, used - names), default=0)
    model.highest_used = highest = max(model.lock.highest_used, highest)
    new = [point for point in model.points if point.wired and point.name is None]
    retired = set(model.lock.retired or ())
    if starts is not None:
        used |= taken | retired
        order = {point: n for n, point in enumerate(starts)}
        for point in sorted(new, key=lambda point: order.get(point.id, len(order))):
            point.name = first_unused(starts.get(point.id, str), used)
            point.origin = "derived"
            used.add(point.name)
        return
    for point in new:
        highest += 1
        while str(highest) in names | retired:
            highest += 1
        point.name, point.origin = str(highest), "derived"


def first_unused(write: Callable[[int], str], used: Container[str | None]) -> str:
    """Return the first number that *write* makes from 1, 2, 3 and so on, and that is not in *used*."""
    return next(text for n in count(1) if (text := write(n)) not in used)


def _points_at(model: Model) -> dict[str, ModelPoint]:
    """Return the point of each end that a line of the lock can name, by the text of the end.

    Two ends on different points can print alike. Such a text names no point.
    """
    found: dict[str, set[int]] = {}
    banks = bank_terminals(model)
    for node, index in model.point_of.items():
        if model.points[index].wired:
            for text in (str(model.id(node)), *banks.get(node, ())):
                found.setdefault(text, set()).add(index)
    return {text: model.points[min(on)] for text, on in found.items() if len(on) == 1}
