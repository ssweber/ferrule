"""Give each column, each track and each layer entry of a grid a place on the page.

`place(grid, entries, style)` returns a `Placed`. It changes no cell. The
code measures the bands along the lines and across them. A column is a
band along the lines, and a track is a band across them. `Style.circuits`
says which way the lines run. It is a `Flow` (`ferrule.flow`), and it turns
a place along and across into x and y. The code here asks the flow for x
and y, and it never asks which way the page runs.

Every text of a level page reads from left to right. On an upright page, a
text about a line reads up the line, and a text about a part stays level. A
style can turn the names of the pins too. So two things about texts depend on
the flow, and the code here looks both of them up:

- Where a label stands beside its line. `ferrule.labels.labels_of()` returns the
  rules.
- Which bands a line of text gets its width from. Those are the bands that
  stand side by side on the page (`Flow.xy`).

Placement runs in this order:

1. Size the bands that stand side by side. A band gets room for its widest
   symbol, for the wire number on each run of line, and for the longest
   word of each text. A text that may not wrap counts as one word.
2. Wrap each text that may wrap to the room that its glyph has in those
   bands. So a band grows only for a single long word.
3. Size the stacked bands from the wrapped texts (`Flow.xy`). On a
   level page that is the room under each row. On an upright page the
   lines of a text run down beside the symbol, so they lengthen its
   column.
4. Find the place of every anchor: move each symbol to its cell, and each
   text to its slot.

A text that wrapped then gets the free room beside its glyph: up to the
nearest symbol, line or text on either side, and no further than half of
the gap to a neighbor whose text wraps too. Steps 2 to 4 run once more
with that room. A text that then stands on something goes back to the
room of its own bands, and the steps run again.

The steps settle the width of each text beside a symbol before a box around a
location gets its sides. A page with such a box goes through the steps without
its boxes first, and each of these texts keeps the width that it has then. Then
the steps run with the boxes. In step 1, the bands grow until no side takes the
room of a text (`_Placer._part`). A text can still get wider there, when the
boxes leave more free room. Two texts can get narrower:

- A box can move something else to where a text stands, such as a wire number.
  That text goes back to the room of its own bands (`_Placer._settled`).
- A comment takes the room that the columns leave, and a box is part of a column.

Then the wire numbers of the page move along their runs, so that they stand
in few places (`ferrule.grid.numbers`). The mark of a wire moves with its
number, and nothing else moves.

Last comes the mark of each mechanical interlock, between things that have
their place (`ferrule.grid.links`). It moves nothing. A description that
stands between the two contactors gets no free room beside its glyph, so it
can take more lines.

No page depends on the order of the glyphs or of the cells of the grid.
The sizes grow in phases, and a phase reads only sizes that an earlier
phase finished:

- The symbols, from the names of their pins. A box, a stub and the gap
  between two lines of a symbol read no size of a band.
- The columns, from symbols and texts. A glyph in one column reads no
  size. A glyph over several columns reads the sizes of its columns, so
  those glyphs come last, from left to right.
- The bands beside a box around a location, from the first band to the last
  (`_Placer._part`).
- The columns, from wire numbers. A run reads the sizes of the columns to
  its left, so the columns come from left to right. A column grows once,
  by the most that any run into it lacks.
- The tracks. A glyph reads no size there.
- The free room. It reads the page that the earlier phases gave, and
  it changes no size of a band that stands side by side with others.

A column has a lead before its body and a lead after it. The body is as
wide as the widest symbol of the column. An upright line runs through the
middle of the body, and a column that holds only such lines has no body.
A column where lines only pass along the rows has no width. A track has
room before its line and room after it.

The last run of each row is long, so the loads stand in line at the
return rail. In a style with a foot rail (`Style.foot`), the return
rail stands at one place on every page. Contact lists, comments and the
names of the outputs of a load, such as X1 of a transformer, stand in the
band past it. The rail of a page stands elsewhere when the page's circuits,
or its lists and comments, are too long for that place (`_Placer._stretch`).
In any other style, the column where the rows end stands halfway along
the page or further. A wire number gets its room at the middle of its run:
the straight line into a glyph, back to the pin, the corner or the hop
where it starts. The numbers of the lines of one glyph stand one over
the other, at the middle of the shortest of those runs. They stay one over
the other when the numbers of the page line up.
An arrow to another sheet stands in the column of the loads too. Where
`Labels.arrow_over_text` is True, it ends early, and its text stands
between the arrow and the loads (`_Placer._raise_arrows`).
The mark of a wire is a slash with words beside it. It stands between the
number and the pin where the line ends, clear of both, and a mark on the
line out of a part stands just past the part's pin (`_Placer._marks`).

The contact list of a coil (`ferrule.grid.lists`) stands past the last
column, at the track of the coil. It takes room in both directions, so the
cut of a sheet counts it:

- Across the lines, the tracks grow until each list ends before the line of
  the next track and before the next list (`_fit_past`). No text of a row
  stands past the last column, so a list can use the room beside the texts
  of the rows around it.
- Along the lines, the page keeps a tail past its last column, as long as
  its longest list. The return rail moves back for the tail when the room
  past the rail is shorter (`_stretch`).

The texts of `comment()` (`ferrule.grid.comments`) take their room in the
same way. They stand past the lists, clear of the longest one, and
`_fit_past` keeps them clear of each other. So the lists and the comments
of a page never share a place. When `Style.comments` is "start", the
comments stand before the first column, and the columns start past them
(`_ahead`).

A comment breaks into lines when the bands that stand side by side have
their sizes, as any text that wraps does (`_wrap_comments`):

- In a column beside the rows, the comments of a page share one width. It
  is the room that the columns and the lists leave, and at most
  `Style.comment_width`.
- In a band under the rows, each comment ends halfway to the next path on
  either side (`_around_tracks`). The branches of a row are one path with
  it. The band is as deep as the deepest comment of the page.

A page with no comment has neither the column nor the band.

A list of references breaks into lines too, between two references. The
bands leave it the width of `ferrule.fonts.narrowest()`, which has a limit
for a list of any length. The list then uses the free room beside its glyph, up
to the end of the paper, so a list that has room stays on one line.

`Style.labels` sets where three texts stand, and `Style.text` which of them
read along their line. On an upright page a wire
number is turned to read up its line, and it stands on the side of the
line that the pin names are not on. A turned text is a `Text` with an
angle, and `fonts.box()` returns its box on the page. The placement
sizes the bands from that box, and `overlaps()` checks it. `ferrule.svg`
draws the text at the same angle.

One rule gives each text its room, on both pages. It
lays out the texts and measures each one in the type of its own role.
From their boxes it works out three sizes:

- The gap between two lines (`_Placer._apart`). Two lines of one glyph
  stand `Style.line_gap` apart, and so do the tracks of kind "line". The
  gap grows on the grid when a text that names one of the lines would
  reach the other line, or a name or a symbol there. A line that has no
  cell in the column of the text does not count. The lines of one
  symbol stand evenly apart. Two other lines share no gap, so a long name
  moves only the lines that it stands between.
- The size of a box, which holds the names of its pins (`_Placer._look`).
- The length of a stub, which ends past the name of its pin
  (`_Placer._look` too).

A symbol with such a size is drawn in a style of its own
(`ferrule.grid.symbol.roomy`). So the function that draws it knows nothing
of the texts.

The gap before such a line grows for one other text: a name of several
lines, such as an `as` name. It grows only when the name would come too close
to something else at its place (`_Placer._apart_from_names`).
A tag and a description belong to a whole symbol, and they get their room
before the first of the lines or after the last.

`overlaps()` then checks the page. `_spaced()` places the page again with a
wider gap between two such lines until `overlaps()` finds nothing that a
wider gap can part. The cut measures each page the same way (`size`), so the
printed page has the size that the cut found. `place()` records a "crowded"
problem for every overlap that is left. Such an overlap is a bug in the
placement, and the tests fail on it.

The free pins of a ZIPLink cable stand close under each other, on tracks
of kind "close". The row of a ground wire stands on such a track too, under
the symbol that its line runs up to. The pitch of a close track is the
least one on the grid that keeps what stands at the track and over it
`Style.line_clear` apart (`_fit_close`). `pitched()` reads the pitch from
the whole sheet before the cut, so a cable has one pitch on all its pages
(`Track.pitch`). The first of the pins and the last have the room of any
row on their other side.

The box around the devices of a location (`ferrule.grid.locations`) stands
`Style.line_clear` past everything that its symbols print, with the name of the
location in its top left corner. The name takes room only over what stands
under it (`_Placer._first_sides`). The sides stand in the first and the last
column of the box, and in its first and last track. `_Placer._fit_boxes_along`
and `_Placer._fit_boxes_across` place the sides, and grow those columns and
tracks for them. The number of a wire that crosses a side stands outside the
box. The number of a wire between two symbols of the box stands inside it.
`overlaps()` counts the sides as lines.

No layer states a place. An entry names an anchor (`ferrule.grid.layers`),
and the anchor is a slot or a pin of a symbol (`ferrule.symbols`), or a
lead, a cell, the room after a track, the contact list of a coil or the
comments of a track, which this module finds. `Placed.at()` returns the place
of any anchor. `place()` raises `LookupError` for an anchor that the page does not have, such as
a slot that the glyph's symbol lacks. It raises `LookupError` too for a
glyph whose symbol the set of the style does not list. The build gives
every part a listed symbol, so only a grid made by hand can hold one.
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from copy import copy
from dataclasses import dataclass, field, replace
from itertools import accumulate, pairwise
from typing import Literal, assert_never

from ferrule import fonts, symbols
from ferrule.flow import Flow
from ferrule.frame import Frame
from ferrule.grid.cells import (
    CUT_KINDS,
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
from ferrule.grid.comments import lay_comments, narrowest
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
    OnGlyph,
)
from ferrule.grid.links import linked
from ferrule.grid.lists import Listed, Row, column_widths, lay_list
from ferrule.grid.numbers import lined_up
from ferrule.grid.symbol import name_mark, over_text, roomy, spread, symbol
from ferrule.labels import labels_of
from ferrule.scene import TOUCH, Box, Line, Polyline, Rect, Shape, Text, struck
from ferrule.scene import Anchor as TextAnchor
from ferrule.style import Style

# A placed page may reach this far past its room, in points, so that a sum of sizes that
# rounds up moves no cut.
_SLACK = 0.01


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


@dataclass(frozen=True)
class Overlap:
    """A text of a placed page that stands on another text, on a symbol or its stub, or on a line, or too close to it.

    `over` is the other text, or None. `glyph` is the index of the glyph
    whose symbol or stub the text stands on, or None. When both are set,
    the text stands on a letter that the symbol draws, such as the "M" of a
    motor. `wire` is the track and the column of the cell whose line the
    text stands on, or None.
    `entry` is the index of the entry that prints `text`, and `other` the
    index of the entry that prints `over`. `touches` is False when paper
    shows between the two, but less of it than the clear gap
    (`ferrule.fonts.clear`). `lacks` holds each track between the lines of the
    two, with the points that the gap before it lacks. It is empty when no
    wider gap parts the two (`_spaced`).
    """

    text: Text
    over: Text | None
    glyph: int | None
    entry: int
    other: int | None = None
    wire: tuple[int, int] | None = None
    touches: bool = True
    lacks: Mapping[int, float] = field(default_factory=dict)


def place(grid: Grid, entries: tuple[Entry, ...], style: Style, room: Box | None = None) -> Placed:
    """Return *grid* and *entries* with a place for each column, each track, each glyph and each entry.

    *room* is the room for the rows of the page. Without it, the page has
    no figures (`ferrule.frame.Frame.room`).

    Raise `LookupError` when an entry names an anchor that the page does
    not have.
    """
    placer, page = _fitting(grid, tuple(entries), style, room)
    assert page is not None
    found = _linked(_numbered(page))
    return replace(found, problems=(*placer.problems, *_crowded(found)))


def pitched(grid: Grid, entries: tuple[Entry, ...], style: Style) -> Grid:
    """Return *grid* with the pitch of each track that stands a fixed space or close under another (`Track.pitch`).

    *grid* is a whole sheet. A page that a cut makes of it can hold only
    the cores of the free pins of a cable, or only the module's terminals.
    The texts on that page would then give a pitch of its own, so the
    pitch comes from the sheet before the cut. The
    cut tries many pages, and none of them measures these tracks again.
    """
    placer = _Placer(grid, tuple(entries), style)
    if any(placer.close):
        placer.sized()
    return placer.pitched()


def size(
    grid: Grid,
    entries: tuple[Entry, ...],
    style: Style,
    room: Box | None = None,
    quick: bool = False,
) -> tuple[float, float]:
    """Return the width and the height of the page that `place()` returns for the same arguments.

    With *quick*, the placement stops as soon as the page reaches past
    *room* (`past`), and this function returns the size of the page for the
    bands as they stand. That size is past the room on one side and no
    larger than the whole page on either side. So the whole page is past
    the room too, but the size on the other side says nothing. A page that
    stays inside the room at each check is placed to the end, and its size
    is exact.

    The stop is exact because the bands only grow. After
    `_Placer.__init__` sets them, every write to the sizes of the columns
    and the tracks is a `max()` or adds an amount that is not negative. Each
    round of `_spaced()` starts with gaps that are no narrower.
    The loop over the free room sets them back only to the sizes that
    they have after the last check. The sizes start again once for the boxes
    around locations (`_Placer.sized`). The placement without the boxes stops
    only on sizes from before any text of a symbol wraps, and the boxes only
    add to those sizes. A comment of a level page has wrapped by then. A box
    can make it narrower, but a comment reaches past the room only when its
    widest word does. The corner of the page sums the same
    sizes in the same order, and a sum of floats does not shrink when a
    term grows. The width and the height of the whole page are that
    corner, or a text past it, plus the same edge.
    """
    return _Placer.extent(*_fitting(grid, tuple(entries), style, room, quick))


def _fitting(
    grid: Grid, entries: tuple[Entry, ...], style: Style, room: Box | None, quick: bool = False
) -> tuple[_Placer, Placed | None]:
    """Return the page and its placer, or None for a page that a *quick* placement found past its room.

    The text under each arrow stands before the loads. It stands beside the
    loads only when the page is too long with the text before them, and fits
    with the text beside them. The lines then stand further apart.
    """
    placer, page = _spaced(grid, entries, style, room, quick)
    if placer.raised and past(placer.extent(page), placer.room, style)[0]:
        other, beside = _spaced(grid, entries, style, room, quick, beside=True)
        if not past(other.extent(beside), other.room, style)[0]:
            return other, beside
    return placer, page


def _spaced(
    grid: Grid,
    entries: tuple[Entry, ...],
    style: Style,
    room: Box | None,
    quick: bool,
    beside: bool = False,
) -> tuple[_Placer, Placed | None]:
    """Place the page with a gap between two close lines that keeps apart what stands there.

    Each round places the page and widens each gap by what `overlaps()`
    says that it lacks. The last round finds nothing that a wider gap can
    part. The rounds end, because no gap gets narrower, and a text or a
    symbol reaches only so far from its line. Once the gap between two lines
    is wider than that, nothing at one line meets anything at the other.

    The composer starts each row after the part beside it, so on nearly
    every page the first round finds nothing. The rounds are for the page
    where that rule leaves something out.
    """
    while True:
        placer = _Placer(grid, entries, style, room, beside)
        try:
            page = placer.sized(quick)
        except _Past:
            return placer, None
        # A wider gap brings no page back inside its room, so a quick question needs no more rounds.
        over = quick and any(past(placer.extent(page), placer.room, style))
        lacks = {} if over else placer.lacks(page)
        if not lacks:
            return placer, page
        tracks = enumerate(placer.pitched().tracks)
        grid = replace(
            grid,
            tracks=tuple(replace(track, pitch=lacks.get(t, track.pitch)) for t, track in tracks),
        )


def past(size: tuple[float, float], room: Box, style: Style) -> tuple[bool, bool]:
    """Return whether a page of *size* reaches past *room* along its lines, and whether it does across them.

    *size* is the width and the height that `size()` returns. They count
    the margin and the zone band past the ink of the page.
    """
    edge = style.margin + style.zone_band + _SLACK
    _, along, _, across = style.circuits.spans(room)
    width, height = size
    flow = style.circuits
    return flow.along(width, height) > along + edge, flow.across(width, height) > across + edge


class _Past(Exception):
    """The page reaches past its room before the sizes of `size()` are done."""


_SHELF = 24.0
"""The height of a shelf of `_shelved`, in points: about two lines of text."""


def overlaps(placed: Placed, own_ink: bool = True) -> list[Overlap]:
    """Return each text of *placed* that stands on another text, on the ink of a symbol or on a line, or too close to it.

    A text needs the paper of `ferrule.fonts.clear()` to itself.

    The ink of another glyph is the box of its symbol, the box of its
    stub and the box of each picture of its contact list. A text can stand
    inside the box of its own symbol, such as the name of a pin of a PLC.
    So only the strokes of that glyph (`ferrule.scene.struck`) and the
    letters in it count for the text. The lines are those of `wires()` and the
    sides of the boxes around locations. A text may stand on none of them, not
    even on a line of its own glyph.

    A wider gap parts two things that stand at two lines when each track
    between those lines is a fixed one or a close one. `Overlap.lacks`
    says how much wider. Every other track has its room already. No gap
    parts a text from the ink of its own symbol, and without *own_ink* the
    function does not look there.
    """
    st = placed.style
    grid = placed.grid
    tied = [a or b for a, b in zip(fixed_tracks(grid), close_tracks(grid), strict=True)]

    def lines(index: int) -> tuple[int | None, range]:
        """Return the glyph of entry *index* and the tracks of the lines that it stands at."""
        at = placed.entries[index].at
        if not isinstance(at, OnGlyph):
            return None, range(0)
        glyph = grid.glyphs[at.glyph]
        rows, line = _tracks_of(glyph), _line_of(grid, at)
        return at.glyph, rows if line is None else rows[line : line + 1]

    def nearest(rows: range, box: Box) -> int:
        """Return the track of *rows* whose line is nearest to the middle of *box*."""
        _, _, over, under = placed.flow.spans(box)
        return min(rows, key=lambda t: abs(2 * placed.tracks[t].at - over - under))

    def lacks(
        one: range, box: Box, two: range, other: Box, symbol: bool = False
    ) -> dict[int, float]:
        """Return `Overlap.lacks` for *box*, a text with the tracks *one*, and *other*, a thing with the tracks *two*.

        A text stands at the nearest of its tracks. A *symbol* stands at all
        of its tracks, so the one that counts is the nearest to the text. The
        gaps between the two tracks share what the two things lack.
        """
        if not one or not two:
            return {}
        a = nearest(one, box)
        b = min(max(a, two[0]), two[-1]) if symbol else nearest(two, other)
        (_, _, a0, a1), (_, _, b0, b1) = placed.flow.spans(box), placed.flow.spans(other)
        between = range(min(a, b) + 1, max(a, b) + 1)
        if not all(tied[t] for t in between):
            return {}
        return dict.fromkeys(between, (a1 - b0 if a < b else b1 - a0) / max(len(between), 1))

    texts = [
        (text, fonts.ink(text, st), fonts.clear(text, st), put.entry)
        for put in placed.puts
        for text in put.texts
    ]
    # The paper of all the lines of each entry, because they make room as one.
    whole = {
        put.entry: _whole([fonts.clear(text, st) for text in put.texts])
        for put in placed.puts
        if put.texts
    }
    inks = [(sym.box, index) for index, sym in enumerate(placed.glyphs)]
    own = {index: list(sym.shapes) for index, sym in enumerate(placed.glyphs)}
    # The letters that a symbol draws in its ink, such as the "M" of a motor.
    letters = {
        index: [(s, fonts.box(s, st)) for s in sym.shapes if isinstance(s, Text)]
        for index, sym in enumerate(placed.glyphs)
    }

    def letter_in(glyph: int, by: Box) -> Text | None:
        """Return the first letter in the ink of *glyph* that *by* meets, or None."""
        return next((each for each, at in letters[glyph] if by.meets(at)), None)

    for put in placed.puts:
        entry = placed.entries[put.entry]
        if put.shapes and isinstance(entry.at, AtPort | AtWire | AtList):
            inks.append((symbols.ink(list(put.shapes), st), entry.at.glyph))
            own[entry.at.glyph] += put.shapes
    found: list[Overlap] = []
    beside = _shelved([box for _, box, _, _ in texts])
    for k, (a, box, room, first) in enumerate(texts):
        for b, other, _, second in (texts[i] for i in beside(room) if i > k):
            touches = box.meets(other)
            lack = lacks(lines(first)[1], whole[first], lines(second)[1], whole[second])
            found.append(Overlap(a, b, None, first, second, None, touches, lack))
    drawn = [(line, at, range(at[0], at[0] + 1)) for line, _, at in wires(placed)]
    for put in placed.puts:
        if isinstance(at := placed.entries[put.entry].at, AtBox):
            first = grid.glyphs[at.glyphs[0]]
            for side in _sides(symbols.ink(list(put.shapes), st)):
                drawn.append((side, (first.track, first.column), range(0)))
    inked, lined = _shelved([box for box, _ in inks]), _shelved([line for line, _, _ in drawn])
    for text, box, room, index in texts:
        glyph, one = lines(index)
        done: set[int] = set()
        for other, owner in (inks[i] for i in inked(room)):
            if owner != glyph:
                lack = lacks(one, whole[index], _tracks_of(grid.glyphs[owner]), other, symbol=True)
                touches = box.meets(other)
                letter = letter_in(owner, box if touches else room)
                found.append(Overlap(text, letter, owner, index, None, None, touches, lack))
            elif own_ink and owner not in done:
                touches = letter_in(owner, box) is not None or struck(own[owner], box)
                letter = letter_in(owner, box if touches else room)
                if touches or letter or struck(own[owner], room):
                    done.add(owner)
                    found.append(Overlap(text, letter, owner, index, touches=touches))
        # One overlap for a text, whatever number of lines it stands on.
        near = [drawn[i] for i in lined(room)]
        if near:
            touches = any(box.meets(line) for line, _, _ in near)
            # A line across the rows can run past the text. No gap parts those two.
            each = [lacks(one, whole[index], at, line) for line, _, at in near]
            lack = max(each, key=lambda lack: sum(lack.values())) if all(each) else {}
            found.append(Overlap(text, None, None, index, None, near[0][1], touches, lack))
    return found


def _shelved(boxes: Sequence[Box]) -> Callable[[Box], list[int]]:
    """Return a function that lists which of *boxes* a box meets, by index and in order.

    Each box lies on the shelves of the page that it reaches over, so a
    question looks at the few boxes that are near.
    """
    shelves: dict[int, list[int]] = {}

    def reach(box: Box) -> range:
        return range(math.floor(box.y / _SHELF), math.floor((box.y + box.h) / _SHELF) + 1)

    for index, box in enumerate(boxes):
        for shelf in reach(box):
            shelves.setdefault(shelf, []).append(index)

    def met(by: Box) -> list[int]:
        near = {index for shelf in reach(by) for index in shelves.get(shelf, ())}
        return sorted(index for index in near if by.meets(boxes[index]))

    return met


def _crowded(placed: Placed) -> list[Problem]:
    """Return a problem for each overlap of *placed*, which quotes the texts that the page prints.

    A mechanical interlock whose mark has no room is a problem too (`ferrule.grid.links`).
    """
    found: list[Problem] = []
    for each in overlaps(placed):
        parts = [f'"{each.over.text}"'] if each.over is not None else []
        if each.glyph is not None:
            parts.append(f"the symbol of {placed.grid.glyphs[each.glyph].text}")
        way = fonts.stands(each.touches)
        text = f'"{each.text.text}" {way} {" in ".join(parts) or "a line"}'
        found.append(Problem("crowded", *_cell(placed, each.entry), text))
    found += [
        _unshown(placed, placed.entries[put.entry])
        for put in placed.puts
        if placed.entries[put.entry].layer == "links" and not put.shapes
    ]
    return found


def _unshown(placed: Placed, entry: Entry) -> Problem:
    """Return the problem of a mechanical interlock whose mark, the link *entry*, has no room."""
    cells = [at for at in (entry.at, entry.to) if isinstance(at, AtCell)]
    ends = [placed.grid.cells[at.track, at.column].glyph for at in cells]
    glyphs = {index: placed.grid.glyphs[index].text for index in ends if index is not None}
    first, last = (placed.flow.spans(placed.glyphs[index].box) for index in glyphs)
    # The description of one of the two stands between them.
    between = [
        glyphs[at.glyph]
        for put in placed.puts
        if placed.entries[put.entry].wrap and put.texts
        if isinstance(at := placed.entries[put.entry].at, AtSlot) and at.glyph in glyphs
        if first[2] < placed.flow.spans(_around(put.texts, placed.style))[2] < last[2]
    ]
    hint = "leave more room between the two, such as with shorter texts"
    if between:
        hint = f"shorten the description of {between[0]}, or leave it out"
    text = (
        f"the mechanical interlock of {' and '.join(glyphs.values())} is not shown, because the "
        "texts between the two leave its line no room"
    )
    return Problem("crowded", cells[0].track, cells[0].column, text, hint)


def _linked(placed: Placed) -> Placed:
    """Return *placed* with the mark of each mechanical interlock on it."""
    if not any(entry.layer == "links" for entry in placed.entries):
        return placed
    return linked(placed, [box for box, _, _ in wires(placed)])


def _numbered(placed: Placed) -> Placed:
    """Return *placed* with its wire numbers in few places along the lines (`ferrule.grid.numbers`).

    A number that crowds something after its move goes back, and the others
    line up again.
    """
    lines = [box for box, _, _ in wires(placed)]
    for put in placed.puts:
        if isinstance(placed.entries[put.entry].at, AtBox):
            lines += _sides(symbols.ink(list(put.shapes), placed.style))
    stay: set[int] = set()
    while True:
        found = lined_up(placed, lines, stay)
        # The glyph of each number and each mark that moved, by its entry.
        moved = {
            now.entry: at.glyph
            for was, now in zip(placed.puts, found.puts, strict=True)
            if now != was and isinstance(at := placed.entries[now.entry].at, OnGlyph)
        }
        near = {
            glyph
            for each in overlaps(found)
            for glyph in (moved.get(each.entry), moved.get(each.other), each.glyph)
        }
        crowded = {glyph for glyph in moved.values() if glyph in near}
        if not crowded:
            return found
        stay |= crowded


def _cell(placed: Placed, index: int) -> tuple[int, int]:
    """Return the track and the column of the glyph that entry *index* hangs on, or (0, 0).

    A comment hangs on no glyph, and it returns its track.
    """
    at = placed.entries[index].at
    if isinstance(at, OnGlyph | AtList):
        glyph = placed.grid.glyphs[at.glyph]
        return glyph.track, glyph.column
    return (at.track, 0) if isinstance(at, AtComment) else (0, 0)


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


def _sides(box: Box) -> list[Box]:
    """Return the four sides of *box*, each as a box with no width or no height."""
    right, bottom = box.x + box.w, box.y + box.h
    return [
        Box(box.x, box.y, box.w, 0.0),
        Box(box.x, bottom, box.w, 0.0),
        Box(box.x, box.y, 0.0, box.h),
        Box(right, box.y, 0.0, box.h),
    ]


def reworded(placed: Placed, entries: Mapping[int, Entry]) -> Placed:
    """Return *placed* with each entry of *entries* in the place of the entry of its index.

    A reference names a place on a page, so its text is known only when
    every page is placed. `place()` takes a stand-in that is as wide as
    the widest text that the entry can print, and this function puts the
    entry there. The new entry hangs on the anchor of the stand-in. Its
    text and its mark can differ, and they take the place and the
    alignment of the stand-in. An entry with no text prints nothing. Only a
    line of a contact list still prints its pins and its picture then. No
    band changes its size. A turned text stays turned. The new text of a
    stand-in that may wrap breaks into lines no wider than the widest line of
    the stand-in. Raise `ValueError` for any other stand-in that printed
    more than one line, and for a mark on a turned text. Raise
    `AssertionError` for a new text that needs more lines than the stand-in.

    The problems of the page quote the new texts. A new text is no wider
    than its stand-in, so a page with no problem gets none. A stand-in can
    stand on something that the narrower new text doesn't reach. That
    problem goes away.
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
        held[put.entry] = new = replace(new, wrap=old.wrap)
        # The pins and the picture of a line of a contact list stay.
        kept = [t for t in put.texts if old.contact is not None and t.role != "xref"]
        shapes = [] if old.contact is None else [*put.shapes]
        stood = put.texts[len(kept) :]
        if not stood:
            continue
        if len(stood) > 1 and not old.wrap:
            raise ValueError(f"{old.at}: only an entry of one line can get another text")
        if new.mark is not None and stood[0].angle:
            raise ValueError(f"{old.at}: a turned text takes no mark")
        lines = (new.text,) if new.text else ()
        if new.wrap and new.text:
            wide = max(fonts.text_width(t.text, t.role, st) for t in stood) + _SLACK
            lines = fonts.wrapped(new.text, stood[0].role, wide, st)
        if len(lines) > len(stood):
            raise AssertionError(f"{new.text} takes more lines than the {len(stood)} kept")
        for text, line in zip(stood, lines, strict=False):
            x, anchor = text.x, text.anchor
            if old.mark is not None:
                # The mark and the text are one block, which the slot aligns.
                anchor = placed.slot(old.at).anchor if isinstance(old.at, AtSlot) else "start"
                wide = _mark_width(old.mark, st)
                whole = wide + st.text_gap + fonts.text_width(text.text, text.role, st)
                left = text.x - wide - st.text_gap
                x = {"start": left, "middle": left + whole / 2, "end": left + whole}[anchor]
            texts, marks, _ = _marked(new.mark, x, text.y, line, text.role, anchor, st)
            kept += [replace(each, angle=text.angle) for each in texts]
            shapes += marks
        puts[k] = Put(put.entry, tuple(kept), tuple(shapes))
    done = replace(placed, entries=tuple(held), puts=tuple(puts))
    # The new texts can be narrower, so they interrupt less of a link.
    done = _linked(done)
    if not placed.problems:
        return done
    before = _crowded(placed)
    others = [problem for problem in placed.problems if problem not in before]
    return replace(done, problems=(*others, *_crowded(done)))


