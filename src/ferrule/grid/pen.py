"""Collect the lines and the glyph cells of one page, and turn the lines into wire cells.

`ferrule.grid.compose` adds each level line with `Pen.level()`, each
upright line with `Pen.upright()` and each cell of a glyph with
`Pen.put()`. `Pen.finish()` then returns the cells of the page.

A line runs from the middle of one cell to the middle of another. A cell
that lines touch becomes one token by one rule, which does not depend on
the order of the calls:

- The open sides of the cell are the sides that a line leaves it on.
- A cell with all four sides open is a hop: the level line crosses the
  upright line and does not join it.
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

Two things that need one cell are a collision: a line through the cell of
a glyph, two glyphs on one cell, and two lines of different points that
run along each other. `finish()` returns each one as a `Problem`. The
composer gives each group of lines columns of its own, so a collision is a
bug in the composer.
"""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Literal

from ferrule.grid.cells import Cell, Problem

# A lane that `Pen.tap()` made: the column of its cell, -1 for the W side or 1 for the E side,
# and a number that orders the lanes of one side.
Lane = tuple[int, int, int]
# A column of the composer, or a lane beside one.
Column = int | Lane


def _key(column: Column) -> Lane:
    return (column, 0, 0) if isinstance(column, int) else column


@dataclass(frozen=True)
class _Line:
    track: int
    column: Lane
    track2: int
    column2: Lane
    point: str | None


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

    def level(self, track: int, column: Column, column2: Column, point: str | None) -> None:
        """Add a level line of *point* on *track*, between two columns."""
        a, b = sorted((_key(column), _key(column2)))
        if a != b:
            self.lines.append(_Line(track, a, track, b, point))

    def upright(self, column: Column, track: int, track2: int, point: str | None) -> None:
        """Add an upright line of *point* in *column*, between two tracks."""
        if track != track2:
            a, b = sorted((track, track2))
            self.lines.append(_Line(a, _key(column), b, _key(column), point))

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
        order = track + 1 if up else -track
        lane = (column, 1, order) if side == "E" else (column, -1, -order)
        self.level(track, column, lane, point)
        return lane

    def finish(self, columns: int) -> Finished:
        """Return the cells of the page, with at least *columns* columns."""
        problems = list(self.problems)
        keys = {(c, 0, 0) for c in range(columns)}
        keys |= {(c, 0, 0) for _, c in self.glyphs}
        for line in self.lines:
            keys |= {line.column, line.column2}
        whole = max((c for c, _, _ in keys), default=-1) + 1
        keys |= {(c, 0, 0) for c in range(whole)}
        numbers = {key: i for i, key in enumerate(sorted(keys))}
        glyphs = {(t, numbers[c, 0, 0]): cell for (t, c), cell in self.glyphs.items()}
        # For each cell: the sides that lines leave it on, and the points of the lines each way.
        sides: dict[tuple[int, int], set[str]] = {}
        points: dict[tuple[int, int, str], set[str | None]] = {}
        for line in self.lines:
            level = line.track == line.track2
            way = "level" if level else "upright"
            first, last = ("E", "W") if level else ("S", "N")
            start = numbers[line.column]
            n = (numbers[line.column2] - start) if level else (line.track2 - line.track)
            for i in range(n + 1):
                at = (line.track, start + i) if level else (line.track + i, start)
                named = at in glyphs and glyphs[at].token in ("name", "arrow")
                if at in glyphs and (0 < i < n or not (level or named)):
                    problems.append(Problem("collision", *at, "a line runs into a glyph"))
                    continue
                found = sides.setdefault(at, set())
                if i < n:
                    found.add(first)
                if i > 0:
                    found.add(last)
                if at not in glyphs:
                    points.setdefault((*at, way), set()).add(line.point)
        for (track, column, _), on in sorted(points.items()):
            if len(on) > 1:
                names = ", ".join(sorted(str(p) for p in on))
                problems.append(
                    Problem("collision", track, column, f"lines of {names} share a cell")
                )
        cells: dict[tuple[int, int], Cell] = dict(glyphs)
        for at, found in sides.items():
            order = "".join(side for side in "NESW" if side in found)
            if at in glyphs:
                cells[at] = replace(glyphs[at], sides=order)
            else:
                cells[at] = Cell("hop" if order == "NESW" else "wire", order)
        return Finished(cells, tuple(problems), numbers)
