"""Find the box around each run of devices that are in one location outside the panel.

Sam ruled on the box (#211). It is a dash-dot line, and it prints the name
of the location. The wires that cross it stay solid, because a dashed line
is a mechanical link. Boxes of one location that stand next to each other
and line up are one box.

`areas(grid, built)` returns an `Area` for each box of a page. It reads the
cells of the page, and the location of each device and each strip from the
build. `ferrule.grid.layers` calls it for each page that the cut makes. So a
box that the cut goes through is closed on both pages.

Each symbol outside the panel starts with an area of its own. These symbols
start in one area:

- A symbol and the earth pin at the end of its ground row (`Glyph.joins`),
  whatever tracks are between them. The page draws the two as one symbol.
- Two symbols of one location under each other in one column, on tracks a
  fixed space apart, because a side has little room there. The terminals of
  a module are such symbols.

Two areas of one location then become one when they share a track or a
column, and these things are true of the rectangle of cells around both:

- It has no symbol and no name of another place.
- No line leaves it across its first track or its last one.
- A line leaves it along a track only at a symbol of the box, in the first
  column or the last one.
- It cuts no other area in part. An area of the same location can stand
  wholly inside it, and then becomes part of it.

So no two areas overlap. Two switches in one row share a box, and so do two
motors that stand one under the other. A box with two switches of one row
doesn't include a single switch of the row under it, because the line out of
that switch would run on through the box.

A core of a cable has no location, because it runs from one to another. So
no box goes around it. `BuiltProject.panels` says which locations are the
panel. A page has no box when that is empty.
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, replace
from itertools import accumulate

from ferrule.built import BuiltProject
from ferrule.grid.cells import NAME_KINDS, Glyph, Grid, cells_of, close_tracks, fixed_tracks


@dataclass(frozen=True)
class Area:
    """The symbols of one location that share a box.

    `glyphs` holds the index of each symbol in `Grid.glyphs`, sorted.
    `tracks` and `columns` hold the cells that the box goes around.
    """

    location: str
    glyphs: tuple[int, ...]
    tracks: range
    columns: range

    def around(self, other: Area) -> Area:
        """Return the area around this one and *other*."""
        return Area(
            self.location,
            tuple(sorted({*self.glyphs, *other.glyphs})),
            _hull(self.tracks, other.tracks),
            _hull(self.columns, other.columns),
        )

    def meets(self, other: Area) -> bool:
        """Say whether this area and *other* have a cell in common."""
        return _meet(self.tracks, other.tracks) and _meet(self.columns, other.columns)

    def within(self, other: Area) -> bool:
        """Say whether this area is in the location of *other* and stands wholly inside it."""
        return (
            self.location == other.location
            and _hull(self.tracks, other.tracks) == other.tracks
            and _hull(self.columns, other.columns) == other.columns
        )


def outside(grid: Grid, built: BuiltProject) -> dict[int, str]:
    """Return the location of each symbol of *grid* outside the panel, by the index of its glyph.

    The earth pin of a device at the end of a ground row is part of the
    symbol that its line runs up to. A name is no symbol.
    """
    if not built.panels:
        return {}
    places = {each.tag: each.location for each in (*built.devices, *built.strips)}

    def place(glyph: Glyph) -> str | None:
        if glyph.cable is not None or (glyph.kind in NAME_KINDS and glyph.joins is None):
            return None
        return places.get(glyph.device or "")

    found = {index: place(glyph) for index, glyph in enumerate(grid.glyphs)}
    return {i: at for i, at in found.items() if at is not None and at not in built.panels}


def areas(grid: Grid, built: BuiltProject) -> tuple[Area, ...]:
    """Return the box of each run of symbols of *grid* that are in one location outside the panel."""
    places = outside(grid, built)
    if not places:
        return ()
    found, cells = _starts(grid, places), _Cells(grid, places)
    # The symbols of one row come first. Then the rows of one box stand one under the other.
    joined = True
    while joined:
        joined = _join(found, cells, lambda a, b: _meet(a.tracks, b.tracks))
        joined |= _join(found, cells, lambda a, b: _meet(a.columns, b.columns))
    return tuple(found)


def _starts(grid: Grid, places: dict[int, str]) -> list[Area]:
    """Return the areas that the symbols of *grid* start in, from the first track to the last."""
    fixed = [a or b for a, b in zip(fixed_tracks(grid), close_tracks(grid), strict=True)]
    found: list[Area] = []
    for index, at in sorted(places.items(), key=lambda each: grid.glyphs[each[0]].track):
        glyph = grid.glyphs[index]
        cells = cells_of(glyph)
        (top, left), (bottom, right) = cells[0], cells[-1]
        area = Area(at, (index,), range(top, bottom + 1), range(left, right + 1))
        for n, over in enumerate(found):
            stacked = (over.location, over.columns, over.tracks.stop) == (at, area.columns, top)
            if glyph.joins in over.glyphs or (stacked and fixed[top]):
                found[n] = over.around(area)
                break
        else:
            found.append(area)
    return sorted(found, key=lambda area: (area.tracks.start, area.columns.start))


def _join(found: list[Area], cells: _Cells, beside: Callable[[Area, Area], bool]) -> bool:
    """Join the areas of *found* that are *beside* each other and can share a box, and say whether any did."""
    joined = False
    one = 0
    while one < len(found):
        other = one + 1
        while other < len(found):
            a, b = found[one], found[other]
            other += 1
            if a.location != b.location or not beside(a, b):
                continue
            both = a.around(b)
            if not cells.whole(both):
                continue
            inside = [n for n, each in enumerate(found) if each.meets(both)]
            if all(found[n].within(both) for n in inside):
                glyphs = sorted(index for n in inside for index in found[n].glyphs)
                found[one] = replace(both, glyphs=tuple(glyphs))
                for n in reversed(inside):
                    if n != one:
                        del found[n]
                # The larger area can reach an area that the smaller one couldn't.
                one -= sum(n < one for n in inside)
                other, joined = one + 1, True
        one += 1
    return joined


class _Cells:
    """The cells of a page that keep a box from going around them.

    Each table counts the cells of one kind by column. The number at place
    *t* of a column counts such cells on the tracks before *t*. So the answer
    for a tall rectangle takes no longer than for a flat one.
    """

    def __init__(self, grid: Grid, places: dict[int, str]) -> None:
        self.grid = grid
        # The symbols and the names of each location, with None for the panel and for a name,
        # and the lines through the W side and the E side of a cell with no symbol.
        kinds = [None, *dict.fromkeys(places.values()), "W", "E"]
        marks = [[[False] * len(grid.tracks) for _ in range(grid.columns)] for _ in kinds]
        held = {at: table for at, table in zip(kinds[:-2], marks, strict=False)}
        west, east = marks[-2:]
        for (track, column), cell in grid.cells.items():
            if cell.glyph is None:
                west[column][track] = "W" in cell.sides
                east[column][track] = "E" in cell.sides
            else:
                held[places.get(cell.glyph)][column][track] = True
        *symbols, self.west, self.east = (
            [list(accumulate(column, initial=0)) for column in table] for table in marks
        )
        self.symbols = dict(zip(held, symbols, strict=True))

    def whole(self, area: Area) -> bool:
        """Say whether nothing in the cells of *area* keeps one box from going around it."""
        first, stop, columns = area.tracks.start, area.tracks.stop, area.columns
        for at, table in self.symbols.items():
            if at != area.location:
                for column in columns:
                    if table[column][stop] > table[column][first]:
                        return False
        for counts in (self.west[columns[0]], self.east[columns[-1]]):
            if counts[stop] > counts[first]:
                return False
        cells = self.grid.cells
        return not any(
            (track, column) in cells and side in cells[track, column].sides
            for track, side in ((first, "N"), (stop - 1, "S"))
            for column in columns
        )


def _hull(a: range, b: range) -> range:
    return range(min(a.start, b.start), max(a.stop, b.stop))


def _meet(a: range, b: range) -> bool:
    return a.start < b.stop and b.start < a.stop
