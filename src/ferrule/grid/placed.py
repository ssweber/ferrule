"""Say where everything stands on a page that is placed.

`ferrule.grid.place` makes a `Placed`. It holds the grid of the page, the
band of each column and each track, the symbol of each glyph, and the texts
and shapes of each layer entry. `Placed.at()` returns the place of any anchor
(`ferrule.grid.layers`).

`wires()` and `inks()` return what the page draws, as boxes. The other
functions return the box around some boxes or texts, the sides of a box and
a slot of a symbol.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import assert_never

from ferrule import fonts, symbols
from ferrule.flow import Flow
from ferrule.grid.cells import NAME_KINDS, SIDES, Grid, Problem, Side, fixed_tracks, lead_sides
from ferrule.grid.layers import (
    Anchor,
    AtBox,
    AtCell,
    AtComment,
    AtLead,
    AtList,
    AtPort,
    AtRoom,
    AtSlot,
    AtWire,
    Entry,
)
from ferrule.scene import Box, Shape, Text
from ferrule.style import Style

# The two ends of a straight line on the page.
_Ends = tuple[tuple[float, float], tuple[float, float]]


@dataclass(frozen=True)
class Band:
    """One column or one track: where it stands, and the room before its body, of its body and after it.

    `at` is where the body starts. A track has no body, so its line runs
    at `at`. `mid` is the middle of the body, where an upright line runs
    through a column. The next band starts at `end`.

    `start`, `at`, `mid` and `end` are sums of sizes. `ferrule.grid.place`
    gives each the exact number of its grid line (`Style.on_grid`), as
    `symbols.place` does for a pin, so a line ends where the pin on it
    stands.
    """

    start: float
    at: float
    mid: float
    end: float
    before: float
    body: float
    after: float


@dataclass(frozen=True)
class Put:
    """One layer entry on the page: its lines of text and the shapes of its mark.

    `entry` is the index of the entry in `Placed.entries`. A text that
    wrapped has one `Text` for each line. `shapes` holds what the entry
    draws beside text: a stub with its earth mark, the line from an earth
    pin to a ground row, the small contact before a reference, the picture
    of a line of a contact list, the dashed line of a link with its triangle,
    or the sides of the box around a location.
    """

    entry: int
    texts: tuple[Text, ...] = ()
    shapes: tuple[Shape, ...] = ()


@dataclass(frozen=True)
class Placed:
    """A grid and its layer entries, each with a place on the page.

    `columns` and `tracks` hold the band of each column and each track,
    along the rows and across them. `glyphs` holds the symbol of each
    glyph, moved to its cell. A name has a symbol too
    (`ferrule.symbols.name_mark`). `stubs` names the stub that a glyph
    draws, by the glyph's index. `leads` holds where the wire number of
    each line into a glyph stands, by the glyph's index and the line.
    `puts` holds each entry's texts and shapes. The first column and the
    first track start at the corner of the room for the rows
    (`ferrule.frame.Frame.rows`). `width` and `height` are where the ink
    of the page ends, with the margin and the zone band of the style past
    it.
    """

    grid: Grid
    entries: tuple[Entry, ...]
    style: Style
    columns: tuple[Band, ...]
    tracks: tuple[Band, ...]
    glyphs: tuple[symbols.Symbol, ...]
    puts: tuple[Put, ...]
    width: float
    height: float
    stubs: Mapping[int, symbols.StubName] = field(default_factory=dict)
    leads: Mapping[tuple[int, int], tuple[float, float]] = field(default_factory=dict)
    problems: tuple[Problem, ...] = ()

    @property
    def flow(self) -> Flow:
        """The way that the lines of the page run, which the style says."""
        return self.style.circuits

    def xy(self, along: float, across: float) -> tuple[float, float]:
        """Return the place on the page of a place counted along the rows and across them."""
        return self.flow.xy(along, across)

    def middle(self, track: int, column: int) -> tuple[float, float]:
        """Return the middle of a cell: where its track's line meets the middle of its column's body."""
        return self.xy(self.columns[column].mid, self.tracks[track].at)

    def side(self, track: int, column: int, side: Side) -> tuple[float, float]:
        """Return the middle of side *side* of a cell, where a line leaves the cell."""
        col, row = self.columns[column], self.tracks[track]
        match side:
            case "N":
                return self.xy(col.mid, row.start)
            case "S":
                return self.xy(col.mid, row.end)
            case "W":
                return self.xy(col.start, row.at)
            case "E":
                return self.xy(col.end, row.at)

    def arms(self, track: int, column: int) -> list[tuple[Side, _Ends]]:
        """Return the two ends of each line in a cell of bare wire, with the side that it comes from.

        Each line runs from an open side to the middle. In a cell with `Cell.slant`, the line from
        the S side turns to the line of the row with a slant, a grid unit along and half as far across.
        """
        cell, middle = self.grid.cells[track, column], self.middle(track, column)
        sides = cell.sides.replace("S", "") if cell.slant else cell.sides
        found = [(s, (self.side(track, column, s), middle)) for s in SIDES if s in sides]
        if cell.slant:
            mid, at, reach = self.columns[column].mid, self.tracks[track].at, self.style.grid
            after = self.grid.cells.get((track, column + 1))
            if after is not None and after.glyph is not None:
                # The slant goes on over the lead of the symbol, and never past its ink.
                sym, line = self.glyphs[after.glyph], after.line or 0
                if pin := sym.pin("in", line):
                    reach = min(reach, self.flow.along(pin.x, pin.y) - mid + sym.lead(line))
            turn = self.xy(mid, at + reach / 2)
            found.append(("S", (self.side(track, column, "S"), turn)))
            found.append(("S", (turn, self.xy(mid + reach, at))))
        return found

    def box(self, track: int, column: int) -> Box:
        """Return the box of a cell on the page."""
        col, row = self.columns[column], self.tracks[track]
        x, y = self.xy(col.start, row.start)
        w, h = self.xy(col.end - col.start, row.end - row.start)
        return Box(x, y, w, h)

    def slot(self, at: AtSlot) -> symbols.Slot:
        """Return the slot that *at* names, on the page, or raise `LookupError`."""
        return slot_of(self.grid, self.glyphs[at.glyph], self.stubs.get(at.glyph), at)

    def at(self, anchor: Anchor) -> tuple[float, float]:
        """Return the place of *anchor* on the page, or raise `LookupError`.

        A slot is where its first line of text stands when no slot before
        it in its stack prints. A port is the pin. A lead is the place
        that the wire number of the line is anchored at, which is the
        middle of the baseline of a turned number. The place of a wire is
        the middle of the slash of its mark. A cell is its middle.
        The room after a track is the corner where the first column
        starts and the track ends, or the last of the fixed tracks after
        it. The list of a coil starts from where the line of the coil's
        track meets the end of the last column. The place of a comment is
        that of its first line of text, and the place of a box is that of the
        name in it.
        """
        match anchor:
            case AtSlot():
                slot = self.slot(anchor)
                return slot.x, slot.y
            case AtPort():
                pin = self.glyphs[anchor.glyph].pin(anchor.pin, anchor.line)
                if pin is None:
                    raise LookupError(f"{anchor}: the symbol has no such pin")
                return pin.x, pin.y
            case AtLead():
                if (anchor.glyph, anchor.line) not in self.leads:
                    raise LookupError(f"{anchor}: the glyph has no such line")
                return self.leads[anchor.glyph, anchor.line]
            case AtWire():
                for put in self.puts:
                    if self.entries[put.entry].at == anchor:
                        box = symbols.ink(put.shapes, self.style)
                        return box.x + box.w / 2, box.y + box.h / 2
                raise LookupError(f"{anchor}: the wire has no mark")
            case AtCell():
                return self.middle(anchor.track, anchor.column)
            case AtRoom():
                fixed = fixed_tracks(self.grid)
                last = anchor.track
                while last + 1 < len(fixed) and fixed[last + 1]:
                    last += 1
                first = self.columns[0].start if self.columns else 0.0
                return self.xy(first, self.tracks[last].end)
            case AtList():
                end = self.columns[-1].end if self.columns else 0.0
                track = self.grid.glyphs[anchor.glyph].track + anchor.line
                return self.xy(end, self.tracks[track].at)
            case AtComment():
                for put in self.puts:
                    if self.entries[put.entry].at == anchor:
                        return put.texts[0].x, put.texts[0].y
                raise LookupError(f"{anchor}: the track has no comment")
            case AtBox():
                for put in self.puts:
                    if self.entries[put.entry].at == anchor:
                        return put.texts[0].x, put.texts[0].y
                raise LookupError(f"{anchor}: the page has no such box")
            case _:
                assert_never(anchor)


def inks(placed: Placed) -> list[Box]:
    """Return the box of each wire, each symbol and each stub of *placed*."""
    stubs = [symbols.ink(list(put.shapes), placed.style) for put in placed.puts if put.shapes]
    return [box for box, _, _ in wires(placed)] + [sym.box for sym in placed.glyphs] + stubs


def wires(placed: Placed) -> list[tuple[Box, int | None, tuple[int, int]]]:
    """Return each straight line that the cells of *placed* draw, as a box with no width or no height.

    Each line comes with the index of the glyph whose cell draws it, or
    None for a cell of bare wire, and with the track and the column of
    the cell. A line of a glyph runs from the side of its cell to a pin
    of the symbol. `ferrule.grid.draw` draws the same lines. The arc of a
    hop is left out. The slant of a link of a `chain()` has the box around it.
    """
    found: list[tuple[Box, int | None, tuple[int, int]]] = []
    for at, cell in sorted(placed.grid.cells.items()):
        ends: list[_Ends] = []
        if cell.token == "crossing":
            ends.append((placed.side(*at, "N"), placed.side(*at, "S")))
            ends.append((placed.side(*at, "W"), placed.side(*at, "E")))
        elif cell.glyph is None:
            ends += [arm for _, arm in placed.arms(*at)]
        else:
            glyph = placed.grid.glyphs[cell.glyph]
            sym = placed.glyphs[cell.glyph]
            for side in SIDES:
                name = "in" if glyph.kind in NAME_KINDS or side != "E" else "out"
                pin = sym.pin(name, cell.line or 0)
                if side in lead_sides(glyph, cell) and pin is not None:
                    ends.append((placed.side(*at, side), (pin.x, pin.y)))
        for a, b in ends:
            if a != b:
                box = Box(min(a[0], b[0]), min(a[1], b[1]), abs(a[0] - b[0]), abs(a[1] - b[1]))
                found.append((box, cell.glyph, at))
    return found


def sides_of(box: Box) -> list[Box]:
    """Return the four sides of *box*, each as a box with no width or no height."""
    right, bottom = box.x + box.w, box.y + box.h
    return [
        Box(box.x, box.y, box.w, 0.0),
        Box(box.x, bottom, box.w, 0.0),
        Box(box.x, box.y, 0.0, box.h),
        Box(right, box.y, 0.0, box.h),
    ]


def slot_of(
    grid: Grid, sym: symbols.Symbol, stub: symbols.StubName | None, at: AtSlot
) -> symbols.Slot:
    """Return the slot of *sym* that *at* names, when the page draws *stub* from it, or raise `LookupError`."""
    for slot in sym.slots_at(stub):
        if at.names(slot):
            return slot
    glyph = grid.glyphs[at.glyph]
    raise LookupError(f"{at}: the symbol of {glyph.text} ({glyph.symbol}) has no such slot")


def around_texts(texts: tuple[Text, ...], style: Style) -> Box:
    """Return the box around *texts*."""
    return around([fonts.box(t, style) for t in texts])


def around(boxes: list[Box]) -> Box:
    """Return the box around *boxes*."""
    x, y = min(b.x for b in boxes), min(b.y for b in boxes)
    return Box(x, y, max(b.x + b.w for b in boxes) - x, max(b.y + b.h for b in boxes) - y)
