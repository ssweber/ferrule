"""Collect the lines and the glyph cells of one page, and turn the lines into wire cells.

`ferrule.grid.compose` adds each line along a track with `Pen.along()`,
each line across the tracks with `Pen.across()` and each cell of a glyph
with `Pen.put()`. `Pen.finish()` then returns the cells of the page. The
text here calls the two kinds of line level and upright, as they stand on
a level page.

A line runs from the middle of one cell to the middle of another. It sets
a link on each step between two cells (`Cell.east`, `Cell.south`), and a
link that is set twice is set once. A cell that lines touch becomes one
token by one rule, which does not depend on the order of the calls:

- The open sides of the cell are the sides of the links that it owns and
  of the links that its W and N neighbors own toward it.
- A cell that a level line and an upright line both run through, from
  side to side, is a crossing: the level line crosses the upright line
  and does not join it.
- Any other cell is a wire, and its sides are one net. So a line that
  ends on another line joins it, and two lines that join never cross.

A line that ends on the cell of a glyph stops at the cell's edge and opens
that side of the cell. The composer puts every glyph with no side open, so
a glyph's side is open only where a line reaches it. An upright line may
end only on a name or an arrow, because a part and a screw have their pins
on the W side and the E side.

The composer counts its columns in whole numbers. `Pen.lane()` names a lane
beside one cell of a glyph, between two of those columns, for a line that
starts at a pin that the page already draws. No other line runs upright in
that lane, so the line can run past any row. A cell has one lane for the
lines that run down from it and one for the lines that run up. `finish()`
numbers every column and every lane from the left, and
`Finished.column()` returns the number of each.

`finish()` gives each link the point of the lines that set it. Which
wires of the build run along each link is for `ferrule.grid.stamp`.

Two things that need one cell are a collision: a line through the cell of
a glyph, two glyphs on one cell, and two lines of different points that
run along each other. `finish()` returns each one as a `Problem`. The
composer gives each group of lines columns of its own, so a collision is a
bug in the composer.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Literal

from ferrule.grid.cells import SIDES, Cell, Link, Problem

if TYPE_CHECKING:
    from ferrule.ids import NodeId

# The column where the rows end, until the composer knows its number (`Pen.end`).
END = 1_000_000
# A lane that `Pen.lane()` names: the column of its cell, -1 for the W side or 1 for the E side,
# and a number that orders the lanes of one side.
Lane = tuple[int, int, int]
# A column of the composer, or a lane beside one.
Column = int | Lane


def _key(column: Column) -> Lane:
    return (column, 0, 0) if isinstance(column, int) else column


def before(column: Column, other: Column) -> bool:
    """Say whether *column* stands left of *other*."""
    return _key(column) < _key(other)


Tap = tuple[int, "NodeId"]
"""A line that leaves the cell of a pin which another item draws: the `id()` of the item that the line runs to, and the pin."""


@dataclass(frozen=True)
class _Line:
    track: int
    column: Lane
    track2: int
    column2: Lane
    point: NodeId | None
    pins: frozenset[NodeId] = frozenset()
    tap: Tap | None = None

    @property
    def level(self) -> bool:
        """Whether the line runs along a track."""
        return self.track == self.track2


@dataclass(frozen=True)
class Finished:
    """The cells of a page by (track, column), the collisions, and the number of each column."""

    cells: dict[tuple[int, int], Cell]
    problems: tuple[Problem, ...]
    numbers: dict[Lane, int]

    def column(self, column: Column) -> int:
        """Return the number of *column* in the finished grid."""
        return self.numbers[_key(column)]


@dataclass
class Pen:
    """The lines and the glyph cells of one page, in no order that matters."""

    lines: list[_Line] = field(default_factory=list)
    glyphs: dict[tuple[int, int], Cell] = field(default_factory=dict)
    problems: list[Problem] = field(default_factory=list)
    end: int = END

    def key(self, column: Column) -> Lane:
        """Return *column* as a lane, with `end` in place of `END`."""
        at, side, order = _key(column)
        return (self.end if at == END else at), side, order

    def along(
        self,
        track: int,
        column: Column,
        column2: Column,
        point: NodeId | None,
        pins: frozenset[NodeId] = frozenset(),
        tap: Tap | None = None,
    ) -> None:
        """Add a line of *point* along *track*, between two columns.

        *pins* holds the pins that the line leaves, and *tap* names the
        tap that it is a part of (`astray`). No line is added when the
        two columns are one.
        """
        a, b = sorted((self.key(column), self.key(column2)))
        if a != b:
            self.lines.append(_Line(track, a, track, b, point, pins, tap))

    def across(
        self,
        column: Column,
        track: int,
        track2: int,
        point: NodeId | None,
        pins: frozenset[NodeId] = frozenset(),
        tap: Tap | None = None,
    ) -> None:
        """Add a line of *point* across the tracks in *column*, between two tracks, as `along()` does."""
        if track != track2:
            a, b = sorted((track, track2))
            lane = self.key(column)
            self.lines.append(_Line(a, lane, b, lane, point, pins, tap))

    def astray(self, done: Finished) -> set[Tap]:
        """Return each tap that runs through a glyph, or that meets a line which does not leave its pin.

        *done* is what `finish()` returned. A line that crosses the tap from
        side to side does not meet it. Lines that leave one pin may meet, but
        not in a cell with four open sides, which a reader can take for a
        crossing. So a tap can't end at a crossing either, because the
        crossing joins it to nothing.
        """

        def cells(line: _Line) -> list[tuple[int, int]]:
            columns = range(done.numbers[line.column], done.numbers[line.column2] + 1)
            return [(t, c) for t in range(line.track, line.track2 + 1) for c in columns]

        found: set[Tap] = set()
        # The lines at each cell of a tap, outside the glyphs.
        held: dict[tuple[int, int], list[_Line]] = {}
        for line in self.lines:
            for at in cells(line) if line.tap is not None else ():
                if done.cells[at].token in ("wire", "crossing"):
                    held[at] = []
                elif line.tap is not None and at not in (cells(line)[0], cells(line)[-1]):
                    found.add(line.tap)
        for line in self.lines if held else ():
            for at in held.keys() & cells(line):
                held[at].append(line)
        for at, lines in held.items():
            crossed = done.cells[at].token == "crossing"
            full = len(done.cells[at].sides) == 4 and not crossed
            for line in lines:
                met = (each for each in lines if each.level == line.level or not crossed)
                lost = full or (crossed and at in (cells(line)[0], cells(line)[-1]))
                if line.tap and (lost or any(line.tap[1] not in each.pins for each in met)):
                    found.add(line.tap)
        return found

    def put(self, track: int, column: int, cell: Cell) -> None:
        """Add the cell of a glyph."""
        if (track, column) in self.glyphs:
            self.problems.append(Problem("collision", track, column, "two glyphs on one cell"))
        self.glyphs[track, column] = cell

    def find(
        self, pin: NodeId, among: Callable[[tuple[int, int]], bool] = lambda at: True
    ) -> tuple[int, int, Literal["W", "E"]] | None:
        """Return the topmost cell that draws *pin*, and the side of the cell that the pin is on.

        The value is the cell's track, its column and "W" or "E". A screw
        is one net, and its side is "E". Only the cells that *among* accepts
        count. The value is None when no such cell draws the pin.
        """
        for (track, at), cell in sorted(self.glyphs.items()):
            if not among((track, at)):
                continue
            if cell.token == "part" and cell.e is not None and cell.e.pin == pin:
                return track, at, "E"
            if cell.token == "part" and cell.w is not None and cell.w.pin == pin:
                return track, at, "W"
            if cell.token == "screw" and cell.w is not None and cell.w.pin == pin:
                return track, at, "E"
        return None

    def tap(
        self,
        track: int,
        column: int,
        side: Literal["W", "E"],
        point: NodeId | None,
        up: bool = False,
    ) -> Lane:
        """Add a lane beside the glyph cell at (*track*, *column*), and return it.

        A short level line joins the lane to side *side* of the cell. The
        lane is for lines that run down from the cell, or up when *up* is
        True. The lane down from a cell stands further from its column
        than the lane down from each cell below it. The lane up from a
        cell stands further out than every lane of each cell above it. So
        two lines down never meet, and two lines up never meet. A line
        down can still turn on the short line of a cell that has a lane
        up, when it feeds a part on that cell's track. `finish()` reports
        that as a collision.
        """
        lane = self.lane(track, column, side, up)
        self.along(track, column, lane, point)
        return lane

    @staticmethod
    def lane(track: int, column: int, side: Literal["W", "E"], up: bool = False) -> Lane:
        """Return the lane that `tap()` adds, and add no line."""
        order = track + 1 if up else -track
        return (column, 1, order) if side == "E" else (column, -1, -order)

    def finish(self, columns: int) -> Finished:
        """Return the cells of the page, with at least *columns* columns.

        Each line sets a link on each step between two cells that it runs
        over (`Cell.east`, `Cell.south`). Setting a link twice is no
        change, so two lines over one step draw one link. A cell that a
        level line and an upright line both run through is a crossing.
        """
        problems = list(self.problems)
        keys = {(c, 0, 0) for c in range(columns)}
        keys |= {(c, 0, 0) for _, c in self.glyphs}
        for line in self.lines:
            keys |= {line.column, line.column2}
        whole = max((c for c, _, _ in keys), default=-1) + 1
        keys |= {(c, 0, 0) for c in range(whole)}
        numbers = {key: i for i, key in enumerate(sorted(keys))}
        glyphs = {(t, numbers[c, 0, 0]): cell for (t, c), cell in self.glyphs.items()}
        # The points of the lines each way through each cell outside a glyph: the first
        # point, and each cell where a line of another point runs the same way.
        first: dict[bool, dict[tuple[int, int], NodeId | None]] = {True: {}, False: {}}
        shared: dict[tuple[int, int, str], set[NodeId | None]] = {}
        # The points of the lines over each link E and each link S of a cell.
        links: dict[bool, dict[tuple[int, int], set[NodeId | None]]] = {True: {}, False: {}}
        # The cells that a level line runs through, and those that an upright line runs through.
        through: dict[bool, set[tuple[int, int]]] = {True: set(), False: set()}
        names = {at for at, cell in glyphs.items() if cell.token in ("name", "arrow")}
        for level, fixed, start, end, point in _merged(self.lines, numbers):
            way = "level" if level else "upright"
            over, across, firsts = links[level], through[level], first[level]
            for i in range(start, end + 1):
                at = (fixed, i) if level else (i, fixed)
                inside = start < i < end
                if at in glyphs:
                    if inside or not (level or at in names):
                        problems.append(Problem("collision", *at, "a line runs into a glyph"))
                        continue
                elif at in firsts:
                    if firsts[at] != point:
                        shared.setdefault((*at, way), {firsts[at]}).add(point)
                else:
                    firsts[at] = point
                if i < end:
                    over.setdefault(at, set()).add(point)
                if inside:
                    across.add(at)
        for (track, column, _), on in sorted(shared.items()):
            names_on = ", ".join(sorted(str(p) for p in on))
            problems.append(
                Problem("collision", track, column, f"lines of {names_on} share a cell")
            )
        # The open sides of each cell, as bits of `_ORDER`.
        found: dict[tuple[int, int], int] = {}
        for track, column in links[True]:
            found[track, column] = found.get((track, column), 0) | 2
            found[track, column + 1] = found.get((track, column + 1), 0) | 8
        for track, column in links[False]:
            found[track, column] = found.get((track, column), 0) | 4
            found[track + 1, column] = found.get((track + 1, column), 0) | 1
        crossings = through[True] & through[False]
        cells: dict[tuple[int, int], Cell] = dict(glyphs)
        # One `Link` for each point, which every link of the point shares.
        made: dict[NodeId | None, Link] = {}
        for at, bits in found.items():
            order = _ORDER[bits]
            east, south = links[True].get(at), links[False].get(at)
            owned = (
                _link(east, made) if east is not None else None,
                _link(south, made) if south is not None else None,
            )
            if at in glyphs:
                cells[at] = replace(glyphs[at], sides=order, east=owned[0], south=owned[1])
            else:
                token = "crossing" if at in crossings else "wire"
                cells[at] = Cell(token, order, east=owned[0], south=owned[1])
        return Finished(cells, tuple(problems), numbers)


# The open sides of a cell in the order of `SIDES`, by their bits: N 1, E 2, S 4 and W 8.
_ORDER = tuple("".join(side for i, side in enumerate(SIDES) if bits >> i & 1) for bits in range(16))


def _merged(
    lines: list[_Line], numbers: dict[Lane, int]
) -> list[tuple[bool, int, int, int, NodeId | None]]:
    """Return *lines* in finished columns, with the lines of one point that overlap as one.

    Each line is (level, its track or column, the column or track that it
    starts at, the one it ends at, its point). Two lines of one point on
    one track or column that share a step are one line from the start of
    the first to the end of the last. Every cell that either runs through
    the one runs through. Lines that only meet end to end stay apart, so
    the cell where they meet is no cell that a line runs through.
    """
    spans: dict[tuple[bool, int, NodeId | None], list[tuple[int, int]]] = {}
    for line in lines:
        if line.level:
            fixed, start, end = line.track, numbers[line.column], numbers[line.column2]
        else:
            fixed, start, end = numbers[line.column], line.track, line.track2
        spans.setdefault((line.level, fixed, line.point), []).append((start, end))
    out: list[tuple[bool, int, int, int, NodeId | None]] = []
    for (level, fixed, point), found in spans.items():
        found.sort()
        start, end = found[0]
        for a, b in found[1:]:
            if a < end:
                end = max(end, b)
                continue
            out.append((level, fixed, start, end, point))
            start, end = a, b
        out.append((level, fixed, start, end, point))
    return out


def _link(points: set[NodeId | None], made: dict[NodeId | None, Link]) -> Link:
    """Return a link, with no wires yet, from the points of the lines that set it.

    When lines of several points set the link, it takes the first of the
    points in sorted order. Outside a glyph, `Pen.finish()` reports such
    lines as a collision. *made* holds the link of each point so far.
    """
    if len(points) == 1:
        (point,) = points
    else:
        on = sorted(p for p in points if p is not None)
        point = on[0] if on else None
    link = made.get(point)
    if link is None:
        link = made[point] = Link(point)
    return link
