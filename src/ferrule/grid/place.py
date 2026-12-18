"""Give each column, each track and each layer entry of a grid a place on the page.

`place(grid, entries, upright)` returns a `Placed`. It changes no cell. A
column is a band along the rows, and a track is a band across them. On a
level page, a row runs to the right and the tracks stand one under the
other. On an upright page, a row runs down and the tracks stand side by
side. The sizes of the bands count along the rows and across them, and
`Placed.xy()` turns such a place into a place on the page. A text reads
from left to right on both pages, so the code that puts a text beside a
line asks which page it is on.

On a level page the columns are the bands that a line of text runs
along, and on an upright page the tracks are. Placement runs in this
order:

1. Size the bands that text runs along. A band gets room for its widest
   symbol, for the wire number on each run of line, and for the longest
   word of each text. A text that may not wrap counts as one word.
2. Wrap each text that may wrap to the room that its glyph has in those
   bands. So a band grows only for a single long word.
3. Size the other bands from the wrapped texts. On a level page that is
   the room under each row. On an upright page the lines of a text run
   down beside the symbol, so they lengthen its column.
4. Find the place of every anchor: move each symbol to its cell, and each
   text to its slot.

A text that wrapped then gets the free room beside its glyph: up to the
nearest symbol, line or text on either side, and no further than half of
the gap to a neighbour whose text wraps too. Steps 2 to 4 run once more
with that room. A text that then stands on something goes back to the
room of its own bands, and the steps run again.

No page depends on the order of the glyphs or of the cells of the grid.
The sizes grow in phases, and a phase reads only sizes that an earlier
phase finished:

- The columns, from symbols and texts. A glyph in one column reads no
  size. A glyph over several columns reads the sizes of its columns, so
  those glyphs come last, from left to right.
- The columns, from wire numbers. A run reads the sizes of the columns to
  its left, so the columns come from left to right. A column grows once,
  by the most that any run into it lacks.
- The tracks. A glyph reads no size there.
- The free room. It reads the page that the first three phases gave, and
  it changes no size of a band that a line of text runs along.

A column has a lead before its body and a lead after it. The body is as
wide as the widest symbol of the column. An upright line runs through the
middle of the body, and a column that holds only such lines has no body.
A column where lines only pass along the rows has no width. A track has
room before its line and room after it.

The column where the rows end stands halfway along the page or further,
so the loads stand at the return rail and the last run of each row is
long. A wire number stands at the middle of its run: the straight line
into a glyph, back to the pin, the corner or the hop where it starts.
The numbers of the lines of one glyph stand one over the other, at the
middle of the shortest of those runs.

`Style.texts` sets where three texts stand. On an upright page a wire
number is turned to read up its line, and it stands on the side of the
line that the pin names are not on. A turned text is a `Text` with an
angle, and `fonts.box()` returns its box on the page. The placement
sizes the bands from that box, and `overlaps()` checks it. `ferrule.svg`
draws the text at the same angle.

Two lines of one glyph stand `Style.line_gap` apart, as the symbol draws
them, and so do the tracks of kind "line". The room between two such
lines never grows. What reaches past them gets its room before the first
of them or after the last. Texts between them can overlap, and
`overlaps()` finds each one. `place()` records a "crowded" problem for
each overlap on lines that stand one line gap apart, and for each glyph
that starts on such a line under another line. Any other overlap is a bug
in the placement, and the tests fail on it.

The free pins of a ZIPLink cable stand close under each other, on tracks
of kind "close". Their pitch is the least one on the grid that keeps the
texts and the symbols of two such tracks `Style.line_clear` apart
(`_fit_close`, decisions #237). `pitched()` reads the pitch from the
whole sheet before the cut, so a cable has one pitch on all its pages
(`Track.pitch`). The first of the pins and the last have the room of any
row on their other side.

No layer states a place. An entry names an anchor (`ferrule.grid.layers`),
and the anchor is a slot or a pin of a symbol (`ferrule.symbols`), or a
lead, a cell, the room after a track or the end of a track, which this
module finds. `Placed.at()` returns the place of any anchor. `place()`
raises `LookupError` for an anchor that the page does not have, such as
a slot that the glyph's symbol lacks. It raises `LookupError` too for a
glyph whose symbol the set of the style does not list. The build gives
every part a listed symbol, so only a grid made by hand can hold one.
"""

from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from itertools import combinations
from typing import assert_never

from ferrule import fonts, symbols
from ferrule.frame import Frame
from ferrule.grid.cells import (
    NAME_KINDS,
    SIDES,
    Glyph,
    Grid,
    Problem,
    Side,
    cells_of,
    close_tracks,
    fixed_tracks,
    lead_sides,
)
from ferrule.grid.layers import Anchor, AtCell, AtEnd, AtLead, AtPort, AtRoom, AtSlot, Entry
from ferrule.grid.symbol import name_mark, spread, symbol
from ferrule.scene import Anchor as TextAnchor
from ferrule.scene import Box, Line, Rect, Shape, Text
from ferrule.style import STYLE, Style

# The side of the page that each side of a cell faces, on a level page and on an upright one.
_LEVEL: dict[str, symbols.Side] = {"N": "top", "E": "right", "S": "bottom", "W": "left"}
_UPRIGHT: dict[str, symbols.Side] = {"N": "left", "E": "bottom", "S": "right", "W": "top"}
# The angle of a text that reads from the bottom up.
_UP = -90.0


@dataclass(frozen=True)
class Band:
    """One column or one track: where it stands, and the room before its body, of its body and after it.

    `at` is where the body starts. A track has no body, so its line runs
    at `at`. `mid` is the middle of the body, where an upright line runs
    through a column. The next band starts at `end`.

    `start`, `at`, `mid` and `end` are sums of sizes. `_Placer` gives each
    the exact number of its grid line (`Style.on_grid`), as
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
    draws beside text: a stub with its earth mark, the small contact
    before a reference, or the dashed line of a link.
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
    upright: bool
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

    def xy(self, along: float, across: float) -> tuple[float, float]:
        """Return the place on the page of a place counted along the rows and across them."""
        return (across, along) if self.upright else (along, across)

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

    def box(self, track: int, column: int) -> Box:
        """Return the box of a cell on the page."""
        col, row = self.columns[column], self.tracks[track]
        x, y = self.xy(col.start, row.start)
        w, h = self.xy(col.end - col.start, row.end - row.start)
        return Box(x, y, w, h)

    def slot(self, at: AtSlot) -> symbols.Slot:
        """Return the slot that *at* names, on the page, or raise `LookupError`."""
        return _slot(self.grid, self.glyphs[at.glyph], self.stubs.get(at.glyph), at)

    def at(self, anchor: Anchor) -> tuple[float, float]:
        """Return the place of *anchor* on the page, or raise `LookupError`.

        A slot is where its first line of text stands when no slot before
        it in its stack prints. A port is the pin. A lead is the place
        that the wire number of the line is anchored at, which is the
        middle of the baseline of a turned number. A cell is its middle.
        The room after a track is the corner where the first column
        starts and the track ends, or the last of the tracks that stand
        one line gap apart after it. The end of a track is where its line meets the
        end of the last column.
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
            case AtCell():
                return self.middle(anchor.track, anchor.column)
            case AtRoom():
                fixed = fixed_tracks(self.grid)
                last = anchor.track
                while last + 1 < len(fixed) and fixed[last + 1]:
                    last += 1
                first = self.columns[0].start if self.columns else 0.0
                return self.xy(first, self.tracks[last].end)
            case AtEnd():
                end = self.columns[-1].end if self.columns else 0.0
                return self.xy(end, self.tracks[anchor.track].at)
            case _:
                assert_never(anchor)


