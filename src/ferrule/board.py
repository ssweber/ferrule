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

The board then finds the junction dots and puts a hop in each level line
where it crosses an upright line. It reads no part of the built project.
"""

from __future__ import annotations

import itertools
import math
from dataclasses import dataclass

Place = tuple[float, float]


class Short(AssertionError):
    """Raised when the layout puts a line or a pin where it would join two points."""


@dataclass(frozen=True)
class Line:
    """A drawn line of one point, as level and upright stretches.

    `points` lists the corners from one end to the other. `wire` is the
    wire's id, or None for a rail, a drop or a join that belongs to its
    point only. `point` is the id of the line's point, or None for a line
    that reaches no point. `number` is True when the wire's number goes
    above the line.
    """

    points: tuple[Place, ...]
    wire: str | None
    point: str | None
    number: bool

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
        """Return the lines with a hop of radius *r* in each level line where it crosses an upright line.

        Two lines cross where each passes through the other, whatever their
        points. Where one line ends on the other, they join, and the sheet
        has a dot there instead.
        """
        uprights = [
            (a[0], min(a[1], b[1]), max(a[1], b[1]))
            for line in self.lines
            for a, b in line.stretches()
            if a[0] == b[0] and a[1] != b[1]
        ]
        out: list[Line] = []
        for line in self.lines:
            points = [line.points[0]]
            for (x1, y1), (x2, y2) in line.stretches():
                if y1 == y2 and x1 != x2:
                    lo, hi = min(x1, x2), max(x1, x2)
                    found = {
                        x
                        for x, top, bottom in uprights
                        if lo + r < x < hi - r and top < y1 < bottom
                    }
                    way = 1 if x2 > x1 else -1
                    for x in sorted(found, reverse=way < 0):
                        points += hop(x, y1, way, r)
                points.append((x2, y2))
            out.append(Line(tuple(points), line.wire, line.point, line.number))
        return out


def hop(x: float, y: float, way: int, r: float) -> list[Place]:
    """Return the points of a hop of radius *r* over *x*, on a line at *y* that runs *way*, 1 or -1."""
    steps = 6
    return [
        (x - way * r * math.cos(math.pi * k / steps), y - r * math.sin(math.pi * k / steps))
        for k in range(steps + 1)
    ]


def _inside(p: Place, a: Place, b: Place) -> bool:
    """Say whether *p* is on the level or upright stretch from *a* to *b*, short of its ends."""
    if a[0] == b[0] == p[0]:
        return min(a[1], b[1]) < p[1] < max(a[1], b[1])
    if a[1] == b[1] == p[1]:
        return min(a[0], b[0]) < p[0] < max(a[0], b[0])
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
