"""Hold the lines of one ladder sheet, with their hops and dots (`Board`).

The layout adds each line and each part's pin of a sheet to a board, once
it knows where they go. The board refuses a line or a pin that would draw a
short or a false join:

- a line that runs along a line of another point;
- a line that ends on a line of another point;
- a line that ends on, or runs across, a pin of another point.

A line or a pin on no point counts as a point of its own, different from
every other, except that one line on no point may end on another. A
refusal is a bug in ferrule, not a mistake in the drawing file, so the
board raises `Short`. The layout then sets the block aside and reports a
`block-not-drawn` finding (decisions #154).

The board then finds the junction dots and puts a hop where two lines
cross. `crossings()` decides which of the two lines hops, by one rule for
the rows of a sheet and for the jumpers of a figure (`ferrule.figures`):

- A "run" goes from one place to the next: the level line of a row, or a
  jumper. It hops over every line that it crosses.
- A "branch" is a line that other lines leave: a drop, the split or the
  join of an `Or`, a stub. It hops over a rail only.
- A "rail" never hops.

Of two lines of one kind, the one that is level at the crossing hops. The
board reads no part of the built project.
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal

Place = tuple[float, float]

# What a line is, for the rule that says which of two crossing lines hops.
Kind = Literal["run", "branch", "rail"]
_RANK: dict[Kind, int] = {"run": 0, "branch": 1, "rail": 2}


class Short(AssertionError):
    """Raised when the layout puts a line or a pin where it would join two points."""


@dataclass(frozen=True)
class Line:
    """A drawn line of one point, as level and upright stretches.

    `points` lists the corners from one end to the other. `wire` is the
    wire's id, or None for a rail, a drop or a join that belongs to its
    point only. `point` is the id of the line's point, or None for a line
    that reaches no point. `number` is True when the wire's number goes
    above the line. `kind` says which line hops where two lines cross
    (`crossings`).
    """

    points: tuple[Place, ...]
    wire: str | None
    point: str | None
    number: bool
    kind: Kind = "run"

    def stretches(self) -> list[tuple[Place, Place]]:
        """Return the straight stretches of the line, between each corner and the next."""
        return list(itertools.pairwise(self.points))

    def ends(self) -> tuple[Place, Place]:
        """Return the two ends of the line."""
        return self.points[0], self.points[-1]


def _apart(a: str | None, b: str | None) -> bool:
    """Say whether two lines or pins on the points *a* and *b* must not touch."""
    return a is None or b is None or a != b


@dataclass
class Board:
    """The lines and pins of one sheet, in the order that the layout adds them."""

    lines: list[Line]
    pins: dict[Place, str | None]

    def __init__(self) -> None:
        self.lines = []
        self.pins = {}

    def add(self, line: Line) -> None:
        """Add *line*, or raise `Short` if it would touch a line or a pin of another point."""
        for old in self.lines:
            if not _apart(old.point, line.point):
                continue
            for s in line.stretches():
                for t in old.stretches():
                    if _shared(s, t):
                        raise Short(f"{line.point} runs along {old.point} at {s}")
            # Lines on no point come from a drawing with an error finding. One may end on
            # another, because the drawing does not say whether they join.
            if line.point is None and old.point is None:
                continue
            for end in line.ends():
                if any(_on(end, t) for t in old.stretches()):
                    raise Short(f"{line.point} ends on {old.point} at {end}")
            for end in old.ends():
                if any(_on(end, s) for s in line.stretches()):
                    raise Short(f"{old.point} ends on {line.point} at {end}")
        for place, point in self.pins.items():
            self._clear(line, place, point)
        self.lines.append(line)

    def pin(self, place: Place, point: str | None) -> None:
        """Add a part's pin at *place* on *point*, or raise `Short` if a line of another point touches it."""
        if place in self.pins and _apart(self.pins[place], point):
            raise Short(f"a pin of {point} sits on a pin of {self.pins[place]} at {place}")
        for line in self.lines:
            self._clear(line, place, point)
        self.pins[place] = point

    def _clear(self, line: Line, place: Place, point: str | None) -> None:
        """Raise `Short` if *line* touches the pin at *place* and is on another point.

        A line on no point may end at a pin on no point, because the line is
        drawn from that pin.
        """
        if line.point is None and point is None and place in line.ends():
            return
        if _apart(line.point, point) and any(_on(place, s) for s in line.stretches()):
            raise Short(f"{line.point} touches a pin of {point} at {place}")

    def dots(self) -> list[tuple[str, float, float]]:
        """Return the point and place of each dot: where three or more stretches of one point meet.

        A stretch counts once where it ends and twice where it passes. A pin
        of a part counts as a stretch, so that a line that drops
        from a terminal meets the terminal at a dot. Where no stretch ends,
        two lines cross, and a hop goes there instead.
        """
        by_point: dict[str, list[tuple[Place, Place]]] = {}
        for line in self.lines:
            if line.point is not None:
                by_point.setdefault(line.point, []).extend(line.stretches())
        dots: list[tuple[str, float, float]] = []
        for point, stretches in by_point.items():
            seen: set[Place] = set()
            for ends in stretches:
                for p in ends:
                    if p in seen:
                        continue
                    seen.add(p)
                    degree = 1 if p in self.pins else 0
                    for a, b in stretches:
                        if p in (a, b):
                            degree += 1
                        elif _inside(p, a, b):
                            degree += 2
                    if degree >= 3:
                        dots.append((point, *p))
        return dots

    def hopped(self, r: float) -> list[Line]:
        """Return the lines with a hop of radius *r* at each place where `crossings()` says the line hops.

        A hop in a level stretch rises over the line that it crosses, and a
        hop in an upright stretch goes round it on the left.
        """
        hops = crossings(self.lines, r)
        out: list[Line] = []
        for line, places in zip(self.lines, hops, strict=True):
            points = [line.points[0]]
            for (x1, y1), (x2, y2) in line.stretches():
                level = y1 == y2
                on = [p for p in places if _inside(p, (x1, y1), (x2, y2))]
                way = 1 if (x2 > x1 if level else y2 > y1) else -1
                for x, y in sorted(on, key=lambda p: way * (p[0] if level else p[1])):
                    points += hop(x, y, way, r, level)
                points.append((x2, y2))
            out.append(Line(tuple(points), line.wire, line.point, line.number, line.kind))
        return out