@dataclass(frozen=True)
class Overlap:
    """A text of a placed page that stands on another text, on the symbol or the stub of another glyph, or on a line.

    `over` is the other text, or None. `glyph` is the index of the glyph
    whose symbol or stub the text stands on, or None. `wire` is the track
    and the column of the cell whose line the text stands on, or None.
    `tight` says that the two stand at lines one line gap apart, where no
    room can grow. `entry` is the index of the entry that prints `text`,
    and `other` the index of the entry that prints `over`.
    """

    text: Text
    over: Text | None
    glyph: int | None
    tight: bool
    entry: int
    other: int | None = None
    wire: tuple[int, int] | None = None


def place(
    grid: Grid, entries: tuple[Entry, ...] = (), upright: bool = False, style: Style = STYLE
) -> Placed:
    """Return *grid* and *entries* with a place for each column, each track, each glyph and each entry.

    Raise `LookupError` when an entry names an anchor that the page does
    not have.
    """
    return _Placer(grid, tuple(entries), upright, style).run()


def pitched(
    grid: Grid, entries: tuple[Entry, ...] = (), upright: bool = False, style: Style = STYLE
) -> Grid:
    """Return *grid* with the pitch of each free pin that stands close under another (`Track.pitch`).

    *grid* is a whole sheet. A page that a cut makes of it can hold only
    the cores of the free pins, or only the module's terminals. The texts
    on that page would then give a pitch of its own, so the pitch comes
    from the sheet before the cut (decisions #237).
    """
    if not any(close_tracks(grid)):
        return grid
    placer = _Placer(grid, tuple(entries), upright, style)
    placer.sized()
    tracks = (
        replace(track, pitch=pitch) for track, pitch in zip(grid.tracks, placer.pitch, strict=True)
    )
    return replace(grid, tracks=tuple(tracks))


def size(
    grid: Grid,
    entries: tuple[Entry, ...] = (),
    upright: bool = False,
    style: Style = STYLE,
    limit: tuple[float, float] | None = None,
) -> tuple[float, float]:
    """Return the width and the height of the page that `place()` returns for the same arguments.

    The width and the height do not depend on the texts that stand too
    close, so this function does not look for them.

    *limit* is a width and a height. With it, the placement stops as soon
    as the page is wider or taller than the limit, and this function
    returns the size of the page for the bands as they stand. That size
    is past the limit on one side and no larger than the whole page on
    either side. So the whole page is past the limit too, but the size on
    the other side says nothing. A page that stays inside the limit at
    each check is placed to the end, and its size is exact.

    The stop is exact because the bands only grow. After
    `_Placer.__init__` sets them, every write to the sizes of the columns
    and the tracks is a `max()` or adds an amount that is not negative.
    The loop over the free room sets them back only to the sizes that
    they have after the last check. The corner of the page sums the same
    sizes in the same order, and a sum of floats does not shrink when a
    term grows. The width and the height of the whole page are that
    corner, or a text past it, plus the same edge.
    """
    placer = _Placer(grid, tuple(entries), upright, style)
    try:
        found = placer.sized(limit)
    except _Past:
        return placer.least()
    return found.width, found.height


class _Past(Exception):
    """The page reaches past the limit of `size()` before its sizes are done."""


def overlaps(placed: Placed) -> list[Overlap]:
    """Return each text of *placed* that stands on another text, on the ink of another glyph, or on a line.

    The ink of a glyph is the box of its symbol and the box of its stub.
    A text may stand on the ink of its own glyph, where its slot puts it.
    The lines are those of `wires()`. A text may stand on none of them,
    not even on a line of its own glyph.
    """
    st = placed.style
    grid = placed.grid
    fixed = fixed_tracks(grid)

    def lines(index: int) -> tuple[int | None, frozenset[int], bool]:
        """Return the glyph of entry *index*, the tracks of the lines that it stands at, and whether it names one line."""
        at = placed.entries[index].at
        if not isinstance(at, AtSlot | AtPort | AtLead):
            return None, frozenset(), False
        glyph = grid.glyphs[at.glyph]
        if isinstance(at, AtLead):
            one = True
        else:
            one = (
                isinstance(at, AtSlot)
                and at.name == "pin"
                and at.pin in ("in", "out", "spare", None)
            )
        if one and not glyph.across:
            return at.glyph, frozenset({glyph.track + at.line}), True
        return at.glyph, frozenset(_tracks_of(glyph)), False

    def tight(a: frozenset[int], b: frozenset[int]) -> bool:
        """Say whether a line of *a* and another line of *b* stand one line gap apart, or a chain of such gaps."""
        return any(
            one != two and all(fixed[t] for t in range(min(one, two) + 1, max(one, two) + 1))
            for one in a
            for two in b
        )

    texts = [(text, fonts.box(text, st), put.entry) for put in placed.puts for text in put.texts]
    inks = [(sym.box, index) for index, sym in enumerate(placed.glyphs)]
    for put in placed.puts:
        entry = placed.entries[put.entry]
        if entry.layer == "stubs" and put.shapes and isinstance(entry.at, AtPort):
            inks.append((symbols.ink(list(put.shapes), st), entry.at.glyph))
    found: list[Overlap] = []
    for (a, box, first), (b, other, second) in combinations(texts, 2):
        if _overlap(box, other):
            (glyph, one, single), (same, two, alone) = lines(first), lines(second)
            # Two texts of one glyph are apart only when each names a line of its own.
            apart = tight(one, two) and (glyph != same or (single and alone))
            found.append(Overlap(a, b, None, apart, first, second))
    drawn = wires(placed)
    for text, box, index in texts:
        glyph, one, _ = lines(index)
        for other, owner in inks:
            if owner != glyph and _overlap(box, other):
                apart = tight(one, frozenset(_tracks_of(grid.glyphs[owner])))
                found.append(Overlap(text, None, owner, apart, index))
        # One overlap for a text, whatever number of lines it stands on.
        at = next((at for line, _, at in drawn if _overlap(box, line)), None)
        if at is not None:
            # A line of the text's own glyph is one line gap from the line that the text names.
            near = frozenset({at[0]})
            apart = tight(one, near) or (near <= one and len(one) > 1)
            found.append(Overlap(text, None, None, apart, index, wire=at))
    return found


def wires(placed: Placed) -> list[tuple[Box, int | None, tuple[int, int]]]:
    """Return each straight line that the cells of *placed* draw, as a box with no width or no height.

    Each line comes with the index of the glyph whose cell draws it, or
    None for a cell of bare wire, and with the track and the column of
    the cell. A line of a glyph runs from the side of its cell to a pin
    of the symbol. `ferrule.grid.draw` draws the same lines. The arc of a
    hop is left out.
    """
    found: list[tuple[Box, int | None, tuple[int, int]]] = []
    for at, cell in sorted(placed.grid.cells.items()):
        ends: list[tuple[tuple[float, float], tuple[float, float]]] = []
        if cell.token == "crossing":
            ends.append((placed.side(*at, "N"), placed.side(*at, "S")))
            ends.append((placed.side(*at, "W"), placed.side(*at, "E")))
        elif cell.glyph is None:
            ends += [
                (placed.side(*at, side), placed.middle(*at)) for side in SIDES if side in cell.sides
            ]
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