def _mark_room(mark: str | None, style: Style) -> float:
    """Return how far before a text its *mark* starts, or 0 for a text with no mark."""
    return 0.0 if mark is None else _mark_width(mark, style) + style.text_gap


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


def _columns_of(glyph: Glyph) -> range:
    return range(glyph.column, glyph.column + (glyph.lines if glyph.across else 1))


def _tracks_of(glyph: Glyph) -> range:
    return range(glyph.track, glyph.track + (1 if glyph.across else glyph.lines))


def _line_of(grid: Grid, at: Anchor) -> int | None:
    """Return the line of its glyph that the text at *at* names, or None for a text of the whole glyph.

    That is a wire number, the mark of a wire on a line, the name of a
    pin on a line, the PLC address of a line or the marking of a core.
    The marking of a terminal names its line, and so do the name of a
    point on one line and its references. So do the references from a symbol
    of one line to its output (`Glyph.outlets`).
    """
    if not isinstance(at, OnGlyph) or grid.glyphs[at.glyph].across:
        return None
    if isinstance(at, AtLead) or (isinstance(at, AtWire) and at.pin in ("in", "out")):
        return at.line
    if not isinstance(at, AtSlot):
        return None
    glyph = grid.glyphs[at.glyph]
    if at.name in ("pin", "address") and at.pin not in ("earth", "return"):
        return at.line
    own = at.name in ("strip", "screw") or (at.name == "refs" and glyph.outlets)
    whole = glyph.lines == 1 and (glyph.kind in NAME_KINDS or own)
    return 0 if whole else None


