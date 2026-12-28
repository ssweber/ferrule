"""Say which connections bond a supply or another earth rail to earth.

A bond joins no points. The supply stays on a point of its own, so a bond
brings no source to the place that it starts from.
"""

from __future__ import annotations

from ferrule.collected import Collected, Connection, Node
from ferrule.connect import groups


def is_bond(collected: Collected, c: Connection) -> bool:
    """Say whether *c* bonds a supply or another earth rail to earth.

    That is a connection between the earth rail and a Source pin of a type
    that says `groundable = True`, as in `PWS1.pin("-", PE)`. A second minus
    screw that a `Joins` puts on the Source pin counts as that pin. It is
    also the wire of a `feed(PE)` whose other end is on a line that may be
    grounded, or on another earth rail (`_grounds`). Anything else that a
    connection joins to the earth rail is on its point.
    """
    if c.ground is not None:
        return c.order in _grounds(collected)
    outputs = _groundable_pins(collected)
    return (c.a in collected.earth and c.b in outputs) or (
        c.b in collected.earth and c.a in outputs
    )


def _groundable_pins(collected: Collected) -> frozenset[int]:
    """Return the Source pins that a panel may ground, and each pin that a `Joins` puts on one."""
    if collected.groundable is None:
        joined = groups([(c.a, c.b) for c in collected.connections if c.kind == "join"])
        outputs = {
            joined(node.index)
            for node in collected.nodes
            if node.kind == "pin" and node.source and groundable(node)
        }
        collected.groundable = frozenset(
            node.index for node in collected.nodes if joined(node.index) in outputs
        )
    return collected.groundable


def _grounds(collected: Collected) -> frozenset[int]:
    """Return the order of each `feed(PE)` connection that is a bond.

    The other end of such a wire is on a source that may be grounded
    (`groundable`) or on another earth rail, maybe through terminals, cores
    and earth pins. A `feed(PE)` from any other source is no bond, so the
    source and the rail are one point, and a check reports the short. A
    `feed(PE)` from a terminal that no supply reaches puts the terminal on
    the point of the rail.
    """
    if collected.grounds is None:
        nodes = collected.nodes
        ends = [c for c in collected.connections if c.ground is not None]
        place = groups(
            [
                (c.a, c.b)
                for c in collected.connections
                if c.ground is None and not is_bond(collected, c)
            ]
        )
        on: dict[int, list[Node]] = {}
        for node in nodes:
            if node.source:
                on.setdefault(place(node.index), []).append(node)
        collected.grounds = frozenset(
            c.order
            for c in ends
            if (sources := on.get(place(c.a)))
            and all(groundable(n) or n.index in collected.earth - {c.b} for n in sources)
        )
    return collected.grounds


def groundable(source: Node) -> bool:
    """Say whether a panel may ground *source*: a neutral, or an output of a type that says so.

    A neutral is also the 0 V of a DC supply.
    """
    if source.rail is not None:
        return source.rail.neutral
    return source.device is not None and source.device.groundable
