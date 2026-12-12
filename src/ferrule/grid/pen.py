"""Collect the lines and the glyph cells of one page, and turn the lines into wire cells.

`ferrule.grid.compose` adds each level line with `Pen.level()`, each
upright line with `Pen.upright()` and each cell of a glyph with
`Pen.put()`. `Pen.finish()` then returns the cells of the page.

A line runs from the middle of one cell to the middle of another. It sets
a link on each step between two cells (`Cell.east`, `Cell.south`), and a
link that is set twice is set once. A cell that lines touch becomes one
token by one rule, which does not depend on the order of the calls:

- The open sides of the cell are the sides of the links that it owns and
  of the links that its W and N neighbours own toward it.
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

The composer counts its columns in whole numbers. `Pen.tap()` adds a lane
beside one cell of a glyph, between two of those columns, for a line that
starts at a pin that the page already draws. No other line runs upright in
that lane, so the line can run past any row. A cell has one lane for the
lines that run down from it and one for the lines that run up. `finish()`
numbers every column and every lane from the left, and
`Finished.column()` returns the number of each.

Each of `level()`, `upright()` and `tap()` returns the id of the line
that it adds. `Pen.stamp()` marks a line with a wire of the build that it
draws. `finish()` gives each link the point of the lines that set it and
the wires of every one of them.

Two things that need one cell are a collision: a line through the cell of
a glyph, two glyphs on one cell, and two lines of different points that
run along each other. `finish()` returns each one as a `Problem`. The
composer gives each group of lines columns of its own, so a collision is a
bug in the composer.
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass, field, replace
from typing import Literal

from ferrule.grid.cells import SIDES, Cell, Link, Problem, Side

# A lane that `Pen.tap()` made: the column of its cell, -1 for the W side or 1 for the E side,
# and a number that orders the lanes of one side.
Lane = tuple[int, int, int]
# A column of the composer, or a lane beside one.
Column = int | Lane

Course = tuple[tuple[int, Lane, int, Lane], ...]
"""Where some lines run: the track and the column of each end of each line, in sorted order."""


def _key(column: Column) -> Lane:
    return (column, 0, 0) if isinstance(column, int) else column


# The side that a level line, and an upright one, leaves the cell at each of its ends by.
_ENDS: dict[bool, tuple[Side, Side]] = {True: ("E", "W"), False: ("S", "N")}


@dataclass(frozen=True)
class _Line:
    track: int
    column: Lane
    track2: int
    column2: Lane
    point: str | None


@dataclass(frozen=True)
class Finished:
    """The cells of a page by (track, column), the collisions, the number of each column, and the run of each wire."""

    cells: dict[tuple[int, int], Cell]
    problems: tuple[Problem, ...]
    numbers: dict[Lane, int]
    runs: dict[str, int]

    def column(self, column: Column) -> int:
        """Return the number of *column* in the finished grid."""
        return self.numbers[_key(column)]


@dataclass
class Pen:
    """The lines and the glyph cells of one page, in no order that matters."""

    lines: list[_Line] = field(default_factory=list)
    glyphs: dict[tuple[int, int], Cell] = field(default_factory=dict)
    problems: list[Problem] = field(default_factory=list)
    # The wires of the build that each line draws, by the line's id.
    wires: dict[int, set[str]] = field(default_factory=dict)

    def level(self, track: int, column: Column, column2: Column, point: str | None) -> int | None:
        """Add a level line of *point* on *track*, between two columns, and return its id.

        The value is None when the two columns are one, and no line is added.
        """
        a, b = sorted((_key(column), _key(column2)))
        if a == b:
            return None
        self.lines.append(_Line(track, a, track, b, point))
        return len(self.lines) - 1

    def upright(self, column: Column, track: int, track2: int, point: str | None) -> int | None:
        """Add an upright line of *point* in *column*, between two tracks, and return its id.

        The value is None when the two tracks are one, and no line is added.
        """
        if track == track2:
            return None
        a, b = sorted((track, track2))
        self.lines.append(_Line(a, _key(column), b, _key(column), point))
        return len(self.lines) - 1

    def stamp(self, lines: Iterable[int], wire: str) -> None:
        """Mark each line of *lines* as a line that draws a piece of *wire*."""
        for line in lines:
            self.wires.setdefault(line, set()).add(wire)

    def unstamp(self, lines: Iterable[int], wire: str) -> None:
        """Take *wire* off each line of *lines*, when a shorter run of it is found."""
        for line in lines:
            self.wires.get(line, set()).discard(wire)

    def length(self, lines: Iterable[int]) -> int:
        """Return how far *lines* run, as tracks and columns crossed, each line counted once."""
        return sum(
            max(1, line.track2 - line.track + line.column2[0] - line.column[0])
            for line in (self.lines[index] for index in set(lines))
        )

    def course(self, lines: Iterable[int]) -> Course:
        """Return where *lines* run, as the sorted ends of each line, each line counted once.

        Two pens that draw the same lines in another order give the same
        course, and other ids.
        """
        found = (self.lines[index] for index in set(lines))
        return tuple(sorted((line.track, line.column, line.track2, line.column2) for line in found))

    def put(self, track: int, column: int, cell: Cell) -> None:
        """Add the cell of a glyph."""
        if (track, column) in self.glyphs:
            self.problems.append(Problem("collision", track, column, "two glyphs on one cell"))
        self.glyphs[track, column] = cell

    def find(
        self, pin: str, column: int | None = None
    ) -> tuple[int, int, Literal["W", "E"]] | None:
        """Return the topmost cell that draws *pin*, and the side of the cell that the pin is on.

        The value is the cell's track, its column and "W" or "E". A screw
        is one net, and its side is "E". With *column*, only the cells of
        that column count. The value is None when no cell draws the pin.
        """
        for (track, at), cell in sorted(self.glyphs.items()):
            if column is not None and at != column:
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
        point: str | None,
        up: bool = False,
    ) -> tuple[Lane, int | None]:
        """Add a lane beside the glyph cell at (*track*, *column*), and return it with the id of its short line.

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
        order = track + 1 if up else -track
        lane = (column, 1, order) if side == "E" else (column, -1, -order)
        return lane, self.level(track, column, lane, point)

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
        # The points of the lines each way through each cell outside a glyph.
        points: dict[tuple[int, int, str], set[str | None]] = {}
        # The points and the wires of the lines over each link, by (track, column, "E" or "S").
        links: dict[tuple[int, int, Side], tuple[set[str | None], set[str]]] = {}
        # The cells that a level line runs through, and those that an upright line runs through.
        through: dict[bool, set[tuple[int, int]]] = {True: set(), False: set()}
        for index, line in enumerate(self.lines):
            wires = self.wires.get(index, set())
            level = line.track == line.track2
            way = "level" if level else "upright"
            start = numbers[line.column]
            n = (numbers[line.column2] - start) if level else (line.track2 - line.track)
            for i in range(n + 1):
                at = (line.track, start + i) if level else (line.track + i, start)
                named = at in glyphs and glyphs[at].token in ("name", "arrow")
                if at in glyphs and (0 < i < n or not (level or named)):
                    problems.append(Problem("collision", *at, "a line runs into a glyph"))
                    continue
                if i < n:
                    on, drawn = links.setdefault((*at, "E" if level else "S"), (set(), set()))
                    on.add(line.point)
                    drawn |= wires
                if 0 < i < n:
                    through[level].add(at)
                if at not in glyphs:
                    points.setdefault((*at, way), set()).add(line.point)
        for (track, column, _), on in sorted(points.items()):
            if len(on) > 1:
                names = ", ".join(sorted(str(p) for p in on))
                problems.append(
                    Problem("collision", track, column, f"lines of {names} share a cell")
                )
        found: dict[tuple[int, int], set[Side]] = {}
        for (track, column, side), _ in links.items():
            far = (track, column + 1) if side == "E" else (track + 1, column)
            found.setdefault((track, column), set()).add(side)
            found.setdefault(far, set()).add("W" if side == "E" else "N")
        crossings = through[True] & through[False]
        cells: dict[tuple[int, int], Cell] = dict(glyphs)
        for at, sides in found.items():
            order = "".join(side for side in SIDES if side in sides)
            east, south = links.get((*at, "E")), links.get((*at, "S"))
            owned = (
                _link(*east) if east is not None else None,
                _link(*south) if south is not None else None,
            )
            if at in glyphs:
                cells[at] = replace(glyphs[at], sides=order, east=owned[0], south=owned[1])
            else:
                token = "crossing" if at in crossings else "wire"
                cells[at] = Cell(token, order, east=owned[0], south=owned[1])
        runs: dict[str, int] = {}
        for _, wires in links.values():
            for wire in wires:
                runs[wire] = runs.get(wire, 0) + 1
        return Finished(cells, tuple(problems), numbers, runs)


def _link(points: set[str | None], wires: set[str]) -> Link:
    """Return a link, from the points and the wires of the lines that set it.

    When lines of several points set the link, it takes the first of the
    points in sorted order. Outside a glyph, `Pen.finish()` reports such
    lines as a collision.
    """
    on = sorted(p for p in points if p is not None)
    return Link(on[0] if on else None, tuple(sorted(wires)))
