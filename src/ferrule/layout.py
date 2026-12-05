"""Lay out the ladder sheets of a built project as plain placements.

`layout(built)` reads only the built project and returns `Placements`: for
each sheet, where each part, terminal, piece of wire, mark and label goes.
It draws nothing. `ladder.py` turns the placements of one sheet into a
scene. A later step, such as the cross-references of design §5, reads the
placements to find where a part or a point is drawn.

The layout puts a sheet's power blocks from top to bottom, in source order,
with the rows of each block below its rails. Nothing on the sheet comes from
coordinates in the drawing file (decisions #60).

- Each power block starts from a rail on the left for each line, labelled
  with its rail, supply or point name. A supply output's rail is labelled
  with the supply's tag and the output's name, such as "PWS1 / 24vdc". A
  part that starts a block and is not a supply output, such as a
  thermocouple, is placed at the top of its rail. When two or more blocks
  in a row start from the same rails, they share those rails. Each rail
  runs down once, with a dot at each tap.
- A row runs to the right through the symbols of its header. Each lead is
  long enough for the wire's number between the texts at its ends: a pin's
  name below the line, or a terminal's marking above it.
  The row's first body item continues on the same line, and each later
  one drops to a line of its own below. A line drops past the name of the
  pin that it leaves. A row of one line drops from a terminal itself.
- A row goes as close below the row before it as their texts allow: the
  tag of the new row clears the lowest text of the old one by `row_clear`.
- Each `load()`, `sense()` and `feed()` ends at one column. The right rail
  stands on a zone line a short way right of that column, set from the
  widest row. A load whose Return pin is on the block's `ret=` point joins
  the right rail. Any other Return pin ends at a terminal labelled with
  its point's name.
- A row that `as` names and that has no body ends at an arrow with the
  point's name and number.
- A line hops over each upright line that it crosses, of any point.

Each line that a row draws to a pin belongs to the wire that the built
project names on that pin (`BuiltPinAt.wire`). A rail, a drop from one row
to the next and the upright line where the branches of an `Or` join belong
to their point only. A supply output's own wire is the short line at the
top of its rail.

The layout places a sheet in four steps:

1. `rungs()` finds what the sheet connects, as tracks, glyphs, nets and
   runs (`ferrule.rungs`).
2. `_tracks()` gives each track its y.
3. `_Xs` gives each glyph and each lane of a net its x. `_sheet()` finds
   the xs twice, because the right rails stand right of the widest row.
4. `_draw()` adds each line to a `Board` (`ferrule.board`), and the board
   finds the dots and the hops. The board raises `Short` for a line that
   would short to another point. That is a bug in ferrule, so the render
   stops (decisions #140).
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Literal, assert_never

from ferrule import fonts, symbols
from ferrule.board import Board, Line
from ferrule.built import (
    BuiltPartRef,
    BuiltPinAt,
    BuiltProject,
    BuiltSheet,
)
from ferrule.rungs import Anchor as RungAnchor
from ferrule.rungs import Channel, Column, Glyph, Label, LaneOf, Net, PinOf, Run, Rungs, Spot, rungs
from ferrule.scene import Anchor, Box, Font
from ferrule.style import STYLE, Style


@dataclass(frozen=True)
class PartPlace:
    """A part, or a terminal of a strip, placed on a sheet.

    `kind` is "part", "terminal" or "core". `name` is the part's name, such
    as "OL1.trip", the terminal, such as "TB4:2", or the core of a cable,
    such as "CBL2:1". The symbol runs from `x` on the lines at `ys`. `box`
    is the ink of the symbol, without its labels.
    """

    kind: Literal["part", "terminal", "core"]
    name: str
    ref: BuiltPartRef
    symbol: str
    x: float
    ys: tuple[float, ...]
    box: Box


@dataclass(frozen=True)
class WirePlace:
    """The lines of one piece of a point, and the wire that they draw, if any.

    `wire` is the `BuiltWire.id` of the wire, or None for a piece that draws
    no wire of its own, such as a rail or a drop between rows. `point` is
    the id of the point that the piece is on, or None. `number` is True when
    the wire's number goes above the longest level run.
    """

    points: tuple[tuple[float, float], ...]
    wire: str | None
    point: str | None
    number: bool


@dataclass(frozen=True)
class MarkPlace:
    """A mark on a point at (x, y).

    `kind` is one of these:

    - "dot": a dot where lines join.
    - "from": an arrow down onto a rail, for a point that continues from another sheet.
    - "to": an arrow to the right, for a point that continues on another sheet.
    - "end": a terminal that ends a Return pin on a point other than the right rail's.
    """

    kind: Literal["dot", "from", "to", "end"]
    point: str | None
    x: float
    y: float


@dataclass(frozen=True)
class LabelPlace:
    """A text with its baseline at y, such as a rail's name, on a point or on none."""

    text: str
    role: Font
    point: str | None
    x: float
    y: float
    anchor: Anchor = "start"