def reworded(placed: Placed, entries: Mapping[int, Entry]) -> Placed:
    """Return *placed* with each entry of *entries* in the place of the entry of its index.

    A reference names a place on a page, so its text is known only when
    every page is placed. `place()` takes a stand-in that is as wide as
    the widest text that the entry can print, and this function puts the
    entry there. The new entry hangs on the anchor of the stand-in. Its
    text and its mark can differ, and they take the place and the
    alignment of the stand-in. An entry with no text prints nothing. No
    band changes its size. A turned text stays turned. Raise
    `ValueError` for a stand-in that printed more than one line, and for
    a mark on a turned text.
    """
    st = placed.style
    held = list(placed.entries)
    puts = list(placed.puts)
    for k, put in enumerate(puts):
        new = entries.get(put.entry)
        if new is None:
            continue
        old = held[put.entry]
        if new.at != old.at:
            raise ValueError(f"{new.at}: the entry hangs on another anchor than {old.at}")
        held[put.entry] = new
        if not put.texts:
            continue
        if len(put.texts) != 1:
            raise ValueError(f"{old.at}: only an entry of one line can get another text")
        (text,) = put.texts
        x, anchor = text.x, text.anchor
        if old.mark is not None:
            # The mark and the text are one block, which the slot aligns.
            anchor = placed.slot(old.at).anchor if isinstance(old.at, AtSlot) else "start"
            wide = _mark_width(old.mark, st)
            whole = wide + st.text_gap + fonts.text_width(text.text, text.role, st)
            left = text.x - wide - st.text_gap
            x = {"start": left, "middle": left + whole / 2, "end": left + whole}[anchor]
        if not new.text:
            puts[k] = Put(put.entry)
            continue
        texts, shapes, _ = _marked(new.mark, x, text.y, new.text, text.role, anchor, st)
        if text.angle:
            if old.mark is not None or new.mark is not None:
                raise ValueError(f"{old.at}: a turned text takes no mark")
            texts = tuple(replace(each, angle=text.angle) for each in texts)
        puts[k] = Put(put.entry, texts, shapes)
    return replace(placed, entries=tuple(held), puts=tuple(puts))


def _mark_width(mark: str, style: Style) -> float:
    return style.figure_mark if mark == "figure" else symbols.ref_mark_width(style)


def _marked(
    mark: str | None,
    x: float,
    y: float,
    text: str,
    font: fonts.Font,
    anchor: TextAnchor,
    style: Style,
) -> tuple[tuple[Text, ...], tuple[Shape, ...], Box]:
    """Return one line of text at (x, y) with *mark* before it: the text, the shapes of the mark, and the box of both."""
    st = style
    if mark is None:
        box = fonts.text_box(x, y, text, font, anchor, st)
        return (Text(x, y, text, font, anchor),), (), box
    wide = _mark_width(mark, st)
    whole = wide + st.text_gap + fonts.text_width(text, font, st)
    left = {"start": x, "middle": x - whole / 2, "end": x - whole}[anchor]
    middle = y - st.types[font].size / 3
    if mark == "figure":
        tall = st.figure_mark_height
        shapes: list[Shape] = [Rect(left, middle - tall / 2, wide, tall)]
    else:
        shapes = symbols.ref_mark(left, middle, mark == "nc", st)
    placed = Text(left + wide + st.text_gap, y, text, font)
    box = fonts.text_box(left, y, text, font, "start", st)
    return (placed,), tuple(shapes), replace(box, w=whole)


def _overlap(a: Box, b: Box, eps: float = 0.01) -> bool:
    return (
        a.x + eps < b.x + b.w
        and b.x + eps < a.x + a.w
        and a.y + eps < b.y + b.h
        and b.y + eps < a.y + a.h
    )


def _columns_of(glyph: Glyph) -> range:
    return range(glyph.column, glyph.column + (glyph.lines if glyph.across else 1))


def _tracks_of(glyph: Glyph) -> range:
    return range(glyph.track, glyph.track + (1 if glyph.across else glyph.lines))


def _slot(
    grid: Grid, sym: symbols.Symbol, stub: symbols.StubName | None, at: AtSlot
) -> symbols.Slot:
    """Return the slot of *sym* that *at* names, when the page draws *stub* from it, or raise `LookupError`."""
    for slot in sym.slots_at(stub):
        if at.names(slot):
            return slot
    glyph = grid.glyphs[at.glyph]
    raise LookupError(f"{at}: the symbol of {glyph.text} ({glyph.symbol}) has no such slot")


def _wrap(text: str, role: fonts.Font, width: float, style: Style) -> tuple[str, ...]:
    """Return *text* as lines no wider than *width*. A word that is wider has a line of its own."""
    lines: list[str] = []
    line = ""
    for word in text.split():
        longer = f"{line} {word}" if line else word
        if line and fonts.text_width(longer, role, style) > width:
            lines.append(line)
            line = word
        else:
            line = longer
    return (*lines, line) if line else (text,)


def _around(texts: tuple[Text, ...], style: Style) -> Box:
    """Return the box around *texts*."""
    boxes = [fonts.box(t, style) for t in texts]
    x, y = min(b.x for b in boxes), min(b.y for b in boxes)
    return Box(x, y, max(b.x + b.w for b in boxes) - x, max(b.y + b.h for b in boxes) - y)


@dataclass(frozen=True)
class _Laid:
    """The texts and the shapes of one entry, from the place of pin "in" of line 0 of its glyph.

    `boxes` holds the box of each text with its mark, for the room that
    the entry needs.
    """

    entry: int
    texts: tuple[Text, ...]
    shapes: tuple[Shape, ...]
    boxes: tuple[Box, ...]


def _runs(close: list[bool]) -> list[range]:
    """Return each stretch of tracks that stand close under the track before (`close_tracks`)."""
    found: list[range] = []
    for t, each in enumerate(close):
        if each and found and found[-1].stop == t:
            found[-1] = range(found[-1].start, t + 1)
        elif each:
            found.append(range(t, t + 1))
    return found