def _slot(
    grid: Grid, sym: symbols.Symbol, stub: symbols.StubName | None, at: AtSlot
) -> symbols.Slot:
    """Return the slot of *sym* that *at* names, when the page draws *stub* from it, or raise `LookupError`."""
    for slot in sym.slots_at(stub):
        if at.names(slot):
            return slot
    glyph = grid.glyphs[at.glyph]
    raise LookupError(f"{at}: the symbol of {glyph.text} ({glyph.symbol}) has no such slot")


def _around(texts: tuple[Text, ...], style: Style) -> Box:
    """Return the box around *texts*."""
    return _whole([fonts.box(t, style) for t in texts])


def _whole(boxes: list[Box]) -> Box:
    """Return the box around *boxes*."""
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


_Kind = Literal["name", "names", "number", "mark", "shape", "reference", "other"]
"""What a `_Thing` is.

It is a name of one line, a name of several lines ("names"), a wire number, the mark of a wire, a
shape of a symbol, a reference or another text.
"""


@dataclass(frozen=True)
class _Thing:
    """Something that stands at the line of a track.

    `start` and `end` say where it stands along the rows, from the body of
    its column. When `column` is None, they count from the start of the
    first column. `up` says how far it reaches over the line, and `down` how
    far under it.
    """

    kind: _Kind
    column: int | None
    start: float
    end: float
    up: float
    down: float

    def meets(self, other: _Thing) -> bool:
        """Say whether the two stand at one place along the rows."""
        return self.column == other.column and self.start < other.end and other.start < self.end


