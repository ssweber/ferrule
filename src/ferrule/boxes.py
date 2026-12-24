"""Read a wire header as series-parallel boxes, before anything has a place.

`header(items, rails)` returns the items of a wire header as one `Box`.
Each item is a box with a port on each side of each of its lines. The
items of a header or of an `And` stand side by side. The branches of an
`Or` are stacked, between the place where each line splits and the place
where it joins. A rail or a point that the header names starts its lines,
so its box has no port on the left. A window gets no box of its own,
because the lines pass through it. The box after it lists it (`Box.before`).

A box says how many lines it runs on, whether a line can enter it, and
which built point each of its ports is on. Every point comes from the built
project, the point of each `Or` join included (`BuiltBranches.points`). This
module compares no points and knows no sizes. `ferrule.grid.compose`
gives each box a rectangle of cells.
"""

from __future__ import annotations

from collections.abc import Mapping, Sequence
from dataclasses import dataclass, replace
from typing import TYPE_CHECKING, Literal, assert_never

from ferrule.built import (
    BuiltBankRef,
    BuiltBranches,
    BuiltGround,
    BuiltItem,
    BuiltLines,
    BuiltPartRef,
    BuiltPointRef,
    BuiltRailRef,
    BuiltWindow,
)

if TYPE_CHECKING:
    from ferrule.ids import NodeId


@dataclass(frozen=True)
class Box:
    """One item of a wire header, with a port on each side of each of its lines.

    `kind` is one of these:

    - "part": a part, a terminal or a core. `item` is its `BuiltPartRef`, or the
      `BuiltBankRef` of a bank.
    - "group": the terminals or cores that the header names in
      parentheses, one on each line. `boxes` holds a "part" box for each.
    - "name": a rail or a point that the header names. Its lines start at
      the name, so it has no port on the left.
    - "series": the items of a header or of an `And`, side by side, in
      `boxes`. `item` is None for a header.
    - "parallel": the branches of an `Or`, in `boxes`, in the order that
      the row writes them.

    `lines` is the number of lines that the box runs on. A name of several
    points is as wide as its points. A series or a parallel is as wide as
    its widest box.

    `ins` holds the built point of the port where each line enters a part
    or a group, and None where the build left that pin on no point. It is
    empty on the other kinds. A name has no such port, and a line that
    enters a series or a parallel enters the boxes inside it.

    `outs` holds the built point of the port where each line leaves. On a
    part it is the point of the line's last pin. On a name it is the
    name's point. On a parallel it is the point of the line's join, as the
    build states it. It is empty on a series, whose lines leave from its
    last boxes.

    `before` holds the windows of sensors that the lines pass through on
    their way into the box, in order. `after` holds those that they pass
    after the last box of a series.
    """

    kind: Literal["part", "group", "name", "series", "parallel"]
    item: BuiltItem | None
    lines: int
    boxes: tuple[Box, ...] = ()
    ins: tuple[NodeId | None, ...] = ()
    outs: tuple[NodeId | None, ...] = ()
    before: tuple[BuiltWindow, ...] = ()
    after: tuple[BuiltWindow, ...] = ()

    @property
    def fed(self) -> bool:
        """Whether a line from the left can enter the box.

        No line enters a name. A series is entered through its first box.
        A parallel is entered when any of its branches is.
        """
        match self.kind:
            case "name":
                return False
            case "series":
                return not self.boxes or self.boxes[0].fed
            case "parallel":
                return not self.boxes or any(b.fed for b in self.boxes)
            case "part" | "group":
                return True
        assert_never(self.kind)

    @property
    def stack(self) -> tuple[int, ...]:
        """The branches of a parallel from the top down, as indexes into `boxes`.

        The branches that a line enters come first, in the order that the
        row writes them. A branch that starts at a name goes below them.
        """
        return tuple(sorted(range(len(self.boxes)), key=lambda k: not self.boxes[k].fed))


def header(items: Sequence[BuiltItem], rails: Mapping[str, NodeId]) -> Box:
    """Return the items of a wire header as one series box.

    *rails* maps the name of each rail to the id of its point.
    """
    return _series(None, items, rails)


def box(item: BuiltItem, rails: Mapping[str, NodeId]) -> Box:
    """Return *item* of a wire header, or of a `power()`, a `load()` or a `feed()`, as a box."""
    match item:
        case BuiltPartRef() | BuiltBankRef() | BuiltGround():
            n = max(len(item.pins), 1)
            lines = [item.pins[i] if i < len(item.pins) else () for i in range(n)]
            return Box(
                "part",
                item,
                n,
                ins=tuple(pins[0].point if pins else None for pins in lines),
                outs=tuple(pins[-1].point if pins else None for pins in lines),
            )
        case BuiltLines():
            places = tuple(box(place, rails) for place in item.places)
            return Box(
                "group",
                item,
                max(len(places), 1),
                places,
                tuple(p.ins[0] for p in places),
                tuple(p.outs[0] for p in places),
            )
        case BuiltRailRef():
            return Box("name", item, 1, outs=(rails.get(item.name),))
        case BuiltPointRef():
            points: tuple[NodeId | None, ...] = item.points or (None,)
            return Box("name", item, len(points), outs=points)
        case BuiltWindow():
            return _series(None, (item,), rails)
        case BuiltBranches(kind="and"):
            return _series(item, item.items, rails)
        case BuiltBranches():
            branches = tuple(box(each, rails) for each in item.items)
            n = max((b.lines for b in branches), default=1)
            joins = tuple(item.points[i] if i < len(item.points) else None for i in range(n))
            return Box("parallel", item, n, branches, outs=joins)
    assert_never(item)


def _series(item: BuiltItem | None, items: Sequence[BuiltItem], rails: Mapping[str, NodeId]) -> Box:
    boxes: list[Box] = []
    windows: tuple[BuiltWindow, ...] = ()
    for each in items:
        if isinstance(each, BuiltWindow):
            windows += (each,)
        else:
            boxes.append(replace(box(each, rails), before=windows))
            windows = ()
    lines = max((b.lines for b in boxes), default=1)
    return Box("series", item, lines, tuple(boxes), after=windows)
