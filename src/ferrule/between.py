"""Find the wires that lie between a rail and some pins.

A point of the model says which pins are joined. It doesn't say which wire leads
where. Two wires can be on one point: the wire from L1 to the main switch,
and the wire from L1 to a fuse beside it. This module walks from pin to pin, so
it can tell the two apart.
"""

from __future__ import annotations

from collections.abc import Collection, Hashable, Set

from ferrule.parts import Through
from ferrule.resolve import Model

_Links = dict[Hashable, set[Hashable]]
"""The places that each place is linked to. A place is a pin, by its node, or a wire."""


def wires_between(
    model: Model, start: int, pins: Collection[int], opened: Set[frozenset[int]] = frozenset()
) -> set[int]:
    """Return the index of each wire that lies between the rail *start* and any of *pins*.

    A wire does when a way from *start* to one of the pins goes through it and
    passes no place twice. The way goes through each pole of a Through part,
    except the poles in *opened*, each written as its two pins. When a point
    joins pins by something that is no wire, and the model doesn't say what,
    every wire there can be on the way.
    """
    if not pins:
        return set()
    links = _links(model, start, pins, opened)
    end = "end"
    for pin in (start, *pins):
        _link(links, end, pin)
    return {at[1] for at in _block(links, start, end) if isinstance(at, tuple) and at[0] == "wire"}


def _links(model: Model, start: int, pins: Collection[int], opened: Set[frozenset[int]]) -> _Links:
    """Return the links between the pins and the wires of *model*."""
    links: _Links = {}
    for index, wire in enumerate(model.wires):
        # A wire is a place of its own between its two ends.
        _link(links, wire.connection.a, ("wire", index))
        _link(links, wire.connection.b, ("wire", index))
    col, point_of = model.collected, model.point_of
    # A device joins some of its own pins inside, and its pins to those of the host under it.
    ties = [(c.a, c.b) for c in model.connections if c.kind in ("mount", "jumper", "join")]
    for a, b in (*col.bars.items(), *model.joined.items(), *model.lead_of.items(), *ties):
        if a != b and point_of.get(a) == point_of.get(b):
            _link(links, a, b)
    # As in volts.py, no pole brings a circuit to a point that has a source of its own.
    sourced = {point.index for point in model.points if point.sources} - {point_of.get(start)}
    poles = [
        (x, y)
        for rec in model.project.devices
        for part in rec.parts.values()
        if isinstance(part, Through)
        for a, b in (*part.poles, *part.nc)
        for x, y in ((col.pin(rec, a.name), col.pin(rec, b.name)),)
        if x in point_of
        and y in point_of
        and frozenset((x, y)) not in opened
        and sourced.isdisjoint((point_of[x], point_of[y]))
    ]
    used = {start, *pins, *links, *(pin for pole in poles for pin in pole)}
    for point in model.points:
        nodes = [node for node in point.nodes if node in used]
        if nodes and not _linked(links, nodes[0]).issuperset(nodes):
            for node in nodes:
                _link(links, node, ("point", point.index))
    for x, y in poles:
        _link(links, x, y)
    return links


def _link(links: _Links, a: Hashable, b: Hashable) -> None:
    """Link the places *a* and *b* in *links*."""
    if a != b:
        links.setdefault(a, set()).add(b)
        links.setdefault(b, set()).add(a)


def _linked(links: _Links, start: Hashable) -> set[Hashable]:
    """Return *start* and each place that a way leads to from it."""
    seen, queue = {start}, [start]
    for at in queue:
        new = links.get(at, set()) - seen
        seen |= new
        queue += new
    return seen


def _block(links: _Links, start: Hashable, end: Hashable) -> set[Hashable]:
    """Return each place on a way from *start* to *end* that passes no place twice.

    *start* and *end* have a link of their own. It makes a ring with each such
    way, so the places are those in one block with that link. A block is a part
    of a graph that stays in one piece when you take any one place out. The walk
    goes depth first and takes the link first. `low` is the earliest place that
    the walk can get back to from a place without the link that led there.
    """
    order = {start: 0, end: 1}
    low = dict(order)
    parent = {end: start}
    stack = [(end, iter(links[end]))]
    while stack:
        at, others = stack[-1]
        for other in others:
            if other not in order:
                order[other] = low[other] = len(order)
                parent[other] = at
                stack.append((other, iter(links[other])))
                break
            if other != parent[at]:
                low[at] = min(low[at], order[other])
        else:
            stack.pop()
            if at != end:
                low[parent[at]] = min(low[parent[at]], low[at])
    found = {end}
    for at, up in parent.items():
        if up in found and low[at] < order[up]:
            found.add(at)
    return found