@dataclass(frozen=True)
class _Boxed:
    """The box around the symbols of one location, and the room that its name takes.

    `entry` is the index of its entry, and `glyphs` holds its glyphs. The box
    goes around the cells in `columns` and `tracks`. `wide` is the least width
    of the box that holds the name, and `high` is the room for the name over
    what stands under it. Each is a size on the page.
    """

    entry: int
    glyphs: frozenset[int]
    columns: range
    tracks: range
    wide: float
    high: float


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
    def __init__(
        self,
        grid: Grid,
        entries: tuple[Entry, ...],
        style: Style,
        room: Box | None = None,
        beside: bool = False,
    ) -> None:
        self.grid, self.st, self.beside = grid, style, beside
        self.room = Frame(style).room() if room is None else room
        self.flow = style.circuits
        self.labels = labels_of(style)
        st = style
        self.problems: list[Problem] = []
        # Each arrow that stands over its text.
        self.raised = frozenset(
            i for i, glyph in enumerate(grid.glyphs) if over_text(glyph, self._faces(glyph), st)
        )
        self.entries = entries
        # The stub that each glyph draws, by the glyph's index.
        self.stubs: dict[int, symbols.StubName] = {}
        # The entries of each glyph that hang on a slot, a port or a lead of the glyph.
        self.of: dict[int, list[int]] = {}
        # The width of each text that keeps a width or gets free room, by the index of its entry
        # (`_settled`).
        self.wide: dict[int, float] = {}
        # The page without its boxes, and the width that each text which may wrap takes there.
        # A page has both before the sides of its boxes get their places (`sized`).
        self.bare: Placed | None = None
        self.kept: dict[int, float] = {}
        # The box around each glyph that has one. `along` and `across` hold where the two
        # sides of each box stand, by the index of its entry. The sides along the lines count
        # from the start of the body of the first column and of the last one. The sides across
        # them count from the first track of the box and from the last one.
        self.box_of = {
            index: box
            for box in map(self._boxed, range(len(entries)))
            if box
            for index in box.glyphs
        }
        self.boxes = sorted(set(self.box_of.values()), key=lambda box: box.entry)
        self.along: dict[int, tuple[float, float]] = {}
        self.across: dict[int, tuple[float, float]] = {}
        for index, entry in enumerate(entries):
            self._known(entry.at)
            if entry.to is not None:
                self._known(entry.to)
            if isinstance(entry.at, OnGlyph):
                self.of.setdefault(entry.at.glyph, []).append(index)
        columns, tracks = grid.columns, len(grid.tracks)
        # The glyphs that stand on each track, by their indices.
        self.on: list[list[int]] = [[] for _ in range(tracks)]
        for index, glyph in enumerate(grid.glyphs):
            for t in _tracks_of(glyph):
                self.on[t].append(index)
        # How far each track stands past the track before it, when the two are a fixed space
        # apart, and how long each stub and each box is, by the index of its glyph. They start
        # at the sizes of the style, and `_fit_symbols()` grows them.
        self.fixed = fixed_tracks(grid)
        # A free pin that stands close under another gets its room from their texts
        # (`_fit_close`).
        self.close = close_tracks(grid)
        self.gap = [st.line_gap] * tracks
        self.looks = [style] * len(grid.glyphs)
        # The glyphs whose earth pin a ground row runs up to, by their indices.
        self.joined = {glyph.joins for glyph in grid.glyphs}
        self.syms = [self._symbol(index) for index in range(len(grid.glyphs))]
        for entry in entries:
            if entry.layer == "stubs" and isinstance(entry.at, AtPort):
                self._stub(entry.at)
        for index in self.of:
            self.syms[index] = self._cleared(index)
        half = st.lane / 2
        # The room before the body of each column, of the body and after it. Then the same
        # for the tracks, which have no body.
        self.body = [0.0] * columns
        self.before = [0.0] * columns
        self.after = [0.0] * columns
        lead = st.pitch.lead // 2 * st.grid
        for (_, column), cell in grid.cells.items():
            if cell.glyph is not None and grid.glyphs[cell.glyph].kind not in NAME_KINDS:
                self.before[column] = max(self.before[column], st.lead - lead)
                self.after[column] = max(self.after[column], lead)
            elif cell.glyph is not None or set(cell.sides) & set("NS"):
                self.before[column] = max(self.before[column], half)
                self.after[column] = max(self.after[column], half)
        self.off = [0.0] * len(grid.glyphs)
        self._fit_symbols()
        # Each line of a contact list, by the index of its entry, from the end of its track.
        self.rows = self._lists()
        # The tracks where the page draws no symbol and no line along the track. A cut between two
        # columns leaves such tracks. A comment needs no room beside them.
        self.empty = frozenset(range(tracks)) - {
            track
            for (track, _), cell in grid.cells.items()
            if cell.glyph is not None or "E" in cell.sides or "W" in cell.sides
        }
        # The entries of the comments that stand together, by the track that they stand at. Each
        # comment is in `notes` by the index of its entry. Its place counts from where the
        # comments start along the lines, and from the line of that track across them.
        self.said = self._comments()
        self.narrow = {
            track: narrowest((entries[i].text for i in held), style)
            for track, held in self.said.items()
        }
        # The last track of the path over each place of comments, for a band under the rows.
        # Comments in a column beside the rows leave it empty, because each stands by one line.
        paths, _ = self.flow.xy(dict, self._paths)
        self.paths: dict[int, int] = paths()
        # The tracks of the branches of those paths. A comment may stand under their lines.
        self.branches = frozenset(
            track
            for at, stop in self.paths.items()
            for track in range(self._ends(at)[1] + 1, stop + 1)
        )
        # Each comment is as narrow as it gets until `_wrap_comments()` gives it its width.
        self.notes = self._noted(self.narrow)
        # The room that the comments take along the lines. It starts at the least that any width
        # gives, because the sizes only grow (`size`). The narrowest comment takes the least on a
        # level page, and the widest one on an upright page.
        widest = self._noted(dict.fromkeys(self.said, style.comment_width))
        self.depth = min(self._deep(self.notes), self._deep(widest))
        self.above = [st.row_clear] * tracks
        self.below = [st.row_clear] * tracks
        for t, fixed in enumerate(self.fixed):
            if fixed:
                self.below[t - 1] = self.above[t] = self.gap[t] / 2
        self.pitch = [0.0] * tracks
        for t, close in enumerate(self.close):
            if close:
                self.below[t - 1] = self.above[t] = 0.0

    # ── Symbols ────────────────────────────────────────────────────────

    def _fit_symbols(self) -> None:
        """Draw each symbol with room for the texts in it, beside its stub and between its lines.

        This comes before any band has a size, because the symbols size
        the bands. The gaps are worked out once, from the symbols with
        their lines as close as the style puts them. A wider gap moves no
        name nearer to another line. The slanted leads of a motor do move with
        the gap, and `_spaced()` makes room for a text that such a lead then
        reaches.
        """
        self._center()
        for index in self.of:
            if index in self.stubs or self.syms[index].names in ("inside", "card"):
                self._draw(index, self._look(index))
        self._center()
        if not any(self.fixed) or (gap := self._gaps()) == self.gap:
            return
        self.gap = gap
        for index, glyph in enumerate(self.grid.glyphs):
            if glyph.lines > 1 and not glyph.across:
                old = self.looks[index]
                k = old.sizes
                wide = old.line_gap if glyph.parts else gap[glyph.track + 1]
                self._draw(
                    index, roomy(old, wide, old.earth_stub, k.box_half_height, k.width), True
                )
        self._center()

    def _draw(self, index: int, look: Style, moved: bool = False) -> None:
        """Draw glyph *index* in *look*, when that is another style than it has or its lines *moved*."""
        if look == self.looks[index] and not moved:
            return
        self.looks[index] = look
        self.syms[index] = self._symbol(index)
        if index in self.of:
            self.syms[index] = self._cleared(index)

    def _center(self) -> None:
        """Set the body of each column, and how far right of its start the first pin of each glyph is.

        A symbol narrower than the body stands in its middle, on the grid.
        A name stands in the middle.
        """
        st, glyphs = self.st, self.grid.glyphs
        for glyph, sym in zip(glyphs, self.syms, strict=True):
            if glyph.kind not in NAME_KINDS:
                for column in _columns_of(glyph):
                    self.body[column] = max(self.body[column], sym.width)
        self.off = [
            self.body[glyph.column] / 2
            if glyph.kind in NAME_KINDS
            else st.grid * math.floor((self.body[glyph.column] - sym.width) / 2 / st.grid + 1e-9)
            for glyph, sym in zip(glyphs, self.syms, strict=True)
        ]
        for index, glyph in enumerate(glyphs):
            if glyph.joins is not None:
                # The line of a ground row turns under the earth pin that it runs to.
                pin = self.syms[glyph.joins].pin("earth", 0)
                assert pin is not None
                self.off[index] = self.off[glyph.joins] + self.flow.along(pin.x, pin.y)

    def _raise_arrows(self, laid: dict[int, list[_Laid]]) -> None:
        """Set where each arrow that stands over its text ends.

        The arrows of a column end at one place, which the longest of their
        texts sets. That text ends before the ink and the texts of every other
        glyph of the column, and before the middle of the column, where a
        line can run across the rows. With `beside`, the text ends level with
        the end of the last of those glyphs and their texts, and no arrow
        passes the middle.
        """
        glyphs = self.grid.glyphs
        for column in {glyphs[index].column for index in self.raised}:
            middle = self.body[column] / 2
            deep, first, last = 0.0, middle, middle
            for index, glyph in enumerate(glyphs):
                if glyph.column == column:
                    spans = self._spans(index, laid, numbers=False)
                    a0, a1 = min(s[0] for s in spans), max(s[1] for s in spans)
                    if index in self.raised:
                        deep = max(deep, a1)
                    else:
                        first = min(first, self.off[index] + a0)
                        last = max(last, self.off[index] + a1)
            end = min(middle, last - deep) if self.beside else first - self.st.label_gap - deep
            for index in self.raised:
                if glyphs[index].column == column:
                    self.off[index] = -self._snap(-end)

    def _look(self, index: int) -> Style:
        """Return the style of glyph *index* with a box and a stub that have room for the names of its pins.

        The names that one line prints in a box stand one after the other
        along the line, with `Labels.box_gap` before, between and after
        them. So do the name beside a stub and the name at its end. The box
        of a PLC card is as long as `Labels.card_length` says, and
        `Labels.card_gaps` says how far it reaches past its first line and
        its last.
        """
        st, sym = self.st, self.syms[index]
        # Where each name starts and ends along the rows, and then across them.
        inside: dict[int, list[tuple[float, float, float, float]]] = {}
        # The length of the longest name at each pin, and of the longest PLC address, whose
        # slot has no pin.
        longest: dict[symbols.PinName | None, float] = {}
        stub = st.earth_stub
        for each in self._lay_glyph(index, self.of[index], wrapped=False):
            at = self.entries[each.entry].at
            if isinstance(at, AtWire) and (pin := sym.pin(at.pin, at.line)) is not None:
                if at.pin in ("earth", "return"):
                    end = self.flow.spans(each.boxes[0])[3] - self.flow.across(pin.x, pin.y)
                    stub = max(stub, self._snap(end + st.pin_gap))
                continue
            if not isinstance(at, AtSlot) or at.name not in ("pin", "address") or not each.texts:
                continue
            spans = [self.flow.spans(box) for box in each.boxes]
            if at.pin in ("earth", "return"):
                pin = sym.pin(at.pin, at.line)
                assert pin is not None
                reach = max(c1 for _, _, _, c1 in spans) - self.flow.across(pin.x, pin.y)
                # The name of a return starts `label_gap` past the end of its stub.
                past = st.label_gap if at.pin == "return" else 0.0
                stub = max(stub, self._snap(reach + st.pin_gap - past))
            elif sym.names in ("inside", "card"):
                inside.setdefault(at.line, []).extend(spans)
                long = max(a1 - a0 for a0, a1, _, _ in spans)
                longest[at.pin] = max(longest.get(at.pin, 0.0), long)
        half, width = st.sizes.box_half_height, st.sizes.width
        ys = self._ys(index)
        if sym.names == "card":
            pad = self.labels.card_gaps(st).ends
            first, last, address = (longest.get(pin, 0.0) for pin in ("in", "out", None))
            width = max(width, self.labels.card_length(first, last, address, st))
        else:
            pad, gap = st.text_gap, self.labels.box_gap(st)
            for spans in inside.values():
                need = sum(a1 - a0 for a0, a1, _, _ in spans) + (len(spans) + 1) * gap
                width = max(width, need)
        for line, spans in inside.items():
            if line == 0:
                half = max(half, pad - min(c0 for _, _, c0, _ in spans))
            if line == len(ys) - 1:
                half = max(half, pad + max(c1 for _, _, _, c1 in spans) - ys[line])
        if (stub, half, width) == (st.earth_stub, st.sizes.box_half_height, st.sizes.width):
            return st
        return roomy(st, st.line_gap, stub, half, width)

    def _gaps(self) -> list[float]:
        """Return the gap before each fixed track that the texts need, on the grid, and no less than it is.

        No gap gets narrower than the pitch that its track has (`pitched`).
        So a page measures only the tracks that have no pitch, and the
        tracks at the names that a page cut adds.

        The lines of a symbol with several lines stand evenly apart, so
        they share the most that any two of them need. The rows of a span
        and the lines of a name each have a gap of their own.

        Each word is a line here, also of a text in a box. A text can still
        need more room on the page, and `_spaced()` then widens the gap.
        """
        glyphs = self.grid.glyphs
        cuts = {t for g in glyphs if g.kind in CUT_KINDS for t in _tracks_of(g)}
        gap = list(self.gap)
        asked: list[int] = []
        for t, track in enumerate(self.grid.tracks):
            if self.fixed[t]:
                gap[t] = max(gap[t], track.pitch)
                if not track.pitch or not cuts.isdisjoint((t - 1, t)):
                    asked.append(t)
        if asked:
            at = {*asked, *(t - 1 for t in asked)}
            near = [i for i, glyph in enumerate(glyphs) if not at.isdisjoint(_tracks_of(glyph))]
            laid = {
                i: self._lay_glyph(i, self.of[i], wrapped=False, flat=True)
                for i in near
                if i in self.of
            }
            things = self._things(laid, near)
            for t in asked:
                need = max(self._apart(things, t), self._side_between(things, t))
                gap[t] = max(gap[t], self._snap(need))
                gap[t] = max(gap[t], self._snap(self._apart_from_names(things, t, gap[t])))
        even = [
            range(glyph.track + 1, glyph.track + glyph.lines)
            for glyph in self.grid.glyphs
            if glyph.lines > 1 and not (glyph.across or glyph.parts or glyph.kind in NAME_KINDS)
        ]
        shared = True
        while shared:
            shared = False
            for rows in even:
                most = max(gap[t] for t in rows)
                for t in rows:
                    shared = shared or gap[t] != most
                    gap[t] = most
        return gap

    # ── Anchors ────────────────────────────────────────────────────────

    def _known(self, at: Anchor) -> None:
        """Raise `LookupError` unless the grid has the glyph, the line, the cell or the track of *at*."""
        grid = self.grid
        match at:
            case AtSlot() | AtPort() | AtLead() | AtWire() | AtList():
                if not 0 <= at.glyph < len(grid.glyphs):
                    raise LookupError(f"{at}: the grid has no glyph {at.glyph}")
                if not isinstance(at, AtSlot) and not 0 <= at.line < grid.glyphs[at.glyph].lines:
                    raise LookupError(f"{at}: glyph {at.glyph} has no line {at.line}")
            case AtCell():
                if (at.track, at.column) not in grid.cells:
                    raise LookupError(f"{at}: the grid has no cell there")
            case AtRoom() | AtComment():
                if not 0 <= at.track < len(grid.tracks):
                    raise LookupError(f"{at}: the grid has no track {at.track}")
            case AtBox():
                if not at.glyphs or not 0 <= min(at.glyphs) <= max(at.glyphs) < len(grid.glyphs):
                    raise LookupError(f"{at}: the grid has no such glyphs")
            case _:
                assert_never(at)

    def _lists(self) -> dict[int, Row]:
        """Return the lines of every contact list, by the index of the entry.

        Two coils on one track share one list, in the order of the entries.
        So do two coils on tracks a fixed space apart, because no track
        between them can grow. That list stands at the track of the first.
        """
        held: dict[int, list[tuple[int, int, Listed]]] = {}
        for index, entry in enumerate(self.entries):
            if isinstance(entry.at, AtList):
                assert entry.contact is not None
                track = self.grid.glyphs[entry.at.glyph].track + entry.at.line
                listed = (entry.contact, entry.text)
                held.setdefault(self._ends(track)[0], []).append((index, track, listed))
        wide = column_widths((c for found in held.values() for _, _, (c, _) in found), self.st)
        rows: dict[int, Row] = {}
        for found in held.values():
            laid = lay_list([listed for _, _, listed in found], wide, self.st)
            first = found[0][1]
            for (index, track, _), row in zip(found, laid, strict=True):
                back = self._down(first, track) - self._down(track, first)
                rows[index] = row.moved(*self.flow.xy(0.0, -back))
        return rows

    def _comments(self) -> dict[int, list[int]]:
        """Return the entries of the comments that stand together, by the track that they stand at.

        Tracks a fixed space apart share one place, as they do in `_lists`.
        The comments there stand at the first of those tracks that has one.
        """
        said = [(e.at.track, i) for i, e in enumerate(self.entries) if isinstance(e.at, AtComment)]
        held: dict[int, list[tuple[int, int]]] = {}
        for track, index in sorted(said):
            held.setdefault(self._ends(track)[0], []).append((track, index))
        return {found[0][0]: [index for _, index in found] for found in held.values()}

    def _paths(self) -> dict[int, int]:
        """Return the last track of the path over each place of comments, by the track of the place.

        The path has every track of the block, the row or the end that the
        comment describes (`Grid.ranges`), up to the next comment. Where
        several comments stand, the shortest path counts. So does it when a
        row and a row in it have the same text.
        """
        found: dict[int, int] = {}
        stop = len(self.grid.tracks)
        for track in sorted(self.said, reverse=True):
            top, bottom = self._ends(track)
            texts = {self.entries[index].text for index in self.said[track]}
            stops = [
                r.stop
                for r in self.grid.ranges
                if r.comment in texts and r.track <= bottom and track < r.stop
            ]
            found[track] = max(bottom, min([*stops, stop]) - 1)
            stop = top
        return found

    def _noted(self, widths: Mapping[int, float]) -> dict[int, Row]:
        """Return each comment, by the index of its entry, in the width of its track in *widths*."""
        found: dict[int, Row] = {}
        for track, held in self.said.items():
            texts = [self.entries[index].text for index in held]
            found |= zip(held, lay_comments(texts, widths[track], self.st), strict=True)
        return found

    def _deep(self, notes: Mapping[int, Row]) -> float:
        """Return how far *notes* reach along the lines from where the comments start."""
        return max((self.flow.spans(row.box)[1] for row in notes.values()), default=0.0)

    def _symbol(
        self, index: int, offsets: tuple[tuple[float, float], ...] | None = None
    ) -> symbols.Symbol:
        """Return the symbol of glyph *index* with pin "in" of line 0 at (0, 0).

        *offsets* holds where each line of a name ends, along the rows
        and across them. Without it, the lines of any glyph stand a lane
        apart along the rows, or as `_ys` says across them.
        """
        st = self.st
        glyph = self.grid.glyphs[index]
        if glyph.kind not in NAME_KINDS:
            assert glyph.symbol is not None
            if glyph.symbol not in symbols.SYMBOLS[st.symbol_set]:
                raise LookupError(f"{glyph.text}: the symbol set has no symbol {glyph.symbol!r}")
            if glyph.parts:
                return spread(glyph, self._ys(index), self.looks[index])
            found = symbol(glyph, self.looks[index])
            return found.grounded(st) if index in self.joined else found
        if offsets is None:
            if glyph.across:
                offsets = tuple((i * st.lane, 0.0) for i in range(glyph.lines))
            else:
                offsets = tuple((0.0, y) for y in self._ys(index))
        ends = tuple(self.flow.xy(along, across) for along, across in offsets)
        return name_mark(glyph, self._faces(glyph), ends, st)

    def _faces(self, glyph: Glyph) -> frozenset[symbols.Side]:
        """Return each side of the page on which a line leaves *glyph*."""
        return frozenset(
            self.flow.face(side) for at in cells_of(glyph) for side in self.grid.cells[at].sides
        )

    def _ys(self, index: int) -> tuple[float, ...]:
        """Return how far each line of glyph *index* stands from its first line, across the rows.

        Before the tracks have their sizes, the rows of a span count as
        one line gap apart.
        """
        glyph = self.grid.glyphs[index]
        return tuple(self._down(glyph.track, t) for t in _tracks_of(glyph))

    def _down(self, first: int, last: int) -> float:
        """Return how far track *last* stands past track *first*, as the gaps between fixed tracks count."""
        return sum(self.gap[first + 1 : last + 1])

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
                box = fonts.text_box(
                    slot.x, slot.y, text, slot.font, slot.anchor, self.st, slot.angle
                )
                boxes.setdefault(slot.name, []).append(box)
        return self.syms[index].cleared(boxes, self.st)

    # ── Along and across ───────────────────────────────────────────────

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
        column = self._run_start(index, line)
        length = self.before[glyph.column] + self.off[index]
        length += sum(self._full(c) for c in range(column + 1, glyph.column))
        cell = self.grid.cells.get((glyph.track + line, column))
        if cell is None or "E" not in cell.sides:
            return length
        if cell.glyph is None:
            reach = self.st.hop if cell.token == "crossing" else 0.0
            return length + self.after[column] + self.body[column] / 2 - reach
        if self.grid.glyphs[cell.glyph].kind in NAME_KINDS:
            return length + self.after[column] + self.body[column] / 2
        used = self.off[cell.glyph] + self.syms[cell.glyph].width
        return length + self.body[column] - used + self.after[column]

    def _run_start(self, index: int, line: int) -> int:
        """Return the column where the straight run into line *line* of glyph *index* starts, or -1."""
        glyph = self.grid.glyphs[index]
        column = glyph.column - 1
        while column >= 0:
            cell = self.grid.cells.get((glyph.track + line, column))
            if cell is None or cell.glyph is not None or set(cell.sides) != {"E", "W"}:
                break
            column -= 1
        return column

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
        """Return the first and the last of the tracks that stand a fixed space apart around *track*."""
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
        its room. Without it, each word of a text outside a box is a line,
        which is the least room that the text can take. A text in the box of
        a location keeps the width that it has on the page without the boxes
        (`sized`), because the sides of the box stand past it.
        """
        return {index: self._lay_glyph(index, found, wrapped) for index, found in self.of.items()}

    def _lay_glyph(
        self, index: int, found: list[int], wrapped: bool, flat: bool = False
    ) -> list[_Laid]:
        """Lay out the texts of one glyph, as `_lay()` does.

        With *flat*, a list of references on a level page stays on one line.
        That is the least room that it can take across the lines.
        """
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
                refs = sym.slot("refs")
                assert refs is not None, "a terminal prints its references"
                slot = self.labels.alone(slot, refs, st)
            if slot.into is not None and slot.into in taken:
                joined[slot.into] = self.entries[i].text
                out[i] = _Laid(i, (), (), ())
            else:
                texts.setdefault(slot, []).append(i)
        lines: dict[symbols.Slot, list[tuple[int, str]]] = {}
        # How far past the place of each slot its texts start. A text beside another one starts past
        # the end of that one, so the other one comes first.
        starts: dict[symbols.Slot, float] = {}
        for slot, held in sorted(texts.items(), key=lambda each: each[0].beside):
            starts[slot] = self._start(sym, slot, lines)
            for i in held:
                entry = self.entries[i]
                text = entry.text
                if slot.name in joined:
                    text = f"{joined[slot.name]}-{text}"
                if entry.wrap:
                    least = self._least(i)
                    width = max(least, self.kept.get(i, 0.0) if index in self.box_of else 0.0)
                    if least and flat:
                        width = max(width, self.flow.along(math.inf, 0.0))
                    if wrapped:
                        width = self._room(i, index, slot, starts[slot])
                    lines.setdefault(slot, []).extend(
                        (i, t) for t in fonts.wrapped(text, slot.font, width, st)
                    )
                else:
                    lines.setdefault(slot, []).append((i, text))
        counts: dict[symbols.SlotName, int] = {}
        for slot, held in lines.items():
            counts[slot.name] = counts.get(slot.name, 0) + len(held)
        for slot, held in lines.items():
            step = st.types[slot.font].size + st.text_gap
            first = sym.baseline(slot, counts, st) - slot.y
            if any(fonts.hangs(text) for _, text in held):
                first -= slot.lift
            # `first` is how far the first line stands under the place of the slot, and `past` how
            # far right of that place it stands.
            past = starts[slot] * {"start": 1, "end": -1, "middle": 0}[slot.anchor]
            for k, (i, text) in enumerate(held):
                down = -(len(held) - 1 - k) * step if slot.grow == "up" else k * step
                dx, dy = fonts.turned(past, first + down, slot.angle)
                one = self._text(i, slot.x + dx, slot.y + dy, text, slot)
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
                shapes = self._stub_shapes(index, at, self.entries[i].to is None)
                out[i] = _Laid(i, (), tuple(shapes), (symbols.ink(shapes, st),))
        for each in self._marks(index, found, list(out.values())):
            out[each.entry] = each
        return [out[i] for i in found if i in out]

    def _start(
        self,
        sym: symbols.Symbol,
        slot: symbols.Slot,
        lines: Mapping[symbols.Slot, list[tuple[int, str]]],
    ) -> float:
        """Return how far past the place of *slot* its text starts, when it stands beside the text of another slot.

        That is past the end of the widest line of the other slot. *lines* holds the lines of the
        slots of *sym* that are laid out.
        """
        others = [held for each, held in lines.items() if each.name == slot.after]
        if not slot.beside or slot.after is None or not others:
            return 0.0
        font = symbols.FONTS[slot.after]
        wide = max(fonts.text_width(text, font, self.st) for _, text in others[-1])
        other = sym.slot(slot.after)
        if other is not None and other.anchor == "middle":
            # Half of the widest line is on the other side of its place.
            wide /= 2
        return wide + self.st.label_gap

    def _marks(self, index: int, found: list[int], laid: list[_Laid]) -> list[_Laid]:
        """Return the slash and the words of each mark of glyph *index*. *laid* holds its other entries.

        The marks of the lines of one glyph stand one over the other, as
        the wire numbers do.
        """
        held: dict[tuple[symbols.PinName, int], list[int]] = {}
        for i in found:
            if isinstance(at := self.entries[i].at, AtWire):
                line = at.line if self.grid.glyphs[index].parts else 0
                held.setdefault((at.pin, line), []).append(i)
        return [each for marks in held.values() for each in self._lined_up(index, marks, laid)]

    def _lined_up(self, index: int, marks: list[int], laid: list[_Laid]) -> list[_Laid]:
        """Return the marks *marks* of glyph *index*, which stand at one place along the lines or on one stub."""
        st, sym = self.st, self.syms[index]
        first = self.entries[marks[0]].at
        assert isinstance(first, AtWire)
        pin = sym.pin(first.pin, first.line)
        if first.pin in ("earth", "return"):
            # The mark stands past the names of the stub's pins.
            assert pin is not None
            along, start = self.flow.along(pin.x, pin.y), self.flow.across(pin.x, pin.y)
            names = [
                self.flow.spans(box)[3]
                for each in laid
                if isinstance(at := self.entries[each.entry].at, AtSlot) and at.pin == first.pin
                for box in each.boxes
            ]
            (one,) = self._slashed(marks, along, [0.0], stub=True)
            text = self.flow.spans(fonts.box(one.texts[0], st))[2]
            line = self.flow.spans(symbols.ink(one.shapes, st))[2]
            across = max(start + st.pin_gap - text, max([start, *names]) + st.pin_gap - line)
            return self._slashed(marks, along, [across], stub=True)
        lines = [at.line for i in marks if isinstance(at := self.entries[i].at, AtWire)]
        acrosses = [self._across(index, line) for line in lines]
        lo, hi, over, number = self._abreast(index, marks, acrosses, laid)
        if first.pin == "out":
            assert pin is not None
            along = self.flow.along(pin.x, pin.y) + over + st.label_gap - lo
        else:
            into, out = self._boxes_on_run(index, lines[0])
            run = min(self._shared(index, line) for line in lines) - out + into
            # The middle between the end of the number and what stands before the pin.
            along = -((run - number) / 2 + over) / 2 - (lo + hi) / 2
        return self._slashed(marks, along, acrosses)

    def _slashed(
        self, marks: list[int], along: float, acrosses: list[float], stub: bool = False
    ) -> list[_Laid]:
        """Return each of *marks* with the middle of its slash at *along* and its place in *acrosses*."""
        found = []
        for i, across in zip(marks, acrosses, strict=True):
            shape, text = self.labels.mark(along, across, self.entries[i].text, self.st, stub)
            boxes = [symbols.ink([shape], self.st), fonts.box(text, self.st)]
            found.append(_Laid(i, (text,), (shape,), (_whole(boxes),)))
        return found

    def _abreast(
        self, index: int, marks: list[int], acrosses: list[float], laid: list[_Laid]
    ) -> tuple[float, float, float, float]:
        """Return how far *marks* reach along the lines from their slash, what stands beside them, and the widest number.

        The marks are those of the lines into glyph *index*, or of the lines
        out of it. The third number is how far the symbol and the texts of
        the glyph reach past its pins at the height of the marks. *laid* holds
        the texts.
        """
        at = self.entries[marks[0]].at
        assert isinstance(at, AtWire)
        spans = [self.flow.spans(m.boxes[0]) for m in self._slashed(marks, 0.0, acrosses)]
        beside = [self.syms[index].box]
        number = 0.0
        for each in laid:
            other = self.entries[each.entry].at
            if isinstance(other, AtLead):
                a0, a1, _, _ = self.flow.spans(each.boxes[0])
                number = max(number, a1 - a0)
            elif not isinstance(other, AtWire):
                beside += each.boxes
        over = 0.0
        end = 0.0
        if at.pin == "out" and (pin := self.syms[index].pin("out", at.line)) is not None:
            end = self.flow.along(pin.x, pin.y)
        for a0, a1, c0, c1 in map(self.flow.spans, beside):
            if any(c0 < d1 and d0 < c1 for _, _, d0, d1 in spans):
                over = max(over, a1 - end if at.pin == "out" else -a0)
        if at.pin == "in":
            over = max(over, self._boxes_on_run(index, at.line)[0])
        return min(s[0] for s in spans), max(s[1] for s in spans), over, number

    def _text(self, index: int, x: float, y: float, text: str, slot: symbols.Slot) -> _Laid:
        """Return one line of entry *index* at (x, y), as *slot* says, with the mark of a reference before it."""
        mark, font, anchor = self.entries[index].mark, slot.font, slot.anchor
        if slot.angle:
            assert mark is None, "a turned text has no mark"
            line = Text(x, y, text, font, anchor, slot.angle)
            return _Laid(index, (line,), (), (fonts.box(line, self.st),))
        texts, shapes, box = _marked(mark, x, y, text, font, anchor, self.st)
        return _Laid(index, texts, shapes, (box,))

    def _least(self, entry: int) -> float:
        """Return the width that the bands always leave for the text of entry *entry*."""
        each = self.entries[entry]
        return fonts.narrowest(each.text, self.st) if each.layer == "references" else 0.0

    def _room(self, entry: int, index: int, slot: symbols.Slot, start: float = 0.0) -> float:
        """Return the width that the text of entry *entry*, at *slot* of glyph *index*, may take.

        *start* is how far past the slot the text starts (`_start`). The width
        is the one in `wide`, and never less than `_least()`. A text with no width there has the room in
        the bands of its glyph. It keeps half of `Style.label_gap` from each
        end of that room, so that two texts stay one gap apart. With the
        boxes, that room is no wider than the text is without them, because
        the side of a box can stand just past that width. It can be the box of
        the glyph, or a box beside it that made these bands grow (`_part`).
        """
        (before, after), _ = self.flow.xy(self._reach(index), self._span(index))
        before, after = before - self.st.label_gap / 2, after - self.st.label_gap / 2
        left, right = slot.x + before, after - slot.x
        room = {"start": right, "end": left, "middle": 2 * min(left, right)}[slot.anchor]
        room -= start + _mark_room(self.entries[entry].mark, self.st)
        room = min(room, self.kept.get(entry, room))
        return max(room, self.wide.get(entry, 0.0), self._least(entry))

    def _lead(self, index: int, line: int, text: str = "") -> Text:
        """Return wire number *text* of the line into line *line* of glyph *index*, at its place.

        The place counts from pin "in" of line 0. The number stands at
        the middle of its run, beside the line as the labels of the flow
        say (`ferrule.labels.Labels.number`). It can move along the run
        once the whole page is placed (`_numbered`).
        """
        st = self.st
        glyph = self.grid.glyphs[index]
        # The number stands at the middle of what the boxes at the two ends leave of the run.
        into, out = self._boxes_on_run(index, line)
        middle = -(self._shared(index, line) - out + into) / 2
        if glyph.across:
            middle += sum(self._full(c) for c in range(glyph.column, glyph.column + line))
        return self.labels.number(middle, self._across(index, line), text, st)

    def _across(self, index: int, line: int) -> float:
        """Return where line *line* of glyph *index* runs, across the rows from its first line."""
        glyph = self.grid.glyphs[index]
        if glyph.across:
            return 0.0
        if glyph.kind in NAME_KINDS:
            return self._ys(index)[line]
        # A spare core of a cable has pin "spare" on its line and no pin "in". A line of a
        # transformer past the last pin of its primary has only pin "out".
        sym = self.syms[index]
        pin = sym.pin("in", line) or sym.pin("spare", line) or sym.pin("out", line)
        assert pin is not None
        return self.flow.across(pin.x, pin.y)

    def _stub_shapes(self, index: int, at: AtPort, marked: bool) -> list[Shape]:
        """Return the stub from pin *at*: the symbol's lead to the pin, the stub, and an earth mark.

        With *marked* False, the stub is the start of the line to a ground
        row. It has no mark, and it gets its whole length once the tracks
        have their places (`_to_the_row`).
        """
        sym = self.syms[index]
        stub, pin = sym.stub(at.pin), sym.pin(at.pin, at.line)
        assert stub is not None and pin is not None
        if not marked:
            return [
                stub.lead,
                Line(pin.x, pin.y, *symbols.stub_end(pin, self.looks[index]), "line"),
            ]
        return [stub.lead, *symbols.stub_mark(pin, self.looks[index])]

    @staticmethod
    def _to_the_row(put: Put, end: symbols.Pin | None) -> Put:
        """Return *put*, the stub to a ground row, with its line drawn to *end*, where the row's line ends."""
        assert end is not None
        lead, line = put.shapes
        assert isinstance(line, Line)
        return replace(put, shapes=(lead, replace(line, x2=end.x, y2=end.y)))

    # ── Sizes ──────────────────────────────────────────────────────────

    def _snap(self, x: float) -> float:
        return math.ceil(x / self.st.grid - 1e-9) * self.st.grid

    def _spans(
        self, index: int, laid: dict[int, list[_Laid]], numbers: bool
    ) -> list[tuple[float, float, float, float]]:
        """Return where the symbol and each text of glyph *index* start and end, along the rows and across them.

        With *numbers*, the wire numbers of the glyph count too, and the
        marks of the wires into it.
        """
        boxes = [self.syms[index].box]
        for found in laid.get(index, ()):
            if numbers or not self._on_run(self.entries[found.entry].at):
                boxes += found.boxes
        return [self.flow.spans(box) for box in boxes]

    def _on_run(self, at: Anchor) -> bool:
        """Say whether the text at *at* stands on the run into a glyph, whose length places it."""
        return isinstance(at, AtLead) or (isinstance(at, AtWire) and at.pin == "in")

    def _size_columns(self, laid: dict[int, list[_Laid]]) -> None:
        """Grow the columns until everything that stands in them fits.

        They then get a longer last run, so that the rows end where the
        style says (`_stretch()`).
        """
        self._raise_arrows(laid)
        self._fit_columns(laid)
        self._part(columns=True)
        self._fit_numbers(laid)
        self._wrap_comments()
        self._stretch()
        # The longer runs can give the name more room between its symbols.
        # Bring the last side in without changing the space already sized
        # for the wire numbers.
        for box in self.boxes:
            start, end = self.along[box.entry]
            self.along[box.entry] = start, min(end, self._last_along(box, laid, start))

    def _size_tracks(self, laid: dict[int, list[_Laid]]) -> None:
        """Grow the tracks until everything that stands in them fits."""
        self._fit_tracks(laid)
        self._part(columns=False)
        lists = []
        for index, row in self.rows.items():
            at = self.entries[index].at
            assert isinstance(at, AtList)
            lists.append((self.grid.glyphs[at.glyph].track + at.line, row))
        # The lists and the comments stand beside each other, so each has the room of its own.
        self._fit_past(lists)
        notes = [(t, self.notes[i]) for t, held in self.said.items() for i in held]
        self._fit_past(notes, self.empty | self.branches)
        self._fit_rooms()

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
        self._fit_boxes_along(laid)

    # ── The boxes around locations ─────────────────────────────────────

    def _boxed(self, index: int) -> _Boxed | None:
        """Return the box of entry *index* with the room of its name, or None for another entry."""
        at, st = self.entries[index].at, self.st
        if not isinstance(at, AtBox):
            return None
        cells = [cell for glyph in at.glyphs for cell in cells_of(self.grid.glyphs[glyph])]
        tracks, columns = [track for track, _ in cells], [column for _, column in cells]
        name = fonts.text_box(0, 0, self.entries[index].text, "description", "start", st)
        return _Boxed(
            index,
            frozenset(at.glyphs),
            range(min(columns), max(columns) + 1),
            range(min(tracks), max(tracks) + 1),
            name.w + 2 * st.line_clear,
            name.h + 2 * st.text_gap - st.line_clear,
        )

    def _first_sides(
        self, box: _Boxed, laid: dict[int, list[_Laid]], numbers: bool
    ) -> tuple[float, float]:
        """Return where the first side of *box* along the rows stands, and the first one across them.

        The places count from the body of the first column of the box and from
        its first track. The name stands in the top left corner. It takes room
        only over a thing that stands under it, and beside a line that crosses
        the top of the box. With *numbers*, the wire numbers inside the box count
        too.
        """
        flow, clear = self.flow, self.st.line_clear
        first, top = box.tracks[0], self._ends(box.tracks[0])[0]
        held = []
        for index in box.glyphs:
            glyph = self.grid.glyphs[index]
            along = self._between(box.columns[0], glyph.column) + self.off[index]
            # A thing on a track that is no fixed space from the first one stands past
            # everything that sets the first side.
            near = self._ends(glyph.track)[0] == top
            across = self._down(first, glyph.track) if near else math.inf
            for a0, _, c0, _ in self._spans(index, laid, numbers and self._numbered(index, box)):
                held.append((along + a0, across + c0))
        along = min(a0 for a0, _ in held) - clear
        # No side runs close beside a line.
        across = min(c0 for _, c0 in held) - clear
        across = min(across, -self.st.row_clear, -flow.across(box.wide, 0.0) - clear)
        end = flow.xy(along, across)[0] + box.wide
        for a0, c0 in held:
            if flow.xy(a0, c0)[0] < end:
                along = min(along, a0 - clear - flow.along(0.0, box.high))
                across = min(across, c0 - clear - flow.across(0.0, box.high))
        return along, across

    def _fit_boxes_along(self, laid: dict[int, list[_Laid]]) -> None:
        """Place the two sides of each box along the lines, and grow its first and its last column for them.

        There is `Style.line_clear` before the first side and nothing past
        the last one. So two boxes side by side stand that far apart. The
        last side can move in when a longer run fits the name of the box.
        On a level page the texts wrap later, and `_room` keeps them inside.
        """
        clear = self.st.line_clear
        for box in self.boxes:
            first, last = box.columns[0], box.columns[-1]
            start, _ = self._first_sides(box, laid, numbers=False)
            end = self._last_along(box, laid, start)
            self.along[box.entry] = start, end
            self.before[first] = max(self.before[first], self._snap(clear - start))
            self.after[last] = max(self.after[last], self._snap(end - self.body[last]))

    def _last_along(self, box: _Boxed, laid: dict[int, list[_Laid]], start: float) -> float:
        """Return the last side along the lines, leaving room for the name and symbols."""
        first, last = box.columns[0], box.columns[-1]
        end = start + self.flow.along(box.wide, 0.0) - self._between(first, last)
        for index in box.glyphs:
            if self.grid.glyphs[index].column == last:
                spans = self._spans(index, laid, numbers=False)
                end = max(
                    end, self.off[index] + max(a1 for _, a1, _, _ in spans) + self.st.line_clear
                )
        return end

    def _fit_boxes_across(self, laid: dict[int, list[_Laid]]) -> None:
        """Place the two sides of each box across the lines, and grow its first and its last track for them.

        The box keeps the same gap as in `_fit_boxes_along`. On an upright
        page the texts wrap later, and `_room` keeps them inside. Tracks a
        fixed space apart count as one, as in `_fit_tracks`.
        """
        st, clear = self.st, self.st.line_clear
        for box in self.boxes:
            first, last = box.tracks[0], box.tracks[-1]
            top, bottom = self._ends(first)[0], self._ends(last)[1]
            _, start = self._first_sides(box, laid, numbers=True)
            end = st.row_clear
            for index in box.glyphs:
                rows = _tracks_of(self.grid.glyphs[index])
                if self._ends(rows[-1])[1] == bottom:
                    spans = self._spans(index, laid, numbers=self._numbered(index, box))
                    down = max(c1 for _, _, _, c1 in spans)
                    end = max(end, down - self._down(rows[0], last) + clear)
            self.across[box.entry] = start, end
            if not self.close[top]:
                need = clear - start - self._down(top, first)
                self.above[top] = max(self.above[top], self._snap(need))
            if bottom + 1 == len(self.close) or not self.close[bottom + 1]:
                need = end - self._down(last, bottom)
                self.below[bottom] = max(self.below[bottom], self._snap(need))

    def _part(self, columns: bool) -> None:
        """Grow the columns, or the tracks, until no side of a box takes the room of a text.

        Only the bands that stand side by side need this, because the texts
        have their width from those. A thing is a symbol with its texts, a box
        or a line across the rows. A side keeps `Style.line_clear` to the things
        beside its box. Two other things keep `Style.label_gap`, or the space
        that they have without the boxes when that is less. Where a thing
        stands too close to one before it, the first band of the thing grows. The
        bands come in order, so each reads the last sizes of those before it.
        """
        bare = self.bare
        if bare is None or columns != self.flow.xy(True, False)[0]:
            return
        st, now = self.st, self._bands()
        old, bands = (bare.columns, now[0]) if columns else (bare.tracks, now[1])
        lead, sides = (self.before, self.along) if columns else (self.above, self.across)
        # How far each band stands past its place on the page without the boxes.
        moved = [band.at - was.at for band, was in zip(bands, old, strict=True)]

        def group(rows: range) -> range:
            """Return *rows* with every track that stands a fixed space from one of them."""
            return range(self._ends(rows[0])[0], self._ends(rows[-1])[1] + 1)

        held = [[sym.box] for sym in bare.glyphs]
        for put in bare.puts:
            at = self.entries[put.entry].at
            if put.texts and isinstance(at, OnGlyph) and not self._on_run(at):
                held[at.glyph].append(_around(put.texts, st))
        # Where each thing starts and ends on that page, its columns, its tracks, and whether
        # it is a box.
        things: list[tuple[float, float, range, range, bool]] = []
        for glyph, inks in zip(self.grid.glyphs, held, strict=True):
            a0, a1, c0, c1 = self.flow.spans(_whole(inks))
            span = (a0, a1) if columns else (c0, c1)
            things.append((*span, _columns_of(glyph), group(_tracks_of(glyph)), False))
        for box in self.boxes:
            own, (start, end) = box.columns if columns else box.tracks, sides[box.entry]
            span = old[own[0]].at + start, old[own[-1]].at + end
            things.append((*span, box.columns, group(box.tracks), True))
        if columns:
            for (track, column), cell in self.grid.cells.items():
                if {"N", "S"} & {*cell.sides}:
                    mid, rows = old[column].mid, group(range(track, track + 1))
                    things.append((mid, mid, range(column, column + 1), rows, False))
        else:
            things = [(lo, hi, rows, cols, side) for lo, hi, cols, rows, side in things]
        for band in range(len(old)):
            if not columns and self.close[band]:
                continue
            short = 0.0
            for lo, _, _, beside, side in (each for each in things if each[2][0] == band):
                for _, hi, before, others, other in things:
                    if before[-1] < band and beside[0] <= others[-1] and others[0] <= beside[-1]:
                        space = lo - hi
                        need = st.line_clear if side or other else min(space, st.label_gap)
                        short = max(short, need - space - moved[band] + moved[before[-1]])
            if (wider := self._snap(short)) > 0:
                lead[band] += wider
                moved[band:] = [each + wider for each in moved[band:]]

    def _side_between(self, things: dict[int, list[_Thing]], track: int) -> float:
        """Return the least space between *track* and the line before it that the side of a box there needs.

        It is 0 when no box starts or ends between the two lines. Two such
        lines stand a fixed space apart, so `_fit_boxes_across` can't grow
        their bands. A side needs no space when nothing stands past it in the
        columns of the box, on any line of the same group of fixed lines.
        *things* holds what stands at each track.
        """
        st, clear, cells = self.st, self.st.line_clear, self.grid.cells
        starts = [box for box in self.boxes if box.tracks[0] == track]
        ends = [box for box in self.boxes if box.tracks[-1] == track - 1]
        if not starts and not ends:
            return 0.0
        first, stop = track - 1, track + 1
        while self.fixed[first] or self.close[first]:
            first -= 1
        while stop < len(self.fixed) and (self.fixed[stop] or self.close[stop]):
            stop += 1
        starts, ends = (
            [box for box in boxes if any((t, c) in cells for t in past for c in box.columns)]
            for boxes, past in ((starts, range(first, track)), (ends, range(track, stop)))
        )
        if not starts and not ends:
            return 0.0
        up = max((thing.up for thing in things.get(track, [])), default=0.0)
        down = max((thing.down for thing in things.get(track - 1, [])), default=0.0)
        if starts:
            name = max(self.flow.across(box.wide, box.high) for box in starts)
            up = max(up + clear, st.row_clear) + name
        if ends:
            down = max(down + clear, st.row_clear)
        return down + clear + up

    def _numbered(self, index: int, box: _Boxed) -> bool:
        """Say whether the numbers and the marks of the lines into glyph *index* stand inside its box.

        They stand outside it when the lines come in through the first side.
        """
        return self.grid.glyphs[index].column != box.columns[0]

    def _boxes_on_run(self, index: int, line: int) -> tuple[float, float]:
        """Return how much of the run into line *line* of glyph *index* the boxes at its two ends can take.

        The first number is the part inside the box of the glyph, before its
        pin. The second is the part inside the box of the glyph where the run
        starts, past the pin of that glyph. Each is 0 when the run crosses no
        side there. The numbers of all lines of one glyph stand on one run
        (`_shared`), so the second is the most that any of the lines needs.
        """
        glyph = self.grid.glyphs[index]
        if not self.along or glyph.across:
            return 0.0, 0.0
        into = out = 0.0
        box = self.box_of.get(index)
        if box is not None and not self._numbered(index, box):
            into = self.off[index] - self.along[box.entry][0]
        for each in (line,) if glyph.parts else range(glyph.lines):
            cell = self.grid.cells.get((glyph.track + each, self._run_start(index, each)))
            if cell is None or cell.glyph is None or "E" not in cell.sides:
                continue
            before = self.box_of.get(cell.glyph)
            if before is not None and index not in before.glyphs:
                end = self.along[before.entry][1]
                out = max(out, end - self.off[cell.glyph] - self.syms[cell.glyph].width)
        return into, out

    def _between(self, first: int, last: int) -> float:
        """Return how far along the rows the body of column *last* starts past that of column *first*."""
        between = sum(self._full(column) for column in range(first, last))
        return between - self.before[first] + self.before[last]

    def _between_tracks(self, first: int, last: int) -> float:
        """Return how far across the rows track *last* stands past track *first*, for the sizes that they have."""
        between = sum(self.above[track] + self.below[track] for track in range(first, last))
        return between - self.above[first] + self.above[last]

    def _frame(self, found: Placed, box: _Boxed) -> Put:
        """Return the sides of *box* on *found*, where the sizes put them, and its name."""
        st = self.st
        (a0, a1), (c0, c1) = self.along[box.entry], self.across[box.entry]
        first, last = (found.columns[c].at for c in (box.columns[0], box.columns[-1]))
        top, bottom = (found.tracks[t].at for t in (box.tracks[0], box.tracks[-1]))
        x0, y0 = found.xy(first + a0, top + c0)
        x1, y1 = found.xy(last + a1, bottom + c1)
        text = self.entries[box.entry].text
        over = -fonts.text_box(0, 0, text, "description", "start", st).y
        name = Text(x0 + st.line_clear, y0 + st.text_gap + over, text, "description")
        sides = Polyline(((x0, y0), (x1, y0), (x1, y1), (x0, y1), (x0, y0)), "location")
        return Put(box.entry, (name,), (sides,))

    def _behind(
        self,
        index: int,
        line: int,
        c0: float,
        c1: float,
        every: list[list[tuple[float, float, float, float]]],
    ) -> float:
        """Return how far the symbol or the name before a run prints past its own pin, beside the wire number of the run.

        The run is the one into line *line* of glyph *index*. The number
        stands from *c0* to *c1* across the rows, from line 0 of that
        glyph. *every* holds the spans of each glyph (`_spans`).
        """
        glyph = self.grid.glyphs[index]
        if glyph.across:
            return 0.0
        track = glyph.track + line
        cell = self.grid.cells.get((track, self._run_start(index, line)))
        if cell is None or cell.glyph is None:
            return 0.0
        before = self.grid.glyphs[cell.glyph]
        if before.across:
            return 0.0
        # How far line 0 of the glyph after the run stands past line 0 of the one before it.
        shift = self._down(before.track, track) - self._down(glyph.track, track)
        width = self.syms[cell.glyph].width
        lo, hi = c0 + shift, c1 + shift
        beside = [b1 - width for _, b1, d0, d1 in every[cell.glyph] if d0 < hi and lo < d1]
        return max([0.0, *beside])

    def _fit_numbers(self, laid: dict[int, list[_Laid]]) -> None:
        """Grow the lead of each column until the run into each of its glyphs is long enough for its texts.

        The number stands at the middle of the run, so a mark needs its
        room in the half before the pin.

        A run reads the sizes of the columns to its left, so the columns
        come from left to right. Every glyph of one column reads the same
        sizes, and the column grows once, by the most that any of them
        lacks. It also grows for the texts of other lines beside its wire
        numbers (`_short`).
        """
        st = self.st
        lacks: dict[int, list[tuple[int, int, float]]] = {}
        every = [self._spans(i, laid, numbers=False) for i in range(len(self.grid.glyphs))]
        for index, glyph in enumerate(self.grid.glyphs):
            spans = every[index]
            # The widest number, and each line with a mark and the room that the mark takes.
            number, marks = 0.0, []
            for found in laid.get(index, ()):
                at = self.entries[found.entry].at
                if not (self._on_run(at) and isinstance(at, AtLead | AtWire)):
                    continue
                a0, a1, c0, c1 = self.flow.spans(found.boxes[0])
                if isinstance(at, AtLead):
                    _, _, c0, c1 = self.flow.spans(fonts.clear(found.texts[0], st))
                # A text of the glyph that reaches before its pin, beside the number.
                over = max([0.0, *(-b0 for b0, _, d0, d1 in spans if d0 < c1 and c0 < d1)])
                over = max(over, self._behind(index, at.line, c0, c1, every))
                if isinstance(at, AtWire):
                    marks.append((at.line, a1 - a0, over))
                    continue
                number = max(number, a1 - a0)
                column = glyph.column + (at.line if glyph.across else 0)
                need = (a1 - a0) + 2 * st.label_gap + 2 * over
                need += sum(self._boxes_on_run(index, at.line))
                lacks.setdefault(column, []).append((index, at.line, need))
            for line, _, _ in marks:
                room = max(wide for _, wide, _ in marks) + max(over for _, _, over in marks)
                need = number + 2 * (room + 2 * st.label_gap) + sum(self._boxes_on_run(index, line))
                lacks.setdefault(glyph.column, []).append((index, line, need))
        for column in sorted(lacks):
            short = max(need - self._shared(index, line) for index, line, need in lacks[column])
            short = max(short, self._short(column, laid))
            if short > 0:
                self.before[column] += self._snap(short)

    def _short(self, column: int, laid: dict[int, list[_Laid]]) -> float:
        """Return how much longer the lead of *column* must be for the texts of other lines beside its wire numbers.

        A run needs that room when a text or a symbol of another glyph
        reaches the place of the number across the rows. That glyph stands at
        a line a fixed space away, in *column* or in any column that the run
        passes. `_fit_tracks` keeps every other line clear. `_fit_numbers` counts
        the texts on the number's own line.

        The number stands at the middle of its run, counted back from the pin
        where the run ends. A longer lead moves the number back by half of what
        it grows. It moves a glyph in an earlier column back by all of it, and a
        glyph in *column* not at all. So in both cases the number gets half of
        what the lead grows.
        """
        glyphs, short = self.grid.glyphs, 0.0
        for index, glyph in enumerate(glyphs):
            if glyph.column != column or glyph.across:
                continue
            for each in laid.get(index, ()):
                at = self.entries[each.entry].at
                if not isinstance(at, AtLead):
                    continue
                a0, a1, _, _ = self.flow.spans(each.boxes[0])
                _, _, c0, c1 = self.flow.spans(fonts.clear(each.texts[0], self.st))
                into, out = self._boxes_on_run(index, at.line)
                middle = -(self._shared(index, at.line) - out + into) / 2
                half = (a1 - a0) / 2 + self.st.label_gap
                start = self._run_start(index, at.line)
                own = glyph.track + at.line
                top, bottom = self._ends(own)
                near = [t for t in range(top, bottom + 1) if t != own]
                for other in {i for t in near for i in self.on[t]} - {index}:
                    beside = glyphs[other]
                    if beside.across or not start <= beside.column <= column:
                        continue
                    # Where line 0 of the other glyph stands from line 0 of this one.
                    across = self._down(top, beside.track) - self._down(top, glyph.track)
                    along = self.off[other] - self.off[index] - self._between(beside.column, column)
                    for b0, b1, d0, d1 in self._spans(other, laid, numbers=False):
                        if d0 + across < c1 and c0 < d1 + across:
                            if beside.column == column:
                                lacks = middle + half - (b0 + along)
                            else:
                                lacks = b1 + along - (middle - half)
                            short = max(short, 2 * lacks)
        return short

    def _fit_tracks(self, laid: dict[int, list[_Laid]]) -> None:
        """Grow the tracks until the symbol, the texts and the wire numbers of each glyph fit.

        Between two lines that stand a fixed space apart, no track grows.
        What reaches past such lines gets its room before the first of
        them or after the last. No glyph reads a size here, so the order
        of the glyphs changes nothing.
        """
        pad = self.st.row_clear / 2
        for index, glyph in enumerate(self.grid.glyphs):
            # `_fit_arrows` makes room for a text that stands before the loads.
            held = {} if index in self.raised and not self.beside else laid
            spans = self._spans(index, held, numbers=True)
            rows = _tracks_of(glyph)
            first = rows[0]
            top, bottom = self._ends(first)[0], self._ends(rows[-1])[1]
            lo = min(c0 for _, _, c0, _ in spans)
            hi = max(c1 for _, _, _, c1 in spans)
            if not self.close[top]:
                need = self._snap(-lo - self._down(top, first) + pad)
                self.above[top] = max(self.above[top], need)
            if bottom + 1 == len(self.close) or not self.close[bottom + 1]:
                need = self._snap(hi - self._down(first, bottom) + pad)
                self.below[bottom] = max(self.below[bottom], need)
        self._fit_boxes_across(laid)
        if self.raised and not self.beside:
            self._fit_arrows(laid)
        self._fit_inner(laid)
        self._fit_close(laid)

    def _fit_arrows(self, laid: dict[int, list[_Laid]]) -> None:
        """Grow the tracks beside each arrow until its text, which stands before the loads, has room.

        The text can reach over the tag of the load beside it, because the
        tag stands further along. It stays clear of the line there, of the
        number and the mark on that line, and of the text of another arrow.
        Tracks a fixed space apart count as one, as in `_fit_tracks`.
        """
        glyphs = self.grid.glyphs
        columns = {glyphs[index].column for index in self.raised}
        # How far the texts at such tracks reach over the first line and under the last.
        up: dict[int | None, float] = {}
        down: dict[int | None, float] = {}
        for index, glyph in enumerate(glyphs):
            for each in laid.get(index, ()) if glyph.column in columns else ():
                at = self.entries[each.entry].at
                if isinstance(at, OnGlyph) and (index in self.raised or self._on_run(at)):
                    track = glyph.track + at.line
                    top, bottom = self._ends(track)
                    line = self._down(glyph.track, track)
                    _, _, c0, c1 = self.flow.spans(_whole(list(each.boxes)))
                    up[top] = max(up.get(top, 0.0), line - c0 - self._down(top, track))
                    down[top] = max(down.get(top, 0.0), c1 - line - self._down(track, bottom))
        arrows = {self._ends(glyphs[index].track)[0] for index in self.raised}
        groups = [t for t, fixed in enumerate(self.fixed) if not fixed]
        for one, two in pairwise((None, *groups, None)):
            if one in arrows or two in arrows:
                need = down.get(one, 0.0) + up.get(two, 0.0) + self.st.label_gap
                if two is None:
                    self.below[-1] = max(self.below[-1], self._snap(need))
                else:
                    before = 0.0 if one is None else self.below[two - 1]
                    self.above[two] = max(self.above[two], self._snap(need - before))

    def _fit_inner(self, laid: dict[int, list[_Laid]]) -> None:
        """Grow each track until the texts of the lines have room from the line before it (`_apart`).

        `_fit_tracks` gives a glyph room before its first line and after
        its last. The rows of a span lie between those two, and only they
        need this method.
        """
        spans = [_tracks_of(glyph)[1:] for glyph in self.grid.glyphs if glyph.parts]
        inner = {t for rows in spans for t in rows if not (self.fixed[t] or self.close[t])}
        if not inner:
            return
        things = self._things(laid)
        for t in sorted(inner):
            need = self._snap(self._apart(things, t))
            if need > self.below[t - 1] + self.above[t]:
                self.above[t] = need - self.below[t - 1]

    def _fit_close(self, laid: dict[int, list[_Laid]], sized: bool = False) -> None:
        """Set each track that stands close under another at the least pitch on the grid that its texts allow.

        Everything that stands at two such tracks keeps `Style.line_clear`
        between the two, the tags and the symbols too. A marking under its
        terminal then stands clearly nearer to it than to the terminal of
        the next track.

        With *sized*, the columns have their sizes. A wire number stands in
        the middle of its run, which can be under the symbol of another
        column. So the pitch then grows for what meets there too.
        """
        if not any(self.close):
            return
        things = self._things(laid, sized=sized)
        grounds = {glyph.track for glyph in self.grid.glyphs if glyph.joins is not None}
        for t, close in enumerate(self.close):
            if close:
                # The symbol over the track can stand further up than the track before, as over
                # the line of a spare core.
                over = [
                    replace(thing, down=thing.down - self._down(s, t - 1))
                    for s in range(self._ends(t - 1)[0], t)
                    for thing in things.get(s, [])
                ]
                apart = self._apart(things | {t - 1: over}, t, every=True, ground=t in grounds)
                need = self._snap(max(apart, self._side_between(things | {t - 1: over}, t)))
                self.pitch[t] = max(self.grid.tracks[t].pitch, need)
        # The pins of one cable have one pitch, the most that any two of them need.
        for run in _runs(self.close):
            half = max(self.pitch[t] for t in run) / 2
            for t in run:
                self.pitch[t] = 2 * half
                self.below[t - 1] = max(self.below[t - 1], half)
                self.above[t] = max(self.above[t], half)

    def _apart(
        self,
        things: dict[int, list[_Thing]],
        track: int,
        every: bool = False,
        ground: bool = False,
    ) -> float:
        """Return the least space between the line of *track* and the line before it that the texts allow.

        `Style.line_clear` stands between a text and the line of the other
        track, and between two texts that stand over each other. A name
        needs no space to a track that has no cell in its column, because
        nothing of that track stands there.
        `Style.text_gap` stands between a text and a symbol there. Only the
        texts that name a line count, and the shapes of the symbols that
        they meet. With *every*, all that stands at the two tracks counts,
        and `Style.line_clear` stands between any two things.

        With *ground*, *track* is a ground row, a circuit of its own. The space
        under a reference is then the size of its type and `Style.line_clear`.
        A reference stands no further than that size from its own symbol, so
        it is nearer to that symbol than to the one under it.
        """
        clear, near = self.st.line_clear, self.st.text_gap
        under_reference = self.st.types["xref"].size + clear

        def counts(thing: _Thing) -> bool:
            return every or thing.kind not in ("names", "reference", "other")

        def reaches(thing: _Thing, other: int) -> bool:
            """Say whether *thing* needs space to the line of track *other*."""
            passes = thing.kind != "name" or (other, thing.column) in self.grid.cells
            return every or (thing.kind != "shape" and passes)

        over = [thing for thing in things.get(track - 1, []) if counts(thing)]
        under = [thing for thing in things.get(track, []) if counts(thing)]
        need = clear + max(
            [0.0]
            + [a.down for a in over if reaches(a, track)]
            + [b.up for b in under if reaches(b, track - 1)]
        )
        for a in over:
            for b in under:
                shapes = (a.kind, b.kind).count("shape")
                if (every or shapes < 2) and a.meets(b):
                    space = near if shapes and not every else clear
                    if ground and a.kind == "reference":
                        space = under_reference
                    need = max(need, a.down + b.up + space)
        return need

    def _apart_from_names(self, things: dict[int, list[_Thing]], track: int, gap: float) -> float:
        """Return the gap before *track* that keeps a name of several lines off what stands at its place.

        *gap* is the gap so far, and it stays unless such a name would come
        closer than `Style.clear_gap` to a text or a shape across it. Then the
        two get `Style.line_clear`. The place of the name is the one over lines
        at their usual gap. A wire number and the mark of a wire don't count,
        because no one knows their place yet.
        """
        reach = [
            a.down + b.up
            for a in things.get(track - 1, [])
            for b in things.get(track, [])
            if "names" in (kinds := (a.kind, b.kind)) and "mark" not in kinds and a.meets(b)
        ]
        # This is the limit of `overlaps()`.
        if reach and max(reach) + self.st.clear_gap > gap + TOUCH:
            return max(gap, max(reach) + self.st.line_clear)
        return gap

    def _things(
        self, laid: dict[int, list[_Laid]], near: list[int] | None = None, sized: bool = False
    ) -> dict[int, list[_Thing]]:
        """Return what stands at the line of each track: each text, and each shape of a symbol.

        A thing that belongs to no one line of its glyph reaches over the
        first of the lines and under the last. A tag is one, and so is a
        shape over several lines, such as the outline of a capsule.

        With *near*, only the glyphs of those indices count, and the
        columns have no size yet. So no one knows where a wire number
        stands along its run. It then stands over nothing at the next
        track, and it still reaches over its line and under it. The mark of
        a wire counts as long as the whole run, because the marks of the lines
        of one glyph stand over each other.

        With *sized*, the columns have their last sizes, and the place of
        each thing counts from the start of the first column. So two things
        of different columns can meet.
        """
        found: dict[int, list[_Thing]] = {}
        bodies = [0.0] * self.grid.columns
        if sized:
            ends = accumulate(self._full(c) for c in range(self.grid.columns))
            bodies = [a + b for a, b in zip((0.0, *ends), self.before, strict=False)]
        for index in range(len(self.grid.glyphs)) if near is None else near:
            glyph = self.grid.glyphs[index]
            rows = _tracks_of(glyph)
            ys = self._ys(index)
            end = len(rows) - 1
            # Each box, with the first and the last line that it stands at.
            boxes: list[tuple[Box, int, int, _Kind]] = []
            for shape in self.syms[index].shapes:
                box = symbols.ink([shape], self.st)
                _, _, c0, c1 = self.flow.spans(box)
                lines = [i for i, y in enumerate(ys) if c0 <= y <= c1]
                if self.syms[index].names == "card" and isinstance(shape, Polyline):
                    # The edge of a card is open at each terminal, so its outline is in pieces.
                    # Together they are one shape over all the lines.
                    lines = [0, end]
                boxes.append((box, min(lines, default=0), max(lines, default=end), "shape"))
            if sized:
                # `overlaps()` counts the box around the whole symbol.
                boxes.append((self.syms[index].box, 0, end, "shape"))
            for each in laid.get(index, ()):
                at = self.entries[each.entry].at
                line = _line_of(self.grid, at)
                kind: _Kind = "other" if line is None else "name"
                if line is None and glyph.kind in NAME_KINDS and not glyph.across:
                    kind = "names"
                if self._on_run(at):
                    kind = "number" if isinstance(at, AtLead) else "mark"
                elif self.entries[each.entry].layer == "references":
                    # The reference at a page cut, or under an arrow, belongs to its line, as
                    # the name there does. The reference from a symbol to its outputs belongs to
                    # its line too. A symbol of two outputs has one reference for both lines.
                    if glyph.outlets:
                        kind = "name"
                    elif glyph.kind not in CUT_KINDS and index not in self.raised:
                        kind = "reference"
                ends = (0, end) if line is None else (line, line)
                boxes += [(box, *ends, kind) for box in each.boxes]
            for box, first, last, kind in boxes:
                a0, a1, c0, c1 = self.flow.spans(box)
                first_pin = bodies[glyph.column] + self.off[index]
                a0, a1 = a0 + first_pin, a1 + first_pin
                if near is not None and kind == "number":
                    a0, a1 = math.inf, -math.inf
                elif near is not None and kind == "mark":
                    a0, a1 = -math.inf, math.inf
                up, down = ys[first] - c0, c1 - ys[last]
                thing = _Thing(kind, None if sized else glyph.column, a0, a1, up, 0.0)
                found.setdefault(rows[first], []).append(thing)
                found.setdefault(rows[last], []).append(replace(thing, up=0.0, down=down))
        return found

    def _starts(self, sizes: list[float], kind: Literal["columns", "tracks"]) -> list[float]:
        """Return where each column, or each track, of *sizes* starts, from the corner of the room."""
        along, _, across, _ = self.flow.spans(self.room)
        at = along + self._ahead() if kind == "columns" else across
        found = []
        for size in sizes:
            found.append(at)
            at += size
        return found

    def _ahead(self) -> float:
        """Return how far the first column starts past the start of the room, for the comments before it."""
        if not self.said or self.st.comments == "end":
            return 0.0
        return self._snap(self.depth + self.st.lane)

    def _tail(self) -> float:
        """Return how far the contact lists and the comments of the page reach past its last column, along the lines."""
        past = self._past_lists()
        if not self.said or self.st.comments == "start":
            return past
        return past + self.st.lane + self.depth + self.st.label_gap / 2

    def _past_lists(self) -> float:
        """Return how far the contact lists of the page reach past its last column, along the lines."""
        ends = [self.flow.spans(row.box)[1] for row in self.rows.values()]
        return max(ends) + self.st.label_gap / 2 if ends else 0.0

    def _comments_start(self, end: float) -> float:
        """Return where the comments start along the lines, when the last column ends at *end*."""
        first, last, _, _ = self.flow.spans(self.room)
        if self.st.comments == "start":
            return first
        clear = end + self._past_lists() + self.st.lane
        return self.labels.commented(clear, last - self.depth - self.st.label_gap / 2)

    def _wrap_comments(self) -> None:
        """Give each comment the width that it has on the page, and break it into lines.

        A text reads from left to right on both pages, so its width comes
        from the bands that stand side by side. Their sizes are done when
        the columns are.
        """
        if self.said:
            widths, _ = self.flow.xy(self._along_page, self._around_tracks)
            self.notes = self._noted(widths())
            self.depth = self._deep(self.notes)

    def _along_page(self) -> dict[int, float]:
        """Return the width of the comments of each track, when they stand in one column beside the rows.

        They all have the room that the columns and the lists leave along
        the lines, and no less than their widest word.
        """
        st = self.st
        first, last, _, _ = self.flow.spans(self.room)
        used = sum(self._full(c) for c in range(self.grid.columns)) + self._past_lists()
        # `_ahead()` ends on the grid, so what is left of a grid unit is no room.
        free = math.floor((last - first - used) / st.grid + 1e-9) * st.grid
        wide = min(st.comment_width, free - st.lane - st.label_gap / 2)
        return dict.fromkeys(self.said, max(wide, *self.narrow.values()))

    def _around_tracks(self) -> dict[int, float]:
        """Return the width of the comments of each track, when they stand side by side under the rows.

        A comment is centered on the line of its track. It ends halfway to
        the next path on either side, so that two comments there stand
        `Style.row_clear` apart. A word that needs more than half of that
        room still has it, and the comment beside it then has less.

        The edge of the room is no path. Neither is a track that holds only
        the names over the rails of a block, or the names or the arrows of a
        page cut. A comment ends `Style.row_clear` before each of them.
        """
        clear = self.st.row_clear
        sizes = [a + b for a, b in zip(self.above, self.below, strict=True)]
        starts = self._starts(sizes, "tracks")
        lines = [start + above for start, above in zip(starts, self.above, strict=True)]
        _, _, first, last = self.flow.spans(self.room)
        last = max(last, starts[-1] + sizes[-1])
        said = sorted(self.said)
        inked = [track for track in range(len(lines)) if track not in self.empty]
        names = {t for t in inked if self.grid.tracks[t].kind in ("head", "names", "arrows")}
        # A row beside the block can have its line on the same track as the names.
        names -= {t for (t, _), cell in self.grid.cells.items() if {"E", "W"} & {*cell.sides}}
        names -= {*said}
        found: dict[int, float] = {}
        for k, track in enumerate(said):
            at, top, stop = lines[track], self._ends(track)[0], self.paths[track]
            halves = [
                at - max([first, *(lines[t] for t in names if t < top)]) - clear,
                min([last, *(lines[t] for t in names if t > stop)]) - at - clear,
            ]
            ends = [t for t in inked if t not in names]
            before = [t for t in ends if t < top]
            inside = [t for t in ends if top <= t <= stop]
            after = [t for t in ends if t > stop]
            if before:
                halves.append(at - (lines[before[-1]] + lines[inside[0]] + clear) / 2)
            if after:
                halves.append((lines[inside[-1]] + lines[after[0]] - clear) / 2 - at)
            least = self.narrow[track] / 2
            for other in (*said[max(k - 1, 0) : k], *said[k + 1 : k + 2]):
                halves.append(abs(lines[other] - lines[track]) - clear - self.narrow[other] / 2)
            half = max(least, min(halves))
            found[track] = min(self.st.comment_width, 2 * half)
        return found

    def _fit_past(self, rows: list[tuple[int, Row]], empty: frozenset[int] = frozenset()) -> None:
        """Grow the tracks until each list, or each comment, is clear of the next one and of the lines of the other tracks.

        *rows* holds the lines of the contact lists or the comments, each
        with its track. They may stand beside a track of *empty*, which has
        no line to keep clear of. The first of them starts after the start of the first
        track, and the last one ends before the end of the last track.
        Tracks that stand a fixed space apart count as one here, as in
        `_fit_tracks`.
        """
        # How far the rows of each such group reach over its first line and under its last.
        held: dict[int, tuple[float, float]] = {}
        for track, row in rows:
            top, bottom = self._ends(track)
            _, _, c0, c1 = self.flow.spans(row.box)
            up, down = -c0 - self._down(top, track), c1 - self._down(track, bottom)
            before = held.get(top, (0.0, 0.0))
            held[top] = max(before[0], up), max(before[1], down)
        clear = self.st.row_clear
        # How far the last row reaches past the last line that the loop took.
        reach, last = 0.0, 0
        for top in (t for t, fixed in enumerate(self.fixed) if not fixed):
            bottom = self._ends(top)[1]
            space = self.above[top] + (self.below[last] if top else 0.0)
            up, down = held.get(top, (0.0, 0.0))
            lined = not empty.issuperset(range(top, bottom + 1))
            if top in held or (reach > 0 and lined):
                short = self._snap(max(reach, 0.0) + up + clear - space)
                if short > 0:
                    self.above[top] += short
                    space += short
            reach -= space + self._down(top, bottom)
            if top in held:
                reach = max(reach, down)
            last = bottom
        if reach > 0:
            self.below[last] = max(self.below[last], self._snap(reach + clear))

    def _stretch(self) -> None:
        """Lengthen the run into the column where the rows end, so that the loads stand far along the page.

        With `Style.foot`, the return rail of a block (`Grid.rail`) then
        stands that far before the end of the room. A page whose circuits
        are too long for that keeps its length, so its rail stands further
        on. Without `Style.foot`, the column
        where the rows end stands halfway along the page or further. In
        both, the run stops growing where the contact lists or the comments
        would leave the room.
        """
        st, end, tail = self.st, self.grid.end, self._tail()
        if not any(g.column == end and not g.across for g in self.grid.glyphs):
            return
        sizes = [self._full(c) for c in range(self.grid.columns)]
        starts = self._starts(sizes, "columns")
        _, last, _, _ = self.flow.spans(self.room)
        last = math.floor(round(last / st.grid, 9)) * st.grid
        free = last - tail - (starts[-1] + sizes[-1])
        if st.foot is None:
            half = self.flow.along(st.page_width, st.page_height) / 2
            short = half - (starts[end] + sizes[end])
            if tail:
                short = min(short, free)
        else:
            rail = self.grid.rail
            # The column of the rail has no width on a page that draws no line there. The loads of
            # such a page stand in line with those of the other pages, so the rail counts as drawn.
            lead = max(self.before[rail], st.lane / 2) + self.body[rail] / 2
            short = last - st.foot * st.grid - (starts[rail] + lead)
            # The longer run moves no column, no list and no comment past the end of the room.
            short = min(short, free)
        if short > 0:
            longer = self._snap(short)
            if tail and longer > free + 1e-9:
                # A list need not end on the grid, so the room before it can end off the grid.
                longer = math.floor(free / st.grid + 1e-9) * st.grid
            self.before[end] += longer

    def _fit_rooms(self) -> None:
        """Give each track the room that the notes of its `AtRoom` anchor need, after its own.

        The notes stand one under the other, as `_put()` prints them.
        """
        st = self.st
        step = st.types["note"].size + st.text_gap
        for at in dict.fromkeys(e.at for e in self.entries if isinstance(e.at, AtRoom)):
            notes = [entry.text for entry in self.entries if entry.at == at]
            wide = max(fonts.text_width(text, "note", st) for text in notes) + st.label_gap
            room = self.flow.across(wide, len(notes) * step)
            self.below[self._ends(at.track)[1]] += self._snap(room)

    # ── The page ───────────────────────────────────────────────────────

    def extent(self, page: Placed | None) -> tuple[float, float]:
        """Return the width and the height of *page*, or the least that they can be when it is None."""
        return (page.width, page.height) if page else self.least()

    def pitched(self) -> Grid:
        """Return the grid with the gap that each fixed track and each close track has (`Track.pitch`)."""
        tracks = zip(self.grid.tracks, self.gap, self.fixed, self.pitch, strict=True)
        return replace(
            self.grid,
            tracks=tuple(
                replace(track, pitch=gap if fixed else pitch) for track, gap, fixed, pitch in tracks
            ),
        )

    def lacks(self, page: Placed) -> dict[int, float]:
        """Return the gap that each track of *page* needs, for the tracks where `overlaps()` finds it too narrow."""
        found: dict[int, float] = {}
        if any(self.fixed) or any(self.close):
            for each in overlaps(page, own_ink=False):
                for t, more in each.lacks.items():
                    gap = self.gap[t] if self.fixed[t] else self.pitch[t]
                    if (wide := self._snap(gap + more)) > gap:
                        found[t] = max(found.get(t, 0.0), wide)
        return found

    def sized(self, quick: bool = False) -> Placed:
        """Return the page with a place for everything, before the texts that stand too close are found.

        With *quick*, raise `_Past` when the bands as they stand make a
        page that reaches past its room. The bands are checked after the
        gaps and rooms that need no text, and again after the first phase.
        `size()` says why such a stop is exact.
        """
        st, grid = self.st, self.grid
        for t, track in enumerate(grid.tracks):
            # A further line of a glyph must stand where its symbol draws the pin. A block gap
            # above it would slant the line into the pin.
            if t > 0 and track.kind in ("head", "block") and not self.fixed[t]:
                self.above[t] += st.block_gap
        for glyph in grid.glyphs:
            # The labels that stand before the first line of a symbol.
            t = glyph.track
            if glyph.kind not in NAME_KINDS and not self.fixed[t] and not self.close[t]:
                self.above[t] = max(self.above[t], self.labels.room(st))
        self._past(quick)
        back, boxes, self.boxes = self._saved(), self.boxes, []
        found = self._settled(quick)
        if boxes:
            # Each text has its width, so the sides of the boxes can take their places.
            self.boxes, self.bare = boxes, found
            self.kept = {
                put.entry: max(fonts.text_width(t.text, t.role, st) for t in put.texts)
                for put in found.puts
                if put.texts and self.entries[put.entry].wrap
            }
            back()
            found = self._settled(quick)
        return found

    def _saved(self) -> Callable[[], None]:
        """Return a function that sets the sizes of the page back to what they are at this call."""
        names = ("before", "body", "after", "above", "below", "off", "notes", "depth")
        held = {name: copy(getattr(self, name)) for name in names}
        return lambda: vars(self).update({name: copy(size) for name, size in held.items()})

    def _settled(self, quick: bool) -> Placed:
        """Size the bands, wrap each text and give it the free room beside it, and return the page.

        A text gets the width that it keeps from the page without the boxes, and
        then the free room. When it stands on something at that width, such as a
        wire number, a mark or a comment, it loses the width, and the page is
        placed again. The free room goes first. A text with no width left has
        the room in the bands of its glyph, where nothing else stands. The free
        room is worked out twice, because a text that takes fewer lines with it
        leaves more room to the texts beside it.
        """
        # Each text wraps to the bands that stand side by side, so their sizes come first.
        beside, _ = self.flow.xy(self._size_columns, self._size_tracks)
        beside(self._lay(wrapped=False))
        self._past(quick)
        back, rooms = self._saved(), [dict(self.kept)]
        while True:
            back()
            self.wide = {entry: width for held in rooms for entry, width in held.items()}
            found = self._rest()
            if len(rooms) < 3 and (free := self._free(found)):
                rooms.append(free)
                continue
            # A list of references keeps its room when a wider gap between the two lines would
            # clear the overlap (`_spaced`).
            bad = {
                entry
                for each in (overlaps(found) if self.wide else [])
                for entry in (each.entry, each.other)
                if entry in self.wide
                and not (each.lacks and self.entries[entry].layer == "references")
            }
            last = next((held for held in reversed(rooms) if held.keys() & bad), None)
            if last is None:
                return found
            for entry in last.keys() & bad:
                del last[entry]

    def _rest(self) -> Placed:
        """Wrap each text, size the stacked bands from the lines of text, and return the page."""
        _, stacked = self.flow.xy(self._size_columns, self._size_tracks)
        stacked(self._lay(wrapped=True))
        if any(self.close):
            self._fit_close(self._lay(wrapped=True), sized=True)
        return self._page()

    def _bands(self) -> tuple[tuple[Band, ...], tuple[Band, ...]]:
        """Return the columns and the tracks for the sizes that the bands have."""
        sizes = [self._full(c) for c in range(self.grid.columns)]
        columns = tuple(
            self._band(start, b, w, a)
            for start, b, w, a in zip(
                self._starts(sizes, "columns"), self.before, self.body, self.after, strict=True
            )
        )
        sizes = [a + b for a, b in zip(self.above, self.below, strict=True)]
        tracks = tuple(
            self._band(start, a, 0.0, b)
            for start, a, b in zip(
                self._starts(sizes, "tracks"), self.above, self.below, strict=True
            )
        )
        return columns, tracks

    def _band(self, start: float, before: float, body: float, after: float) -> Band:
        """Return the band of these sizes at *start*, with each of its places on the grid."""
        on = self.st.on_grid
        at = start + before
        end = start + (before + body + after)
        return Band(on(start), on(at), on(at + body / 2), on(end), before, body, after)

    def _corner(self, columns: tuple[Band, ...], tracks: tuple[Band, ...]) -> tuple[float, float]:
        """Return where the last column and what stands past it end, and where the last track does, on the page."""
        along = columns[-1].end + self._tail() if columns else 0.0
        across = tracks[-1].end if tracks else 0.0
        return self.flow.xy(along, across)

    def least(self) -> tuple[float, float]:
        """Return the width and the height of the page for the sizes that the bands have, with no text past them."""
        edge = self.st.margin + self.st.zone_band
        right, bottom = self._corner(*self._bands())
        return right + edge, bottom + edge

    def _past(self, quick: bool) -> None:
        """Raise `_Past` when *quick* is True and the bands as they stand reach past the room."""
        if quick and any(past(self.least(), self.room, self.st)):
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
                self.syms[index] = self._symbol(index, ends)
            elif glyph.parts:
                first = tracks[glyph.track].at
                ys = tuple(tracks[t].at - first for t in _tracks_of(glyph))
                self.syms[index] = spread(glyph, ys, self.looks[index])
                if index in self.of:
                    self.syms[index] = self._cleared(index)
        laid = self._lay(wrapped=True)
        found = Placed(grid, self.entries, st, columns, tracks, (), (), 0.0, 0.0)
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
        for index, entry in enumerate(self.entries):
            if entry.layer == "stubs" and isinstance(entry.to, AtLead):
                puts[index] = self._to_the_row(puts[index], placed[entry.to.glyph].pin("in", 0))
        found = replace(found, glyphs=tuple(placed), stubs=dict(self.stubs), leads=leads)
        for box in self.boxes:
            puts[box.entry] = self._frame(found, box)
        for index, entry in enumerate(self.entries):
            # `sized()` places the page without its boxes first, and `boxes` is empty then.
            if index not in puts and (self.boxes or not isinstance(entry.at, AtBox)):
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
        """Return entry *index*, which hangs on a cell, the room after a track, a list or the comments of a track."""
        st = self.st
        at = entry.at
        if isinstance(at, AtComment):
            track = next(track for track, held in self.said.items() if index in held)
            along = self._comments_start(found.columns[-1].end)
            row = self.notes[index].moved(*self.flow.xy(along, found.tracks[track].at))
            return Put(index, row.texts)
        size = st.types["note"].size
        step = size + st.text_gap
        # The entries of one anchor stand one under the other, in the order of the list.
        nth = sum(1 for other in self.entries[:index] if other.at == at)
        x, y = found.at(at)
        match at:
            case AtCell():
                if entry.to is not None:
                    # `_linked()` draws the mark once everything else has its place.
                    return Put(index)
                return Put(index, (Text(x, y, entry.text, "note", "middle"),))
            case AtRoom():
                # The notes end where the room ends, across the lines.
                notes = sum(1 for other in self.entries if other.at == at)
                wide = fonts.text_width(entry.text, "note", st) + st.label_gap / 2
                dx, dy = self.flow.xy(0.0, self.flow.across(wide, notes * step))
                return Put(index, (Text(x - dx, y - dy + size + nth * step, entry.text, "note"),))
            case AtList():
                row = self.rows[index].moved(x, y)
                return Put(index, row.texts, row.shapes)
            case AtSlot() | AtPort() | AtLead() | AtWire() | AtBox():
                raise LookupError(f"{at}: no entry of layer {entry.layer!r} can hang there")
            case _:
                assert_never(at)

    # ── The free room beside a glyph ───────────────────────────────────

    def _free(self, found: Placed) -> dict[int, float]:
        """Return the width that each text which wrapped on *found* may take, by the index of its entry.

        The text may reach as far as the nearest symbol, line or text on
        each side that stands beside its lines, less `Style.label_gap`. A
        text of another symbol counts when it stands that close over or under
        them too. Toward a glyph whose text wraps too, it may reach to the
        middle of the gap between the bands of the two glyphs. A list of
        references may reach past the last band into the free paper. A list
        under an arrow stays clear of the name of the next arrow too, which
        stands one line higher. Under that name, it would read as the text of
        that arrow. The sides of a box count as lines, for the texts in the box
        and for those beside it. A text that stands between two contactors with
        a mechanical interlock gets no more room when it belongs to the lower
        one. So it leaves room for the mark of the interlock. The result holds
        only the texts that get more room than `_room()` returns, and that break
        into other lines there.
        """
        st, grid = self.st, self.grid
        held = {index for glyph in grid.glyphs for index in glyph.interlocked}
        wrapped = [
            (put, at)
            for put in found.puts
            if self.entries[put.entry].wrap
            and len(put.texts) >= 2
            and isinstance(at := self.entries[put.entry].at, AtSlot)
            and not (
                at.glyph in held
                and self.flow.spans(_around(put.texts, st))[2]
                < self.flow.spans(found.glyphs[at.glyph].box)[2]
            )
        ]
        if not wrapped:
            return {}
        bands, _ = self.flow.xy(found.columns, found.tracks)

        def own(index: int) -> tuple[float, float]:
            """Return where the bands of glyph *index* start and end, along a line of text."""
            glyph = grid.glyphs[index]
            held, _ = self.flow.xy(_columns_of(glyph), _tracks_of(glyph))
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
                ink = symbols.ink(list(put.shapes), st)
                boxed = isinstance(self.entries[put.entry].at, AtBox)
                things += [(each, put.entry) for each in (_sides(ink) if boxed else [ink])]
        wide: dict[int, float] = {}
        for put, at in wrapped:
            block = _around(put.texts, st)
            mine = own(at.glyph)
            left, right = bands[0].start, bands[-1].end
            if at.name == "refs":
                right = max(right, self.room.x + self.room.w)
            for box, index in things:
                other = None if index is None else self.entries[index]
                arrows = {at.glyph, getattr(other and other.at, "glyph", None)} <= self.raised
                # The texts of two symbols can stand at different heights, and they need a gap then too.
                gap = st.label_gap if other is not None else 0.0
                if not (
                    arrows or (box.y < block.y + block.h + gap and block.y < box.y + box.h + gap)
                ):
                    continue
                if other is not None and getattr(other.at, "glyph", None) == at.glyph:
                    continue
                if other is not None and other.wrap and isinstance(other.at, AtSlot):
                    # The two texts share the room between them. Two centered texts meet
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
            # A mark and its text are one block, which the slot aligns.
            slot, mark = found.slot(at), _mark_room(self.entries[put.entry].mark, st)
            x = slot.x if mark else put.texts[0].x
            before, after = x - left - st.label_gap, right - x - st.label_gap
            room = {"start": after, "end": before, "middle": 2 * min(before, after)}[slot.anchor]
            room -= mark
            if room > self._room(put.entry, at.glyph, self._slot(at), abs(x - slot.x)) + 0.01:
                lines = fonts.wrapped(self.entries[put.entry].text, slot.font, room, st)
                if lines != tuple(each.text for each in put.texts):
                    wide[put.entry] = room
        return wide