@dataclass(frozen=True)
class SheetPlan:
    """The placements of one sheet, each list in drawing order."""

    number: int
    title: str | None
    parts: tuple[PartPlace, ...]
    wires: tuple[WirePlace, ...]
    marks: tuple[MarkPlace, ...]
    labels: tuple[LabelPlace, ...]


@dataclass(frozen=True)
class Placements:
    """The placements of every ladder sheet of a built project, in source order."""

    sheets: tuple[SheetPlan, ...]

    def sheet(self, number: int) -> SheetPlan:
        """Return the placements of sheet *number*. Raise KeyError when there is no such sheet."""
        for plan in self.sheets:
            if plan.number == number:
                return plan
        raise KeyError(number)


def layout(built: BuiltProject, style: Style = STYLE) -> Placements:
    """Return where each part, wire, mark and label of every sheet of *built* goes.

    Each sheet is laid out twice. The first pass finds how far right its
    rows reach, and the second sets the right rail and the end column
    from that.
    """
    return Placements(tuple(_sheet(built, sheet, style) for sheet in built.sheets))


def zone(x: float, y: float, style: Style = STYLE) -> tuple[str, int]:
    """Return the zone row letter and column number at (x, y), such as ("E", 2)."""
    m = style.margin
    col_w = (style.page_width - 2 * m) / style.zone_columns
    row_h = (style.page_height - 2 * m) / len(style.zone_rows)
    col = min(max(int((x - m) // col_w), 0), style.zone_columns - 1)
    row = min(max(int((y - m) // row_h), 0), len(style.zone_rows) - 1)
    return style.zone_rows[row], col + 1


def reference(sheet: int, x: float, y: float, style: Style = STYLE) -> str:
    """Return the sheet-row-column reference of (x, y) on *sheet*, such as "8-E-2" (decisions #60)."""
    row, col = zone(x, y, style)
    return f"{sheet}-{row}-{col}"


# The symbols that print a rating above their description, such as "5 A".
RATED = frozenset({"fuse", "breaker", "overload"})


def pin_name(pin: str) -> str:
    """Return the pin's name without its device's tag, such as "95" for "OL1:95"."""
    return pin.split(":", 1)[1] if ":" in pin else pin


def evenly_spaced(ys: Sequence[float], style: Style = STYLE) -> bool:
    """Say whether the lines at *ys* are `line_gap` apart, as a symbol spaces its lines."""
    return all(math.isclose(b - a, style.line_gap) for a, b in itertools.pairwise(ys))


def part_id(ref: BuiltPartRef) -> str:
    """Return the name of the part that *ref* names, such as "OL1.trip", or "TB4[1]" on a strip."""
    if ref.part is None:
        return f'{ref.device}["{ref.screw}"]' if ref.screw is not None else ref.device
    if ref.part.startswith("["):
        return ref.device + ref.part
    return f"{ref.device}.{ref.part}"


def _head(style: Style) -> float:
    """Return how far above its first line a row prints: the top of the tallest symbol's tag."""
    ascent = -fonts.text_box(0, 0, "", "tag", style=style).y
    return max(
        ascent - slot.y
        for name in sorted(symbols.NAMES)
        for slot in symbols.symbol(name, style=style).slots
        if slot.role == "tag"
    )


def _tracks(found: Rungs, style: Style) -> list[float]:
    """Return the y of each track of *found*, by its id.

    The bands go down the sheet in the order that the walk made them. A
    block on the sheet's top level goes `block_gap` below what is placed,
    with room above for its rail names. A band goes where what its row
    prints above its first line, such as a tag, clears the lowest thing
    placed so far by `row_clear`. The first row of a block that starts from
    parts goes on the parts' lines.
    """
    st = style
    ys: list[float] = [0.0] * found.tracks
    inner = st.margin + st.zone_band
    next_y = inner + st.sheet_top
    # The lowest y that anything placed so far reaches.
    floor = 0.0
    head = _head(st)
    rail = -fonts.text_box(0, 0, "", "rail", style=st).y + st.label_gap
    for kind, i in found.steps:
        match kind:
            case "band":
                band = found.bands[i]
                if band.kind == "block":
                    if not band.nested:
                        above = rail + (2 * st.arrow if band.arrow else 0)
                        next_y = max(next_y, floor + st.block_gap + above)
                    ys[band.tracks[0]] = next_y
                    next_y += st.first_row
                    continue
                if band.on is not None:
                    top = ys[found.bands[band.on].tracks[0]]
                else:
                    top = _grid(max(next_y, floor + st.row_clear + head), st)
                for k, track in enumerate(band.tracks):
                    ys[track] = top + k * st.line_gap
                next_y = ys[band.tracks[-1]] + st.line_gap
                floor = max(floor, ys[band.tracks[-1]])
            case "glyph":
                floor = max(floor, _glyph_bottom(found.glyphs[i], ys, st))
            case "label":
                floor = max(floor, _label_bottom(found, found.labels[i], ys, st))
            case "net":
                net = found.nets[i]
                if net.top is not None and net.supply:
                    floor = max(floor, ys[net.top] + st.branch)
            case "run" | "piece":
                pass
    return ys


def _glyph_bottom(glyph: Glyph, ys: list[float], style: Style) -> float:
    """Return the lowest y that *glyph* and the texts that its symbol prints reach.

    An arrow and the terminal that ends a Return pin print nothing below
    their line.
    """
    st = style
    y = ys[glyph.tracks[0]]
    if glyph.ref is None:
        return y
    sym = symbols.symbol(glyph.symbol, len(glyph.tracks), glyph.ref.nc, st)
    placed = symbols.place(sym, 0, y)
    bottom = placed.box.y + placed.box.h
    for slot in placed.slots:
        text = fonts.text_box(slot.x, slot.y, "", slot.role, slot.anchor, st)
        low = text.y + text.h
        if slot.role == "description" and glyph.symbol in RATED:
            # A rating prints above the description.
            low += st.types["description"].size + st.text_gap
        bottom = max(bottom, low)
    return bottom


def _label_bottom(found: Rungs, label: Label, ys: list[float], style: Style) -> float:
    """Return the lowest y that *label* reaches."""
    _, y, role, anchor = _label_at(found, label, ys, style)
    box = fonts.text_box(0, y, label.text, role, anchor, style)
    return box.y + box.h


def _label_at(
    found: Rungs, label: Label, ys: list[float], style: Style
) -> tuple[float, float, Font, Anchor]:
    """Return how far right of its anchor *label* starts, its baseline, its role and its anchor.

    The first value is an offset from the x of what the label names: the
    lane of a rail, the anchor of a name, the glyph beside it, or the
    right rail for a comment.
    """
    st = style
    match label.kind:
        case "rail":
            assert label.net is not None
            net = found.nets[label.net]
            assert net.top is not None
            y = ys[net.top] - st.label_gap - (2 * st.arrow if net.arrow else 0)
            return 0.0, y, "rail", "middle"
        case "name":
            assert label.track is not None
            return st.text_gap, ys[label.track] - st.label_gap, "number", "start"
        case "beside":
            assert label.glyph is not None
            glyph = found.glyphs[label.glyph]
            y = ys[glyph.tracks[0]] + st.types["rail"].size / 3
            if glyph.kind == "arrow":
                return 2 * st.arrow + st.label_gap, y, "rail", "start"
            w = symbols.symbol("terminal", style=st).width
            return w + st.text_gap, y, "rail", "start"
        case "comment":
            assert label.track is not None
            y = ys[label.track] + st.types["note"].size / 3
            return st.comment_inset, y, "note", "start"
    assert_never(label.kind)


def _grid(x: float, style: Style) -> float:
    """Return *x* moved onto the next line of the grid, or *x* when it is on one."""
    return math.ceil(round(x / style.grid, 9)) * style.grid


class _Xs:
    """The x of each glyph and lane of one sheet's rung tree, found left to right.

    Each column and each channel finds its x from the anchors left of it,
    the first time something asks for it. `reach` and `beyond` say how far
    right the end columns and the texts right of them reach, for the right
    rail.
    """

    def __init__(
        self,
        built: BuiltProject,
        found: Rungs,
        ys: list[float],
        style: Style,
        ret_x: float,
        end_gap: float,
    ) -> None:
        st = style
        self.found = found
        self.ys = ys
        self.st = st
        self.names: dict[str, str | None] = {p.id: p.name for p in built.points}
        self.rail_x = st.margin + st.zone_band + st.rail_inset
        self.ret_x = ret_x
        self.end_x = ret_x - end_gap
        self.reach = 0.0
        self.beyond = 0.0
        self.lanes = 1
        # The run into each line of each glyph, and the runs into each net.
        self.into: dict[tuple[int, int], Run] = {}
        self.into_net: dict[int, list[Run]] = {}
        for run in found.runs:
            match run.end:
                case PinOf():
                    self.into[(run.end.glyph, run.end.line)] = run
                case LaneOf():
                    self.into_net.setdefault(run.end.net, []).append(run)
        # The runs from each glyph's Return pins.
        self.out_of: dict[int, list[Run]] = {}
        for run in found.runs:
            if isinstance(run.start, PinOf):
                self.out_of.setdefault(run.start.glyph, []).append(run)
        self.rails_of = {
            s.glyph: c.id for c in found.channels for s in c.slots if isinstance(s, PinOf)
        }
        # The drops channel after each part that starts a block, where its lines drop.
        self.drops_of = {
            a.glyph: c.id
            for c in found.channels
            if c.kind == "drops"
            for a in c.after
            if isinstance(a, PinOf) and a.glyph in self.rails_of
        }
        self.named = {(lb.at, lb.track): lb for lb in found.labels if lb.kind == "name"}
        self.named_at = {lb.at: lb for lb in found.labels if lb.kind == "name"}
        self.rail_text = {lb.net: lb.text for lb in found.labels if lb.kind == "rail"}
        self.glyph_x: dict[int, float] = {}
        self.lefts: dict[int, float] = {}
        self.lane_x: dict[int, float] = {}
        self.done: set[int] = set()
        # The lanes of drops that a row's line passes, where the later rows drop, by the
        # anchor and the track that the line leaves from.
        self.passes: dict[tuple[RungAnchor, int], list[int]] = {}
        for net in found.nets:
            channel = found.channels[net.channel]
            if channel.kind != "drops":
                continue
            for tap in net.taps:
                if tap.side == "through":
                    for anchor in channel.after:
                        self.passes.setdefault((anchor, tap.track), []).append(net.id)
        # The lanes of drops that each anchor's lines reach or pass.
        self.reached: dict[RungAnchor, set[int]] = {}
        for run in found.runs:
            if run.open:
                continue
            reached = set(self.passes.get((run.start, run.track), ()))
            if (
                isinstance(run.end, LaneOf)
                and found.channels[found.nets[run.end.net].channel].kind == "drops"
            ):
                reached.add(run.end.net)
            if reached:
                self.reached.setdefault(run.start, set()).update(reached)

    def sweep(self) -> None:
        """Find the x of every glyph and every net."""
        for glyph in self.found.glyphs:
            self.glyph(glyph.id)
        for net in self.found.nets:
            self.net(net.id)

    # ── Anchors ───────────────────────────────────────────────────────

    def x(self, anchor: RungAnchor) -> float:
        """Return the x of *anchor*."""
        match anchor:
            case PinOf():
                x = self.glyph(anchor.glyph)
                return x if anchor.side == "in" else x + self.width(anchor.glyph)
            case LaneOf():
                return self.net(anchor.net)
            case Spot():
                left = self.rail_x if anchor.channel is None else self.left(anchor.channel)
                return left + anchor.lane * self.st.line_gap
        assert_never(anchor)

    def net(self, net: int) -> float:
        found = self.found.nets[net]
        channel = self.found.channels[found.channel]
        if channel.kind == "rails":
            self._rails(channel)
            return self.lane_x[net]
        if channel.kind == "returns":
            self._returns(channel)
            return self.lane_x[net]
        return self.left(channel.id) + found.lane * self.st.line_gap

    def glyph(self, glyph: int) -> float:
        if glyph not in self.glyph_x:
            self._column(self.found.columns[self.found.glyphs[glyph].column])
        return self.glyph_x[glyph]

    def width(self, glyph: int) -> float:
        found = self.found.glyphs[glyph]
        st = self.st
        if found.kind == "arrow":
            return st.symbols.width
        nc = found.ref.nc if found.ref is not None else False
        return symbols.symbol(found.symbol, len(found.tracks), nc, st).width

    # ── Columns ───────────────────────────────────────────────────────

    def _column(self, column: Column) -> None:
        st = self.st
        glyphs = [self.found.glyphs[g] for g in column.glyphs]
        match column.kind:
            case "sources":
                self._rails(self.found.channels[self.rails_of[glyphs[0].id]])
            case "lead" | "group":
                runs, pins = self._into(glyphs)
                symbol = "terminal" if column.kind == "group" else glyphs[0].symbol
                x = _grid(self._lead(runs, pins, symbol), st)
                for g in glyphs:
                    self.glyph_x[g.id] = x
            case "return":
                (glyph,) = glyphs
                run = self.into[(glyph.id, 0)]
                self.glyph_x[glyph.id] = _grid(self.x(run.start) + st.lead / 2, st)
            case "end":
                self._end(glyphs)

    def _end(self, glyphs: list[Glyph]) -> None:
        """Place an end column: centred on the end x, unless its row is too long for that x."""
        st = self.st
        runs, pins = self._into(glyphs)
        first = glyphs[0]
        if first.kind == "arrow":
            w = st.symbols.width
            symbol = None
            pins = [None] * len(pins)
        elif first.kind != "part":
            w = symbols.symbol("terminal", len(runs), style=st).width
            symbol = "terminal"
        else:
            nc = first.ref is not None and first.ref.nc
            w = symbols.symbol(first.symbol, len(runs), nc, st).width
            symbol = first.symbol
        natural = _grid(self._lead(runs, pins, symbol), st)
        self.reach = max(self.reach, natural + w / 2)
        x = _grid(max(natural, self.end_x - w / 2), st)
        for g in glyphs:
            self.glyph_x[g.id] = x
        # How far right of the middle of the end column the texts right of it reach.
        if first.kind == "arrow":
            for g in glyphs:
                for label in self.found.labels:
                    if label.kind == "beside" and label.glyph == g.id:
                        box = fonts.text_box(0, 0, label.text, "rail", style=st)
                        right = x + 2 * st.arrow + st.label_gap + box.w
                        self.beyond = max(self.beyond, right - (x + w / 2))
            return
        if first.kind != "part":
            return
        full = self.width(first.id)
        right = x + full
        for run in self.out_of.get(first.id, []):
            if isinstance(run.end, PinOf):
                end = self.found.glyphs[run.end.glyph]
                at = self.glyph(end.id)
                for label in self.found.labels:
                    if label.kind == "beside" and label.glyph == end.id:
                        box = fonts.text_box(0, 0, label.text, "rail", style=st)
                        term = symbols.symbol("terminal", style=st).width
                        right = max(right, at + term + st.text_gap + box.w)
        self.beyond = max(self.beyond, right - (x + full / 2))

    def _into(self, glyphs: list[Glyph]) -> tuple[list[Run], list[BuiltPinAt | None]]:
        """Return the runs into each line of *glyphs*, and the first pin of each of those lines."""
        runs: list[Run] = []
        pins: list[BuiltPinAt | None] = []
        for g in glyphs:
            for line in range(len(g.tracks)):
                run = self.into.get((g.id, line))
                if run is None:
                    continue
                runs.append(run)
                pins.append(_first(g, line))
        return runs, pins

    def _lead(
        self,
        runs: list[Run],
        pins: list[BuiltPinAt | None],
        symbol: str | None,
        least: float | None = None,
    ) -> float:
        """Return the x where the next symbol or join starts, a lead's length past the last of *runs*.

        This is the one rule for the room that a lead leaves for its texts.
        The lead is at least *least* long, or `lead`. It is long enough for
        each line's wire number between the texts that the symbols at its two
        ends print beside it: a pin's name below the line, or a terminal's
        marking above it. A line that starts left of the others hops over
        their rails, so the room starts past the last hop. A line that passes
        the lanes where later rows drop has its room past those lanes.
        """
        st = self.st
        xs = [
            max([self.x(r.start), *(self.net(n) for n in self.passes.get((r.start, r.track), ()))])
            for r in runs
        ]
        left = max(xs)
        need = (st.lead if least is None else least) + (st.hop if any(x < left for x in xs) else 0)
        for run, pin, x in zip(runs, pins, xs, strict=True):
            if run.open:
                continue
            name = self.names.get(pin.point if pin is not None and pin.point else run.point or "")
            number = fonts.text_width(name, "number", st) if name else 0
            near = _near(symbol, pin, st)
            room = number + 2 * max(near, self.name_width(run.start, run.track)) + 4 * st.text_gap
            need = max(need, room + (st.hop if x < left else 0))
        return left + need

    def name_width(self, anchor: RungAnchor, track: int) -> float:
        """Return how far the text printed just right of *anchor* on *track* reaches over the lead."""
        label = self.named.get((anchor, track))
        if label is not None:
            return fonts.text_box(0, 0, label.text, "number", style=self.st).w
        if not isinstance(anchor, PinOf) or anchor.side != "out":
            return 0.0
        glyph = self.found.glyphs[anchor.glyph]
        if glyph.ref is None:
            return 0.0
        pins = glyph.ref.pins[anchor.line] if anchor.line < len(glyph.ref.pins) else ()
        if glyph.symbol == "terminal":
            return _near("terminal", _first(glyph, anchor.line), self.st)
        if _shows_last(glyph.symbol, pins):
            return fonts.text_width(pin_name(pins[-1].pin), "pin", self.st)
        return 0.0

    def drop_gap(self, anchor: RungAnchor) -> float:
        """Return how far right of *anchor* a line may drop from it.

        A line drops a short way past a part, and past its pin's name. A
        row's line drops from a terminal itself. A part that starts a block
        leaves a short way to drop past, even a terminal. A line drops past
        the name of a rail or a point that starts at the anchor.
        """
        st = self.st
        label = self.named_at.get(anchor)
        if label is not None:
            width = fonts.text_box(0, 0, label.text, "number", style=st).w
            return max(st.branch, 2 * st.text_gap + width)
        if not isinstance(anchor, PinOf) or anchor.side != "out":
            return st.branch
        glyph = self.found.glyphs[anchor.glyph]
        if glyph.ref is None:
            return st.branch
        pins = glyph.ref.pins[anchor.line] if anchor.line < len(glyph.ref.pins) else ()
        if self.found.columns[glyph.column].kind == "sources":
            if glyph.symbol == "terminal":
                return st.branch
            near = _near(glyph.symbol, pins[-1] if pins else None, st)
            return max(st.branch, st.pin_gap + near + st.text_gap)
        if glyph.symbol == "terminal":
            return 0.0
        if _shows_last(glyph.symbol, pins):
            width = fonts.text_width(pin_name(pins[-1].pin), "pin", st)
            return max(st.branch, st.pin_gap + width + st.text_gap)
        return st.branch

    # ── Channels ──────────────────────────────────────────────────────

    def left(self, channel: int) -> float:
        """Return the x of lane 0 of a "drops", "split", "join" or "rails" channel.

        This is the one rule for where a channel starts. Each anchor that the
        channel stands right of has a line that leaves it to the right. The
        lane stands past the rightmost place where that line is: the anchor
        itself, or the last lane of drops that the line reaches or passes.
        Past an anchor, the lane leaves the room that `drop_gap` gives.
        Past a lane of drops, it leaves `branch`. A join leaves room for the
        wire numbers of the branches (`_lead`). The rails of a block inside
        another stand a lead's length past the lines that the block starts
        from.
        """
        if channel in self.lefts:
            return self.lefts[channel]
        st = self.st
        found = self.found.channels[channel]
        if found.kind == "join":
            runs = [r for net in found.nets for r in self.into_net.get(net, [])]
            if runs:
                x = _grid(self._lead(runs, [None] * len(runs), None, st.lead / 2), st)
            else:
                x = _grid(max(self.x(a) for a in found.after) + st.lead / 2, st)
            self.lefts[channel] = x
            return x
        several = len(found.after) > 1
        x = -math.inf
        for anchor in found.after:
            at = self.x(anchor)
            passed = [
                self.net(n)
                for n in self.reached.get(anchor, ())
                if self.found.nets[n].channel != channel
            ]
            if found.kind == "rails":
                x = max(x, at, *passed)
                continue
            gap = self.drop_gap(anchor)
            if several:
                # The lanes of several lines stand apart, so the drop of the first
                # line does not meet the line below it at its anchor.
                gap = max(gap, st.branch)
            x = max(x, at + gap, *(p + st.branch for p in passed))
        if found.kind == "rails":
            x += st.lead
        x = _grid(x, st)
        self.lefts[channel] = x
        return x

    def _rails(self, channel: Channel) -> None:
        """Place the rails of a block, and the parts that it starts from.

        Rails are a line's gap apart, or further apart when their labels need
        it. A block inside another starts a lead's length right of the lines
        that it starts from. Parts that start the block, such as terminals,
        end at one x, each on the block's lines from its own place among the
        sources.
        """
        if channel.id in self.done:
            return
        self.done.add(channel.id)
        st = self.st
        gap = st.line_gap
        base = self.left(channel.id) if channel.after else self.rail_x
        last: float | None = None
        edge: float | None = None
        column: float | None = None
        for slot in channel.slots:
            if isinstance(slot, PinOf):
                glyph = self.found.glyphs[slot.glyph]
                if column is None:
                    x = base + self._line_of(glyph) * gap
                    column = x if last is None else max(x, last + gap)
                    # Every part of the column ends at the column's x.
                    for other in channel.slots:
                        if isinstance(other, PinOf):
                            self.glyph_x[other.glyph] = column - self.width(other.glyph)
                last = max(last if last is not None else column, column)
                drops = self.drops_of.get(glyph.id)
                if drops is not None:
                    # A rail right of the part stands clear of the lanes where its
                    # lines drop.
                    lines = self._line_of(glyph) + len(glyph.tracks) - 1
                    last = max(last, self.left(drops) + lines * gap)
                continue
            net = self.found.nets[slot.net]
            x = base + net.lane * gap
            text = self.rail_text.get(slot.net)
            half = fonts.text_width(text, "rail", st) / 2 if text else 0.0
            if last is not None:
                x = max(x, last + gap)
            if edge is not None and text:
                x = max(x, _grid(edge + st.label_gap + half, st))
            last = x
            if text:
                edge = x + half
            self.lane_x[slot.net] = x

    def _line_of(self, glyph: Glyph) -> int:
        """Return the line of its block that a part that starts the block stands on first."""
        for band in self.found.bands:
            if band.kind == "column" and glyph.tracks[0] in band.tracks:
                return band.tracks.index(glyph.tracks[0])
        raise AssertionError(glyph)

    def _returns(self, channel: Channel) -> None:
        """Place the right rails: one lane, and another left of it for each rail that overlaps.

        A rail that starts lower takes the first lane that no rail placed so
        far overlaps, so that two blocks one under the other share one rail,
        and a block inside another has a rail of its own left of the outer one.
        """
        if channel.id in self.done:
            return
        self.done.add(channel.id)
        spans: list[list[tuple[float, float]]] = []
        nets = [self.found.nets[n] for n in channel.nets]
        for net in sorted(nets, key=lambda n: (self.ys[n.top or 0], n.id)):
            top = self.ys[net.top or 0]
            bottom = max([self.ys[t.track] for t in net.taps] or [top])
            lane = 0
            while lane < len(spans) and any(a <= bottom and top <= b for a, b in spans[lane]):
                lane += 1
            if lane == len(spans):
                spans.append([])
            spans[lane].append((top, bottom))
            self.lane_x[net.id] = self.ret_x - lane * self.st.line_gap
        self.lanes = max(1, len(spans))


def _first(glyph: Glyph, line: int) -> BuiltPinAt | None:
    """Return the first pin of *glyph* on *line*, or None."""
    ref = glyph.ref
    if ref is None or line >= len(ref.pins) or not ref.pins[line]:
        return None
    return ref.pins[line][0]


def _shows_last(symbol: str, pins: Sequence[BuiltPinAt]) -> bool:
    """Say whether a part prints the name of the pin that its line leaves from.

    A box prints its names inside, and a line whose last pin is its first
    leaves from where it came in.
    """
    return not symbols.entry(symbol).box and len(pins) > 1 and pins[-1].pin != pins[0].pin


def _near(symbol: str | None, pin: BuiltPinAt | None, style: Style) -> float:
    """Return how far the text that *symbol* prints for *pin* reaches over the lead beside it.

    A pin's name sits just past the end of the symbol. A terminal's
    marking is centred over the terminal, so only the part wider than the
    terminal reaches over a lead. A box prints its names inside.
    """
    st = style
    if pin is None or symbol is None:
        return 0.0
    if symbol == "terminal":
        marking = fonts.text_width(pin.pin.replace(":", "-"), "pin", st)
        return max(0.0, (marking - symbols.symbol("terminal", style=st).width) / 2)
    if symbols.entry(symbol).box:
        return 0.0
    return fonts.text_width(pin_name(pin.pin), "pin", st)


def _return_x(reach: float, end_gap: float, style: Style) -> float:
    """Return the x of the right rail that rows reaching *reach* need.

    It is the first zone line at least *end_gap* right of the middle of the
    end column, and at least `least_return` of the way across the sheet. It
    is never further right than `right_inset` from the inner frame.
    """
    st = style
    most = st.page_width - st.margin - st.zone_band - st.right_inset
    least = max(reach + end_gap, st.page_width * st.least_return)
    col_w = (st.page_width - 2 * st.margin) / st.zone_columns
    for i in range(1, st.zone_columns):
        x = st.margin + i * col_w
        if least <= x <= most:
            return x
    return most


def _sheet(built: BuiltProject, sheet: BuiltSheet, style: Style) -> SheetPlan:
    """Lay out one sheet from its rung tree: ys from the tracks, then xs, twice.

    The first pass finds how far right the rows reach, and the second sets
    the right rail and the end column from that.
    """
    st = style
    found = rungs(built, sheet)
    ys = _tracks(found, st)
    most = st.page_width - st.margin - st.zone_band - st.right_inset
    first = _Xs(built, found, ys, st, most, st.end_inset)
    first.sweep()
    # Each right rail past the first stands a line's gap left of the one before.
    end_gap = max(st.end_inset, first.beyond + st.label_gap) + (first.lanes - 1) * st.line_gap
    ret_x = _return_x(first.reach, end_gap, st)
    xs = _Xs(built, found, ys, st, ret_x, end_gap)
    xs.sweep()
    return _draw(found, ys, xs)


def _draw(found: Rungs, ys: list[float], xs: _Xs) -> SheetPlan:
    """Return the placements of a sheet from its rung tree, its ys and its xs.

    The lines go onto a board in the order that the walk made them, so that
    the sheet's SVG lists them in that order.
    """
    st = xs.st
    board = Board()
    marks: list[MarkPlace] = []
    parts: list[PartPlace] = []
    labels: list[LabelPlace] = []
    # How many pieces of each net are drawn so far.
    drawn: dict[int, int] = {}
    # The point of each pin that a run reaches. A run draws one wire, so the pins at
    # both its ends are on the run's point.
    on: dict[RungAnchor, str | None] = {}
    for run in found.runs:
        for anchor in (run.start, run.end):
            if isinstance(anchor, PinOf):
                on.setdefault(anchor, run.point)

    def upright(net: Net, top: float, bottom: float, wire: str | None) -> None:
        x = xs.net(net.id)
        board.add(Line(((x, top), (x, bottom)), wire, net.point, False))

    def head(net: Net) -> None:
        """Draw a supply output's own wire, the short line at the top of its rail."""
        assert net.top is not None
        upright(net, ys[net.top], ys[net.top] + st.branch, net.head)

    def top_of(net: Net, track: int) -> float:
        """Return where a piece of *net* from *track* starts, below a supply's own wire."""
        return ys[track] + (st.branch if net.supply and track == net.top else 0)

    for kind, i in found.steps:
        match kind:
            case "run":
                run = found.runs[i]
                if run.open:
                    continue
                x1, x2, y = xs.x(run.start), xs.x(run.end), ys[run.track]
                if x1 == x2 and run.wire is None:
                    continue
                board.add(Line(((x1, y), (x2, y)), run.wire, run.point, run.number))
            case "net":
                head(found.nets[i])
            case "piece":
                net = found.nets[i]
                k = drawn.get(i, 0)
                drawn[i] = k + 1
                if k == 0 and net.supply and found.channels[net.channel].kind == "returns":
                    # A right rail on a supply's output starts with the output's own wire.
                    head(net)
                piece = net.pieces[k]
                upright(net, top_of(net, piece.top), ys[piece.bottom], piece.wire)
            case "glyph":
                glyph = found.glyphs[i]
                x, y = xs.glyph(i), ys[glyph.tracks[0]]
                if glyph.kind == "arrow":
                    marks.append(MarkPlace("to", glyph.point, x, y))
                    continue
                if glyph.kind == "end":
                    marks.append(MarkPlace("end", glyph.point, x, y))
                    continue
                ref = glyph.ref
                assert ref is not None
                tracks = tuple(ys[t] for t in glyph.tracks)
                sym = symbols.symbol(glyph.symbol, len(tracks), ref.nc, st)
                placed = symbols.place(sym, x, y)
                for p in placed.pins:
                    board.pin((p.x, p.y), on.get(PinOf(i, p.name, p.line)))
                if glyph.kind == "part":
                    name = part_id(ref)
                else:
                    # A terminal is named by the terminal itself, so that two terminals of
                    # one bank are placed as two terminals.
                    name = ref.pins[0][0].pin if ref.pins and ref.pins[0] else ref.device
                parts.append(PartPlace(glyph.kind, name, ref, glyph.symbol, x, tracks, placed.box))
            case "label":
                label = found.labels[i]
                dx, y, role, anchor = _label_at(found, label, ys, st)
                match label.kind:
                    case "rail":
                        assert label.net is not None
                        net = found.nets[label.net]
                        x = xs.net(net.id)
                        if net.arrow:
                            # A point that continues from another sheet: an arrow down
                            # onto its rail.
                            assert net.top is not None
                            marks.append(MarkPlace("from", net.point, x, ys[net.top]))
                        labels.append(LabelPlace(label.text, role, label.point, x, y, anchor))
                        continue
                    case "name":
                        assert label.at is not None
                        x = xs.x(label.at)
                    case "beside":
                        assert label.glyph is not None
                        x = xs.glyph(label.glyph)
                    case "comment":
                        x = xs.ret_x
                labels.append(LabelPlace(label.text, role, label.point, x + dx, y, anchor))
    marks += [MarkPlace("dot", point, x, y) for point, x, y in board.dots()]
    wires = tuple(WirePlace(n.points, n.wire, n.point, n.number) for n in board.hopped(st.hop))
    return SheetPlan(found.number, found.title, tuple(parts), wires, tuple(marks), tuple(labels))
