"""Group the nodes that connections join, and name a group.

`groups()` takes a list of links and returns a function that maps a node to
the first node of its group. A step that joins more nodes later uses a
`UnionFind`. `point_at()` returns what
names a group: a rail, a supply output, an `as` name or a pin.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Mapping, Sequence
from typing import TYPE_CHECKING

from ferrule.collected import Node

if TYPE_CHECKING:
    from ferrule.collected import Collected, Connection
    from ferrule.project import Point


class UnionFind:
    """Groups of nodes. The first node of a group, by number, stands for the group.

    A new `UnionFind` joins the two ends of each connection in *connections*.
    *joined* maps each Source pin that a device joins inside to the first pin of its
    group (`Model.joined`), and those pins are together from the start too.
    The argument has no default, so no grouping can leave out the joined
    screws of a supply by mistake.
    """

    def __init__(self, joined: Mapping[int, int], connections: Iterable[Connection] = ()) -> None:
        # A node that nothing joins yet is not in the dict.
        self.parent: dict[int, int] = {}
        for pin, first in joined.items():
            self.union(pin, first)
        for c in connections:
            self.union(c.a, c.b)

    def copy(self) -> UnionFind:
        new = UnionFind({})
        new.parent = self.parent.copy()
        return new

    def find(self, node: int) -> int:
        """Return the node that stands for the group of *node*."""
        parent = self.parent
        while (above := parent.get(node, node)) != node:
            parent[node] = parent.get(above, above)
            node = parent[node]
        return node

    def union(self, a: int, b: int) -> None:
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)


def groups(links: Iterable[tuple[int, int]]) -> Callable[[int], int]:
    """Return a function that maps a node to the first node of the group that *links* join."""
    uf = UnionFind({})
    for a, b in links:
        uf.union(a, b)
    return uf.find


def point_at(
    col: Collected, uf: UnionFind, nodes: Sequence[int], pins: Sequence[int] | None = None
) -> Node | Point:
    """Return what names the point of *nodes* in *uf*, or the first of *pins* when nothing does.

    That is a rail, else a supply output, else a point that `as` named.
    *pins* are *nodes* when you give none.
    """
    roots = {uf.find(n) for n in nodes}
    named = [n for n in col.nodes if n.kind in ("rail", "supply") and uf.find(n.index) in roots]
    if named:
        return min(named, key=lambda n: (n.kind != "rail", n.key))
    points = [p for p, node in col.bound if p.name and uf.find(node) in roots]
    if points:
        return min(points, key=lambda p: p.name or "")
    return min((col.nodes[n] for n in pins or nodes), key=lambda n: n.key)


def name_at(at: Node | Point) -> str:
    """Return how findings write *at*, a node or a point with a name."""
    return at.shown if isinstance(at, Node) else at.name or ""