class _Placer:
    def __init__(self, grid: Grid, entries: tuple[Entry, ...], upright: bool, style: Style) -> None:
        self.grid, self.entries, self.upright, self.st = grid, entries, upright, style
        st = style
        self.problems: list[Problem] = []
        self.faces = _UPRIGHT if upright else _LEVEL
        # The stub that each glyph draws, by the glyph's index.
        self.stubs: dict[int, symbols.StubName] = {}
        # The entries of each glyph that hang on a slot, a port or a lead of the glyph.
        self.of: dict[int, list[int]] = {}
        # The width that a text which wrapped may take, by the index of its entry.
        self.wide: dict[int, float] = {}
        for index, entry in enumerate(entries):
            self._known(entry.at)
            if entry.to is not None:
                self._known(entry.to)
            if isinstance(entry.at, AtSlot | AtPort | AtLead):
                self.of.setdefault(entry.at.glyph, []).append(index)
        self.syms = [self._symbol(glyph, None) for glyph in grid.glyphs]
        for entry in entries:
            if entry.layer == "stubs" and isinstance(entry.at, AtPort):
                self._stub(entry.at)
        for index in self.of:
            self.syms[index] = self._cleared(index)
        columns, tracks = grid.columns, len(grid.tracks)
        half = st.lane / 2
        # The room before the body of each column, of the body and after it. Then the same
        # for the tracks, which have no body.
        self.body = [0.0] * columns
        self.before = [0.0] * columns
        self.after = [0.0] * columns
        lead = st.pitch.lead // 2 * st.grid
        for (_, column), cell in grid.cells.items():
            if cell.glyph is not None and grid.glyphs[cell.glyph].kind not in NAME_KINDS:
                sym = self.syms[cell.glyph]
                self.body[column] = max(self.body[column], sym.width)
                self.before[column] = max(self.before[column], st.lead - lead)
                self.after[column] = max(self.after[column], lead)
            elif cell.glyph is not None or set(cell.sides) & set("NS"):
                self.before[column] = max(self.before[column], half)
                self.after[column] = max(self.after[column], half)
        self.fixed = fixed_tracks(grid)
        self.above = [st.row_clear] * tracks
        self.below = [st.row_clear] * tracks
        for t, fixed in enumerate(self.fixed):
            if fixed:
                self.below[t - 1] = self.above[t] = st.line_gap / 2
        # A free pin that stands close under another gets its room from their texts
        # (`_fit_close`).
        self.close = close_tracks(grid)
        self.pitch = [0.0] * tracks
        for t, close in enumerate(self.close):
            if close:
                self.below[t - 1] = self.above[t] = 0.0
        for glyph in grid.glyphs:
            if glyph.kind not in NAME_KINDS and self.fixed[glyph.track]:
                text = (
                    f"{glyph.text} starts on a line that stands one line gap under another "
                    "line, so its labels have no room of their own"
                )
                self.problems.append(Problem("crowded", glyph.track, glyph.column, text))
        # How far right of the start of its column's body the first pin of each glyph is. A
        # symbol narrower than the body stands in its middle, on the grid. A name stands in
        # the middle.
        self.off = [
            self.body[glyph.column] / 2
            if glyph.kind in NAME_KINDS
            else st.grid * math.floor((self.body[glyph.column] - sym.width) / 2 / st.grid + 1e-9)
            for glyph, sym in zip(grid.glyphs, self.syms, strict=True)
        ]

    # ── Anchors ────────────────────────────────────────────────────────

    def _known(self, at: Anchor) -> None:
        """Raise `LookupError` unless the grid has the glyph, the line, the cell or the track of *at*."""
        grid = self.grid
        match at:
            case AtSlot() | AtPort() | AtLead():
                if not 0 <= at.glyph < len(grid.glyphs):
                    raise LookupError(f"{at}: the grid has no glyph {at.glyph}")
                if not isinstance(at, AtSlot) and not 0 <= at.line < grid.glyphs[at.glyph].lines:
                    raise LookupError(f"{at}: glyph {at.glyph} has no line {at.line}")
            case AtCell():
                if (at.track, at.column) not in grid.cells:
                    raise LookupError(f"{at}: the grid has no cell there")
            case AtRoom() | AtEnd():
                if not 0 <= at.track < len(grid.tracks):
                    raise LookupError(f"{at}: the grid has no track {at.track}")
            case _:
                assert_never(at)

    def _symbol(
        self, glyph: Glyph, offsets: tuple[tuple[float, float], ...] | None
    ) -> symbols.Symbol:
        """Return the symbol of *glyph* with pin "in" of line 0 at (0, 0).

        *offsets* holds where each line of a name ends, along the rows
        and across them. Without it, the lines are one lane or one line
        gap apart.
        """
        st = self.st
        if glyph.kind not in NAME_KINDS:
            assert glyph.symbol is not None
            if glyph.symbol not in symbols.SYMBOLS[st.symbol_set]:
                raise LookupError(f"{glyph.text}: the symbol set has no symbol {glyph.symbol!r}")
            return symbol(glyph, st, self.upright)
        if offsets is None:
            offsets = tuple(
                (i * st.lane, 0.0) if glyph.across else (0.0, i * st.line_gap)
                for i in range(glyph.lines)
            )
        sides = frozenset(
            self.faces[side] for at in cells_of(glyph) for side in self.grid.cells[at].sides
        )
        ends = tuple(
            (across, along) if self.upright else (along, across) for along, across in offsets
        )
        return name_mark(glyph, sides, ends, st)

    def _stub(self, at: AtPort) -> None:
        """Note the stub that an entry draws at port *at*, when the glyph's symbol has the pin."""
        sym = self.syms[at.glyph]
        glyph = self.grid.glyphs[at.glyph]
        if sym.stub(at.pin) is None or sym.pin(at.pin, at.line) is None:
            raise LookupError(f"{at}: the symbol of {glyph.text} has no pin {at.pin!r} for a stub")
        if at.glyph in self.stubs:
            text = f"two stubs leave one symbol of {glyph.text}, and the page draws the first"
            self.problems.append(Problem("crowded", glyph.track, glyph.column, text))
        self.stubs.setdefault(at.glyph, at.pin)

    def _slot(self, at: AtSlot) -> symbols.Slot:
        return _slot(self.grid, self.syms[at.glyph], self.stubs.get(at.glyph), at)

    def _cleared(self, index: int) -> symbols.Symbol:
        """Return the symbol of glyph *index* with each slot clear of the texts that it names.

        `Slot.clear` names them.
        """
        boxes: dict[symbols.SlotName, list[Box]] = {}
        for i in self.of[index]:
            at, text = self.entries[i].at, self.entries[i].text
            if isinstance(at, AtSlot) and text:
                slot = self._slot(at)
                box = fonts.text_box(slot.x, slot.y, text, slot.font, slot.anchor, self.st)
                boxes.setdefault(slot.name, []).append(box)
        return self.syms[index].cleared(boxes, self.st)

    # ── Along and across ───────────────────────────────────────────────

    def _aa(self, box: Box) -> tuple[float, float, float, float]:
        """Return where *box* starts and ends along the rows, and then across them."""
        if self.upright:
            return box.y, box.y + box.h, box.x, box.x + box.w
        return box.x, box.x + box.w, box.y, box.y + box.h

    def _full(self, column: int) -> float:
        return self.before[column] + self.body[column] + self.after[column]

    def _reach(self, index: int) -> tuple[float, float]:
        """Return how far glyph *index* may print before its first pin and after it, along the rows.

        That is from the start of its first column to the end of its last.
        """
        cols = _columns_of(self.grid.glyphs[index])
        first = self.off[index] + self.before[cols[0]]
        return first, sum(self._full(c) for c in cols) - first

    def _span(self, index: int) -> tuple[float, float]:
        """Return how far glyph *index* may print before its first line and after it, across the rows."""
        rows = _tracks_of(self.grid.glyphs[index])
        full = sum(self.above[t] + self.below[t] for t in rows)
        return self.above[rows[0]], full - self.above[rows[0]]

    def _run(self, index: int, line: int) -> float:
        """Return the length of the straight run of line into line *line* of glyph *index*.

        The run ends at the glyph's pin. It starts at the pin of the
        glyph before it on the track, at the corner or the dot where the
        line turns or joins, or one hop's reach after a hop.
        """
        glyph = self.grid.glyphs[index]
        if glyph.across:
            return self.before[glyph.column + line] + self.body[glyph.column + line] / 2
        track = glyph.track + line
        length = self.before[glyph.column] + self.off[index]
        column = glyph.column - 1
        cells = self.grid.cells
        while column >= 0:
            cell = cells.get((track, column))
            if cell is None or cell.token != "wire" or set(cell.sides) != {"E", "W"}:
                break
            length += self._full(column)
            column -= 1
        cell = cells.get((track, column)) if column >= 0 else None
        if cell is None or "E" not in cell.sides:
            return length
        if cell.glyph is None:
            reach = self.st.hop if cell.token == "crossing" else 0.0
            return length + self.after[column] + self.body[column] / 2 - reach
        if self.grid.glyphs[cell.glyph].kind in NAME_KINDS:
            return length + self.after[column] + self.body[column] / 2
        used = self.off[cell.glyph] + self.syms[cell.glyph].width
        return length + self.body[column] - used + self.after[column]

    def _shared(self, index: int, line: int) -> float:
        """Return the length of run that the wire number of line *line* of glyph *index* stands on.

        The numbers of the lines of one glyph stand one over the other,
        so each stands on the shortest of their runs. A name over several
        columns, and a span, has a run of its own for each line.
        """
        glyph = self.grid.glyphs[index]
        lines = (line,) if glyph.across or glyph.parts else range(glyph.lines)
        return min(self._run(index, each) for each in lines)

    def _ends(self, track: int) -> tuple[int, int]:
        """Return the first and the last of the tracks that stand one line gap apart around *track*."""
        top = bottom = track
        while self.fixed[top]:
            top -= 1
        while bottom + 1 < len(self.fixed) and self.fixed[bottom + 1]:
            bottom += 1
        return top, bottom

    # ── Texts ──────────────────────────────────────────────────────────

    def _lay(self, wrapped: bool) -> dict[int, list[_Laid]]:
        """Return the entries of each glyph, laid out from the glyph's first pin.

        With *wrapped*, a text that may wrap breaks where it would leave
        its room. Without it, each of its words is a line, which is the
        least room that the text can take.
        """
        return {index: self._lay_glyph(index, found, wrapped) for index, found in self.of.items()}

    def _lay_glyph(self, index: int, found: list[int], wrapped: bool) -> list[_Laid]:
        st = self.st
        sym = self.syms[index]
        slots = sym.slots_at(self.stubs.get(index))
        if slots is not sym.slots:
            # Copy the symbol only when a stub changes its slots. Only the slots change, so
            # `reslotted()` copies it without testing each pin against the ink again.
            sym = sym.reslotted(slots, sym.earth, sym.ret)
        # The texts of each slot, in the order of the entries. A slot with `into` gives its
        # text to another slot, which prints both as one, such as "TB4-1". When no entry of
        # the glyph holds that other slot, as for a full bank's "TB:P", the slot prints its
        # text itself.
        texts: dict[symbols.Slot, list[int]] = {}
        joined: dict[str, str] = {}
        out: dict[int, _Laid] = {}
        taken = {at.name for j in found if isinstance(at := self.entries[j].at, AtSlot)}
        for i in found:
            at = self.entries[i].at
            if not isinstance(at, AtSlot):
                continue
            slot = self._slot(at)
            if self.entries[i].apart and slot.into is not None:
                # The text stands on a line of its own over the slot that it would join.
                slot = replace(slot, into=None, after=slot.into, grow="up")
            if slot.into is not None and slot.into in taken:
                joined[slot.into] = self.entries[i].text
                out[i] = _Laid(i, (), (), ())
            else:
                texts.setdefault(slot, []).append(i)
        lines: dict[symbols.Slot, list[tuple[int, str]]] = {}
        for slot, held in texts.items():
            for i in held:
                entry = self.entries[i]
                text = entry.text
                if slot.name in joined:
                    text = f"{joined[slot.name]}-{text}"
                if entry.wrap:
                    width = max(self._room(index, slot), self.wide.get(i, 0.0)) if wrapped else 0.0
                    lines.setdefault(slot, []).extend(
                        (i, t) for t in _wrap(text, slot.font, width, st)
                    )
                else:
                    lines.setdefault(slot, []).append((i, text))
        counts: dict[symbols.SlotName, int] = {}
        for slot, held in lines.items():
            counts[slot.name] = counts.get(slot.name, 0) + len(held)
        named = {slot.name: held for slot, held in lines.items()}
        for slot, held in lines.items():
            step = st.types[slot.font].size + st.text_gap
            first = sym.baseline(slot, counts, st)
            x = slot.x
            if slot.beside and slot.after in named:
                # The slot stands past the end of the widest line of the slot that it follows.
                font = symbols.FONTS[slot.after]
                wide = max(fonts.text_width(text, font, st) for _, text in named[slot.after])
                x += (wide + st.label_gap) * {"start": 1, "end": -1, "middle": 0}[slot.anchor]
            for k, (i, text) in enumerate(held):
                y = first - (len(held) - 1 - k) * step if slot.grow == "up" else first + k * step
                one = self._text(i, x, y, text, slot.font, slot.anchor)
                had = out.get(i)
                if had is not None:
                    one = _Laid(
                        i, had.texts + one.texts, had.shapes + one.shapes, had.boxes + one.boxes
                    )
                out[i] = one
        for i in found:
            at = self.entries[i].at
            if isinstance(at, AtLead):
                number = self._lead(index, at.line, self.entries[i].text)
                out[i] = _Laid(i, (number,), (), (fonts.box(number, st),))
            elif isinstance(at, AtPort) and self.entries[i].layer == "stubs":
                shapes = self._stub_shapes(index, at)
                out[i] = _Laid(i, (), tuple(shapes), (symbols.ink(shapes, st),))
        return [out[i] for i in found if i in out]

    def _text(
        self, index: int, x: float, y: float, text: str, font: fonts.Font, anchor: TextAnchor
    ) -> _Laid:
        """Return one line of entry *index* at (x, y), with the mark of a reference before it."""
        texts, shapes, box = _marked(self.entries[index].mark, x, y, text, font, anchor, self.st)
        return _Laid(index, texts, shapes, (box,))

    def _room(self, index: int, slot: symbols.Slot) -> float:
        """Return the width that a text at *slot* of glyph *index* may take in the bands of its glyph.

        The text keeps half of `Style.label_gap` from each end of the
        room of its glyph, so that two texts stay one gap apart.
        """
        before, after = self._span(index) if self.upright else self._reach(index)
        pad = self.st.label_gap / 2
        left, right = slot.x + before - pad, after - slot.x - pad
        return {"start": right, "end": left, "middle": 2 * min(left, right)}[slot.anchor]

    def _lead(self, index: int, line: int, text: str = "") -> Text:
        """Return wire number *text* of the line into line *line* of glyph *index*, at its place.

        The place counts from pin "in" of line 0. The number stands at
        the middle of its run. On a level page it stands over the line.
        On an upright page it stands beside the line, on the side that
        the pin names are not on. It reads up the line, or from left to
        right when `Style.texts.upright_numbers` is "level".
        """
        st = self.st
        glyph = self.grid.glyphs[index]
        middle = -self._shared(index, line) / 2
        across = line * st.line_gap
        if glyph.parts:
            # The lines of a span are rows, as far apart as the rows are. A spare core of a
            # cable has pin "spare" on its line and no pin "in".
            sym = self.syms[index]
            pin = sym.pin("in", line) or sym.pin("spare", line)
            assert pin is not None
            across = pin.x if self.upright else pin.y
        if glyph.across:
            middle += sum(self._full(c) for c in range(glyph.column, glyph.column + line))
            across = 0.0
        if not self.upright:
            return Text(middle, across - st.label_gap, text, "number", "middle")
        right = st.texts.upright_pins == "left"
        if st.texts.upright_numbers == "level":
            # The middle of a text is about a third of its size above its baseline.
            y = middle + st.types["number"].size / 3
            if right:
                return Text(across + st.label_gap, y, text, "number", "start")
            return Text(across - st.label_gap, y, text, "number", "end")
        # A turned text reaches from its ascent left of its baseline to its descent right of it.
        tall = fonts.text_box(0, 0, "", "number", "middle", st, _UP)
        if right:
            return Text(across + st.label_gap - tall.x, middle, text, "number", "middle", _UP)
        x = across - st.label_gap - (tall.x + tall.w)
        return Text(x, middle, text, "number", "middle", _UP)

    def _stub_shapes(self, index: int, at: AtPort) -> list[Shape]:
        """Return the stub from pin *at*: the symbol's lead to the pin, the stub, and an earth mark."""
        sym = self.syms[index]
        stub, pin = sym.stub(at.pin), sym.pin(at.pin, at.line)
        assert stub is not None and pin is not None
        return [stub.lead, *symbols.stub_mark(pin, self.st)]

    # ── Sizes ──────────────────────────────────────────────────────────

    def _snap(self, x: float) -> float:
        return math.ceil(x / self.st.grid - 1e-9) * self.st.grid

    def _spans(
        self, index: int, laid: dict[int, list[_Laid]], numbers: bool
    ) -> list[tuple[float, float, float, float]]:
        """Return where the symbol and each text of glyph *index* start and end, along the rows and across them.

        With *numbers*, the wire numbers of the glyph count too.
        """
        boxes = [self.syms[index].box]
        for found in laid.get(index, ()):
            if numbers or not isinstance(self.entries[found.entry].at, AtLead):
                boxes += found.boxes
        return [self._aa(box) for box in boxes]

    def _fit(self, along: bool, laid: dict[int, list[_Laid]]) -> None:
        """Grow the columns, or the tracks, until each glyph's symbol, texts and wire numbers fit."""
        if along:
            self._fit_columns(laid)
            self._fit_numbers(laid)
        else:
            self._fit_tracks(laid)

    def _fit_columns(self, laid: dict[int, list[_Laid]]) -> None:
        """Grow the columns until the symbol and the texts of each glyph fit in the columns of the glyph.

        A glyph in one column reads no size, so the order of those glyphs
        changes nothing. A glyph over several columns reads the sizes of
        its columns. Those glyphs come after the others, from left to
        right.
        """
        pad = self.st.label_gap / 2
        glyphs = self.grid.glyphs
        single = [i for i, g in enumerate(glyphs) if len(_columns_of(g)) == 1]
        several = [i for i, g in enumerate(glyphs) if len(_columns_of(g)) > 1]
        several.sort(key=lambda i: (glyphs[i].column, glyphs[i].track, glyphs[i].lines))
        for index in (*single, *several):
            cols = _columns_of(glyphs[index])
            first, last = cols[0], cols[-1]
            spans = self._spans(index, laid, numbers=False)
            lo = min(a0 for a0, _, _, _ in spans)
            hi = max(a1 for _, a1, _, _ in spans)
            self.before[first] = max(self.before[first], self._snap(-lo - self.off[index] + pad))
            inner = self._reach(index)[1] - self.after[last]
            self.after[last] = max(self.after[last], self._snap(hi - inner + pad))

    def _fit_numbers(self, laid: dict[int, list[_Laid]]) -> None:
        """Grow the lead of each column until the run into each of its glyphs is long enough for the wire number.

        A run reads the sizes of the columns to its left, so the columns
        come from left to right. Every glyph of one column reads the same
        sizes, and the column grows once, by the most that any of them
        lacks.
        """
        st = self.st
        lacks: dict[int, list[tuple[int, int, float]]] = {}
        for index, glyph in enumerate(self.grid.glyphs):
            spans = self._spans(index, laid, numbers=False)
            for found in laid.get(index, ()):
                at = self.entries[found.entry].at
                if not isinstance(at, AtLead):
                    continue
                a0, a1, c0, c1 = self._aa(found.boxes[0])
                # A text of the glyph that reaches before its pin, beside the number.
                over = max([0.0, *(-b0 for b0, _, d0, d1 in spans if d0 < c1 and c0 < d1)])
                column = glyph.column + (at.line if glyph.across else 0)
                need = (a1 - a0) + 2 * st.label_gap + 2 * over
                lacks.setdefault(column, []).append((index, at.line, need))
        for column in sorted(lacks):
            short = max(need - self._shared(index, line) for index, line, need in lacks[column])
            if short > 0:
                self.before[column] += self._snap(short)

    def _fit_tracks(self, laid: dict[int, list[_Laid]]) -> None:
        """Grow the tracks until the symbol, the texts and the wire numbers of each glyph fit.

        Between two lines that stand one line gap apart, no track grows.
        What reaches past such lines gets its room before the first of
        them or after the last. No glyph reads a size here, so the order
        of the glyphs changes nothing.
        """
        gap = self.st.line_gap
        pad = self.st.row_clear / 2
        for index, glyph in enumerate(self.grid.glyphs):
            spans = self._spans(index, laid, numbers=True)
            rows = _tracks_of(glyph)
            first = rows[0]
            top, bottom = self._ends(first)[0], self._ends(rows[-1])[1]
            lo = min(c0 for _, _, c0, _ in spans)
            hi = max(c1 for _, _, _, c1 in spans)
            if not self.close[top]:
                need = self._snap(-lo - (first - top) * gap + pad)
                self.above[top] = max(self.above[top], need)
            if bottom + 1 == len(self.close) or not self.close[bottom + 1]:
                need = self._snap(hi - (bottom - first) * gap + pad)
                self.below[bottom] = max(self.below[bottom], need)
        self._fit_close(laid)

    def _fit_close(self, laid: dict[int, list[_Laid]]) -> None:
        """Set each track that stands close under another at the least pitch on the grid that its texts allow.

        Two things in one column, one on each track, need
        `Style.line_clear` between them when they stand over each other. So do
        each text and the line of the other track. A marking under its
        terminal then stands clearly nearer to it than to the terminal of the
        next track (decisions #237).
        """
        if not any(self.close):
            return
        st = self.st
        reach = self._line_boxes(laid)
        for t, close in enumerate(self.close):
            if not close:
                continue
            over, under = reach.get(t - 1, []), reach.get(t, [])
            need = max(
                [0.0, *(down for _, _, _, _, down in over), *(up for _, _, _, up, _ in under)]
            )
            for column, a0, a1, _, down in over:
                for other, b0, b1, up, _ in under:
                    if column == other and a0 < b1 and b0 < a1:
                        need = max(need, down + up)
            self.pitch[t] = max(self.grid.tracks[t].pitch, self._snap(need + st.line_clear))
        # The pins of one cable have one pitch, the most that any two of them need.
        for run in _runs(self.close):
            half = max(self.pitch[t] for t in run) / 2
            for t in run:
                self.pitch[t] = 2 * half
                self.below[t - 1] = max(self.below[t - 1], half)
                self.above[t] = max(self.above[t], half)

    def _line_boxes(
        self, laid: dict[int, list[_Laid]]
    ) -> dict[int, list[tuple[int, float, float, float, float]]]:
        """Return what stands at the line of each track: each text, and each shape of a symbol.

        Each is its column, where it starts and ends along the rows, and
        how far it reaches over the line and under it. A text that names
        no line of its glyph, such as a tag, and a shape over several
        lines, such as the outline of a capsule, reach over the first of
        the lines and under the last.
        """
        found: dict[int, list[tuple[int, float, float, float, float]]] = {}
        gap = self.st.line_gap
        for index, glyph in enumerate(self.grid.glyphs):
            rows = _tracks_of(glyph)
            end = len(rows) - 1
            # Each box, with the first and the last line that it stands at.
            boxes: list[tuple[Box, int, int]] = []
            for shape in self.syms[index].shapes:
                box = symbols.ink([shape], self.st)
                _, _, c0, c1 = self._aa(box)
                lines = [i for i in range(end + 1) if c0 <= i * gap <= c1]
                boxes.append((box, min(lines, default=0), max(lines, default=end)))
            for each in laid.get(index, ()):
                at = self.entries[each.entry].at
                lined = isinstance(at, AtLead) or (isinstance(at, AtSlot) and at.name == "pin")
                ends = (at.line, at.line) if lined and not glyph.across else (0, end)
                boxes += [(box, *ends) for box in each.boxes]
            for box, first, last in boxes:
                a0, a1, c0, c1 = self._aa(box)
                a0, a1 = a0 + self.off[index], a1 + self.off[index]
                up, down = first * gap - c0, c1 - last * gap
                found.setdefault(rows[first], []).append((glyph.column, a0, a1, up, 0.0))
                found.setdefault(rows[last], []).append((glyph.column, a0, a1, 0.0, down))
        return found

    def _starts(self, sizes: list[float], along: bool) -> list[float]:
        """Return where each band of *sizes* starts, from the corner of the room for the rows (`Frame.rows`).

        *along* says that the bands are the columns.
        """
        rows = Frame(self.st).rows
        at = rows.y if along == self.upright else rows.x
        found = []
        for size in sizes:
            found.append(at)
            at += size
        return found

    def _stretch(self) -> None:
        """Lengthen the run into the column where the rows end, so that it ends halfway along the page or further.

        The loads then stand at the return rail, with a long run before
        them, as on a drawing by hand.
        """
        st, end = self.st, self.grid.end
        if not any(g.column == end and not g.across for g in self.grid.glyphs):
            return
        sizes = [self._full(c) for c in range(self.grid.columns)]
        half = (st.page_height if self.upright else st.page_width) / 2
        short = half - (self._starts(sizes, True)[end] + sizes[end])
        if short > 0:
            self.before[end] += self._snap(short)

    def _rooms(self) -> None:
        """Give each track the room that the entries of its `AtRoom` anchor need, after its own."""
        st = self.st
        need: dict[int, float] = {}
        for entry in self.entries:
            if not isinstance(entry.at, AtRoom):
                continue
            size = st.types["note"].size
            if self.upright:
                wide = fonts.text_width(entry.text, "note", st) + st.label_gap
                need[entry.at.track] = max(need.get(entry.at.track, 0.0), wide)
            else:
                need[entry.at.track] = need.get(entry.at.track, 0.0) + size + st.text_gap
        for track, room in need.items():
            self.below[self._ends(track)[1]] += self._snap(room)

    # ── The page ───────────────────────────────────────────────────────

    def run(self) -> Placed:
        found = self.sized()
        problems = list(self.problems)
        for each in overlaps(found):
            if not each.tight:
                continue
            if each.over is not None:
                what = f'"{each.over.text}"'
            elif each.glyph is not None:
                what = f"the symbol of {self.grid.glyphs[each.glyph].text}"
            else:
                what = "a line"
            text = f'"{each.text.text}" stands on {what}: their lines are one line gap apart'
            problems.append(Problem("crowded", *self._cell(each.entry), text))
        return replace(found, problems=tuple(problems))

    def sized(self, limit: tuple[float, float] | None = None) -> Placed:
        """Return the page with a place for everything, before the texts that stand too close are found.

        With *limit*, raise `_Past` when the bands as they stand make a
        page wider or taller than *limit*. The bands are checked after the
        gaps and rooms that need no text, and again after the first phase.
        `size()` says why such a stop is exact.
        """
        st, grid = self.st, self.grid
        for t, track in enumerate(grid.tracks):
            # A further line of a glyph must stand where its symbol draws the pin. A block gap
            # above it would slant the line into the pin.
            if t > 0 and track.kind in ("head", "block") and not self.fixed[t]:
                self.above[t] += st.block_gap
        if self.upright:
            # A symbol on an upright path has its labels beside it.
            for glyph in grid.glyphs:
                t = glyph.track
                if glyph.kind not in NAME_KINDS and not self.fixed[t] and not self.close[t]:
                    self.above[t] = max(self.above[t], st.label_room)
        self._past(limit)
        # The bands that a line of text runs along come first, and each text wraps to them.
        self._fit(not self.upright, self._lay(wrapped=False))
        if self.upright:
            self._rooms()
        else:
            self._stretch()
        self._past(limit)
        sized = [list(a) for a in (self.before, self.body, self.after, self.above, self.below)]
        found = self._rest()
        first = found
        self.wide = self._free(found)
        while self.wide:
            self.before, self.body, self.after, self.above, self.below = (list(a) for a in sized)
            found = self._rest()
            # A text that got more room and then stands on something goes back to its own.
            bad = {
                index
                for each in overlaps(found)
                if not each.tight
                for index in (each.entry, each.other)
                if index in self.wide
            }
            if not bad:
                break
            self.wide = {i: room for i, room in self.wide.items() if i not in bad}
        else:
            found = first
        return found

    def _cell(self, index: int) -> tuple[int, int]:
        """Return the track and the column of the glyph that entry *index* hangs on, or (0, 0)."""
        at = self.entries[index].at
        if isinstance(at, AtSlot | AtPort | AtLead):
            glyph = self.grid.glyphs[at.glyph]
            return glyph.track, glyph.column
        return 0, 0

    def _rest(self) -> Placed:
        """Wrap each text, size the bands that no text runs along, and return the page."""
        self._fit(self.upright, self._lay(wrapped=True))
        if self.upright:
            self._stretch()
        else:
            self._rooms()
        return self._page()

    def _bands(self) -> tuple[tuple[Band, ...], tuple[Band, ...]]:
        """Return the columns and the tracks for the sizes that the bands have."""
        sizes = [self._full(c) for c in range(self.grid.columns)]
        columns = tuple(
            self._band(start, b, w, a)
            for start, b, w, a in zip(
                self._starts(sizes, True), self.before, self.body, self.after, strict=True
            )
        )
        sizes = [a + b for a, b in zip(self.above, self.below, strict=True)]
        tracks = tuple(
            self._band(start, a, 0.0, b)
            for start, a, b in zip(self._starts(sizes, False), self.above, self.below, strict=True)
        )
        return columns, tracks

    def _band(self, start: float, before: float, body: float, after: float) -> Band:
        """Return the band of these sizes at *start*, with each of its places on the grid."""
        on = self.st.on_grid
        at = start + before
        end = start + (before + body + after)
        return Band(on(start), on(at), on(at + body / 2), on(end), before, body, after)

    def _corner(self, columns: tuple[Band, ...], tracks: tuple[Band, ...]) -> tuple[float, float]:
        """Return where the last column and the last track end, on the page."""
        along = columns[-1].end if columns else 0.0
        across = tracks[-1].end if tracks else 0.0
        return (across, along) if self.upright else (along, across)

    def least(self) -> tuple[float, float]:
        """Return the width and the height of the page for the sizes that the bands have, with no text past them."""
        edge = self.st.margin + self.st.zone_band
        right, bottom = self._corner(*self._bands())
        return right + edge, bottom + edge

    def _past(self, limit: tuple[float, float] | None) -> None:
        """Raise `_Past` when the bands as they stand reach past *limit*."""
        if limit is not None:
            width, height = self.least()
            if width > limit[0] or height > limit[1]:
                raise _Past

    def _page(self) -> Placed:
        """Return the page for the sizes that the bands have."""
        st, grid = self.st, self.grid
        columns, tracks = self._bands()
        # A name over several columns has a line in the middle of each, and the box of a span
        # has a line on each of its rows.
        kept = self.syms
        self.syms = list(kept)
        for index, glyph in enumerate(grid.glyphs):
            if glyph.kind in NAME_KINDS and glyph.across and glyph.lines > 1:
                first = columns[glyph.column].mid
                ends = tuple((columns[c].mid - first, 0.0) for c in _columns_of(glyph))
                self.syms[index] = self._symbol(glyph, ends)
            elif glyph.parts:
                first = tracks[glyph.track].at
                ys = tuple(tracks[t].at - first for t in _tracks_of(glyph))
                self.syms[index] = spread(glyph, ys, st, self.upright)
                if index in self.of:
                    self.syms[index] = self._cleared(index)
        laid = self._lay(wrapped=True)
        found = Placed(grid, self.entries, self.upright, st, columns, tracks, (), (), 0.0, 0.0)
        placed: list[symbols.Symbol] = []
        puts: dict[int, Put] = {}
        leads: dict[tuple[int, int], tuple[float, float]] = {}
        for index, glyph in enumerate(grid.glyphs):
            x, y = found.xy(columns[glyph.column].at + self.off[index], tracks[glyph.track].at)
            placed.append(symbols.place(self.syms[index], x, y, st))
            for line in range(glyph.lines):
                lead = self._lead(index, line)
                leads[index, line] = (lead.x + x, lead.y + y)
            for each in laid.get(index, ()):
                puts[each.entry] = Put(
                    each.entry,
                    tuple(replace(t, x=t.x + x, y=t.y + y) for t in each.texts),
                    tuple(symbols.move(s, x, y) for s in each.shapes),
                )
        self.syms = kept
        found = replace(found, glyphs=tuple(placed), stubs=dict(self.stubs), leads=leads)
        for index, entry in enumerate(self.entries):
            if index not in puts:
                puts[index] = self._put(found, index, entry)
        right, bottom = self._corner(columns, tracks)
        for put in puts.values():
            for text in put.texts:
                box = fonts.box(text, st)
                right, bottom = max(right, box.x + box.w), max(bottom, box.y + box.h)
        edge = st.margin + st.zone_band
        return replace(
            found,
            puts=tuple(puts[i] for i in sorted(puts)),
            width=right + edge,
            height=bottom + edge,
        )

    def _put(self, found: Placed, index: int, entry: Entry) -> Put:
        """Return entry *index*, which hangs on a cell, on the room after a track or on the end of a track."""
        st = self.st
        at = entry.at
        size = st.types["note"].size
        step = size + st.text_gap
        # The entries of one anchor stand one under the other, in the order of the list.
        nth = sum(1 for other in self.entries[:index] if other.at == at)
        x, y = found.at(at)
        match at:
            case AtCell():
                if entry.to is not None:
                    return Put(index, (), (Line(x, y, *found.at(entry.to), "link"),))
                return Put(index, (Text(x, y, entry.text, "note", "middle"),))
            case AtRoom():
                if self.upright:
                    x -= st.label_gap / 2 + fonts.text_width(entry.text, "note", st)
                    return Put(index, (Text(x, y + size + nth * step, entry.text, "note"),))
                rooms = sum(1 for other in self.entries if other.at == at)
                y -= (rooms - 1 - nth) * step + st.text_gap
                return Put(index, (Text(x, y, entry.text, "note"),))
            case AtEnd():
                y += (size if self.upright else size / 3) + nth * step
                return Put(index, (Text(x + st.label_gap, y, entry.text, "note"),))
            case AtSlot() | AtPort() | AtLead():
                raise LookupError(f"{at}: no entry of layer {entry.layer!r} can hang there")
            case _:
                assert_never(at)

    # ── The free room beside a glyph ───────────────────────────────────

    def _free(self, found: Placed) -> dict[int, float]:
        """Return the width that each text which wrapped on *found* may take, by the index of its entry.

        The text may reach as far as the nearest symbol, line or text on
        each side that stands beside its lines, less `Style.label_gap`.
        Towards a glyph whose text wraps too, it may reach to the middle
        of the gap between the bands of the two glyphs. The result holds
        only the texts that get more room than their own bands give.
        """
        st, grid = self.st, self.grid
        wrapped = [
            (put, at)
            for put in found.puts
            if self.entries[put.entry].wrap
            and len(put.texts) >= 2
            and isinstance(at := self.entries[put.entry].at, AtSlot)
        ]
        if not wrapped:
            return {}
        bands = found.tracks if self.upright else found.columns

        def own(index: int) -> tuple[float, float]:
            """Return where the bands of glyph *index* start and end, along a line of text."""
            glyph = grid.glyphs[index]
            held = _tracks_of(glyph) if self.upright else _columns_of(glyph)
            return bands[held[0]].start, bands[held[-1]].end

        # Each thing that a text must stay clear of: its box, and the entry that prints it.
        things: list[tuple[Box, int | None]] = [(sym.box, None) for sym in found.glyphs]
        first = {put.entry: put.texts[0] for put in found.puts if put.texts}
        for (track, column), cell in grid.cells.items():
            mx, my = found.middle(track, column)
            for side in SIDES:
                if side in cell.sides:
                    sx, sy = found.side(track, column, side)
                    box = Box(min(sx, mx), min(sy, my), abs(sx - mx), abs(sy - my))
                    things.append((box, None))
        for put in found.puts:
            if put.texts:
                things.append((_around(put.texts, st), put.entry))
            if put.shapes:
                things.append((symbols.ink(list(put.shapes), st), put.entry))
        wide: dict[int, float] = {}
        for put, at in wrapped:
            block = _around(put.texts, st)
            mine = own(at.glyph)
            left, right = bands[0].start, bands[-1].end
            for box, index in things:
                if not (box.y < block.y + block.h and block.y < box.y + box.h):
                    continue
                other = None if index is None else self.entries[index]
                if other is not None and getattr(other.at, "glyph", None) == at.glyph:
                    continue
                if other is not None and other.wrap and isinstance(other.at, AtSlot):
                    # The two texts share the room between them. Two centred texts meet
                    # halfway between their middles, and any others halfway between the
                    # bands of their glyphs.
                    assert index is not None
                    a, b = mine, own(other.at.glyph)
                    here, there = first[put.entry], first[index]
                    if here.anchor == there.anchor == "middle" and here.x != there.x:
                        a, b = (here.x, here.x), (there.x, there.x)
                    if b[1] <= a[0]:
                        left = max(left, (b[1] + a[0]) / 2)
                    elif b[0] >= a[1]:
                        right = min(right, (b[0] + a[1]) / 2)
                if box.x + box.w <= block.x + 0.01:
                    left = max(left, box.x + box.w)
                elif box.x >= block.x + block.w - 0.01:
                    right = min(right, box.x)
            text = put.texts[0]
            before, after = text.x - left - st.label_gap, right - text.x - st.label_gap
            room = {"start": after, "end": before, "middle": 2 * min(before, after)}[text.anchor]
            if room > self._room(at.glyph, self._slot(at)) + 0.01:
                wide[put.entry] = room
        return wide