def crossings(lines: Sequence[Line], r: float = 0.0) -> list[list[Place]]:
    """Return the places where each of *lines* hops over another, in the order of *lines*.

    Two lines cross where a level stretch of one and an upright stretch of
    the other pass through each other, whatever their points. Where one
    line ends on the other they join, and no line hops. A crossing nearer
    than *r* to an end of the stretch that would hop does not count,
    because a hop of radius *r* has no room there.

    This is the one rule for which line hops. A run hops over a branch and
    a rail, and a branch over a rail. Of two lines of one kind, the one
    that is level at the crossing hops. So a rail hops only where it runs
    level across another rail. The layout draws no rail that way, and it
    asserts that no rail hops.
    """
    found: list[list[Place]] = [[] for _ in lines]
    for i, one in enumerate(lines):
        for j in range(i):
            two = lines[j]
            for s in one.stretches():
                for t in two.stretches():
                    for level, k, upright, m in ((s, i, t, j), (t, j, s, i)):
                        place = _crossing(level, upright)
                        if place is None:
                            continue
                        # The level line hops, unless the upright line is of a lower kind.
                        low = _RANK[lines[m].kind] < _RANK[lines[k].kind]
                        hopper, stretch = (m, upright) if low else (k, level)
                        if _inside(place, *stretch, r) and place not in found[hopper]:
                            found[hopper].append(place)
    return found


def _crossing(level: tuple[Place, Place], upright: tuple[Place, Place]) -> Place | None:
    """Return where the level stretch and the upright stretch pass through each other, or None."""
    (x1, y), (x2, y2) = level
    (x, top), (x3, bottom) = upright
    if y != y2 or x1 == x2 or x != x3 or top == bottom:
        return None
    if min(x1, x2) < x < max(x1, x2) and min(top, bottom) < y < max(top, bottom):
        return (x, y)
    return None


def hop(x: float, y: float, way: int, r: float, level: bool = True) -> list[Place]:
    """Return the points of a hop of radius *r* over (*x*, *y*), on a line that runs *way*, 1 or -1.

    The line is level, or upright when *level* is False. *way* is 1 for a
    line that runs right or down.
    """
    steps = 6
    turns = [
        (math.cos(math.pi * k / steps), math.sin(math.pi * k / steps)) for k in range(steps + 1)
    ]
    if level:
        return [(x - way * r * c, y - r * s) for c, s in turns]
    return [(x - r * s, y - way * r * c) for c, s in turns]


def _inside(p: Place, a: Place, b: Place, r: float = 0.0) -> bool:
    """Say whether *p* is on the level or upright stretch from *a* to *b*, more than *r* from each end."""
    if a[0] == b[0] == p[0]:
        return min(a[1], b[1]) + r < p[1] < max(a[1], b[1]) - r
    if a[1] == b[1] == p[1]:
        return min(a[0], b[0]) + r < p[0] < max(a[0], b[0]) - r
    return False


def _on(p: Place, s: tuple[Place, Place]) -> bool:
    """Say whether *p* is on the stretch *s*, its ends included."""
    (a, b) = s
    return min(a[0], b[0]) <= p[0] <= max(a[0], b[0]) and min(a[1], b[1]) <= p[1] <= max(a[1], b[1])


def _shared(s: tuple[Place, Place], t: tuple[Place, Place]) -> bool:
    """Say whether the stretches *s* and *t* run along each other for some length."""
    (a, b), (c, d) = s, t
    if a[0] == b[0] == c[0] == d[0]:
        lo, hi = max(min(a[1], b[1]), min(c[1], d[1])), min(max(a[1], b[1]), max(c[1], d[1]))
        return lo < hi
    if a[1] == b[1] == c[1] == d[1]:
        lo, hi = max(min(a[0], b[0]), min(c[0], d[0])), min(max(a[0], b[0]), max(c[0], d[0]))
        return lo < hi
    return False
